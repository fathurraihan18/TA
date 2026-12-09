"""
improve_precision_v2.py -- Eksperimen peningkatan Presisi & F1-Score model LightGBM
====================================================================================
Latar belakang:
  Evaluasi resmi (Training_LightGBM.ipynb, Bagian 9) menghasilkan 4/6 metrik lulus
  target Bab III:
      Akurasi 87.41% (LULUS), Sensitivitas 89.35% (LULUS), Spesifisitas 86.68% (LULUS),
      AUC-ROC 0.9274 (LULUS), Presisi 71.76% (BELUM, target >=80%),
      F1-Score 0.7959 (BELUM, target >=0.82)
  Bahkan setelah smoothing temporal (window=11): Presisi 72.88%, F1 80.53% -- tetap 4/6.

  Temuan pendukung dari pengujian hardware (MITBIH_HW_Replay_Test, segmen REC208_NORMAL):
  model false-positive pada window yang MAYORITAS normal tapi berisi 1-2 beat ektopik
  (V/F) minoritas -- konsisten dgn precision rendah (banyak false positive).

Skrip ini TIDAK mengubah file resmi (Training_LightGBM.ipynb / scaler_params.h /
lgbm_aritmia_model.c yang dipakai firmware). Ini adalah eksperimen terpisah, aman
dijalankan berkali-kali, memakai cache fitur yang SUDAH ADA (tidak perlu re-ekstraksi
dari sinyal mentah MIT-BIH, jadi cepat -- hitungan detik, bukan menit).

Metodologi validasi TETAP SAMA PERSIS dengan notebook resmi (supaya hasil bisa
dibandingkan apple-to-apple, bukan cherry-picking):
  - StratifiedGroupKFold 5-fold, groups=record (inter-patient, no leakage)
  - RobustScaler fit HANYA di training fold
  - SMOTEENN + scale_pos_weight (metode yang sudah terbukti terbaik dari 5 kandidat)
  - Threshold dicari via grid search Max-F1 pada OOF predictions (sama seperti asli)

Cara pakai (jalankan di lingkungan yang SAMA dengan Training_LightGBM.ipynb, karena
butuh lightgbm + imbalanced-learn):
    python improve_precision_v2.py

Output: tabel perbandingan BASELINE (hyperparameter asli) vs beberapa KANDIDAT
hyperparameter baru, semua diuji dgn metodologi identik. Kalau ada kandidat yang
mencapai 6/6, skrip akan mencetak instruksi cara re-export ke scaler_params.h /
lgbm_aritmia_model.c (TIDAK dilakukan otomatis -- perlu review manual dulu).
"""
import os
import numpy as np
import pandas as pd
import lightgbm as lgb
from imblearn.combine import SMOTEENN
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import RobustScaler
from sklearn.metrics import (
    confusion_matrix, roc_curve, auc, accuracy_score, recall_score,
    precision_score, f1_score, balanced_accuracy_score
)

# ---------------------------------------------------------------------------
# 1) Muat cache fitur yang SUDAH ADA (hasil ekstraksi 48 rekaman, tidak diubah)
# ---------------------------------------------------------------------------
CACHE = r"D:\ITERA 2026\TA\output_preprocessing\ecg_hrv_morph_v2_features.csv"
RANDOM_STATE = 21

if not os.path.exists(CACHE):
    raise FileNotFoundError(
        f"Cache fitur tidak ditemukan di {CACHE}. Jalankan dulu Training_LightGBM.ipynb "
        "sel 1-9 (ekstraksi fitur) agar cache ini ter-generate, baru jalankan skrip ini."
    )

df_raw = pd.read_csv(CACHE)
print(f"Cache dimuat: {len(df_raw):,} baris dari {df_raw['record'].nunique()} rekaman")

