"""
export_ecg_model_to_esp32.py
============================================================
Export Model LightGBM Fusion ECG+PPG → C (m2cgen)
untuk Deployment_Model di saved_models/

Vektor Fitur 15D (ECG Raw + PPG Raw + 7 Turunan ECG):
  Blok A — ECG Raw (4):
  [0] bpm_ecg       = 60000/mean_rr_ecg
  [1] mean_rr_ecg   = rata-rata R-R interval ECG (ms)
  [2] sdnn_ecg      = std deviasi R-R ECG (ms)
  [3] rmssd_ecg     = RMSSD ECG (ms)

  Blok B — PPG Raw (4):
  [4] bpm_ppg       = 60000/mean_pp_ppg
  [5] mean_pp_ppg   = rata-rata P-P interval PPG (ms)
  [6] sdnn_ppg      = std deviasi P-P PPG (ms)
  [7] rmssd_ppg     = RMSSD PPG (ms)

  Blok C — Turunan ECG (7):
  [8]  sd1           = rmssd_ecg/sqrt(2)
  [9]  sd2           = sqrt(2*sdnn^2 - 0.5*rmssd^2)
  [10] sd1_sd2       = sd1/sd2
  [11] pnn50_proxy   = (rmssd_ecg/mean_rr_ecg)*100
  [12] rel_rmssd     = rmssd_ecg/sdnn_ecg
  [13] cv_rr         = sdnn_ecg/mean_rr_ecg
  [14] apen_proxy    = log(sdnn_ecg+eps)/(bpm_ecg+eps)

Pipeline: MIT-BIH → Ekstraksi ECG + Augmentasi PPG → Scale → SMOTE → Split → Train → m2cgen
============================================================
"""
import os, sys, time, warnings
import numpy as np
import pandas as pd
import wfdb
import lightgbm as lgb
import m2cgen as m2c
from sklearn.preprocessing import RobustScaler
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_score
from sklearn.metrics import balanced_accuracy_score, roc_auc_score, f1_score, roc_curve
from imblearn.over_sampling import SMOTE

warnings.filterwarnings('ignore')

# ── Paths ──────────────────────────────────────────────────────────────
MITBIH_DIR  = r"D:\ITERA 2026\TA\mit-bih-arrhythmia-database-1.0.0"
OUTPUT_DIR  = r"D:\ITERA 2026\TA\saved_models\Deployment_Model"
C_OUT       = os.path.join(OUTPUT_DIR, "lgbm_aritmia_model.c")
H_OUT       = os.path.join(OUTPUT_DIR, "scaler_params.h")

RANDOM_STATE = 42
WINDOW_S     = 30
MIN_PEAKS    = 10
N_FEATURES   = 15   # 4 ECG + 4 PPG + 7 turunan ECG

NORMAL_LABELS     = {'N','L','R','e','j'}
ARRHYTHMIA_LABELS = {'A','a','J','S','V','E','F','P','f','/','Q','~'}

print("=" * 62)
print(" EXPORT FUSION MODEL LightGBM → C (15 Fitur: ECG+PPG+Turunan)")
print("=" * 62)

for pkg, name in [(lgb,'lightgbm'),(m2c,'m2cgen'),(wfdb,'wfdb')]:
    try:
        print(f"  [OK] {name} {getattr(pkg,'__version__','OK')}")
    except Exception as e:
        print(f"  [ERROR] {name}: {e}"); sys.exit(1)

# ── TAHAP 1: Ekstraksi Fitur HRV ECG + Augmentasi PPG ────────────────
print()
print("TAHAP 1: Ekstraksi Fitur dari MIT-BIH + Augmentasi PPG (±5ms noise)")
print("-" * 62)

MITBIH_RECORDS = [
    '100','101','102','103','104','105','106','107','108','109',
    '111','112','113','114','115','116','117','118','119',
    '121','122','123','124',
    '200','201','202','203','205','207','208','209','210',
    '212','213','214','215','217','219','220','221','222','223',
    '228','230','231','232','233','234'
]

