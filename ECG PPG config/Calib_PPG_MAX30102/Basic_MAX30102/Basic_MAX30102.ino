/**
 * =====================================================================
 *  Basic_MAX30102.ino — RESPONSIVE PPG MONITOR (BPM + SpO2 + RAW LCD)
 * =====================================================================
 *  Fitur:
 *  1. Algoritma BPM Cepat & Responsif (SurtrTech + SparkFun heartRate.h)
 *  2. Animasi Denyut Jantung Real-Time (Pulsing Heart Indicator di LCD)
 *  3. Perhitungan Saturasi Oksigen SpO2 (Maxim spo2_algorithm.h)
 *  4. Visualisasi Dual-Waveform Raw Sinyal (Cyan IR + Orange RED)
 *  5. Disesuaikan khusus untuk Layar TFT LCD ILI9488 480x320 (TFT_eSPI)
 *
 *  Hardware: ESP32 + MAX30102 + LCD ILI9488 (480x320)
 *  Pin I2C : SDA=21, SCL=22
 * =====================================================================
 */

#include <Wire.h>
#include <SPI.h>
#include <TFT_eSPI.h>
#include "MAX30105.h"
#include "heartRate.h"
#include "spo2_algorithm.h"

MAX30105 particleSensor;
TFT_eSPI tft = TFT_eSPI();

// ─── Pin I2C ─────────────────────────────────────────────────────────
#define I2C_SDA 21
#define I2C_SCL 22

// ─── Variabel BPM Cepat (SurtrTech / SparkFun) ───────────────────────
const byte RATE_SIZE = 4;
byte rates[RATE_SIZE] = {0};
byte rateSpot = 0;
long lastBeat = 0;
float beatsPerMinute = 0;
int beatAvg = 0;
unsigned long beatPulseTime = 0; // Waktu kedipan animasi jantung
bool isBeatPulsing = false;

// ─── Variabel SpO2 (spo2_algorithm.h) ─────────────────────────────────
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

// ─── Deteksi Jari ────────────────────────────────────────────────────
#define FINGER_THRESH 25000UL
bool fingerOn = false;
bool prevFingerOn = false;

// ─── Layout LCD ILI9488 480x320 ───────────────────────────────────────
#define LCD_W     480
#define LCD_H     320
#define HDR_H     78
#define GRAPH_TOP HDR_H
#define GRAPH_BOT 314
#define GRAPH_H   (GRAPH_BOT - GRAPH_TOP)         // 236px
#define IR_TOP    GRAPH_TOP
#define IR_BOT    (GRAPH_TOP + GRAPH_H / 2 - 1)   // Area IR (118px)
#define RED_TOP   (GRAPH_TOP + GRAPH_H / 2 + 1)   // Area RED (118px)
#define RED_BOT   GRAPH_BOT

// ─── Palet Warna ─────────────────────────────────────────────────────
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

// ─── Auto-Scale Sinyal Mentah ke LCD ──────────────────────────────────
double irMin = -1, irMax = -1;
double redMin = -1, redMax = -1;
#define SCALE_DECAY 0.015

void updateScale(double val, double &mn, double &mx) {
  if (mn < 0) { mn = val - 100; mx = val + 100; return; }
  if (val > mx) mx = val;
  if (val < mn) mn = val;
  mn += (val - mn) * SCALE_DECAY;
  mx -= (mx - val) * SCALE_DECAY;
  double mid = (mn + mx) / 2.0;
  if ((mx - mn) < 200.0) { mn = mid - 100; mx = mid + 100; }
}

int16_t toY(uint32_t val, double mn, double mx, int yTop, int yBot) {
  if (mx <= mn) return (yTop + yBot) / 2;
  double norm = ((double)val - mn) / (mx - mn);
  int y = yBot - (int)(norm * (yBot - yTop));
  return (int16_t)constrain(y, yTop + 1, yBot - 1);
}

// ─── Sweep Graph Buffer ──────────────────────────────────────────────
uint16_t gx = 0;
int16_t lastIrY[LCD_W];
int16_t lastRedY[LCD_W];

