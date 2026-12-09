/**
 * ==============================================================================================
 *  ARMOR — ARITMIA MONITORING SYSTEM v1.0
 *  Integrasi Sensor ECG (AD8232) + PPG/SpO2 (MAX30102) & Klasifikasi LightGBM TinyML
 * ==============================================================================================
 *  Platform : ESP32 DevKitC V4
 *  Display  : TFT LCD ILI9488 480x320 SPI (TFT_eSPI) — Desain Konsol Medis Opsi A
 *
 *  FITUR UTAMA:
 *  1. Sinyal ECG Lead-II Terkalibrasi (AD8232) @ 200 Hz:
 *     - Dual DC Baseline Tracker: baseline lambat (display utuh PQRST) + cepat (deteksi peak)
 *     - Algoritma R-Peak adaptif refractory 400ms + interpolasi detak terlewat
 *  2. Sinyal PPG & Oksimetri Terkalibrasi (MAX30102) @ 100 Hz:
 *     - Deteksi denyut nadi dengan koreksi bit-shift (irValue >> 2) bebas overflow
 *     - SpO2 Maxim algorithm + AC/DC fallback terkalibrasi (offset -2 vs referensi)
 *     - Debounce kontak jari 1.5 detik & auto-scaling gelombang plethysmogram
 *  3. On-Device TinyML Inference (LightGBM via m2cgen):
 *     - 16 Fitur: HRV timing (Mean RR, SDNN, RMSSD, pNN50, SD1, SD2, rel_rmssd, cv_rr)
 *                 + Morfologi kompleks QRS (lebar QRS, deviasi ST, amplitudo R)
 *     - Model C murni dijalankan langsung pada ESP32 (<1 ms latensi, tanpa koneksi internet)
 *  4. Decision Logic Terintegrasi (Klinis Sesuai Bab III Draf TA):
 *     - NORMAL (SINUS)       : Model Normal + Laju 60–100 BPM
 *     - BRADIKARDIA (SINUS)  : Model Normal + Laju < 60 BPM
 *     - TAKIKARDIA (SINUS)   : Model Normal + Laju > 100 BPM
 *     - ARITMIA              : Model Aritmia + Laju 60–100 BPM
 *     - ARITMIA + BRADIKARDIA: Model Aritmia + Laju < 60 BPM (Kondisi Kritis)
 *     - ARITMIA + TAKIKARDIA : Model Aritmia + Laju > 100 BPM (Kondisi Kritis)
 *  5. Tampilan Antarmuka Medis Modern (Opsi A - Split Console):
 *     - Kiri  (304px): Sweep ECG Lead-II (grid standar EKG) + Plethysmogram PPG
 *     - Kanan (170px): Kartu HR (ECG) + Kartu Dual SpO2/PR + Kartu ARMOR Diagnosis
 *     - Bawah (480px): Footer real-time HRV metrics (Mean RR, SDNN, RMSSD, Latensi ML)
 * ==============================================================================================
 */

#include <Wire.h>
#include <SPI.h>
#include <TFT_eSPI.h>
#include "MAX30105.h"
#include "heartRate.h"
#include "spo2_algorithm.h"
#include "ArrhythmiaDetector.h"
#include "RawStreamFormat.h"

#include <WiFi.h>
// CATATAN: library WebServer.h bawaan ESP32 core 3.3.0 GAGAL kompilasi dgn
// toolchain esp-x32/2411 (error "'<expression error>' in namespace 'std' does
// not name a type" di WebServer.h:222, typedef ETagFunction -- bug upstream,
// sudah dicoba #include <FS.h> lebih dulu, TETAP gagal, karena WebServer.h
// SENDIRI sudah #include "FS.h" duluan di line 28-nya, jadi bukan soal urutan
// include). SOLUSI: pakai WiFiServer mentah + parsing HTTP manual (di bawah)
// -- lebih sedikit kode drpd WebServer.h utk 2 endpoint sederhana ini, dan
// tidak bergantung pada library yg bermasalah di versi core ini.

#include "soc/soc.h"
#include "soc/rtc_cntl_reg.h"
#include "esp_task_wdt.h"
#include "esp_system.h"      // esp_reset_reason()

// ══════════════════════════════════════════════════════════════════════════
// WiFi + HTTP SERVER — Pengiriman Data Uji 10 Subjek ke GUI Laptop (wireless,
// tanpa kabel Serial -- subjek bebas bergerak termasuk kondisi Pasca-Aktivitas).
// ESP32 jadi HTTP SERVER: GUI di laptop POLLING endpoint /latest tiap ~1 detik
// utk ambil hasil window TERAKHIR (JSON). Koneksi WiFi TIDAK BOLEH memblokir
// fungsi utama alat (ECG/PPG/layar/klasifikasi) -- kalau WiFi gagal/putus,
// device tetap jalan normal sbg monitor mandiri, cuma endpoint HTTP-nya kosong.
// ══════════════════════════════════════════════════════════════════════════
#include "wifi_secrets.h"   // WIFI_SSID & WIFI_PASSWORD; salin dari wifi_secrets.example.h (tidak ikut git)
#define WIFI_CONNECT_TIMEOUT_MS 15000UL   // jangan blokir setup() lebih dari ini
#define WIFI_RETRY_INTERVAL_MS  30000UL   // coba sambung ulang tiap 30s kalau putus

WiFiServer httpServer(80);
bool wifiConnected = false;
unsigned long lastWifiRetryMs = 0;

// Watchdog: kalau setup()/loop() macet total (mis. I2C wedge saat noise
// listrik dari charger laptop menyambar bus SDA/SCL di tengah transaksi),
// chip reset OTOMATIS setelah WDT_TIMEOUT_S detik -- daripada diam mentok
// selamanya di layar awal. Ini TIDAK mengubah tampilan/logika normal sama
// sekali, cuma jaring pengaman kalau ada hang yang di luar kendali kode ini
// (mis. di dalam library sensor pihak ketiga).
// Diturunkan dari 10 -> 4 detik (2026-10-01): kejadian live tertangkap lewat Serial
// menunjukkan loopTask macet ~19 detik (akibat hang I2C MAX30102, lihat catatan di
// initPpgSensor()) sebelum watchdog ini akhirnya memaksa reboot -- 4 detik memangkas
// durasi "freeze" yang dirasakan jauh lebih pendek tanpa risiko false-trigger (semua
// operasi normal di kode ini -- HTTP, redraw layar, I2C recovery -- selesai <1 detik).
#define WDT_TIMEOUT_S 4

// Stream sinyal MENTAH ke GUI lewat Serial (mode COM): satu baris "RAW,..." per sampel
// ECG (200 Hz) -- format di RawStreamFormat.h. Default MATI; GUI menyalakan dgn byte 'S'
// dan mematikan dgn 'X' (jadi Serial Monitor biasa & mode WiFi tidak kebanjiran).
// Baud 921600 (dulu 115200): 200 baris/dtk x ~40 byte = ~8 KB/s, di 115200 (maks ~11,5
// KB/s) terlalu mepet. Pasang Serial Monitor/GUI di 921600.
bool rawStream = false;
bool rawPpgFresh = false;   // sampel PPG baru sejak baris RAW terakhir
bool rawRPeak    = false;   // R-peak yg dipakai detektor sejak baris RAW terakhir
bool rawPpgBeat  = false;   // denyut PPG yg dipakai detektor sejak baris RAW terakhir

MAX30105 particleSensor;
TFT_eSPI  tft = TFT_eSPI();
ArrhythmiaDetector arrDet;   // On-device Arrhythmia Detector (16 fitur -> LightGBM)

// ══════════════════════════════════════════════════════════════════════════
// PIN HARDWARE
// ══════════════════════════════════════════════════════════════════════════
#define PIN_ECG   39
#define PIN_LOM   34
#define PIN_LOP   35
#define I2C_SDA   21
#define I2C_SCL   22

// ══════════════════════════════════════════════════════════════════════════
// LAYOUT LCD 480x320 LANDSCAPE — OPSI A (KONSOL TERPISAH)
// ══════════════════════════════════════════════════════════════════════════
#define LCD_W        480
#define LCD_H        320

// Header Bar
#define HDR_H        24

// Kolom Kiri: Gelombang Fisiologis (Lebar 304 px)
#define WAVE_W       304
#define ECG_PLOT_Y1  26
#define ECG_PLOT_H   150
#define ECG_PLOT_Y2  (ECG_PLOT_Y1 + ECG_PLOT_H - 1)
#define ECG_BASE_Y   (ECG_PLOT_Y1 + ECG_PLOT_H / 2)

#define PPG_PLOT_Y1  178
#define PPG_PLOT_H   118
#define PPG_PLOT_Y2  (PPG_PLOT_Y1 + PPG_PLOT_H - 1)
#define PPG_BASE_Y   (PPG_PLOT_Y1 + PPG_PLOT_H / 2)

#define CURSOR_W     8    // Lebar bilah hapus di depan sapuan gelombang

// Kolom Kanan: Parameter Vitals & Kartu Keputusan ARMOR (Lebar 169 px)
#define CARD_X       308
#define CARD_W       169

#define CARD_HR_Y    26
#define CARD_HR_H    74

#define CARD_SPO2_Y  103
#define CARD_SPO2_H  74

#define CARD_DIAG_Y  180
#define CARD_DIAG_H  116

// Footer Bar (Lebar Penuh 480 px)
#define FOOT_Y       298
#define FOOT_H       (LCD_H - FOOT_Y)

// ══════════════════════════════════════════════════════════════════════════
// PALET WARNA RGB565 (Medical High-Contrast Palette)
// ══════════════════════════════════════════════════════════════════════════
#define C_BG        0x0000   // Hitam murni
#define C_PANEL     0x0842   // Slate Navy gelap untuk latar kartu
#define C_PANEL_BG  0x0124   // Biru sangat gelap
#define C_WHITE     0xFFFF   // Putih bersih
#define C_ECG       0x07E0   // Hijau Neon Rumah Sakit (ECG Trace)
#define C_GREEN     0x07E0   // Hijau Normal
#define C_CYAN      0x07FF   // Cyan Terang (PPG & SpO2 Trace)
#define C_ORANGE    0xFD20   // Oranye Amber (Takikardia / Peringatan)
#define C_YELLOW    0xFFE0   // Kuning (Bradikardia / PR Pulse)
#define C_RED       0xF800   // Merah Terang (Aritmia Alarm / Leads Off)
#define C_CRIMSON   0x8000   // Merah Gelap (Background Alert)
#define C_MAGENTA   0xF81F   // Magenta (Kondisi Ganda Aritmia+Bradi)
#define C_CORAL     0xFA00   // Coral (Kondisi Ganda Aritmia+Taki)
#define C_PINK      0xFD14   // Pink (Ikon Jantung Normal)
#define C_LGREY     0xC618   // Abu-abu Terang
#define C_MGREY     0x8410   // Abu-abu Sedang
#define C_DGREY     0x2104   // Abu-abu Gelap (Garis batas/Grid)
#define C_GMAJ      0x6000   // Grid mayor EKG (5mm, merah gelap)
#define C_GMIN      0x2800   // Grid minor EKG (1mm, merah sangat halus)

