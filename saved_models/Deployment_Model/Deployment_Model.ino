/**
 * =====================================================================
 *  ARMOR (Aritmia Monitoring) — Deployment_Model.ino
 * =====================================================================
 *  Sistem Akuisisi Sinyal AD8232 (ECG PQRST) + MAX30102 (PPG & SpO2)
 *  Tugas Akhir ITERA 2026 — Early Fusion Hardware Integration (ESP32)
 *  Tujuan: Alat bantu pemantauan mandiri (self-monitoring) bagi individu yang
 *  telah terdiagnosis gangguan irama jantung atau memerlukan pemantauan
 *  kardiovaskular berkala (BAB I) -- BUKAN alat diagnosis medis. Menampilkan
 *  klasifikasi Normal/Aritmia (model LightGBM 16-fitur) serta Takikardia/
 *  Bradikardia (rule-based BPM, BAB III 3.4.1.b) secara real-time.
 * =====================================================================
 *  Konfigurasi Pin Hardware:
 *   - AD8232 ECG : OUTPUT -> GPIO 39 (Sensor Analog)
 *                  LO-    -> GPIO 34 (Lead-Off Detection -)
 *                  LO+    -> GPIO 35 (Lead-Off Detection +)
 *   - MAX30102   : SDA    -> GPIO 21 (I2C Data)
 *                  SCL    -> GPIO 22 (I2C Clock)
 *   - TFT ILI9488: MOSI=23, MISO=19, SCK=18, CS=27, DC=14, RST=13 (SPI)
 * =====================================================================
 *  Prinsip Pemrosesan Sinyal & BPM (Mengikuti Calib_ECG_AD8232.ino):
 *   1. ECG PQRST Preserved: Menggunakan DC Baseline Tracker ultra-low
 *      drift (alpha=0.003) sehingga morfologi P-Q-R-S-T tampak utuh.
 *   2. R-Peak Detection & BPM: Deteksi R-peak adaptif dengan buffer 8 R-R
 *      dan penolakan outlier 40% (Terkalibrasi akurat ±1.1 bpm).
 *   3. MAX30102 PPG: Akuisisi raw RED & IR, deteksi denyut pulsa arteri,
 *      dan kalkulasi SpO2 Maxim (spo2_algorithm.h).
 *   4. Visualisasi Dual-Waveform Layar Penuh LCD ILI9488 (480x320):
 *      - Panel Atas   : BPM Besar + Animasi Jantung + SpO2 % + Status Sensor
 *      - Area Tengah  : Waveform ECG Lead-II PQRST (Hijau Medis)
 *      - Area Bawah   : Waveform PPG MAX30102 (Cyan)
 *      - Panel Bawah  : Status Telemetri Real-Time
 *   5. Output Serial Telemetri untuk Python Live Monitor & Logging.
 * =====================================================================
 */

#include <Wire.h>
#include <SPI.h>
#include <TFT_eSPI.h>
#include "MAX30105.h"
#include "heartRate.h"
#include "spo2_algorithm.h"
#include "ArrhythmiaDetector.h"
#include "scaler_params.h"   // DECISION_THRESHOLD dipakai utk tampilan probabilitas di footer

// ─── Pin Hardware ────────────────────────────────────────────────────
#define PIN_ECG_OUT  39
#define PIN_ECG_LOM  34
#define PIN_ECG_LOP  35
#define I2C_SDA      21
#define I2C_SCL      22

// ─── Sampling Rate ───────────────────────────────────────────────────
#define SPS          100
#define SAMPLE_US    (1000000UL / SPS)

// ─── Objek Perangkat Keras ───────────────────────────────────────────
MAX30105 particleSensor;
TFT_eSPI tft = TFT_eSPI();
ArrhythmiaDetector arrDet;   // deteksi aritmia on-device: 16 fitur HRV+morfologi -> LightGBM (m2cgen)

// ─── Layout LCD ILI9488 (480x320 Landscape, Revisi Besar) ─────────────
// Banner Klasifikasi (besar, full-width) | Angka HR/SpO2/Status (besar) |
// Panel ECG | Panel PPG | Footer teknis kecil
#define LCD_W     480
#define LCD_H     320

#define BANNER_Y1 0                          // 0-55   : banner klasifikasi (56px, PALING MENONJOL)
#define BANNER_H  56
#define BANNER_Y2 (BANNER_Y1 + BANNER_H - 1)

#define NUM_Y1    58                         // 58-111 : angka besar HR/SpO2/Status (54px)
#define NUM_H     54
#define NUM_Y2    (NUM_Y1 + NUM_H - 1)