// ══════════════════════════════════════════════════════════════════════
// ANIMASI IKON DETAK JANTUNG
// ══════════════════════════════════════════════════════════════════════

void drawHeartIcon(int cx, int cy, bool pulse) {
  // Bersihkan area ikon jantung (36x30 px)
  tft.fillRect(cx - 18, cy - 14, 36, 30, C_BG);

  if (pulse) {
    // Jantung Besar (Pulsing merah terang)
    tft.fillCircle(cx - 7, cy - 4, 8, C_RED);
    tft.fillCircle(cx + 7, cy - 4, 8, C_RED);
    tft.fillTriangle(cx - 15, cy - 2, cx + 15, cy - 2, cx, cy + 14, C_RED);
  } else {
    // Jantung Normal / Idle (Ukuran lebih kecil)
    tft.fillCircle(cx - 5, cy - 2, 6, C_PINK);
    tft.fillCircle(cx + 5, cy - 2, 6, C_PINK);
    tft.fillTriangle(cx - 11, cy - 1, cx + 11, cy - 1, cx, cy + 10, C_PINK);
  }
}

// ══════════════════════════════════════════════════════════════════════
// FUNGSI TAMPILAN LCD ILI9488
// ══════════════════════════════════════════════════════════════════════

void drawHeaderFrame() {
  tft.fillRect(0, 0, LCD_W, HDR_H, C_BG);
  tft.drawFastHLine(0, HDR_H - 1, LCD_W, C_MGREY);
  tft.drawFastVLine(LCD_W / 2, 4, HDR_H - 8, C_DGREY);

  // Label BPM (Kiri)
  tft.setTextColor(C_MGREY, C_BG);
  tft.drawString("HEART RATE", 50, 6, 2);

  // Label SpO2 (Kanan)
  tft.drawString("BLOOD OXYGEN (SpO2)", 270, 6, 2);
}

void drawGraphFrame() {
  tft.fillRect(0, GRAPH_TOP, LCD_W, GRAPH_H + (LCD_H - GRAPH_BOT), C_BG);
  tft.drawFastHLine(0, IR_BOT + 1, LCD_W, C_MGREY);
  tft.drawRect(0, GRAPH_TOP, LCD_W, GRAPH_H, C_MGREY);

  // Grid vertikal
  for (int x = 48; x < LCD_W; x += 48)
    tft.drawFastVLine(x, GRAPH_TOP + 1, GRAPH_H - 2, C_DGREY);

  tft.setTextColor(C_CYAN, C_BG);
  tft.drawString("RAW IR WAVE", 6, IR_TOP + 4, 2);
  tft.setTextColor(C_ORANGE, C_BG);
  tft.drawString("RAW RED WAVE", 6, RED_TOP + 4, 2);

  int irMidY  = (IR_TOP  + IR_BOT)  / 2;
  int redMidY = (RED_TOP + RED_BOT) / 2;
  for (int i = 0; i < LCD_W; i++) {
    lastIrY[i]  = irMidY;
    lastRedY[i] = redMidY;
  }
  gx = 0;
}

