/**
 * ============================================================
 *  DIAGNOSTIK XPT2046 + LCD CS DIPAKSA HIGH
 * ============================================================
 *  Perbaikan utama: LCD CS (GPIO 27) dipaksa HIGH agar LCD
 *  tidak ikut mendrive MISO (GPIO 19) ke LOW.
 *
 *  WIRING:
 *  T_CLK=18  T_DIN=23  T_DO=19  T_CS=25  T_IRQ=26
 *  LCD_CS=27  LCD_DC=14  LCD_RST=13
 * ============================================================
 */

#include <SPI.h>
#include "driver/gpio.h"

// ─── Pin Touch ───────────────────────────────────────────────
#define T_CS     25
#define T_IRQ    26
#define BB_CLK   18
#define BB_MOSI  23
#define BB_MISO  19

// ─── Pin LCD — harus HIGH agar MISO tidak di-drive LCD ───────
#define LCD_CS   27
#define LCD_DC   14
#define LCD_RST  13

// ─── Reset GPIO dari peripheral ──────────────────────────────
void releaseGPIO(int pin) {
  gpio_reset_pin((gpio_num_t)pin);
}

// ─── Bit-bang SPI Mode 0 (CPOL=0 CPHA=0) ────────────────────
uint8_t bbTransfer(uint8_t out) {
  uint8_t in = 0;
  for (int i = 7; i >= 0; i--) {
    digitalWrite(BB_MOSI, (out >> i) & 1);
    delayMicroseconds(10);
    digitalWrite(BB_CLK, HIGH);        // rising edge
    delayMicroseconds(10);
    if (digitalRead(BB_MISO)) in |= (1 << i);  // sample
    digitalWrite(BB_CLK, LOW);         // falling edge
    delayMicroseconds(10);
  }
  return in;
}

// ─── Baca channel XPT2046 ────────────────────────────────────
uint16_t xptRead(uint8_t cmd) {
  digitalWrite(T_CS, LOW);
  delayMicroseconds(200);
  bbTransfer(cmd);
  delayMicroseconds(200);
  uint8_t hi = bbTransfer(0x00);
  uint8_t lo = bbTransfer(0x00);
  delayMicroseconds(50);
  digitalWrite(T_CS, HIGH);
  delayMicroseconds(100);
  return (((uint16_t)hi << 8) | lo) >> 3;
}

uint32_t bootTime;