// ══════════════════════════════════════════════════════════════════════════
// STATE & ENUM KEPUTUSAN ARMOR
// ══════════════════════════════════════════════════════════════════════════
enum ArmorDecisionState {
  STATE_LEADS_OFF,
  STATE_ANALYZING,
  STATE_NORMAL_SINUS,
  STATE_BRADYCARDIA_SINUS,
  STATE_TACHYCARDIA_SINUS,
  STATE_ARRHYTHMIA_NORMO,
  STATE_ARRHYTHMIA_BRADY,
  STATE_ARRHYTHMIA_TACHY,
  STATE_BRADYCARDIA_RATE,   // laju saja (ML belum ada hasil, mis. PPG belum terpasang)
  STATE_TACHYCARDIA_RATE
};

// ══════════════════════════════════════════════════════════════════════════
// SENSOR ECG (AD8232) — Sesuai Calib_ECG_AD8232.ino
// ══════════════════════════════════════════════════════════════════════════
#define SPS        200
#define SAMPLE_US  (1000000UL / SPS)
unsigned long lastEcgSampleUs = 0;

bool leadsOff = true;
int  settleN  = 0;
#define SETTLE_N  100   // 0.5 detik pada 200sps

// Dual DC Baseline Tracker: Lambat (Display utuh) & Cepat (Deteksi R-peak)
// RIWAYAT (2026-09-22): sempat dicoba naikkan DC_ALPHA ke ~0.0155 (~0.5Hz,
// standar klinis) + tambah low-pass EMG ~40Hz, dgn alasan menyamai
// bandwidth analog AD8232 (0.5-40Hz). SECARA TEORI masuk akal, tapi uji
// A/B LANGSUNG di board pada orang yg sama, berurutan, membuktikan itu
// memperburuk hasil:
//   Dengan filter digital tambahan : ARITMIA, probabilitas 0.45-0.86, HR 75-98
//   Tanpa filter digital (raw)     : NORMAL,  probabilitas 0.23-0.33, HR 73-77
// Penyebabnya BUKAN cutoff-nya salah -- tapi model LightGBM dilatih dari
// fitur MIT-BIH yg dihitung TANPA filter digital tambahan apa pun (lihat
// Training_LightGBM.ipynb, extract_features_from_rr/beat_morphology jalan
// langsung di p_signal mentah). Menambah filter di ESP32 menciptakan
// mismatch antara cara fitur real-time dihitung vs cara fitur training
// dihitung -- terutama st_level & lebar QRS jadi bergeser keluar dari
// distribusi training, memicu false-positive. KEPUTUSAN: DC_ALPHA
// dikembalikan ke nilai asli, TANPA low-pass EMG tambahan -- andalkan
// filter analog AD8232 saja, supaya sinyal yg diproses tetap sedekat
// mungkin dgn karakteristik data training.
float dcTracker      = 2048.0f;
const float DC_ALPHA = 0.003f;
float dcTrackerFast  = 2048.0f;
const float DC_ALPHA_FAST = 0.03f;

#define REFRACTORY_MS  400
float  peakThr    = 0;
bool   isAbove    = false;
unsigned long lastPeakMs = 0;
float  runMax = 0, runMin = 0;
float  runMaxDet = 0, runMinDet = 0;

#define RR_BUF 8
float  rrMs[RR_BUF] = {0};
int    rrIdx = 0, rrCnt = 0;
float  curBPM  = 0;
bool   hasData = false;

unsigned long dbgBeatCount = 0;
float dbgLastRR = -1;
float dbgLastInstantBpm = -1;
unsigned long beatFlashMs = 0;

int   waveX = 0;
int   prevY = ECG_BASE_Y;
float ampScale = 600.0f;
int   ecgLastRaw = 2048;
int   ecgLastAC  = 0;

// ══════════════════════════════════════════════════════════════════════════
// SENSOR PPG (MAX30102) — Sesuai Basic_MAX30102_NEW.ino
// ══════════════════════════════════════════════════════════════════════════
unsigned long lastGoodSampleTime = 0;
#define SENSOR_STALL_TIMEOUT 2000UL
byte sensorFailStreak = 0;
bool ppgSensorReady = false;

#define FINGER_THRESH_ON   36000UL
#define FINGER_THRESH_OFF  32000UL
bool fingerOn = false;
bool prevFingerOn = false;
unsigned long fingerLostTime = 0;

#define SPO2_OFFSET -2

#define PPG_RATE_SIZE 8
byte  ppgRates[PPG_RATE_SIZE] = {0};
byte  ppgRateSpot = 0;
byte  ppgBpmRateCount = 0;
long  lastPpgBeat = 0;
unsigned long ppgLastAcceptMs = 0;   // kapan terakhir kali pembacaan BPM PPG diterima
#define PPG_STALE_TIMEOUT_MS 4000UL  // reset gate plausibilitas kalau macet >4s (lihat processPpgSample)
float ppgSmoothedBpm = 0;
int   ppgBeatAvg = 0;
int   ppgBeatAvgHold = 0;
bool  ppgBpmEverValid = false;
unsigned long ppgBeatPulseTime = 0;
bool  isPpgBeatPulsing = false;

#define SPO2_BUF_SIZE 100
#define SLIDE_EVERY   25
uint32_t irBuffer[SPO2_BUF_SIZE];
uint32_t redBuffer[SPO2_BUF_SIZE];
int32_t  bufferLength = SPO2_BUF_SIZE;
int32_t  spo2Raw = 0;
int32_t  spo2Hold = 0;
float    smoothedSpo2 = 0;
int8_t   validSPO2 = 0;
bool     spo2EverValid = false;
int32_t  hrFromAlgo = 0;
int8_t   validHR = 0;
int      spo2SampleIdx = 0;
bool     spo2BufFull = false;
byte     downsampleCnt = 0;

long  ppgDbgLastDelta = -1;
float ppgDbgLastInstantBpm = -1;
unsigned long ppgDbgBeatFireCount = 0;
long  lastIrValue = 0, lastRedValue = 0;

const byte SENSOR_LED_BRIGHTNESS = 60;
const byte SENSOR_SAMPLE_AVERAGE = 4;
const byte SENSOR_LED_MODE       = 2;
const int  SENSOR_SAMPLE_RATE    = 400;
const int  SENSOR_PULSE_WIDTH    = 411;
const int  SENSOR_ADC_RANGE      = 16384;

double ppgMin = 999999.0, ppgMax = -999999.0;
#define PPG_SCALE_DECAY 0.015
int ppgWaveX = 0;

// ══════════════════════════════════════════════════════════════════════════
// PROTOTIPE FUNGSI
// ══════════════════════════════════════════════════════════════════════════
void processEcgSample();
void processPpgSample();
void insertRR(float rr);
float calcBPM();
void plotEcgPoint(int newY);
void restoreEcgCol(int x);
void plotPpgPoint(int newY);
void restorePpgCol(int x);
void updateScalePpg(double val, double &mn, double &mx);
int16_t toYPpg(double val, double mn, double mx, int yTop, int yBot);
void resetOximeterState();

void drawHeader();
void drawEcgGrid();
void drawPpgGrid();
void drawCardFrames();
void updateDisplayValues();
void drawHeartIcon(int cx, int cy, bool pulse);
ArmorDecisionState evaluateDecision(bool leadsOff, bool hasData, float bpm, bool hasMl, bool isArrhythmia);
bool initPpgSensor(bool showError);
void i2cBusRecovery();
void connectWifi(bool blocking);
void handleHttpClients();
String buildLatestJson();
void drawWifiStatus();
void emitRawLine();

// ══════════════════════════════════════════════════════════════════════════
// SETUP
// ══════════════════════════════════════════════════════════════════════════
void setup() {
  WRITE_PERI_REG(RTC_CNTL_BROWN_OUT_REG, 0);  // Matikan brownout detector ESP32

  // Aktifkan watchdog SEDINI mungkin -- lindungi seluruh sisa setup() juga
  // (termasuk inisialisasi I2C MAX30102 yang paling rawan macet kena noise).
  esp_task_wdt_config_t wdtConfig = {
    .timeout_ms = WDT_TIMEOUT_S * 1000,
    .idle_core_mask = 0,
    .trigger_panic = true   // panic -> auto-reboot chip, bukan cuma callback
  };
  esp_task_wdt_reconfigure(&wdtConfig);
  esp_task_wdt_add(NULL);   // daftarkan task setup()/loop() saat ini

  Serial.setTxBufferSize(4096);   // HARUS sebelum begin(); penampung agar burst tidak memblokir loop()
  Serial.begin(921600);
  delay(150);

  // ── 1. Inisialisasi ADC ECG AD8232 ───────────────────────────────────
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);
  pinMode(PIN_LOM, INPUT);
  pinMode(PIN_LOP, INPUT);

  // ── 2. Inisialisasi Layar TFT ILI9488 ─────────────────────────────────
  tft.init();
  tft.setRotation(1);
  tft.fillScreen(C_BG);

  // Splash Screen ARMOR
  tft.fillRoundRect(80, 80, 320, 160, 10, C_PANEL);
  tft.drawRoundRect(80, 80, 320, 160, 10, C_CYAN);
  tft.setTextColor(C_CYAN, C_PANEL);
  tft.drawCentreString("ARMOR", 240, 95, 4);
  tft.setTextColor(C_WHITE, C_PANEL);
  tft.drawCentreString("Aritmia Monitoring System", 240, 130, 2);
  tft.setTextColor(C_GREEN, C_PANEL);
  tft.drawCentreString("Pemantauan Irama Jantung Mandiri", 240, 155, 2);
  tft.setTextColor(C_LGREY, C_PANEL);
  tft.drawCentreString("Menghubungkan sensor AD8232 & MAX30102...", 240, 190, 1);
  tft.drawFastHLine(120, 215, 240, C_DGREY);
  tft.setTextColor(C_YELLOW, C_PANEL);
  tft.drawCentreString("Institut Teknologi Sumatera", 240, 220, 1);
  delay(1200);

  // ── 3. Inisialisasi Sensor PPG MAX30102 ────────────────────────────────
  ppgSensorReady = initPpgSensor(false);
  if (!ppgSensorReady) {
    Serial.println(F("[PERINGATAN] MAX30102 gagal init - sistem lanjut mode ECG-only."));
  }

  // ── 4. Inisialisasi Detektor Aritmia LightGBM ─────────────────────────
  arrDet.begin((float)SPS);   // 200 Hz sampling rate

  // WiFi dimulai setelah layar utama tampil (non-blocking).

  dcTracker = 2048.0f;
  dcTrackerFast = 2048.0f;
  waveX = 0;
  prevY = ECG_BASE_Y;
  ppgWaveX = 0;

  // ── 5. Gambar Tampilan Awal Antarmuka ARMOR (Opsi A) ──────────────────
  tft.fillScreen(C_BG);
  drawHeader();
  drawEcgGrid();
  drawPpgGrid();
  drawCardFrames();
  updateDisplayValues();

  // Mulai koneksi WiFi setelah UI siap. Tidak menunggu hasil koneksi di setup().
  connectWifi(false);
  httpServer.begin();

  lastEcgSampleUs = micros();

  Serial.println(F("================================================================="));
  Serial.println(F("  ARMOR — ARITMIA MONITORING SYSTEM (AD8232 + MAX30102 + LightGBM)"));
  Serial.println(F("================================================================="));
  if (wifiConnected) {
    Serial.printf("[WIFI] Terhubung ke \"%s\", IP: %s -- GUI akses http://%s/latest\n",
                  WIFI_SSID, WiFi.localIP().toString().c_str(), WiFi.localIP().toString().c_str());
  } else {
    Serial.println(F("[WIFI] GAGAL terhubung -- device jalan mandiri (data tidak terkirim ke GUI)."));
  }
  {
    // Penyebab reset terakhir -- supaya reboot berulang (WDT/panic/dll) terbaca jelas di log.
    esp_reset_reason_t rr = esp_reset_reason();
    const char *why = rr == ESP_RST_POWERON ? "power-on" : rr == ESP_RST_EXT ? "tombol EN/DTR" :
                      rr == ESP_RST_SW ? "software" : rr == ESP_RST_PANIC ? "panic/crash" :
                      rr == ESP_RST_TASK_WDT ? "TASK-WDT (loop macet)" : rr == ESP_RST_INT_WDT ? "INT-WDT" :
                      rr == ESP_RST_WDT ? "WDT" : rr == ESP_RST_BROWNOUT ? "brownout" : "lain";
    Serial.printf("[BOOT] penyebab reset: %s (%d)\n", why, (int)rr);
  }
  Serial.println("ecgRaw,ecgAC,ecgBPM,leadsOff,ppgIR,ppgRed,ppgBPM,spo2,fingerOn,arrhythmia,prob");
}