void updateDisplayValues() {
  unsigned long now = millis();

  // ── 1. ANIMASI JANTUNG & NILAI BPM ────────────────────────────────
  bool shouldPulse = (now - beatPulseTime < 160);
  if (shouldPulse != isBeatPulsing) {
    isBeatPulsing = shouldPulse;
    drawHeartIcon(24, 40, isBeatPulsing);
  }

  tft.fillRect(50, 26, 180, 46, C_BG);
  if (fingerOn && beatAvg > 0) {
    tft.setTextColor(isBeatPulsing ? C_RED : C_YELLOW, C_BG);
    char buf[16];
    snprintf(buf, sizeof(buf), "%d", beatAvg);
    tft.drawString(buf, 50, 26, 6);
    tft.setTextColor(C_LGREY, C_BG);
    tft.drawString("BPM", 155, 42, 2);
  } else if (fingerOn) {
    tft.setTextColor(C_MGREY, C_BG);
    tft.drawString("--", 50, 26, 6);
    tft.drawString("BPM", 155, 42, 2);
  } else {
    tft.setTextColor(C_DGREY, C_BG);
    tft.drawString("NO FINGER", 50, 34, 4);
  }

  // ── 2. NILAI SpO2 ────────────────────────────────────────────────
  tft.fillRect(270, 26, 200, 46, C_BG);
  if (fingerOn && validSPO2 == 1 && spo2 > 70 && spo2 <= 100) {
    uint16_t col = (spo2 >= 95) ? C_GREEN : (spo2 >= 90) ? C_ORANGE : C_RED;
    tft.setTextColor(col, C_BG);
    char buf[16];
    snprintf(buf, sizeof(buf), "%d", (int)spo2);
    tft.drawString(buf, 270, 26, 6);
    tft.setTextColor(C_LGREY, C_BG);
    tft.drawString("%", 365, 42, 2);
  } else if (fingerOn && !bufferFull) {
    tft.setTextColor(C_MGREY, C_BG);
    char buf[20];
    snprintf(buf, sizeof(buf), "Calc %d%%", (sampleIndex * 100) / BUFFER_SIZE);
    tft.drawString(buf, 270, 34, 4);
  } else if (fingerOn) {
    tft.setTextColor(C_MGREY, C_BG);
    tft.drawString("--", 270, 26, 6);
    tft.drawString("%", 365, 42, 2);
  } else {
    tft.setTextColor(C_DGREY, C_BG);
    tft.drawString("PASANG JARI", 270, 34, 4);
  }
}

// ══════════════════════════════════════════════════════════════════════
// SETUP
// ══════════════════════════════════════════════════════════════════════

void setup() {
  Serial.begin(115200);

  // Inisialisasi TFT LCD ILI9488
  tft.init();
  tft.setRotation(1);
  tft.fillScreen(C_BG);

  // Splash Screen
  tft.setTextColor(C_CYAN, C_BG);
  tft.drawCentreString("RESPONSIVE PULSE OXIMETER", 240, 115, 4);
  tft.setTextColor(C_MGREY, C_BG);
  tft.drawCentreString("Fast BPM Beat Tracking + SpO2 Maxim + Raw Wave", 240, 165, 2);
  delay(800);

  // Inisialisasi I2C Bus
  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.setClock(400000);

  // Inisialisasi Sensor MAX30102
  if (!particleSensor.begin(Wire, I2C_SPEED_FAST)) {
    tft.fillScreen(C_BG);
    tft.setTextColor(C_RED, C_BG);
    tft.drawCentreString("MAX30102 TIDAK DITEMUKAN", 240, 140, 4);
    tft.setTextColor(C_ORANGE, C_BG);
    tft.drawCentreString("Periksa kabel SDA(21), SCL(22), VCC, GND", 240, 185, 2);
    Serial.println(F("MAX30102 was not found. Please check wiring/power."));
    while (1) delay(1000);
  }

  // Setup Sensor MAX30102 (Fast response: 100Hz, pulseWidth=411, adcRange=4096)
  particleSensor.setup();
  particleSensor.setPulseAmplitudeRed(0x1F);   // Optimal 31mA Red LED
  particleSensor.setPulseAmplitudeIR(0x1F);    // Optimal 31mA IR LED
  particleSensor.setPulseAmplitudeGreen(0);    // Green off

  tft.fillScreen(C_BG);
  drawHeaderFrame();
  drawHeartIcon(24, 40, false);
  drawGraphFrame();
  updateDisplayValues();

  Serial.println(F("red, ir, BPM, Avg BPM, SPO2, SPO2Valid"));
}

// ══════════════════════════════════════════════════════════════════════
// LOOP
// ══════════════════════════════════════════════════════════════════════