#define ECG_Y1    114                        // 114-223: panel gelombang ECG (110px)
#define ECG_H     110
#define ECG_Y2    (ECG_Y1 + ECG_H - 1)
#define ECG_CY    (ECG_Y1 + ECG_H / 2)

#define DIV_Y     (ECG_Y2 + 2)
#define PPG_Y1    226                        // 226-285: panel gelombang PPG (60px)
#define PPG_H     60
#define PPG_Y2    (PPG_Y1 + PPG_H - 1)
#define PPG_CY    (PPG_Y1 + PPG_H / 2)

#define FOOT_Y    288                        // 288-319: footer teknis kecil (32px)
#define FOOT_H    (LCD_H - FOOT_Y)

// ─── Palet Warna RGB565 ──────────────────────────────────────────────
#define C_BG      0x0000  // Hitam
#define C_WHITE   0xFFFF
#define C_CYAN    0x07FF  // Cyan
#define C_ECG     0x07E0  // Hijau Cerah (Sinyal ECG)
#define C_PPG     0x07FF  // Cyan Cerah (Sinyal PPG)
#define C_RED     0xF800  // Merah
#define C_PINK    0xFD14  // Pink (Heart idle)
#define C_ORANGE  0xFD20  // Oranye
#define C_YELLOW  0xFFE0  // Kuning
#define C_GREEN   0x07E0  // Hijau
#define C_BLUE    0x001F  // Biru
#define C_LGREY   0xC618  // Abu-abu Terang
#define C_MGREY   0x8410  // Abu-abu Sedang
#define C_DGREY   0x2104  // Abu-abu Gelap (Grid)
#define C_PANEL   0x0841  // Panel Gelap
#define C_GMAJ    0x3186  // Grid Major
#define C_GMIN    0x18C3  // Grid Minor

// ══════════════════════════════════════════════════════════════════════
// KLASIFIKASI RITME GABUNGAN -- ML (Normal/Aritmia) + rule-based BPM
// (Takikardia/Bradikardia), sesuai BAB III 3.4.1.b: "Identifikasi kondisi laju
// detak jantung abnormal seperti takikardia (BPM>100) dan bradikardia (BPM<60)
// diproses DI LUAR model ML menggunakan logika kondisional berbasis nilai BPM
// (rule-based thresholding) yang diimplementasikan pada ESP32." Prioritas:
// ARITMIA (model ML) > Takikardia/Bradikardia (rule BPM) > Normal.
// ══════════════════════════════════════════════════════════════════════
enum RhythmStatus { RS_UNKNOWN, RS_NORMAL, RS_ARITMIA, RS_TAKIKARDIA, RS_BRADIKARDIA };

RhythmStatus classifyRhythm(bool hrValid, int hrBpm, bool arrReady, bool isArrhythmia) {
  if (!hrValid) return RS_UNKNOWN;
  if (arrReady && isArrhythmia) return RS_ARITMIA;
  if (hrBpm > 100) return RS_TAKIKARDIA;
  if (hrBpm < 60)  return RS_BRADIKARDIA;
  return RS_NORMAL;
}

void rhythmLabelColor(RhythmStatus s, const char** label, uint16_t* color) {
  switch (s) {
    case RS_ARITMIA:     *label = "ARITMIA TERDETEKSI"; *color = C_RED;    break;
    case RS_TAKIKARDIA:  *label = "TAKIKARDIA";          *color = C_ORANGE; break;
    case RS_BRADIKARDIA: *label = "BRADIKARDIA";         *color = C_ORANGE; break;
    case RS_NORMAL:      *label = "NORMAL";              *color = C_GREEN;  break;
    default:              *label = "MENGHITUNG...";       *color = C_MGREY;  break;
  }
}

// ─── Status & DSP Sinyal ECG (AD8232) ────────────────────────────────
bool leadsOff = true;
int  ecgRaw = 0;
float ecgDcTracker = 2048.0f;
const float ECG_DC_ALPHA = 0.003f;  // Alpha kecil untuk mempertahankan morfologi PQRST utuh
float ecgRunMax = 0;
float ecgRunMin = 0;
float ecgAmpScale = 600.0f;         // Skala adaptif gelombang EKG
int   ecgSettleN = 0;
#define ECG_SETTLE_N 60

// ─── R-Peak Detection & BPM EKG (Calib_ECG_AD8232.ino) ───────────────
#define REFRACTORY_MS  320          // Minimal jarak antar R-peak (~187 BPM max)
float ecgPeakThr = 0;
bool  ecgIsAbove = false;
unsigned long lastEcgPeakMs = 0;

