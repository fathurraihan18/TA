/**
 * =====================================================================
 *  KALIBRASI PPG MAX30102 — ESP32 + LCD ILI9488 480x320
 *  SpO2: RMS method (coniferconifer) | BPM: checkForBeat (SparkFun)
 *
 *  PERBAIKAN v3 ("macet tidak menampilkan apapun"):
 *  1. Ganti return→continue di saturation guard (display tetap jalan)
 *  2. Pisahkan display update dari sensor loop (timer-based, 10 FPS)
 *  3. Batasi FIFO ke MAX_BATCH=8 sampel per loop() (cegah WDT timeout)
 *  4. Hanya plotSignal setiap PLOT_EVERY=4 sampel (cukup visual)
 *  5. Hapus font7 (mungkin tidak ter-load) → pakai font4 + setTextSize
 *  6. Tambah yield() di dalam while loop
 *  7. Splash screen awal untuk verifikasi TFT bekerja
 * =====================================================================
 */

#include <Wire.h>
#include <SPI.h>
#include <TFT_eSPI.h>
#include "MAX30105.h"
#include "heartRate.h"

MAX30105 particleSensor;
TFT_eSPI tft = TFT_eSPI();

// ─── I2C ──────────────────────────────────────────────────────────────
#define I2C_SDA  21
#define I2C_SCL  22

// ─── Finger detection (hysteresis) ────────────────────────────────────
#define FINGER_ON    50000UL
#define FINGER_OFF   30000UL

// ─── SpO2 RMS (coniferconifer) ────────────────────────────────────────
#define FRATE      0.95
#define FSPO2      0.7
#define NUM_SMPL   100
#define TIMETOBOOT 3000UL    // ms setelah jari ON sebelum SpO2 dihitung

// ─── Sinyal display ───────────────────────────────────────────────────
#define SCALE      88.0f
#define GMIN       80.0f
#define GMAX       100.0f
#define GCENTER    90.0f

// ─── Performance throttle ─────────────────────────────────────────────
#define MAX_BATCH     8      // max sampel per loop() call (cegah WDT)
#define PLOT_EVERY    4      // plot setiap N sampel (visual 50fps/4=12fps)
#define DISP_INTERVAL 150UL  // ms antar update header/footer

// ─── Layout LCD 480x320 ───────────────────────────────────────────────
#define LCD_W     480
#define LCD_H     320
#define HDR_H     88
#define GRAPH_TOP HDR_H
#define GRAPH_BOT 308
#define GRAPH_H   (GRAPH_BOT - GRAPH_TOP)
#define FOOT_Y    GRAPH_BOT
#define FOOT_H    (LCD_H - FOOT_Y)

// ─── Warna ────────────────────────────────────────────────────────────
#define C_BG     0x0000   // hitam
#define C_WHITE  0xFFFF
#define C_CYAN   0x07FF
#define C_GREEN  0x07E0
#define C_ORANGE 0xFD20
#define C_RED    0xF800
#define C_YELLOW 0xFFE0
#define C_LGREY  0xC618
#define C_MGREY  0x8410
#define C_DGREY  0x2104

// ─── BPM state ────────────────────────────────────────────────────────
#define RATE_SIZE 4
byte  bpmRates[RATE_SIZE] = {0};
byte  bpmSpot  = 0;
long  lastBeat = 0;
float bpmInst  = 0;
int   bpmAvg   = 0;

// ─── SpO2 state ───────────────────────────────────────────────────────
double avered    = 0, aveir    = 0;
double sumredrms = 0, sumirrms = 0;
int    smplIdx   = 0;
double ESpO2     = 95.0;
bool   spo2Valid = false;

// ─── General state ────────────────────────────────────────────────────
bool          fingerOn     = false;
bool          prevFinger   = false;
unsigned long fingerOnTime = 0;
unsigned long dispTime     = 0;
unsigned long beatFlashMs  = 0;
int           plotCount    = 0;   // counter untuk PLOT_EVERY

// ─── Graph buffer ─────────────────────────────────────────────────────
uint16_t gxIdx = 0;
int16_t  lastY[LCD_W];

// ─── State tampilan terakhir (untuk avoid flicker) ────────────────────
int   lastBpmAvg   = -1;
int   lastSpO2disp = -1;
bool  lastFinger   = false;