void loop() {
  particleSensor.check();

  while (particleSensor.available()) {
    uint32_t redVal = particleSensor.getRed();
    uint32_t irVal  = particleSensor.getIR();
    particleSensor.nextSample();

    unsigned long now = millis();
    fingerOn = (irVal >= FINGER_THRESH);

    // ── 1. DETEKSI BEAT CEPAT & RESPONSIF (SurtrTech heartRate.h) ────
    if (fingerOn) {
      if (checkForBeat((long)irVal) == true) {
        beatPulseTime = now; // Trigger animasi pulsing jantung di LCD
        long delta = now - lastBeat;
        lastBeat = now;

        if (delta > 250 && delta < 3000) { // Rentang 20 - 240 BPM
          beatsPerMinute = 60.0 / (delta / 1000.0);

          if (beatsPerMinute < 240 && beatsPerMinute > 30) {
            rates[rateSpot++] = (byte)beatsPerMinute;
            rateSpot %= RATE_SIZE;

            // Rata-rata 4 sampel cepat
            beatAvg = 0;
            for (byte x = 0; x < RATE_SIZE; x++)
              beatAvg += rates[x];
            beatAvg /= RATE_SIZE;
          }
        }
      }

      // Timeout jika lebih dari 3.5 detik tidak ada beat
      if (lastBeat > 0 && (now - lastBeat > 3500)) {
        beatAvg = 0;
        beatsPerMinute = 0;
        for (byte x = 0; x < RATE_SIZE; x++) rates[x] = 0;
        lastBeat = 0;
      }
    }

    // ── 2. PERHITUNGAN SpO2 MAXIM (spo2_algorithm.h) ─────────────────
    if (fingerOn) {
      if (!bufferFull) {
        redBuffer[sampleIndex] = redVal;
        irBuffer[sampleIndex]  = irVal;
        sampleIndex++;

        if (sampleIndex >= BUFFER_SIZE) {
          bufferFull = true;
          maxim_heart_rate_and_oxygen_saturation(irBuffer, bufferLength, redBuffer,
                                                 &spo2, &validSPO2, &heartRate, &validHeartRate);
        }
      } else {
        redBuffer[sampleIndex] = redVal;
        irBuffer[sampleIndex]  = irVal;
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

    // ── RESET STATE JIKA JARI DILEPAS ───────────────────────────────
    if (!fingerOn && prevFingerOn) {
      beatAvg = 0;
      beatsPerMinute = 0;
      lastBeat = 0;
      for (byte x = 0; x < RATE_SIZE; x++) rates[x] = 0;
      bufferFull = false;
      sampleIndex = 0;
      spo2 = 0;
      validSPO2 = 0;
      drawHeartIcon(24, 40, false);
    }
    prevFingerOn = fingerOn;

    // ── 3. SERIAL OUTPUT (Murni Mentah + Parameter) ─────────────────
    Serial.print(redVal);
    Serial.print(F(", "));
    Serial.print(irVal);
    Serial.print(F(", "));
    Serial.print(beatsPerMinute, 1);
    Serial.print(F(", "));
    Serial.print(beatAvg);
    Serial.print(F(", "));
    Serial.print(spo2);
    Serial.print(F(", "));
    Serial.println(validSPO2);

    // ── 4. PLOT WAVEFORM RAW KE LCD ──────────────────────────────────
    updateScale((double)irVal,  irMin,  irMax);
    updateScale((double)redVal, redMin, redMax);

    int16_t newIrY  = toY(irVal,  irMin,  irMax,  IR_TOP,  IR_BOT);
    int16_t newRedY = toY(redVal, redMin, redMax, RED_TOP, RED_BOT);

    uint16_t x = gx;

    // Bersihkan kolom garis & restore grid
    tft.drawFastVLine(x, GRAPH_TOP + 1, GRAPH_H - 2, C_BG);
    if (x % 48 == 0) tft.drawFastVLine(x, GRAPH_TOP + 1, GRAPH_H - 2, C_DGREY);
    tft.drawPixel(x, IR_BOT + 1, C_MGREY);

    // Gambar garis waveform
    if (x > 0) {
      tft.drawLine(x - 1, lastIrY[x - 1],  x, newIrY,  C_CYAN);
      tft.drawLine(x - 1, lastRedY[x - 1], x, newRedY, C_ORANGE);
    }
    lastIrY[x]  = newIrY;
    lastRedY[x] = newRedY;

    gx = (gx + 1) % LCD_W;

    // ── 5. UPDATE TAMPILAN HEADER (BPM + SpO2 + Pulsing Heart) ───────
    static int hdrCount = 0;
    if (++hdrCount >= 15) {
      hdrCount = 0;
      updateDisplayValues();
    }
  }

  yield();
}