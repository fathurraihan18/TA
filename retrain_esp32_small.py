"""
retrain_esp32_small.py
======================
Retrain LightGBM untuk deployment ESP32 dengan parameter kecil.
Alur mengikuti Training_LightGBM.ipynb:
  1. Load & cleaning outlier
    2. Feature engineering (4 ECG + 4 PPG + 7 turunan HRV = 15 fitur)
    3. RobustScaler + SMOTE sebelum Stratified 5-Fold
    4. Satu Stratified 5-Fold CV pada data resampled
    5. Train model final pada seluruh data resampled + evaluasi lengkap
    6. Export C + scaler_params.h untuk ESP32

Constraint Xtensa LX6 / ESP32:
  - Satu fungsi C tidak boleh > ~256KB kode mesin
  - l32r hanya menjangkau literal dalam +/-256KB dari PC
  - m2cgen menghasilkan satu score() function monolitik
    - Solusi: n_estimators=80, num_leaves=16, max_depth=4 -> C diperkirakan ~145KB
"""

# ══════════════════════════════════════════════════════════════════════
# IMPORT
# ══════════════════════════════════════════════════════════════════════
import os, sys, time
import numpy as np
import pandas as pd
import lightgbm as lgb
import m2cgen as m2c
import joblib

from datetime import datetime
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import RobustScaler
from sklearn.metrics import (accuracy_score, recall_score, precision_score,
                             f1_score, confusion_matrix, roc_curve, auc,
                             balanced_accuracy_score, average_precision_score,
                             classification_report)
from imblearn.over_sampling import SMOTE

# ══════════════════════════════════════════════════════════════════════
# KONFIGURASI
# ══════════════════════════════════════════════════════════════════════
BASE_DIR     = r"D:\ITERA 2026\TA"
CSV_CACHE    = os.path.join(BASE_DIR, "output_preprocessing",
                            "multimodal_mitbih_features.csv")
OUT_MODEL    = os.path.join(BASE_DIR, "saved_models", "Deployment_Model")
RANDOM_STATE = 21

# Threshold keputusan default (akan dioptimasi via Youden J)
BEST_THRESHOLD = 0.50

# Parameter model — dibatasi kecil agar C file < 200KB (aman Xtensa L32R)
# n_estimators x num_leaves x ~30 baris C/leaf ≈ 80 x 16 x 30 = 3,840 baris -> OK
MODEL_PARAMS = {
    'objective'        : 'binary',
    'metric'           : 'binary_logloss',
    'verbosity'        : -1,
    'boosting_type'    : 'gbdt',
    'random_state'     : RANDOM_STATE,
    # ── Batas ukuran (kritis ESP32) ──────────────────────────────────
    'n_estimators'     : 80,     # (lama: 60; tetap di bawah batas ESP32)
    'num_leaves'       : 16,     # (lama: 180) leaf per tree
    'max_depth'        : 4,      # (lama:   8) kedalaman maksimal
    # ── Regularisasi ──────────────────────────────────────────────────
    'learning_rate'    : 0.10,
    'min_child_samples': 20,
    'reg_alpha'        : 1.5,
    'reg_lambda'       : 3.0,
    'feature_fraction' : 0.9,
    'bagging_fraction' : 0.85,
    'bagging_freq'     : 1,
}

# ══════════════════════════════════════════════════════════════════════
# STEP 1 — Load Dataset
# ══════════════════════════════════════════════════════════════════════
print("=" * 65)
print("  RETRAIN LightGBM — ESP32 Compatible (Small Model)")
print(f"  Mengikuti alur Training_LightGBM.ipynb")
print("=" * 65)

if not os.path.exists(CSV_CACHE):
    print(f"[ERROR] File tidak ditemukan: {CSV_CACHE}")
    sys.exit(1)

df_raw = pd.read_csv(CSV_CACHE)
print(f"\n[STEP 1] Dataset dimuat : {len(df_raw):,} baris | "
      f"Normal={( df_raw['label']==0).sum():,} | "
      f"Aritmia={(df_raw['label']==1).sum():,}")

# ══════════════════════════════════════════════════════════════════════
# STEP 2 — Outlier Removal Tahap 1 (fitur ECG dasar)
# ══════════════════════════════════════════════════════════════════════
df = df_raw.copy()
n_before = len(df)
for col in ['bpm_ecg', 'mean_rr_ecg', 'sdnn_ecg', 'rmssd_ecg']:
    lo = df[col].quantile(0.005)
    hi = df[col].quantile(0.995)
    df = df[(df[col] >= lo) & (df[col] <= hi)]
df = df.dropna().reset_index(drop=True)

