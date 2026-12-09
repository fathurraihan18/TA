
#include <SPI.h>
#include <TFT_eSPI.h>

// ─── Pin AD8232 ───────────────────────────────────────────────────────
#define PIN_ECG  39
#define PIN_LOM  34
#define PIN_LOP  35

// ─── Sampling ─────────────────────────────────────────────────────────
// Kode SparkFun asli: delay(1) → ~1000sps (terlalu cepat untuk LCD)
// Kita gunakan 200sps agar LCD tidak overload tapi PQRST masih detail
#define SPS       200
#define SAMPLE_US (1000000UL / SPS)

// ─── Layout LCD 480x320 Landscape ────────────────────────────────────
#define LCD_W    480
#define LCD_H    320
#define TOP_H     48    // Panel info atas
#define BOT_H     28    // Panel info bawah
#define PLOT_Y1   TOP_H
#define PLOT_H   (LCD_H - TOP_H - BOT_H)
#define PLOT_Y2  (PLOT_Y1 + PLOT_H - 1)
#define PLOT_CY  (PLOT_Y1 + PLOT_H / 2)
#define BOT_Y    (LCD_H - BOT_H)
#define CURSOR_W  10   // Lebar area hapus di depan sinyal

// ─── Warna RGB565 ─────────────────────────────────────────────────────
#define C_BG     0x0000
#define C_ECG    0x07E0   // Hijau terang
#define C_WHITE  0xFFFF
#define C_LGREY  0xC618
#define C_MGREY  0x8410
#define C_DGREY  0x2104
#define C_RED    0xF800
#define C_ORANGE 0xFD20
#define C_YELLOW 0xFFE0
#define C_GREEN  0x07E0
#define C_CYAN   0x07FF
#define C_PANEL  0x0421
#define C_HDR    0x0210
#define C_GMAJ   0xB000   // Grid mayor merah gelap (5mm)
#define C_GMIN   0x4800   // Grid minor (1mm)

// ─── DC Baseline Tracker (hanya untuk sinyal display) ────────────────
// Alpha sangat kecil → mengikuti baseline SANGAT lambat
// Efek: sinyal AC (termasuk PQRST) tetap utuh, hanya offset DC dihapus
// Semakin kecil alpha → semakin banyak morfologi PQRST yang terlihat
float dcTracker = 2048.0f;
const float DC_ALPHA = 0.003f;   // ~33 detik time constant pada 200sps

// ─── DC Baseline Tracker KEDUA (khusus deteksi R-peak, TIDAK dipakai
// untuk tampilan sama sekali). Baseline lambat di atas dipakai bareng
// untuk tampilan & deteksi menyebabkan baseline wander (lazim akibat
// napas/gerakan) membuat sinyal "nyangkut" di atas ambang selama
// beberapa siklus jantung -> beberapa detak beruntun tidak ke-trigger
// (RR melompat persis 2x/4x lipat, terbukti dari data COM). Tracker
// kedua ini alpha-nya jauh lebih cepat supaya baseline deteksi ikut
// wander tsb, sinyal AC-nya tetap balik ke nol antar detak.
float dcTrackerFast = 2048.0f;
const float DC_ALPHA_FAST = 0.03f;   // ~1.6 detik time constant pada 200sps

// ─── R-Peak Detection (hanya untuk hitung BPM, BUKAN untuk display) ──
// Gunakan sinyal AC yang sama tapi dengan threshold sederhana
// Dinaikkan dari 320ms ke 400ms: pada 320ms, gelombang-T (repolarisasi,
// muncul ~300-440ms setelah R-peak) kadang cukup tinggi melewati threshold
// 60% dan jaraknya ke R-peak sudah lolos refractory -> ikut terhitung
// sebagai "detak" kedua palsu dalam 1 siklus jantung -> BPM melonjak
// drastis sesaat. 400ms (maks ~150bpm) menutup celah itu.
#define REFRACTORY_MS  400
float  peakThr    = 0;
bool   isAbove    = false;
unsigned long lastPeakMs = 0;
float  runMax     = 0;         // Running max sinyal AC (DISPLAY, untuk ampScale)
float  runMin     = 0;         // Running min sinyal AC (DISPLAY, untuk ampScale)
float  runMaxDet  = 0;         // Running max sinyal AC (DETEKSI, baseline cepat)
float  runMinDet  = 0;         // Running min sinyal AC (DETEKSI, baseline cepat)