#define RR_BUF 8
float rrMs[RR_BUF] = {0};
int   rrIdx = 0, rrCnt = 0;
float curBPM_ECG = 0;
bool  ecgHasData = false;
unsigned long beatPulseTime = 0;
bool isBeatPulsing = false;

// ─── Status & DSP Sinyal PPG (MAX30102) ──────────────────────────────
#define FINGER_THRESH 25000UL
bool fingerOn = false;
bool prevFingerOn = false;
uint32_t redRaw = 0, irRaw = 0;
double irMin = -1, irMax = -1;
float curBPM_PPG = 0;
int   ppgBeatAvg = 0;
long  lastPpgBeat = 0;
const byte PPG_RATE_SIZE = 4;
byte  ppgRates[PPG_RATE_SIZE] = {0};
byte  ppgRateSpot = 0;

// ─── SpO2 Maxim (spo2_algorithm.h) ───────────────────────────────────
#define BUFFER_SIZE 100
uint32_t irBuffer[BUFFER_SIZE];
uint32_t redBuffer[BUFFER_SIZE];
int32_t bufferLength = BUFFER_SIZE;
int32_t spo2 = 0;
int8_t validSPO2 = 0;
int32_t heartRate = 0;
int8_t validHeartRate = 0;
int sampleIndex = 0;
bool bufferFull = false;

// ─── Waveform Sweep Buffer ───────────────────────────────────────────
uint16_t waveX = 0;
int16_t lastEcgY[LCD_W];
int16_t lastPpgY[LCD_W];

// ─── Timing ───────────────────────────────────────────────────────────
unsigned long lastSampleUs = 0;
unsigned long lastDisplayMs = 0;

// ══════════════════════════════════════════════════════════════════════
// HELPER: KALKULASI BPM EKG (ROBUST OUTLIER REJECTION)
// ══════════════════════════════════════════════════════════════════════

float calcEcgBPM() {
  if (rrCnt < 3) return 0;
  int n = min(rrCnt, RR_BUF);
  float sum = 0;
  int valid = 0;

  // Hitung rata-rata kasar R-R interval
  float rough = 0;
  for (int i = 0; i < n; i++) rough += rrMs[i];
  rough /= n;

  // Buang outlier yang menyimpang > 40% dari rata-rata
  for (int i = 0; i < n; i++) {
    if (rrMs[i] > 0 && fabs(rrMs[i] - rough) / rough < 0.40f) {
      sum += rrMs[i];
      valid++;
    }
  }

  if (valid < 2) return 0;
  return 60000.0f / (sum / valid);
}

// ══════════════════════════════════════════════════════════════════════
// SCALING SINYAL KE LCD
// ══════════════════════════════════════════════════════════════════════

void updatePpgScale(double val) {
  if (irMin < 0) { irMin = val - 100; irMax = val + 100; return; }
  if (val > irMax) irMax = val;
  if (val < irMin) irMin = val;
  irMin += (val - irMin) * 0.015;
  irMax -= (irMax - val) * 0.015;
  double mid = (irMin + irMax) / 2.0;
  if ((irMax - irMin) < 200.0) { irMin = mid - 100; irMax = mid + 100; }
}

int16_t mapToY(float val, float mn, float mx, int yTop, int yBot) {
  if (mx <= mn) return (yTop + yBot) / 2;
  float norm = (val - mn) / (mx - mn);
  int y = yBot - (int)(norm * (yBot - yTop));
  return (int16_t)constrain(y, yTop + 1, yBot - 1);
}

// ══════════════════════════════════════════════════════════════════════
// FUNGSI TAMPILAN LCD ILI9488
// ══════════════════════════════════════════════════════════════════════

void drawHeartIcon(int cx, int cy, bool pulse) {
  tft.fillRect(cx - 16, cy - 12, 32, 26, C_PANEL);
  if (pulse) {
    tft.fillCircle(cx - 6, cy - 3, 7, C_RED);
    tft.fillCircle(cx + 6, cy - 3, 7, C_RED);
    tft.fillTriangle(cx - 13, cy - 1, cx + 13, cy - 1, cx, cy + 12, C_RED);
  } else {
    tft.fillCircle(cx - 5, cy - 2, 5, C_PINK);
    tft.fillCircle(cx + 5, cy - 2, 5, C_PINK);
    tft.fillTriangle(cx - 10, cy - 1, cx + 10, cy - 1, cx, cy + 9, C_PINK);
  }
}

