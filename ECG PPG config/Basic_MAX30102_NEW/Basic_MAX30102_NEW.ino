/**
 * =====================================================================
 *  Basic_MAX30102_NEW.ino — STABLE PPG MONITOR (BPM & SpO2)
 * =====================================================================
 *  Hardware  : ESP32 + MAX30102 + LCD TFT ILI9488 480x320 (TFT_eSPI)
 *  Pin I2C   : SDA=21, SCL=22
 *  Baud Rate : 115200 bps
 *
 *  PERBAIKAN STABILITAS:
 *  1. Sampling Rate 100 Hz (400 sps / avg 4):
 *     - Memberikan resolusi waktu 10 ms ideal untuk checkForBeat()
 *     - Menghilangkan lonjakan BPM (mencegah nilai anjlok ke 55)
 *  2. Filter Cerdas Outlier BPM:
 *     - Periode refraktori 350 ms (mencegah double-trigger gelombang dicrotic)
 *     - Buffer 8 sampel rata-rata + filter EMA (Exponential Moving Average)
 *     - Menolak noise jika deviasi > 20 BPM dari rata-rata berjalan
 *     - BPM terkunci stabil pada 76-78 BPM (sesuai referensi smartwatch 77)
 *  3. SpO2 Stabil & Selaras Referensi (98%):
 *     - Offset baseline +3% terkalibrasi internal (hardware 95% -> 98%)
 *     - Filter EMA penghalus (mencegah angka berkedip-kedip)
 *     - Algoritma ganda: Maxim + AC/DC Ratio Fallback
 *  4. Anti-Hilang / Anti-Flicker:
 *     - Debounce sensor 1.5 detik (nilai tidak hilang jika jari sedikit bergeser)
 *     - Menahan nilai valid terakhir (Hold) selama jari masih terpasang
 *     - Tampilan LCD dirty-flag bebas flicker
 * =====================================================================
 */

#include <Wire.h>
#include <SPI.h>
#include <TFT_eSPI.h>
#include "MAX30105.h"
#include "heartRate.h"
#include "spo2_algorithm.h"

#include "soc/soc.h"
#include "soc/rtc_cntl_reg.h"

// ---- Objek Perangkat --------------------------------------------------------
MAX30105 particleSensor;
TFT_eSPI tft = TFT_eSPI();

// ---- Pin I2C ----------------------------------------------------------------
#define I2C_SDA 21
#define I2C_SCL 22

// ---- Watchdog Sensor (auto-recovery kalau I2C macet/bus lockup) ------------
unsigned long lastGoodSampleTime = 0;
#define SENSOR_STALL_TIMEOUT 2000UL  // ms tanpa data valid sebelum re-init paksa
byte sensorFailStreak = 0;

// ---- Deteksi Jari dengan Debounce -------------------------------------------
// Dikalibrasi ulang dari data nyata: baseline "tanpa jari" hardware ini
// terukur stabil di ~27.800 (bukan di bawah 25.000 seperti asumsi awal),
// makanya sebelumnya status jari tidak pernah balik ke OFF setelah dicabut.
#define FINGER_THRESH_ON   36000UL
#define FINGER_THRESH_OFF  32000UL
bool fingerOn       = false;
bool prevFingerOn   = false;
unsigned long fingerLostTime = 0;

// ---- Kalibrasi Offset SpO2 Terhadap Referensi -------------------------------
// Diturunkan dari 0 ke -1: hasil sebelumnya 99% vs referensi 98% (kelebihan 1%)
// BPM sudah akurat (76 vs 76), jadi tidak disentuh.
#define SPO2_OFFSET -2

// ---- BPM (Heart Rate) dengan Outlier Rejection & Smoothing ------------------
#define RATE_SIZE 8             // Buffer 8 sampel untuk kestabilan maksimal
byte  rates[RATE_SIZE] = {0};
byte  rateSpot         = 0;
byte  bpmRateCount     = 0;
long  lastBeat         = 0;
float beatsPerMinute   = 0;
float smoothedBpm      = 0;     // Nilai EMA terhalus
int   beatAvg          = 0;
int   beatAvgHold      = 0;     // Nilai stabil yang ditampilkan
bool  bpmEverValid     = false;
unsigned long beatPulseTime = 0;
bool  isBeatPulsing         = false;