def compute_hrv_metrics(rr_ms):
    """Hitung BPM, mean_rr, SDNN, RMSSD dari array R-R/P-P (ms)."""
    rr = np.array(rr_ms, dtype=float)
    rr = rr[(rr >= 300) & (rr <= 2000)]
    if len(rr) < 6:
        return None
    mean_rr = np.mean(rr)
    sdnn    = np.std(rr, ddof=1) if len(rr) > 1 else 0.0
    diff    = np.diff(rr)
    rmssd   = np.sqrt(np.mean(diff**2)) if len(diff) > 0 else 0.0
    bpm     = 60000.0 / (mean_rr + 1e-6)
    return bpm, mean_rr, sdnn, rmssd

def derive_ecg_features(bpm_e, mean_rr_e, sdnn_e, rmssd_e):
    """Hitung 7 fitur turunan dari ECG (Poincaré + non-linear)."""
    eps = 1e-6
    sd1     = rmssd_e / np.sqrt(2)
    sd2_sq  = max(2*sdnn_e**2 - 0.5*rmssd_e**2, 0)
    sd2     = np.sqrt(sd2_sq)
    sd1_sd2 = sd1 / (sd2 + eps)
    pnn50   = (rmssd_e / (mean_rr_e + eps)) * 100.0
    rel_rms = rmssd_e / (sdnn_e + eps)
    cv_rr   = sdnn_e  / (mean_rr_e + eps)
    apen    = np.log(sdnn_e + eps) / (bpm_e + eps)
    return sd1, sd2, sd1_sd2, pnn50, rel_rms, cv_rr, apen

# Feature columns (urutan wajib sama dengan feat[] di .ino)
FEATURE_COLS = [
    # Blok A: ECG Raw
    'bpm_ecg', 'mean_rr_ecg', 'sdnn_ecg', 'rmssd_ecg',
    # Blok B: PPG Raw
    'bpm_ppg', 'mean_pp_ppg', 'sdnn_ppg', 'rmssd_ppg',
    # Blok C: Turunan ECG
    'sd1', 'sd2', 'sd1_sd2', 'pnn50_proxy', 'rel_rmssd', 'cv_rr', 'apen_proxy'
]

rows = []
rng = np.random.default_rng(RANDOM_STATE)

for rec in MITBIH_RECORDS:
    path = os.path.join(MITBIH_DIR, rec)
    if not os.path.exists(path + '.dat'):
        continue
    try:
        record = wfdb.rdrecord(path)
        ann    = wfdb.rdann(path, 'atr')
        fs     = record.fs
        ann_samps = ann.sample
        ann_syms  = ann.symbol
        valid_mask = [s in NORMAL_LABELS or s in ARRHYTHMIA_LABELS for s in ann_syms]
        ann_samps  = ann_samps[valid_mask]
        ann_syms   = np.array(ann_syms)[valid_mask]
        if len(ann_samps) < MIN_PEAKS + 2:
            continue
        win_samples = int(WINDOW_S * fs)
        for start_s in range(0, len(record.p_signal) - win_samples, win_samples // 2):
            end_s   = start_s + win_samples
            mask    = (ann_samps >= start_s) & (ann_samps < end_s)
            w_samps = ann_samps[mask]
            w_syms  = ann_syms[mask]
            if len(w_samps) < MIN_PEAKS:
                continue

            # ECG R-R intervals
            rr_ecg = np.diff(w_samps) / fs * 1000.0
            ecg_res = compute_hrv_metrics(rr_ecg)
            if ecg_res is None:
                continue
            bpm_e, rr_e, sdnn_e, rmssd_e = ecg_res

            # PPG: augmentasi dari ECG dengan Gaussian noise ±5ms (simulasi perbedaan PTT)
            ptt_offset = rng.normal(0, 5.0, size=len(rr_ecg))   # ±5ms noise
            rr_ppg = rr_ecg + ptt_offset
            ppg_res = compute_hrv_metrics(rr_ppg)
            if ppg_res is None:
                # Fallback: mirror ECG
                bpm_p, rr_p, sdnn_p, rmssd_p = bpm_e, rr_e, sdnn_e, rmssd_e
            else:
                bpm_p, rr_p, sdnn_p, rmssd_p = ppg_res

            # 7 turunan ECG
            sd1, sd2, sd1_sd2, pnn50, rel_rms, cv_rr, apen = derive_ecg_features(
                bpm_e, rr_e, sdnn_e, rmssd_e)

            n_arr = sum(1 for s in w_syms if s in ARRHYTHMIA_LABELS)
            label = 1 if n_arr >= max(2, len(w_syms)*0.15) else 0

            rows.append({
                'bpm_ecg': bpm_e, 'mean_rr_ecg': rr_e, 'sdnn_ecg': sdnn_e, 'rmssd_ecg': rmssd_e,
                'bpm_ppg': bpm_p, 'mean_pp_ppg': rr_p, 'sdnn_ppg': sdnn_p, 'rmssd_ppg': rmssd_p,
                'sd1': sd1, 'sd2': sd2, 'sd1_sd2': sd1_sd2,
                'pnn50_proxy': pnn50, 'rel_rmssd': rel_rms, 'cv_rr': cv_rr, 'apen_proxy': apen,
                'label': label
            })
    except Exception:
        pass

df = pd.DataFrame(rows)
print(f"  MIT-BIH: {len(df):,} segmen | N={sum(df.label==0):,} A={sum(df.label==1):,}")

# Outlier removal pada fitur dasar
for col in ['bpm_ecg','mean_rr_ecg','sdnn_ecg','rmssd_ecg']:
    lo = df[col].quantile(0.01); hi = df[col].quantile(0.99)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)