// ════════════════════════════════════════════════════════════════════
//  I2C Recovery
// ════════════════════════════════════════════════════════════════════
void i2cRecovery() {
  Wire.end();
  pinMode(I2C_SDA, OUTPUT); digitalWrite(I2C_SDA, HIGH);
  pinMode(I2C_SCL, OUTPUT);
  for (int i = 0; i < 9; i++) {
    digitalWrite(I2C_SCL, HIGH); delayMicroseconds(10);
    digitalWrite(I2C_SCL, LOW);  delayMicroseconds(10);
  }
  digitalWrite(I2C_SDA, LOW);  delayMicroseconds(10);
  digitalWrite(I2C_SCL, HIGH); delayMicroseconds(10);
  digitalWrite(I2C_SDA, HIGH); delayMicroseconds(10);
  Wire.begin(I2C_SDA, I2C_SCL);
  delay(50);
  particleSensor.begin(Wire, I2C_SPEED_FAST);
  particleSensor.setup(0x1F, 4, 2, 200, 411, 16384);
  particleSensor.setPulseAmplitudeGreen(0);
  Serial.println("[I2C] Recovery OK");
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Inisialisasi header (hanya sekali di awal / saat finger ON/OFF)
// ════════════════════════════════════════════════════════════════════
void drawHeaderFrame() {
  tft.fillRect(0, 0, LCD_W, HDR_H, C_BG);
  tft.drawFastHLine(0, HDR_H - 1, LCD_W, C_MGREY);
  tft.drawFastVLine(LCD_W / 2, 4, HDR_H - 8, C_DGREY);

  // Label kiri
  tft.setTextColor(C_MGREY, C_BG);
  tft.setTextSize(1);
  tft.drawString("HEART RATE", 10, 5, 2);
  tft.drawString("bpm", 10, 66, 2);

  // Label kanan
  tft.drawString("SpO2", 250, 5, 2);
  tft.drawString("%", 250, 66, 2);
}

// ─── Update angka BPM saja (tanpa redraw label) ──────────────────────
void updateBPM() {
  tft.fillRect(10, 22, 218, 44, C_BG);
  unsigned long now = millis();
  bool flash = (now - beatFlashMs < 120);

  if (fingerOn && bpmAvg > 0) {
    tft.setTextColor(flash ? C_RED : C_YELLOW, C_BG);
    tft.setTextSize(1);
    char buf[8]; snprintf(buf, 8, "%d", bpmAvg);
    tft.drawString(buf, 10, 22, 6);   // font 6 = 48pt (besar, pasti ada)
  } else {
    tft.setTextColor(C_DGREY, C_BG);
    tft.drawString("--", 10, 22, 6);
  }
}

// ─── Update angka SpO2 saja ──────────────────────────────────────────
void updateSpO2Display() {
  tft.fillRect(250, 22, 218, 44, C_BG);
  unsigned long now = millis();
  bool settled = fingerOn && (now - fingerOnTime > TIMETOBOOT);

  if (settled && spo2Valid) {
    int sp = constrain((int)round(ESpO2), 80, 100);
    uint16_t col = (sp >= 95) ? C_GREEN : (sp >= 90) ? C_ORANGE : C_RED;
    tft.setTextColor(col, C_BG);
    tft.setTextSize(1);
    char buf[8]; snprintf(buf, 8, "%d", sp);
    tft.drawString(buf, 250, 22, 6);
  } else if (fingerOn && !settled) {
    unsigned long rem = TIMETOBOOT - (now - fingerOnTime);
    tft.setTextColor(C_MGREY, C_BG);
    tft.setTextSize(1);
    char buf[12]; snprintf(buf, 12, "%.1fs", rem / 1000.0f);
    tft.drawString(buf, 250, 30, 4);
  } else {
    tft.setTextColor(C_DGREY, C_BG);
    tft.drawString("--", 250, 22, 6);
  }
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Graph frame (draw once, or on clear)
// ════════════════════════════════════════════════════════════════════
void drawGraphFrame() {
  tft.fillRect(0, GRAPH_TOP, LCD_W, GRAPH_H + FOOT_H, C_BG);

  // Grid vertikal
  for (uint16_t x = 0; x < LCD_W; x += 48)
    tft.drawFastVLine(x, GRAPH_TOP, GRAPH_H, C_DGREY);
  // Grid horizontal
  for (uint16_t y = GRAPH_TOP + 45; y < GRAPH_BOT; y += 45)
    tft.drawFastHLine(0, y, LCD_W, C_DGREY);
  // Center line
  int cy = GRAPH_TOP + GRAPH_H / 2;
  tft.drawFastHLine(0, cy, LCD_W, C_MGREY);
  // Border
  tft.drawRect(0, GRAPH_TOP, LCD_W, GRAPH_H, C_MGREY);

  // Label Y-axis
  tft.setTextColor(C_DGREY, C_BG);
  tft.setTextSize(1);
  tft.drawString("PPG IR", 4, GRAPH_TOP + 2, 1);

  // Init Y buffer ke tengah
  int midY = GRAPH_TOP + GRAPH_H / 2;
  for (int i = 0; i < LCD_W; i++) lastY[i] = midY;
  gxIdx = 0;
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Footer
// ════════════════════════════════════════════════════════════════════
void drawFooter(uint32_t irV, uint32_t redV, bool settled) {
  tft.fillRect(0, FOOT_Y, LCD_W, FOOT_H, C_BG);
  tft.drawFastHLine(0, FOOT_Y, LCD_W, C_DGREY);
  tft.setTextSize(1);

  char line[80];
  if (!fingerOn) {
    tft.setTextColor(C_ORANGE, C_BG);
    tft.drawString("Letakkan jari pada sensor...", 10, FOOT_Y + 2, 2);
  } else if (!settled) {
    tft.setTextColor(C_CYAN, C_BG);
    snprintf(line, 80, "Memulai...  IR=%luK  RED=%luK", irV/1000, redV/1000);
    tft.drawString(line, 10, FOOT_Y + 2, 2);
  } else {
    tft.setTextColor(C_GREEN, C_BG);
    snprintf(line, 80, "FINGER ON  IR=%luK  RED=%luK  DC=%.0fK",
      irV/1000, redV/1000, aveir/1000.0);
    tft.drawString(line, 10, FOOT_Y + 2, 2);
  }
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Plot satu titik pada sweep
// ════════════════════════════════════════════════════════════════════
void plotSignal(float gv) {
  float norm = (gv - GMIN) / (GMAX - GMIN);
  int newY = GRAPH_BOT - (int)(norm * GRAPH_H);
  newY = constrain(newY, GRAPH_TOP + 1, GRAPH_BOT - 1);

  uint16_t x = gxIdx;

  // Hapus kolom: gambar background dulu
  tft.drawFastVLine(x, GRAPH_TOP + 1, GRAPH_H - 2, C_BG);

  // Restore grid pixels yang terhapus
  if (x % 48 == 0) tft.drawFastVLine(x, GRAPH_TOP + 1, GRAPH_H - 2, C_DGREY);
  for (uint16_t gy = GRAPH_TOP + 45; gy < GRAPH_BOT; gy += 45)
    tft.drawPixel(x, gy, C_DGREY);
  tft.drawPixel(x, GRAPH_TOP + GRAPH_H / 2, C_MGREY);

  // Gambar garis dari titik sebelumnya ke titik baru
  if (x > 0)
    tft.drawLine(x - 1, lastY[x - 1], x, newY, C_CYAN);
  lastY[x] = newY;

  gxIdx = (gxIdx + 1) % LCD_W;
}

// ════════════════════════════════════════════════════════════════════
//  SETUP
// ════════════════════════════════════════════════════════════════════
void setup() {
  Serial.begin(115200);

  // ── TFT init lebih dulu (SPI, terpisah dari I2C) ────────────────────
  tft.init();
  tft.setRotation(1);
  tft.fillScreen(C_BG);

  // ── Splash screen: verifikasi TFT bekerja ───────────────────────────
  tft.setTextColor(C_CYAN, C_BG);
  tft.setTextSize(1);
  tft.drawCentreString("MAX30102 PPG Monitor", 240, 110, 4);
  tft.setTextColor(C_MGREY, C_BG);
  tft.drawCentreString("Inisialisasi sensor...", 240, 160, 2);
  delay(500);

  // ── I2C + Sensor init ────────────────────────────────────────────────
  Wire.begin(I2C_SDA, I2C_SCL);

  if (!particleSensor.begin(Wire, I2C_SPEED_FAST)) {
    tft.fillScreen(C_BG);
    tft.setTextColor(C_RED, C_BG);
    tft.drawCentreString("MAX30102 TIDAK DITEMUKAN", 240, 140, 4);
    tft.setTextColor(C_ORANGE, C_BG);
    tft.drawCentreString("Periksa kabel SDA/SCL/VCC/GND", 240, 185, 2);
    Serial.println("[ERROR] MAX30102 not found");
    while (true) { delay(1000); }
  }

  // KRITIS: brightness 0x1F untuk KEDUA LED (IR dan Red sama)
  // Jangan override Red ke 0x0A → Red terlalu redup → SpO2 salah
  // adcRange=16384 → cegah saturasi saat finger dipasang
  particleSensor.setup(0x1F, 4, 2, 200, 411, 16384);
  particleSensor.setPulseAmplitudeGreen(0);

  // ── Draw UI ──────────────────────────────────────────────────────────
  tft.fillScreen(C_BG);
  drawHeaderFrame();
  updateBPM();
  updateSpO2Display();
  drawGraphFrame();
  drawFooter(0, 0, false);

  Serial.println("=================================================");
  Serial.println("  PPG MAX30102 FINAL — v3");
  Serial.println("  BPM: checkForBeat | SpO2: RMS coniferconifer");
  Serial.println("=================================================");
  Serial.println("IR,RED,graph,BPM,AvgBPM,ESpO2");
}

// ════════════════════════════════════════════════════════════════════
//  LOOP
// ════════════════════════════════════════════════════════════════════
void loop() {
  particleSensor.check();

  int batch = 0;   // hitung sampel per loop() call

  while (particleSensor.available() && batch < MAX_BATCH) {
    batch++;
    uint32_t irVal  = particleSensor.getIR();
    uint32_t redVal = particleSensor.getRed();
    particleSensor.nextSample();
    unsigned long now = millis();

    // ── Guard: saturasi ADC → skip sampel, JANGAN return ────────────
    // Pakai continue bukan return agar display tetap berjalan
    if (irVal >= 262140UL || redVal >= 262140UL) {
      Serial.printf("[WARN] Saturasi IR=%lu RED=%lu → i2cRecovery\n", irVal, redVal);
      i2cRecovery();
      break;   // keluar dari while, kembali ke loop() tanpa hang
    }

    // ── Hysteresis deteksi jari ──────────────────────────────────────
    prevFinger = fingerOn;
    if (fingerOn) {
      if (irVal < FINGER_OFF) {
        fingerOn = false;
        Serial.println("--- Jari dilepas ---");
      }
    } else {
      if (irVal >= FINGER_ON) {
        fingerOn = true;
        fingerOnTime = now;
        // Reset state saat jari baru masuk
        avered = 0; aveir = 0;
        sumredrms = 0; sumirrms = 0; smplIdx = 0;
        bpmAvg = 0; bpmInst = 0; lastBeat = 0;
        for (byte i = 0; i < RATE_SIZE; i++) bpmRates[i] = 0;
        bpmSpot = 0;
        ESpO2 = 95.0; spo2Valid = false;
        plotCount = 0;
        Serial.println("--- Jari terdeteksi ---");
      }
    }

    // ── JARI BARU DILEPAS: reset visual ─────────────────────────────
    if (prevFinger && !fingerOn) {
      drawGraphFrame();   // clear graph
    }

    // ── Plot signal (setiap PLOT_EVERY sampel) ───────────────────────
    plotCount++;
    if (plotCount >= PLOT_EVERY) {
      plotCount = 0;

      float gv = GCENTER;
      bool settled = fingerOn && (now - fingerOnTime > TIMETOBOOT);

      if (fingerOn && settled && aveir > 1000.0) {
        gv = (float)(2.0 * ((double)irVal - aveir) / aveir * SCALE + GCENTER);
        gv = constrain(gv, GMIN, GMAX);
      }
      plotSignal(gv);   // advance sweep satu langkah
    }

    // ── Jika tidak ada jari, skip sisa proses ──────────────────────
    if (!fingerOn) {
      if (now - dispTime > DISP_INTERVAL) {
        dispTime = now;
        uint32_t dIR  = (irVal < 200000) ? irVal : 0;
        uint32_t dRed = (redVal < 200000) ? redVal : 0;
        drawFooter(dIR, dRed, false);
        updateBPM();
        updateSpO2Display();
      }
      yield();
      continue;
    }

    // ── ADA JARI: EMA DC removal ─────────────────────────────────────
    if (avered < 1.0) { avered = (double)redVal; }
    if (aveir  < 1.0) { aveir  = (double)irVal;  }

    double fred = (double)redVal;
    double fir  = (double)irVal;
    avered = avered * FRATE + fred * (1.0 - FRATE);
    aveir  = aveir  * FRATE + fir  * (1.0 - FRATE);

    // ── Akumulasi RMS ────────────────────────────────────────────────
    sumredrms += (fred - avered) * (fred - avered);
    sumirrms  += (fir  - aveir)  * (fir  - aveir);
    smplIdx++;

    bool settled = (now - fingerOnTime > TIMETOBOOT);

    // ── BPM: checkForBeat (SparkFun) ─────────────────────────────────
    if (checkForBeat((long)irVal)) {
      beatFlashMs = now;
      if (lastBeat != 0) {
        long delta = now - lastBeat;
        if (delta > 200 && delta < 3000) {
          bpmInst = 60000.0f / (float)delta;
          if (bpmInst > 20 && bpmInst < 255) {
            bpmRates[bpmSpot++] = (byte)bpmInst;
            bpmSpot %= RATE_SIZE;
            bpmAvg = 0;
            for (byte x = 0; x < RATE_SIZE; x++) bpmAvg += bpmRates[x];
            bpmAvg /= RATE_SIZE;
          }
        }
      }
      lastBeat = now;
    }

    // ── BPM timeout: reset jika >3 detik tidak ada beat ─────────────
    if (lastBeat > 0 && (now - lastBeat) > 3000) {
      bpmAvg = 0; bpmInst = 0;
      for (byte i = 0; i < RATE_SIZE; i++) bpmRates[i] = 0;
      bpmSpot = 0; lastBeat = 0;
    }

    // ── SpO2 RMS: hitung setiap NUM_SMPL=100 sampel ──────────────────
    if (smplIdx >= NUM_SMPL) {
      if (settled && aveir > 1000.0 && avered > 100.0) {
        double R    = (sqrt(sumredrms) / avered) / (sqrt(sumirrms) / aveir);
        double raw  = -23.3 * (R - 0.4) + 100.0;
        if (raw > 70.0 && raw < 110.0) {
          ESpO2    = FSPO2 * ESpO2 + (1.0 - FSPO2) * raw;
          ESpO2    = constrain(ESpO2, 80.0, 100.0);
          spo2Valid = true;
        }
        Serial.printf("[SpO2] R=%.4f raw=%.1f ESpO2=%.1f\n", R, raw, ESpO2);
      }
      sumredrms = 0; sumirrms = 0; smplIdx = 0;
    }

    // ── Update display (DISP_INTERVAL ms) ────────────────────────────
    if (now - dispTime > DISP_INTERVAL) {
      dispTime = now;
      updateBPM();
      updateSpO2Display();
      drawFooter(irVal, redVal, settled);
    }

    // ── Serial tiap PLOT_EVERY sampel (kurangi banjir serial) ────────
    if (plotCount == 0) {
      bool s2 = fingerOn && (now - fingerOnTime > TIMETOBOOT);
      float gv2 = GCENTER;
      if (s2 && aveir > 1000.0)
        gv2 = constrain((float)(2.0*((double)irVal-aveir)/aveir*SCALE+GCENTER), GMIN, GMAX);
      Serial.printf("IR=%lu,RED=%lu,graph=%.1f,BPM=%.0f,Avg=%d,SpO2=%.1f\n",
        irVal, redVal, gv2, bpmInst, bpmAvg, ESpO2);
    }

    yield();   // feed WDT + allow background tasks
  }
}
