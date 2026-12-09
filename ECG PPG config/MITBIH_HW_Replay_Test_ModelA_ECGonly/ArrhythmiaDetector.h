/**
 * ArrhythmiaDetector.h -- ABLASI/PEMBANDING: MODEL A (ECG-ONLY, 16 FITUR PENUH)
 * ============================================================================
 * Versi ECG-only dari ArrhythmiaDetector.h di folder MITBIH_HW_Replay_Test/
 * (model ECG+PPG 8-fitur). Kelas INI menghilangkan seluruh jalur PPG (tidak
 * ada onPPGBeat(), tidak ada ppgHist_) dan mengembalikan getLastRawFeatures()/
 * lastRawFeatures_ ke 16 fitur penuh, memakai Model A (saved_models/
 * Deployment_Model, scaler_params.h & lgbm_aritmia_model.c di folder ini --
 * disalin APA ADANYA dari ECG PPG config/Test_Offline_Consistency/, BUKAN
 * dibuat ulang) -- model ECG-only pembanding yg SAMA persis dipakai di tabel
 * STEP 5/5B train_lightgbm_multimodal_STRUCTURED.py.
 *
 * TUJUAN sketch pasangannya (MITBIH_HW_Replay_Test_ModelA_ECGonly.ino):
 * menjawab pertanyaan "apakah fusi PPG benar2 berkontribusi, bukan cuma
 * asumsi" dengan ABLASI HARDWARE SUNGGUHAN -- replay 3 segmen MIT-BIH yg
 * IDENTIK (R-peak ground-truth yg SAMA, dari mitbih_hw_replay_data.h yg SAMA)
 * TANPA interval P-P PPG sama sekali, lalu bandingkan verdict/probabilitas
 * checkpoint-demi-checkpoint dgn hasil MITBIH_HW_Replay_Test (ECG+PPG) yg
 * sudah dijalankan lebih dulu. Bedanya HANYA ada/tidaknya fitur PPG -- semua
 * ekstraksi fitur ECG (HRV timing + morfologi QRS/ST), windowing (10s/5s),
 * dan smoothing (majority-vote 11) IDENTIK, jadi selisih verdict yg muncul
 * bisa diatribusikan murni ke kontribusi PPG.
 *
 * Ekstraksi fitur & inferensi LightGBM (SMOTEENN + scale_pos_weight, m2cgen)
 * on-device, real-time, dari sinyal ECG yang sudah di-DC-removal (AC signal).
 * Port 1:1 dari Training_LightGBM.ipynb (extract_features_from_rr +
 * beat_morphology + process_record) ke C++, disesuaikan utk STREAMING kausal:
 *  - Python memakai lokasi R-peak dari ANOTASI wfdb (ground truth); di sini
 *    memakai R-peak yang TERDETEKSI ALGORITMA firmware (adaptive threshold) --
 *    KECUALI di sketch replay MIT-BIH ini, yg menyuntikkan R-peak ground-truth
 *    lewat onRPeak() (lihat .ino), persis spt versi ECG+PPG.
 *  - Window training: 10s tetap; di sini window kausal per STEP_MS=5000ms.
 *  - Morfologi (amplitudo-R, lebar QRS, level ST) difinalisasi satu beat
 *    "terlambat" (lihat finalizePendingPeak_) begitu ring buffer sudah
 *    mengandung offset ST tersebut.
 *
 * Fitur amplitudo (r_amp_mean/std, st_level_mean/std) dikonversi ke mV via
 * ADC_TO_MV = 3300/(4095*1100) -- SAMA persis dgn versi ECG+PPG, lihat catatan
 * keandalan gain AD8232 di ArrhythmiaDetector.h (folder MITBIH_HW_Replay_Test/).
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

    // Vektor 16 fitur MENTAH (sebelum RobustScaler, urutan = scaler_params.h Model A) dari
    // inferensi terakhir -- dipakai untuk verifikasi numerik (bandingkan ke Python),
    // bukan alur normal.
    void  getLastRawFeatures(double out[16]) const {
        for (int i = 0; i < 16; i++) out[i] = lastRawFeatures_[i];
    }

private:
    static const int RING_SIZE   = 96;   // buffer sampel mentah (cukup utk 200Hz & 100Hz)
    static const int HIST_SIZE   = 64;   // riwayat beat ECG (RR+morfologi) dlm window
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

    // Riwayat beat ECG dlm window (circular, urut waktu)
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
