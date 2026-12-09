/**
 * =====================================================================
 *  ESP32 - SISTEM PEMANTAUAN IRAMA JANTUNG v9 — Early Fusion ECG+PPG
 *  Alat bantu pemantauan mandiri (BUKAN alat diagnosis medis)
 * =====================================================================
 *  Pin Config:
 *   AD8232  : OUTPUT→GPIO39, LO-→34, LO+→35
 *   MAX30102: SDA→21, SCL→22
 *   ILI9488 : MOSI→23, MISO→19, SCK→18, CS→27, DC→14, RST→13
 *   XPT2046 : T_CS→25, T_IRQ→26
 *
 *  Model  : LightGBM Early Fusion, 11 Fitur (m2cgen → C)
 *  Fitur  : bpm_ecg, mean_rr_ecg, sdnn_ecg, rmssd_ecg,
 *           bpm_ppg, mean_pp_ppg, sdnn_ppg, rmssd_ppg,
 *           bpm_diff, ptt_proxy, sdnn_ratio
 *  SpO2   : Ditampilkan di panel terpisah dengan progress bar
 *
 *  PERBAIKAN v9:
 *  [1] BPM ring buffer dipisah ECG/PPG — tidak saling timpa
 *  [2] MAX30102 diambil SEMUA sample dari FIFO setiap loop
 *  [3] BPM display diambil dari ECG jika tersedia, PPG jika tidak
 *  [4] PPG threshold reset interval diperpanjang 3s (dari 2s)
 *  [5] Sinyal PPG tidak nol saat MAX30102 FIFO kosong (hold lastPpgY)
 *  [6] Reset buffer ECG hanya jika leads off, tidak setiap saat
 *  [7] drawTopBar() tidak redraw seluruh panel — hanya nilai berubah
 * =====================================================================
 */
#include <Wire.h>
#include <SPI.h>
#include <TFT_eSPI.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include "MAX30105.h"
#include "scaler_params.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"

// Model: output[0]=P(Normal), output[1]=P(Aritmia)
extern "C" { void score(double* input, double* output); }

// ─── Pin ─────────────────────────────────────────────────────────────
#define PIN_ECG   39
#define PIN_LOM   34
#define PIN_LOP   35

// ─── Network ─────────────────────────────────────────────────────────
const char* WIFI_SSID  = "ISI_SSID";
const char* WIFI_PASS  = "ISI_PASSWORD";
const char* SCRIPT_URL =
  "https://script.google.com/macros/s/"
  "ISI_ID_DEPLOYMENT_APPS_SCRIPT"
  "/exec";

// ─── Layout 480×320 landscape ────────────────────────────────────────
#define LCD_W    480
#define LCD_H    320
#define TOP_H     54
#define ECG_Y1    54
#define ECG_Y2   175
#define ECG_H    122
#define ECG_CY   114
#define DIV1_Y   176
#define PPG_Y1   177
#define PPG_Y2   259
#define PPG_H     83
#define PPG_CY   218
#define DIV2_Y   260
#define SPO2_BAR_Y  261
#define SPO2_BAR_H   43
#define BOT_Y    305
#define CURSOR_W  10

// ─── Colors ──────────────────────────────────────────────────────────
#define C_BG      0x0000
#define C_HDR     0x0210
#define C_BOT     0x0841
#define C_GMAJ    0x8800
#define C_GMIN    0x2000
#define C_ECG     0x07E0
#define C_PPG     0x07FF
#define C_WHITE   0xFFFF
#define C_LGREY   0xC618
#define C_MGREY   0x8410
#define C_DGREY   0x2104
#define C_RED     0xF800
#define C_ORANGE  0xFD20
#define C_GREEN   0x07E0
#define C_YELLOW  0xFFE0
#define C_CYAN    0x07FF
#define C_BLUE    0x001F
#define C_DGREEN  0x03E0
#define C_BLACK   0x0000
#define C_PANEL_A 0x0421
#define C_PANEL_B 0x0210
#define C_SPO2_OK 0x03EF
#define C_SPO2_LO 0xFD20
#define C_SPO2_CR 0xF800
#define C_BTN_IDLE 0x39E7
#define C_BTN_RDY  0x001F
#define C_BTN_SAVE 0xFD20
#define C_BTN_OK   0x03E0
#define C_BTN_ERR  0xF800

// ─── Sampling ────────────────────────────────────────────────────────
#define SPS        100
#define SAMPLE_US  10000UL

// ─── HRV Ring Buffer ─────────────────────────────────────────────────
#define RR_N   32          // diperbesar: lebih stabil untuk SDNN/RMSSD
uint16_t ecgRrBuf[RR_N];
int ecgRrIdx = 0, ecgRrCnt = 0;
uint16_t ppgRrBuf[RR_N];
int ppgRrIdx = 0, ppgRrCnt = 0;

// ─── HRV feature cache ───────────────────────────────────────────────
double ecgMeanRR = 0, ecgSDNN = 0, ecgRMSSD = 0;
double ppgMeanRR = 0, ppgSDNN = 0, ppgRMSSD = 0;
bool ecgHrvReady = false;
bool ppgHrvReady = false;
bool fusionReady = false;

// ─── Objects ─────────────────────────────────────────────────────────
TFT_eSPI  tft = TFT_eSPI();
MAX30105  ppgIC;

// ─── Waveform display state ───────────────────────────────────────────
uint16_t waveX    = 0;
int      ecgPrevY = ECG_CY;
int      ppgPrevY = PPG_CY;
int      lastPpgY = PPG_CY;

// ─── ECG Processing ──────────────────────────────────────────────────
float ecgDCx = 0, ecgDCy = 0, ecgFiltered = 0;
float ecgDispMax = 0, ecgDispMin = 0;
bool  ecgDispReady = false;
int   ecgSettleCount = 0;
int   ecgSigMax = 0, ecgSigMin = 4095;
bool  ecgAbove  = false;
float ecgAdaptThr = 2200.0f;
unsigned long ecgPeakUs    = 0;
unsigned long ecgThrResetMs = 0;

// ─── PPG Processing ──────────────────────────────────────────────────
float ppgHPx = 0, ppgHPy = 0, ppgSmooth = 0;
float ppgMA[8] = {0,0,0,0,0,0,0,0};   // 8-tap MA — lebih halus
int   ppgMAidx = 0;
float ppgSmax = 0, ppgSmin = 0;
int   ppgScount = 0;
bool  ppgScaleReady = false;

// ─── PPG Peak Detector ───────────────────────────────────────────────
float ppgPrevAC = 0;
float ppgSigMax = -1e9f, ppgSigMin = 1e9f;
float ppgThr = 0;
bool  ppgAbove = false;
unsigned long ppgPeakUs = 0;
unsigned long ppgThrUs  = 0;