// Banner besar full-width -- status paling penting utk dibaca user dari jarak
// jauh, sesuai BAB III (LCD menampilkan Normal/Aritmia/Takikardia/Bradikardia
// dgn indikator warna).
void drawBanner(RhythmStatus s) {
  const char* label; uint16_t color;
  rhythmLabelColor(s, &label, &color);
  tft.fillRect(0, BANNER_Y1, LCD_W, BANNER_H, color);
  tft.drawFastHLine(0, BANNER_Y2, LCD_W, C_DGREY);
  tft.setTextColor(C_BG, color);
  tft.setTextSize(2);
  tft.drawCentreString(label, LCD_W / 2, BANNER_Y1 + 12, 4);
  tft.setTextSize(1);
}

void drawNumberLabels() {
  tft.fillRect(0, NUM_Y1, LCD_W, NUM_H, C_PANEL);
  tft.drawFastHLine(0, NUM_Y2, LCD_W, C_MGREY);
  tft.drawFastVLine(160, NUM_Y1, NUM_H, C_DGREY);
  tft.drawFastVLine(330, NUM_Y1, NUM_H, C_DGREY);

  tft.setTextColor(C_LGREY, C_PANEL);
  tft.drawString("HEART RATE", 45, NUM_Y1 + 2, 1);
  tft.drawString("BLOOD OXYGEN (SpO2)", 175, NUM_Y1 + 2, 1);
  tft.drawString("SENSOR STATUS", 345, NUM_Y1 + 2, 1);

  drawHeartIcon(24, NUM_Y1 + 30, false);
}

void drawGridFrame() {
  tft.fillRect(0, ECG_Y1, LCD_W, ECG_H, C_BG);
  tft.fillRect(0, PPG_Y1, LCD_W, PPG_H, C_BG);

  tft.drawFastHLine(0, DIV_Y, LCD_W, C_MGREY);
  tft.drawFastHLine(0, FOOT_Y, LCD_W, C_MGREY);

  // Grid ECG & PPG
  for (int x = 0; x < LCD_W; x += 40) {
    tft.drawFastVLine(x, ECG_Y1, ECG_H, C_GMIN);
    tft.drawFastVLine(x, PPG_Y1, PPG_H, C_GMIN);
  }
  for (int y = ECG_Y1 + 20; y < ECG_Y2; y += 20) {
    tft.drawFastHLine(0, y, LCD_W, C_GMIN);
  }
  for (int y = PPG_Y1 + 20; y < PPG_Y2; y += 20) {
    tft.drawFastHLine(0, y, LCD_W, C_GMIN);
  }

  tft.setTextColor(C_ECG, C_BG);
  tft.drawString("ECG Lead-II (AD8232 PQRST)", 6, ECG_Y1 + 4, 2);

  tft.setTextColor(C_PPG, C_BG);
  tft.drawString("PPG Wave (MAX30102)", 6, PPG_Y1 + 4, 2);

  for (int i = 0; i < LCD_W; i++) {
    lastEcgY[i] = ECG_CY;
    lastPpgY[i] = PPG_CY;
  }
  waveX = 0;
}

RhythmStatus prevRhythmStatus2 = RS_UNKNOWN;

