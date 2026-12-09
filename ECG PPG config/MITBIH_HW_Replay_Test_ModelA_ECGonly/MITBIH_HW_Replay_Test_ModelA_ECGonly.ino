/**
 * ==============================================================================================
 *  MITBIH_HW_Replay_Test_ModelA_ECGonly -- UJI HARDWARE ESP32: ABLASI PPG (MODEL A, ECG-ONLY)
 *  KONFIGURASI: MODEL A ECG-ONLY (16 fitur penuh, lihat scaler_params.h) -- PEMBANDING
 * ==============================================================================================
 *  Tugas Akhir: Muhammad Fathur Raihan - NIM 122430139 - Teknik Biomedis ITERA 2026
 *
 *  TUJUAN: menjawab pertanyaan "apakah fusi PPG benar2 berkontribusi di hardware sungguhan,
 *  bukan cuma asumsi dari OOF Python" -- sketch ini menjalankan Model A (ECG-only, 16 fitur)
 *  pada 3 SEGMEN MIT-BIH YANG IDENTIK (R-peak ground-truth SAMA, dari mitbih_hw_replay_data.h
 *  yg SAMA persis) dengan MITBIH_HW_Replay_Test/ (Model B, ECG+PPG 8 fitur, sudah dijalankan
 *  lebih dulu). SATU-SATUNYA beda: sketch ini TIDAK memanggil onPPGBeat() sama sekali dan
 *  ArrhythmiaDetector di sini tidak punya jalur PPG sedikit pun (lihat ArrhythmiaDetector.h/
 *  cpp di folder ini) -- semua ekstraksi fitur ECG, windowing (10s/5s), dan smoothing
 *  (majority-vote 11) IDENTIK dgn versi ECG+PPG. Selisih verdict/probabilitas antara sketch
 *  ini dan MITBIH_HW_Replay_Test/ pada checkpoint yg SAMA jadi bukti hardware langsung dari
 *  kontribusi PPG (bukan sekadar tabel OOF Python STEP 5B train_lightgbm_multimodal_
 *  STRUCTURED.py) -- bandingkan HASIL Serial Monitor sketch ini dgn hasil sketch pasangannya,
 *  catat kedua tabel side-by-side di laporan (BAB IV/V).
 *
 *  CATATAN METODOLOGI (sama dgn MITBIH_HW_Replay_Test/, harus disebutkan di laporan):
 *   1. R-peak & RR interval memakai ANOTASI GROUND-TRUTH MIT-BIH (bukan hasil deteksi
 *      algoritma adaptive-threshold firmware) -- supaya tes ini murni menguji FITUR+MODEL,
 *      terpisah dari akurasi algoritma deteksi R-peak firmware (itu tes terpisah).
 *   2. Sampel ECG disuntik sbg nilai AC yang sudah dikonversi-balik dari mV MIT-BIH asli
 *      (invers ADC_TO_MV) -- supaya saat ArrhythmiaDetector mengalikan lagi dgn ADC_TO_MV,
 *      amplitudo mV yang dipakai fitur SAMA dgn skala training.
 *   3. Label ground-truth per window: rasio beat ARRHYTHMIA_SYMBOLS thd total beat valid dlm
 *      window >=15% (ATAU ada simbol bahaya !/[/]) = 1 (aritmia), selain itu = 0 (normal) --
 *      lihat tabel ground-truth window-level resmi di akhir mitbih_hw_replay_data.h.
 * ==============================================================================================
 */
#include <Arduino.h>
#include "ArrhythmiaDetector.h"
#include "scaler_params.h"
#include "mitbih_hw_replay_data.h"

extern "C" { void score(double * input, double * output); }

ArrhythmiaDetector arrDet;

static const int16_t* const SEG_AC[N_SEGMENTS]        = { SEG0_AC, SEG1_AC, SEG2_AC };
static const uint32_t* const SEG_BEAT_TMS[N_SEGMENTS]  = { SEG0_BEAT_TMS, SEG1_BEAT_TMS, SEG2_BEAT_TMS };
static const float* const SEG_RR_MS[N_SEGMENTS]        = { SEG0_RR_MS, SEG1_RR_MS, SEG2_RR_MS };
static const int SEG_N_SAMPLES[N_SEGMENTS]             = { SEG0_N_SAMPLES, SEG1_N_SAMPLES, SEG2_N_SAMPLES };
static const int SEG_N_BEATS[N_SEGMENTS]               = { SEG0_N_BEATS, SEG1_N_BEATS, SEG2_N_BEATS };
static const char* const SEG_TAG[N_SEGMENTS]           = { SEG0_TAG, SEG1_TAG, SEG2_TAG };

