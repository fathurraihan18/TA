"""
phase2_fix_rr_outlier_feature.py -- Fase 2: perbaikan REPRESENTASI FITUR untuk
memperbaiki false-positive REC208_NORMAL & tingkatkan Presisi/F1 resmi
=============================================================================
Tugas Akhir: Muhammad Fathur Raihan - NIM 122430139 - Teknik Biomedis ITERA 2026

MASALAH KONKRET yang mau diperbaiki (dari MITBIH_HW_Replay_Test.ino, segmen
REC208_NORMAL, rekam 208 sampel MIT-BIH [421200:428400)):
    Window t=10.0s : ground-truth NORMAL (14/16 beat normal, 2 beat V/F minoritas)
                     -> model memprediksi ARITMIA, prob = 0.9314   [SALAH]
    Window t=15.0s : ground-truth NORMAL (0/16 beat V/F -- semua normal, tapi
                     window ini masih "mewarisi" efek RR window sebelumnya)
                     -> model memprediksi ARITMIA, prob = 0.5984   [SALAH]

KENAPA FASE 1 (tuning hyperparameter, lihat improve_precision_v2.py) TIDAK CUKUP:
  Sudah dibuktikan empiris: 5 kandidat hyperparameter, metodologi identik dgn
  notebook resmi, hasil terbaik (Kandidat C, regularisasi diturunkan) hanya
  mencapai Presisi 73.52% / F1 0.8085 -- MASIH 4/6, cuma naik +0.64 poin /
  +0.0026 dari baseline (Presisi 72.88%, F1 0.8053). Kandidat kapasitas paling
  besar (D) justru membuat Presisi TURUN ke 69.22% (trade-off klasik makin
  sensitif = makin banyak false-positive). Kesimpulan: menambah "kepintaran"
  model tidak menolong kalau fitur yang dilihatnya memang tidak cukup
  membedakan pola tsb -- window prob=0.9314 sama sekali tidak bisa "diturunkan"
  hanya dengan geser threshold tanpa mengorbankan sensitivitas di tempat lain.

AKAR MASALAH (sudah diverifikasi thd label ground-truth per-beat di
mitbih_hw_replay_data.h): SDNN & RMSSD (variabilitas RR) adalah agregat atas
SEMUA RR interval dalam window 10 detik. Kalau cuma 1-2 dari ~15 beat adalah
ektopik (V/F) dgn RR pendek diikuti "compensatory pause" (RR panjang setelahnya),
SDNN/RMSSD tetap naik signifikan -- PADAHAL mayoritas beat (13-14 dari 15) di
window itu normal & teratur. Model cuma melihat "SDNN/RMSSD tinggi" tanpa tahu
apakah itu krn SEMUA beat tidak teratur (aritmia sungguhan) atau krn cuma 1-2
beat menyimpang (ektopik minoritas terisolasi, TETAP diberi label NORMAL oleh
aturan window training ARRHYTHMIA_THRESHOLD=0.15 kalau rasio < 15%).

SOLUSI: 2 FITUR BARU yang secara eksplisit memisahkan kedua pola itu --
  - rr_outlier_ratio   = proporsi RR interval dlm window yg menyimpang >20% dari
                         median RR window itu.
                         Aritmia sungguhan (banyak beat tidak teratur) -> TINGGI.
                         1-2 beat ektopik minoritas -> RENDAH (cuma 1-2 dari ~15).
  - rr_max_outlier_dev = penyimpangan RELATIF RR TUNGGAL TERBESAR thd median RR
                         window (menangkap "ada satu beat sangat menyimpang",
                         terpisah dari SDNN/RMSSD yg mencampur semua RR jadi satu
                         angka agregat).
  Pola "ektopik minoritas terisolasi" = SDNN/RMSSD tinggi TAPI rr_outlier_ratio
  RENDAH & rr_max_outlier_dev TINGGI (satu beat menonjol, sisanya rapat ke median).
  Pola "aritmia sungguhan"            = SDNN/RMSSD tinggi DAN rr_outlier_ratio
  JUGA tinggi (banyak beat menyimpang, bukan cuma satu).
  LightGBM (pohon keputusan berbasis split) BISA mempelajari interaksi split
  semacam ini -- KALAU fiturnya tersedia. Sebelumnya tidak bisa krn cuma
  SDNN/RMSSD agregat yang terlihat.

METODOLOGI: identik dengan notebook resmi (StratifiedGroupKFold 5-fold
inter-patient, groups=record, RobustScaler fit HANYA di training fold,
SMOTEENN + scale_pos_weight, threshold Max-F1 pada OOF, smoothing majority-
vote window=11) -- supaya hasil bisa dibandingkan apple-to-apple, BUKAN
cherry-picking. Baseline-16-fitur dan kandidat-18-fitur dievaluasi pada
BARIS DATA YANG SAMA PERSIS (lihat langkah pembersihan outlier di bawah) agar
perbedaan hasil murni krn fitur, bukan krn subset data yang berbeda.

PENTING -- INI RE-EKSTRAKSI DARI SINYAL MENTAH 48 REKAMAN MIT-BIH (bukan cache
lama, krn fitur baru butuh RR array per-window yg tidak ada di cache lama).
Makan waktu ~1-3 menit. Skrip menyimpan cache BARU terpisah
(ecg_hrv_morph_v3_outlier_features.csv) -- TIDAK menyentuh cache/file resmi lama.

Verifikasi KHUSUS REC208_NORMAL: skrip ini melacak window training yang PERSIS
tumpang tindih dgn 2 window replay hardware yang salah (window batch offline
dgn start_sample=421200 utk checkpoint t=10.0s, start_sample=423000 utk
checkpoint t=15.0s -- keduanya berasal dari rekam 208, selaras persis dgn
batas window training krn 421200 & 423000 kelipatan STEP_SAMP=1800) dan
mencetak probabilitas OOF (baseline vs kandidat) utk 2 window itu secara
eksplisit. CATATAN: prediksi OOF ini dari model yang dilatih TANPA rekam 208
(krn inter-patient CV), SAMA PERSIS semangat evaluasi resmi Bab III -- BUKAN
prediksi model final yang di-deploy (yang dilatih dgn SEMUA 48 rekam termasuk
208). Ini proxy yang kredibel, TAPI konfirmasi sesungguhnya tetap wajib lewat
Test_Offline_Consistency.ino + MITBIH_HW_Replay_Test.ino di hardware (lihat
langkah lanjutan di akhir skrip).

Cara pakai (jalankan di lingkungan yang SAMA dgn Training_LightGBM.ipynb, butuh
wfdb + lightgbm + imbalanced-learn):
    python phase2_fix_rr_outlier_feature.py
"""
import os
import time
import numpy as np
import pandas as pd
import wfdb
import lightgbm as lgb
from imblearn.combine import SMOTEENN
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import RobustScaler
from sklearn.metrics import (
    confusion_matrix, roc_curve, auc, accuracy_score, recall_score,
    precision_score, f1_score,
)

