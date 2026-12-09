"""
================================================================================
 REKONSTRUKSI FORENSIK -- BUKAN FILE ASLI YANG DI-EDIT ULANG SECARA MANUAL
================================================================================
File ini DIREKONSTRUKSI dari bytecode Python yang tersimpan di:
    D:\\ITERA 2026\\TA\\__pycache__\\train_lightgbm_multimodal_fusion.cpython-313.pyc

Fakta forensik:
  - Header .pyc menyimpan mtime & ukuran SOURCE aslinya saat dikompilasi:
        source mtime = 2026-08-20 12:13:06
        source size  = 27.456 bytes
  - File .py yang SEKARANG ada di D:\\ITERA 2026\\TA (yang sudah Anda upload
    sebelumnya) berukuran 45.227 bytes dan mtime 2026-09-11 -- yaitu VERSI YANG
    SUDAH DIEDIT/dibersihkan (cabang PPG dihapus), dan diverifikasi TIDAK berubah
    lagi di 3 commit git berikutnya (984a168, 13ebb77, 2242b9b -- semua isi
    train_lightgbm_multimodal_fusion.py byte-identik, blob git 121e2257...).
  - Riwayat git di D:\\ITERA 2026\\TA\\.git HANYA mulai dari "Initial commit"
    tanggal 21 Sept 2026 -- yaitu SUDAH setelah versi lama ini ditimpa. Jadi git
    log/diff tidak bisa dipakai untuk menemukan versi lama ini; satu-satunya
    jejak yang tersisa adalah bytecode cache (.pyc) di atas.

Tingkat kepercayaan rekonstruksi di bawah:
  [PASTI 100%]  extract_features_from_rr() dan process_record_multimodal()
                -- direkonstruksi instruksi-per-instruksi dari disassembly
                bytecode (python3.13 -m dis), termasuk logika simulasi PPG-nya.
                Ini adalah jawaban langsung atas pertanyaan "di mana PPG dibentuk".
  [PASTI]       Docstring asli, ALL_RECORDS, NORMAL_SYM, ARRHYTHMIA_SYM, FS,
                FEATURE_COLS (15 fitur), semua rumus fitur turunan (sd1, sd2,
                dst.) -- diambil verbatim dari tabel konstanta bytecode
                (co_consts), termasuk komentar header scaler_params.h yang
                mendokumentasikan rumus setiap fitur secara eksplisit.
  [PERKIRAAN]   Bagian training/plotting/export (STEP 2-4: SMOTE, StratifiedKFold
                5-fold, LightGBM, m2cgen, scaler_params.h) -- struktur & urutan
                terverifikasi dari nama variabel dan string yang tersimpan di
                bytecode, tapi sintaks baris-per-baris di bawah ini adalah
                rekonstruksi yang masuk akal (bukan hasil disassembly detail),
                jadi bisa saja tidak 100% sama dengan pemformatan asli.

================================================================================
DOCSTRING ASLI (direkonstruksi verbatim dari bytecode co_consts[0]):
================================================================================
PELATIHAN MODEL LIGHTGBM FUSI MULTIMODAL (ECG + PPG) DENGAN DATASET MIT-BIH
Tugas Akhir: Muhammad Fathur Raihan - NIM 122430139 - ITERA 2026
Berdasarkan Konsep Penelitian: Millan et al. (2020) & Early Fusion Multimodal
================================================================================
Ringkasan Konsep Fusi Multimodal:
1. Hubungan ECG & PPG: Sinyal EKG (R-peak) dan PPG (Pulse Peak) terhubung erat melalui
   Interbeat Interval (IBI / RR-interval). Perbedaannya hanya delay PTT (Pulse Transition Time).
2. Domain Fitur (Millan et al., 2020):
   - Time Domain: Mean RR, SDNN, RMSSD, BPM, CV_RR, SD1, SD2, SD1/SD2.
   - Time-Frequency & Non-linear Proxies: pNN50_proxy, rel_RMSSD, ApEn_proxy, SpEn_proxy.
3. Arsitektur Model: LightGBM GBDT Classifier dengan 15 Fitur Fusi Multimodal.
4. Export Deployment: Konversi C via m2cgen + scaler_params.h untuk ESP32.
================================================================================
"""
import os
import sys
import time
import json
import warnings
from datetime import datetime
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import seaborn as sns
warnings.filterwarnings('ignore')

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