// ─── BPM (rata-rata dari 8 R-R interval terakhir) ────────────────────
#define RR_BUF 8
float  rrMs[RR_BUF] = {0};
int    rrIdx = 0, rrCnt = 0;
float  curBPM   = 0;
bool   hasData  = false;

// ─── Debug (dikirim ke Serial untuk monitoring/analisis via COM) ─────
unsigned long dbgBeatCount     = 0;   // total R-peak terdeteksi (sebelum outlier rejection)
float         dbgLastRR        = -1;  // RR interval mentah dari peak terakhir
float         dbgLastInstantBpm = -1; // BPM instan dari RR mentah tsb (sebelum rata-rata)
unsigned long beatFlashMs = 0;

// ─── Waveform Sweep ───────────────────────────────────────────────────
int   waveX   = 0;
int   prevY   = PLOT_CY;

// ─── Timing ───────────────────────────────────────────────────────────
unsigned long lastSampleUs = 0;
unsigned long lastUIms     = 0;
unsigned long lastReportMs = 0;

// ─── Sensor State ─────────────────────────────────────────────────────
bool  leadsOff   = true;
int   settleN    = 0;
#define SETTLE_N  100   // 0.5 detik pada 200sps

// ─── Scale untuk mapping ke layar ─────────────────────────────────────
// ampScale: kisaran sinyal AC yang dipetakan ke setengah tinggi plot
// Dibuat adaptif agar waveform mengisi layar dengan baik
float ampScale   = 600.0f;   // Mulai konservatif, adaptif ke bawah

TFT_eSPI tft = TFT_eSPI();

// ════════════════════════════════════════════════════════════════════
//  HELPER: Sisipkan RR ke buffer, dengan interpolasi kalau RR ≈ N x
//  interval normal (N detak terlewat, terbukti dari data COM terjadi
//  akibat dropout kontak elektroda sesaat - sinyal mentahnya memang
//  datar/tanpa QRS, bukan soal ambang deteksi). Sebelumnya nilai RR
//  mentah yang jomplang ini tetap masuk buffer & mencemari rata-rata
//  sampai ter-timpa (RR_BUF=8 slot). Sekarang disisipkan N interval
//  hasil interpolasi (RR/N) supaya buffer tetap representatif.
// ════════════════════════════════════════════════════════════════════
void insertRR(float rr) {
  float expected = (curBPM > 30.0f && curBPM < 200.0f) ? (60000.0f / curBPM) : rr;
  int n = (int)(rr / expected + 0.5f);
  if (n >= 2 && n <= 4) {
    float perBeat = rr / (float)n;
    if (fabs(perBeat - expected) < expected * 0.20f) {
      for (int i = 0; i < n; i++) {
        rrMs[rrIdx] = perBeat;
        rrIdx = (rrIdx + 1) % RR_BUF;
        if (rrCnt < RR_BUF) rrCnt++;
      }
      return;
    }
  }
  rrMs[rrIdx] = rr;
  rrIdx = (rrIdx + 1) % RR_BUF;
  if (rrCnt < RR_BUF) rrCnt++;
}