# ---------------------------------------------------------------------------
# 1) Konfigurasi -- IDENTIK dengan Training_LightGBM.ipynb Bagian 2
# ---------------------------------------------------------------------------
MITBIH_DIR = r"D:\ITERA 2026\TA\mit-bih-arrhythmia-database-1.0.0"
CACHE_V3 = r"D:\ITERA 2026\TA\output_preprocessing\ecg_hrv_morph_v3_outlier_features.csv"
RANDOM_STATE = 21
FS = 360
WINDOW_SEC = 10
WINDOW_SAMP = FS * WINDOW_SEC
STEP_SAMP = WINDOW_SAMP // 2
MIN_BEATS = 5
ARRHYTHMIA_THRESHOLD = 0.15
OUTLIER_REL_THRESH = 0.20   # ambang relatif RR "menyimpang" (20% dari median RR window)

NORMAL_SYMBOLS = {"N", "L", "R", "e", "j"}
ARRHYTHMIA_SYMBOLS = {"A", "a", "J", "S", "V", "F", "E", "/", "f", "Q", "!", "[", "]"}
ALL_BEAT_SYMBOLS = NORMAL_SYMBOLS | ARRHYTHMIA_SYMBOLS

ALL_RECORDS = [
    "100", "101", "102", "103", "104", "105", "106", "107", "108", "109",
    "111", "112", "113", "114", "115", "116", "117", "118", "119", "121",
    "122", "123", "124", "200", "201", "202", "203", "205", "207", "208",
    "209", "210", "212", "213", "214", "215", "217", "219", "220", "221",
    "222", "223", "228", "230", "231", "232", "233", "234",
]