import wfdb
import wfdb.processing
import lightgbm as lgb
import m2cgen as m2c
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_score
from sklearn.preprocessing import RobustScaler
from sklearn.metrics import (confusion_matrix, roc_curve, auc, precision_recall_curve,
                              classification_report, accuracy_score, recall_score,
                              precision_score, f1_score, balanced_accuracy_score)
from imblearn.over_sampling import SMOTE

# --- Konfigurasi Path (verbatim dari bytecode) ---
BASE_DIR = r"D:\ITERA 2026\TA"
MITBIH_DIR = os.path.join(BASE_DIR, "mit-bih-arrhythmia-database-1.0.0")
OUT_FIG = os.path.join(BASE_DIR, "output_preprocessing")
OUT_MODEL = os.path.join(BASE_DIR, "saved_models", "Deployment_Model")
os.makedirs(OUT_FIG, exist_ok=True)   # (folder 'figures' juga dibuat serupa)

RANDOM_STATE = 21
np.random.seed(RANDOM_STATE)

# --- 48 rekaman MIT-BIH Arrhythmia Database (verbatim dari bytecode co_consts) ---
ALL_RECORDS = [
    '100', '101', '102', '103', '104', '105', '106', '107', '108', '109',
    '111', '112', '113', '114', '115', '116', '117', '118', '119', '121',
    '122', '123', '124', '200', '201', '202', '203', '205', '207', '208',
    '209', '210', '212', '213', '214', '215', '217', '219', '220', '221',
    '222', '223', '228', '230', '231', '232', '233', '234'
]

# --- Simbol beat (verbatim dari bytecode; CATATAN: '/' [paced beat] di sini
#     masuk ARRHYTHMIA_SYM -- BERBEDA dari ekstraksi_fitur_mitbih.py yang
#     menganggap '/' sebagai Normal. Ini perbedaan riil antar versi skrip Anda) ---
NORMAL_SYM = frozenset({'N', 'R', 'e', 'L', 'j'})
ARRHYTHMIA_SYM = frozenset({'f', ']', '/', 'A', 'E', 'S', '[', 'Q', 'J', '!', 'F', 'V', 'a'})
VALID_SYM = NORMAL_SYM | ARRHYTHMIA_SYM

FS = 360            # Hz, sample rate MIT-BIH
WIN_SEC = 10         # detik per window (pola konsisten di semua skrip Anda)
WIN_SAMP = FS * WIN_SEC       # 3600 sampel
STEP_SAMP = WIN_SAMP // 2    # 1800 sampel (overlap 50%)
MIN_BEATS = 5


def extract_features_from_rr(rr_ms):
    """
    [REKONSTRUKSI PASTI -- byte-exact dari disassembly]
    Menghitung 4 fitur HRV dasar (BPM, Mean_RR, SDNN, RMSSD) dari sebuah array
    interval (RR-interval ECG *atau* P-P interval PPG -- fungsi generik yang
    sama dipakai untuk KEDUA modalitas, persis seperti alasan yang dijelaskan
    di docstring: "ECG & PPG terhubung erat melalui Interbeat Interval").
    """
    rr = np.array(rr_ms, dtype=np.float64)
    if len(rr) < 2:
        return None
    mean_rr = float(np.mean(rr))
    bpm = 60000.0 / mean_rr if mean_rr > 0 else 0.0
    sdnn = float(np.std(rr, ddof=1))
    diff = np.diff(rr)
    rmssd = float(np.sqrt(np.mean(diff ** 2))) if len(diff) > 0 else 0.0
    return bpm, mean_rr, sdnn, rmssd