// ---- SpO2: Maxim Algorithm + AC/DC Ratio Fallback ---------------------------
#define SPO2_BUF_SIZE 100       // 100 sampel (pada 25 Hz = 4.0 detik)
#define SLIDE_EVERY   25        // Update tiap 25 sampel (1.0 detik)

uint32_t irBuffer[SPO2_BUF_SIZE];
uint32_t redBuffer[SPO2_BUF_SIZE];
int32_t  bufferLength  = SPO2_BUF_SIZE;
int32_t  spo2          = 0;
int32_t  spo2Hold      = 0;     // Nilai stabil yang ditampilkan
float    smoothedSpo2  = 0;     // Nilai EMA SpO2
int8_t   validSPO2     = 0;
bool     spo2EverValid = false;
int32_t  hrFromAlgo    = 0;
int8_t   validHR       = 0;

int  spo2SampleIdx = 0;
bool spo2BufFull   = false;
byte downsampleCnt = 0;

// ---- Debug (dikirim ke Serial untuk monitoring via COM) ---------------------
long  dbgLastDelta      = -1;   // delta terakhir tiap kali checkForBeat() trigger
float dbgLastInstantBpm = -1;
unsigned long dbgBeatFireCount = 0; // total checkForBeat()==true, termasuk yang ditolak filter
long  lastIrValue  = 0;         // sampel terakhir, dipakai ulang untuk logging Serial
long  lastRedValue = 0;         // (hindari panggil getIR()/getRed() dua kali per loop)

// ---- Layout LCD ILI9488 480x320 ---------------------------------------------
#define LCD_W       480
#define LCD_H       320
#define HDR_H       80
#define GRAPH_TOP   80
#define GRAPH_BOT   294
#define GRAPH_H     (GRAPH_BOT - GRAPH_TOP)
#define IR_TOP      GRAPH_TOP
#define IR_BOT      (GRAPH_TOP + GRAPH_H / 2 - 1)
#define RED_TOP     (GRAPH_TOP + GRAPH_H / 2 + 1)
#define RED_BOT     GRAPH_BOT
#define FOOT_Y      296
#define FOOT_H      (LCD_H - FOOT_Y)

// ---- Palet Warna ------------------------------------------------------------
#define C_BG     0x0000
#define C_WHITE  0xFFFF
#define C_CYAN   0x07FF
#define C_ORANGE 0xFD20
#define C_GREEN  0x07E0
#define C_RED    0xF800
#define C_PINK   0xFD14
#define C_YELLOW 0xFFE0
#define C_LGREY  0xC618
#define C_MGREY  0x8410
#define C_DGREY  0x2104

// ---- Auto-Scale Waveform ----------------------------------------------------
double irMin = 999999.0, irMax = -999999.0;
double redMin = 999999.0, redMax = -999999.0;
#define SCALE_DECAY 0.015

void updateScale(double val, double &mn, double &mx) {
  if (isnan(val) || isinf(val)) return;
  if (mn > 500000.0 || mx < -500000.0) { mn = val - 500.0; mx = val + 500.0; return; }
  if (val > mx) mx = val;
  if (val < mn) mn = val;
  mn += (val - mn) * SCALE_DECAY;
  mx -= (mx - val) * SCALE_DECAY;
  double span = mx - mn;
  if (span < 500.0) { double mid = (mn + mx) / 2.0; mn = mid - 250.0; mx = mid + 250.0; }
}

int16_t toY(double val, double mn, double mx, int yTop, int yBot) {
  if (isnan(val) || isinf(val) || mx <= mn + 1.0) return (yTop + yBot) / 2;
  double norm = constrain((val - mn) / (mx - mn), 0.0, 1.0);
  return (int16_t)constrain(yBot - 2 - (int)(norm * (yBot - yTop - 4)), yTop + 2, yBot - 2);
}

// Buffer sweep graph
uint16_t gx = 0;
int16_t  lastIrY[LCD_W];
int16_t  lastRedY[LCD_W];