print(f"\n[STEP 2] Outlier removal (0.5–99.5 persen): "
      f"{n_before:,} -> {len(df):,} (hapus {n_before-len(df):,})")

# ══════════════════════════════════════════════════════════════════════
# STEP 3 — Feature Engineering (11 fitur HRV dari ECG + 4 fitur PPG = 15)
# ══════════════════════════════════════════════════════════════════════
df['sd1']         = df['rmssd_ecg'] / np.sqrt(2)
sd2_sq            = 2 * df['sdnn_ecg']**2 - 0.5 * df['rmssd_ecg']**2
df['sd2']         = np.sqrt(sd2_sq.clip(lower=0.01))
df['sd1_sd2']     = df['sd1'] / (df['sd2'] + 1e-6)
df['pnn50_proxy'] = (df['rmssd_ecg'] / (df['mean_rr_ecg'] + 1e-6)) * 100
df['rel_rmssd']   = df['rmssd_ecg'] / (df['sdnn_ecg'] + 1e-6)
df['cv_rr']       = df['sdnn_ecg'] / (df['mean_rr_ecg'] + 1e-6)
df['apen_proxy']  = np.log(df['sdnn_ecg'] + 1e-6) / (df['bpm_ecg'] + 1e-6)

FEATURE_COLS = [
    # 4 Fitur ECG Dasar
    'bpm_ecg', 'mean_rr_ecg', 'sdnn_ecg', 'rmssd_ecg',
    # 4 Fitur PPG
    'bpm_ppg', 'mean_pp_ppg', 'sdnn_ppg', 'rmssd_ppg',
    # 7 Fitur Turunan HRV (Poincare + non-linear)
    'sd1', 'sd2', 'sd1_sd2', 'pnn50_proxy', 'rel_rmssd', 'cv_rr', 'apen_proxy'
]
N_FEATURES = len(FEATURE_COLS)   # = 15

X = df[FEATURE_COLS].values
y = df['label'].values

print(f"\n[STEP 3] Feature engineering selesai : {N_FEATURES} fitur")
print(f"         Distribusi label : Normal={( y==0).sum():,} | Aritmia={(y==1).sum():,}")

# ══════════════════════════════════════════════════════════════════════
# STEP 4 — Preprocessing mengikuti train_lightgbm_multimodal_fusion.py
#          RobustScaler dan SMOTE dilakukan sebelum Stratified 5-Fold.
# ══════════════════════════════════════════════════════════════════════
print("\n[STEP 4] RobustScaler + SMOTE sebelum Stratified 5-Fold ...")

scaler = RobustScaler()
X_scaled = scaler.fit_transform(X)
smote = SMOTE(random_state=RANDOM_STATE)
X_res, y_res = smote.fit_resample(X_scaled, y)

print(
    f"         Setelah SMOTE: {len(y_res):,} sampel | "
    f"Normal={(y_res == 0).sum():,} | Aritmia={(y_res == 1).sum():,}"
)

cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
y_oof = np.zeros(len(y_res), dtype=float)
fold_aucs = []

for fold_no, (train_idx, valid_idx) in enumerate(cv.split(X_res, y_res), start=1):
    fold_model = lgb.LGBMClassifier(
        **MODEL_PARAMS, scale_pos_weight=1.0
    )
    fold_model.fit(X_res[train_idx], y_res[train_idx])
    y_oof[valid_idx] = fold_model.predict_proba(X_res[valid_idx])[:, 1]
    fold_fpr, fold_tpr, _ = roc_curve(y_res[valid_idx], y_oof[valid_idx])
    fold_aucs.append(auc(fold_fpr, fold_tpr))
    print(
        f"         Fold {fold_no}/5: train={len(train_idx):,} "
        f"validasi={len(valid_idx):,} "
        f"ROC-AUC={fold_aucs[-1]:.4f}"
    )

print(
    f"         Rata-rata 5-Fold ROC-AUC: {np.mean(fold_aucs):.4f} +/- "
    f"{np.std(fold_aucs):.4f}"
)

# ══════════════════════════════════════════════════════════════════════
# STEP 5 — Evaluasi OOF dan optimasi threshold
# ══════════════════════════════════════════════════════════════════════
print("\n[STEP 5] Evaluasi out-of-fold (seluruh data, tanpa overlap) ...")

y_prob = y_oof
fpr_t, tpr_t, thr_t = roc_curve(y_res, y_prob)
roc_val = auc(fpr_t, tpr_t)

# Threshold mengikuti pipeline multimodal: Youden J maksimum.
youden_j = tpr_t - fpr_t
BEST_THRESHOLD = float(thr_t[np.argmax(youden_j)])

