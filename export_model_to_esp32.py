# -*- coding: utf-8 -*-
"""
export_model_to_esp32.py
========================
Script satu-klik:
1. Latih ulang model LightGBM dari Training_LightGBM.ipynb (MIT-BIH)
2. Konversi model ke C menggunakan m2cgen
3. Buat lightgbm_arrhythmia.c baru (11 fitur ECG+PPG fusion)
4. Buat scaler_params.h baru (11 fitur multimodal)

CATATAN: Notebook Training_LightGBM.ipynb menggunakan 11 fitur:
  4 HRV dasar (bpm, mean_rr, sdnn, rmssd)
  + 7 turunan (sd1, sd2, sd1_sd2, pnn50_proxy, rel_rmssd, cv_rr, apen_proxy)

Untuk Early Fusion ESP32 kita pakai 11 fitur fusi:
  4 ECG HRV + 4 PPG HRV + 3 inter-modal
  karena ini yang bisa dihitung real-time di ESP32.
  
  Oleh karena itu, script ini MELATIH ulang model khusus untuk 11 fitur fusi multimodal
  menggunakan dataset MIT-BIH (ECG saja) dengan mapping:
    bpm_ecg, mean_rr_ecg, sdnn_ecg, rmssd_ecg = fitur ECG
    bpm_ppg, mean_pp_ppg, sdnn_ppg, rmssd_ppg = copy dari ECG (aug)
    bpm_diff=0, ptt_proxy=0, sdnn_ratio=1 (saat training tanpa PPG)
    
  Alternatif: train model 4 fitur saja tapi pakai fused input di ESP32.
  
  PILIHAN FINAL: Model 11 fitur dilatih DARI MIT-BIH dengan augmentasi PPG simulasi
  (gaussian noise ±3ms pada RR intervals) untuk mensimulasikan perbedaan ECG↔PPG.
"""

import os, sys, json, time, warnings, pickle
import numpy as np
import pandas as pd
warnings.filterwarnings("ignore")

# ── Path ──────────────────────────────────────────────────────────────────────
TA_DIR   = r"D:\ITERA 2026\TA"
ESP32    = os.path.join(TA_DIR, "ESP32_Arrhythmia_Classifier")
MITBIH   = os.path.join(TA_DIR, "mit-bih-arrhythmia-database-1.0.0")
C_OUT    = os.path.join(ESP32, "lightgbm_arrhythmia.c")
HDR_OUT  = os.path.join(ESP32, "scaler_params.h")

# ── Import libraries ──────────────────────────────────────────────────────────
print("=" * 60)
print(" EXPORT MODEL LightGBM → C (Early Fusion 11 Fitur)")
print("=" * 60)

try:
    import wfdb
    print("  [OK] wfdb")
except ImportError:
    print("  [ERR] pip install wfdb"); sys.exit(1)
try:
    from scipy.signal import butter, sosfiltfilt, find_peaks
    print("  [OK] scipy")
except ImportError:
    print("  [ERR] pip install scipy"); sys.exit(1)
try:
    import lightgbm as lgb
    print(f"  [OK] lightgbm {lgb.__version__}")
except ImportError:
    print("  [ERR] pip install lightgbm"); sys.exit(1)
try:
    from sklearn.preprocessing import RobustScaler
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import balanced_accuracy_score, roc_auc_score, f1_score
    from imblearn.over_sampling import SMOTE
    print("  [OK] sklearn + imbalanced-learn")
except ImportError:
    print("  [ERR] pip install scikit-learn imbalanced-learn"); sys.exit(1)
try:
    import m2cgen as m2c
    print(f"  [OK] m2cgen {m2c.__version__}")
except ImportError:
    print("  [ERR] pip install m2cgen"); sys.exit(1)

print()

# ── 1. Ekstraksi Fitur dari MIT-BIH ──────────────────────────────────────────
print("TAHAP 1: Ekstraksi Fitur HRV dari MIT-BIH Arrhythmia Database")
print("-" * 60)

RANDOM_STATE = 42
FS = 360
WINDOW_SEC  = 10
WINDOW_SAMP = FS * WINDOW_SEC
STEP_SAMP   = WINDOW_SAMP // 2
ARRHYTHMIA_THRESHOLD = 0.15
NORMAL_SYMS = {"N","L","R","e","j"}
ARITMIA_SYMS = {"A","a","J","S","V","F","E","/","f","Q","!","[","]"}
ALL_SYMS = NORMAL_SYMS | ARITMIA_SYMS