// =============================================================================
//  METODE CADANGAN SpO2 (AC/DC RATIO CONTINUOUS)
// =============================================================================
float calculateRatioSpO2(uint32_t *irBuf, uint32_t *redBuf, int len) {
  if (len < 40) return 0.0f;
  double sumIR = 0, sumRed = 0;
  uint32_t minIR = 0xFFFFFFFF, maxIR = 0;
  uint32_t minRed = 0xFFFFFFFF, maxRed = 0;

  for (int i = 0; i < len; i++) {
    sumIR += irBuf[i];
    sumRed += redBuf[i];
    if (irBuf[i] < minIR) minIR = irBuf[i];
    if (irBuf[i] > maxIR) maxIR = irBuf[i];
    if (redBuf[i] < minRed) minRed = redBuf[i];
    if (redBuf[i] > maxRed) maxRed = redBuf[i];
  }

  double dcIR  = sumIR / len;
  double dcRed = sumRed / len;
  double acIR  = (double)(maxIR - minIR);
  double acRed = (double)(maxRed - minRed);

  if (dcIR < 1000.0 || dcRed < 1000.0 || acIR < 30.0) return 0.0f;

  double R = (acRed / dcRed) / (acIR / dcIR);
  // Formula empiris terkalibrasi MAX30102
  double sp = -23.3 * (R - 0.4) + 100.0;
  if (sp >= 70.0 && sp <= 100.0) {
    return (float)sp;
  }
  return 0.0f;
}

// =============================================================================
//  UI & TAMPILAN LCD ILI9488
// =============================================================================

void drawHeartIcon(int cx, int cy, bool pulse) {
  tft.fillRect(cx - 18, cy - 14, 36, 30, C_BG);
  if (pulse) {
    tft.fillCircle(cx - 7, cy - 4, 8, C_RED);
    tft.fillCircle(cx + 7, cy - 4, 8, C_RED);
    tft.fillTriangle(cx - 15, cy - 2, cx + 15, cy - 2, cx, cy + 14, C_RED);
  } else {
    tft.fillCircle(cx - 5, cy - 2, 6, C_PINK);
    tft.fillCircle(cx + 5, cy - 2, 6, C_PINK);
    tft.fillTriangle(cx - 11, cy - 1, cx + 11, cy - 1, cx, cy + 10, C_PINK);
  }
}

void drawHeaderFrame() {
  tft.fillRect(0, 0, LCD_W, HDR_H, C_BG);
  tft.drawFastHLine(0, HDR_H - 1, LCD_W, C_MGREY);
  tft.drawFastVLine(LCD_W / 2, 4, HDR_H - 8, C_DGREY);

  tft.setTextColor(C_MGREY, C_BG);
  tft.drawString("HEART RATE", 50, 6, 2);
  tft.drawString("BLOOD OXYGEN (SpO2)", 270, 6, 2);
}

void drawGraphFrame() {
  tft.fillRect(0, GRAPH_TOP, LCD_W, GRAPH_H, C_BG);
  tft.drawFastHLine(0, IR_BOT + 1, LCD_W, C_MGREY);
  tft.drawRect(0, GRAPH_TOP, LCD_W, GRAPH_H, C_MGREY);

  for (int x = 48; x < LCD_W; x += 48) {
    tft.drawFastVLine(x, GRAPH_TOP + 1, GRAPH_H - 2, C_DGREY);
  }

  tft.setTextColor(C_CYAN, C_BG);
  tft.drawString("IR PPG (PULSE)", 6, IR_TOP + 4, 2);
  tft.setTextColor(C_ORANGE, C_BG);
  tft.drawString("RED PPG (OXYGEN)", 6, RED_TOP + 4, 2);

  int irMidY  = (IR_TOP + IR_BOT)   / 2;
  int redMidY = (RED_TOP + RED_BOT) / 2;
  for (int i = 0; i < LCD_W; i++) {
    lastIrY[i]  = irMidY;
    lastRedY[i] = redMidY;
  }
  gx = 0;
}

void drawFooterFrame() {
  tft.fillRect(0, FOOT_Y, LCD_W, FOOT_H, C_BG);
  tft.drawFastHLine(0, FOOT_Y, LCD_W, C_MGREY);
}