// ══════════════════════════════════════════════════════════════════════════
// LOOP UTAMA — Non-Blocking Real-Time Multi-Tasking
// ══════════════════════════════════════════════════════════════════════════
void loop() {
  unsigned long nowUs = micros();
  unsigned long nowMs = millis();

  // Beri makan watchdog tiap iterasi (loop berjalan ratusan Hz, jauh di bawah
  // WDT_TIMEOUT_S -- operasi normal tidak akan pernah memicu reset).
  esp_task_wdt_reset();

  // ── 1. ECG Sampling @ 200 Hz (Tiap 5000 µs) ───────────────────────────
  if (nowUs - lastEcgSampleUs >= SAMPLE_US) {
    // Jadwal TETAP (+=), bukan "lastEcgSampleUs = nowUs": kalau satu iterasi loop terlambat
    // (I2C PPG, TFT, WiFi), sampel berikutnya langsung menyusul alih-alih waktu yg terlambat
    // "hilang" -- laju efektif tetap 200 Hz. Resync kalau ketinggalan > 50 ms (mis. WiFi.begin).
    lastEcgSampleUs += SAMPLE_US;
    if (nowUs - lastEcgSampleUs >= 10UL * SAMPLE_US) lastEcgSampleUs = nowUs;
    processEcgSample();
    if (rawStream) emitRawLine();
  }

  // ── 2. PPG Sampling @ 100 Hz (Tiap 10 ms) ─────────────────────────────
  static unsigned long lastPpgSampleTime = 0;
  if (ppgSensorReady && (nowMs - lastPpgSampleTime >= 10)) {
    lastPpgSampleTime = nowMs;
    processPpgSample();
  }
  // Sensor PPG gagal init (kabel lepas sesaat, sensor belum siap) JANGAN mati sampai reboot:
  // coba lagi tiap 5 dtk. Satu percobaan gagal ~puluhan ms; ECG menyusul lewat jadwal tetap.
  static unsigned long lastPpgInitTry = 0;
  if (!ppgSensorReady && nowMs - lastPpgInitTry >= 5000) {
    lastPpgInitTry = nowMs;
    ppgSensorReady = initPpgSensor(false);
    if (ppgSensorReady) {
      resetOximeterState();
      fingerOn = false;
      Serial.println(F("[PPG] MAX30102 terdeteksi kembali -- PPG aktif."));
    }
  }

  // ── 3. TinyML Arrhythmia Detector Update (Window 10s, Step 5s) ────────
  arrDet.update(nowMs);

  // ── 3a. Layani HTTP Server (non-blocking) & coba sambung ulang WiFi kalau
  // putus -- NON-BLOCKING (interval, bukan retry loop) supaya tidak pernah
  // menghentikan akuisisi ECG/PPG di atas walau WiFi bermasalah di lapangan.
  if (WiFi.status() == WL_CONNECTED) {
    if (!wifiConnected) {
      wifiConnected = true;
      Serial.printf("[WIFI] Terhubung, IP: %s\n", WiFi.localIP().toString().c_str());
      drawWifiStatus();
    }
    handleHttpClients();
  } else {
    if (wifiConnected) {
      wifiConnected = false;
      drawWifiStatus();
    }
    if (nowMs - lastWifiRetryMs >= WIFI_RETRY_INTERVAL_MS) {
      lastWifiRetryMs = nowMs;
      connectWifi(false);   // retry tanpa menghentikan akuisisi ECG/PPG
    }
  }

  // ── 3a'. Perintah dari GUI lewat Serial (mode COM): 'R' = kosongkan riwayat
  // klasifikasi (voting-mayoritas 11 window), setara endpoint HTTP /reset di mode
  // WiFi. Tanpa ini, mode COM tidak punya cara mereset smoothing antar kondisi
  // dan bias kondisi sebelumnya (mis. habis "lari") kebawa ke kondisi berikutnya.
  // Cuma membaca byte yg sudah ada di buffer (non-blocking), tidak mengganggu 200Hz.
  // 'S' / 'X' = nyalakan / matikan stream sinyal mentah (baris "RAW,...", lihat
  // RawStreamFormat.h). GUI mengirim ulang 'S' selama belum ada baris RAW masuk, jadi
  // stream otomatis pulih setelah alat reboot (WDT) -- default setelah boot = MATI.
  while (Serial.available() > 0) {
    int cmd = Serial.read();
    if (cmd == 'R') {
      arrDet.begin((float)SPS);
      Serial.println(F("RESET_OK"));
    } else if (cmd == 'S' && !rawStream) {
      rawStream = true;
      Serial.println(F("RAW_ON"));
    } else if (cmd == 'X' && rawStream) {
      rawStream = false;
      Serial.println(F("RAW_OFF"));
    }
  }

  // ── 3b. Logging PER-WINDOW ke Serial (dipakai skrip logger_pengujian_subjek.py
  // di laptop utk pengujian 10 subjek -- TIDAK pakai SD card, disimpan langsung
  // ke laptop lewat kabel USB/Serial). Satu baris "WINDOW,..." tiap kali inferensi
  // window baru selesai (~tiap STEP_MS=5000ms), beda dari log telemetri mentah
  // tiap 50ms di blok 5 di bawah. Kolom: timestamp_ms,verdict,prob,beat_count,
  // bpm_ecg,cv_rr,r_amp_mean,qrs_width_mean,qrs_width_std,st_level_mean,
  // st_level_std,bpm_ppg,rmssd_ppg -- subject_id/kondisi/ref_hr/ref_spo2 DITAMBAHKAN
  // oleh skrip logger di laptop (operator input), bukan oleh firmware.
  static unsigned long prevLoggedInferMs = 0;
  if (arrDet.hasResult() && arrDet.lastInferenceMs() != prevLoggedInferMs) {
    prevLoggedInferMs = arrDet.lastInferenceMs();
    double f[8];
    arrDet.getLastRawFeatures(f);  // urutan: cv_rr,r_amp_mean,qrs_width_mean,
                                    // qrs_width_std,st_level_mean,st_level_std,
                                    // bpm_ppg,rmssd_ppg (lihat scaler_params.h)
    Serial.printf("WINDOW,%lu,%d,%.4f,%d,%d,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f\n",
                  prevLoggedInferMs,
                  arrDet.isArrhythmia() ? 1 : 0,
                  arrDet.lastProbability(),
                  arrDet.beatsInWindow(),
                  hasData ? (int)lroundf(curBPM) : 0,
                  f[0], f[1], f[2], f[3], f[4], f[5], f[6], f[7]);
  }

  // ── 4. Refresh Antarmuka LCD (Tiap 100 ms, Anti-Flicker Dirty Flag) ───
  static unsigned long lastDispTime = 0;
  if (nowMs - lastDispTime >= 100) {
    lastDispTime = nowMs;
    updateDisplayValues();
  }

  // ── 4a. Status WiFi/IP di Header (Tiap 1s, dirty-flag) ────────────────
  static unsigned long lastWifiDispTime = 0;
  if (nowMs - lastWifiDispTime >= 1000) {
    lastWifiDispTime = nowMs;
    drawWifiStatus();
  }

  // ── 5. Logging Data Serial CSV (Tiap 50 ms) ───────────────────────────
  static unsigned long lastSerialTime = 0;
  if (nowMs - lastSerialTime >= 50) {
    lastSerialTime = nowMs;
    Serial.printf("%d,%d,%d,%d,%ld,%ld,%d,%d,%d,%d,%.2f\n",
                  ecgLastRaw, ecgLastAC, hasData ? (int)lroundf(curBPM) : 0, leadsOff ? 1 : 0,
                  lastIrValue, lastRedValue,
                  fingerOn ? ppgBeatAvgHold : 0,
                  fingerOn ? (int)spo2Hold : 0,
                  fingerOn ? 1 : 0,
                  arrDet.hasResult() && arrDet.isArrhythmia() ? 1 : 0,
                  arrDet.lastProbability());
  }

  yield();
}

// Satu baris sampel mentah per tick ECG (200 Hz) ke Serial. TIDAK PERNAH memblokir:
// kalau buffer TX penuh (mis. GUI berhenti membaca), baris ini DIBUANG (terlihat sbg
// lubang di kolom ms) -- jauh lebih murah daripada loop() macet lalu WDT reboot.
void emitRawLine() {
  char buf[96];
  int n = formatRawLine(buf, sizeof(buf), millis(), ecgLastRaw, ecgLastAC, leadsOff,
                        lastIrValue, lastRedValue, rawPpgFresh, rawRPeak, rawPpgBeat);
  rawPpgFresh = rawRPeak = rawPpgBeat = false;
  if (n > 0 && Serial.availableForWrite() >= n) {
    Serial.write((const uint8_t *)buf, (size_t)n);
  }
}