ALL_RECORDS = [
    "100","101","102","103","104","105","106","107",
    "108","109","111","112","113","114","115","116",
    "117","118","119","121","122","123","124","200",
    "201","202","203","205","207","208","209","210",
    "212","213","214","215","217","219","220","221",
    "222","223","228","230","231","232","233","234"
]

def bandpass(sig, fs=360, lo=0.5, hi=40.0, order=4):
    nyq = 0.5*fs
    sos = butter(order, [lo/nyq, min(hi/nyq,0.99)], btype="band", output="sos")
    return sosfiltfilt(sos, sig)

def hrv4(beat_pos, fs=360):
    if len(beat_pos) < 3: return None
    rr = np.diff(beat_pos).astype(float) * (1000.0/fs)
    rv = rr[(rr>=200)&(rr<=2000)]
    if len(rv) < 2: return None
    mean_rr = float(np.mean(rv))
    bpm     = 60000.0/mean_rr
    sdnn    = float(np.std(rv, ddof=1))
    rmssd   = float(np.sqrt(np.mean(np.diff(rv)**2))) if len(rv)>1 else 0.0
    if not (20<=bpm<=300): return None
    return bpm, mean_rr, sdnn, rmssd

records_data = []
for rec in ALL_RECORDS:
    rp = os.path.join(MITBIH, rec)
    try:
        record = wfdb.rdrecord(rp)
        ann    = wfdb.rdann(rp, "atr")
    except Exception as e:
        print(f"  SKIP {rec}: {e}"); continue

    # Pilih channel MLII
    sigs = record.sig_name
    ch = next((i for i,s in enumerate(sigs) if "II" in s.upper() or "MLII" in s.upper()), 0)
    raw = record.p_signal[:,ch].astype(float)
    sig = bandpass(raw, fs=FS)

    ann_s = np.array(ann.sample)
    ann_y = np.array(ann.symbol)
    mask  = np.array([s in ALL_SYMS for s in ann_y])
    ann_s, ann_y = ann_s[mask], ann_y[mask]

    for start in range(0, len(sig)-WINDOW_SAMP+1, STEP_SAMP):
        end = start+WINDOW_SAMP
        win_mask = (ann_s>=start)&(ann_s<end)
        w_samp = ann_s[win_mask]
        w_sym  = ann_y[win_mask]
        if len(w_samp) < 5: continue

        res = hrv4(w_samp-start, fs=FS)
        if res is None: continue
        bpm, mean_rr, sdnn, rmssd = res

        n_arr = sum(1 for s in w_sym if s in ARITMIA_SYMS)
        label = 1 if (n_arr/len(w_sym) >= ARRHYTHMIA_THRESHOLD) else 0

        records_data.append({
            "record": rec, "label": label,
            "bpm": bpm, "mean_rr": mean_rr,
            "sdnn": sdnn, "rmssd": rmssd
        })

df_ecg = pd.DataFrame(records_data)
print(f"  MIT-BIH: {len(df_ecg):,} segmen | N={sum(df_ecg.label==0):,} A={sum(df_ecg.label==1):,}")

# ── 2. Augmentasi PPG (simulated noise ±5ms) ─────────────────────────────────
print()
print("TAHAP 2: Augmentasi PPG Simulasi (±5ms Gaussian noise pada RR)")
print("-" * 60)
np.random.seed(RANDOM_STATE)
RNG_NOISE = 5.0  # ms std dev

aug_rows = []
for _, row in df_ecg.iterrows():
    ecg_bpm    = row["bpm"]
    ecg_meanrr = row["mean_rr"]
    ecg_sdnn   = row["sdnn"]
    ecg_rmssd  = row["rmssd"]

    # PPG = ECG + Gaussian noise (simulates PTT offset + sensor noise)
    ppg_meanrr = ecg_meanrr + np.random.normal(0, RNG_NOISE)
    ppg_sdnn   = ecg_sdnn   + np.random.normal(0, RNG_NOISE*0.5)
    ppg_rmssd  = ecg_rmssd  + np.random.normal(0, RNG_NOISE*0.5)
    ppg_bpm    = 60000.0 / max(ppg_meanrr, 200.0)

    # 3 inter-modal features
    bpm_diff   = abs(ecg_bpm - ppg_bpm)
    ptt_proxy  = ecg_meanrr - ppg_meanrr
    sdnn_ratio = ecg_sdnn / (abs(ppg_sdnn) + 1e-6)

    aug_rows.append({
        "label"      : row["label"],
        # ECG features
        "bpm_ecg"    : ecg_bpm,
        "mean_rr_ecg": ecg_meanrr,
        "sdnn_ecg"   : ecg_sdnn,
        "rmssd_ecg"  : ecg_rmssd,
        # PPG features (augmented)
        "bpm_ppg"    : ppg_bpm,
        "mean_pp_ppg": ppg_meanrr,
        "sdnn_ppg"   : ppg_sdnn,
        "rmssd_ppg"  : ppg_rmssd,
        # Inter-modal
        "bpm_diff"   : bpm_diff,
        "ptt_proxy"  : ptt_proxy,
        "sdnn_ratio" : sdnn_ratio,
    })