QRS_HALF_WIN_SAMP = int(110 * FS / 1000.0)
ST_OFFSET_SAMP = int(80 * FS / 1000.0)

# Checkpoint window REC208_NORMAL yg salah di MITBIH_HW_Replay_Test.ino
# (rekam 208, sampel [421200:428400) -- window training start_sample selaras persis)
REC208_CHECK_WINDOWS = {
    421200: "t=10.0s (ground-truth NORMAL 14/16 beat, model salah prob=0.9314)",
    423000: "t=15.0s (ground-truth NORMAL 16/16 beat, model salah prob=0.5984)",
}

# ---------------------------------------------------------------------------
# 2) Ekstraksi fitur -- port PERSIS dari notebook resmi (Bagian 3) + 2 FITUR BARU
# ---------------------------------------------------------------------------
def extract_features_from_rr_v3(rr_ms):
    rr = np.array(rr_ms, dtype=np.float64)
    if len(rr) < 2:
        return None
    mean_rr = float(np.mean(rr))
    bpm = 60000.0 / mean_rr if mean_rr > 0 else 0.0
    sdnn = float(np.std(rr, ddof=1))
    diff_rr = np.diff(rr)
    rmssd = float(np.sqrt(np.mean(diff_rr ** 2))) if len(diff_rr) > 0 else 0.0
    pnn50 = float(np.mean(np.abs(diff_rr) > 50.0)) * 100 if len(diff_rr) > 0 else 0.0
    if not (20 <= bpm <= 300 and sdnn >= 0 and rmssd >= 0):
        return None

    # --- FITUR BARU (Fase 2) ---
    median_rr = float(np.median(rr))
    rel_dev = np.abs(rr - median_rr) / (median_rr + 1e-6)
    rr_outlier_ratio = float(np.mean(rel_dev > OUTLIER_REL_THRESH))
    rr_max_outlier_dev = float(np.max(rel_dev))

    return bpm, mean_rr, sdnn, rmssd, pnn50, rr_outlier_ratio, rr_max_outlier_dev


def beat_morphology(sig, r_idx):
    """Amplitudo puncak-R, lebar QRS (ms), dan level ST di sekitar sample r_idx.
    Identik persis dgn notebook resmi (Bagian 3) -- tidak diubah di Fase 2."""
    lo, hi = r_idx - QRS_HALF_WIN_SAMP, r_idx + QRS_HALF_WIN_SAMP
    if lo < 0 or hi + ST_OFFSET_SAMP >= len(sig):
        return None
    window = sig[lo:hi + 1]
    baseline = (np.mean(window[:5]) + np.mean(window[-5:])) / 2.0
    dev = np.abs(window - baseline)
    center = QRS_HALF_WIN_SAMP
    slo, shi = max(0, center - 5), min(len(dev), center + 6)
    peak_local = slo + int(np.argmax(dev[slo:shi]))
    peak_amp = float(dev[peak_local])
    if peak_amp < 1e-6:
        return None
    thr = 0.3 * peak_amp
    above = dev > thr
    left = right = peak_local
    while left > 0 and above[left - 1]:
        left -= 1
    while right < len(above) - 1 and above[right + 1]:
        right += 1
    width_ms = (right - left) * (1000.0 / FS)
    st_level = float(sig[r_idx + ST_OFFSET_SAMP] - baseline)
    return peak_amp, width_ms, st_level