// ══════════════════════════════════════════════════════════════════════════
// I2C RECOVERY & SENSOR PPG SETUP
// ══════════════════════════════════════════════════════════════════════════
void i2cBusRecovery() {
  pinMode(I2C_SDA, INPUT_PULLUP);
  pinMode(I2C_SCL, OUTPUT);
  for (int i = 0; i < 9; i++) {
    digitalWrite(I2C_SCL, HIGH); delayMicroseconds(5);
    digitalWrite(I2C_SCL, LOW);  delayMicroseconds(5);
  }
  digitalWrite(I2C_SCL, HIGH);
  pinMode(I2C_SDA, INPUT);
  pinMode(I2C_SCL, INPUT);
  delay(10);
}

bool initPpgSensor(bool showError) {
  i2cBusRecovery();
  Wire.end();
  delay(20);
  // Clock I2C diturunkan dari 100kHz -> 50kHz (2026-10-01): ditemukan live lewat
  // Serial monitor bahwa MAX30102 sesekali NACK di tengah transaksi ("I2C hardware
  // NACK detected" dari driver ESP-IDF), lalu baca berikutnya macet total >10 detik
  // sampai watchdog software maksa reboot -- user melihat ini sbg "freeze lalu
  // reset". CATATAN 2026-10-02: penyebab sebenarnya KABEL sensor PPG yang robek/korslet
  // (SDA terukur tertahan LOW) -- perbaiki kabel, bukan kode. Juga: particleSensor.begin(...,
  // I2C_SPEED_STANDARD) di bawah memanggil Wire.setClock(100000) sehingga clock EFEKTIF
  // 100 kHz, bukan 50 kHz (perilaku yg sama dipakai di semua pengujian sejauh ini).
  Wire.begin(I2C_SDA, I2C_SCL, 50000);
  Wire.setTimeOut(50);

  if (!particleSensor.begin(Wire, I2C_SPEED_STANDARD)) {
    Serial.println(F("[ERROR] MAX30102 tidak terdeteksi di bus I2C."));
    return false;
  }

  particleSensor.setup(SENSOR_LED_BRIGHTNESS, SENSOR_SAMPLE_AVERAGE, SENSOR_LED_MODE,
                        SENSOR_SAMPLE_RATE, SENSOR_PULSE_WIDTH, SENSOR_ADC_RANGE);
  particleSensor.setPulseAmplitudeGreen(0);

  lastGoodSampleTime = millis();
  sensorFailStreak = 0;
  return true;
}

// ══════════════════════════════════════════════════════════════════════════
// WiFi & HTTP SERVER — Kirim Hasil Window ke GUI Laptop (Uji 10 Subjek)
// ══════════════════════════════════════════════════════════════════════════

// blocking=true (dipanggil sekali di setup()): tunggu maks WIFI_CONNECT_TIMEOUT_MS
// lalu lanjut APA PUN hasilnya -- tidak pernah menggantung selamanya.
// blocking=false (dipanggil dari loop() saat retry): satu percobaan connect lalu
// cek status LANGSUNG tanpa delay tambahan, supaya loop() tidak pernah berhenti lama.
void connectWifi(bool blocking) {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  if (blocking) {
    unsigned long t0 = millis();
    while (WiFi.status() != WL_CONNECTED && (millis() - t0) < WIFI_CONNECT_TIMEOUT_MS) {
      esp_task_wdt_reset();   // jangan biarkan watchdog reset chip saat nunggu WiFi
      delay(200);
    }
  }

  wifiConnected = (WiFi.status() == WL_CONNECTED);
  lastWifiRetryMs = millis();
}

// JSON hasil window TERAKHIR (dibaca arrDet apa adanya, tidak di-cache
// terpisah -- GUI yang mendeteksi "ini baris baru" via field ts_ms).
String buildLatestJson() {
  double f[8] = {0};
  arrDet.getLastRawFeatures(f);   // cv_rr,r_amp_mean,qrs_width_mean,qrs_width_std,
                                   // st_level_mean,st_level_std,bpm_ppg,rmssd_ppg
  char buf[420];
  snprintf(buf, sizeof(buf),
    "{\"has_result\":%s,\"ts_ms\":%lu,\"verdict\":%d,\"prob\":%.4f,\"beat_count\":%d,"
    "\"bpm_ecg\":%.2f,\"cv_rr\":%.4f,\"r_amp_mean\":%.4f,\"qrs_width_mean\":%.4f,"
    "\"qrs_width_std\":%.4f,\"st_level_mean\":%.4f,\"st_level_std\":%.4f,"
    "\"bpm_ppg\":%.4f,\"rmssd_ppg\":%.4f}",
    arrDet.hasResult() ? "true" : "false",
    arrDet.lastInferenceMs(),
    arrDet.isArrhythmia() ? 1 : 0,
    arrDet.lastProbability(),
    arrDet.beatsInWindow(),
    hasData ? curBPM : 0.0f,
    f[0], f[1], f[2], f[3], f[4], f[5], f[6], f[7]);
  return String(buf);
}

// Server HTTP minimal (WiFiServer mentah, BUKAN library WebServer.h -- lihat
// catatan di bagian atas file soal bug kompilasi WebServer.h di core ini).
// Menangani PERSIS 2 endpoint: GET /latest (JSON) & GET / (status teks utk
// verifikasi cepat lewat browser HP/laptop). Dipanggil tiap loop() TAPI cuma
// benar-benar melakukan apa pun kalau ada client yg sungguh connect (operasi
// murah saat idle -- httpServer.available() non-blocking).
void handleHttpClients() {
  WiFiClient client = httpServer.available();
  if (!client) return;

  // Tunggu baris request pertama masuk, maks 200ms -- GUI di laptop cuma
  // polling 1x/detik, jeda sekecil ini tidak mengganggu akuisisi 200Hz.
  unsigned long t0 = millis();
  while (client.connected() && !client.available() && (millis() - t0) < 200) {
    delay(1);
  }
  if (!client.available()) { client.stop(); return; }

  String reqLine = client.readStringUntil('\n');

  // Buang sisa header request (sampai baris kosong "\r" atau timeout singkat)
  // -- kita tidak perlu isinya, cuma perlu client-nya "bersih" sebelum dibalas.
  unsigned long t1 = millis();
  while (client.connected() && (millis() - t1) < 100) {
    if (client.available()) {
      String line = client.readStringUntil('\n');
      t1 = millis();
      if (line.length() <= 1) break;
    }
  }

  String body, contentType;
  if (reqLine.indexOf("GET /latest") >= 0) {
    body = buildLatestJson();
    contentType = "application/json";
  } else if (reqLine.indexOf("GET /reset") >= 0) {
    // Dipanggil GUI setiap kali operator ganti Subjek/Kondisi (lihat
    // logger_pengujian_subjek.py). Tanpa ini, smoothBuf_ (voting mayoritas 11
    // window terakhir, lihat ArrhythmiaDetector.cpp) MEMBAWA riwayat dari
    // kondisi SEBELUMNYA -- mis. habis "lari" (motion artifact tinggi, sering
    // verdict=1) langsung pindah ke "istirahat", beberapa window pertama
    // istirahat masih kebawa label aritmia dari sisa buffer lari sampai
    // ter-flush (~11 window/~55 detik). Ini pola yang cocok dgn temuan di data
    // S01: verdict stuck di 1 sepanjang segmen pendek. begin() cuma mereset
    // buffer software (ring/histori/smoothing), TIDAK sentuh sensor/WiFi/layar.
    arrDet.begin((float)SPS);
    body = "{\"status\":\"reset_ok\"}";
    contentType = "application/json";
  } else {
    body = "ARMOR ESP32 OK. WiFi: " + String(WIFI_SSID) + " | IP: " +
           WiFi.localIP().toString() + " | Lihat data: /latest";
    contentType = "text/plain";
  }

  client.print("HTTP/1.1 200 OK\r\n");
  client.print("Content-Type: " + contentType + "\r\n");
  client.print("Access-Control-Allow-Origin: *\r\n");
  client.print("Content-Length: " + String(body.length()) + "\r\n");
  client.print("Connection: close\r\n");
  client.print("\r\n");
  client.print(body);
  delay(1);
  client.stop();
}

// ══════════════════════════════════════════════════════════════════════════
// ECG: R-PEAK & BPM CALCULATOR (Calib_ECG_AD8232.ino)
// ══════════════════════════════════════════════════════════════════════════
void insertRR(float rr) {
  // Hanya lakukan interpolasi dropout jika interval sangat panjang (>1600ms, setara <37.5 BPM)
  // dan BPM sebelumnya sudah stabil serta fisiologis normal (45–130 BPM)
  if (rr > 1600.0f && curBPM >= 45.0f && curBPM <= 130.0f) {
    float expected = 60000.0f / curBPM;
    int n = (int)(rr / expected + 0.5f);
    if (n >= 2 && n <= 3) {
      float perBeat = rr / (float)n;
      if (fabs(perBeat - expected) < expected * 0.25f) {
        for (int i = 0; i < n; i++) {
          rrMs[rrIdx] = perBeat;
          rrIdx = (rrIdx + 1) % RR_BUF;
          if (rrCnt < RR_BUF) rrCnt++;
        }
        return;
      }
    }
  }
  // Alur normal: masukkan interval RR riil langsung ke buffer
  rrMs[rrIdx] = rr;
  rrIdx = (rrIdx + 1) % RR_BUF;
  if (rrCnt < RR_BUF) rrCnt++;
}

float calcBPM() {
  if (rrCnt < 3) return 0;
  int n = min(rrCnt, RR_BUF);
  float sum = 0;
  int valid = 0;
  float rough = 0;
  for (int i = 0; i < n; i++) rough += rrMs[i];
  rough /= n;
  for (int i = 0; i < n; i++) {
    if (rrMs[i] > 0 && fabs(rrMs[i] - rough) / rough < 0.40f) {
      sum += rrMs[i]; valid++;
    }
  }
  if (valid < 2) return 0;
  return 60000.0f / (sum / valid);
}

// ══════════════════════════════════════════════════════════════════════════
// ECG: PLOT SWEEP DENGAN GRID ELEKTROKARDIOGRAFI
// ══════════════════════════════════════════════════════════════════════════
void restoreEcgCol(int x) {
  bool majV = (x % 40 == 0);
  if (x % 8 == 0) {
    tft.drawFastVLine(x, ECG_PLOT_Y1, ECG_PLOT_H, majV ? C_GMAJ : C_GMIN);
  } else {
    for (int y = ECG_PLOT_Y1; y <= ECG_PLOT_Y2; y += 8) {
      bool majH = ((y - ECG_PLOT_Y1) % 40 == 0);
      tft.drawPixel(x, y, (majV || majH) ? C_GMAJ : C_GMIN);
    }
  }
}

