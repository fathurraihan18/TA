// ============================================================
//  TFT_eSPI — User_Setup.h
//  ESP32 + ILI9488 3.5" + XPT2046 Touch (Shared SPI)
//
//  CARA PENGGUNAAN:
//  Salin seluruh isi file ini ke:
//  Documents\Arduino\libraries\TFT_eSPI\User_Setup.h
//  (TIMPA / overwrite seluruh isi file aslinya)
//
//  WIRING LENGKAP:
//  ┌──────────────┬──────────┬─────────────────────────────────────┐
//  │  Pin Modul   │  GPIO    │  Keterangan                         │
//  ├──────────────┼──────────┼─────────────────────────────────────┤
//  │  VCC         │  3V3     │  Suplai daya 3.3V                   │
//  │  GND         │  GND     │  Ground                             │
//  │  LED         │  3V3     │  Backlight langsung ke 3.3V         │
//  │  SDI (MOSI)  │  GPIO 23 │  Data SPI ke LCD                   │
//  │  SDO (MISO)  │  GPIO 19 │  Data SPI dari LCD                 │
//  │  SCK         │  GPIO 18 │  Clock SPI LCD                      │
//  │  CS          │  GPIO 27 │  Chip Select LCD                    │
//  │  D/C         │  GPIO 14 │  Data / Command select              │
//  │  RESET       │  GPIO 13 │  Hard Reset LCD                     │
//  ├──────────────┼──────────┼─────────────────────────────────────┤
//  │  T_CLK       │  GPIO 18 │  Clock Touch  (= SCK LCD)          │
//  │  T_DIN       │  GPIO 23 │  Data Touch   (= SDI/MOSI LCD)     │
//  │  T_DO        │  GPIO 19 │  Data Touch   (= SDO/MISO LCD)     │
//  │  T_CS        │  GPIO 25 │  Chip Select Touch (BERBEDA/KHUSUS) │
//  │  T_IRQ       │  GPIO 26 │  Tidak dihubungkan (polling)        │
//  └──────────────┴──────────┴─────────────────────────────────────┘
//
//  Touch dikelola oleh TFT_eSPI built-in (tft.getTouch).
//  Tidak perlu library XPT2046_Touchscreen terpisah.
// ============================================================

// ── Driver IC ────────────────────────────────────────────────
#define ILI9488_DRIVER        // ILI9488 3.5" SPI

// ── Pin ESP32 — LCD ILI9488 ──────────────────────────────────
#define TFT_MISO  19          // SDO / MISO  LCD
#define TFT_MOSI  23          // SDI / MOSI  LCD
#define TFT_SCLK  18          // SCK / CLK   LCD
#define TFT_CS    27          // CS  Chip Select LCD
#define TFT_DC    14          // D/C Data/Command
#define TFT_RST   13          // RESET keras LCD
// LED langsung ke 3V3 — TFT_BL tidak didefinisikan

// ── Touch XPT2046 — DIKELOLA TFT_eSPI (built-in) ────────────
//  TFT_eSPI akan mengelola SPI bus sharing dengan LCD secara
//  otomatis. T_CS = GPIO 25 WAJIB didefinisikan di sini.
//  T_IRQ (GPIO 26) tidak perlu dihubungkan untuk mode polling.
#define TOUCH_CS  25          // T_CS — Chip Select Touch

// ── Resolusi Layar ───────────────────────────────────────────
#define TFT_WIDTH  320
#define TFT_HEIGHT 480

// ── Font bawaan ──────────────────────────────────────────────
#define LOAD_GLCD
#define LOAD_FONT2
#define LOAD_FONT4
#define LOAD_FONT6
#define LOAD_FONT7
#define LOAD_FONT8
#define LOAD_GFXFF
#define SMOOTH_FONT

// ── Kecepatan SPI ─────────────────────────────────────────────
#define SPI_FREQUENCY        20000000   // 20 MHz untuk LCD
#define SPI_READ_FREQUENCY   20000000   // 20 MHz baca LCD
#define SPI_TOUCH_FREQUENCY   2500000   // 2.5 MHz untuk touch XPT2046