def process_record_v3(rec):
    rec_path = os.path.join(MITBIH_DIR, rec)
    record = wfdb.rdrecord(rec_path)
    ann = wfdb.rdann(rec_path, "atr")
    sig = record.p_signal[:, 0]

    ann_samples, ann_symbols = np.array(ann.sample), np.array(ann.symbol)
    vmask = np.array([s in ALL_BEAT_SYMBOLS for s in ann_symbols])
    ann_samples, ann_symbols = ann_samples[vmask], ann_symbols[vmask]

    results = []
    for start in range(0, record.sig_len - WINDOW_SAMP + 1, STEP_SAMP):
        end = start + WINDOW_SAMP
        mask = (ann_samples >= start) & (ann_samples < end)
        bp, bs = ann_samples[mask], ann_symbols[mask]
        if len(bp) < MIN_BEATS:
            continue

        feats = extract_features_from_rr_v3(np.diff(bp) * (1000.0 / FS))
        if feats is None:
            continue
        bpm, mean_rr, sdnn, rmssd, pnn50, rr_outlier_ratio, rr_max_outlier_dev = feats

        amps, widths, sts = [], [], []
        for r in bp:
            m = beat_morphology(sig, int(r))
            if m is not None:
                amps.append(m[0]); widths.append(m[1]); sts.append(m[2])
        if len(amps) < MIN_BEATS - 1:
            continue
        amps, widths, sts = np.array(amps), np.array(widths), np.array(sts)

        n_ar = sum(1 for s in bs if s in ARRHYTHMIA_SYMBOLS)
        ratio = n_ar / len(bs) if len(bs) > 0 else 0.0
        danger = any(s in {"!", "[", "]"} for s in bs)
        label = 1 if (ratio >= ARRHYTHMIA_THRESHOLD or danger) else 0

        results.append({
            "bpm": bpm, "mean_rr": mean_rr, "sdnn": sdnn, "rmssd": rmssd, "pnn50": pnn50,
            "rr_outlier_ratio": rr_outlier_ratio, "rr_max_outlier_dev": rr_max_outlier_dev,
            "r_amp_mean": float(np.mean(amps)), "r_amp_std": float(np.std(amps)),
            "qrs_width_mean": float(np.mean(widths)), "qrs_width_std": float(np.std(widths)),
            "st_level_mean": float(np.mean(sts)), "st_level_std": float(np.std(sts)),
            "record": int(rec), "label": label, "window_start_samp": int(start),
        })
    return results


# ---------------------------------------------------------------------------
# 3) Ekstraksi / cache
# ---------------------------------------------------------------------------
if os.path.exists(CACHE_V3):
    df_raw = pd.read_csv(CACHE_V3)
    print(f"Cache Fase 2 dimuat: {len(df_raw):,} baris")
else:
    if not os.path.isdir(MITBIH_DIR):
        raise FileNotFoundError(
            f"Folder database MIT-BIH tidak ditemukan di {MITBIH_DIR}. "
            "Sesuaikan MITBIH_DIR di skrip ini kalau lokasinya berbeda."
        )
    print("Mengekstraksi 48 rekaman MIT-BIH (16 fitur asli + 2 fitur outlier-RR baru)...")
    t0 = time.time()
    all_feats = []
    for i, rec in enumerate(ALL_RECORDS):
        segs = process_record_v3(rec)
        all_feats.extend(segs)
        n_arr = sum(1 for s in segs if s["label"] == 1)
        print(f"  [{i + 1:2d}/48] Rekaman {rec:3s}: {len(segs):4d} segmen | Normal={len(segs) - n_arr}, Aritmia={n_arr}")
    df_raw = pd.DataFrame(all_feats)
    os.makedirs(os.path.dirname(CACHE_V3), exist_ok=True)
    df_raw.to_csv(CACHE_V3, index=False)
    print(f"Ekstraksi selesai {time.time() - t0:.1f}s -> {len(df_raw):,} segmen (cache: {CACHE_V3})")

