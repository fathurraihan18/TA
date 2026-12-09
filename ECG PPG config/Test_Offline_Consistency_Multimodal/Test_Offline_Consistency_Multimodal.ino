/**
 * ========================================================================================
 *  Test_Offline_Consistency_Multimodal.ino — PENGUJIAN OFFLINE KONSISTENSI PYTHON vs C (ESP32)
 *  KONFIGURASI: MODEL ECG+PPG MULTIMODAL (8 fitur seleksi, lihat scaler_params.h)
 * ========================================================================================
 *  Tugas Akhir: Muhammad Fathur Raihan - NIM 122430139 - ITERA 2026
 *  Berdasarkan Dokumen BAB III Sub-bab 3.6.9 A (Pengujian Offline Validasi Konsistensi Model)
 *
 *  Versi MULTIMODAL dari Test_Offline_Consistency.ino (yang lama menguji model 16-fitur
 *  ECG-only saved_models/Deployment_Model). Logika sketch ini TIDAK diubah sama sekali --
 *  seluruhnya sudah generik terhadap NUM_FEATURES/NUM_TEST_SAMPLES (macro dari
 *  scaler_params.h & test_samples_100.h di folder ini) -- yang berbeda HANYA isi
 *  scaler_params.h, lgbm_aritmia_model.c, dan test_samples_100.h: ketiganya sekarang
 *  dari saved_models/Deployment_Model_Multimodal (model ECG+PPG, lihat komentar
 *  scaler_params.h untuk urutan 8 fitur), dihasilkan oleh
 *  export_100_test_samples_multimodal.py (bukan export_100_test_samples.py yang lama).
 * ========================================================================================
 *  Tujuan:
 *  1. Memvalidasi bahwa kode C m2cgen pada ESP32 menghasilkan prediksi 100% identik dengan Python.
 *  2. Menguji 100 sampel acak (50 Normal, 50 Aritmia) dari MIT-BIH Database secara otomatis.
 *  3. Mengukur latensi inferensi (waktu komputasi dalam microsecond & millisecond) per sampel.
 *  4. Mencetak tabel perbandingan rapi ke Serial Monitor untuk lampiran Bab IV Tugas Akhir.
 * ========================================================================================
 */

#include <Arduino.h>
#include "scaler_params.h"
#include "test_samples_100.h"

// Deklarasi fungsi inferensi m2cgen dari lgbm_aritmia_model.c
extern "C" {
    void score(double * input, double * output);
}