// ════════════════════════════════════════════════════════════
void setup() {
  Serial.begin(115200);
  delay(2000);

  Serial.println(F("\n=== DIAGNOSTIK XPT2046 + LCD CS FIX ==="));

  // 1. Lepas semua GPIO dari peripheral ESP32
  int allPins[] = {BB_CLK, BB_MOSI, BB_MISO, T_CS, T_IRQ,
                   LCD_CS, LCD_DC, LCD_RST};
  for (int p : allPins) releaseGPIO(p);
  delay(100);

  // 2. KUNCI: Paksa LCD CS/DC/RST ke idle HIGH
  //    Tanpa ini, LCD mungkin aktif dan drive MISO ke LOW!
  pinMode(LCD_CS,  OUTPUT); digitalWrite(LCD_CS,  HIGH);
  pinMode(LCD_DC,  OUTPUT); digitalWrite(LCD_DC,  HIGH);
  pinMode(LCD_RST, OUTPUT); digitalWrite(LCD_RST, HIGH);
  Serial.println(F("[1] LCD_CS(27) LCD_DC(14) LCD_RST(13) = HIGH (LCD OFF)"));
  delay(50);

  // 3. Konfigurasi pin touch
  pinMode(BB_CLK,  OUTPUT); digitalWrite(BB_CLK,  LOW);
  pinMode(BB_MOSI, OUTPUT); digitalWrite(BB_MOSI, LOW);
  pinMode(T_CS,    OUTPUT); digitalWrite(T_CS,    HIGH);
  pinMode(T_IRQ,   INPUT_PULLUP);
  Serial.println(F("[2] Pin touch dikonfigurasi OK"));

  // ── Test A: MISO INPUT biasa ─────────────────────────────────
  pinMode(BB_MISO, INPUT);
  delay(30);
  Serial.printf("[3A] MISO GPIO19 INPUT (no pullup)  : %s\r\n",
                digitalRead(BB_MISO) ? "HIGH" : "LOW");

  // ── Test B: MISO INPUT_PULLUP ────────────────────────────────
  pinMode(BB_MISO, INPUT_PULLUP);
  delay(30);
  int misopu = digitalRead(BB_MISO);
  Serial.printf("[3B] MISO GPIO19 INPUT_PULLUP       : %s\r\n",
                misopu
                ? "HIGH → line floating, T_DO kemungkinan tidak terhubung ke GPIO19"
                : "LOW  → sesuatu aktif men-drive LOW (short? atau LCD CS masalah)");

  // ── Test C: MISO saat T_CS=LOW, sebelum clock ────────────────
  pinMode(BB_MISO, INPUT);
  digitalWrite(T_CS, LOW);
  delayMicroseconds(500);
  Serial.printf("[3C] MISO saat T_CS=LOW pra-clock   : %s\r\n",
                digitalRead(BB_MISO) ? "HIGH" : "LOW");
  digitalWrite(T_CS, HIGH);
  delayMicroseconds(200);

  // ── Test D: per-bit verbose setelah command X ────────────────
  Serial.print(F("[4]  Bit MISO[15..0] setelah cmd X  : "));
  pinMode(BB_MISO, INPUT);
  digitalWrite(T_CS, LOW);
  delayMicroseconds(300);
  bbTransfer(0xD0);
  delayMicroseconds(300);
  for (int b = 0; b < 16; b++) {
    digitalWrite(BB_CLK, HIGH); delayMicroseconds(20);
    Serial.print(digitalRead(BB_MISO));
    digitalWrite(BB_CLK, LOW);  delayMicroseconds(20);
  }
  Serial.println();
  digitalWrite(T_CS, HIGH);

  // ── Cek IRQ ──────────────────────────────────────────────────
  Serial.printf("[5]  T_IRQ (GPIO26)                  : %s\r\n\n",
                digitalRead(T_IRQ) ? "HIGH (tidak disentuh)" : "LOW");

  Serial.println(F("--- Loop tiap 400ms, sentuh layar! ---\n"));
  bootTime = millis();
}

// ════════════════════════════════════════════════════════════
void loop() {
  static unsigned long last = 0;
  if (millis() - last < 400) return;
  last = millis();

  // Pastikan LCD CS tetap HIGH setiap iterasi
  digitalWrite(LCD_CS, HIGH);

  // Pastikan pin bit-bang tetap dikonfigurasi
  pinMode(BB_CLK,  OUTPUT);
  pinMode(BB_MOSI, OUTPUT);
  pinMode(BB_MISO, INPUT);

  bool irqLow = (digitalRead(T_IRQ) == LOW);

  // ── Tes MISO setiap iterasi ───────────────────────────────
  // INPUT biasa
  pinMode(BB_MISO, INPUT);
  delay(5);
  int misoNoPU = digitalRead(BB_MISO);

  // INPUT_PULLUP — KRITIS: jika HIGH=floating(T_DO putus), jika LOW=di-drive aktif
  pinMode(BB_MISO, INPUT_PULLUP);
  delay(5);
  int misoPU = digitalRead(BB_MISO);
  pinMode(BB_MISO, INPUT);   // kembalikan ke INPUT untuk baca

  uint16_t rawX = xptRead(0xD0);
  delayMicroseconds(300);
  uint16_t rawY = xptRead(0x90);
  delayMicroseconds(300);
  uint16_t rawZ = xptRead(0xB0);

  Serial.printf("[%4lus] IRQ=%-5s MISO_noPU=%s MISO_PU=%s | X:%4d Y:%4d Z:%4d",
                (millis() - bootTime) / 1000,
                irqLow  ? "LOW " : "HIGH",
                misoNoPU ? "H" : "L",
                misoPU   ? "H" : "L",
                rawX, rawY, rawZ);

  // Interpretasi
  if (!misoPU) {
    Serial.print(F(" | !! T_DO di-drive aktif ke LOW (short/LCD?)"));
  } else if (!misoNoPU && misoPU) {
    Serial.print(F(" | !! T_DO FLOATING — T_DO modul belum terhubung ke GPIO19!"));
  }

  if (irqLow && rawZ > 50) {
    Serial.printf(" << TOUCH! X:%d Y:%d", rawX, rawY);
  }

  Serial.println();
}