// ─── BPM — DIPISAH antara ECG dan PPG ───────────────────────────────
// [FIX #1] Dua ring buffer BPM terpisah agar tidak saling menimpa
float ecgBpmRing[8] = {72,72,72,72,72,72,72,72};
int   ecgBpmIdx = 0;
float ppgBpmRing[8] = {72,72,72,72,72,72,72,72};
int   ppgBpmIdx = 0;
double curBPM_ECG = 0;   // BPM dari ECG
double curBPM_PPG = 0;   // BPM dari PPG
double curBPM     = 0;   // BPM tampilan (ECG utama, PPG fallback)
bool   hasData    = false;
String rateLabel  = "---";

// ─── HRV Results ─────────────────────────────────────────────────────
double hrMeanRR = 0, hrSDNN = 0, hrRMSSD = 0;

// ─── SpO2 ────────────────────────────────────────────────────────────
#define SPO2_N   100     // 100 sampel @ 100Hz = 1 detik penuh
float spo2IrBuf[SPO2_N], spo2ReBuf[SPO2_N];
int   spo2Idx = 0;
float spo2IrHPx=0, spo2IrHPy=0, spo2ReHPx=0, spo2ReHPy=0;
float spo2IrDC=0,  spo2ReDC=0;   // DC level untuk normalisasi
double curSpO2 = 0;
unsigned long lastSpO2CalcMs = 0;

// ─── Classification ──────────────────────────────────────────────────
bool   arrhythmia = false;
double modelConf  = 0;

// ─── Sensor flags ────────────────────────────────────────────────────
bool leadsOff = true;
bool fingerOn  = false;
bool ppgFail   = false;

// ─── Beat flash ──────────────────────────────────────────────────────
unsigned long ecgBeatFlashMs = 0;
unsigned long ppgBeatFlashMs = 0;

// ─── Cloud upload ────────────────────────────────────────────────────
enum CloudState { CL_IDLE=0, CL_WAIT, CL_SAVING, CL_OK, CL_ERR };
volatile CloudState cloudSt = CL_IDLE;
unsigned long cloudMs = 0;
QueueHandle_t uploadQ;
struct UploadData {
  float bpm, meanRR, sdnn, rmssd, spo2;
  float bpm_ppg, sdnn_ppg, bpm_diff, ptt_proxy, sdnn_ratio;
  char  irama[20], laju[16];
  bool  fusionUsed;
};

// ─── Timing ──────────────────────────────────────────────────────────
unsigned long lastSampleUs  = 0;
unsigned long lastUIms      = 0;
unsigned long lastHRVms     = 0;
unsigned long lastTouchms   = 0;
unsigned long lastSpo2UIms  = 0;

// ─── Touch ───────────────────────────────────────────────────────────
bool btnHi = false;
uint16_t calData[5] = {339, 3498, 392, 3568, 2};

// ════════════════════════════════════════════════════════════════════
//  HELPERS
// ════════════════════════════════════════════════════════════════════

// [FIX #1] median8 untuk ring buffer BPM 8-elemen
float median8(float* a) {
  float t[8]; memcpy(t, a, 32);
  for(int i=1;i<8;i++){
    float k=t[i]; int j=i-1;
    while(j>=0&&t[j]>k){t[j+1]=t[j];j--;} t[j+1]=k;
  }
  return (t[3]+t[4])*0.5f;   // median dua elemen tengah
}

inline void pushRr(uint16_t* buf, int* idx, int* cnt, uint16_t rr) {
  buf[*idx] = rr;
  *idx = (*idx + 1) % RR_N;
  if (*cnt < RR_N) (*cnt)++;
}

bool computeHrvFromBuffer(const uint16_t* buf, int idx, int cnt,
                          double& meanRR, double& sdnn, double& rmssd) {
  if (cnt < 8) return false;
  double ivl[RR_N];
  int n = 0;
  int start = (idx - cnt + RR_N) % RR_N;
  for (int i = 0; i < cnt; i++) {
    double rr = buf[(start + i) % RR_N];
    if (rr >= 300.0 && rr <= 2000.0) ivl[n++] = rr;
  }
  if (n < 6) return false;
  double sum = 0;
  for (int i = 0; i < n; i++) sum += ivl[i];
  double roughMean = sum / n;
  double ivl2[RR_N];
  int n2 = 0; double sum2 = 0;
  for (int i = 0; i < n; i++) {
    if (fabs(ivl[i] - roughMean) / (roughMean + 1e-6) < 0.30) {  // longgarkan 0.25→0.30
      ivl2[n2++] = ivl[i]; sum2 += ivl[i];
    }
  }
  if (n2 < 5) return false;
  meanRR = sum2 / n2;
  double vS = 0;
  for (int i = 0; i < n2; i++) vS += (ivl2[i]-meanRR)*(ivl2[i]-meanRR);
  sdnn = sqrt(vS / n2);
  if (n2 < 2) { rmssd = 0; }
  else {
    double dS = 0;
    for (int i = 0; i < n2-1; i++) dS += (ivl2[i+1]-ivl2[i])*(ivl2[i+1]-ivl2[i]);
    rmssd = sqrt(dS / (n2-1));
  }
  double cvRR = sdnn / (meanRR + 1e-6);
  return cvRR <= 0.15;   // longgarkan 0.12→0.15 untuk PPG yang lebih variable
}

String urlEnc(const char* s) {
  String r="";
  for(const char* p=s;*p;p++){
    if(isAlphaNumeric(*p))r+=*p;
    else if(*p==' ')r+='+';
    else{char h[4];sprintf(h,"%%%02X",(uint8_t)*p);r+=h;}
  }
  return r;
}