print(f"\n         Tabel Threshold vs Sensitivity vs Specificity:")
print(f"         {'Threshold':>10} {'Sensitivity':>13} {'Specificity':>13} {'GeomMean':>10}")
print("         " + "-" * 50)
for thr_val in np.arange(0.30, 0.75, 0.05):
    yp = (y_prob >= thr_val).astype(int)
    if yp.sum() == 0 or (1 - yp).sum() == 0:
        continue
    s    = recall_score(y_res, yp, zero_division=0)
    tn_, fp_, fn_, tp_ = confusion_matrix(y_res, yp).ravel()
    sp   = tn_ / (tn_ + fp_ + 1e-9)
    gm   = np.sqrt(s * sp)
    flag = " <-- Dipilih" if abs(thr_val - BEST_THRESHOLD) < 0.03 else ""
    print(f"           {thr_val:.2f}       {s*100:>8.2f}%     {sp*100:>8.2f}%    {gm:.4f}{flag}")
print("         " + "-" * 50)
print(f"         Threshold deployment (Youden J) : {BEST_THRESHOLD:.6f}")

# Hitung semua metrik
y_pred = (y_prob >= BEST_THRESHOLD).astype(int)

acc      = accuracy_score(y_res, y_pred)
sens     = recall_score(y_res, y_pred)
prec     = precision_score(y_res, y_pred)
f1       = f1_score(y_res, y_pred)
bal_acc  = balanced_accuracy_score(y_res, y_pred)
ap_score = average_precision_score(y_res, y_prob)
tn, fp, fn, tp = confusion_matrix(y_res, y_pred).ravel()
spec     = tn / (tn + fp)

print(f"\n{'='*65}")
print(f"  EVALUASI MODEL ESP32-SMALL (OOF — {len(y_res):,} SEGMEN RESAMPLED)")
print(f"{'='*65}")
print(
    f"  Threshold Keputusan       : {BEST_THRESHOLD:.6f} (Youden J)"
)
print(f"  Akurasi (Accuracy)        : {acc*100:.3f}%")
print(f"  Sensitivitas (Sensitivity): {sens*100:.3f}%  — Deteksi Aritmia")
print(f"  Spesifisitas (Specificity): {spec*100:.3f}%  — Deteksi Normal")
print(f"  Presisi (Precision)       : {prec*100:.3f}%")
print(f"  F1-Score                  : {f1*100:.3f}%")
print(f"  Balanced Accuracy         : {bal_acc*100:.3f}%")
print(f"  ROC-AUC                   : {roc_val:.4f}")
print(f"  PR-AUC (Avg Precision)    : {ap_score:.4f}")
print(f"  TP={tp} FP={fp} FN={fn} TN={tn}")
print(f"{'='*65}")
print("\nClassification Report:")
print(classification_report(y_res, y_pred, target_names=["Normal", "Aritmia"]))

# ══════════════════════════════════════════════════════════════════════
# STEP 6 — Fit final deployment model pada seluruh data asli
#          Artefak ini memakai scaler dan SMOTE global yang sama.
# ══════════════════════════════════════════════════════════════════════
print("\n[STEP 6] Training model final untuk deployment ...")
t0 = time.time()
scaler = RobustScaler()
X_scaled = scaler.fit_transform(X)
clf = lgb.LGBMClassifier(**MODEL_PARAMS, scale_pos_weight=1.0)
clf.fit(X_res, y_res)
print(
    f"         Selesai dalam {time.time() - t0:.1f} detik | "
    f"sampel setelah SMOTE: {len(y_res):,} | "
    f"pohon: {clf.n_estimators_} | fitur: {clf.n_features_in_}"
)

# ══════════════════════════════════════════════════════════════════════
# STEP 7 — Ringkasan Pipeline
# ══════════════════════════════════════════════════════════════════════
print(f"\n{'='*65}")
print(f"  RINGKASAN PIPELINE DETEKSI ARITMIA — ESP32 Small Model")
print(f"{'='*65}")
print(f"  Dataset      : multimodal_mitbih_features.csv")
print(f"  Total segmen : {len(df):,} (setelah outlier removal)")
print(f"  Jumlah fitur : {N_FEATURES} (4 ECG + 4 PPG + 7 HRV turunan)")
print(f"  Scaler       : RobustScaler")
print(f"  Balancing    : SMOTE sebelum Stratified 5-Fold")
print(f"  Split        : satu Stratified 5-Fold CV (OOF)")
print(f"  Validasi     : Out-of-fold pada data resampled")
print(f"  Algoritma    : LightGBM GBDT")
print(f"  n_estimators : {MODEL_PARAMS['n_estimators']}")
print(f"  num_leaves   : {MODEL_PARAMS['num_leaves']}")
print(f"  max_depth    : {MODEL_PARAMS['max_depth']}")
print(f"  Threshold    : {BEST_THRESHOLD:.6f}")
print(f"  Akurasi      : {acc*100:.3f}%")
print(f"  Sensitivitas : {sens*100:.3f}%")
print(f"  Spesifisitas : {spec*100:.3f}%")
print(f"  ROC-AUC      : {roc_val:.4f}")
print(f"{'='*65}")

