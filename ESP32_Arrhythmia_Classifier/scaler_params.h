#pragma once
/**
 * scaler_params.h
 * =====================================================================
 *  ArrhythmiNet-Fusion v1 — Auto-generated scaler params untuk ESP32
 *  JANGAN EDIT MANUAL — regenerasi dengan export_model_to_esp32.py
 *
 *  Model  : LightGBM Early Fusion (ECG + PPG), 11 Fitur
 *  Scaler : RobustScaler (median/IQR)
 *  Threshold: 0.489501f (Youden Index)
 *  Bal.Acc  : 86.99% | AUC: 0.9400
 *
 *  Fitur (11):
 *  [0] bpm_ecg    [1] mean_rr_ecg  [2] sdnn_ecg   [3] rmssd_ecg
 *  [4] bpm_ppg    [5] mean_pp_ppg  [6] sdnn_ppg   [7] rmssd_ppg
 *  [8] bpm_diff   [9] ptt_proxy   [10] sdnn_ratio
 * =====================================================================
 */

#define N_FEATURES          11
#define DECISION_THRESHOLD  0.489501f

// Nama fitur (untuk debugging Serial)
const char* FEATURE_NAMES[11] = {
    "bpm_ecg", "mean_rr_ecg", "sdnn_ecg", "rmssd_ecg",
    "bpm_ppg", "mean_pp_ppg", "sdnn_ppg", "rmssd_ppg",
    "bpm_diff", "ptt_proxy",  "sdnn_ratio"
};

// RobustScaler center (median) — 11 fitur
const float SCALER_CENTER[11] = {74.25000000f, 808.08080808f, 41.43350400f, 49.15960401f, 74.26394601f, 807.92905873f, 41.52455148f, 49.36998642f, 0.30513730f, 0.02705667f, 0.99982640f};

// RobustScaler scale (IQR) — 11 fitur
const float SCALER_SCALE[11] = {19.63827865f, 206.36141636f, 96.10620061f, 150.72472583f, 19.57020569f, 205.75924129f, 95.91427646f, 150.44381442f, 0.41384979f, 6.80214531f, 0.05996845f};

/**
 * normalizeFeatures11()
 * Normalisasi 11 fitur dengan RobustScaler: feat = (feat - center) / scale
 * @param feat: array double[11] — INPUT RAW → OUTPUT NORMALIZED (in-place)
 */
inline void normalizeFeatures(double* feat) {
    for (int i = 0; i < N_FEATURES; i++) {
        feat[i] = (feat[i] - (double)SCALER_CENTER[i]) / (double)SCALER_SCALE[i];
    }
}