void plotEcgPoint(int newY) {
  int cx = (waveX + CURSOR_W) % WAVE_W;
  tft.drawFastVLine(cx, ECG_PLOT_Y1, ECG_PLOT_H, C_BG);
  restoreEcgCol(cx);

  int y0 = constrain(prevY, ECG_PLOT_Y1, ECG_PLOT_Y2);
  int y1 = constrain(newY,  ECG_PLOT_Y1, ECG_PLOT_Y2);
  if (y1 >= y0) tft.drawFastVLine(waveX, y0, y1 - y0 + 1, C_ECG);
  else          tft.drawFastVLine(waveX, y1, y0 - y1 + 1, C_ECG);

  prevY = y1;
  waveX = (waveX + 1) % WAVE_W;
}

// ══════════════════════════════════════════════════════════════════════════
// ECG: PROSES SAMPEL REAL-TIME (AD8232)
// ══════════════════════════════════════════════════════════════════════════
void processEcgSample() {
  unsigned long nowMs = millis();

  leadsOff = (digitalRead(PIN_LOP) == HIGH || digitalRead(PIN_LOM) == HIGH);
  int raw = analogRead(PIN_ECG);
  ecgLastRaw = raw;

  if (leadsOff) {
    dcTracker = 2048.0f;
    dcTrackerFast = 2048.0f;
    settleN = 0;
    ecgLastAC = 0;
    arrDet.onLeadsOff();
    plotEcgPoint(ECG_BASE_Y);
    return;
  }

  if (settleN < SETTLE_N) {
    settleN++;
    dcTracker = (float)raw;
    dcTrackerFast = (float)raw;
    plotEcgPoint(ECG_BASE_Y);
    return;
  }

  // TIDAK ADA filter digital tambahan (lihat catatan panjang di deklarasi
  // DC_ALPHA di atas) -- andalkan filter analog AD8232 saja, supaya sinyal
  // yg diproses tetap sedekat mungkin dgn karakteristik data training MIT-BIH.

  // Baseline lambat (Display PQRST utuh)
  dcTracker += DC_ALPHA * ((float)raw - dcTracker);
  float acSignal = (float)raw - dcTracker;
  ecgLastAC = (int)acSignal;
  arrDet.onEcgSample(acSignal);   // Input sampel AC ke ekstraksi morfologi TinyML

  // Baseline cepat (Deteksi R-peak saja)
  dcTrackerFast += DC_ALPHA_FAST * ((float)raw - dcTrackerFast);
  float acSignalDet = (float)raw - dcTrackerFast;

  // Auto amplitude scaling
  if (acSignal > runMax) runMax = acSignal; else runMax *= 0.9999f;
  if (acSignal < runMin) runMin = acSignal; else runMin *= 0.9999f;
  float pp = runMax - runMin;
  if (pp > 100.0f) {
    float target = pp / 0.70f;
    ampScale += 0.01f * (target - ampScale);
  }

  float halfH = (float)(ECG_PLOT_H / 2);
  int plotY = ECG_BASE_Y - (int)((acSignal / ampScale) * halfH * 2.0f);
  plotY = constrain(plotY, ECG_PLOT_Y1, ECG_PLOT_Y2);
  plotEcgPoint(plotY);

  // Envelope decay 0.998
  if (acSignalDet > runMaxDet) runMaxDet = acSignalDet; else runMaxDet *= 0.998f;
  if (acSignalDet < runMinDet) runMinDet = acSignalDet; else runMinDet *= 0.998f;

  float ppDet = runMaxDet - runMinDet;
  peakThr = runMinDet + 0.60f * ppDet;

  bool aboveNow = (acSignalDet > peakThr) && (ppDet > 150.0f);
  if (aboveNow && !isAbove && (nowMs - lastPeakMs) > REFRACTORY_MS) {
    beatFlashMs = nowMs;
    dbgBeatCount++;
    if (lastPeakMs > 0) {
      float rr = (float)(nowMs - lastPeakMs);
      dbgLastRR = rr;
      dbgLastInstantBpm = 60000.0f / rr;
      if (rr >= REFRACTORY_MS && rr <= 3600) {
        arrDet.onRPeak(rr);   // Kirim R-R mentah ke detektor aritmia
        rawRPeak = true;      // tandai di stream mentah: R-peak INI yg dipakai detektor
        insertRR(rr);
        float bpm = calcBPM();
        if (bpm > 30 && bpm < 200) {
          curBPM = bpm;
          hasData = true;
        }
      }
    }
    lastPeakMs = nowMs;
  }
  isAbove = aboveNow;
}

// ══════════════════════════════════════════════════════════════════════════
// PPG: AUTO-SCALE & PLOT PLETHYSMOGRAM
// ══════════════════════════════════════════════════════════════════════════
void updateScalePpg(double val, double &mn, double &mx) {
  if (isnan(val) || isinf(val)) return;
  if (mn > 500000.0 || mx < -500000.0) { mn = val - 500.0; mx = val + 500.0; return; }
  if (val > mx) mx = val;
  if (val < mn) mn = val;
  mn += (val - mn) * PPG_SCALE_DECAY;
  mx -= (mx - val) * PPG_SCALE_DECAY;
  double span = mx - mn;
  if (span < 500.0) { double mid = (mn + mx) / 2.0; mn = mid - 250.0; mx = mid + 250.0; }
}

int16_t toYPpg(double val, double mn, double mx, int yTop, int yBot) {
  if (isnan(val) || isinf(val) || mx <= mn + 1.0) return (yTop + yBot) / 2;
  double norm = constrain((val - mn) / (mx - mn), 0.0, 1.0);
  return (int16_t)constrain(yBot - 2 - (int)(norm * (yBot - yTop - 4)), yTop + 2, yBot - 2);
}

void restorePpgCol(int x) {
  for (int y = PPG_PLOT_Y1; y <= PPG_PLOT_Y2; y += 14) {
    tft.drawPixel(x, y, C_DGREY);
  }
}

void plotPpgPoint(int newY) {
  int cx = (ppgWaveX + CURSOR_W) % WAVE_W;
  tft.drawFastVLine(cx, PPG_PLOT_Y1, PPG_PLOT_H, C_BG);
  restorePpgCol(cx);

  static int prevPpgY = PPG_BASE_Y;
  int y0 = constrain(prevPpgY, PPG_PLOT_Y1, PPG_PLOT_Y2);
  int y1 = constrain(newY,     PPG_PLOT_Y1, PPG_PLOT_Y2);
  if (y1 >= y0) tft.drawFastVLine(ppgWaveX, y0, y1 - y0 + 1, C_CYAN);
  else          tft.drawFastVLine(ppgWaveX, y1, y0 - y1 + 1, C_CYAN);

  prevPpgY = y1;
  ppgWaveX = (ppgWaveX + 1) % WAVE_W;
}

void resetOximeterState() {
  ppgBeatAvg = 0; ppgBeatAvgHold = 0; ppgSmoothedBpm = 0;
  lastPpgBeat = 0; ppgBpmEverValid = false;
  for (byte x = 0; x < PPG_RATE_SIZE; x++) ppgRates[x] = 0;
  ppgRateSpot = 0; ppgBpmRateCount = 0;
  ppgLastAcceptMs = 0;

  spo2SampleIdx = 0; spo2BufFull = false; spo2Raw = 0; spo2Hold = 0;
  smoothedSpo2 = 0; validSPO2 = 0; spo2EverValid = false;
  hrFromAlgo = 0; validHR = 0; downsampleCnt = 0;

  ppgMin = 999999.0; ppgMax = -999999.0;
  ppgDbgLastDelta = -1;
  ppgDbgLastInstantBpm = -1;
  ppgDbgBeatFireCount = 0;
}

float calculateRatioSpO2(uint32_t *irBuf, uint32_t *redBuf, int len) {
  if (len < 40) return 0.0f;
  double sumIR = 0, sumRed = 0;
  uint32_t minIR = 0xFFFFFFFF, maxIR = 0;
  uint32_t minRed = 0xFFFFFFFF, maxRed = 0;
  for (int i = 0; i < len; i++) {
    sumIR += irBuf[i]; sumRed += redBuf[i];
    if (irBuf[i] < minIR) minIR = irBuf[i];
    if (irBuf[i] > maxIR) maxIR = irBuf[i];
    if (redBuf[i] < minRed) minRed = redBuf[i];
    if (redBuf[i] > maxRed) maxRed = redBuf[i];
  }
  double dcIRv = sumIR / len, dcRedv = sumRed / len;
  double acIRv = (double)(maxIR - minIR), acRedv = (double)(maxRed - minRed);
  if (dcIRv < 1000.0 || dcRedv < 1000.0 || acIRv < 30.0) return 0.0f;
  double R = (acRedv / dcRedv) / (acIRv / dcIRv);
  double sp = -23.3 * (R - 0.4) + 100.0;
  if (sp >= 70.0 && sp <= 100.0) return (float)sp;
  return 0.0f;
}

// ══════════════════════════════════════════════════════════════════════════
// PPG: PROSES SAMPEL REAL-TIME (MAX30102)
// ══════════════════════════════════════════════════════════════════════════
// Baca FIFO MAX30102 TANPA memblokir. SparkFun getIR()/getRed() menunggu (delay(1) berulang,
// sampai 250 ms) sampai ada sampel BARU -- getRed() setelah getIR() selalu menunggu sampel
// berikutnya (~10 ms pada 100 Hz), jadi satu panggilan ~10-20 ms dan loop() (termasuk sampling
// ECG 200 Hz) hanya berputar ~50 Hz. Diukur di alat: ECG 50.0 Hz, telemetri tiap 60 ms.
// Sekarang: check() sekali, proses semua sampel baru yg ada, selesai kalau tidak ada.
void processPpgValues(long irValue, long redValue);

// Pemulihan PPG (sensor berhenti/kabel lepas). Dibatasi 1x per detik: tanpa ini, sensor yg mati
// memicu re-init beruntun puluhan kali/detik -> loop() (dan ECG) tersendat. Gagal init ->
// ppgSensorReady=false -> loop() mencoba lagi tiap 5 dtk.
void ppgFault(const __FlashStringHelper *why) {
  static unsigned long lastMs = 0;
  unsigned long now = millis();
  if (now - lastMs < 1000) return;
  lastMs = now;
  Serial.println(why);
  ppgSensorReady = initPpgSensor(false);
  resetOximeterState();
  fingerOn = false;
  if (!ppgSensorReady) { lastIrValue = 0; lastRedValue = 0; }
}

void processPpgSample() {
  unsigned long now = millis();

  if (particleSensor.check() == 0) {
    // Tidak ada sampel baru. Sensor yg berhenti menghasilkan data -> init ulang.
    if (now - lastGoodSampleTime > SENSOR_STALL_TIMEOUT) {
      ppgFault(F("[WARN] MAX30102 stall >2s, recovery I2C + re-init..."));
    }
    return;
  }
  while (particleSensor.available()) {
    long ir  = (long)particleSensor.getFIFOIR();
    long red = (long)particleSensor.getFIFORed();
    particleSensor.nextSample();
    processPpgValues(ir, red);
  }
}