# ══════════════════════════════════════════════════════════════════════
# STEP 8 — Export C + scaler_params.h untuk ESP32
# ══════════════════════════════════════════════════════════════════════
print("\n[STEP 8] Export model ke C (m2cgen) ...")
code_c = m2c.export_to_c(clf)

c_model_path = os.path.join(OUT_MODEL, "lgbm_aritmia_model.c")
with open(c_model_path, "w", encoding="utf-8") as f:
    f.write("// Model LightGBM ESP32-Compatible (ECG+PPG Fusion, 15 Fitur)\n")
    f.write("// Generated by m2cgen — Small model for Xtensa LX6 ESP32\n")
    f.write(f"// Params: n_est={MODEL_PARAMS['n_estimators']}, "
            f"leaves={MODEL_PARAMS['num_leaves']}, depth={MODEL_PARAMS['max_depth']}\n")
    f.write(f"// Accuracy={acc*100:.2f}%, Sensitivity={sens*100:.2f}%, "
            f"Specificity={spec*100:.2f}%, AUC={roc_val:.4f}\n")
    f.write(code_c)

c_size_kb = os.path.getsize(c_model_path) / 1024
c_lines   = code_c.count('\n')
status    = "AMAN" if c_size_kb < 200 else ("PERINGATAN" if c_size_kb < 400 else "TERLALU BESAR")

print(f"         C file  : {c_model_path}")
print(f"         Ukuran  : {c_size_kb:.1f} KB ({c_lines:,} baris)")
print(f"         Status  : {status} (batas Xtensa L32R ~256KB/fungsi)")

# scaler_params.h
scaler_h_path = os.path.join(OUT_MODEL, "scaler_params.h")
center_str    = ", ".join([f"{v:.12f}" for v in scaler.center_])
scale_str     = ", ".join([f"{v:.12f}" for v in scaler.scale_])

header = f"""#ifndef SCALER_PARAMS_H
#define SCALER_PARAMS_H

/**
 * scaler_params.h — Fusion ECG+PPG Multimodal (15 Fitur)
 * Generated  : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
 * Model      : LightGBM ESP32-Small (GBDT)
 * Params     : n_est={MODEL_PARAMS['n_estimators']}, leaves={MODEL_PARAMS['num_leaves']}, depth={MODEL_PARAMS['max_depth']}
 * Pipeline   : RobustScaler -> SMOTE -> Stratified 5-Fold OOF
 * Accuracy   : {acc*100:.2f}%
 * Sensitivity: {sens*100:.2f}%  (Deteksi Aritmia)
 * Specificity: {spec*100:.2f}%  (Deteksi Normal)
 * ROC-AUC    : {roc_val:.4f}
 * Balanced Acc:{bal_acc*100:.2f}%
 *
 * Urutan 15 Fitur WAJIB SAMA dengan perhitungan di ESP32:
 *   [0]  bpm_ecg       [1]  mean_rr_ecg  [2]  sdnn_ecg    [3]  rmssd_ecg
 *   [4]  bpm_ppg       [5]  mean_pp_ppg  [6]  sdnn_ppg    [7]  rmssd_ppg
 *   [8]  sd1           [9]  sd2          [10] sd1_sd2     [11] pnn50_proxy
 *   [12] rel_rmssd     [13] cv_rr        [14] apen_proxy
 */

#define N_FEATURES         15
#define DECISION_THRESHOLD {BEST_THRESHOLD:.6f}f   // F1 optimal dengan sensitivitas minimum

// RobustScaler Center (Median) — 15 Fitur
static const double SCALER_CENTER[15] = {{
    {center_str}
}};

// RobustScaler Scale (IQR) — 15 Fitur
static const double SCALER_SCALE[15] = {{
    {scale_str}
}};

#endif // SCALER_PARAMS_H
"""

with open(scaler_h_path, "w", encoding="utf-8") as f:
    f.write(header)

print(f"         scaler_params.h : {scaler_h_path}")

# Simpan joblib
joblib_path = os.path.join(OUT_MODEL, "lgbm_aritmia_model.joblib")
joblib.dump(clf, joblib_path)
print(f"         Model joblib    : {joblib_path}")

print(f"\n{'='*65}")
print(f"  SELESAI — Silakan compile dan upload ke ESP32")
print(f"{'='*65}")