def process_record_multimodal(record_id):
    """
    [REKONSTRUKSI PASTI -- byte-exact dari disassembly, termasuk exception
    handler try/except-nya]

    INI ADALAH FUNGSI YANG MENJAWAB PERTANYAAN ANDA: "di mana PPG dibentuk".

    Alur:
      1. Load sinyal + anotasi ECG asli dari MIT-BIH (wfdb.rdrecord/rdann).
      2. Segmentasi window 10s / overlap 50% (WIN_SAMP/STEP_SAMP), sama seperti
         semua skrip Anda yang lain.
      3. Hitung rr_ecg = diff(R-peak) dalam ms, filter fisiologis 200-2000ms.
      4. Ekstrak 4 fitur ECG (bpm_e, mean_rr_e, sdnn_e, rmssd_e) lewat
         extract_features_from_rr(), lalu filter fisiologis BPM 20-300 &
         Mean_RR 200-3000.
      5. >>> SIMULASI PPG (inti dari pertanyaan Anda) <<<
             ptt_jitter   = np.random.normal(loc=230.0, scale=8.0, size=N)
             valid_ppg_ibi = valid_rr_ecg + np.diff(np.insert(ptt_jitter, 0, 230.0))
             valid_ppg_ibi = np.clip(valid_ppg_ibi, 200.0, 2000.0)
         Interpretasi fisiologis: setiap detak jantung ke-i punya waktu tunda
         PTT_i (Pulse Transition Time) yang di-generate acak ~N(230ms, 8ms).
         Interval P-P (PPG) = Interval R-R (ECG) + (PTT_(i+1) - PTT_i), karena
         P-P_i = (t_(i+1)+PTT_(i+1)) - (t_i+PTT_i) = RR_i + delta(PTT).
         np.insert(ptt_jitter, 0, 230.0) menempatkan nilai PTT baseline (230.0)
         di depan array jitter sebelum di-diff, sehingga elemen pertama delta-
         nya juga terhitung wajar. Hasilnya di-clip ke rentang fisiologis yang
         sama seperti RR ECG (200-2000ms).
         --> Ini SECARA KONSEP BENAR dan mirip filosofi simulate_ppg_ptt.py yang
             baru kita buat (constant-delay/PTT model), BUKAN sekadar
             "duplikat ECG + noise acak" seperti yang disebutkan di docstring
             versi skrip yang sekarang (train_lightgbm_multimodal_fusion.py
             baris 48-50). Klaim "cuma duplikat ECG+noise" adalah simplifikasi
             kesimpulan EMPIRIS (karena jitter 8ms terlalu kecil dibanding
             magnitude RR ~600-1000ms sehingga korelasi ECG-PPG akhirnya tetap
             ~1.0 -- persis seperti yang kita ukur sendiri di
             multimodal_mitbih_features.csv: korelasi bpm 1.0000, sdnn beda
             ~11%, rmssd beda ~19%), BUKAN karena metodenya secara desain
             ngasal/tidak berdasar.
      6. Ekstrak 4 fitur PPG (bpm_p, mean_pp_p, sdnn_p, rmssd_p) dengan fungsi
         extract_features_from_rr() YANG SAMA (generik ECG/PPG).
      7. Label window: aritmia jika rasio beat aritmia >=15% ATAU ada simbol
         berbahaya {'!','[',']'} -- pola AAMI yang sama dipakai di skrip Anda
         yang lain.
      8. Simpan 10 kolom: bpm_ecg, mean_rr_ecg, sdnn_ecg, rmssd_ecg, bpm_ppg,
         mean_pp_ppg, sdnn_ppg, rmssd_ppg, record, label -- PERSIS kolom yang
         ada di multimodal_mitbih_features.csv yang Anda temukan.
    """
    rec_path = os.path.join(MITBIH_DIR, record_id)
    try:
        record = wfdb.rdrecord(rec_path)
        ann = wfdb.rdann(rec_path, 'atr')
    except Exception as e:
        print(f"  [SKIP] {record_id}: {e}")
        return []

    total_samples = record.sig_len
    ann_samples = np.array(ann.sample)
    ann_symbols = np.array(ann.symbol)

    beat_mask = np.array([s in VALID_SYM for s in ann_symbols])
    ann_samples = ann_samples[beat_mask]
    ann_symbols = ann_symbols[beat_mask]

    segments = []
    for start in range(0, total_samples - WIN_SAMP + 1, STEP_SAMP):
        end = start + WIN_SAMP
        mask = (ann_samples >= start) & (ann_samples < end)
        beat_samps = ann_samples[mask]
        beat_syms = ann_symbols[mask]

        if len(beat_samps) < MIN_BEATS:
            continue

        rr_ecg = np.diff(beat_samps) * (1000.0 / FS)
        valid_rr_ecg = rr_ecg[(rr_ecg >= 200) & (rr_ecg <= 2000)]

        if len(valid_rr_ecg) < MIN_BEATS - 1:
            continue

        feats_ecg = extract_features_from_rr(valid_rr_ecg)
        if feats_ecg is None:
            continue
        bpm_e, mean_rr_e, sdnn_e, rmssd_e = feats_ecg

        if not (20 <= bpm_e <= 300 and 200 <= mean_rr_e <= 3000):
            continue

        # ---------------- SIMULASI PPG DARI ECG (PTT MODEL) ----------------
        ptt_jitter = np.random.normal(loc=230.0, scale=8.0, size=len(valid_rr_ecg))
        valid_ppg_ibi = valid_rr_ecg + np.diff(np.insert(ptt_jitter, 0, 230.0))
        valid_ppg_ibi = np.clip(valid_ppg_ibi, 200.0, 2000.0)
        # ---------------------------------------------------------------------

        feats_ppg = extract_features_from_rr(valid_ppg_ibi)
        if feats_ppg is None:
            continue
        bpm_p, mean_pp_p, sdnn_p, rmssd_p = feats_ppg

        total_beats = len(beat_syms)
        arrhyt_beats = sum(1 for s in beat_syms if s in ARRHYTHMIA_SYM)
        arrhyt_ratio = arrhyt_beats / total_beats if total_beats > 0 else 0.0
        dangerous = any(s in {'!', '[', ']'} for s in beat_syms)
        label = 1 if (arrhyt_ratio >= 0.15 or dangerous) else 0

        segments.append({
            'bpm_ecg': round(bpm_e, 4),
            'mean_rr_ecg': round(mean_rr_e, 4),
            'sdnn_ecg': round(sdnn_e, 4),
            'rmssd_ecg': round(rmssd_e, 4),
            'bpm_ppg': round(bpm_p, 4),
            'mean_pp_ppg': round(mean_pp_p, 4),
            'sdnn_ppg': round(sdnn_p, 4),
            'rmssd_ppg': round(rmssd_p, 4),
            'record': int(record_id),
            'label': int(label),
        })

    return segments