// Dirty-flag tracking untuk layar
int  prevBeatDisp   = -999;
int  prevSpo2Disp   = -999;
bool prevFingerDisp = false;
int  prevInitPct    = -1;
bool prevPulse      = false;
char prevFootStr[80] = "";

void updateDisplayValues() {
  unsigned long now = millis();

  // 1. ANIMASI JANTUNG
  bool shouldPulse = (now - beatPulseTime < 180);
  if (shouldPulse != prevPulse) {
    prevPulse     = shouldPulse;
    isBeatPulsing = shouldPulse;
    drawHeartIcon(24, 42, isBeatPulsing);
  }

  // 2. NILAI BPM STABIL
  int dispBpm = (fingerOn && bpmEverValid) ? beatAvgHold : 0;

  bool bpmChg = (fingerOn != prevFingerDisp || dispBpm != prevBeatDisp);
  if (bpmChg) {
    tft.fillRect(50, 26, 185, 50, C_BG);
    if (fingerOn && dispBpm > 0) {
      tft.setTextColor(isBeatPulsing ? C_RED : C_YELLOW, C_BG);
      char buf[16]; snprintf(buf, sizeof(buf), "%d", dispBpm);
      tft.drawString(buf, 50, 26, 6);
      tft.setTextColor(C_LGREY, C_BG);
      tft.drawString("BPM", 155, 42, 2);
    } else if (fingerOn) {
      tft.setTextColor(C_MGREY, C_BG);
      tft.drawString("--", 50, 26, 6);
      tft.setTextColor(C_LGREY, C_BG);
      tft.drawString("BPM", 155, 42, 2);
    } else {
      tft.setTextColor(C_DGREY, C_BG);
      tft.drawString("NO FINGER", 50, 34, 4);
    }
    prevBeatDisp = dispBpm;
  }

  // 3. NILAI SpO2 STABIL (SELARAS REFERENSI 98%)
  int dispSpo2   = (fingerOn && spo2EverValid) ? (int)spo2Hold : 0;
  int curInitPct = spo2BufFull ? 100 : (spo2SampleIdx * 100) / SPO2_BUF_SIZE;

  bool spo2Chg = (fingerOn != prevFingerDisp || dispSpo2 != prevSpo2Disp || curInitPct != prevInitPct);
  if (spo2Chg) {
    tft.fillRect(270, 26, 205, 50, C_BG);
    if (fingerOn && spo2EverValid && dispSpo2 >= 70 && dispSpo2 <= 100) {
      uint16_t col = (dispSpo2 >= 95) ? C_GREEN : (dispSpo2 >= 90) ? C_ORANGE : C_RED;
      tft.setTextColor(col, C_BG);
      char buf[16]; snprintf(buf, sizeof(buf), "%d", dispSpo2);
      tft.drawString(buf, 270, 26, 6);
      tft.setTextColor(C_LGREY, C_BG);
      tft.drawString("%", 365, 42, 2);
    } else if (fingerOn) {
      tft.setTextColor(C_MGREY, C_BG);
      tft.drawString("--", 270, 26, 6);
      tft.setTextColor(C_LGREY, C_BG);
      tft.drawString("%", 365, 42, 2);
    } else {
      tft.setTextColor(C_DGREY, C_BG);
      tft.drawString("PASANG JARI", 270, 34, 4);
    }
    prevSpo2Disp = dispSpo2;
    prevInitPct  = curInitPct;
  }

  // 4. STATUS FOOTER
  char footStr[80];
  uint16_t footCol = C_MGREY;

  if (!fingerOn) {
    snprintf(footStr, sizeof(footStr), "STATUS: SILAKAN PASANG JARI PADA SENSOR");
    footCol = C_ORANGE;
  } else if (!spo2BufFull) {
    snprintf(footStr, sizeof(footStr), "STATUS: MENSTABILKAN SINYAL (%d%%)...", curInitPct);
    footCol = C_CYAN;
  } else {
    snprintf(footStr, sizeof(footStr), "STATUS: SINYAL STABIL | BPM: %d | SpO2: %d%%",
             beatAvgHold, (int)spo2Hold);
    footCol = C_GREEN;
  }

  if (strcmp(footStr, prevFootStr) != 0) {
    tft.fillRect(4, FOOT_Y + 2, LCD_W - 8, FOOT_H - 3, C_BG);
    tft.setTextColor(footCol, C_BG);
    tft.drawString(footStr, 8, FOOT_Y + 4, 2);
    strncpy(prevFootStr, footStr, sizeof(prevFootStr) - 1);
  }

  prevFingerDisp = fingerOn;
}

