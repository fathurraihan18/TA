/**
 * ============================================================
 *  TFT_eSPI Test — KMRTM35018-SPI (ILI9488) + ESP32
 * ============================================================
 *  LANGKAH SEBELUM UPLOAD:
 *  1. Install "TFT_eSPI" by Bodmer via Library Manager
 *  2. Buka: Documents\Arduino\libraries\TFT_eSPI\User_Setup.h
 *     HAPUS semua isi, TEMPEL isi dari file:
 *     TFT_eSPI_Config\User_Setup.h  (ada di folder proyek ini)
 *  3. Pastikan User_Setup_Select.h TIDAK menginclude file lain
 *     (buka User_Setup_Select.h, pastikan baris pertama adalah
 *      #include <User_Setup.h> dan sisanya di-comment)
 *  4. Upload sketch ini
 * ============================================================
 */

#include <TFT_eSPI.h>

TFT_eSPI tft = TFT_eSPI();   // pin & driver dibaca dari User_Setup.h

#define PIN_BL  32   // backlight

void setup() {
  Serial.begin(115200);
  delay(200);
  Serial.println("\n=== KMRTM35018-SPI ILI9488 + TFT_eSPI ===");

  // ── Backlight ─────────────────────────────────────────────
  pinMode(PIN_BL, OUTPUT);
  digitalWrite(PIN_BL, HIGH);
  Serial.println("[OK] Backlight ON");

  // ── Init LCD ──────────────────────────────────────────────
  tft.init();
  tft.setRotation(1);   // landscape 480×320
  Serial.printf("[OK] LCD init  %d x %d px\n", tft.width(), tft.height());

  // ── Tes 3 warna dasar ─────────────────────────────────────
  tft.fillScreen(TFT_RED);    Serial.println(">>> MERAH"); delay(800);
  tft.fillScreen(TFT_GREEN);  Serial.println(">>> HIJAU"); delay(800);
  tft.fillScreen(TFT_BLUE);   Serial.println(">>> BIRU");  delay(800);
  tft.fillScreen(TFT_BLACK);

  // ── Tampilan Info ─────────────────────────────────────────
  // Header
  tft.fillRect(0, 0, tft.width(), 36, TFT_NAVY);
  tft.setTextColor(TFT_CYAN);
  tft.setTextSize(2);
  tft.setCursor(10, 9);
  tft.print("ILI9488  KMRTM35018-SPI");

  // Info hardware
  tft.setTextColor(TFT_WHITE);
  tft.setTextSize(1);
  int y = 48;
  tft.setCursor(10, y);      tft.printf("Resolusi : %d x %d px", tft.width(), tft.height());
  tft.setCursor(10, y+16);   tft.print("MCU      : ESP32 DevKitC");
  tft.setCursor(10, y+32);   tft.print("Library  : TFT_eSPI by Bodmer");
  tft.setCursor(10, y+48);   tft.print("Driver   : ILI9488");
  tft.setCursor(10, y+64);   tft.print("SPI      : 20 MHz Hardware SPI");
  tft.setCursor(10, y+80);   tft.printf("MOSI/SCK/MISO : GPIO 23/18/19");
  tft.setCursor(10, y+96);   tft.printf("CS / DC / RST : GPIO 27/14/13");

  // Status
  tft.fillRoundRect(5, 200, tft.width()-10, 30, 4, TFT_DARKGREEN);
  tft.setTextColor(TFT_GREEN);
  tft.setCursor(15, 210);
  tft.print("  LCD BERFUNGSI NORMAL !");

  // Gradien bawah
  for (int i = 0; i < tft.width(); i++) {
    uint8_t r = map(i, 0, tft.width(), 255, 0);
    uint8_t b = map(i, 0, tft.width(), 0, 255);
    tft.drawFastVLine(i, 240, 60, tft.color565(r, 0, b));
  }
  tft.setTextColor(TFT_WHITE);
  tft.setCursor(140, 263);
  tft.print("Gradien OK");

  Serial.println("\n[DONE] Tampilan siap!");
}

// Cycling warna di loop
uint8_t sc = 0;
void loop() {
  const uint32_t COLORS[] = {
    TFT_RED, TFT_ORANGE, TFT_YELLOW, TFT_GREEN,
    TFT_CYAN, TFT_BLUE, TFT_MAGENTA, TFT_WHITE
  };
  const char* NAMES[] = {
    "MERAH","ORANYE","KUNING","HIJAU",
    "CYAN","BIRU","MAGENTA","PUTIH"
  };

  delay(3500);
  tft.fillScreen(COLORS[sc]);
  tft.setTextColor(sc == 7 ? TFT_BLACK : TFT_WHITE);  // teks hitam di putih
  tft.setTextSize(4);
  int16_t tx = (tft.width() - (int)strlen(NAMES[sc]) * 24) / 2;
  tft.setCursor(max(tx, (int16_t)10), tft.height()/2 - 20);
  tft.print(NAMES[sc]);
  tft.setTextSize(2);
  tft.setCursor(180, tft.height()/2 + 30);
  tft.printf("%d x %d", tft.width(), tft.height());

  Serial.printf("[Loop] %s\n", NAMES[sc]);
  sc = (sc + 1) % 8;
}
