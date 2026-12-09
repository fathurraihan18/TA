/**

 * ==============================================================================================
 *  MITBIH_HW_Replay_Test -- UJI HARDWARE ESP32: REPLAY SINYAL MIT-BIH NYATA (REAL-TIME)
 *  KONFIGURASI: MODEL ECG+PPG MULTIMODAL (8 fitur seleksi, lihat scaler_params.h)
 * ==============================================================================================
 *  Tugas Akhir: Muhammad Fathur Raihan - NIM 122430139 - Teknik Biomedis ITERA 2026
 *
 *  UPDATE (konfigurasi ulang utk model ECG+PPG 8-fitur, sebelumnya 16-fitur ECG-only):
 *   - scaler_params.h & lgbm_aritmia_model.c di folder ini SEKARANG dari
 *     saved_models/Deployment_Model_Multimodal (STEP 6 train_lightgbm_multimodal_
 *     STRUCTURED.py) -- BUKAN lagi dari saved_models/Deployment_Model (16-fitur lama).
 *   - Interval P-P PPG (2 dari 8 fitur: bpm_ppg, rmssd_ppg) di-precompute di Python dgn
 *     model PTT+jitter IDENTIK training (simulate_ppg_peak_samples, PTT_MS=190,
 *     PTT_JITTER_MS=10, seed=21) dari R-peak ground-truth yg SAMA, disuntik lewat
 *     arrDet.onPPGBeat() PERSIS di titik waktu yg sama dgn onRPeak() beat tsb (lihat
 *     SEG*_PP_MS di mitbih_hw_replay_data.h). Ini BUKAN sensor MAX30102 sungguhan --
 *     replay test ini tetap menguji FITUR+MODEL (spt sebelumnya utk ECG), skrg meliputi
 *     kontribusi modalitas PPG jg, terpisah dari akurasi sensor PPG fisik (test lain).
 *
 *  BEDA dengan Test_Offline_Consistency_Multimodal.ino:
 *   - Test_Offline_Consistency_Multimodal menguji KONVERSI MODEL saja: 100 vektor 8-fitur
 *     yang SUDAH dihitung di Python langsung disuntikkan ke score() C, dibandingkan instan
 *     (tanpa timing, tanpa windowing, tanpa ekstraksi fitur real-time). Itu membuktikan
 *     m2cgen benar, BUKAN membuktikan pipeline streaming (windowing 10s/5s, morfologi dari
 *     sampel mentah ECG + interval PPG, smoothing majority-vote) berjalan benar di hardware.
 *   - Sketch INI menjalankan ArrhythmiaDetector APA ADANYA (kelas yang sama persis dipakai
 *     Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102.ino -- catatan: firmware itu MASIH
 *     memakai PPG sungguhan dari MAX30102, BELUM di-update memakai ArrhythmiaDetector versi
 *     8-fitur ini; lihat catatan penutup di ArrhythmiaDetector.h) di ESP32 fisik, sampel-
 *     per-sampel, REAL-TIME pada 360 Hz (laju asli MIT-BIH, via arrDet.begin(360.0)),
 *     memakai sinyal ECG lead MLII SUNGGUHAN dari 3 segmen MIT-BIH Arrhythmia Database
 *     (bukan sinyal buatan) + interval P-P PPG precomputed (lihat di atas).
 *
 *  CATATAN METODOLOGI (harus disebutkan di laporan, bukan disembunyikan):
 *   1. R-peak & RR interval memakai ANOTASI GROUND-TRUTH MIT-BIH (bukan hasil deteksi
 *      algoritma adaptive-threshold firmware) -- supaya tes ini murni menguji FITUR+MODEL,
 *      terpisah dari akurasi algoritma deteksi R-peak firmware (itu tes terpisah). Interval
 *      P-P PPG mengikuti pola yg SAMA (precomputed dari R-peak ground-truth yg sama).
 *   2. Sampel ECG disuntik sbg nilai AC yang sudah dikonversi-balik dari mV MIT-BIH asli
 *      (invers ADC_TO_MV) -- supaya saat ArrhythmiaDetector mengalikan lagi dgn ADC_TO_MV,
 *      amplitudo mV yang dipakai fitur SAMA dgn skala training (bypass isu gain AD8232 fisik
 *      yang belum terkalibrasi -- lihat catatan di ArrhythmiaDetector.h).
 *   3. Label ground-truth per window: rasio beat ARRHYTHMIA_SYMBOLS (A,a,J,S,V,F,E,/,f,Q,!,[,])
 *      thd total beat valid dlm window >=15% (ATAU ada simbol bahaya !/[/]) = 1 (aritmia),
 *      selain itu = 0 (normal) -- IDENTIK dgn ARRHYTHMIA_THRESHOLD di Training_LightGBM.ipynb
 *      Bagian 2 (BUKAN "mayoritas V/F" -- definisi lama itu keliru). Sesuai anotasi resmi
 *      PhysioNet, BUKAN keluaran model. Lihat tabel ground-truth window-level resmi di
 *      akhir mitbih_hw_replay_data.h untuk nilai per-checkpoint tiap segmen.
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
static const float* const SEG_PP_MS[N_SEGMENTS]        = { SEG0_PP_MS, SEG1_PP_MS, SEG2_PP_MS };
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
  Serial.println(F("  UJI HARDWARE ESP32: REPLAY SINYAL MIT-BIH NYATA, REAL-TIME (FS=360 Hz, N segmen = 3, total 60 detik)"));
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
        arrDet.onPPGBeat(SEG_PP_MS[s][beatPtr]);   // interval P-P PPG precomputed, beat yg SAMA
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
  Serial.println(F("  (Catatan: waktu inferensi score() model murni sudah diukur terpisah di Test_Offline_Consistency_Multimodal.ino)"));
  Serial.println(F("===================================================================================================="));
  Serial.println(F("SELESAI. Bandingkan tabel prediksi di atas dgn label mayoritas ground-truth per window (lihat laporan)."));
}

void loop() {
  delay(10000);
}