# ==============================================================================
# [PERKIRAAN -- struktur terverifikasi dari nama variabel/string bytecode,
#  sintaks detail direkonstruksi, BUKAN byte-exact]
# ==============================================================================

# --- 15 Fitur Fusi Multimodal (urutan VERBATIM dari bytecode FEATURE_COLS) ---
FEATURE_COLS = [
    'bpm_ecg', 'mean_rr_ecg', 'sdnn_ecg', 'rmssd_ecg',      # 4 fitur ECG
    'bpm_ppg', 'mean_pp_ppg', 'sdnn_ppg', 'rmssd_ppg',      # 4 fitur PPG (simulasi)
    'sd1', 'sd2', 'sd1_sd2', 'pnn50_proxy', 'rel_rmssd', 'cv_rr', 'apen_proxy',  # 7 non-linear
]
# CATATAN PENTING: ke-7 fitur non-linear di atas (sd1...apen_proxy) SEMUANYA
# dihitung HANYA dari kolom *_ecg (lihat rumus verbatim di bawah, direkonstruksi
# dari komentar header scaler_params.h yang tersimpan di bytecode). Artinya dari
# 15 total fitur, kontribusi PPG murni hanya di 4 fitur mentah (bpm_ppg,
# mean_pp_ppg, sdnn_ppg, rmssd_ppg) -- bukan di fitur turunan.
#
#   sd1         = rmssd_ecg / sqrt(2)
#   sd2         = sqrt(2*sdnn_ecg**2 - 0.5*rmssd_ecg**2)
#   sd1_sd2     = sd1 / sd2
#   pnn50_proxy = (rmssd_ecg / mean_rr_ecg) * 100      # proxy, BUKAN pNN50 asli
#                                                       # (pNN50 asli baru dipakai
#                                                       #  di versi skrip yang lebih baru)
#   rel_rmssd   = rmssd_ecg / sdnn_ecg
#   cv_rr       = sdnn_ecg / mean_rr_ecg
#   apen_proxy  = log(sdnn_ecg + eps) / (bpm_ecg + eps)   # proxy entropy, BUKAN ApEn asli

