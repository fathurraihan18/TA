#include <Arduino.h>
#include <Wire.h>
#include <SPI.h>
#include <TFT_eSPI.h>
#include <math.h>
#include "MAX30105.h"
#include "Pulse.h"

#define TFT_CS_PIN   27
#define TFT_DC_PIN   14
#define TFT_RST_PIN  13
#define TFT_SCK_PIN  18
#define TFT_MISO_PIN 19
#define TFT_MOSI_PIN 23

#define I2C_SDA 21
#define I2C_SCL 22

TFT_eSPI tft = TFT_eSPI();
MAX30105 sensor;
Pulse pulseIR;
Pulse pulseRed;

const uint16_t SCREEN_WIDTH = 480;
const uint16_t GRAPH_TOP = 86;
const uint16_t GRAPH_BOTTOM = 310;
const uint16_t GRAPH_HEIGHT = GRAPH_BOTTOM - GRAPH_TOP;
int16_t graphY[SCREEN_WIDTH];
uint16_t graphIndex = 0;

int beatAvg = 0;
int SPO2 = 0;
bool fingerPresent = false;
long lastBeat = 0;
long displayTime = 0;
float beatsPerMinute = 0;
int8_t validSPO2 = 0;
int8_t validHeartRate = 0;
float irAverage = 0;
double estimatedSpO2 = 95.0;
const int SPO2_CALIBRATION_OFFSET = -2;

#define RATE_SIZE 4
byte bpmRates[RATE_SIZE] = {0};
byte bpmRateSpot = 0;
byte bpmRateCount = 0;
#define FINGER_THRESHOLD 50000UL
#define FINGER_RELEASE_THRESHOLD 35000UL

#define C_BLACK    0x0000
#define C_WHITE    0xFFFF
#define C_RED      0xF800
#define C_GREEN    0x07E0
#define C_CYAN     0x07FF
#define C_YELLOW   0xFFE0
#define C_ORANGE   0xFD20
#define C_DARKGREY 0x7BEF

const uint8_t spo2Table[184] = {
  95,95,95,96,96,96,97,97,97,97,97,98,98,98,98,98,99,99,99,99,
  99,99,99,99,100,100,100,100,100,100,100,100,100,100,100,100,100,100,100,100,
  100,100,100,100,99,99,99,99,99,99,99,99,98,98,98,98,98,98,97,97,
  97,97,96,96,96,96,95,95,95,94,94,94,93,93,93,92,92,92,91,91,
  90,90,89,89,88,88,87,87,86,86,85,85,84,84,83,82,82,81,81,80,
  80,79,78,78,77,76,76,75,74,74,73,72,72,71,70,69,69,68,67,66,
  66,65,64,63,62,62,61,60,59,58,57,56,56,55,54,53,52,51,50,49,
  48,47,46,45,44,43,42,41,40,39,38,37,36,35,34,33,31,30,29,28,
  27,26,25,23,22,21,20,19,17,16,15,14,12,11,10,9,7,6,5,3,2,1
};

void drawHeader() {
  tft.fillScreen(C_BLACK);
  tft.setTextColor(C_CYAN, C_BLACK);
  tft.setTextSize(3);
  tft.setCursor(18, 12);
  tft.print("Pulse Oximeter");
  tft.drawFastHLine(0, 52, SCREEN_WIDTH, C_DARKGREY);

  tft.setTextSize(2);
  tft.setTextColor(C_WHITE, C_BLACK);
  tft.setCursor(18, 62);
  tft.print("LIVE SIGNAL");
  tft.setCursor(276, 62);
  tft.print("BPM");
  tft.setCursor(378, 62);
  tft.print("SpO2");
}

void drawGraphFrame() {
  tft.fillRect(0, GRAPH_TOP, SCREEN_WIDTH, GRAPH_HEIGHT, C_BLACK);
  for (uint16_t x = 0; x < SCREEN_WIDTH; x += 40) {
    tft.drawFastVLine(x, GRAPH_TOP, GRAPH_HEIGHT, 0x2104);
  }
  for (uint16_t y = GRAPH_TOP; y <= GRAPH_BOTTOM; y += 40) {
    tft.drawFastHLine(0, y, SCREEN_WIDTH, 0x2104);
  }
  tft.drawRect(0, GRAPH_TOP, SCREEN_WIDTH, GRAPH_HEIGHT, C_DARKGREY);
}

void drawValues() {
  tft.fillRect(270, 12, 210, 38, C_BLACK);
  tft.setTextSize(3);
  tft.setTextColor(C_YELLOW, C_BLACK);
  tft.setCursor(270, 18);
  if (fingerPresent && beatAvg > 0) tft.print(beatAvg);
  else tft.print("0");
  tft.setTextColor(C_GREEN, C_BLACK);
  tft.setCursor(372, 18);
  if (fingerPresent && SPO2 > 0) {
    tft.print(SPO2);
    tft.print('%');
  } else {
    tft.print("0%");
  }

  tft.fillRect(18, 318, 444, 2, C_BLACK);
  tft.setTextSize(2);
  tft.setCursor(18, 318);
  if (fingerPresent) {
    tft.setTextColor(C_GREEN, C_BLACK);
    tft.print("FINGER DETECTED");
  } else {
    tft.setTextColor(C_ORANGE, C_BLACK);
    tft.print("PLACE FINGER ON SENSOR");
  }
}

