/**
 * ============================================================
 *  LCD ONLY TEST — ILI9341 pada ESP32 (TANPA TOUCH)
 * ============================================================
 *  Tujuan : Verifikasi LCD bekerja, isolasi masalah layar putih.
 *  Library : Adafruit ILI9341 + Adafruit GFX
 *
 *  WIRING:
 *  ┌─────────────┬───────────┐
 *  │  Pin Modul  │  ESP32    │
 *  ├─────────────┼───────────┤
 *  │  VCC        │  3.3V     │
 *  │  GND        │  GND      │
 *  │  CS  / LCD_CS │ GPIO 27 │
 *  │  RESET      │  GPIO 13  │
 *  │  DC / RS    │  GPIO 14  │
 *  │  SDI / MOSI │  GPIO 23  │
 *  │  SCK        │  GPIO 18  │
 *  │  LED / BL   │  GPIO 32  │  (atau langsung ke 3.3V)
 *  │  SDO / MISO │  GPIO 19  │  (opsional untuk LCD, tapi pasang saja)
 *  └─────────────┴───────────┘
 * ============================================================
 */

#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_ILI9341.h>

// ─── Pin LCD ─────────────────────────────────────────────────
#define TFT_CS    27
#define TFT_DC    14
#define TFT_RST   13
#define TFT_LED   32
#define TFT_MOSI  23
#define TFT_SCK   18
#define TFT_MISO  19

// ─── Objek LCD ───────────────────────────────────────────────
Adafruit_ILI9341 tft(TFT_CS, TFT_DC, TFT_RST);

// ─── Prototipe ───────────────────────────────────────────────
void showColorTest();
void showTextTest();
void showGradient();

// ════════════════════════════════════════════════════════════
//  SETUP
// ════════════════════════════════════════════════════════════
void setup() {
  Serial.begin(115200);
  delay(200);
  Serial.println("\n=== LCD Only Test ===");

  // ── Backlight ON ─────────────────────────────────────────
  pinMode(TFT_LED, OUTPUT);
  digitalWrite(TFT_LED, HIGH);   // nyalakan backlight penuh
  Serial.println("Backlight ON");

  // ── Hard Reset sebelum SPI ───────────────────────────────
  pinMode(TFT_RST, OUTPUT);
  digitalWrite(TFT_RST, HIGH);  delay(10);
  digitalWrite(TFT_RST, LOW);   delay(20);
  digitalWrite(TFT_RST, HIGH);  delay(150);
  Serial.println("Hard reset selesai");

  // ── Konfigurasi SPI ──────────────────────────────────────
  SPI.begin(TFT_SCK, TFT_MISO, TFT_MOSI);
  Serial.println("SPI.begin() selesai");

  // ── Init LCD ─────────────────────────────────────────────
  tft.begin(20000000);           // 20 MHz — aman untuk breadboard
  tft.setRotation(1);            // landscape
  Serial.printf("LCD ukuran: %d x %d\n", tft.width(), tft.height());

  // ── Tes warna dasar (diagnostic) ─────────────────────────
  Serial.println("Mengisi layar MERAH...");
  tft.fillScreen(ILI9341_RED);
  delay(800);

  Serial.println("Mengisi layar HIJAU...");
  tft.fillScreen(ILI9341_GREEN);
  delay(800);

  Serial.println("Mengisi layar BIRU...");
  tft.fillScreen(ILI9341_BLUE);
  delay(800);

  tft.fillScreen(ILI9341_BLACK);
  Serial.println("Tes warna dasar selesai.\n");
}

// ════════════════════════════════════════════════════════════
//  LOOP — cycling tampilan setiap 4 detik
// ════════════════════════════════════════════════════════════
uint8_t screen = 0;

void loop() {
  switch (screen) {
    case 0: showColorTest();   delay(4000); break;
    case 1: showTextTest();    delay(4000); break;
    case 2: showGradient();    delay(4000); break;
  }
  screen = (screen + 1) % 3;
}