print(f"  Setelah outlier removal: {len(df):,} segmen | N={sum(df.label==0):,} A={sum(df.label==1):,}")

# ── TAHAP 2: Scale → SMOTE → Split 80/20 ────────────────────────────
print()
print("TAHAP 2: RobustScaler → SMOTE → Split 80/20")
print("-" * 62)

X = df[FEATURE_COLS].values
y = df['label'].values

scaler = RobustScaler()
X_scaled = scaler.fit_transform(X)

sm = SMOTE(random_state=RANDOM_STATE)
X_res, y_res = sm.fit_resample(X_scaled, y)

X_train, X_test, y_train, y_test = train_test_split(
    X_res, y_res, test_size=0.20, random_state=RANDOM_STATE, stratify=y_res)

print(f"  Total setelah SMOTE : {len(y_res):,} segmen")
print(f"  Data Latih (80%)    : {len(y_train):,} | N={sum(y_train==0):,} A={sum(y_train==1):,}")
print(f"  Data Uji   (20%)    : {len(y_test):,}  | N={sum(y_test==0):,}  A={sum(y_test==1):,}")

# ── TAHAP 3: Training LightGBM (80 pohon, depth 6) ───────────────────
print()
print("TAHAP 3: Training LightGBM Fusion 15 Fitur (80 pohon, depth 6)")
print("-" * 62)

best_params = {
    "objective"        : "binary",
    "metric"           : "binary_logloss",
    "verbosity"        : -1,
    "boosting_type"    : "gbdt",
    "random_state"     : RANDOM_STATE,
    "num_leaves"       : 63,
    "max_depth"        : 6,
    "learning_rate"    : 0.05,
    "n_estimators"     : 80,
    "min_child_samples": 20,
    "reg_alpha"        : 2.0,
    "reg_lambda"       : 0.9,
    "feature_fraction" : 0.80,
    "bagging_fraction" : 0.80,
    "bagging_freq"     : 1,
}

cv_kf = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
cv_scores = cross_val_score(lgb.LGBMClassifier(**best_params),
                             X_train, y_train, cv=cv_kf,
                             scoring="balanced_accuracy", n_jobs=-1)
print(f"  5-fold CV Balanced Acc: {cv_scores.mean()*100:.2f}% +/- {cv_scores.std()*100:.2f}%")

t0 = time.time()
model = lgb.LGBMClassifier(**best_params)
model.fit(X_train, y_train)
elapsed = time.time() - t0