void drawSignal(int16_t signal) {
  uint16_t x = graphIndex;
  int16_t y = GRAPH_TOP + GRAPH_HEIGHT / 2 - constrain(signal / 10, -95, 95);

  tft.drawFastVLine(x, GRAPH_TOP + 1, GRAPH_HEIGHT - 2, C_BLACK);
  if (x % 40 == 0)
    tft.drawFastVLine(x, GRAPH_TOP + 1, GRAPH_HEIGHT - 2, 0x2104);
  for (uint16_t gridY = GRAPH_TOP + 40; gridY < GRAPH_BOTTOM; gridY += 40)
    tft.drawPixel(x, gridY, 0x2104);

  if (graphIndex > 0) {
    tft.drawLine(graphIndex - 1, graphY[graphIndex - 1], x, y, C_GREEN);
  }
  graphY[graphIndex] = y;
  graphIndex++;
  if (graphIndex >= SCREEN_WIDTH)
    graphIndex = 0;
}

void updateSpO2FromPulse() {
  int32_t irDc = pulseIR.avgDC();
  int32_t redDc = pulseRed.avgDC();
  int32_t irAc = pulseIR.avgAC();
  int32_t redAc = pulseRed.avgAC();
  int64_t numerator = (int64_t)redAc * irDc;
  int64_t denominator = (int64_t)redDc * irAc;

  if (irDc <= 0 || redDc <= 0 || irAc <= 0 || redAc <= 0 || denominator <= 0)
    return;

  int32_t ratioX100 = (int32_t)((numerator * 100) / denominator);
  if (ratioX100 < 0 || ratioX100 >= 184) return;

  int rawSpO2 = spo2Table[ratioX100] + SPO2_CALIBRATION_OFFSET;
  rawSpO2 = constrain(rawSpO2, 0, 100);
  estimatedSpO2 = 0.7 * estimatedSpO2 + 0.3 * rawSpO2;
  SPO2 = constrain((int)round(estimatedSpO2), 0, 100);
  validSPO2 = 1;
}

void setup() {
  Serial.begin(115200);
  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.setClock(400000);

  SPI.begin(TFT_SCK_PIN, TFT_MISO_PIN, TFT_MOSI_PIN, TFT_CS_PIN);
  tft.init();
  tft.setRotation(1);
  drawHeader();
  drawGraphFrame();
  drawValues();
  pulseIR.reset();
  pulseRed.reset();

  if (!sensor.begin(Wire, I2C_SPEED_FAST)) {
    tft.fillScreen(C_BLACK);
    tft.setTextColor(C_RED, C_BLACK);
    tft.setTextSize(3);
    tft.setCursor(30, 130);
    tft.print("MAX30102 ERROR");
    while (true) delay(1000);
  }

  sensor.setup();
  sensor.setPulseAmplitudeRed(0x0A);
  sensor.setPulseAmplitudeGreen(0);
}

void loop() {
  sensor.check();
  while (sensor.available()) {
    uint32_t irValue = sensor.getIR();
    uint32_t redValue = sensor.getRed();
    sensor.nextSample();
    unsigned long now = millis();

    if (fingerPresent) {
      if (irValue < FINGER_RELEASE_THRESHOLD) fingerPresent = false;
    } else if (irValue >= FINGER_THRESHOLD) {
      fingerPresent = true;
    }

    if (!fingerPresent) {
      beatAvg = 0;
      SPO2 = 0;
      validSPO2 = 0;
      validHeartRate = 0;
      beatsPerMinute = 0;
      irAverage = 0;
      estimatedSpO2 = 95.0;
      pulseIR.reset();
      pulseRed.reset();
      lastBeat = 0;
      bpmRateSpot = 0;
      bpmRateCount = 0;
      for (byte i = 0; i < RATE_SIZE; i++) bpmRates[i] = 0;
      drawSignal(0);
      Serial.printf("IR=%lu,RED=%lu,AC=0,BPM=0,SpO2=0\n", irValue, redValue);
      if (now - displayTime > 250) {
        displayTime = now;
        drawValues();
      }
      continue;
    }

    if (irAverage == 0) irAverage = irValue;
    irAverage = irAverage * 0.95f + irValue * 0.05f;
    int16_t irSignal = pulseIR.dc_filter(irValue);
    int16_t redSignal = pulseRed.dc_filter(redValue);
    drawSignal(irSignal * 2);

    if (pulseIR.isBeat(pulseIR.ma_filter(irSignal))) {
      if (lastBeat != 0) {
        unsigned long delta = now - lastBeat;
        beatsPerMinute = delta > 0 ? 60000.0f / delta : 0;
        if (beatsPerMinute > 20 && beatsPerMinute < 220) {
          bool intervalIsPlausible = bpmRateCount == 0 ||
              abs((int)beatsPerMinute - beatAvg) <= 35;
          if (intervalIsPlausible) {
            bpmRates[bpmRateSpot++] = (byte)beatsPerMinute;
            bpmRateSpot %= RATE_SIZE;
            if (bpmRateCount < RATE_SIZE) bpmRateCount++;
            beatAvg = 0;
            for (byte i = 0; i < bpmRateCount; i++) beatAvg += bpmRates[i];
            beatAvg /= bpmRateCount;
            validHeartRate = 1;
          }
        }
      }
      lastBeat = now;
      updateSpO2FromPulse();
    }

    if (lastBeat != 0 && now - lastBeat > 2500) {
      beatAvg = 0;
      validHeartRate = 0;
      bpmRateSpot = 0;
      bpmRateCount = 0;
      for (byte i = 0; i < RATE_SIZE; i++) bpmRates[i] = 0;
      lastBeat = 0;
    }

    if (now - displayTime > 100) {
      displayTime = now;
      drawValues();
    }

    Serial.printf("IR=%lu,RED=%lu,AC=%.1f,BPM=%d,SpO2=%d\n",
                  irValue, redValue, (float)irValue - irAverage, beatAvg, SPO2);
  }
}