void updateTopValues() {
  unsigned long now = millis();

  // Pilih sumber BPM: Prioritas ECG jika tidak leads-off, fallback ke PPG
  float displayedBPM = 0;
  bool bpmValid = false;

  if (!leadsOff && ecgHasData && curBPM_ECG > 30 && curBPM_ECG < 220) {
    displayedBPM = curBPM_ECG;
    bpmValid = true;
  } else if (fingerOn && ppgBeatAvg > 30 && ppgBeatAvg < 220) {
    displayedBPM = ppgBeatAvg;
    bpmValid = true;
  }

  // ── 0. Klasifikasi ritme gabungan (ML + rule-based BPM) & banner besar ──
  bool arrReady = arrDet.hasResult();
  bool isArr    = arrDet.isArrhythmia();
  RhythmStatus rs = classifyRhythm(bpmValid, (int)displayedBPM, arrReady, isArr);
  if (rs != prevRhythmStatus2) {
    prevRhythmStatus2 = rs;
    drawBanner(rs);
  }

  // ── 1. Update Animasi Heart & Nilai BPM (besar) ─────────────────────
  bool shouldPulse = (now - beatPulseTime < 150);
  if (shouldPulse != isBeatPulsing) {
    isBeatPulsing = shouldPulse;
    drawHeartIcon(24, NUM_Y1 + 30, isBeatPulsing);
  }

  tft.fillRect(45, NUM_Y1 + 14, 110, NUM_H - 16, C_PANEL);
  tft.setTextSize(2);
  if (bpmValid) {
    uint16_t col = (rs == RS_ARITMIA) ? C_RED : (rs == RS_TAKIKARDIA || rs == RS_BRADIKARDIA) ? C_ORANGE : C_YELLOW;
    tft.setTextColor(col, C_PANEL);
    char buf[12];
    snprintf(buf, sizeof(buf), "%.0f", displayedBPM);
    tft.drawString(buf, 45, NUM_Y1 + 14, 4);
  } else if (!leadsOff || fingerOn) {
    tft.setTextColor(C_MGREY, C_PANEL);
    tft.drawString("--", 45, NUM_Y1 + 14, 4);
  } else {
    tft.setTextColor(C_DGREY, C_PANEL);
    tft.setTextSize(1);
    tft.drawString("NO SIGNAL", 45, NUM_Y1 + 24, 2);
  }
  tft.setTextSize(1);

  // ── 2. Update Nilai SpO2 % (besar) ──────────────────────────────────
  tft.fillRect(175, NUM_Y1 + 14, 150, NUM_H - 16, C_PANEL);
  tft.setTextSize(2);
  if (fingerOn && validSPO2 == 1 && spo2 > 70 && spo2 <= 100) {
    uint16_t col = (spo2 >= 95) ? C_GREEN : (spo2 >= 90) ? C_ORANGE : C_RED;
    tft.setTextColor(col, C_PANEL);
    char buf[12];
    snprintf(buf, sizeof(buf), "%d%%", (int)spo2);
    tft.drawString(buf, 175, NUM_Y1 + 14, 4);
  } else if (fingerOn && !bufferFull) {
    tft.setTextSize(1);
    tft.setTextColor(C_MGREY, C_PANEL);
    char buf[20];
    snprintf(buf, sizeof(buf), "Calc %d%%", (sampleIndex * 100) / BUFFER_SIZE);
    tft.drawString(buf, 175, NUM_Y1 + 20, 2);
  } else if (fingerOn) {
    tft.setTextColor(C_MGREY, C_PANEL);
    tft.drawString("--", 175, NUM_Y1 + 14, 4);
  } else {
    tft.setTextSize(1);
    tft.setTextColor(C_DGREY, C_PANEL);
    tft.drawString("PASANG JARI", 175, NUM_Y1 + 20, 2);
  }
  tft.setTextSize(1);

  // ── 3. Update Status Sensor ─────────────────────────────────────────
  tft.fillRect(345, NUM_Y1 + 14, 130, NUM_H - 16, C_PANEL);

  tft.fillCircle(355, NUM_Y1 + 22, 4, leadsOff ? C_RED : C_GREEN);
  tft.setTextColor(leadsOff ? C_RED : C_WHITE, C_PANEL);
  tft.drawString(leadsOff ? "ECG: LEPAS" : "ECG: OK", 365, NUM_Y1 + 16, 1);

  tft.fillCircle(355, NUM_Y1 + 38, 4, fingerOn ? C_GREEN : C_ORANGE);
  tft.setTextColor(fingerOn ? C_CYAN : C_ORANGE, C_PANEL);
  tft.drawString(fingerOn ? "PPG: OK" : "PPG: LEPAS", 365, NUM_Y1 + 32, 1);
}

void updateFooter(float ecgAc) {
  tft.fillRect(0, FOOT_Y + 1, LCD_W, FOOT_H - 1, C_PANEL);

  char buf[110];
  if (prevRhythmStatus2 == RS_ARITMIA) {
    snprintf(buf, sizeof(buf), "Model LightGBM: probabilitas aritmia %.0f%% (ambang %.0f%%)",
             arrDet.lastProbability() * 100.0f, (float)DECISION_THRESHOLD * 100.0f);
  } else {
    snprintf(buf, sizeof(buf), "ECG_AC: %.0f | Amp: %.0f | IR: %lu | SpO2: %d%%",
             ecgAc, (ecgRunMax - ecgRunMin), irRaw, (int)spo2);
  }
  tft.setTextColor(prevRhythmStatus2 == RS_ARITMIA ? C_RED : C_LGREY, C_PANEL);
  tft.drawString(buf, 10, FOOT_Y + 8, 2);

  tft.setTextColor(C_CYAN, C_PANEL);
  tft.drawString("ARMOR", 420, FOOT_Y + 8, 2);
}

// ══════════════════════════════════════════════════════════════════════
// SETUP
// ══════════════════════════════════════════════════════════════════════