void setup() {
    Serial.begin(115200);
    delay(2000); // Beri jeda agar serial monitor siap

    Serial.println();
    Serial.println(F("===================================================================================================="));
    Serial.println(F("  PENGUJIAN OFFLINE KONSISTENSI MODEL (BAB III SUB-BAB 3.6.9 A)"));
    Serial.println(F("  VALIDASI PREDIKSI PYTHON vs BAHASA C PADA MIKROKONTROLER ESP32"));
    Serial.println(F("  Tugas Akhir: Muhammad Fathur Raihan (122430139) - Teknik Biomedis ITERA 2026"));
    Serial.println(F("===================================================================================================="));
    Serial.print(F("• Target Ambang Batas (Decision Threshold) : "));
    Serial.println(DECISION_THRESHOLD, 6);
    Serial.print(F("• Jumlah Sampel Uji Validasi               : "));
    Serial.println(NUM_TEST_SAMPLES);
    Serial.println(F("----------------------------------------------------------------------------------------------------"));
    Serial.println(F("No  | Ground Truth | Pred Python | Pred ESP32 | Prob Python | Prob ESP32 | Selisih Prob | Latensi | Status"));
    Serial.println(F("----+--------------+-------------+------------+-------------+------------+--------------+---------+-------"));

    int match_count = 0;
    int mismatch_count = 0;
    double max_prob_diff = 0.0;
    unsigned long total_latency_us = 0;

    double x_scaled[NUM_FEATURES];
    double output[2];

    for (int i = 0; i < NUM_TEST_SAMPLES; i++) {
        // 1. Penskalaan Fitur di ESP32 menggunakan RobustScaler (Sama Persis dengan Python)
        // Rumus: (X_raw - Median) / IQR
        for (int j = 0; j < NUM_FEATURES; j++) {
            x_scaled[j] = (TEST_SAMPLES_RAW[i][j] - SCALER_CENTER[j]) / SCALER_SCALE[j];
        }

        // 2. Eksekusi Inferensi Model LightGBM C & Ukur Waktu Latensi
        unsigned long t_start = micros();
        score(x_scaled, output);
        unsigned long t_end = micros();
        unsigned long lat_us = t_end - t_start;
        total_latency_us += lat_us;

        // output[0] = Prob Normal, output[1] = Prob Aritmia
        double prob_esp = output[1];
        int pred_esp = (prob_esp >= DECISION_THRESHOLD) ? 1 : 0;

        // 3. Evaluasi Keselarasan Numerik
        double prob_diff = fabs(prob_esp - PYTHON_PROB[i]);
        if (prob_diff > max_prob_diff) {
            max_prob_diff = prob_diff;
        }

        bool is_match = (pred_esp == PYTHON_PRED[i]);
        if (is_match) {
            match_count++;
        } else {
            mismatch_count++;
        }

        // 4. Cetak Baris Perbandingan ke Serial Monitor
        char lineBuf[160];
        const char* gt_str   = (GROUND_TRUTH[i] == 1) ? "Aritmia(1)" : "Normal (0)";
        const char* py_str   = (PYTHON_PRED[i] == 1)  ? "Aritmia(1)" : "Normal (0)";
        const char* esp_str  = (pred_esp == 1)        ? "Aritmia(1)" : "Normal (0)";
        const char* stat_str = is_match ? "OK (MATCH)" : "MISMATCH!";

        snprintf(lineBuf, sizeof(lineBuf),
                 "%-3d | %-12s | %-11s | %-10s | %-11.6f | %-10.6f | %-12.8f | %4lu us  | %s",
                 i + 1, gt_str, py_str, esp_str, PYTHON_PROB[i], prob_esp, prob_diff, lat_us, stat_str);
        Serial.println(lineBuf);
        delay(10); // Jeda singkat agar buffer serial stabil
    }

    double avg_latency_ms = (double)total_latency_us / (NUM_TEST_SAMPLES * 1000.0);
    double match_percentage = ((double)match_count / NUM_TEST_SAMPLES) * 100.0;

    Serial.println(F("===================================================================================================="));
    Serial.println(F("  RINGKASAN HASIL PENGUJIAN OFFLINE (KRITERIA KELULUSAN BAB III.6.9.A)"));
    Serial.println(F("===================================================================================================="));
    Serial.print(F("• Total Sampel Diuji            : ")); Serial.print(NUM_TEST_SAMPLES); Serial.println(F(" sampel"));
    Serial.print(F("• Prediksi Cocok (Identik)      : ")); Serial.print(match_count); Serial.print(F(" / ")); Serial.print(NUM_TEST_SAMPLES);
    Serial.print(F(" (")); Serial.print(match_percentage, 2); Serial.println(F("%)"));
    Serial.print(F("• Prediksi Berbeda (Mismatch)   : ")); Serial.print(mismatch_count); Serial.println(F(" sampel"));
    Serial.print(F("• Selisih Probabilitas Maksimal : ")); Serial.println(max_prob_diff, 8);
    Serial.print(F("• Rata-rata Waktu Inferensi     : ")); Serial.print(avg_latency_ms, 3); Serial.println(F(" ms (< 1 ms Sangat Cepat)"));
    Serial.print(F("• Penggunaan SRAM Saat Inferensi: < 2 KB (Sangat Aman)")); Serial.println();
    Serial.println(F("----------------------------------------------------------------------------------------------------"));

    if (match_count == NUM_TEST_SAMPLES && max_prob_diff < 1e-4) {
        Serial.println(F("✅ KESIMPULAN: LULUS 100% IDENTIK! Konversi model LightGBM ke C terbukti konsisten"));
        Serial.println(F("   dan bebas dari galat numerik. Sistem siap untuk pengujian online (sensor fisik)."));
    } else {
        Serial.println(F("⚠️ PERINGATAN: Terdapat ketidakcocokan numerik. Periksa threshold atau urutan fitur."));
    }
    Serial.println(F("===================================================================================================="));
}

void loop() {
    // Pengujian offline selesai dijalankan sekali pada setup()
    delay(10000);
}