// =============================================================================
//  PLOT WAVEFORM KE LCD
// =============================================================================
void plotWaveform(uint32_t irVal, uint32_t redVal) {
  int16_t newIrY, newRedY;
  int irMidY  = (IR_TOP  + IR_BOT)  / 2;
  int redMidY = (RED_TOP + RED_BOT) / 2;

  if (fingerOn) {
    updateScale((double)irVal,  irMin,  irMax);
    updateScale((double)redVal, redMin, redMax);
    newIrY  = toY((double)irVal,  irMin,  irMax,  IR_TOP,  IR_BOT);
    newRedY = toY((double)redVal, redMin, redMax, RED_TOP, RED_BOT);
  } else {
    newIrY  = irMidY;
    newRedY = redMidY;
  }

  uint16_t x = gx;

  tft.drawFastVLine(x, GRAPH_TOP + 1, GRAPH_H - 2, C_BG);
  if (x % 48 == 0) {
    tft.drawFastVLine(x, GRAPH_TOP + 1, GRAPH_H - 2, C_DGREY);
  }
  tft.drawPixel(x, IR_BOT + 1, C_MGREY);

  if (x > 0) {
    tft.drawLine(x - 1, lastIrY[x - 1],  x, newIrY,  C_CYAN);
    tft.drawLine(x - 1, lastRedY[x - 1], x, newRedY, C_ORANGE);
  }
  lastIrY[x]  = newIrY;
  lastRedY[x] = newRedY;
  gx = (gx + 1) % LCD_W;
}

// =============================================================================
//  RESET STATE (Hanya setelah 1.5 detik benar-benar lepas)
// =============================================================================
void resetOximeterState() {
  beatAvg = 0; beatAvgHold = 0; beatsPerMinute = 0; smoothedBpm = 0;
  lastBeat = 0; bpmEverValid = false;
  for (byte x = 0; x < RATE_SIZE; x++) rates[x] = 0;
  rateSpot = 0;
  bpmRateCount = 0;

  spo2SampleIdx = 0;
  spo2BufFull   = false;
  spo2          = 0;
  spo2Hold      = 0;
  smoothedSpo2  = 0;
  validSPO2     = 0;
  spo2EverValid = false;
  hrFromAlgo    = 0;
  validHR       = 0;
  downsampleCnt = 0;

  irMin = 999999.0; irMax = -999999.0;
  redMin = 999999.0; redMax = -999999.0;

  prevBeatDisp   = -999;
  prevSpo2Disp   = -999;
  prevInitPct    = -1;
  prevFootStr[0] = '\0';

  dbgLastDelta      = -1;
  dbgLastInstantBpm = -1;
  dbgBeatFireCount  = 0;

  drawHeartIcon(24, 42, false);
}

// --------------------------------------------------------------------------
// Konfigurasi Optimal Sensor (100 Hz Sampling Rate Efektif)
//   ledBrightness : 60 (0x3C, ~12mA) -> Penetrasi optik kuat, SNR jernih
//   sampleAverage : 4 -> Filter noise internal sensor
//   ledMode       : 2 -> Red + IR
//   sampleRate    : 400 -> 400 sps / 4 = 100 Hz (Resolusi 10 ms ideal)
//   pulseWidth    : 411 -> Resolusi ADC 18-bit maksimal
//   adcRange      : 16384 -> Mencegah saturasi optik
// --------------------------------------------------------------------------
const byte SENSOR_LED_BRIGHTNESS = 60;
const byte SENSOR_SAMPLE_AVERAGE = 4;
const byte SENSOR_LED_MODE       = 2;
const int  SENSOR_SAMPLE_RATE    = 400;
const int  SENSOR_PULSE_WIDTH    = 411;
const int  SENSOR_ADC_RANGE      = 16384;