n0, n1 = (df_raw.label == 0).sum(), (df_raw.label == 1).sum()
print(f"Distribusi: Normal={n0:,} ({n0/len(df_raw)*100:.1f}%) | Aritmia={n1:,} ({n1/len(df_raw)*100:.1f}%)\n")

# ---------------------------------------------------------------------------
# 4) Pembersihan outlier & fitur turunan -- SAMA metodologi dgn notebook resmi
#    (Bagian 5), TAPI kolom filter diperluas dgn 2 fitur baru supaya df yang
#    dipakai baseline-16 & kandidat-18 fitur adalah BARIS YANG SAMA PERSIS.
# ---------------------------------------------------------------------------
df = df_raw.copy()
n_before = len(df)
CLIP_COLS = ["bpm", "mean_rr", "sdnn", "rmssd", "r_amp_mean", "qrs_width_mean",
             "st_level_mean", "rr_outlier_ratio", "rr_max_outlier_dev"]
for col in CLIP_COLS:
    lo, hi = df[col].quantile(0.005), df[col].quantile(0.995)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)
print(f"Outlier removal: {n_before:,} -> {len(df):,} segmen ({n_before - len(df):,} dibuang)")

df["sd1"] = df["rmssd"] / np.sqrt(2)
sd2_sq = 2 * df["sdnn"] ** 2 - 0.5 * df["rmssd"] ** 2
df["sd2"] = np.sqrt(sd2_sq.clip(lower=0.01))
df["sd1_sd2"] = df["sd1"] / (df["sd2"] + 1e-6)
df["rel_rmssd"] = df["rmssd"] / (df["sdnn"] + 1e-6)
df["cv_rr"] = df["sdnn"] / (df["mean_rr"] + 1e-6)

FEATURE_COLS_16 = ["bpm", "mean_rr", "sdnn", "rmssd", "sd1", "sd2", "sd1_sd2", "pnn50",
                    "rel_rmssd", "cv_rr", "r_amp_mean", "r_amp_std", "qrs_width_mean",
                    "qrs_width_std", "st_level_mean", "st_level_std"]
FEATURE_NEW = ["rr_outlier_ratio", "rr_max_outlier_dev"]

y = df["label"].values
groups = df["record"].values
print(f"N = {len(y):,} segmen dari {len(np.unique(groups))} pasien unik\n")