// ════════════════════════════════════════════════════════════════════
//  HELPER: Hitung BPM dari buffer R-R
// ════════════════════════════════════════════════════════════════════
float calcBPM() {
  if (rrCnt < 3) return 0;
  int n = min(rrCnt, RR_BUF);
  float sum = 0;
  int valid = 0;
  // Rata-rata R-R, buang outlier >40% dari rata kasar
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

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Gambar grid EKG
// ════════════════════════════════════════════════════════════════════
void drawGrid() {
  tft.fillRect(0, PLOT_Y1, LCD_W, PLOT_H, C_BG);
  for (int y = PLOT_Y1; y <= PLOT_Y2; y += 8) {
    bool maj = ((y - PLOT_Y1) % 40 == 0);
    tft.drawFastHLine(0, y, LCD_W, maj ? C_GMAJ : C_GMIN);
  }
  for (int x = 0; x < LCD_W; x += 8) {
    bool maj = (x % 40 == 0);
    tft.drawFastVLine(x, PLOT_Y1, PLOT_H, maj ? C_GMAJ : C_GMIN);
  }
  tft.setTextColor(C_ECG, C_BG);
  tft.drawString("ECG Lead-II — AD8232", 3, PLOT_Y1 + 2, 1);
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Restore grid pada kolom x
// ════════════════════════════════════════════════════════════════════
void restoreCol(int x) {
  bool majV = (x % 40 == 0);
  if (x % 8 == 0) {
    tft.drawFastVLine(x, PLOT_Y1, PLOT_H, majV ? C_GMAJ : C_GMIN);
  } else {
    for (int y = PLOT_Y1; y <= PLOT_Y2; y += 8) {
      bool majH = ((y - PLOT_Y1) % 40 == 0);
      tft.drawPixel(x, y, (majV || majH) ? C_GMAJ : C_GMIN);
    }
  }
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Plot satu titik sinyal (sweep)
// ════════════════════════════════════════════════════════════════════
void plotPoint(int newY) {
  int cx = (waveX + CURSOR_W) % LCD_W;
  tft.drawFastVLine(cx, PLOT_Y1, PLOT_H, C_BG);
  restoreCol(cx);

  int y0 = constrain(prevY, PLOT_Y1, PLOT_Y2);
  int y1 = constrain(newY,  PLOT_Y1, PLOT_Y2);
  if (y1 >= y0) tft.drawFastVLine(waveX, y0, y1 - y0 + 1, C_ECG);
  else          tft.drawFastVLine(waveX, y1, y0 - y1 + 1, C_ECG);

  prevY = y1;
  waveX = (waveX + 1) % LCD_W;
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Top Bar — BPM + Status
// ════════════════════════════════════════════════════════════════════
void drawTopBar() {
  tft.fillRect(0, 0, LCD_W, TOP_H, C_PANEL);
  tft.drawFastHLine(0, TOP_H - 1, LCD_W, C_DGREY);

  // Ikon jantung (berkedip saat beat)
  bool beat = (millis() - beatFlashMs < 120) && hasData && !leadsOff;
  uint16_t hc = beat ? C_RED : 0x4000;
  tft.fillRect(4,  4, 10,  8, hc);
  tft.fillRect(3,  6, 12,  6, hc);
  tft.fillCircle(8,  6, 4, hc);
  tft.fillCircle(14, 6, 4, hc);

  // BPM besar (font 4 = ~26px)
  tft.setTextColor(C_LGREY, C_PANEL);
  tft.drawString("BPM", 22, 2, 1);

  char buf[12];
  uint16_t bCol;
  if (!hasData || leadsOff) { strcpy(buf, "---"); bCol = C_MGREY; }
  else {
    snprintf(buf, sizeof(buf), "%.0f", curBPM);
    bCol = curBPM > 100 ? C_RED : (curBPM < 60 ? C_ORANGE : C_YELLOW);
  }
  tft.setTextColor(bCol, C_PANEL);
  tft.drawString(buf, 22, 10, 4);

  // Status laju
  const char* lbl = leadsOff ? "Leads Off" :
                    !hasData  ? "Menghitung..." :
                    curBPM > 100 ? "TAKIKARDIA" :
                    curBPM < 60  ? "BRADIKARDIA" : "NORMAL";
  uint16_t lc = leadsOff ? C_MGREY : !hasData ? C_LGREY :
                curBPM > 100 ? C_RED : curBPM < 60 ? C_ORANGE : C_GREEN;
  tft.setTextColor(lc, C_PANEL);
  tft.drawString(lbl, 22, 36, 1);

  tft.drawFastVLine(155, 0, TOP_H, C_DGREY);

  // Panel tengah: status live (dulu ada klaim "LULUS" statis yang tidak
  // dihitung dari data nyata - dihapus, diganti info live apa adanya)
  tft.fillRect(156, 0, 164, TOP_H, C_PANEL);
  tft.setTextColor(C_WHITE, C_PANEL);
  tft.drawString("KALIBRASI ECG", 160, 2, 1);
  tft.setTextColor(C_CYAN, C_PANEL);
  char rrTxt[32];
  if (dbgLastRR > 0) snprintf(rrTxt, sizeof(rrTxt), "RR terakhir: %.0f ms", dbgLastRR);
  else snprintf(rrTxt, sizeof(rrTxt), "RR terakhir: -");
  tft.drawString(rrTxt, 160, 16, 1);
  tft.setTextColor(C_LGREY, C_PANEL);
  char sc[32];
  snprintf(sc, sizeof(sc), "Amp: %.0f  Thr: %.0f", runMaxDet - runMinDet, peakThr);
  tft.drawString(sc, 160, 30, 1);

  tft.drawFastVLine(319, 0, TOP_H, C_DGREY);

  // Panel kanan: leads status + settle
  tft.fillRect(320, 0, 160, TOP_H, C_PANEL);
  tft.setTextColor(C_WHITE, C_PANEL);
  tft.drawString("SENSOR ECG", 324, 2, 1);

  if (leadsOff) {
    tft.setTextColor(C_RED, C_PANEL);
    tft.drawString("LEADS OFF!", 324, 16, 2);
    tft.setTextColor(C_LGREY, C_PANEL);
    tft.drawString("Pasang elektroda", 324, 36, 1);
  } else {
    tft.setTextColor(C_GREEN, C_PANEL);
    tft.drawString("OK", 324, 16, 2);
    char sc2[28];
    snprintf(sc2, sizeof(sc2), "R-peak: %d", rrCnt);
    tft.setTextColor(C_CYAN, C_PANEL);
    tft.drawString(sc2, 324, 36, 1);
  }
}

// ════════════════════════════════════════════════════════════════════
//  DISPLAY: Bottom Bar — panduan PQRST
// ════════════════════════════════════════════════════════════════════
void drawBotBar() {
  tft.fillRect(0, BOT_Y, LCD_W, BOT_H, C_PANEL);
  tft.drawFastHLine(0, BOT_Y, LCD_W, C_DGREY);
  tft.setTextColor(C_LGREY, C_PANEL);
  tft.setTextSize(1);
  tft.setCursor(4, BOT_Y + 5);
  tft.print("PQRST: P=depolarisasi atrium | QRS=depolarisasi ventrikel | T=repolarisasi ventrikel");
  tft.setTextColor(C_CYAN, C_PANEL);
  tft.setCursor(4, BOT_Y + 16);
  tft.print("Jika PQRST tidak terlihat: elektroda longgar / noise EMI tinggi");
}

// ════════════════════════════════════════════════════════════════════
//  SETUP
// ════════════════════════════════════════════════════════════════════
void setup() {
  Serial.begin(115200);

  // ADC ESP32 — sama persis dengan SparkFun Uno kecuali resolusi 12-bit
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);   // Range 0–3.3V
  pinMode(PIN_LOM, INPUT);
  pinMode(PIN_LOP, INPUT);

  tft.init();
  tft.setRotation(1);
  tft.fillScreen(C_BG);

  // Splash
  tft.setTextColor(C_ECG, C_BG);
  tft.drawCentreString("ECG AD8232 — PQRST Display", 240, 100, 4);
  tft.setTextColor(C_GREEN, C_BG);
  tft.drawCentreString("Mode Kalibrasi - Bandingkan BPM dengan Referensi", 240, 148, 2);
  tft.setTextColor(C_LGREY, C_BG);
  tft.drawCentreString("Pasang elektroda RA / LA / RL ...", 240, 180, 2);
  delay(2000);

  tft.fillScreen(C_BG);
  drawGrid();
  drawTopBar();
  drawBotBar();

  dcTracker = 2048.0f;  // Titik tengah ADC 12-bit

  Serial.println("============================================");
  Serial.println("  ECG AD8232 — PQRST Display");
  Serial.println("  Mode Kalibrasi - bandingkan BPM dengan alat referensi");
  Serial.println("============================================");
  Serial.println("raw,acSignal,acSignalDet,peakThr,ppDet,leadsOff,beatCount,lastRR,lastInstantBpm,curBPM,hasData");
}

// ════════════════════════════════════════════════════════════════════
//  LOOP — Mengikuti logika SparkFun: baca ADC, kirim / tampilkan
// ════════════════════════════════════════════════════════════════════
void loop() {
  unsigned long nowUs = micros();
  if ((nowUs - lastSampleUs) < SAMPLE_US) return;
  lastSampleUs = nowUs;
  unsigned long nowMs = millis();

  // ── Leads-off check (sama seperti SparkFun: digitalRead LO+/LO-) ──
  leadsOff = (digitalRead(PIN_LOP) == HIGH || digitalRead(PIN_LOM) == HIGH);

  // ── Baca ADC (sama seperti SparkFun: analogRead) ──────────────────
  int raw = analogRead(PIN_ECG);   // 0–4095 (12-bit ESP32)

  if (leadsOff) {
    // Sinyal invalid → garis tengah biru (seperti Processing SparkFun)
    dcTracker = 2048.0f;
    dcTrackerFast = 2048.0f;
    // PENTING: settleN direset di sini juga. Sebelumnya settleN hanya
    // pernah mencapai SETTLE_N sekali (dari boot) dan tidak pernah turun
    // lagi -> setiap kali elektroda dilepas-pasang ulang, fase settle
    // cepat (0.5 detik) ini dilewati, dcTracker jadi butuh puluhan detik
    // (alpha 0.003) untuk mengejar baseline baru -> sinyal terlihat
    // drift/miring tiap kali pasang ulang.
    settleN = 0;
    plotPoint(PLOT_CY);
    if (nowMs - lastUIms > 400) { lastUIms = nowMs; drawTopBar(); }
    return;
  }

  // ── Settle 0.5 detik ──────────────────────────────────────────────
  if (settleN < SETTLE_N) {
    settleN++;
    dcTracker = (float)raw;      // Init DC tracker cepat di awal
    dcTrackerFast = (float)raw;  // Init tracker deteksi juga
    plotPoint(PLOT_CY);
    return;
  }

  // ── DC Baseline removal ───────────────────────────────────────────
  // Alpha SANGAT kecil → baseline bergerak sangat lambat
  // Hasilnya: gelombang P, Q, R, S, T semua terlihat utuh
  dcTracker += DC_ALPHA * ((float)raw - dcTracker);
  float acSignal = (float)raw - dcTracker;   // Sinyal AC murni: PQRST (DISPLAY)

  // Baseline cepat kedua, KHUSUS deteksi R-peak (tidak memengaruhi tampilan
  // sama sekali). Alpha jauh lebih besar -> ikut baseline wander -> sinyal
  // deteksi selalu balik ke nol antar detak, tidak "nyangkut" di atas
  // ambang saat baseline melayang -> mencegah beberapa detak beruntun
  // terlewat (RR melompat 2x/4x, terbukti dari data COM sebelumnya).
  dcTrackerFast += DC_ALPHA_FAST * ((float)raw - dcTrackerFast);
  float acSignalDet = (float)raw - dcTrackerFast;

  // ── Adaptif ampScale (tetap pakai baseline lambat, TIDAK diubah) ──
  // Update running max/min untuk track amplitude aktual
  if (acSignal > runMax) runMax = acSignal;
  else                   runMax *= 0.9999f;
  if (acSignal < runMin) runMin = acSignal;
  else                   runMin *= 0.9999f;

  float pp = runMax - runMin;  // Peak-to-peak amplitude (DISPLAY)
  if (pp > 100.0f) {
    // Sesuaikan ampScale perlahan agar waveform mengisi 70% plot
    float target = pp / 0.70f;
    ampScale += 0.01f * (target - ampScale);  // Peluruhan lambat
  }

  // ── Map AC ke koordinat Y LCD ─────────────────────────────────────
  // acSignal → [−ampScale/2 .. +ampScale/2] → [PLOT_Y2 .. PLOT_Y1]
  float halfH = (float)(PLOT_H / 2);
  int   plotY = PLOT_CY - (int)((acSignal / ampScale) * halfH * 2.0f);
  plotY = constrain(plotY, PLOT_Y1, PLOT_Y2);

  // ── Plot LANGSUNG (raw AC, tanpa filter tambahan) ─────────────────
  plotPoint(plotY);

  // ── R-Peak Detection (baseline cepat, threshold sederhana) ────────
  // Envelope & threshold dihitung dari acSignalDet (baseline cepat),
  // BUKAN dari acSignal yang dipakai tampilan.
  // Decay 0.999 (~3.5 detik half-life) TERLALU LAMBAT: threshold dari
  // detak kuat masih "nyangkut" tinggi saat detak berikutnya sedikit
  // lebih lemah -> detak itu terlewat (RR jadi persis 2x/4x).
  // Decay 0.994 (~600ms half-life) kebalikannya TERLALU CEPAT: envelope
  // sudah menciut signifikan SEBELUM gelombang-T muncul (~300-440ms
  // pasca-R), jadi gelombang-T ikut melewati 60% ambang yang sudah
  // mengecil -> kehitung sebagai detak palsu (RR jadi pendek ~400-500ms).
  // 0.998 (~1.4 detik half-life, ~85% tersisa di titik 400ms) titik
  // tengah: cukup lambat supaya gelombang-T masih di bawah ambang,
  // cukup cepat supaya turun berarti sebelum detak berikutnya (~750ms).
  if (acSignalDet > runMaxDet) runMaxDet = acSignalDet;
  else                         runMaxDet *= 0.998f;
  if (acSignalDet < runMinDet) runMinDet = acSignalDet;
  else                         runMinDet *= 0.998f;

  float ppDet = runMaxDet - runMinDet;
  peakThr = runMinDet + 0.60f * ppDet;

  bool aboveNow = (acSignalDet > peakThr) && (ppDet > 150.0f);
  if (aboveNow && !isAbove && (nowMs - lastPeakMs) > REFRACTORY_MS) {
    // R-peak terdeteksi
    beatFlashMs = nowMs;
    dbgBeatCount++;
    if (lastPeakMs > 0) {
      float rr = (float)(nowMs - lastPeakMs);
      dbgLastRR = rr;
      dbgLastInstantBpm = 60000.0f / rr;
      // Batas atas dinaikkan 1800->3600ms supaya dropout ~2x-4x RR normal
      // masih tertangkap & diinterpolasi oleh insertRR(), bukan langsung
      // dibuang (dulu RR>1800 hilang begitu saja, termasuk kasus 2333ms
      // yang terbukti dari data COM adalah 3 detak yang "hilang" bersamaan).
      if (rr >= REFRACTORY_MS && rr <= 3600) {
        insertRR(rr);
        float bpm = calcBPM();
        if (bpm > 30 && bpm < 200) {
          curBPM  = bpm;
          hasData = true;
        }
      }
    }
    lastPeakMs = nowMs;
  }
  isAbove = aboveNow;

  // ── Update UI setiap 200ms ────────────────────────────────────────
  if (nowMs - lastUIms > 200) {
    lastUIms = nowMs;
    drawTopBar();
  }

  // ── Serial CSV: raw,acSignal,acSignalDet,peakThr,ppDet,leadsOff,
  //    beatCount,lastRR,lastInstantBpm,curBPM,hasData — 50Hz (tiap 20ms),
  //    untuk monitoring & analisis sinyal + event R-peak langsung via COM
  if (nowMs - lastReportMs >= 20) {
    lastReportMs = nowMs;
    Serial.printf("%d,%d,%d,%d,%d,%d,%lu,%d,%d,%d,%d\n",
                  raw, (int)acSignal, (int)acSignalDet, (int)peakThr, (int)ppDet,
                  leadsOff ? 1 : 0, dbgBeatCount, (int)dbgLastRR,
                  (int)dbgLastInstantBpm, (int)curBPM, hasData ? 1 : 0);
  }
}