CSV_CACHE = os.path.join(OUT_FIG, "multimodal_mitbih_features.csv")

print("=" * 75)
print("  STEP 1: Ekstraksi Fitur Multimodal ECG+PPG dari MIT-BIH Database")
if os.path.exists(CSV_CACHE):
    df_raw = pd.read_csv(CSV_CACHE)
    print(f"[OK] Memuat cache dataset ter-ekstraksi: {CSV_CACHE} ({len(df_raw):,} baris)")
else:
    print("Mengekstraksi fitur dari 48 rekaman MIT-BIH Database...")
    t0 = time.time()
    all_segs = []
    for i, rec in enumerate(ALL_RECORDS):
        segs = process_record_multimodal(rec)
        all_segs.extend(segs)
        n_arr = sum(1 for s in segs if s['label'] == 1)
        print(f"  [{i+1:2d}/48] Record {rec}: {len(segs):4d} segmen | "
              f"Normal={len(segs)-n_arr}, Aritmia={n_arr}")
    df_raw = pd.DataFrame(all_segs)
    df_raw.to_csv(CSV_CACHE, index=False)
    print(f"\nEkstraksi selesai dalam {time.time()-t0:.1f} detik. Total: {len(df_raw)} segmen.")

# --- STEP 1.1: Outlier removal (quantile 0.5% - 99.5%) pada 4 fitur ECG dasar ---
print("\n" + "=" * 75)
print("  STEP 1.1: Pembersihan Outlier Sinyal (Quantile 0.5% - 99.5%)")
before_outlier_df = df_raw.copy()
n_before = len(df_raw)
df_clean = df_raw.copy()
for col in ['bpm_ecg', 'mean_rr_ecg', 'sdnn_ecg', 'rmssd_ecg']:
    lo, hi = df_clean[col].quantile(0.005), df_clean[col].quantile(0.995)
    df_clean = df_clean[df_clean[col].between(lo, hi)]
df_clean = df_clean.reset_index(drop=True)
print(f"[OK] Pembersihan Outlier Selesai: {n_before} -> {len(df_clean)} segmen "
      f"(Dibuang: {n_before - len(df_clean)} segmen noise).")
# plot_outlier_summary(...) -> fig_v1_outlier_removal_summary.png

# --- Rekayasa fitur non-linear/Poincare (rumus verbatim, lihat komentar di atas) ---
eps = 1e-06
df_clean['sd1'] = df_clean['rmssd_ecg'] / np.sqrt(2)
sd2_sq = 2 * df_clean['sdnn_ecg'] ** 2 - 0.5 * df_clean['rmssd_ecg'] ** 2
df_clean['sd2'] = np.sqrt(sd2_sq.clip(lower=0.01))
df_clean['sd1_sd2'] = df_clean['sd1'] / (df_clean['sd2'] + eps)
df_clean['pnn50_proxy'] = (df_clean['rmssd_ecg'] / df_clean['mean_rr_ecg']) * 100
df_clean['rel_rmssd'] = df_clean['rmssd_ecg'] / (df_clean['sdnn_ecg'] + eps)
df_clean['cv_rr'] = df_clean['sdnn_ecg'] / (df_clean['mean_rr_ecg'] + eps)
df_clean['apen_proxy'] = np.log(df_clean['sdnn_ecg'] + eps) / (df_clean['bpm_ecg'] + eps)

# --- STEP 1.2: Visualisasi 1 pasien (Record 100): ECG asli vs PPG simulated ---
#     (fungsi plot_ecg_ppg_sample -> fig_v2_ecg_ppg_sample.png; PTT jitter yang
#      sama, 230ms +/- 8ms, dipakai lagi di sini tapi untuk waveform kontinu
#      demi visualisasi -- bukan hanya level interval)

X = df_clean[FEATURE_COLS].values
y = df_clean['label'].values