void processPpgValues(long irValue, long redValue) {
  unsigned long now = millis();

  lastIrValue  = irValue;
  lastRedValue = redValue;
  rawPpgFresh  = true;   // sampel PPG baru -- ditandai di baris RAW berikutnya

  if (irValue != 0 || redValue != 0) {
    lastGoodSampleTime = now;
    sensorFailStreak = 0;
  } else if (now - lastGoodSampleTime > SENSOR_STALL_TIMEOUT) {
    ppgFault(F("[WARN] MAX30102 mengirim 0 terus >2s, recovery I2C + re-init..."));
    return;
  }

  bool rawPresent = ((uint32_t)irValue >= FINGER_THRESH_OFF);
  if (rawPresent) {
    fingerLostTime = 0;
    if (!fingerOn && (uint32_t)irValue >= FINGER_THRESH_ON) fingerOn = true;
  } else if (fingerOn) {
    if (fingerLostTime == 0) fingerLostTime = now;
    if (now - fingerLostTime > 1500) {
      fingerOn = false;
      resetOximeterState();
    }
  }
  prevFingerOn = fingerOn;

  int16_t newPpgY;
  int ppgMidY = PPG_BASE_Y;

  if (fingerOn) {
    // >>2 WAJIB mencegah overflow int16_t di dalam library heartRate.h
    if (checkForBeat(irValue >> 2) == true) {
      long delta = now - lastPpgBeat;
      lastPpgBeat = now;
      ppgDbgBeatFireCount++;
      ppgDbgLastDelta = delta;

      if (delta >= 350 && delta <= 1500) {
        // Kirim interval P-P ASLI (dari sensor MAX30102 fisik, checkForBeat SparkFun)
        // ke detektor aritmia -- gate fisiologis 350-1500ms (40-171bpm) SAMA dgn yg
        // sudah dipakai utk tampilan BPM PPG di bawah, TANPA gate "plausible" tambahan
        // (agar variabilitas beat-ke-beat asli tetap terekam utk rmssd_ppg, bukan
        // versi yg sudah di-smoothing utk display). Model butuh >=4 interval PPG dlm
        // window 10s TERAKHIR (lihat ArrhythmiaDetector::runInference_) -- kalau jari
        // lepas dari sensor PPG cukup lama, inferensi otomatis berhenti sampai jari
        // terpasang lagi & riwayat PPG terisi ulang (BUKAN bug, ini sesuai desain
        // model fusion ECG+PPG yg butuh kedua modalitas).
        arrDet.onPPGBeat((float)delta);
        rawPpgBeat = true;   // tandai di stream mentah: denyut PPG INI yg dipakai detektor

        ppgBeatPulseTime = now;
        float instantBpm = 60000.0f / (float)delta;
        ppgDbgLastInstantBpm = instantBpm;

        if (instantBpm >= 45.0f && instantBpm <= 180.0f) {
          bool plausible = (ppgBpmRateCount == 0) || (abs((int)instantBpm - ppgBeatAvgHold) <= 20);
          if (plausible) {
            ppgRates[ppgRateSpot++] = (byte)round(instantBpm);
            ppgRateSpot %= PPG_RATE_SIZE;
            if (ppgBpmRateCount < PPG_RATE_SIZE) ppgBpmRateCount++;

            int sum = 0;
            for (byte x = 0; x < ppgBpmRateCount; x++) sum += ppgRates[x];
            int rawAvg = sum / ppgBpmRateCount;

            if (ppgSmoothedBpm < 1.0f) ppgSmoothedBpm = (float)rawAvg;
            else ppgSmoothedBpm = 0.70f * ppgSmoothedBpm + 0.30f * (float)rawAvg;

            ppgBeatAvg = (int)round(ppgSmoothedBpm);
            ppgBeatAvgHold = ppgBeatAvg;
            ppgBpmEverValid = true;
            ppgLastAcceptMs = now;
          }
        }
      }
    }

    // Gate plausibilitas (delta>20bpm ditolak) bisa membuat ppgBeatAvgHold
    // "nyangkut" permanen di nilai lama kalau detak sebenarnya berubah besar
    // (mis. dari noise transien) -- karena setiap pembacaan baru yang BENAR
    // pun ikut ditolak selama masih beda >20 dari nilai lama yang salah itu.
    // Kalau tidak ada pembacaan yang DITERIMA selama >4s padahal jari masih
    // nempel, buka ulang gate-nya (ppgBpmRateCount=0 membuat plausible=true
    // tanpa syarat utk detak berikutnya) supaya bisa pulih sendiri.
    if (ppgBpmEverValid && ppgLastAcceptMs > 0 && (now - ppgLastAcceptMs > PPG_STALE_TIMEOUT_MS)) {
      ppgBpmRateCount = 0;
      ppgRateSpot = 0;
      ppgLastAcceptMs = now;   // cegah reset berulang tiap loop sambil menunggu detak berikutnya
    }

    downsampleCnt++;
    if (downsampleCnt >= 4) {
      downsampleCnt = 0;
      irBuffer[spo2SampleIdx]  = (uint32_t)irValue;
      redBuffer[spo2SampleIdx] = (uint32_t)redValue;
      spo2SampleIdx++;

      if (spo2SampleIdx >= SPO2_BUF_SIZE) {
        int32_t newSpo2 = spo2Raw;
        int8_t  newValid = 0, newValidHR = 0;
        int32_t newHR = 0;

        maxim_heart_rate_and_oxygen_saturation(
          irBuffer, bufferLength, redBuffer, &newSpo2, &newValid, &newHR, &newValidHR);

        spo2BufFull = true;
        int calculatedSpo2 = 0;

        if (newValid == 1 && newSpo2 >= 70 && newSpo2 <= 100) {
          calculatedSpo2 = newSpo2;
        } else {
          float ratioSp = calculateRatioSpO2(irBuffer, redBuffer, SPO2_BUF_SIZE);
          if (ratioSp >= 70.0f && ratioSp <= 100.0f) calculatedSpo2 = (int)round(ratioSp);
        }

        if (calculatedSpo2 >= 70 && calculatedSpo2 <= 100) {
          int targetSpo2 = constrain(calculatedSpo2 + SPO2_OFFSET, 80, 100);
          if (smoothedSpo2 < 1.0f) smoothedSpo2 = (float)targetSpo2;
          else smoothedSpo2 = 0.85f * smoothedSpo2 + 0.15f * (float)targetSpo2;

          spo2Hold = (int32_t)round(smoothedSpo2);
          validSPO2 = 1;
          spo2EverValid = true;
        }

        for (byte i = SLIDE_EVERY; i < SPO2_BUF_SIZE; i++) {
          irBuffer[i - SLIDE_EVERY]  = irBuffer[i];
          redBuffer[i - SLIDE_EVERY] = redBuffer[i];
        }
        spo2SampleIdx = SPO2_BUF_SIZE - SLIDE_EVERY;
      }
    }

    updateScalePpg((double)irValue, ppgMin, ppgMax);
    newPpgY = toYPpg((double)irValue, ppgMin, ppgMax, PPG_PLOT_Y1, PPG_PLOT_Y2);
  } else {
    newPpgY = ppgMidY;
  }
  plotPpgPoint(newPpgY);
}

// ══════════════════════════════════════════════════════════════════════════
// DECISION LOGIC ARMOR: EVALUASI KLINIS KOMBINASI ML & RULE-BASED RATE
// ══════════════════════════════════════════════════════════════════════════
ArmorDecisionState evaluateDecision(bool leadsOff, bool hasData, float bpm, bool hasMl, bool isArrhythmia) {
  if (leadsOff) return STATE_LEADS_OFF;
  if (!hasData) return STATE_ANALYZING;
  if (!hasMl) {
    // ML butuh >= 4 interval PPG (ArrhythmiaDetector.cpp), jadi tanpa jari tak pernah ada hasil.
    // Kelas laju hanya soal ambang BPM ECG, tidak perlu ML. Normal (60-100) tetap "MEMERIKSA":
    // keteraturan irama tak bisa dinyatakan tanpa ML.
    if (bpm < 60.0f) return STATE_BRADYCARDIA_RATE;
    if (bpm > 100.0f) return STATE_TACHYCARDIA_RATE;
    return STATE_ANALYZING;
  }

  if (isArrhythmia) {
    if (bpm < 60.0f) return STATE_ARRHYTHMIA_BRADY;
    else if (bpm > 100.0f) return STATE_ARRHYTHMIA_TACHY;
    else return STATE_ARRHYTHMIA_NORMO;
  } else {
    if (bpm < 60.0f) return STATE_BRADYCARDIA_SINUS;
    else if (bpm > 100.0f) return STATE_TACHYCARDIA_SINUS;
    else return STATE_NORMAL_SINUS;
  }
}

// ══════════════════════════════════════════════════════════════════════════
// UI: ELEMEN GRAFIS ANTARMUKA ARMOR (OPSI A)
// ══════════════════════════════════════════════════════════════════════════

void drawHeartIcon(int cx, int cy, bool pulse) {
  tft.fillRect(cx - 10, cy - 8, 20, 16, C_PANEL);
  uint16_t hc = pulse ? C_RED : C_PINK;
  if (pulse) {
    tft.fillCircle(cx - 4, cy - 2, 4, hc);
    tft.fillCircle(cx + 4, cy - 2, 4, hc);
    tft.fillTriangle(cx - 8, cy, cx + 8, cy, cx, cy + 7, hc);
  } else {
    tft.drawCircle(cx - 4, cy - 2, 4, hc);
    tft.drawCircle(cx + 4, cy - 2, 4, hc);
    tft.drawLine(cx - 8, cy, cx, cy + 7, hc);
    tft.drawLine(cx + 8, cy, cx, cy + 7, hc);
  }
}

// Subtitle header = status WiFi + IP (operator baca IP ini utk diketik sekali
// ke GUI laptop). Fungsi TERPISAH (dipanggil dari drawHeader() & sendiri dari
// loop() via dirty-flag) supaya update status WiFi tidak perlu redraw seluruh
// header/badge ECG-PPG yg sudah dioptimalkan anti-flicker.
char prevWifiStatusStr[64] = "";

void drawWifiStatus() {
  char buf[64];
  uint16_t col;
  if (wifiConnected) {
    snprintf(buf, sizeof(buf), "WiFi OK  IP: %s", WiFi.localIP().toString().c_str());
    col = C_GREEN;
  } else {
    snprintf(buf, sizeof(buf), "WiFi: menyambung ke \"%s\"...", WIFI_SSID);
    col = C_ORANGE;
  }
  if (strcmp(buf, prevWifiStatusStr) != 0) {
    tft.fillRect(68, 4, 250, 16, C_PANEL);
    tft.setTextColor(col, C_PANEL);
    tft.drawString(buf, 68, 6, 1);
    strncpy(prevWifiStatusStr, buf, sizeof(prevWifiStatusStr) - 1);
  }
}