# ---------------------------------------------------------------------------
# 2) Reproduksi PERSIS langkah pembersihan outlier & fitur turunan (Bagian 5)
# ---------------------------------------------------------------------------
df = df_raw.copy()
for col in ["bpm", "mean_rr", "sdnn", "rmssd", "r_amp_mean", "qrs_width_mean", "st_level_mean"]:
    lo, hi = df[col].quantile(0.005), df[col].quantile(0.995)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)

df["sd1"] = df["rmssd"] / np.sqrt(2)
sd2_sq = 2 * df["sdnn"] ** 2 - 0.5 * df["rmssd"] ** 2
df["sd2"] = np.sqrt(sd2_sq.clip(lower=0.01))
df["sd1_sd2"] = df["sd1"] / (df["sd2"] + 1e-6)
df["rel_rmssd"] = df["rmssd"] / (df["sdnn"] + 1e-6)
df["cv_rr"] = df["sdnn"] / (df["mean_rr"] + 1e-6)

FEATURE_COLS = ["bpm", "mean_rr", "sdnn", "rmssd", "sd1", "sd2", "sd1_sd2", "pnn50",
                 "rel_rmssd", "cv_rr", "r_amp_mean", "r_amp_std", "qrs_width_mean",
                 "qrs_width_std", "st_level_mean", "st_level_std"]

X = df[FEATURE_COLS].values
y = df["label"].values
groups = df["record"].values
print(f"N = {len(y):,} segmen dari {len(np.unique(groups))} pasien unik | "
      f"Normal={np.sum(y==0):,} ({np.mean(y==0)*100:.1f}%) Aritmia={np.sum(y==1):,} ({np.mean(y==1)*100:.1f}%)")

