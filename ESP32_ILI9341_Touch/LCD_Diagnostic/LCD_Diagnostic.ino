/**
 * ============================================================
 *  LCD DIAGNOSTIC — Software SPI + ID Check
 * ============================================================
 *  Tujuan : Debug layar putih
 *            1. Coba Software SPI (lebih lambat tapi PASTI bekerja
 *               jika wiring benar — tidak bergantung hardware SPI)
 *            2. Baca ID chip dari register 0x04
 *            3. Tes kecepatan berbeda
 *
 *  Upload, buka Serial Monitor 115200 baud, dan perhatikan output.
 * ============================================================
 */

#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_ILI9341.h>

// ─── Pin ─────────────────────────────────────────────────────
#define TFT_CS    27
#define TFT_DC    14
#define TFT_RST   13
#define TFT_LED   32
#define TFT_MOSI  23
#define TFT_SCK   18
#define TFT_MISO  19

// ─── Gunakan SOFTWARE SPI (6 argumen) ────────────────────────
//  Software SPI = bit-bang, tidak bergantung pada hardware SPI ESP32
//  Jika dengan ini pun tetap putih → 100% masalah WIRING/HARDWARE
Adafruit_ILI9341 tft(TFT_CS, TFT_DC, TFT_MOSI, TFT_SCK, TFT_RST, TFT_MISO);

void hardReset() {
  pinMode(TFT_RST, OUTPUT);
  digitalWrite(TFT_RST, HIGH); delay(10);
  digitalWrite(TFT_RST, LOW);  delay(20);
  digitalWrite(TFT_RST, HIGH); delay(150);
  Serial.println("  [RESET] Hard reset selesai");
}

void readDisplayID() {
  // Baca register 0x04 untuk mendapatkan ID chip
  // ILI9341 → biasanya 0x009341 atau 0x00548066
  // ILI9486 → 0x009486
  // ST7789  → 0x008552
  uint8_t r = tft.readcommand8(ILI9341_RDMODE);
  Serial.printf("  Display Power Mode  : 0x%02X\n", r);

  r = tft.readcommand8(ILI9341_RDMADCTL);
  Serial.printf("  MADCTL              : 0x%02X\n", r);

  r = tft.readcommand8(ILI9341_RDPIXFMT);
  Serial.printf("  Pixel Format        : 0x%02X\n", r);

  r = tft.readcommand8(ILI9341_RDIMGFMT);
  Serial.printf("  Image Format        : 0x%02X\n", r);

  r = tft.readcommand8(ILI9341_RDSELFDIAG);
  Serial.printf("  Self Diagnostic     : 0x%02X\n", r);

  // Baca 4 byte ID (register 0xD3 untuk ILI9341)
  Serial.print("  Driver IC ID (D3h)  : ");
  for (uint8_t i = 1; i <= 4; i++) {
    Serial.printf("0x%02X ", tft.readcommand8(0xD3, i));
  }
  Serial.println();
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\n==============================");
  Serial.println(" LCD DIAGNOSTIC — Software SPI");
  Serial.println("==============================");

  // ── Backlight ─────────────────────────────────────────────
  pinMode(TFT_LED, OUTPUT);
  digitalWrite(TFT_LED, HIGH);
  Serial.println("[1] Backlight HIGH");

  // ── Hard Reset ────────────────────────────────────────────
  Serial.println("[2] Hard Reset...");
  hardReset();

  // ── Init LCD (Software SPI) ───────────────────────────────
  Serial.println("[3] tft.begin() dengan Software SPI...");
  tft.begin();
  Serial.println("    begin() selesai");

  // ── Baca ID ──────────────────────────────────────────────
  Serial.println("[4] Membaca ID register LCD:");
  readDisplayID();
  Serial.println();
  Serial.println("    CATATAN:");
  Serial.println("    ILI9341 normal → Power Mode = 0x9C, Self Diag = 0xC0");
  Serial.println("    Jika semua 0x00 → SPI tidak sampai ke chip (CEK KABEL!)");
  Serial.println("    Jika 0xFF semua  → data line floating (CEK MISO/MOSI)");
  Serial.println();

  // ── Tes warna dasar ───────────────────────────────────────
  Serial.println("[5] fillScreen MERAH...");
  tft.setRotation(1);
  tft.fillScreen(ILI9341_RED);
  delay(1000);

  Serial.println("[6] fillScreen HIJAU...");
  tft.fillScreen(ILI9341_GREEN);
  delay(1000);

  Serial.println("[7] fillScreen BIRU...");
  tft.fillScreen(ILI9341_BLUE);
  delay(1000);

  tft.fillScreen(ILI9341_BLACK);

  // ── Teks diagnostik ───────────────────────────────────────
  tft.setTextColor(ILI9341_WHITE);
  tft.setTextSize(2);
  tft.setCursor(10, 20);
  tft.print("LCD OK!");
  tft.setTextSize(1);
  tft.setCursor(10, 50);
  tft.print("Software SPI berfungsi.");

  Serial.println("\n==============================");
  Serial.println(" Lihat layar:");
  Serial.println("  MERAH lalu HIJAU lalu BIRU  → LCD OK, masalah di HW SPI");
  Serial.println("  Tetap PUTIH                  → CEK KABEL / DRIVER IC");
  Serial.println("==============================\n");
}

void loop() {
  // Ganti warna setiap 2 detik untuk konfirmasi visual
  static uint8_t s = 0;
  uint16_t colors[] = {
    ILI9341_RED, ILI9341_GREEN, ILI9341_BLUE,
    ILI9341_CYAN, ILI9341_MAGENTA, ILI9341_YELLOW
  };
  const char* names[] = {"MERAH","HIJAU","BIRU","CYAN","MAGENTA","KUNING"};

  tft.fillScreen(colors[s]);
  tft.setTextColor(ILI9341_BLACK);
  tft.setTextSize(3);
  tft.setCursor(50, 100);
  tft.print(names[s]);

  Serial.printf("[Loop] Warna: %s\n", names[s]);
  s = (s + 1) % 6;
  delay(2000);
}