print("\n" + "=" * 75)
print("  STEP 2: Robust Scaling & SMOTE Oversampling Balance Check")
scaler = RobustScaler()
X_scaled = scaler.fit_transform(X)
sm = SMOTE(random_state=RANDOM_STATE)
X_res, y_res = sm.fit_resample(X_scaled, y)
# NOTE PENTING: SMOTE dipakai di SELURUH dataset (bukan hanya training fold),
# dan split evaluasi pakai StratifiedKFold BIASA (bukan StratifiedGroupKFold
# per-pasien). Ini beda dari train_lightgbm_multimodal_fusion.py versi
# sekarang & Training_LightGBM.ipynb, yang keduanya sudah benar pakai
# StratifiedGroupKFold + SMOTEENN hanya di training fold untuk mencegah data
# leakage. Artinya metrik 5-fold CV yang dihasilkan skrip versi LAMA ini
# (akurasi/sensitivitas/dst. yang dicetak di STEP 3) BERISIKO bias/leakage
# karena window dari pasien yang sama bisa tersebar di train & test fold.

print("\n" + "=" * 75)
print("  STEP 3: Pelatihan & Evaluasi Model dengan Stratified 5-Fold Cross Validation")
best_lgbm_params = {
    'objective': 'binary', 'metric': 'binary_logloss', 'verbosity': -1,
    'boosting_type': 'gbdt', 'random_state': RANDOM_STATE,
    # NOTE: nilai num_leaves/max_depth/learning_rate/n_estimators/dst. di bawah
    # ini urutannya terverifikasi ADA di bytecode (180, 8, 0.025, 400, 35, 2.0,
    # 1.0, 0.8) tapi pemetaan pasti tiap angka ke tiap key TIDAK saya
    # disassembly instruksi-per-instruksi (di luar skrip 2 fungsi inti di atas),
    # jadi baris di bawah ini adalah estimasi terbaik, bukan jaminan 100% tepat:
    'num_leaves': 180, 'max_depth': 8, 'learning_rate': 0.025,
    'n_estimators': 400, 'min_child_samples': 35,
    'reg_alpha': 2.0, 'reg_lambda': 1.0, 'feature_fraction': 0.8,
}
skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
# ... training 5-fold, hitung ROC-AUC/akurasi/sensitivitas/spesifisitas/presisi/
#     F1/Youden-J threshold, simpan confusion matrix + ROC curve + feature
#     importance + dashboard (fig_v9_multimodal_*.png) ...

print("\n" + "=" * 75)
print("  STEP 4: Konversi Model ke C (m2cgen) & Ukuran File Deployment ESP32")
# code_c = m2c.export_to_c(clf) -> lgbm_aritmia_model.c
# header scaler_params.h (verbatim dari bytecode) mendokumentasikan:
#   "Fusion ECG+PPG Multimodal (15 Fitur)"
#   [0]  bpm_ecg       = 60000/mean_rr_ecg
#   [1]  mean_rr_ecg   = R-R interval ECG (ms)
#   [2]  sdnn_ecg      = SDNN ECG (ms)
#   [3]  rmssd_ecg     = RMSSD ECG (ms)
#   [4]  bpm_ppg       = 60000/mean_pp_ppg
#   [5]  mean_pp_ppg   = P-P interval PPG (ms)
#   [6]  sdnn_ppg      = SDNN PPG (ms)
#   [7]  rmssd_ppg     = RMSSD PPG (ms)
#   [8]  sd1           = rmssd_ecg/sqrt(2)
#   [9]  sd2           = sqrt(2*sdnn^2 - 0.5*rmssd^2)
#   [10] sd1_sd2       = sd1 / sd2
#   [11] pnn50_proxy   = (rmssd_ecg / mean_rr_ecg) * 100
#   [12] rel_rmssd     = rmssd_ecg / sdnn_ecg
#   [13] cv_rr         = sdnn_ecg / mean_rr_ecg
#   [14] apen_proxy    = log(sdnn_ecg + eps) / (bpm_ecg + eps)
#
# print(...)
#   "Total Fitur Input Multimodal : 15 Fitur (4 ECG + 4 PPG + 7 Non-Linear/Poincare)"
#   "Ukuran RAM ESP32 Dibutuhkan  : < 45 KB (Sangat Ringan & Cepat < 1ms Inferensi)"
print("  PELATIHAN & INTEGRASI DEPLOYMENT SELESAI DENGAN SUKSES!")