void drawHeader() {
  tft.fillRect(0, 0, LCD_W, HDR_H, C_PANEL);
  tft.drawFastHLine(0, HDR_H - 1, LCD_W, C_DGREY);

  // Logo & Title ARMOR
  tft.setTextColor(C_CYAN, C_PANEL);
  tft.drawString("ARMOR", 6, 4, 2);
  prevWifiStatusStr[0] = '\0';   // paksa redraw status WiFi (area ikut tertimpa fillRect di atas)
  drawWifiStatus();

  // Status Badges (Kanan Atas)
  // Sensor ECG Badge
  tft.fillRoundRect(320, 3, 72, 18, 3, leadsOff ? C_CRIMSON : C_PANEL_BG);
  tft.drawRoundRect(320, 3, 72, 18, 3, leadsOff ? C_RED : C_GREEN);
  tft.setTextColor(leadsOff ? C_RED : C_GREEN, leadsOff ? C_CRIMSON : C_PANEL_BG);
  tft.drawCentreString(leadsOff ? "LEADS OFF" : "● ECG OK", 356, 6, 1);

  // Sensor PPG Badge
  bool ppgOk = ppgSensorReady && fingerOn;
  tft.fillRoundRect(398, 3, 76, 18, 3, ppgOk ? C_PANEL_BG : C_PANEL);
  tft.drawRoundRect(398, 3, 76, 18, 3, ppgOk ? C_CYAN : (ppgSensorReady ? C_YELLOW : C_MGREY));
  tft.setTextColor(ppgOk ? C_CYAN : (ppgSensorReady ? C_YELLOW : C_MGREY), ppgOk ? C_PANEL_BG : C_PANEL);
  tft.drawCentreString(ppgOk ? "● PPG OK" : (ppgSensorReady ? "NO FINGER" : "NO PPG"), 436, 6, 1);
}

void drawEcgGrid() {
  tft.fillRect(0, ECG_PLOT_Y1, WAVE_W, ECG_PLOT_H, C_BG);
  tft.drawRect(0, ECG_PLOT_Y1 - 1, WAVE_W + 1, ECG_PLOT_H + 2, C_DGREY);

  for (int y = ECG_PLOT_Y1; y <= ECG_PLOT_Y2; y += 8) {
    bool maj = ((y - ECG_PLOT_Y1) % 40 == 0);
    tft.drawFastHLine(0, y, WAVE_W, maj ? C_GMAJ : C_GMIN);
  }
  for (int x = 0; x < WAVE_W; x += 8) {
    bool maj = (x % 40 == 0);
    tft.drawFastVLine(x, ECG_PLOT_Y1, ECG_PLOT_H, maj ? C_GMAJ : C_GMIN);
  }

  tft.setTextColor(C_ECG, C_BG);
  tft.drawString("ECG Lead-II (AD8232)", 4, ECG_PLOT_Y1 + 2, 1);
  waveX = 0;
  prevY = ECG_BASE_Y;
}

void drawPpgGrid() {
  tft.fillRect(0, PPG_PLOT_Y1, WAVE_W, PPG_PLOT_H, C_BG);
  tft.drawRect(0, PPG_PLOT_Y1 - 1, WAVE_W + 1, PPG_PLOT_H + 2, C_DGREY);

  for (int y = PPG_PLOT_Y1; y <= PPG_PLOT_Y2; y += 14) {
    tft.drawFastHLine(0, y, WAVE_W, C_DGREY);
  }

  tft.setTextColor(C_CYAN, C_BG);
  tft.drawString("PPG Pleth IR (MAX30102)", 4, PPG_PLOT_Y1 + 2, 1);
  ppgWaveX = 0;
}

void drawCardFrames() {
  // Garis pemisah vertikal antara panel gelombang kiri dan kartu kanan
  tft.drawFastVLine(305, 25, 273, C_DGREY);

  // Frame Kartu 1: DETAK JANTUNG
  tft.fillRoundRect(CARD_X, CARD_HR_Y, CARD_W, CARD_HR_H, 6, C_PANEL);
  tft.drawRoundRect(CARD_X, CARD_HR_Y, CARD_W, CARD_HR_H, 6, C_GREEN);
  tft.setTextColor(C_GREEN, C_PANEL);
  tft.drawString("DETAK JANTUNG", CARD_X + 8, CARD_HR_Y + 5, 1);

  // Frame Kartu 2: SpO2 & PR NADI DUAL
  tft.fillRoundRect(CARD_X, CARD_SPO2_Y, CARD_W, CARD_SPO2_H, 6, C_PANEL);
  tft.drawRoundRect(CARD_X, CARD_SPO2_Y, CARD_W, CARD_SPO2_H, 6, C_CYAN);
  tft.drawFastVLine(CARD_X + 85, CARD_SPO2_Y + 6, CARD_SPO2_H - 12, C_DGREY);
  tft.setTextColor(C_CYAN, C_PANEL);
  tft.drawString("SpO2", CARD_X + 8, CARD_SPO2_Y + 5, 1);
  tft.setTextColor(C_YELLOW, C_PANEL);
  tft.drawString("PR NADI", CARD_X + 94, CARD_SPO2_Y + 5, 1);

  // Frame Kartu 3: STATUS IRAMA (Tanpa kata diagnosis & tanpa tulisan kecil)
  tft.fillRoundRect(CARD_X, CARD_DIAG_Y, CARD_W, CARD_DIAG_H, 6, C_PANEL);
  tft.drawRoundRect(CARD_X, CARD_DIAG_Y, CARD_W, CARD_DIAG_H, 6, C_CYAN);
  tft.setTextColor(C_CYAN, C_PANEL);
  tft.drawString("STATUS IRAMA", CARD_X + 8, CARD_DIAG_Y + 5, 1);
}

// ══════════════════════════════════════════════════════════════════════════
// UI: UPDATE NILAI (BEBAS KEDIP / ZERO FLICKER DENGAN TEXT BACKGROUND OVERWRITE)
// ══════════════════════════════════════════════════════════════════════════
int   prevHR = -999, prevSpo2Disp = -999, prevPR = -999;
bool  prevLeadsOffDisp = false, prevFingerDisp = false, prevPulseDisp = false;
ArmorDecisionState prevDecision = (ArmorDecisionState)-1;
char  prevFootStr[110] = "";