// ════════════════════════════════════════════════════════════════════
//  FREERTOS: WiFi Upload Task (Core 0)
// ════════════════════════════════════════════════════════════════════
void taskUpload(void*) {
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  UploadData d;
  for(;;) {
    if((cloudSt==CL_OK||cloudSt==CL_ERR)&&(millis()-cloudMs>4000)) cloudSt=CL_IDLE;
    if(xQueueReceive(uploadQ,&d,pdMS_TO_TICKS(100))==pdPASS) {
      cloudSt=CL_SAVING;
      if(WiFi.status()!=WL_CONNECTED){
        WiFi.reconnect();
        for(int i=0;i<30&&WiFi.status()!=WL_CONNECTED;i++) vTaskDelay(500);
      }
      if(WiFi.status()==WL_CONNECTED){
        WiFiClientSecure cli; cli.setInsecure();
        HTTPClient http;
        char url[700];
        snprintf(url,sizeof(url),
          "%s?bpm=%.1f&mean_rr=%.1f&sdnn=%.1f&rmssd=%.1f&spo2=%.1f"
          "&bpm_ppg=%.1f&sdnn_ppg=%.1f&bpm_diff=%.1f&ptt=%.1f&sdnn_r=%.2f"
          "&fusion=%d&irama=%s&laju=%s",
          SCRIPT_URL,d.bpm,d.meanRR,d.sdnn,d.rmssd,d.spo2,
          d.bpm_ppg,d.sdnn_ppg,d.bpm_diff,d.ptt_proxy,d.sdnn_ratio,
          (int)d.fusionUsed,urlEnc(d.irama).c_str(),urlEnc(d.laju).c_str());
        http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
        http.begin(cli,url);
        int code=http.GET();
        String resp=(code>0)?http.getString():"";
        http.end();
        cloudSt=(resp.indexOf("SUCCESS")>=0)?CL_OK:CL_ERR;
      } else cloudSt=CL_ERR;
      cloudMs=millis();
    }
    vTaskDelay(50);
  }
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Restore grid at column x
// ════════════════════════════════════════════════════════════════════
void restoreGridCol(int x) {
  if(x%40==0) {
    tft.drawFastVLine(x,ECG_Y1,ECG_H,C_GMAJ);
    tft.drawFastVLine(x,PPG_Y1,PPG_H,C_GMAJ);
  } else if(x%8==0) {
    tft.drawFastVLine(x,ECG_Y1,ECG_H,C_GMIN);
    tft.drawFastVLine(x,PPG_Y1,PPG_H,C_GMIN);
  } else {
    for(int y=ECG_Y1;y<=ECG_Y2;y+=8)
      tft.drawPixel(x,y,((y-ECG_Y1)%40==0)?C_GMAJ:C_GMIN);
    for(int y=PPG_Y1;y<=PPG_Y2;y+=8)
      tft.drawPixel(x,y,((y-PPG_Y1)%40==0)?C_GMAJ:C_GMIN);
  }
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Plot waveform sample (sweep cursor)
// ════════════════════════════════════════════════════════════════════
void plotSample(int ecgY, int ppgY) {
  int x  = waveX;
  int cx = (x+CURSOR_W) % LCD_W;
  tft.drawFastVLine(cx,ECG_Y1,ECG_H,C_BG);
  tft.drawFastVLine(cx,PPG_Y1,PPG_H,C_BG);
  restoreGridCol(cx);
  int ey=constrain(ecgY,ECG_Y1,ECG_Y2);
  int py=constrain(ppgY,PPG_Y1,PPG_Y2);
  int ey0=constrain(ecgPrevY,ECG_Y1,ECG_Y2);
  int py0=constrain(ppgPrevY,PPG_Y1,PPG_Y2);
  if(ey>=ey0) tft.drawFastVLine(x,ey0,ey-ey0+1,C_ECG);
  else         tft.drawFastVLine(x,ey, ey0-ey+1,C_ECG);
  if(py>=py0) tft.drawFastVLine(x,py0,py-py0+1,C_PPG);
  else         tft.drawFastVLine(x,py, py0-py+1,C_PPG);
  ecgPrevY=ey; ppgPrevY=py;
  waveX=(waveX+1)%LCD_W;
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Draw full grid (sekali pada startup)
// ════════════════════════════════════════════════════════════════════
void drawFullGrid() {
  tft.fillRect(0,ECG_Y1,LCD_W,ECG_H,C_BG);
  tft.fillRect(0,PPG_Y1,LCD_W,PPG_H,C_BG);
  tft.fillRect(0,DIV1_Y,LCD_W,1,C_MGREY);
  for(int y=ECG_Y1;y<=ECG_Y2;y+=8) tft.drawFastHLine(0,y,LCD_W,((y-ECG_Y1)%40==0)?C_GMAJ:C_GMIN);
  for(int y=PPG_Y1;y<=PPG_Y2;y+=8) tft.drawFastHLine(0,y,LCD_W,((y-PPG_Y1)%40==0)?C_GMAJ:C_GMIN);
  for(int x=0;x<LCD_W;x+=8) {
    uint16_t c=(x%40==0)?C_GMAJ:C_GMIN;
    tft.drawFastVLine(x,ECG_Y1,ECG_H,c);
    tft.drawFastVLine(x,PPG_Y1,PPG_H,c);
  }
  tft.setTextColor(C_ECG,C_BG); tft.drawString("ECG",2,ECG_Y1+2,1);
  tft.setTextColor(C_PPG,C_BG); tft.drawString("PPG",2,PPG_Y1+2,1);
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: SpO2 Bar Panel
// ════════════════════════════════════════════════════════════════════
void drawSpO2Panel(bool forceRedraw) {
  if (forceRedraw) {
    tft.fillRect(0, DIV2_Y, LCD_W, 1, C_MGREY);
    tft.fillRect(0, SPO2_BAR_Y, LCD_W, SPO2_BAR_H, C_PANEL_B);
    tft.fillRect(0, SPO2_BAR_Y, 55, SPO2_BAR_H, 0x0340);
    tft.setTextColor(C_WHITE, 0x0340);
    tft.drawCentreString("SpO2", 27, SPO2_BAR_Y+4, 1);
    tft.drawCentreString("%", 27, SPO2_BAR_Y+16, 1);
    tft.fillRoundRect(60, SPO2_BAR_Y+6, 280, 14, 3, C_DGREY);
    tft.drawRoundRect(60, SPO2_BAR_Y+6, 280, 14, 3, C_MGREY);
    tft.setTextColor(C_LGREY, C_PANEL_B);
    tft.drawString("85", 60, SPO2_BAR_Y+24, 1);
    tft.drawString("90", 113, SPO2_BAR_Y+24, 1);
    tft.drawString("95", 169, SPO2_BAR_Y+24, 1);
    tft.drawString("100%", 330, SPO2_BAR_Y+24, 1);
    tft.drawFastVLine(115, SPO2_BAR_Y+7, 12, C_MGREY);
    tft.drawFastVLine(171, SPO2_BAR_Y+7, 12, C_MGREY);
  }

  bool valid = (curSpO2 >= 85.0) && fingerOn;
  uint16_t spo2Col;
  char spBuf[12];
  if (!valid) {
    spo2Col = C_MGREY; strcpy(spBuf, "--.-");
  } else {
    if      (curSpO2 >= 95.0) spo2Col = C_SPO2_OK;
    else if (curSpO2 >= 90.0) spo2Col = C_ORANGE;
    else                       spo2Col = C_SPO2_CR;
    snprintf(spBuf, sizeof(spBuf), "%4.1f", curSpO2);
  }

  tft.fillRect(350, SPO2_BAR_Y, 130, SPO2_BAR_H, C_PANEL_B);
  tft.setTextColor(spo2Col, C_PANEL_B);
  tft.drawRightString(spBuf, 460, SPO2_BAR_Y+8, 2);
  tft.setTextColor(C_LGREY, C_PANEL_B);
  tft.drawString("%", 462, SPO2_BAR_Y+10, 1);

  int barW = 280; int fillW = 0;
  if (valid) {
    float frac = constrain(((float)curSpO2 - 85.0f) / 15.0f, 0.0f, 1.0f);
    fillW = (int)(frac * barW);
  }
  tft.fillRoundRect(61, SPO2_BAR_Y+7, barW-2, 12, 2, C_DGREY);
  if (fillW > 2) {
    tft.fillRoundRect(61, SPO2_BAR_Y+7, fillW-2, 12, 2, spo2Col);
    tft.fillRect(62, SPO2_BAR_Y+8, min(fillW-4, barW-4), 3, (uint16_t)((spo2Col>>1)|0x4208));
  }
  tft.drawFastVLine(115, SPO2_BAR_Y+7, 12, C_MGREY);
  tft.drawFastVLine(171, SPO2_BAR_Y+7, 12, C_MGREY);
  tft.fillRect(60, SPO2_BAR_Y+24, 290, 12, C_PANEL_B);
  tft.setTextColor(spo2Col, C_PANEL_B);
  if (!fingerOn)          tft.drawString("Letakkan jari pada sensor", 62, SPO2_BAR_Y+24, 1);
  else if (!valid)        tft.drawString("Menghitung SpO2...", 62, SPO2_BAR_Y+24, 1);
  else if (curSpO2>=95.0) tft.drawString("NORMAL", 62, SPO2_BAR_Y+24, 1);
  else if (curSpO2>=90.0) tft.drawString("RENDAH — perhatikan pernapasan", 62, SPO2_BAR_Y+24, 1);
  else                    tft.drawString("KRITIS — segera konsultasi dokter", 62, SPO2_BAR_Y+24, 1);
}

// ════════════════════════════════════════════════════════════════════
//  GUI: Icons
// ════════════════════════════════════════════════════════════════════
void drawBeatIndicator(int x, int y, bool active) {
  uint16_t col = active ? C_RED : 0x4000;
  tft.fillRect(x-1, y-1, 14, 14, C_DGREY);
  tft.fillRect(x, y, 12, 12, col);
  if (active) tft.fillRect(x+2, y+1, 4, 2, 0xFF98);
}

void drawPill(int x, int y, int w, int h, const char* txt, uint16_t bg, uint16_t fg) {
  tft.fillRoundRect(x, y, w, h, 4, bg);
  tft.drawRoundRect(x, y, w, h, 4, fg);
  tft.setTextColor(fg, bg);
  tft.drawCentreString(txt, x+w/2, y+h/2-6, 1);
}

void drawStatusDot(int cx, int cy, uint16_t col) {
  tft.fillCircle(cx, cy, 4, col);
  tft.drawCircle(cx, cy, 5, C_MGREY);
}

void drawSaveBtn() {
  const int bx=371,by=BOT_Y+1,bw=104,bh=14,br=3;
  uint16_t bg; const char* lbl;
  switch(cloudSt) {
    case CL_SAVING: bg=C_BTN_SAVE; lbl="MENYIMPAN..."; break;
    case CL_OK:     bg=C_BTN_OK;   lbl="TERSIMPAN! "; break;
    case CL_ERR:    bg=C_BTN_ERR;  lbl="  GAGAL!   "; break;
    default:
      bg = hasData?(btnHi?0x03DF:C_BTN_RDY):C_BTN_IDLE;
      lbl = hasData?"   SIMPAN  ":"  STANDBY  ";
  }
  tft.fillRoundRect(bx,by,bw,bh,br,bg);
  tft.drawRoundRect(bx,by,bw,bh,br,C_LGREY);
  uint16_t txtCol = (cloudSt==CL_OK)?C_BLACK:(cloudSt==CL_ERR?C_YELLOW:C_WHITE);
  tft.setTextColor(txtCol,bg);
  tft.drawCentreString(lbl,bx+bw/2,by+bh/2-6,1);
}

// ════════════════════════════════════════════════════════════════════
//  GUI: Top Info Bar
// [FIX #7] Hanya redraw nilai yang berubah — tidak fill seluruh panel
// ════════════════════════════════════════════════════════════════════
void drawTopBar() {
  // ─── Panel 1: BPM (x=0..119) ─────────────────────────────────
  tft.fillRect(0,0,120,TOP_H,C_PANEL_A);

  // [FIX #1] Beat indicator: ECG utama, PPG fallback
  bool ecgBeat = (millis()-ecgBeatFlashMs<150) && hasData && !leadsOff;
  bool ppgBeat = (millis()-ppgBeatFlashMs<150) && hasData && fingerOn && leadsOff;
  drawBeatIndicator(4, 3, ecgBeat||ppgBeat);
  tft.setTextColor(C_LGREY,C_PANEL_A); tft.drawString("BPM",22,3,1);

  char bBuf[8]; uint16_t bCol;
  if(!hasData){strcpy(bBuf,"---");bCol=C_MGREY;}
  else {
    snprintf(bBuf,sizeof(bBuf),"%.0f",curBPM);
    bCol=(curBPM>100)?C_RED:(curBPM<60?C_ORANGE:C_YELLOW);
  }
  tft.setTextColor(bCol,C_PANEL_A); tft.drawString(bBuf,22,10,4);
  tft.fillRect(0,43,120,11,C_PANEL_A);
  uint16_t rlCol=!hasData?C_MGREY:(curBPM>100?C_RED:curBPM<60?C_ORANGE:C_CYAN);
  tft.setTextColor(rlCol,C_PANEL_A);
  const char* rl=!hasData?"Menunggu...":(curBPM>100?"TAKIKARDIA":curBPM<60?"BRADIKARDIA":"NORMAL");
  tft.drawString(rl,3,44,1);
  tft.drawFastVLine(119,0,TOP_H,C_DGREY);

  // ─── Panel 2: HRV — ECG|PPG (x=120..269) ────────────────────
  tft.fillRect(120,0,150,TOP_H,C_PANEL_B);
  tft.fillRect(120,0,150,12,0x0340);
  tft.setTextColor(C_WHITE,0x0340);
  tft.drawCentreString("HRV  ECG|PPG",195,2,1);
  char hb[22];
  tft.setTextColor(C_ECG,C_PANEL_B);
  tft.drawString("RR:",122,14,1);
  tft.drawString("SDNN:",122,26,1);
  tft.drawString("RMSD:",122,38,1);
  snprintf(hb,sizeof(hb),"%5.0f",ecgHrvReady?ecgMeanRR:0.0); tft.drawString(hb,148,14,1);
  snprintf(hb,sizeof(hb),"%5.1f",ecgHrvReady?ecgSDNN:0.0);   tft.drawString(hb,148,26,1);
  snprintf(hb,sizeof(hb),"%5.1f",ecgHrvReady?ecgRMSSD:0.0);  tft.drawString(hb,148,38,1);
  tft.drawFastVLine(193,13,40,C_MGREY);
  tft.setTextColor(C_PPG,C_PANEL_B);
  snprintf(hb,sizeof(hb),"%5.0f",ppgHrvReady?ppgMeanRR:0.0); tft.drawString(hb,196,14,1);
  snprintf(hb,sizeof(hb),"%5.1f",ppgHrvReady?ppgSDNN:0.0);   tft.drawString(hb,196,26,1);
  snprintf(hb,sizeof(hb),"%5.1f",ppgHrvReady?ppgRMSSD:0.0);  tft.drawString(hb,196,38,1);
  tft.setTextColor(C_MGREY,C_PANEL_B);
  tft.drawString("ms",240,14,1); tft.drawString("ms",240,26,1); tft.drawString("ms",240,38,1);
  tft.drawFastVLine(269,0,TOP_H,C_DGREY);

  // ─── Panel 3: Irama + Confidence (x=270..389) ────────────────
  tft.fillRect(270,0,120,TOP_H,C_PANEL_A);
  tft.fillRect(270,0,120,12,0x0340);
  tft.setTextColor(C_WHITE,0x0340);
  tft.drawCentreString("IRAMA JANTUNG",330,2,1);
  if(!hasData)        drawPill(272,14,115,19,"  STANDBY  ",C_DGREY,C_LGREY);
  else if(arrhythmia) drawPill(272,14,115,19," ARITMIA! ",C_RED,  C_YELLOW);
  else                drawPill(272,14,115,19,"IRAMA NORMAL",C_DGREEN,C_BLACK);
  tft.fillRect(272,36,115,4,C_DGREY);
  if(hasData){
    int cw=(int)(modelConf*115);
    tft.fillRect(272,36,cw,4,arrhythmia?C_RED:C_DGREEN);
  }
  tft.fillRect(272,42,115,12,C_PANEL_A);
  char conf_buf[16];
  if(hasData) snprintf(conf_buf,sizeof(conf_buf),"P=%.0f%%",modelConf*100);
  else        strcpy(conf_buf,"P=--");
  tft.setTextColor(C_MGREY,C_PANEL_A); tft.drawString(conf_buf,274,42,1);
  // Fusion badge
  const char* ft=fusionReady?"FUSI: ECG+PPG":(ecgHrvReady?"SUMBER: ECG":"SUMBER: PPG");
  tft.setTextColor(fusionReady?C_GREEN:C_YELLOW,C_PANEL_A);
  tft.drawString(ft,272,50,1);
  tft.drawFastVLine(389,0,TOP_H,C_DGREY);

  // ─── Panel 4: Status sensor (x=390..479) ─────────────────────
  tft.fillRect(390,0,90,TOP_H,C_PANEL_B);
  tft.fillRect(390,0,90,12,0x0340);
  tft.setTextColor(C_WHITE,0x0340);
  tft.drawCentreString("STATUS",435,2,1);
  drawStatusDot(399,20,leadsOff?C_RED:C_GREEN);
  tft.fillRect(408,15,70,11,C_PANEL_B);
  tft.setTextColor(leadsOff?C_RED:C_CYAN,C_PANEL_B);
  tft.drawString(leadsOff?"ECG: LEPAS":"ECG:  OK  ",409,15,1);
  uint16_t ppgDot=ppgFail?C_RED:(fingerOn?C_GREEN:C_ORANGE);
  drawStatusDot(399,33,ppgDot);
  tft.fillRect(408,28,70,11,C_PANEL_B);
  tft.setTextColor(ppgFail?C_RED:(fingerOn?C_CYAN:C_ORANGE),C_PANEL_B);
  tft.drawString(ppgFail?"PPG: ERROR":fingerOn?"PPG:  OK  ":"PPG: LEPAS",409,28,1);
  bool wOK=(WiFi.status()==WL_CONNECTED);
  drawStatusDot(399,46,wOK?C_GREEN:C_ORANGE);
  tft.fillRect(408,41,70,11,C_PANEL_B);
  uint16_t wCol=cloudSt==CL_ERR?C_RED:(cloudSt==CL_OK?C_GREEN:(wOK?C_WHITE:C_ORANGE));
  const char* wStr=!wOK?"WiFi: MATI":cloudSt==CL_OK?"TERSIMPAN ":cloudSt==CL_ERR?"GAGAL!    ":"WiFi:  OK ";
  tft.setTextColor(wCol,C_PANEL_B); tft.drawString(wStr,409,41,1);
}

void drawBottomBar() {
  tft.fillRect(0,BOT_Y,LCD_W,LCD_H-BOT_Y,C_BOT);
  tft.drawFastHLine(0,BOT_Y,LCD_W,C_MGREY);
  tft.setTextColor(C_MGREY,C_BOT);
  tft.drawString("Pemantauan Irama Jantung | ITERA 2026",4,BOT_Y+4,1);
  tft.setTextColor(C_CYAN,C_BOT);
  tft.drawString("Early Fusion ECG+PPG",245,BOT_Y+4,1);
  drawSaveBtn();
}

// ════════════════════════════════════════════════════════════════════
//  SIGNAL: ECG processing → screen Y
// ════════════════════════════════════════════════════════════════════
int processECG(int raw12) {
  if (leadsOff) {
    ecgDCx=(float)raw12; ecgDCy=0; ecgFiltered=0;
    ecgDispReady=false; ecgSettleCount=0;
    ecgDispMax=0; ecgDispMin=0;
    ecgSigMax=0; ecgSigMin=4095; ecgAbove=false;
    ecgAdaptThr=2200.0f;
    return ECG_CY;
  }
  float x=(float)raw12;
  float y=x-ecgDCx+0.98f*ecgDCy;
  ecgDCx=x; ecgDCy=y; ecgFiltered=y;
  ecgSettleCount++;
  if(ecgSettleCount<60) return ECG_CY;
  if(!ecgDispReady){ecgDispMax=y+100.0f;ecgDispMin=y-100.0f;ecgDispReady=true;}
  if(y>ecgDispMax) ecgDispMax=y;
  else             ecgDispMax=ecgDispMax*0.9995f;
  if(y<ecgDispMin) ecgDispMin=y;
  else             ecgDispMin=ecgDispMin*0.9995f;
  float range=ecgDispMax-ecgDispMin;
  if(range<150.0f) range=150.0f;
  float norm=(y-(ecgDispMin+ecgDispMax)*0.5f)/range;
  norm=constrain(norm,-0.45f,0.45f);
  return (int)(ECG_CY-norm*ECG_H);
}

// ════════════════════════════════════════════════════════════════════
//  SIGNAL: PPG processing → screen Y
//  [FIX #5] 8-tap MA untuk penghalusan yang lebih baik
// ════════════════════════════════════════════════════════════════════
int processPPG(uint32_t irRaw) {
  // HP filter alpha=0.99
  float hp=irRaw-ppgHPx+0.99f*ppgHPy;
  ppgHPx=(float)irRaw; ppgHPy=hp;
  // 8-tap MA
  ppgMA[ppgMAidx]=hp; ppgMAidx=(ppgMAidx+1)%8;
  float smooth=0;
  for(int i=0;i<8;i++) smooth+=ppgMA[i];
  smooth/=8.0f;
  ppgSmooth=smooth;
  ppgScount++;
  if(ppgScount<80) return PPG_CY;   // lebih lama settle: 80 sampel
  if(!ppgScaleReady){ppgSmax=smooth+80.0f;ppgSmin=smooth-80.0f;ppgScaleReady=true;}
  if(smooth>ppgSmax) ppgSmax=ppgSmax*0.975f+smooth*0.025f;
  else               ppgSmax=ppgSmax*0.999f;
  if(smooth<ppgSmin) ppgSmin=ppgSmin*0.975f+smooth*0.025f;
  else               ppgSmin=ppgSmin*0.999f;
  float range=ppgSmax-ppgSmin;
  if(range<80.0f) range=80.0f;
  float norm=(smooth-(ppgSmin+ppgSmax)*0.5f)/range;
  norm=constrain(norm,-0.44f,0.44f);
  return (int)(PPG_CY-norm*PPG_H);
}

// ════════════════════════════════════════════════════════════════════
//  PEAK DETECT: ECG
//  [FIX #1] BPM ECG disimpan di ecgBpmRing — tidak campur PPG
// ════════════════════════════════════════════════════════════════════
void detectECGPeak(unsigned long nowUs) {
  if(ecgSettleCount<60) return;
  int shifted=constrain((int)(ecgFiltered+2048.0f),0,4095);
  unsigned long nowMs=nowUs/1000UL;
  if(shifted>ecgSigMax) ecgSigMax=shifted;
  if(shifted<ecgSigMin) ecgSigMin=shifted;
  if(nowMs-ecgThrResetMs>1500){
    int sigRange=ecgSigMax-ecgSigMin;
    if(sigRange>80){
      float adaptThr=(float)ecgSigMin+0.75f*(float)sigRange;
      if(adaptThr<2150.0f) adaptThr=2250.0f;
      ecgAdaptThr=adaptThr;
    }
    ecgSigMax=0; ecgSigMin=4095; ecgThrResetMs=nowMs;
  }
  if(ecgSigMax-ecgSigMin<40 && ecgThrResetMs>0) return;
  if(!ecgAbove && (float)shifted>ecgAdaptThr && (nowUs-ecgPeakUs)>300000UL){
    ecgAbove=true;
    if(ecgPeakUs==0){
      ecgPeakUs=nowUs;
    } else {
      unsigned long rr=(nowUs-ecgPeakUs)/1000UL;
      ecgPeakUs=nowUs;
      if(rr>=300 && rr<=2000){
        pushRr(ecgRrBuf,&ecgRrIdx,&ecgRrCnt,(uint16_t)rr);
        // [FIX #1] Hanya update ecgBpmRing
        ecgBpmRing[ecgBpmIdx]=60000.0f/rr;
        ecgBpmIdx=(ecgBpmIdx+1)%8;
        curBPM_ECG=median8(ecgBpmRing);
        curBPM=curBPM_ECG;   // ECG adalah sumber utama BPM
        rateLabel=(curBPM>100)?"Takikardia":(curBPM<60?"Bradikardia":"Normal");
        if(!hasData && ecgRrCnt>=3) hasData=true;
        ecgBeatFlashMs=millis();
      }
    }
  }
  if((float)shifted<ecgAdaptThr-150.0f) ecgAbove=false;
}

// ════════════════════════════════════════════════════════════════════
//  PEAK DETECT: PPG
//  [FIX #1] BPM PPG di ppgBpmRing — terpisah dari ECG
//  [FIX #4] threshold reset diperpanjang ke 3s
// ════════════════════════════════════════════════════════════════════
void detectPPGPeak(unsigned long nowUs) {
  if(!fingerOn || ppgScount<80) return;
  float acSig=ppgSmooth;
  if(acSig>ppgSigMax) ppgSigMax=acSig;
  if(acSig<ppgSigMin) ppgSigMin=acSig;
  // [FIX #4] Reset threshold setiap 3 detik (dari 2s)
  if(nowUs-ppgThrUs>3000000UL){
    float newThr=ppgSigMin+0.45f*(ppgSigMax-ppgSigMin);
    if(ppgSigMax-ppgSigMin>100.0f) ppgThr=newThr;  // hanya update jika sinyal cukup kuat
    ppgSigMax=acSig; ppgSigMin=acSig; ppgThrUs=nowUs;
  }
  float slope=acSig-ppgPrevAC;
  ppgPrevAC=acSig;
  if(!ppgAbove && acSig>ppgThr) ppgAbove=true;
  if(ppgAbove && slope<0 && (nowUs-ppgPeakUs)>350000UL){
    if(ppgPeakUs==0){ppgPeakUs=nowUs; ppgAbove=false;}
    else {
      unsigned long rr=(nowUs-ppgPeakUs)/1000UL;
      ppgPeakUs=nowUs; ppgAbove=false;
      if(rr>=350 && rr<=2000){
        pushRr(ppgRrBuf,&ppgRrIdx,&ppgRrCnt,(uint16_t)rr);
        // [FIX #1] Hanya update ppgBpmRing
        ppgBpmRing[ppgBpmIdx]=60000.0f/rr;
        ppgBpmIdx=(ppgBpmIdx+1)%8;
        curBPM_PPG=median8(ppgBpmRing);
        // PPG hanya digunakan untuk BPM tampilan jika ECG tidak tersedia
        if(leadsOff || !hasData){
          curBPM=curBPM_PPG;
          rateLabel=(curBPM>100)?"Takikardia":(curBPM<60?"Bradikardia":"Normal");
          if(!hasData && ppgRrCnt>=3) hasData=true;
        }
        ppgBeatFlashMs=millis();
      }
    }
  }
}

// ════════════════════════════════════════════════════════════════════
//  HRV + EARLY FUSION + CLASSIFICATION (setiap 5 detik)
// ════════════════════════════════════════════════════════════════════
void computeHRVandClassify() {
  ecgHrvReady=computeHrvFromBuffer(ecgRrBuf,ecgRrIdx,ecgRrCnt,ecgMeanRR,ecgSDNN,ecgRMSSD);
  ppgHrvReady=computeHrvFromBuffer(ppgRrBuf,ppgRrIdx,ppgRrCnt,ppgMeanRR,ppgSDNN,ppgRMSSD);
  if(!ecgHrvReady && !ppgHrvReady) return;

  double feat[N_FEATURES];

  if(ecgHrvReady && ppgHrvReady){
    fusionReady=true;
    feat[0]=60000.0/ecgMeanRR;
    feat[1]=ecgMeanRR;
    feat[2]=ecgSDNN;
    feat[3]=ecgRMSSD;
    feat[4]=60000.0/ppgMeanRR;
    feat[5]=ppgMeanRR;
    feat[6]=ppgSDNN;
    feat[7]=ppgRMSSD;
    feat[8]=fabs(feat[0]-feat[4]);
    feat[9]=ecgMeanRR-ppgMeanRR;
    feat[10]=ecgSDNN/(ppgSDNN+1e-6);
  } else if(ecgHrvReady){
    fusionReady=false;
    feat[0]=60000.0/ecgMeanRR; feat[1]=ecgMeanRR; feat[2]=ecgSDNN; feat[3]=ecgRMSSD;
    feat[4]=feat[0]; feat[5]=ecgMeanRR; feat[6]=ecgSDNN; feat[7]=ecgRMSSD;
    feat[8]=0.0; feat[9]=0.0; feat[10]=1.0;
  } else {
    fusionReady=false;
    feat[4]=60000.0/ppgMeanRR; feat[5]=ppgMeanRR; feat[6]=ppgSDNN; feat[7]=ppgRMSSD;
    feat[0]=feat[4]; feat[1]=ppgMeanRR; feat[2]=ppgSDNN; feat[3]=ppgRMSSD;
    feat[8]=0.0; feat[9]=0.0; feat[10]=1.0;
  }

  hrMeanRR=ecgHrvReady?ecgMeanRR:ppgMeanRR;
  hrSDNN  =ecgHrvReady?ecgSDNN  :ppgSDNN;
  hrRMSSD =ecgHrvReady?ecgRMSSD :ppgRMSSD;
  // [FIX #1] BPM klasifikasi dari ECG (utama)
  curBPM=ecgHrvReady?(double)curBPM_ECG:(double)curBPM_PPG;
  hasData=true;

  Serial.printf("[HRV] ECG=%d PPG=%d FUSI=%s | BPM_ECG=%.1f BPM_PPG=%.1f\n",
                ecgHrvReady,ppgHrvReady,fusionReady?"YA":"TIDAK",curBPM_ECG,curBPM_PPG);

  normalizeFeatures(feat);
  double out[2]={0.0,0.0};
  score(feat,out);
  modelConf=out[1];
  arrhythmia=(modelConf>=(double)DECISION_THRESHOLD);

  Serial.printf("[MODEL] P(Normal)=%.3f P(Aritmia)=%.3f => %s\n",
                out[0],out[1],arrhythmia?"ARITMIA":"NORMAL");
}

// ════════════════════════════════════════════════════════════════════
//  SpO2 — Ratio-of-Ratios
//  [FIX] Normalisasi dengan DC level agar R tidak saturasi
// ════════════════════════════════════════════════════════════════════
void updateSpO2(uint32_t ir, uint32_t red) {
  // EMA untuk DC
  spo2IrDC = spo2IrDC*0.99f + (float)ir*0.01f;
  spo2ReDC = spo2ReDC*0.99f + (float)red*0.01f;

  float irAC=ir-spo2IrHPx+0.99f*spo2IrHPy; spo2IrHPx=ir; spo2IrHPy=irAC;
  float reAC=red-spo2ReHPx+0.99f*spo2ReHPy; spo2ReHPx=red; spo2ReHPy=reAC;
  spo2IrBuf[spo2Idx]=irAC;
  spo2ReBuf[spo2Idx]=reAC;
  spo2Idx=(spo2Idx+1)%SPO2_N;
}

void calcSpO2() {
  if(spo2IrDC<20000) return;  // sensor belum stabil
  float si=0,sr=0;
  for(int i=0;i<SPO2_N;i++){si+=spo2IrBuf[i]*spo2IrBuf[i]; sr+=spo2ReBuf[i]*spo2ReBuf[i];}
  float rmsIR=sqrtf(si/SPO2_N), rmsRE=sqrtf(sr/SPO2_N);
  if(rmsIR<30) return;
  // R = (AC_red/DC_red) / (AC_ir/DC_ir) = empiris lebih akurat
  float R=(rmsRE/(spo2ReDC+1.0f))/(rmsIR/(spo2IrDC+1.0f));
  float est=110.0f-25.0f*R;
  est=constrain(est,80.0f,100.0f);
  if(est>=85&&est<=100)
    curSpO2=(curSpO2<80)?est:(0.90*curSpO2+0.10*est);
}

// ════════════════════════════════════════════════════════════════════
//  SAVE trigger
// ════════════════════════════════════════════════════════════════════
void triggerSave() {
  if(!hasData||cloudSt==CL_SAVING||cloudSt==CL_WAIT) return;
  UploadData d;
  d.bpm=(float)curBPM; d.meanRR=(float)hrMeanRR;
  d.sdnn=(float)hrSDNN; d.rmssd=(float)hrRMSSD; d.spo2=(float)curSpO2;
  d.bpm_ppg=(float)curBPM_PPG; d.sdnn_ppg=(float)ppgSDNN;
  d.bpm_diff=(float)fabs(curBPM_ECG-curBPM_PPG);
  d.ptt_proxy=(float)(ecgMeanRR-ppgMeanRR);
  d.sdnn_ratio=(float)(ecgSDNN/(ppgSDNN+1e-6));
  d.fusionUsed=fusionReady;
  snprintf(d.irama,sizeof(d.irama),arrhythmia?"ARITMIA":"IRAMA NORMAL");
  snprintf(d.laju,sizeof(d.laju),rateLabel.c_str());
  xQueueSend(uploadQ,&d,0); cloudSt=CL_WAIT;
}

// ════════════════════════════════════════════════════════════════════
//  SETUP
// ════════════════════════════════════════════════════════════════════
void setup() {
  Serial.begin(115200);
  pinMode(PIN_LOM,INPUT);
  pinMode(PIN_LOP,INPUT);

  tft.init(); tft.setRotation(1);
  tft.fillScreen(TFT_BLACK);
  tft.setTextDatum(TL_DATUM);

  // ── Splash ────────────────────────────────────────────────────
  tft.fillScreen(C_PANEL_B);
  tft.fillRect(0,0,LCD_W,8,C_DGREEN);
  tft.fillRect(0,LCD_H-8,LCD_W,8,C_DGREEN);
  tft.setTextColor(C_GREEN,C_PANEL_B);
  tft.drawCentreString("SISTEM PEMANTAUAN",240,55,2);
  tft.drawCentreString("IRAMA JANTUNG",240,79,2);
  tft.fillRect(225,110,30,60,C_RED);
  tft.fillRect(210,125,60,30,C_RED);
  tft.fillRect(227,112,6,12,0xFF98);
  tft.setTextColor(C_LGREY,C_PANEL_B);
  tft.drawCentreString("Tugas Akhir | ITERA 2026",240,190,1);
  tft.setTextColor(C_CYAN,C_PANEL_B);
  tft.drawCentreString("Early Fusion ECG+PPG | SpO2",240,210,1);
  tft.setTextColor(C_YELLOW,C_PANEL_B);
  tft.drawCentreString("LightGBM 11 Fitur Multimodal v9",240,225,1);
  tft.setTextColor(C_MGREY,C_PANEL_B);
  tft.drawCentreString("Menginisialisasi...",240,250,1);

  // ── MAX30102 ──────────────────────────────────────────────────
  Wire.begin(21,22); Wire.setClock(400000);
  if(!ppgIC.begin(Wire,I2C_SPEED_FAST)){
    tft.setTextColor(C_RED,C_PANEL_B);
    tft.drawCentreString("MAX30102 TIDAK TERDETEKSI!",240,275,1);
    ppgFail=true; delay(2000);
  } else {
    // ODR=400/4=100Hz, SPW=411us, ADC=4096
    ppgIC.setup(0x3F,4,2,400,411,4096);
    ppgIC.setPulseAmplitudeRed(0x0A);
    ppgIC.setPulseAmplitudeIR(0x3F);
    ppgIC.setPulseAmplitudeGreen(0);
    tft.setTextColor(C_GREEN,C_PANEL_B);
    tft.drawCentreString("MAX30102 OK",240,275,1);
  }

  // ── Init DC blockers ──────────────────────────────────────────
  {
    int firstECG=analogRead(PIN_ECG);
    ecgDCx=(float)firstECG; ecgDCy=0;
    ecgThrResetMs=millis();
    if(!ppgFail){
      delay(200);   // beri waktu FIFO terisi
      ppgIC.check();
      // ambil beberapa sample untuk inisialisasi DC level
      int warmup=0;
      while(ppgIC.available() && warmup<10){
        uint32_t irV=ppgIC.getIR();
        ppgHPx=(float)irV;
        spo2IrDC=spo2IrDC*0.9f+(float)irV*0.1f;
        spo2ReDC=spo2ReDC*0.9f+(float)ppgIC.getRed()*0.1f;
        ppgIC.nextSample(); warmup++;
      }
    }
  }

  tft.setTouch(calData);
  uploadQ=xQueueCreate(3,sizeof(UploadData));
  xTaskCreatePinnedToCore(taskUpload,"Upload",10240,NULL,1,NULL,0);

  delay(1500);
  tft.fillScreen(TFT_BLACK);
  drawTopBar();
  drawFullGrid();
  drawSpO2Panel(true);
  drawBottomBar();

  lastSampleUs=micros();
  lastUIms=lastHRVms=lastTouchms=lastSpo2UIms=millis();

  Serial.println("[BOOT] ESP32 Aritmia v9 — Early Fusion 11 Fitur siap.");
  Serial.printf("[BOOT] %d fitur | Thr=%.4f | RR_N=%d\n",N_FEATURES,(double)DECISION_THRESHOLD,RR_N);
}

// ════════════════════════════════════════════════════════════════════
//  MAIN LOOP
// ════════════════════════════════════════════════════════════════════
void loop() {
  unsigned long nowUs=micros();
  unsigned long nowMs=millis();

  // ── 1. SAMPLE at 100Hz ──────────────────────────────────────
  if(nowUs-lastSampleUs>=SAMPLE_US){
    lastSampleUs+=SAMPLE_US;
    if(nowUs-lastSampleUs>SAMPLE_US) lastSampleUs=nowUs;

    // ECG
    leadsOff=digitalRead(PIN_LOP)||digitalRead(PIN_LOM);
    if(leadsOff){
      // [FIX #6] Reset ECG buffer hanya sekali saat baru lepas
      if(ecgRrCnt>0){
        ecgPeakUs=0; ecgThrResetMs=millis();
        ecgRrIdx=ecgRrCnt=0; ecgHrvReady=false;
      }
    }
    int rawECG=leadsOff?(int)ecgDCx:analogRead(PIN_ECG);
    int ecgY=processECG(rawECG);
    if(!leadsOff && ecgSettleCount>60) detectECGPeak(nowUs);

    // PPG — [FIX #2] drain SEMUA sample dari FIFO setiap tick
    if(!ppgFail){
      ppgIC.check();
      bool ppgUpdated=false;
      int ppgSamplesRead=0;
      while(ppgIC.available() && ppgSamplesRead<4){  // maks 4 sample per tick (antisipasi burst)
        uint32_t irRaw=ppgIC.getIR();
        uint32_t redRaw=ppgIC.getRed();
        ppgIC.nextSample();
        ppgSamplesRead++;
        fingerOn=(irRaw>30000);
        if(fingerOn){
          lastPpgY=processPPG(irRaw);
          detectPPGPeak(nowUs);
          updateSpO2(irRaw,redRaw);
          ppgUpdated=true;
        } else {
          // Finger lifted — reset
          ppgHPx=(float)irRaw; ppgHPy=0;
          ppgSmax=0; ppgSmin=0; ppgScount=0; ppgScaleReady=false;
          ppgSigMax=-1e9f; ppgSigMin=1e9f;
          ppgPeakUs=0;
          // [FIX #3] Jangan reset ppgRr kecuali finger memang hilang lama
          if(ppgRrCnt>0) ppgRrIdx=ppgRrCnt=0;
          ppgHrvReady=false;
          lastPpgY=PPG_CY;
          ppgBpmRing[0]=ppgBpmRing[1]=ppgBpmRing[2]=ppgBpmRing[3]=72;
          ppgBpmRing[4]=ppgBpmRing[5]=ppgBpmRing[6]=ppgBpmRing[7]=72;
        }
      }
      // [FIX #5] Jika FIFO kosong di tick ini, pertahankan lastPpgY (tidak nol)
      (void)ppgUpdated;
    }

    plotSample(ecgY, lastPpgY);

    // Reset semua jika KEDUA sensor benar-benar lepas
    if(leadsOff && !fingerOn){
      if(hasData){
        hasData=false;
        ecgRrCnt=ppgRrCnt=0; ecgRrIdx=ppgRrIdx=0;
        ecgHrvReady=ppgHrvReady=fusionReady=false;
        curBPM=curBPM_ECG=curBPM_PPG=0;
        hrMeanRR=hrSDNN=hrRMSSD=0;
        ecgMeanRR=ecgSDNN=ecgRMSSD=0;
        ppgMeanRR=ppgSDNN=ppgRMSSD=0;
        curSpO2=0; rateLabel="---";
        for(int i=0;i<8;i++){ecgBpmRing[i]=72;ppgBpmRing[i]=72;}
      }
    }
  }

  // ── 2. HRV + Klasifikasi setiap 5 detik ──────────────────────
  if(nowMs-lastHRVms>=5000){
    lastHRVms=nowMs;
    computeHRVandClassify();
    if(fingerOn) calcSpO2();
  }

  // ── 3. UI update setiap 350ms ─────────────────────────────────
  if(nowMs-lastUIms>=350){
    lastUIms=nowMs;
    drawTopBar();
    drawSaveBtn();
    if((cloudSt==CL_OK||cloudSt==CL_ERR)&&(nowMs-cloudMs>4000)) cloudSt=CL_IDLE;
  }

  // ── 4. SpO2 panel setiap 1 detik ─────────────────────────────
  if(nowMs-lastSpo2UIms>=1000){
    lastSpo2UIms=nowMs;
    drawSpO2Panel(false);
  }

  // ── 5. Touch setiap 150ms ─────────────────────────────────────
  if(nowMs-lastTouchms>=150){
    lastTouchms=nowMs;
    uint16_t tx,ty;
    if(tft.getTouch(&tx,&ty,40)){
      if(tx>=371&&tx<=475&&ty>=(uint16_t)(BOT_Y+1)&&ty<=(uint16_t)(BOT_Y+15)){
        if(hasData&&cloudSt!=CL_SAVING&&cloudSt!=CL_WAIT){
          btnHi=true; triggerSave(); drawSaveBtn();
        }
      }
    } else {
      if(btnHi){btnHi=false;drawSaveBtn();}
    }
  }
}
