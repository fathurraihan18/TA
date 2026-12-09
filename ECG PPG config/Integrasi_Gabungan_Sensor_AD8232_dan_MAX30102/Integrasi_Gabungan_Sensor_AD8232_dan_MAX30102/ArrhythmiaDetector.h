/**
 * ArrhythmiaDetector.h -- Ekstraksi 8 fitur TERPILIH (6 ECG: HRV timing + morfologi
 * QRS/ST, 2 PPG: bpm_ppg/rmssd_ppg dari interval P-P) & inferensi LightGBM (SMOTEENN +
 * scale_pos_weight, m2cgen) on-device, real-time, dari sinyal ECG yang sudah di-DC-
 * removal oleh firmware (AC signal, sama seperti yang dipakai untuk plotting layar --
 * TIDAK ada filter tambahan yang mengubah morfologi) DIGABUNG dgn interval P-P PPG
 * (via onPPGBeat(), lihat header ini di bawah) -- early fusion sesuai model
 * ECG+PPG Multimodal (8 fitur, lihat scaler_params.h) hasil train_lightgbm_multimodal_
 * STRUCTURED.py STEP 6. Di sketch MITBIH_HW_Replay_Test ini interval P-P PPG-nya BUKAN
 * dari sensor MAX30102 fisik, melainkan PRECOMPUTED di Python (simulate_ppg_peak_samples,
 * model PTT+jitter, identik training) dan disuntik lewat onPPGBeat() -- lihat komentar
 * di mitbih_hw_replay_data.h. Firmware Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102
 * (sensor PPG SUNGGUHAN) perlu pembaruan TERPISAH (deteksi puncak sistolik PPG real dari
 * MAX30102, bukan simulasi) -- BELUM dikerjakan di update ini, lihat catatan penutup.
 *
 * UPDATE (konfigurasi offline-consistency + MIT-BIH replay utk model ECG+PPG 8-fitur):
 * kelas ini SEBELUMNYA 16-fitur ECG-only (baseline train_lightgbm_multimodal_fusion.py).
 * Sekarang N_FEATURES=8 mengikuti scaler_params.h model ECG+PPG Multimodal (seleksi
 * fitur) hasil STEP 4B train_lightgbm_multimodal_STRUCTURED.py -- urutan fitur WAJIB
 * SAMA dgn komentar di scaler_params.h: [cv_rr, r_amp_mean, qrs_width_mean,
 * qrs_width_std, st_level_mean, st_level_std, bpm_ppg, rmssd_ppg].
 *
 * Port 1:1 dari Training_LightGBM.ipynb (extract_features_from_rr + beat_morphology
 * + process_record) ke C++, disesuaikan untuk STREAMING kausal (bukan batch offline):
 *  - Python memakai lokasi R-peak dari ANOTASI wfdb (ground truth); di sini memakai
 *    R-peak yang TERDETEKSI ALGORITMA firmware (adaptive threshold yang sudah ada).
 *  - Window training: 10s tetap, mundur-maju bebas dari titik manapun dalam rekaman.
 *    Di sini window kausal: setiap STEP_MS, ambil semua beat dalam [now-WINDOW_MS, now].
 *    Konsekuensi: RR pertama pada suatu window bisa "menjangkau" balik ke beat sebelum
 *    batas window (Python men-diff HANYA di dalam window, jadi tidak match persis di
 *    tepi window) -- efek tepi ini kecil (maksimum 1 RR per window) dan tidak dihindari
 *    pada sistem real-time murni tanpa buffer masa depan.
 *  - Morfologi (amplitudo-R, lebar QRS, level ST) butuh sampel SESUDAH R-peak (+80ms),
 *    jadi difinalisasi satu beat "terlambat" (lihat finalizePendingPeak_) begitu ring
 *    buffer sudah mengandung offset ST tersebut.
 *
 * PENTING -- UPDATE 2026-09-21 (komentar lama di bawah ini SEBELUMNYA menyatakan fitur
 * amplitudo TIDAK dikonversi ke mV; itu sudah tidak akurat sejak finalizePendingPeak_()
 * di ArrhythmiaDetector.cpp menambahkan konversi ADC_TO_MV. Status TERKINI:
 *   fitur amplitudo (r_amp_mean/std, st_level_mean/std) SEKARANG dikonversi ke mV via
 *   ADC_TO_MV = 3300 / (4095 * 1100), yaitu: rentang ADC ESP32 12-bit (3.3V/4095 count)
 *   dibagi asumsi gain modul AD8232 G=1100 V/V.
 * CATATAN KEANDALAN yang MASIH BERLAKU: nilai gain G=1100 itu adalah asumsi
 * datasheet/umum AD8232, BUKAN hasil kalibrasi terukur pada unit hardware ini --
 * Calib_ECG_AD8232.ino (yang disebut sbg acuan kalibrasi di firmware ini) hanya
 * mengkalibrasi skala TAMPILAN layar (ampScale, px), bukan mV. Selama gain riil
 * modul belum diverifikasi (mis. suntik sinyal amplitudo diketahui & ukur ADC-nya),
 * ke-4 fitur amplitudo tsb tetap perlu dianggap kurang andal dibanding 12 fitur
 * HRV-timing (berbasis milidetik, skala sama persis dengan training).
 */
#ifndef ARRHYTHMIA_DETECTOR_H
#define ARRHYTHMIA_DETECTOR_H

#include <Arduino.h>

class ArrhythmiaDetector {
public:
    // samplingRateHz = laju sampling ECG AKTUAL firmware (mis. 200.0 atau 100.0)
    void begin(float samplingRateHz);