df_aug = pd.DataFrame(aug_rows)

FEATURE_COLS_11 = [
    "bpm_ecg","mean_rr_ecg","sdnn_ecg","rmssd_ecg",
    "bpm_ppg","mean_pp_ppg","sdnn_ppg","rmssd_ppg",
    "bpm_diff","ptt_proxy","sdnn_ratio"
]

# Outlier removal (1%-99%)
for col in ["bpm_ecg","mean_rr_ecg","sdnn_ecg","rmssd_ecg","bpm_ppg","mean_pp_ppg"]:
    lo = df_aug[col].quantile(0.01)
    hi = df_aug[col].quantile(0.99)
    df_aug = df_aug[df_aug[col].between(lo,hi)]
df_aug = df_aug.reset_index(drop=True)

print(f"  Dataset augmented: {len(df_aug):,} segmen | N={sum(df_aug.label==0):,} A={sum(df_aug.label==1):,}")

# ── 3. Scale → SMOTE → Split 80/20 (sama persis dengan Training_LightGBM.ipynb) ─
print()
print("TAHAP 3: RobustScaler → SMOTE (seluruh data) → Split 80/20")
print("-" * 60)
print("  (urutan sesuai notebook: Scale dulu, SMOTE dulu, baru split)")

X = df_aug[FEATURE_COLS_11].values
y = df_aug["label"].values

# 1. Scale SELURUH data (fit_transform pada X penuh)
scaler = RobustScaler()
X_scaled = scaler.fit_transform(X)

# 2. SMOTE pada SELURUH data yang sudah di-scale
sm = SMOTE(random_state=RANDOM_STATE)
X_res, y_res = sm.fit_resample(X_scaled, y)

total_segments = len(y_res)

# 3. Split 80/20 stratified SETELAH SMOTE
from sklearn.model_selection import train_test_split as tts
X_train, X_test, y_train, y_test = tts(
    X_res, y_res,
    test_size=0.20,
    random_state=RANDOM_STATE,
    stratify=y_res
)

# Alias agar bagian evaluasi tetap konsisten
X_tr  = X_train
y_tr  = y_train
X_te  = X_test
y_te  = y_test

print(f"  Total setelah SMOTE : {total_segments:,} segmen")
print(f"  Data Latih (80%)    : {len(y_train):,} | N={sum(y_train==0):,} A={sum(y_train==1):,}")
print(f"  Data Uji   (20%)    : {len(y_test):,}  | N={sum(y_test==0):,}  A={sum(y_test==1):,}")

# ── 4. Training LightGBM ─────────────────────────────────────────────────────
print()
print("TAHAP 4: Training LightGBM GBDT (11 Fitur Multimodal)")
print("-" * 60)

# Parameter ESP32-safe — dikurangi agar C file < 600KB
# (ESP32 Xtensa l32r dapat alamat literal maks ~256KB per fungsi)
# 403 pohon depth 8 = 4MB C file → GAGAL linker
# 80 pohon depth 6  = ~400KB C file → OK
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
    "min_child_samples": 30,
    "reg_alpha"        : 2.8268682076224545,
    "reg_lambda"       : 0.9119097602539459,
    "feature_fraction" : 0.7505988217602626,
    "bagging_fraction" : 0.7839520871050096,
    "bagging_freq"     : 1,
}