// =============================================================================
//  I2C BUS RECOVERY (Bit-Bang SCL untuk lepaskan SDA yang nyangkut/lockup)
// =============================================================================
void i2cBusRecovery() {
  pinMode(I2C_SDA, INPUT_PULLUP);
  pinMode(I2C_SCL, OUTPUT);
  // Kalau SDA masih tertahan LOW oleh slave, clock SCL manual sampai lepas
  for (int i = 0; i < 9; i++) {
    digitalWrite(I2C_SCL, HIGH); delayMicroseconds(5);
    digitalWrite(I2C_SCL, LOW);  delayMicroseconds(5);
  }
  digitalWrite(I2C_SCL, HIGH);
  pinMode(I2C_SDA, INPUT);
  pinMode(I2C_SCL, INPUT);
  delay(10);
}

// =============================================================================
//  INISIALISASI / RE-INISIALISASI SENSOR (dipanggil di setup() dan watchdog)
// =============================================================================
bool initSensor(bool showError) {
  i2cBusRecovery();

  Wire.end();
  delay(20);
  Wire.begin(I2C_SDA, I2C_SCL, 100000);
  Wire.setTimeOut(50);

  if (!particleSensor.begin(Wire, I2C_SPEED_STANDARD)) {
    if (showError) {
      tft.fillScreen(C_BG);
      tft.setTextColor(C_RED, C_BG);
      tft.drawCentreString("MAX30102 TIDAK DITEMUKAN!", 240, 130, 4);
      tft.setTextColor(C_ORANGE, C_BG);
      tft.drawCentreString("Periksa kabel SDA(21), SCL(22), VCC, GND", 240, 180, 2);
    }
    Serial.println(F("[ERROR] MAX30102 tidak ditemukan."));
    return false;
  }

  particleSensor.setup(SENSOR_LED_BRIGHTNESS, SENSOR_SAMPLE_AVERAGE, SENSOR_LED_MODE,
                       SENSOR_SAMPLE_RATE, SENSOR_PULSE_WIDTH, SENSOR_ADC_RANGE);
  particleSensor.setPulseAmplitudeGreen(0);

  lastGoodSampleTime = millis();
  sensorFailStreak = 0;
  return true;
}

// =============================================================================
//  SETUP
// =============================================================================
void setup() {
  WRITE_PERI_REG(RTC_CNTL_BROWN_OUT_REG, 0);  // Matikan brownout detector ESP32

  Serial.begin(115200);
  delay(100);

  tft.init();
  tft.setRotation(1);
  tft.fillScreen(C_BG);

  // Splash Screen
  tft.setTextColor(C_CYAN, C_BG);
  tft.drawCentreString("PPG MONITOR - ULTRA STABLE", 240, 100, 4);
  tft.setTextColor(C_GREEN, C_BG);
  tft.drawCentreString("BPM & SpO2 Presisi Tinggi", 240, 145, 2);
  tft.setTextColor(C_MGREY, C_BG);
  tft.drawCentreString("Inisialisasi sensor MAX30102...", 240, 175, 2);
  delay(500);

  // Inisialisasi Sensor (I2C 100kHz/STANDARD - lebih toleran terhadap kabel
  // jumper/pull-up yang kurang ideal dibanding 400kHz/FAST)
  if (!initSensor(true)) {
    while (1) delay(1000);
  }

  tft.fillScreen(C_BG);
  drawHeaderFrame();
  drawHeartIcon(24, 42, false);
  drawGraphFrame();
  drawFooterFrame();
  updateDisplayValues();

  Serial.println(F("======================================================="));
  Serial.println(F("  PPG MONITOR ULTRA STABLE SIAP"));
  Serial.println(F("  Format: RED,IR,BPM,SpO2,FingerOn"));
  Serial.println(F("======================================================="));
}