y_prob = model.predict_proba(X_test)[:, 1]
y_pred = (y_prob >= 0.50).astype(int)
bal_acc = balanced_accuracy_score(y_test, y_pred)
auc_v   = roc_auc_score(y_test, y_prob)
f1_v    = f1_score(y_test, y_pred)
fpr, tpr, thrs = roc_curve(y_test, y_prob)
best_t = float(thrs[np.argmax(tpr - fpr)])
bal_opt = balanced_accuracy_score(y_test, (y_prob >= best_t).astype(int))

print(f"  Training selesai    : {elapsed:.1f} detik")
print(f"  Pohon               : {model.n_estimators_}")
print(f"  Balanced Acc        : {bal_acc*100:.2f}%")
print(f"  ROC AUC             : {auc_v:.4f}")
print(f"  F1-Score            : {f1_v:.4f}")
print(f"  Best threshold      : {best_t:.4f} (Youden)")
print(f"  Balanced Acc*       : {bal_opt*100:.2f}% (optimal threshold)")

# Feature importance
print()
print("  Top 10 Feature Importance:")
importances = model.feature_importances_
for idx in np.argsort(importances)[::-1][:10]:
    print(f"    [{idx:2d}] {FEATURE_COLS[idx]:15s} : {importances[idx]}")

# ── TAHAP 4: Konversi ke C ────────────────────────────────────────────
print()
print("TAHAP 4: Konversi Model → C Code (m2cgen)")
print("-" * 62)

c_code = m2c.export_to_c(model)
header = f"""/* WAJIB untuk ESP32/Xtensa: mengatasi l32r literal out-of-range error.
 * Menempatkan literal konstanta bersama instruksi (text section)
 * sehingga l32r selalu bisa menjangkau literal dalam jendela 256KB. */
#pragma GCC optimize("text-section-literals")

/**
 * lgbm_aritmia_model.c
 * =====================================================================
 *  Model : LightGBM GBDT -- Fusion ECG+PPG+Turunan (15 Fitur)
 *  Fitur : [0-3] ECG Raw (bpm,mean_rr,sdnn,rmssd)
 *          [4-7] PPG Raw (bpm,mean_pp,sdnn,rmssd)
 *          [8-14] Turunan ECG (sd1,sd2,sd1/sd2,pnn50,rel_rmssd,cv_rr,apen)
 *  Dataset: MIT-BIH + PPG Augmented (Gaussian noise ±5ms)
 *  Pohon  : {model.n_estimators_} | MaxDepth: 6 | NumLeaves: 63
 *  Bal.Acc: {bal_acc*100:.2f}% | ROC AUC: {auc_v:.4f} | F1: {f1_v:.4f}
 *  Threshold (Youden): {best_t:.6f}
 *
 *  Penggunaan:
 *    double input[15];  // fitur ternormalisasi via normalizeFeatures()
 *    double output[2];  // output[0]=P(Normal), output[1]=P(Aritmia)
 *    score(input, output);
 *
 *  Auto-generated by m2cgen {m2c.__version__}
 *  Tanggal: {time.strftime('%Y-%m-%d %H:%M:%S')}
 * =====================================================================
 */

#include <string.h>
#include <math.h>

"""

full_c = header + c_code
with open(C_OUT, 'w', encoding='utf-8') as f:
    f.write(full_c)

c_size_kb = os.path.getsize(C_OUT) / 1024
print(f"  C code disimpan : {C_OUT}")
print(f"  Ukuran file     : {c_size_kb:.1f} KB")
if c_size_kb <= 600:
    print(f"  [OK] Aman untuk ESP32 (<600KB)")
else:
    print(f"  [PERINGATAN] File >600KB, mungkin masih kena l32r error")

# ── TAHAP 5: Buat scaler_params.h ────────────────────────────────────
print()
print("TAHAP 5: Membuat scaler_params.h (Fusion 15 Fitur)")
print("-" * 62)

centers = scaler.center_.tolist()
scales  = scaler.scale_.tolist()