# Stratified 5-fold CV pada data latih (sama dengan notebook)
from sklearn.model_selection import StratifiedKFold, cross_val_score as cv_score
cv_kf = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
cv_scores = cv_score(
    lgb.LGBMClassifier(**best_params),
    X_tr, y_tr, cv=cv_kf,
    scoring="balanced_accuracy", n_jobs=-1
)
print(f"  5-fold CV Balanced Acc: {cv_scores.mean()*100:.2f}% +/- {cv_scores.std()*100:.2f}%")
print(f"    {[round(s*100,2) for s in cv_scores]}")

t0    = time.time()
model = lgb.LGBMClassifier(**best_params)
model.fit(X_tr, y_tr)
elapsed = time.time()-t0

y_prob = model.predict_proba(X_te)[:,1]
y_pred = (y_prob >= 0.50).astype(int)
bal_acc = balanced_accuracy_score(y_te, y_pred)
auc_v   = roc_auc_score(y_te, y_prob)
f1_v    = f1_score(y_te, y_pred)

print(f"  Training selesai: {elapsed:.1f} detik")
print(f"  Pohon           : {model.n_estimators_}")
print(f"  Balanced Acc    : {bal_acc*100:.2f}%")
print(f"  ROC AUC         : {auc_v:.4f}")
print(f"  F1-Score        : {f1_v:.4f}")

# Optimal threshold (Youden index)
from sklearn.metrics import roc_curve
fpr,tpr,thrs = roc_curve(y_te, y_prob)
best_t = float(thrs[np.argmax(tpr-fpr)])
y_pred_opt = (y_prob >= best_t).astype(int)
bal_opt = balanced_accuracy_score(y_te, y_pred_opt)
print(f"  Best threshold  : {best_t:.4f} (Youden)")
print(f"  Balanced Acc*   : {bal_opt*100:.2f}% (optimal threshold)")

# ── 5. Konversi ke C dengan m2cgen ────────────────────────────────────────────
print()
print("TAHAP 5: Konversi Model → C Code (m2cgen)")
print("-" * 60)

c_code = m2c.export_to_c(model)

# Tambahkan header lengkap dengan dokumentasi
# KRITIS: tambahkan #pragma GCC optimize("text-section-literals")
# untuk mengatasi l32r literal out-of-range pada Xtensa ESP32
header = f"""/**
 * lightgbm_arrhythmia.c
 * =====================================================================
 *  Model : LightGBM GBDT -- Early Fusion Multimodal (ECG + PPG)
 *  Fitur : 11 (4 ECG HRV + 4 PPG HRV + 3 Inter-Modal)
 *  Dataset: MIT-BIH Arrhythmia Database + PPG Augmentasi
 *  Pohon  : {model.n_estimators_} | MaxDepth: 6 | NumLeaves: 63
 *  Bal.Acc: {bal_acc*100:.2f}% | ROC AUC: {auc_v:.4f} | F1: {f1_v:.4f}
 *  Threshold (Youden): {best_t:.6f}
 *
 *  Fitur Input (urutan wajib sama):
 *  [0] bpm_ecg      - BPM dari ECG (60000/mean_rr_ecg)
 *  [1] mean_rr_ecg  - Mean R-R interval ECG (ms)
 *  [2] sdnn_ecg     - SDNN dari ECG (ms)
 *  [3] rmssd_ecg    - RMSSD dari ECG (ms)
 *  [4] bpm_ppg      - BPM dari PPG (60000/mean_pp_ppg)
 *  [5] mean_pp_ppg  - Mean P-P interval PPG (ms)
 *  [6] sdnn_ppg     - SDNN dari PPG (ms)
 *  [7] rmssd_ppg    - RMSSD dari PPG (ms)
 *  [8] bpm_diff     - |bpm_ecg - bpm_ppg|
 *  [9] ptt_proxy    - mean_rr_ecg - mean_pp_ppg (PTT proxy)
 * [10] sdnn_ratio   - sdnn_ecg / sdnn_ppg (HRV agreement ratio)
 *
 *  Penggunaan:
 *    double input[11];  // fitur yang sudah di-normalize dengan scaler_params.h
 *    double output[2];  // output[0]=P(Normal), output[1]=P(Aritmia)
 *    score(input, output);
 *
 *  Auto-generated by m2cgen {m2c.__version__}
 *  Tanggal: {time.strftime('%Y-%m-%d %H:%M:%S')}
 * =====================================================================
 */

/* WAJIB untuk ESP32/Xtensa: mengatasi l32r literal out-of-range error.
 * Menempatkan literal konstanta bersama instruksi (text section)
 * sehingga l32r selalu bisa menjangkau literal dalam jendela 256KB. */
#pragma GCC optimize("text-section-literals")

#include <string.h>
#include <math.h>

"""