# ---------------------------------------------------------------------------
# 5) Fungsi evaluasi -- metodologi identik dengan notebook resmi, diparametrisasi
#    oleh daftar fitur supaya baseline (16) & kandidat (18) bisa dibandingkan
#    apple-to-apple pada df yang SAMA.
# ---------------------------------------------------------------------------
def run_cv_and_eval(feature_cols, params, label):
    X = df[feature_cols].values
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
    print(f"  Fitur ({len(feature_cols)})            : {', '.join(feature_cols)}")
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

    # --- Verifikasi KHUSUS REC208_NORMAL (window t=10.0s & t=15.0s dr hardware test) ---
    mask208 = (df["record"] == 208) & (df["window_start_samp"].isin(REC208_CHECK_WINDOWS.keys()))
    if mask208.any():
        print(f"\n  --- Cek khusus REC208_NORMAL (window setara MITBIH_HW_Replay_Test.ino) ---")
        for idx in df.index[mask208]:
            ss = df.loc[idx, "window_start_samp"]
            gt = "NORMAL" if y[idx] == 0 else "ARITMIA"
            prob_raw = oof_preds[idx]
            pred_raw_lbl = "ARITMIA" if prob_raw >= best_thr else "NORMAL"
            pred_smooth_lbl = "ARITMIA" if y_pred_s[idx] == 1 else "NORMAL"
            match = "COCOK" if pred_smooth_lbl == gt else "TIDAK COCOK"
            print(f"    start_sample={ss:>7d} [{REC208_CHECK_WINDOWS[ss]}]")
            print(f"      ground-truth={gt:<8s} | prob OOF={prob_raw:.4f} (thr={best_thr:.3f}) "
                  f"-> pred_raw={pred_raw_lbl:<8s} | pred_smoothed={pred_smooth_lbl:<8s} | {match}")

    return {
        "label": label, "feature_cols": feature_cols, "params": params, "threshold": best_thr,
        "acc": acc_s, "sens": sens_s, "spec": spec_s, "prec": prec_s, "f1": f1_s,
        "auc": roc_auc, "n_pass": n_pass,
    }


# ---------------------------------------------------------------------------
# 6) BASELINE hyperparameter (SAMA PERSIS dgn scaler_params.h yang aktif skrg)
# ---------------------------------------------------------------------------
BASELINE_PARAMS = {
    "n_estimators": 60, "num_leaves": 8, "max_depth": 3, "learning_rate": 0.05,
    "min_child_samples": 40, "reg_alpha": 3.0, "reg_lambda": 4.0,
    "feature_fraction": 0.70, "bagging_fraction": 0.70, "bagging_freq": 1,
}
# Kandidat terbaik dari Fase 1 (improve_precision_v2.py) -- regularisasi diturunkan
PHASE1_BEST_PARAMS = {
    **BASELINE_PARAMS, "reg_alpha": 1.0, "reg_lambda": 1.5,
}