void updateDisplayValues() {
  unsigned long now = millis();

  // ── 0. Update Header Badges HANYA jika status sensor benar-benar berubah ─
  if (leadsOff != prevLeadsOffDisp || fingerOn != prevFingerDisp) {
    drawHeader();
  }

  // ── 1. Ikon Detak Jantung Berdenyut Sesuai R-Peak ECG ───────────────────
  bool shouldPulse = (now - beatFlashMs < 140) && hasData && !leadsOff;
  if (shouldPulse != prevPulseDisp) {
    prevPulseDisp = shouldPulse;
    drawHeartIcon(CARD_X + CARD_W - 16, CARD_HR_Y + 12, shouldPulse);
  }

  // ── 2. Kartu 1: Nilai Detak Jantung (ECG) ──────────────────────────────
  int dispHR = (!leadsOff && hasData) ? (int)lroundf(curBPM) : 0;
  if (leadsOff != prevLeadsOffDisp || dispHR != prevHR) {
    // Bersihkan seluruh area konten kartu dulu -- teks lama (mis. "LEADS OFF"
    // yang lebar) tidak selalu tertimpa penuh oleh teks baru yang lebih
    // sempit (mis. angka BPM), sehingga sisa piksel lama tumpang tindih.
    tft.fillRect(CARD_X + 3, CARD_HR_Y + 17, CARD_W - 6, CARD_HR_H - 21, C_PANEL);
    if (leadsOff) {
      tft.setTextColor(C_RED, C_PANEL);
      tft.drawString("LEADS OFF", CARD_X + 8, CARD_HR_Y + 22, 4);
      tft.setTextColor(C_LGREY, C_PANEL);
      tft.drawString("Periksa elektroda   ", CARD_X + 8, CARD_HR_Y + 56, 1);
    } else if (dispHR > 0) {
      uint16_t col = (dispHR > 100) ? C_RED : (dispHR < 60) ? C_ORANGE : C_GREEN;
      tft.setTextColor(col, C_PANEL);
      char buf[12];
      snprintf(buf, sizeof(buf), "%3d", dispHR);
      tft.drawString(buf, CARD_X + 8, CARD_HR_Y + 20, 4);
      tft.setTextColor(col, C_PANEL);
      tft.drawString("BPM", CARD_X + 68, CARD_HR_Y + 34, 2);

      tft.setTextColor(C_LGREY, C_PANEL);
      const char* rangeTxt = (dispHR > 100) ? "Takikardia (>100) " :
                             (dispHR < 60)  ? "Bradikardia (<60) " : "Normal (60-100)   ";
      tft.drawString(rangeTxt, CARD_X + 8, CARD_HR_Y + 56, 1);
    } else {
      tft.setTextColor(C_LGREY, C_PANEL);
      tft.drawString(" --", CARD_X + 8, CARD_HR_Y + 20, 4);
      tft.drawString("BPM", CARD_X + 68, CARD_HR_Y + 34, 2);
      tft.drawString("Menghitung ritme...", CARD_X + 8, CARD_HR_Y + 56, 1);
    }
    prevHR = dispHR;
  }

  // ── 3. Kartu 2: SpO2 & PR NADI (PPG) ───────────────────────────────────
  int dispSpo2 = (fingerOn && spo2EverValid) ? (int)spo2Hold : 0;
  int dispPR   = (fingerOn && ppgBpmEverValid) ? ppgBeatAvgHold : 0;

  if (fingerOn != prevFingerDisp || dispSpo2 != prevSpo2Disp || dispPR != prevPR) {
    // Bersihkan area konten kartu dulu (sama seperti kartu HR di atas) --
    // cegah sisa teks lama (mis. "N/A"/"Pasang jari") tumpang tindih dgn nilai baru.
    tft.fillRect(CARD_X + 3, CARD_SPO2_Y + 17, CARD_W - 6, CARD_SPO2_H - 21, C_PANEL);
    // fillRect di atas ikut menimpa garis pemisah SpO2|PR -- gambar ulang.
    tft.drawFastVLine(CARD_X + 85, CARD_SPO2_Y + 6, CARD_SPO2_H - 12, C_DGREY);
    // Bagian SpO2
    if (!ppgSensorReady) {
      tft.setTextColor(C_MGREY, C_PANEL);
      tft.drawString("N/A", CARD_X + 8, CARD_SPO2_Y + 20, 4);
      tft.drawString("No sensor ", CARD_X + 8, CARD_SPO2_Y + 56, 1);
    } else if (fingerOn && dispSpo2 >= 70 && dispSpo2 <= 100) {
      uint16_t sc = (dispSpo2 >= 95) ? C_CYAN : (dispSpo2 >= 90) ? C_YELLOW : C_RED;
      tft.setTextColor(sc, C_PANEL);
      char buf[12];
      snprintf(buf, sizeof(buf), "%3d", dispSpo2);
      tft.drawString(buf, CARD_X + 8, CARD_SPO2_Y + 20, 4);
      tft.drawString("%", CARD_X + 54, CARD_SPO2_Y + 32, 2);
      tft.setTextColor(C_LGREY, C_PANEL);
      tft.drawString("Saturasi O2", CARD_X + 8, CARD_SPO2_Y + 56, 1);
    } else if (fingerOn) {
      tft.setTextColor(C_CYAN, C_PANEL);
      tft.drawString(" --", CARD_X + 8, CARD_SPO2_Y + 20, 4);
      tft.drawString("%", CARD_X + 54, CARD_SPO2_Y + 32, 2);
      tft.setTextColor(C_LGREY, C_PANEL);
      tft.drawString("Deteksi... ", CARD_X + 8, CARD_SPO2_Y + 56, 1);
    } else {
      tft.setTextColor(C_MGREY, C_PANEL);
      tft.drawString(" --", CARD_X + 8, CARD_SPO2_Y + 20, 4);
      tft.drawString("%", CARD_X + 54, CARD_SPO2_Y + 32, 2);
      tft.drawString("Pasang jari", CARD_X + 8, CARD_SPO2_Y + 56, 1);
    }

    // Bagian PR Nadi
    if (!ppgSensorReady) {
      tft.setTextColor(C_MGREY, C_PANEL);
      tft.drawString("N/A", CARD_X + 94, CARD_SPO2_Y + 20, 4);
      tft.drawString("No sensor ", CARD_X + 94, CARD_SPO2_Y + 56, 1);
    } else if (fingerOn && dispPR > 0) {
      tft.setTextColor(C_YELLOW, C_PANEL);
      char buf[12];
      snprintf(buf, sizeof(buf), "%3d", dispPR);
      tft.drawString(buf, CARD_X + 92, CARD_SPO2_Y + 20, 4);
      tft.drawString("bpm", CARD_X + 138, CARD_SPO2_Y + 32, 1);
      tft.setTextColor(C_LGREY, C_PANEL);
      tft.drawString("Denyut Nadi", CARD_X + 94, CARD_SPO2_Y + 56, 1);
    } else if (fingerOn) {
      tft.setTextColor(C_YELLOW, C_PANEL);
      tft.drawString(" --", CARD_X + 92, CARD_SPO2_Y + 20, 4);
      tft.drawString("bpm", CARD_X + 138, CARD_SPO2_Y + 32, 1);
      tft.setTextColor(C_LGREY, C_PANEL);
      tft.drawString("Deteksi... ", CARD_X + 94, CARD_SPO2_Y + 56, 1);
    } else {
      tft.setTextColor(C_MGREY, C_PANEL);
      tft.drawString(" --", CARD_X + 92, CARD_SPO2_Y + 20, 4);
      tft.drawString("bpm", CARD_X + 138, CARD_SPO2_Y + 32, 1);
      tft.drawString("Standby    ", CARD_X + 94, CARD_SPO2_Y + 56, 1);
    }

    prevSpo2Disp = dispSpo2;
    prevPR       = dispPR;
  }

  // ── 4. Kartu 3: STATUS IRAMA (HANYA REDRAW SAAT STATE BERUBAH - ANTI-KEDIP) ─
  bool hasMl = arrDet.hasResult();
  bool isArr = hasMl && arrDet.isArrhythmia();
  ArmorDecisionState curDecision = evaluateDecision(leadsOff, hasData, (float)dispHR, hasMl, isArr);   // BPM bulat yang sama dgn kartu HR

  if (curDecision != prevDecision) {
    tft.fillRect(CARD_X + 4, CARD_DIAG_Y + 18, CARD_W - 8, CARD_DIAG_H - 24, C_PANEL);

    const char* badgeStr  = "NORMAL";
    const char* subStr1   = "Irama Sinus";
    const char* subStr2   = "Denyut Teratur";
    uint16_t    badgeCol  = C_GREEN;
    uint16_t    bgPillCol = 0x0320;   // Dark Emerald

    switch (curDecision) {
      case STATE_LEADS_OFF:
        badgeStr  = "LEADS OFF";
        subStr1   = "Elektroda Lepas";
        subStr2   = "Pasang RA, LA, RL";
        badgeCol  = C_ORANGE;
        bgPillCol = 0x3180;
        break;

      case STATE_ANALYZING:
        badgeStr  = "MEMERIKSA";
        subStr1   = "Menstabilkan";
        subStr2   = "Bernapas Normal";
        badgeCol  = C_CYAN;
        bgPillCol = 0x0188;
        break;

      case STATE_NORMAL_SINUS:
        badgeStr  = "NORMAL";
        subStr1   = "Irama Teratur";
        subStr2   = "Normal (60-100 BPM)";
        badgeCol  = C_GREEN;
        bgPillCol = 0x0320;
        break;

      case STATE_BRADYCARDIA_SINUS:
        badgeStr  = "BRADIKARDIA";
        subStr1   = "Irama Teratur";
        subStr2   = "Laju Lambat (<60)";
        badgeCol  = C_YELLOW;
        bgPillCol = 0x4200;
        break;

      case STATE_TACHYCARDIA_SINUS:
        badgeStr  = "TAKIKARDIA";
        subStr1   = "Irama Teratur";
        subStr2   = "Laju Cepat (>100)";
        badgeCol  = C_ORANGE;
        bgPillCol = 0x5180;
        break;

      case STATE_ARRHYTHMIA_NORMO:
        badgeStr  = "ARITMIA!";
        subStr1   = "Irama Abnormal";
        subStr2   = "Detak Tidak Teratur";
        badgeCol  = C_RED;
        bgPillCol = 0x4800;
        break;

      case STATE_ARRHYTHMIA_BRADY:
        badgeStr  = "ARITMIA+BRADI";
        subStr1   = "Irama Abnormal";
        subStr2   = "Laju Lambat Kritis";
        badgeCol  = C_MAGENTA;
        bgPillCol = 0x4808;
        break;

      case STATE_ARRHYTHMIA_TACHY:
        badgeStr  = "ARITMIA+TAKI";
        subStr1   = "Irama Abnormal";
        subStr2   = "Laju Cepat Kritis";
        badgeCol  = C_CORAL;
        bgPillCol = 0x5800;
        break;

      case STATE_BRADYCARDIA_RATE:
        badgeStr  = "BRADIKARDIA";
        subStr1   = "Laju Lambat (<60)";
        subStr2   = "Irama belum dinilai";
        badgeCol  = C_YELLOW;
        bgPillCol = 0x4200;
        break;

      case STATE_TACHYCARDIA_RATE:
        badgeStr  = "TAKIKARDIA";
        subStr1   = "Laju Cepat (>100)";
        subStr2   = "Irama belum dinilai";
        badgeCol  = C_ORANGE;
        bgPillCol = 0x5180;
        break;
    }

    // Gambar Pill Badge Status Besar & Terang
    tft.fillRoundRect(CARD_X + 6, CARD_DIAG_Y + 18, CARD_W - 12, 38, 5, bgPillCol);
    tft.drawRoundRect(CARD_X + 6, CARD_DIAG_Y + 18, CARD_W - 12, 38, 5, badgeCol);
    tft.setTextColor(badgeCol, bgPillCol);

    // Gunakan ukuran font yang pas dan tebal
    if (strlen(badgeStr) <= 7) {
      tft.drawCentreString(badgeStr, CARD_X + CARD_W / 2, CARD_DIAG_Y + 25, 4);
    } else {
      tft.drawCentreString(badgeStr, CARD_X + CARD_W / 2, CARD_DIAG_Y + 29, 2);
    }

    // Label Deskripsi Irama (Font 2, Jelas & Elegan)
    tft.setTextColor(C_WHITE, C_PANEL);
    tft.drawCentreString(subStr1, CARD_X + CARD_W / 2, CARD_DIAG_Y + 66, 2);

    // Label Status Tambahan (Font 1, Bersih)
    tft.setTextColor(C_LGREY, C_PANEL);
    tft.drawCentreString(subStr2, CARD_X + CARD_W / 2, CARD_DIAG_Y + 90, 1);

    prevDecision = curDecision;
  }

  // ── 5. Footer: Ringkasan Status Sederhana & Ramah Pengguna ─────────────
  char footStr[120];
  uint16_t footCol = C_MGREY;

  if (leadsOff) {
    snprintf(footStr, sizeof(footStr), "STATUS: Elektroda EKG lepas (LEADS OFF)  |  Pasang RA, LA, RL pada dada");
    footCol = C_ORANGE;
  } else if (!hasData) {
    snprintf(footStr, sizeof(footStr), "STATUS: Menstabilkan sensor EKG & PPG...  |  Tetap rileks dan tenang");
    footCol = C_YELLOW;
  } else {
    // CATATAN UPDATE (fusi ECG+PPG 8-fitur): getLastRawFeatures() sekarang
    // mengembalikan [cv_rr, r_amp_mean, qrs_width_mean, qrs_width_std,
    // st_level_mean, st_level_std, bpm_ppg, rmssd_ppg] -- BUKAN lagi 16 fitur
    // ECG-only lama ([bpm, mean_rr, sdnn, ...]). meanRR/sdnn TIDAK ada lagi di
    // sini (dihitung internal tapi tdk diekspos di model 8-fitur) -- footer
    // diganti menampilkan BPM(ECG) vs BPM(PPG) berdampingan, lebih relevan utk
    // memantau kualitas fusi di uji subjek manusia.
    double rawFeat[8] = {0};
    arrDet.getLastRawFeatures(rawFeat);
    float cvRR   = (float)rawFeat[0];
    float bpmPpg = (float)rawFeat[6];

    const char* statusTxt = isArr ? "Irama Tidak Teratur" : "Irama Teratur";
    if (bpmPpg > 0) {
      snprintf(footStr, sizeof(footStr), "BPM(ECG): %d  |  BPM(PPG): %.0f  |  CV-RR: %.3f  |  Kondisi: %s",
               dispHR, bpmPpg, cvRR, statusTxt);
    } else {
      snprintf(footStr, sizeof(footStr), "Laju: %d BPM  |  Kondisi: %s  |  ARMOR Monitoring Mandiri (PPG blm cukup)", dispHR, statusTxt);
    }
    footCol = isArr ? C_RED : C_GREEN;
  }

  if (strcmp(footStr, prevFootStr) != 0) {
    tft.fillRect(0, FOOT_Y, LCD_W, FOOT_H, C_BG);
    tft.drawFastHLine(0, FOOT_Y, LCD_W, C_DGREY);
    tft.setTextColor(footCol, C_BG);
    tft.drawString(footStr, 6, FOOT_Y + 5, 1);
    strncpy(prevFootStr, footStr, sizeof(prevFootStr) - 1);
  }

  prevLeadsOffDisp = leadsOff;
  prevFingerDisp   = fingerOn;
}
