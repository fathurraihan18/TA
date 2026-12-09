#ifndef SCALER_PARAMS_H
#define SCALER_PARAMS_H

/**
 * scaler_params.h -- Deteksi Aritmia: 16 Fitur (4 dasar HRV + 5 turunan + pnn50 + 4 morfologi QRS + 2 ST-level)
 * Generated: 2026-09-17 00:29:46
 * Metode: SMOTEENN + scale_pos_weight (lihat Bagian 9B notebook untuk perbandingan 5 metode)
 * Validasi OOF: StratifiedGroupKFold INTER-PATIENT (5-fold, groups=record)
 * Model Accuracy: 87.41%, Sensitivity: 89.35%, Specificity: 86.68%
 * Precision: 71.76%, F1: 0.7959, ROC-AUC: 0.9274
 *
 * Urutan 16 Fitur WAJIB SAMA:
 *   [0] bpm
 *   [1] mean_rr
 *   [2] sdnn
 *   [3] rmssd
 *   [4] sd1
 *   [5] sd2
 *   [6] sd1_sd2
 *   [7] pnn50
 *   [8] rel_rmssd
 *   [9] cv_rr
 *   [10] r_amp_mean
 *   [11] r_amp_std
 *   [12] qrs_width_mean
 *   [13] qrs_width_std
 *   [14] st_level_mean
 *   [15] st_level_std
 */

#define N_FEATURES          16
#define DECISION_THRESHOLD  0.475000f

// RobustScaler Center (Median) -- 16 Fitur
static const double SCALER_CENTER[16] = {
    74.527550000000, 805.071550000000, 42.223950000000, 50.849300000000, 35.955884848589, 45.256287146613, 0.889843815544, 25.000000000000, 1.329524493592, 0.050353558593, 1.615563500000, 0.092080000000, 36.706300000000, 3.027000000000, -0.050306500000, 0.031317000000
};

// RobustScaler Scale (IQR) -- 16 Fitur
static const double SCALER_SCALE[16] = {
    21.660675000000, 228.885650000000, 98.081325000000, 152.105225000000, 107.554636051406, 77.684475641751, 0.631069001267, 62.500000000000, 0.496460142962, 0.136286567049, 0.883540250000, 0.154334500000, 21.985450000000, 10.115750000000, 0.103052750000, 0.063242000000
};

#endif // SCALER_PARAMS_H