if __name__ == "__main__":
    results = []
    # A. Baseline murni: 16 fitur asli, hyperparameter asli -- titik acuan.
    results.append(run_cv_and_eval(FEATURE_COLS_16, BASELINE_PARAMS,
                                    "BASELINE (16 fitur asli, hyperparameter aktif skrg)"))
    # B/C. Isolasi kontribusi tiap fitur baru satu-satu (hyperparameter TETAP baseline
    #      supaya variabel yg diuji murni fitur, bukan campur dgn tuning hyperparameter).
    results.append(run_cv_and_eval(FEATURE_COLS_16 + ["rr_max_outlier_dev"], BASELINE_PARAMS,
                                    "KANDIDAT A (+rr_max_outlier_dev saja, 17 fitur)"))
    results.append(run_cv_and_eval(FEATURE_COLS_16 + ["rr_outlier_ratio"], BASELINE_PARAMS,
                                    "KANDIDAT B (+rr_outlier_ratio saja, 17 fitur)"))
    # D. Kandidat utama Fase 2: kedua fitur baru sekaligus.
    results.append(run_cv_and_eval(FEATURE_COLS_16 + FEATURE_NEW, BASELINE_PARAMS,
                                    "KANDIDAT C -- UTAMA (+rr_outlier_ratio +rr_max_outlier_dev, 18 fitur)"))
    # E. Bonus: gabungan Fase 2 (fitur baru) + Fase 1 (hyperparameter terbaik).
    results.append(run_cv_and_eval(FEATURE_COLS_16 + FEATURE_NEW, PHASE1_BEST_PARAMS,
                                    "KANDIDAT D -- BONUS (18 fitur + hyperparameter terbaik Fase 1)"))

    print(f"\n\n{'#'*78}\n  RINGKASAN PERBANDINGAN SEMUA KANDIDAT (FASE 2)\n{'#'*78}")
    summary = pd.DataFrame(results)[["label", "acc", "sens", "spec", "prec", "f1", "auc", "n_pass"]]
    for c in ["acc", "sens", "spec", "prec"]:
        summary[c] = (summary[c] * 100).round(2)
    summary["f1"] = summary["f1"].round(4)
    summary["auc"] = summary["auc"].round(4)
    print(summary.to_string(index=False))

    best = max(results, key=lambda r: (r["n_pass"], r["f1"], r["prec"]))
    print(f"\nKandidat terbaik: {best['label']}")
    print(f"  n_pass={best['n_pass']}/6, Presisi={best['prec']*100:.2f}%, F1={best['f1']:.4f}, "
          f"jumlah fitur={len(best['feature_cols'])}")

    print(f"\n{'='*78}\n  LANGKAH LANJUTAN (MANUAL -- TIDAK dilakukan otomatis skrip ini)\n{'='*78}")
    if len(best["feature_cols"]) > 16:
        print("  Kandidat terbaik memakai FITUR BARU -> kalau hasil di atas dianggap cukup")
        print("  baik (khususnya cek 'REC208_NORMAL' di atas: apakah 2 window jadi COCOK),")
        print("  langkah retrain & deploy ulang WAJIB berurutan begini:")
        print("   1. Update Training_LightGBM.ipynb:")
        print("      - Bagian 3 (extract_features_from_rr): tambahkan rr_outlier_ratio &")
        print("        rr_max_outlier_dev (rumus sama persis dgn skrip ini).")
        print("      - Bagian 5 (FEATURE_COLS): tambahkan 2 fitur baru di AKHIR list")
        print("        (indeks 16 & 17) supaya minim ubah urutan 16 fitur lama.")
        print("      - Bagian 7 (BEST_PARAMS): pakai hyperparameter kandidat terbaik di atas.")
        print("      - Jalankan ulang SEMUA sel notebook dari Bagian 3 (re-ekstraksi WAJIB,")
        print("        krn cache lama tidak punya kolom RR per-window yg dibutuhkan).")
        print("      - Bagian 11 (Ekspor Model): re-export -> scaler_params.h baru akan")
        print("        otomatis N_FEATURES=18 (bukan 16 lagi).")
        print("   2. WAJIB update firmware (2 file, folder ArrhythmiaDetector dipakai SEMUA")
        print("      sketch termasuk Deployment_Model.ino & MITBIH_HW_Replay_Test.ino):")
        print("      - ArrhythmiaDetector.h  : N_FEATURES/array lastRawFeatures_ 16 -> 18.")
        print("      - ArrhythmiaDetector.cpp: di runInference_(), tambahkan komputasi")
        print("        rr_outlier_ratio & rr_max_outlier_dev dari hist_[].rr (array RR per")
        print("        beat dlm window SUDAH tersedia di hist_[], lihat ArrhythmiaDetector.h")
        print("        baris 78-90 -- rumus median & deviasi relatif SAMA PERSIS spt di atas).")
        print("   3. WAJIB validasi ulang SEBELUM upload ke ESP32 (JANGAN dilewati):")
        print("      a. Test_Offline_Consistency.ino -> harus 100% identik Python vs C (skrg 18 fitur).")
        print("      b. MITBIH_HW_Replay_Test.ino -> cek KHUSUS baris REC208_NORMAL, apakah")
        print("         2/2 window sekarang 'COCOK' dgn ground-truth NORMAL.")
    else:
        print("  Kandidat terbaik TERNYATA masih pakai 16 fitur asli (fitur baru tidak")
        print("  membantu pada data ini) -- berarti akar masalah REC208_NORMAL BUKAN di")
        print("  representasi fitur yg diuji skrip ini. Pertimbangkan: fitur morfologi")
        print("  ektopik (lebar QRS beat menyimpang scr individual, bukan agregat window),")
        print("  atau terima kasus ini sbg batas wajar model (dilaporkan scr jujur di Bab IV/V).")