    // Panggil TIAP sampel ECG baru (nilai AC = raw - DC baseline), tiap iterasi sampling,
    // termasuk saat leadsOff (nilai boleh 0, tidak akan dipakai krn onLeadsOff() dipanggil).
    void onEcgSample(float acValue);

    // Panggil PERSIS saat firmware mendeteksi R-peak baru & tahu RR (ms) ke beat sebelumnya.
    // Panggil dengan rrMs <= 0 untuk beat PERTAMA setelah leads-on (belum ada RR).
    void onRPeak(float rrMs);

    // Panggil PERSIS saat interval P-P PPG baru tersedia (di MITBIH_HW_Replay_Test: nilai
    // precomputed dari simulate_ppg_peak_samples() Python, disuntik pada beat/waktu yg
    // SAMA dgn onRPeak() beat tsb -- lihat MITBIH_HW_Replay_Test.ino). Panggil dengan
    // ppMs <= 0 untuk beat PERTAMA setelah leads-on (belum ada interval P-P valid).
    void onPPGBeat(float ppMs);

    // Panggil saat leads-off terdeteksi / reset settle -- membuang beat pending & riwayat.
    void onLeadsOff();

    // Panggil TIAP iterasi loop(); menjalankan finalisasi morfologi tertunda &
    // memicu inferensi window setiap STEP_MS.
    void update(unsigned long nowMs);

    bool  hasResult()       const { return everRan_; }
    bool  isArrhythmia()    const { return smoothedLabel_ == 1; }
    float lastProbability() const { return lastProb_; }
    int   beatsInWindow()   const { return countInWindow_(millis()); }
    // Timestamp (millis) inferensi window TERAKHIR YANG BERHASIL -- dipakai caller
    // (.ino) untuk mendeteksi "window baru barusan selesai" dan memicu logging
    // CSV per-window (lihat blok "Logging per-window" di Integrasi_Gabungan...ino).
    // Hanya maju kalau inferensi BENAR-BENAR menghasilkan prob/fitur baru; kalau
    // window dilewati (beat ECG <4 atau interval PPG <4, mis. jari/elektroda lepas)
    // nilainya TIDAK berubah -- dulu ikut maju, sehingga hasil BASI tercatat sbg
    // window baru (S04-lari: 21 dari 22 baris identik).
    unsigned long lastInferenceMs() const { return lastInferMs_; }

    // Vektor 8 fitur MENTAH (sebelum RobustScaler, urutan = scaler_params.h) dari
    // inferensi terakhir -- dipakai untuk verifikasi numerik (bandingkan ke Python),
    // bukan alur normal.
    void  getLastRawFeatures(double out[8]) const {
        for (int i = 0; i < 8; i++) out[i] = lastRawFeatures_[i];
    }

private:
    static const int RING_SIZE   = 96;   // buffer sampel mentah (cukup utk 200Hz & 100Hz)
    static const int HIST_SIZE   = 64;   // riwayat beat ECG (RR+morfologi) dlm window
    static const int PPG_HIST_SIZE = 64; // riwayat interval P-P PPG dlm window
    static const int SMOOTH_SIZE = 11;   // majority-vote window (sama dgn notebook)
    static const unsigned long WINDOW_MS = 10000UL;  // 10 detik (sesuai BAB III)
    static const unsigned long STEP_MS   = 5000UL;   // overlap 50%

    struct BeatRecord {
        unsigned long tMs;
        float rr, amp, width, st;
    };

    struct PPGRecord {
        unsigned long tMs;
        float pp;
    };

    // Ring buffer sampel mentah (untuk morfologi QRS/ST)
    float ringBuf_[RING_SIZE];
    long  ringHead_ = 0;          // index sampel TERBARU yang ditulis (monotonic counter)

    // Riwayat beat ECG dlm window (circular, urut waktu)
    BeatRecord hist_[HIST_SIZE];
    int histHead_ = 0;   // slot kosong berikutnya
    int histCount_ = 0;

    // Riwayat interval P-P PPG dlm window (circular, urut waktu) -- sejajar dgn hist_
    // tapi buffer TERPISAH krn onPPGBeat() dipanggil independen dari onRPeak() (tidak
    // menunggu finalisasi morfologi spt ECG).
    PPGRecord ppgHist_[PPG_HIST_SIZE];
    int ppgHistHead_ = 0;
    int ppgHistCount_ = 0;

    // Peak yang menunggu finalisasi morfologi (+ST_OFFSET_SAMP setelah peak)
    bool  pendingPeak_ = false;
    long  pendingPeakSampleIdx_ = 0;
    float pendingRR_ = -1.0f;

    // Parameter DSP diturunkan dari samplingRateHz saat begin()
    float fs_ = 200.0f;
    int   qrsHalfWinSamp_ = 22;
    int   stOffsetSamp_   = 16;
    long  sampleCounter_  = 0;

    // Smoothing majority-vote antar window
    int  smoothBuf_[SMOOTH_SIZE] = {0};
    int  smoothIdx_ = 0;
    int  smoothCount_ = 0;
    int  smoothedLabel_ = 0;

    bool  everRan_ = false;
    float lastProb_ = 0.0f;
    unsigned long lastInferMs_ = 0;     // waktu inferensi BERHASIL terakhir (lihat lastInferenceMs)
    unsigned long lastAttemptMs_ = 0;   // waktu percobaan terakhir -- pengatur irama STEP_MS saja
    double lastRawFeatures_[8] = {0};

    int  countInWindow_(unsigned long nowMs) const;
    void finalizePendingPeak_();
    void runInference_(unsigned long nowMs);
};

#endif // ARRHYTHMIA_DETECTOR_H