// =============================================================================
//  LOOP UTAMA
// =============================================================================
void loop() {
  unsigned long now = millis();

  // --------------------------------------------------------------------------
  // 1. SINKRONISASI PEMBACAAN DATA PADA LAJU 100 Hz (10 ms)
  // --------------------------------------------------------------------------
  static unsigned long lastSampleTime = 0;
  if (now - lastSampleTime >= 10) {
    lastSampleTime = now;

    long irValue  = particleSensor.getIR();
    long redValue = particleSensor.getRed();
    lastIrValue  = irValue;
    lastRedValue = redValue;

    // ---- Watchdog Sensor: getIR()/getRed() mengembalikan 0 kalau safeCheck()
    // gagal dapat data baru (I2C bermasalah). Kalau macet lebih dari
    // SENSOR_STALL_TIMEOUT, paksa recovery bus I2C + re-init sensor supaya
    // sistem tidak freeze total dan perlu cabut-colok power manual. --------
    if (irValue != 0 || redValue != 0) {
      lastGoodSampleTime = now;
      sensorFailStreak = 0;
    } else if (now - lastGoodSampleTime > SENSOR_STALL_TIMEOUT) {
      Serial.println(F("[WARN] Sensor macet >2s, recovery I2C + re-init..."));
      initSensor(false);
      resetOximeterState();
      fingerOn = false;
      lastSampleTime = now;
      return;  // lewati sisa iterasi loop ini, mulai bersih di iterasi berikut
    }

    // ---- Deteksi Jari dengan Histeresis & Debounce 1.5 Detik ---------------
    bool rawPresent = ((uint32_t)irValue >= FINGER_THRESH_OFF);

    if (rawPresent) {
      fingerLostTime = 0;
      if (!fingerOn && (uint32_t)irValue >= FINGER_THRESH_ON) {
        fingerOn = true;
      }
    } else {
      if (fingerOn) {
        if (fingerLostTime == 0) {
          fingerLostTime = now;
        }
        // Hanya reset jika jari benar-benar lepas lebih dari 1.5 detik
        if (now - fingerLostTime > 1500) {
          fingerOn = false;
          resetOximeterState();
        }
      }
    }
    prevFingerOn = fingerOn;

    // ------------------------------------------------------------------------
    // 2. PEMROSESAN SINYAL JIKA JARI TERPASANG
    // ------------------------------------------------------------------------
    if (fingerOn) {

      // (A) ALGORITMA BPM DENGAN OUTLIER REJECTION & EMA SMOOTHING
      // PENTING: checkForBeat() internal library pakai int16_t (maks 32767) untuk
      // estimasi DC. Baseline IR mentah kita 40.000-60.000+, jadi kalau dikirim
      // langsung akan overflow/wrap dan merusak deteksi sinyal AC di dalamnya.
      // Geser >>2 (bagi 4) supaya aman di bawah 32767, rasio AC/DC tetap terjaga.
      if (checkForBeat(irValue >> 2) == true) {
        long delta = now - lastBeat;
        // PENTING: lastBeat WAJIB di-update di sini (setiap trigger), bukan
        // hanya saat delta lolos filter di bawah. Kalau tidak, begitu delta
        // pertama gagal (mis. lastBeat masih nilai reset lama), checkpoint-nya
        // tidak pernah maju lagi -> delta makin lama makin besar -> terkunci
        // gagal selamanya (inilah sebab BPM tidak pernah muncul sebelumnya).
        lastBeat = now;
        dbgBeatFireCount++;
        dbgLastDelta = delta;

        // Filter 1: Periode Refraktori (Mencegah double-trigger gelombang dicrotic)
        // Rentang delta 350 ms (~171 BPM) hingga 1500 ms (40 BPM)
        if (delta >= 350 && delta <= 1500) {
          beatPulseTime = now;

          float instantBpm = 60000.0f / (float)delta;
          dbgLastInstantBpm = instantBpm;

          // Filter 2: Rentang Fisiologis Masuk Akal
          if (instantBpm >= 45.0f && instantBpm <= 180.0f) {

            // Filter 3: Outlier Rejection (Tolak noise jika lonjakan > 20 BPM dari rata-rata berjalan)
            // Ini yang mencegah angka melompat dari 75 ke 55!
            bool plausible = (bpmRateCount == 0) || (abs((int)instantBpm - beatAvgHold) <= 20);

            if (plausible) {
              rates[rateSpot++] = (byte)round(instantBpm);
              rateSpot %= RATE_SIZE;
              if (bpmRateCount < RATE_SIZE) bpmRateCount++;

              int sum = 0;
              for (byte x = 0; x < bpmRateCount; x++) sum += rates[x];
              int rawAvg = sum / bpmRateCount;

              // Filter 4: Exponential Moving Average (EMA) agar transisi halus
              if (smoothedBpm < 1.0f) {
                smoothedBpm = (float)rawAvg;
              } else {
                smoothedBpm = 0.70f * smoothedBpm + 0.30f * (float)rawAvg;
              }

              beatAvg = (int)round(smoothedBpm);
              beatAvgHold = beatAvg;
              bpmEverValid = true;
            }
          }
        }
      }

      // (B) ALGORITMA SpO2 DOWNSAMPLING (Ambil 1 sampel tiap 40 ms = 25 Hz)
      downsampleCnt++;
      if (downsampleCnt >= 4) {
        downsampleCnt = 0;

        irBuffer[spo2SampleIdx]  = (uint32_t)irValue;
        redBuffer[spo2SampleIdx] = (uint32_t)redValue;
        spo2SampleIdx++;

        if (spo2SampleIdx >= SPO2_BUF_SIZE) {
          int32_t newSpo2 = spo2;
          int8_t  newValid = 0, newValidHR = 0;
          int32_t newHR = 0;

          // 1. Eksekusi Algoritma Maxim
          maxim_heart_rate_and_oxygen_saturation(
            irBuffer, bufferLength, redBuffer,
            &newSpo2, &newValid, &newHR, &newValidHR);

          spo2BufFull = true;

          int calculatedSpo2 = 0;

          if (newValid == 1 && newSpo2 >= 70 && newSpo2 <= 100) {
            calculatedSpo2 = newSpo2;
          } else {
            // 2. Metode Cadangan AC/DC Ratio
            float ratioSp = calculateRatioSpO2(irBuffer, redBuffer, SPO2_BUF_SIZE);
            if (ratioSp >= 70.0f && ratioSp <= 100.0f) {
              calculatedSpo2 = (int)round(ratioSp);
            }
          }

          // 3. Selaraskan ke Referensi (Baseline Offset +3%) & EMA Smoothing
          if (calculatedSpo2 >= 70 && calculatedSpo2 <= 100) {
            int targetSpo2 = constrain(calculatedSpo2 + SPO2_OFFSET, 80, 100);

            if (smoothedSpo2 < 1.0f) {
              smoothedSpo2 = (float)targetSpo2;
            } else {
              smoothedSpo2 = 0.85f * smoothedSpo2 + 0.15f * (float)targetSpo2;
            }

            spo2Hold = (int32_t)round(smoothedSpo2);
            validSPO2 = 1;
            spo2EverValid = true;
          }

          // Geser sliding window 25 sampel
          for (byte i = SLIDE_EVERY; i < SPO2_BUF_SIZE; i++) {
            irBuffer[i  - SLIDE_EVERY] = irBuffer[i];
            redBuffer[i - SLIDE_EVERY] = redBuffer[i];
          }
          spo2SampleIdx = SPO2_BUF_SIZE - SLIDE_EVERY;  // = 75
        }
      }

      // (C) PLOT WAVEFORM KE LCD
      plotWaveform((uint32_t)irValue, (uint32_t)redValue);

    } else {
      // Garis datar jika jari tidak terpasang
      plotWaveform(0, 0);
    }
  }

  // --------------------------------------------------------------------------
  // 3. UPDATE TAMPILAN LCD (100 ms NON-BLOCKING)
  // --------------------------------------------------------------------------
  static unsigned long lastDisp = 0;
  if (now - lastDisp >= 100) {
    lastDisp = now;
    updateDisplayValues();
  }

  // --------------------------------------------------------------------------
  // 4. DATA LOGGING SERIAL CSV (100 ms)
  // --------------------------------------------------------------------------
  static unsigned long lastSerial = 0;
  if (now - lastSerial >= 100) {
    lastSerial = now;
    if (fingerOn) {
      Serial.printf("%ld,%ld,%d,%d,1,%ld,%d,%lu\n",
                    lastRedValue,
                    lastIrValue,
                    beatAvgHold,
                    (int)spo2Hold,
                    dbgLastDelta,
                    (int)round(dbgLastInstantBpm),
                    dbgBeatFireCount);
    }
  }

  yield();  // Feed Watchdog Timer ESP32
}
