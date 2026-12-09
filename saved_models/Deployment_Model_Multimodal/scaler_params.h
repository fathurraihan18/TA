#ifndef SCALER_PARAMS_H
#define SCALER_PARAMS_H

/**
 * scaler_params.h -- Model: ECG+PPG Multimodal (seleksi fitur, 8 fitur) (8 Fitur)
 * Generated: 2026-10-06 12:12:20
 * Validasi: StratifiedGroupKFold INTER-PATIENT (5-fold, grup = pasien/rekaman) +
 *           SMOTEENN & scale_pos_weight hanya di training fold (Training_LightGBM.ipynb)
 * Metrik OOF (sblm smoothing) -- Akurasi: 87.99%, Sensitivitas: 90.66%,
 * Spesifisitas: 86.98%, Presisi: 72.46%,
 * F1: 0.8055, ROC-AUC: 0.9338
 * Metrik setelah smoothing temporal (win=11) -- Akurasi: 89.01%,
 * Sensitivitas: 90.22%, Spesifisitas: 88.56%,
 * Presisi: 74.87%, F1: 0.8183
 *
 * WAJIB: firmware menerapkan majority-vote smoothing window=11 pada
 * SMOOTH_WINDOW prediksi biner berurutan (ring buffer ~11 byte RAM) sebelum
 * dipakai sbg keputusan akhir -- identik metodologi Training_LightGBM.ipynb Bagian 10.
 *
 * Urutan fitur WAJIB SAMA:
 *   [0] cv_rr
 *   [1] r_amp_mean
 *   [2] qrs_width_mean
 *   [3] qrs_width_std
 *   [4] st_level_mean
 *   [5] st_level_std
 *   [6] bpm_ppg
 *   [7] rmssd_ppg
 */

#define N_FEATURES          8
#define DECISION_THRESHOLD  0.450000f

static const double SCALER_CENTER[8] = {
    0.049883473152, 1.620000000000, 37.179500000000, 3.055600000000, -0.050400000000, 0.031500000000, 74.583000000000, 56.865950000000
};

static const double SCALER_SCALE[8] = {
    0.134784085468, 0.873887250000, 22.183400000000, 10.239050000000, 0.102608500000, 0.064077750000, 21.355400000000, 141.902850000000
};

#endif // SCALER_PARAMS_H