# ---------------------------------------------------------------------------
# 3) Fungsi evaluasi -- metodologi identik dengan notebook resmi
# ---------------------------------------------------------------------------
def run_cv_and_eval(params, label):
    skf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    oof_preds = np.zeros(len(y))
    fold_aucs = []

    for tr, te in skf.split(X, y, groups):
        scaler_fold = RobustScaler()
        X_tr = scaler_fold.fit_transform(X[tr])
        X_te = scaler_fold.transform(X[te])

        sme_fold = SMOTEENN(random_state=RANDOM_STATE)
        X_tr_res, y_tr_res = sme_fold.fit_resample(X_tr, y[tr])

        n_normal_tr = np.sum(y_tr_res == 0)
        n_arrhythmia_tr = np.sum(y_tr_res == 1)
        params_fold = params.copy()
        params_fold["scale_pos_weight"] = n_normal_tr / n_arrhythmia_tr
        params_fold.setdefault("random_state", RANDOM_STATE)
        params_fold.setdefault("objective", "binary")
        params_fold.setdefault("metric", "binary_logloss")
        params_fold.setdefault("verbosity", -1)
        params_fold.setdefault("boosting_type", "gbdt")

        model_fold = lgb.LGBMClassifier(**params_fold)
        model_fold.fit(X_tr_res, y_tr_res)
        proba = model_fold.predict_proba(X_te)[:, 1]
        oof_preds[te] = proba

        fpr, tpr, _ = roc_curve(y[te], proba)
        fold_aucs.append(auc(fpr, tpr))

    # threshold optimal Max-F1 (identik dengan notebook resmi)
    best_f1, best_thr = 0.0, 0.5
    for t in np.arange(0.1, 0.9, 0.005):
        f = f1_score(y, (oof_preds >= t).astype(int), zero_division=0)
        if f > best_f1:
            best_f1, best_thr = f, t

    y_pred = (oof_preds >= best_thr).astype(int)
    acc = accuracy_score(y, y_pred)
    sens = recall_score(y, y_pred)
    prec = precision_score(y, y_pred, zero_division=0)
    f1 = f1_score(y, y_pred, zero_division=0)
    tn, fp, fn, tp = confusion_matrix(y, y_pred).ravel()
    spec = tn / (tn + fp)
    roc_auc = auc(*roc_curve(y, oof_preds)[:2])

    # smoothing temporal (window=11, identik dengan notebook resmi Bagian 10)
    df_tmp = df.copy()
    df_tmp["pred_raw"] = y_pred

    def smooth_majority(df_in, win=11):
        smoothed = np.zeros(len(df_in), dtype=int)
        for rec in df_in["record"].unique():
            idx = df_in.index[df_in["record"] == rec].tolist()
            raw = df_in.loc[idx, "pred_raw"].values
            n, half = len(raw), win // 2
            for i in range(n):
                lo, hi = max(0, i - half), min(n, i + half + 1)
                nb = raw[lo:hi]
                smoothed[idx[i]] = 1 if np.sum(nb) > len(nb) / 2 else 0
        return smoothed

    y_pred_s = smooth_majority(df_tmp, win=11)
    acc_s = accuracy_score(y, y_pred_s)
    sens_s = recall_score(y, y_pred_s)
    prec_s = precision_score(y, y_pred_s, zero_division=0)
    f1_s = f1_score(y, y_pred_s, zero_division=0)
    tn_s, fp_s, fn_s, tp_s = confusion_matrix(y, y_pred_s).ravel()
    spec_s = tn_s / (tn_s + fp_s)

    n_pass = sum([acc_s >= 0.85, sens_s >= 0.85, spec_s >= 0.80, prec_s >= 0.80, f1_s >= 0.82, roc_auc >= 0.85])

    print(f"\n{'='*78}\n  {label}\n{'='*78}")
    print(f"  Threshold optimal (Max-F1)     : {best_thr:.3f}")
    print(f"  {'Metrik':<14s}{'Sebelum smoothing':>20s}{'Sesudah smoothing':>20s}{'Target':>12s}{'Status':>10s}")
    rows = [
        ("Akurasi", acc, acc_s, 0.85), ("Sensitivitas", sens, sens_s, 0.85),
        ("Spesifisitas", spec, spec_s, 0.80), ("Presisi", prec, prec_s, 0.80),
        ("F1-Score", f1, f1_s, 0.82), ("AUC-ROC", roc_auc, roc_auc, 0.85),
    ]
    for name, before, after, target in rows:
        status = "LULUS" if after >= target else "BELUM"
        unit = "" if name in ("F1-Score", "AUC-ROC") else "%"
        b = before * 100 if unit == "%" else before
        a = after * 100 if unit == "%" else after
        t = target * 100 if unit == "%" else target
        print(f"  {name:<14s}{b:>19.2f}{unit}{a:>19.2f}{unit}{t:>11.2f}{unit}{status:>10s}")
    print(f"\n  TOTAL: {n_pass}/6 metrik lulus target resmi skripsi (setelah smoothing).")
    print(f"  Rata-rata 5-Fold AUC (per-fold) : {np.mean(fold_aucs):.4f} +/- {np.std(fold_aucs):.4f}")
    return {
        "label": label, "params": params, "threshold": best_thr,
        "acc": acc_s, "sens": sens_s, "spec": spec_s, "prec": prec_s, "f1": f1_s,
        "auc": roc_auc, "n_pass": n_pass,
    }


# ---------------------------------------------------------------------------
# 4) BASELINE (hyperparameter persis sama dengan model yang sudah dideploy)
# ---------------------------------------------------------------------------
BASELINE_PARAMS = {
    "n_estimators": 60, "num_leaves": 8, "max_depth": 3, "learning_rate": 0.05,
    "min_child_samples": 40, "reg_alpha": 3.0, "reg_lambda": 4.0,
    "feature_fraction": 0.70, "bagging_fraction": 0.70, "bagging_freq": 1,
}