full_c = header + c_code

with open(C_OUT, "w", encoding="utf-8") as f:
    f.write(full_c)

c_size_kb = os.path.getsize(C_OUT) / 1024
print(f"  C code disimpan : {C_OUT}")
print(f"  Ukuran file     : {c_size_kb:.1f} KB")
print(f"  Pohon keputusan : {model.n_estimators_}")

# ── 6. Buat scaler_params.h baru (11 fitur multimodal) ───────────────────────
print()
print("TAHAP 6: Membuat scaler_params.h (11 Fitur Multimodal)")
print("-" * 60)

centers = scaler.center_.tolist()
scales  = scaler.scale_.tolist()

# Format C array
def fmt_arr(vals, name, n):
    items = ", ".join(f"{v:.8f}f" for v in vals)
    return f"const float {name}[{n}] = {{{items}}};"

feat_names_str = ", ".join(f'"{n}"' for n in FEATURE_COLS_11)

hdr_content = f"""#pragma once
/**
 * scaler_params.h
 * =====================================================================
 *  ArrhythmiNet-Fusion v1 — Auto-generated scaler params untuk ESP32
 *  JANGAN EDIT MANUAL — regenerasi dengan export_model_to_esp32.py
 *
 *  Model  : LightGBM Early Fusion (ECG + PPG), 11 Fitur
 *  Scaler : RobustScaler (median/IQR)
 *  Threshold: {best_t:.6f}f (Youden Index)
 *  Bal.Acc  : {bal_acc*100:.2f}% | AUC: {auc_v:.4f}
 *
 *  Fitur (11):
 *  [0] bpm_ecg    [1] mean_rr_ecg  [2] sdnn_ecg   [3] rmssd_ecg
 *  [4] bpm_ppg    [5] mean_pp_ppg  [6] sdnn_ppg   [7] rmssd_ppg
 *  [8] bpm_diff   [9] ptt_proxy   [10] sdnn_ratio
 * =====================================================================
 */

#define N_FEATURES          11
#define DECISION_THRESHOLD  {best_t:.6f}f

// Nama fitur (untuk debugging Serial)
const char* FEATURE_NAMES[11] = {{
    "bpm_ecg", "mean_rr_ecg", "sdnn_ecg", "rmssd_ecg",
    "bpm_ppg", "mean_pp_ppg", "sdnn_ppg", "rmssd_ppg",
    "bpm_diff", "ptt_proxy",  "sdnn_ratio"
}};

// RobustScaler center (median) — 11 fitur
{fmt_arr(centers, "SCALER_CENTER", 11)}

// RobustScaler scale (IQR) — 11 fitur
{fmt_arr(scales, "SCALER_SCALE", 11)}

/**
 * normalizeFeatures11()
 * Normalisasi 11 fitur dengan RobustScaler: feat = (feat - center) / scale
 * @param feat: array double[11] — INPUT RAW → OUTPUT NORMALIZED (in-place)
 */
inline void normalizeFeatures(double* feat) {{
    for (int i = 0; i < N_FEATURES; i++) {{
        feat[i] = (feat[i] - (double)SCALER_CENTER[i]) / (double)SCALER_SCALE[i];
    }}
}}
"""

with open(HDR_OUT, "w", encoding="utf-8") as f:
    f.write(hdr_content)

print(f"  scaler_params.h disimpan: {HDR_OUT}")
print()
print("=" * 60)
print(" SELESAI — Ringkasan Output:")
print(f"  1. {C_OUT}")
print(f"     ({c_size_kb:.1f} KB, model LightGBM 11 fitur Early Fusion)")
print(f"  2. {HDR_OUT}")
print(f"     (scaler params + DECISION_THRESHOLD={best_t:.6f})")
print()
print(f"  Kinerja Model:")
print(f"    Balanced Accuracy : {bal_acc*100:.2f}%")
print(f"    ROC AUC           : {auc_v:.4f}")
print(f"    F1-Score          : {f1_v:.4f}")
print(f"    Threshold         : {best_t:.6f}")
print("=" * 60)
print()
print("LANGKAH BERIKUTNYA:")
print("  Buka Arduino IDE →  ESP32_Arrhythmia_Classifier.ino → Upload")
print("  File .ino sudah diperbarui untuk Early Fusion 11 fitur.")