void setup() {
  Serial.begin(115200);

  // Konfigurasi ADC ESP32 untuk AD8232
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db); // Range penuh 0 - 3.3V
  pinMode(PIN_ECG_OUT, INPUT);
  pinMode(PIN_ECG_LOM, INPUT);
  pinMode(PIN_ECG_LOP, INPUT);

  // Inisialisasi Layar TFT LCD ILI9488
  tft.init();
  tft.setRotation(1);
  tft.fillScreen(C_BG);

  // Splash Screen
  tft.setTextColor(C_CYAN, C_BG);
  tft.setTextSize(2);
  tft.drawCentreString("ARMOR", 240, 90, 4);
  tft.setTextSize(1);
  tft.setTextColor(C_GREEN, C_BG);
  tft.drawCentreString("Aritmia Monitoring — AD8232 (ECG) + MAX30102 (PPG)", 240, 148, 2);
  tft.setTextColor(C_MGREY, C_BG);
  tft.drawCentreString("Inisialisasi Sensor & Hardware...", 240, 178, 2);
  delay(800);

  // Inisialisasi I2C Bus & Sensor MAX30102
  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.setClock(400000);

  if (!particleSensor.begin(Wire, I2C_SPEED_FAST)) {
    tft.fillScreen(C_BG);
    tft.setTextColor(C_RED, C_BG);
    tft.drawCentreString("MAX30102 TIDAK DITEMUKAN", 240, 140, 4);
    tft.setTextColor(C_ORANGE, C_BG);
    tft.drawCentreString("Periksa kabel SDA(21), SCL(22), VCC, GND", 240, 185, 2);
    Serial.println(F("[ERROR] MAX30102 was not found. Please check wiring/power."));
    while (1) delay(1000);
  }

  // Setup Sensor MAX30102 (Optimal 100Hz, 31mA LED)
  particleSensor.setup();
  particleSensor.setPulseAmplitudeRed(0x1F);
  particleSensor.setPulseAmplitudeIR(0x1F);
  particleSensor.setPulseAmplitudeGreen(0);

  ecgDcTracker = 2048.0f;
  arrDet.begin((float)SPS);   // fs harus sama dgn laju sampling ECG aktual (100Hz di sketch ini)

  tft.fillScreen(C_BG);
  drawBanner(RS_UNKNOWN);
  drawNumberLabels();
  drawGridFrame();
  updateTopValues();
  updateFooter(0);

  Serial.println(F("ARMOR (Aritmia Monitoring) -- alat bantu pemantauan mandiri, bukan diagnosis (BAB I)"));
  Serial.println(F("ecg_raw, ecg_ac, ppg_red, ppg_ir, bpm, spo2, leads_off"));
}

// ══════════════════════════════════════════════════════════════════════
// LOOP UTAMA
// ══════════════════════════════════════════════════════════════════════