#define REPLAY_FS        360.0f
#define REPLAY_SAMPLE_US ((uint32_t)(1000000.0f / REPLAY_FS))
#define PRINT_EVERY_MS   5000UL   // cocok dgn STEP_MS di ArrhythmiaDetector (evaluasi tiap 5s)

unsigned long totalLatencyUs = 0;
unsigned long latencyCount   = 0;
unsigned long maxLatencyUs   = 0;

void setup() {
  Serial.begin(115200);
  delay(2000);

  Serial.println(F("===================================================================================================="));
  Serial.println(F("  UJI HARDWARE ESP32: ABLASI PPG -- MODEL A (ECG-ONLY, 16 FITUR) PADA SEGMEN MIT-BIH YG SAMA"));
  Serial.println(F("  Bandingkan dgn hasil MITBIH_HW_Replay_Test/ (Model B, ECG+PPG, 8 fitur) checkpoint-demi-checkpoint"));
  Serial.println(F("  Tugas Akhir: Muhammad Fathur Raihan (122430139) - Teknik Biomedis ITERA 2026"));
  Serial.println(F("===================================================================================================="));

  arrDet.begin(REPLAY_FS);

  for (int s = 0; s < N_SEGMENTS; s++) {
    arrDet.onLeadsOff();   // reset bersih riwayat & smoothing antar segmen (beda rekaman)
    delay(20);

    Serial.println();
    Serial.printf("---- Segmen %d/%d: %-16s | %d sampel | %d beat (ground-truth) | %.1f detik ----\n",
                  s + 1, N_SEGMENTS, SEG_TAG[s], SEG_N_SAMPLES[s], SEG_N_BEATS[s],
                  SEG_N_SAMPLES[s] / REPLAY_FS);
    Serial.println(F("  t(s) | prediksi ESP32 | prob   | beat dlm window"));

    int beatPtr = 0;
    unsigned long segStartMs   = millis();
    unsigned long nextSampleUs = micros();
    unsigned long nextPrintMs  = segStartMs + PRINT_EVERY_MS;

    for (int i = 0; i < SEG_N_SAMPLES[s]; i++) {
      // Pacing real-time 360 Hz (busy-wait halus, sketch uji sekali-jalan)
      nextSampleUs += REPLAY_SAMPLE_US;
      while ((int32_t)(micros() - nextSampleUs) < 0) { /* tunggu */ }

      float acValue = (float)SEG_AC[s][i];

      unsigned long tLatStart = micros();
      arrDet.onEcgSample(acValue);
      unsigned long tLatEnd = micros();
      unsigned long latUs = tLatEnd - tLatStart;
      totalLatencyUs += latUs;
      latencyCount++;
      if (latUs > maxLatencyUs) maxLatencyUs = latUs;

      unsigned long tSegMs = millis() - segStartMs;
      if (beatPtr < SEG_N_BEATS[s] && tSegMs >= SEG_BEAT_TMS[s][beatPtr]) {
        arrDet.onRPeak(SEG_RR_MS[s][beatPtr]);
        // TIDAK ADA arrDet.onPPGBeat() di sini -- ini INTI ablasi: Model A murni ECG.
        beatPtr++;
      }

      unsigned long nowMs = millis();
      arrDet.update(nowMs);

      if (nowMs >= nextPrintMs) {
        nextPrintMs += PRINT_EVERY_MS;
        if (arrDet.hasResult()) {
          Serial.printf("  %4.1f | %-14s | %.4f | %d\n",
                        (nowMs - segStartMs) / 1000.0f,
                        arrDet.isArrhythmia() ? "ARITMIA (1)" : "NORMAL (0)",
                        arrDet.lastProbability(), arrDet.beatsInWindow());
        } else {
          Serial.printf("  %4.1f | (belum cukup beat utk inferensi)\n", (nowMs - segStartMs) / 1000.0f);
        }
      }
    }
  }

  Serial.println();
  Serial.println(F("===================================================================================================="));
  Serial.println(F("  RINGKASAN LATENSI INFERENSI FITUR (onEcgSample, per-sampel, termasuk finalisasi morfologi tertunda)"));
  Serial.println(F("===================================================================================================="));
  Serial.printf("  Total sampel diproses : %lu\n", latencyCount);
  Serial.printf("  Rata-rata latensi     : %.2f us/sampel\n", (double)totalLatencyUs / latencyCount);
  Serial.printf("  Latensi maksimum      : %lu us\n", maxLatencyUs);
  Serial.println(F("===================================================================================================="));
  Serial.println(F("SELESAI. Bandingkan tabel di atas dgn hasil MITBIH_HW_Replay_Test/ (Model B, ECG+PPG) checkpoint-demi-"));
  Serial.println(F("checkpoint -- selisih verdict/prob adalah kontribusi PPG yg terukur langsung di hardware."));
}

void loop() {
  delay(10000);
}