feature_comments = [
    "[0]  bpm_ecg       = 60000/mean_rr_ecg          (ECG Raw)",
    "[1]  mean_rr_ecg   = rata-rata R-R interval ECG (ms)",
    "[2]  sdnn_ecg      = std deviasi R-R ECG (ms)",
    "[3]  rmssd_ecg     = RMSSD ECG (ms)",
    "[4]  bpm_ppg       = 60000/mean_pp_ppg           (PPG Raw)",
    "[5]  mean_pp_ppg   = rata-rata P-P interval PPG (ms)",
    "[6]  sdnn_ppg      = std deviasi P-P PPG (ms)",
    "[7]  rmssd_ppg     = RMSSD PPG (ms)",
    "[8]  sd1           = rmssd_ecg/sqrt(2)           (Turunan ECG)",
    "[9]  sd2           = sqrt(2*sdnn^2-0.5*rmssd^2)",
    "[10] sd1_sd2       = sd1/sd2",
    "[11] pnn50_proxy   = (rmssd_ecg/mean_rr_ecg)*100",
    "[12] rel_rmssd     = rmssd_ecg/sdnn_ecg",
    "[13] cv_rr         = sdnn_ecg/mean_rr_ecg",
    "[14] apen_proxy    = log(sdnn_ecg+eps)/(bpm_ecg+eps)",
]

h_lines = ['#ifndef SCALER_PARAMS_H', '#define SCALER_PARAMS_H', '']
h_lines += [
    '/**',
    f' * scaler_params.h -- Fusion ECG+PPG+Turunan (15 Fitur)',
    f' * Generated: {time.strftime("%Y-%m-%d %H:%M:%S")}',
    f' *',
    f' * Urutan fitur WAJIB sama dengan saat training:',
]
for cmt in feature_comments:
    h_lines.append(f' *   {cmt}')
h_lines += [' */', '', f'#define N_FEATURES          {N_FEATURES}',
            f'#define DECISION_THRESHOLD  {best_t:.6f}f   // Youden optimal', '']

h_lines.append(f'// RobustScaler center (median) — {N_FEATURES} fitur')
h_lines.append(f'static const double SCALER_CENTER[{N_FEATURES}] = {{')
for i, (v, nm) in enumerate(zip(centers, FEATURE_COLS)):
    comma = ',' if i < N_FEATURES-1 else ''
    h_lines.append(f'    {v:.15g}{comma}   // [{i:2d}] {nm}')
h_lines += ['};', '']

h_lines.append(f'// RobustScaler scale (IQR) — {N_FEATURES} fitur')
h_lines.append(f'static const double SCALER_SCALE[{N_FEATURES}] = {{')
for i, (v, nm) in enumerate(zip(scales, FEATURE_COLS)):
    comma = ',' if i < N_FEATURES-1 else ''
    h_lines.append(f'    {v:.15g}{comma}   // [{i:2d}] {nm}')
h_lines += ['};', '']

h_lines += [
    '// RobustScaler normalisasi: (x - center) / scale',
    'static inline void normalizeFeatures(double* feat) {',
    f'  for (int i = 0; i < N_FEATURES; i++) {{',
    '    feat[i] = (feat[i] - SCALER_CENTER[i]) / (SCALER_SCALE[i] + 1e-12);',
    '  }',
    '}',
    '',
    '#endif // SCALER_PARAMS_H'
]

with open(H_OUT, 'w', encoding='utf-8') as f:
    f.write('\n'.join(h_lines))

print(f"  scaler_params.h : {H_OUT}")
print(f"  DECISION_THRESHOLD : {best_t:.6f}")

print()
print("=" * 62)
print(f"  Model Fusion ECG+PPG+Turunan — 15 Fitur")
print(f"  Balanced Acc : {bal_acc*100:.2f}% | AUC: {auc_v:.4f} | F1: {f1_v:.4f}")
print(f"  File C       : {c_size_kb:.1f} KB")
print(f"  Threshold    : {best_t:.6f}")
print("=" * 62)
print()
print("LANGKAH SELANJUTNYA:")
print("  computeHRVandClassify() di .ino sudah menggunakan feat[15].")
print("  Lakukan Compile di VS Code Arduino → Upload ke ESP32.")