void loop() {
  unsigned long nowUs = micros();
  if ((nowUs - lastSampleUs) < SAMPLE_US) return;
  lastSampleUs = nowUs;

  unsigned long nowMs = millis();

  // ── 1. AKUISISI & DSP ECG AD8232 (PQRST Preserved) ─────────────────
  leadsOff = (digitalRead(PIN_ECG_LOP) == HIGH || digitalRead(PIN_ECG_LOM) == HIGH);
  ecgRaw   = analogRead(PIN_ECG_OUT);   // nilai ADC MENTAH asli, tetap dicatat utk Serial/diagnostik

  // ══════════════════════════════════════════════════════════════════════
  // FILTER ADAPTIF (ringan, TIDAK mengubah morfologi PQRST) -- lihat catatan
  // lengkap di Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102.ino: (1) tolak
  // lompatan SATU-SAMPEL mustahil fisiologis (motion artifact/kontak longgar),
  // ambang adaptif thd rentang amplitudo sinyal; (2) smoothing 3-tap (15ms @
  // 200Hz -- << lebar QRS ~80-100ms). Baseline wander tetap ditangani ecgDcTracker
  // lambat yang sudah tervalidasi, SENGAJA tidak disentuh filter ini.
  // ══════════════════════════════════════════════════════════════════════
  static float lastRawGood2 = 2048.0f;
  static float adaptRange2  = 200.0f;
  static float rawHist2[3]  = {2048.0f, 2048.0f, 2048.0f};
  static int   rawHistIdx2  = 0;
  int ecgRawFiltered;
  {
    float rawDiff = fabsf((float)ecgRaw - lastRawGood2);
    float spikeThresh = fmaxf(400.0f, adaptRange2 * 4.0f);
    float rf;
    if (rawDiff > spikeThresh) {
      rf = lastRawGood2;
    } else {
      rf = (float)ecgRaw;
      adaptRange2 += 0.02f * (rawDiff - adaptRange2);
      lastRawGood2 = rf;
    }
    rawHist2[rawHistIdx2] = rf;
    rawHistIdx2 = (rawHistIdx2 + 1) % 3;
    ecgRawFiltered = (int)roundf((rawHist2[0] + rawHist2[1] + rawHist2[2]) / 3.0f);
  }

  float ecgAc = 0.0f;
  int16_t newEcgY = ECG_CY;

  if (leadsOff) {
    ecgDcTracker = 2048.0f;
    ecgSettleN = 0;
    curBPM_ECG = 0;
    ecgHasData = false;
    lastRawGood2 = 2048.0f; adaptRange2 = 200.0f;   // reset filter adaptif -- sinyal lama tak relevan
    rawHist2[0] = rawHist2[1] = rawHist2[2] = 2048.0f;
    arrDet.onLeadsOff();   // buang riwayat beat -- sinyal terputus, tidak valid utk fitur
    newEcgY = ECG_CY;
  } else {
    // Settle awal 0.5 detik
    if (ecgSettleN < ECG_SETTLE_N) {
      ecgSettleN++;
      ecgDcTracker = (float)ecgRawFiltered;
      newEcgY = ECG_CY;
    } else {
      // DC Baseline removal (Alpha 0.003 mempertahankan PQRST utuh)
      ecgDcTracker += ECG_DC_ALPHA * ((float)ecgRawFiltered - ecgDcTracker);
      ecgAc = (float)ecgRawFiltered - ecgDcTracker;
      arrDet.onEcgSample(ecgAc);   // fitur morfologi self-baseline per-beat, aman dipakai sinyal AC

      // Adaptif Amplitude Tracker
      if (ecgAc > ecgRunMax) ecgRunMax = ecgAc;
      else                   ecgRunMax *= 0.9999f;
      if (ecgAc < ecgRunMin) ecgRunMin = ecgAc;
      else                   ecgRunMin *= 0.9999f;

      float pp = ecgRunMax - ecgRunMin;
      if (pp > 80.0f) {
        float targetScale = pp / 0.70f;
        ecgAmpScale += 0.01f * (targetScale - ecgAmpScale);
      }

      // Pemetaan ke koordinat Y LCD (Tinggi ECG_H = 120px)
      float halfH = (float)(ECG_H / 2);
      int plotY = ECG_CY - (int)((ecgAc / ecgAmpScale) * halfH * 2.0f);
      newEcgY = (int16_t)constrain(plotY, ECG_Y1 + 1, ECG_Y2 - 1);

      // ── DETEKSI R-PEAK & BPM EKG (Calib_ECG_AD8232) ────────────────
      ecgPeakThr = ecgRunMin + 0.60f * pp;
      bool aboveNow = (ecgAc > ecgPeakThr) && (pp > 120.0f);

      if (aboveNow && !ecgIsAbove && (nowMs - lastEcgPeakMs) > REFRACTORY_MS) {
        beatPulseTime = nowMs;
        if (lastEcgPeakMs > 0) {
          float rr = (float)(nowMs - lastEcgPeakMs);
          if (rr >= 300.0f && rr <= 1800.0f) { // Range 33 - 200 BPM valid
            arrDet.onRPeak(rr);   // RR MENTAH (sebelum koreksi outlier calcEcgBPM) -- sama spt training
            rrMs[rrIdx] = rr;
            rrIdx = (rrIdx + 1) % RR_BUF;
            if (rrCnt < RR_BUF) rrCnt++;

            float bpm = calcEcgBPM();
            if (bpm > 30.0f && bpm < 210.0f) {
              curBPM_ECG = bpm;
              ecgHasData = true;
            }
          }
        }
        lastEcgPeakMs = nowMs;
      }
      ecgIsAbove = aboveNow;
    }
  }

  // ── 2. AKUISISI & DSP PPG MAX30102 ──────────────────────────────────
  particleSensor.check();

  int16_t newPpgY = PPG_CY;

  while (particleSensor.available()) {
    redRaw = particleSensor.getRed();
    irRaw  = particleSensor.getIR();
    particleSensor.nextSample();

    fingerOn = (irRaw >= FINGER_THRESH);

    // Deteksi Beat PPG (Cadangan jika EKG Leads-Off)
    if (fingerOn) {
      if (checkForBeat((long)irRaw) == true) {
        if (leadsOff) beatPulseTime = nowMs;
        long delta = nowMs - lastPpgBeat;
        lastPpgBeat = nowMs;

        if (delta > 250 && delta < 3000) {
          float ppgInstBPM = 60.0f / (delta / 1000.0f);
          if (ppgInstBPM < 240 && ppgInstBPM > 30) {
            ppgRates[ppgRateSpot++] = (byte)ppgInstBPM;
            ppgRateSpot %= PPG_RATE_SIZE;

            ppgBeatAvg = 0;
            for (byte x = 0; x < PPG_RATE_SIZE; x++)
              ppgBeatAvg += ppgRates[x];
            ppgBeatAvg /= PPG_RATE_SIZE;
          }
        }
      }

      // SpO2 Buffering (Maxim spo2_algorithm.h)
      if (!bufferFull) {
        redBuffer[sampleIndex] = redRaw;
        irBuffer[sampleIndex]  = irRaw;
        sampleIndex++;

        if (sampleIndex >= BUFFER_SIZE) {
          bufferFull = true;
          maxim_heart_rate_and_oxygen_saturation(irBuffer, bufferLength, redBuffer,
                                                 &spo2, &validSPO2, &heartRate, &validHeartRate);
        }
      } else {
        redBuffer[sampleIndex] = redRaw;
        irBuffer[sampleIndex]  = irRaw;
        sampleIndex++;

        if (sampleIndex >= BUFFER_SIZE) {
          maxim_heart_rate_and_oxygen_saturation(irBuffer, bufferLength, redBuffer,
                                                 &spo2, &validSPO2, &heartRate, &validHeartRate);

          for (byte i = 25; i < BUFFER_SIZE; i++) {
            redBuffer[i - 25] = redBuffer[i];
            irBuffer[i - 25]  = irBuffer[i];
          }
          sampleIndex = 75;
        }
      }
    }

    if (!fingerOn && prevFingerOn) {
      ppgBeatAvg = 0;
      lastPpgBeat = 0;
      for (byte x = 0; x < PPG_RATE_SIZE; x++) ppgRates[x] = 0;
      bufferFull = false;
      sampleIndex = 0;
      spo2 = 0;
      validSPO2 = 0;
    }
    prevFingerOn = fingerOn;
  }

  // Plotting PPG
  if (fingerOn) {
    updatePpgScale((double)irRaw);
    newPpgY = mapToY((float)irRaw, (float)irMin, (float)irMax, PPG_Y1, PPG_Y2);
  } else {
    newPpgY = PPG_CY;
  }

  // ── 3. VISUALISASI DUAL WAVEFORM SWEEP (ECG + PPG) ──────────────────
  uint16_t x = waveX;

  // Bersihkan kolom sweep
  tft.drawFastVLine(x, ECG_Y1 + 1, ECG_H - 2, C_BG);
  tft.drawFastVLine(x, PPG_Y1 + 1, PPG_H - 2, C_BG);

  // Restore grid line
  if (x % 40 == 0) {
    tft.drawFastVLine(x, ECG_Y1 + 1, ECG_H - 2, C_GMIN);
    tft.drawFastVLine(x, PPG_Y1 + 1, PPG_H - 2, C_GMIN);
  }

  // Gambar Sinyal EKG (Hijau Medis)
  if (x > 0) {
    tft.drawLine(x - 1, lastEcgY[x - 1], x, newEcgY, leadsOff ? C_DGREY : C_ECG);
  }
  lastEcgY[x] = newEcgY;

  // Gambar Sinyal PPG (Cyan)
  if (x > 0) {
    tft.drawLine(x - 1, lastPpgY[x - 1], x, newPpgY, fingerOn ? C_PPG : C_DGREY);
  }
  lastPpgY[x] = newPpgY;

  waveX = (waveX + 1) % LCD_W;

  // ── 3b. Deteksi aritmia: cek pemicu window tiap loop (internal gate 5s)
  arrDet.update(nowMs);

  // ── 4. UPDATE TOP HEADER & FOOTER UI ────────────────────────────────
  if (nowMs - lastDisplayMs > 150) {
    lastDisplayMs = nowMs;
    updateTopValues();
    updateFooter(ecgAc);
  }

  // ── 5. SERIAL TELEMETRY OUTPUT ──────────────────────────────────────
  Serial.print(ecgRaw);
  Serial.print(F(", "));
  Serial.print(ecgAc, 1);
  Serial.print(F(", "));
  Serial.print(redRaw);
  Serial.print(F(", "));
  Serial.print(irRaw);
  Serial.print(F(", "));
  Serial.print(curBPM_ECG, 1);
  Serial.print(F(", "));
  Serial.print(spo2);
  Serial.print(F(", "));
  Serial.println(leadsOff ? 1 : 0);
}