# ---------------------------------------------------------------------------
# 5) KANDIDAT -- kapasitas model sedikit lebih besar + regularisasi diturunkan.
#    Alasan: model saat ini SANGAT kecil/konservatif (num_leaves=8, depth=3,
#    hanya 60 pohon, reg_alpha/reg_lambda tinggi) untuk dataset ~16rb sampel
#    dan 16 fitur -- indikasi underfit, bukan overfit. Precision rendah bisa
#    jadi krn model belum cukup ekspresif memisahkan kasus ambigu (spt beat
#    ektopik minoritas / pasca-ektopik yg ditemukan di uji hardware).
#    Semua kandidat tetap divalidasi dgn 5-fold inter-patient yang SAMA,
#    supaya risiko overfit inter-patient tetap ketahuan kalau terjadi.
# ---------------------------------------------------------------------------
CANDIDATES = {
    "Kandidat A (num_leaves 8->16, depth 3->5)": {
        **BASELINE_PARAMS, "num_leaves": 16, "max_depth": 5,
    },
    "Kandidat B (n_estimators 60->150, learning_rate 0.05->0.03)": {
        **BASELINE_PARAMS, "n_estimators": 150, "learning_rate": 0.03,
    },
    "Kandidat C (regularisasi diturunkan: reg_alpha 3.0->1.0, reg_lambda 4.0->1.5)": {
        **BASELINE_PARAMS, "reg_alpha": 1.0, "reg_lambda": 1.5,
    },
    "Kandidat D (gabungan A+B+C)": {
        **BASELINE_PARAMS, "num_leaves": 16, "max_depth": 5,
        "n_estimators": 150, "learning_rate": 0.03,
        "reg_alpha": 1.0, "reg_lambda": 1.5,
    },
    "Kandidat E (min_child_samples diturunkan 40->20, lebih peka pola minoritas)": {
        **BASELINE_PARAMS, "min_child_samples": 20,
    },
}

if __name__ == "__main__":
    results = [run_cv_and_eval(BASELINE_PARAMS, "BASELINE (hyperparameter saat ini di scaler_params.h)")]
    for label, params in CANDIDATES.items():
        results.append(run_cv_and_eval(params, label))

    print(f"\n\n{'#'*78}\n  RINGKASAN PERBANDINGAN SEMUA KANDIDAT\n{'#'*78}")
    summary = pd.DataFrame(results)[["label", "acc", "sens", "spec", "prec", "f1", "auc", "n_pass"]]
    for c in ["acc", "sens", "spec", "prec"]:
        summary[c] = (summary[c] * 100).round(2)
    summary["f1"] = summary["f1"].round(4)
    summary["auc"] = summary["auc"].round(4)
    print(summary.to_string(index=False))

    best = max(results, key=lambda r: (r["n_pass"], r["f1"], r["prec"]))
    print(f"\nKandidat terbaik: {best['label']}")
    print(f"  n_pass={best['n_pass']}/6, Presisi={best['prec']*100:.2f}%, F1={best['f1']:.4f}")
    if best["n_pass"] >= 6:
        print("\n>>> Kandidat ini mencapai 6/6 target resmi! Langkah selanjutnya (manual, JANGAN otomatis):")
    else:
        print("\n>>> Belum ada kandidat yang capai 6/6 -- lihat hasil di atas, mungkin perlu Tahap 2")
        print("    (fitur baru: outlier RR / koreksi beat ektopik, butuh re-ekstraksi dari sinyal mentah).")
    print("    1. Review manual hyperparameter kandidat terbaik di atas.")
    print("    2. Jalankan ulang di Training_LightGBM.ipynb (ganti BEST_PARAMS di Bagian 7)")
    print("       supaya semua sel/visualisasi notebook resmi ikut ter-update & konsisten.")
    print("    3. Jalankan ulang Bagian 11 (Ekspor Model) untuk regenerasi scaler_params.h")
    print("       & lgbm_aritmia_model.c yang baru.")
    print("    4. WAJIB validasi ulang: Test_Offline_Consistency.ino (100% identik Python vs C)")
    print("       dan MITBIH_HW_Replay_Test.ino (re-cek kasus REC208_NORMAL) sebelum upload ke ESP32.")
