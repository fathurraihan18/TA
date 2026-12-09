/**
 * ArrhythmiaDetector.h -- Ekstraksi 16 fitur (HRV + morfologi QRS/ST) & inferensi
 * LightGBM (SMOTEENN + scale_pos_weight, m2cgen) on-device, real-time, dari sinyal
 * ECG yang sudah di-DC-removal oleh firmware (AC signal, sama seperti yang dipakai
 * untuk plotting layar -- TIDAK ada filter tambahan yang mengubah morfologi).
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
 * PENTING (didokumentasikan, bukan disembunyikan): fitur amplitudo (r_amp_mean/std,
 * st_level_mean/std) dilatih dari sinyal MIT-BIH dalam satuan mV terkalibrasi, sedangkan
 * di sini dihitung dari nilai AC (raw ADC count - baseline) dalam satuan RAW ADC ESP32.
 * Skalanya TIDAK sama dengan data training -- model tetap dijalankan (sesuai keputusan
 * eksplisit), tapi kontribusi 4 fitur amplitudo terhadap keputusan akhir perlu dianggap
 * kurang andal dibanding 12 fitur HRV-timing (berbasis milidetik, skala sama persis
 * dengan training) sampai ada kalibrasi mV yang tervalidasi.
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

    // Panggil saat leads-off terdeteksi / reset settle -- membuang beat pending & riwayat.
    void onLeadsOff();

    // Panggil TIAP iterasi loop(); menjalankan finalisasi morfologi tertunda &
    // memicu inferensi window setiap STEP_MS.
    void update(unsigned long nowMs);

    bool  hasResult()       const { return everRan_; }
    bool  isArrhythmia()    const { return smoothedLabel_ == 1; }
    float lastProbability() const { return lastProb_; }
    int   beatsInWindow()   const { return countInWindow_(millis()); }

    // Vektor 16 fitur MENTAH (sebelum RobustScaler) dari inferensi terakhir --
    // dipakai untuk verifikasi numerik (bandingkan ke Python), bukan alur normal.
    void  getLastRawFeatures(double out[16]) const {
        for (int i = 0; i < 16; i++) out[i] = lastRawFeatures_[i];
    }

private:
    static const int RING_SIZE   = 96;   // buffer sampel mentah (cukup utk 200Hz & 100Hz)
    static const int HIST_SIZE   = 64;   // riwayat beat (RR+morfologi) dlm window
    static const int SMOOTH_SIZE = 11;   // majority-vote window (sama dgn notebook)
    static const unsigned long WINDOW_MS = 10000UL;  // 10 detik (sesuai BAB III)
    static const unsigned long STEP_MS   = 5000UL;   // overlap 50%

    struct BeatRecord {
        unsigned long tMs;
        float rr, amp, width, st;
    };

    // Ring buffer sampel mentah (untuk morfologi QRS/ST)
    float ringBuf_[RING_SIZE];
    long  ringHead_ = 0;          // index sampel TERBARU yang ditulis (monotonic counter)

    // Riwayat beat dlm window (circular, urut waktu)
    BeatRecord hist_[HIST_SIZE];
    int histHead_ = 0;   // slot kosong berikutnya
    int histCount_ = 0;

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
    unsigned long lastInferMs_ = 0;
    double lastRawFeatures_[16] = {0};

    int  countInWindow_(unsigned long nowMs) const;
    void finalizePendingPeak_();
    void runInference_(unsigned long nowMs);
};

#endif // ARRHYTHMIA_DETECTOR_H