// ════════════════════════════════════════════════════════════
//  Color Bar Test
// ════════════════════════════════════════════════════════════
void showColorTest() {
  tft.fillScreen(ILI9341_BLACK);

  // Header
  tft.setTextColor(ILI9341_CYAN);
  tft.setTextSize(2);
  tft.setCursor(10, 6);
  tft.print("COLOR BAR TEST");

  struct { uint16_t color; const char* name; } bars[] = {
    { ILI9341_RED,      "RED    " },
    { ILI9341_GREEN,    "GREEN  " },
    { ILI9341_BLUE,     "BLUE   " },
    { ILI9341_CYAN,     "CYAN   " },
    { ILI9341_MAGENTA,  "MAGENTA" },
    { ILI9341_YELLOW,   "YELLOW " },
    { ILI9341_WHITE,    "WHITE  " },
    { ILI9341_ORANGE,   "ORANGE " },
  };

  int barH = 22;
  int startY = 30;
  for (int i = 0; i < 8; i++) {
    tft.fillRect(0,       startY + i * barH, tft.width() - 60, barH, bars[i].color);
    tft.setTextColor(ILI9341_BLACK);
    tft.setTextSize(1);
    tft.setCursor(6, startY + i * barH + 7);
    tft.print(bars[i].name);

    tft.setTextColor(bars[i].color);
    tft.setCursor(tft.width() - 55, startY + i * barH + 7);
    tft.printf("0x%04X", bars[i].color);
  }
  Serial.println("[Loop] Color bar");
}

// ════════════════════════════════════════════════════════════
//  Text & Info Test
// ════════════════════════════════════════════════════════════
void showTextTest() {
  tft.fillScreen(ILI9341_BLACK);

  // Header
  tft.fillRect(0, 0, tft.width(), 28, 0x0314);
  tft.setTextColor(ILI9341_CYAN);
  tft.setTextSize(2);
  tft.setCursor(8, 6);
  tft.print("TEKS & INFO");

  tft.setTextColor(ILI9341_WHITE);
  tft.setTextSize(1);

  tft.setCursor(8, 38);  tft.print("MCU    : ESP32 DevKitC");
  tft.setCursor(8, 52);  tft.print("LCD    : ILI9341 3.5\" SPI");
  tft.setCursor(8, 66);  tft.print("MOSI   : GPIO 23");
  tft.setCursor(8, 80);  tft.print("MISO   : GPIO 19");
  tft.setCursor(8, 94);  tft.print("SCK    : GPIO 18");
  tft.setCursor(8, 108); tft.print("CS     : GPIO 27");
  tft.setCursor(8, 122); tft.print("DC     : GPIO 14");
  tft.setCursor(8, 136); tft.print("RST    : GPIO 13");
  tft.setCursor(8, 150); tft.print("LED/BL : GPIO 32");

  // Kotak status
  tft.drawRoundRect(4, 170, tft.width() - 8, 30, 4, ILI9341_GREEN);
  tft.setTextColor(ILI9341_GREEN);
  tft.setCursor(12, 180);
  tft.print("LCD OK — tampilan berfungsi normal");

  // Uptime
  tft.setTextColor(ILI9341_YELLOW);
  tft.setCursor(8, 215);
  tft.printf("Uptime: %lu ms", millis());

  Serial.println("[Loop] Text test");
}

// ════════════════════════════════════════════════════════════
//  Gradien Test
// ════════════════════════════════════════════════════════════
void showGradient() {
  // Gradien horizontal (merah → biru)
  for (int x = 0; x < tft.width(); x++) {
    uint8_t r = map(x, 0, tft.width(), 255, 0);
    uint8_t b = map(x, 0, tft.width(), 0, 255);
    tft.drawFastVLine(x, 0, tft.height() / 2, tft.color565(r, 0, b));
  }

  // Gradien vertikal (gelap → terang) di bawah
  for (int y = tft.height() / 2; y < tft.height(); y++) {
    uint8_t v = map(y, tft.height() / 2, tft.height(), 0, 255);
    tft.drawFastHLine(0, y, tft.width(), tft.color565(0, v, v / 2));
  }

  // Label
  tft.setTextColor(ILI9341_WHITE);
  tft.setTextSize(2);
  tft.setCursor(60, 100);
  tft.print("GRADIEN TEST");

  tft.setTextSize(1);
  tft.setCursor(80, 130);
  tft.print("Piksel OK jika halus");

  Serial.println("[Loop] Gradient test");
}
