"""
========================================================================================
GENERATOR 100 SAMPEL UJI KONSISTENSI OFFLINE (PYTHON vs C ESP32) -- MODEL ECG+PPG MULTIMODAL
Mengacu pada BAB III Sub-bab 3.6.9 A (Pengujian Offline Validasi Konsistensi Konversi Model)
Tugas Akhir: Muhammad Fathur Raihan - NIM 122430139 - ITERA 2026
========================================================================================
Versi MULTIMODAL dari export_100_test_samples.py (yang lama hanya utk model 16-fitur
ECG-only saved_models/Deployment_Model). Skrip ini generik terhadap JUMLAH & DAFTAR fitur
-- selalu mengikuti `bundle['features']` dari deployment_bundle.joblib (mis. 8 fitur hasil
seleksi STEP 4B train_lightgbm_multimodal_STRUCTURED.py: cv_rr, r_amp_mean, qrs_width_mean,
qrs_width_std, st_level_mean, st_level_std, bpm_ppg, rmssd_ppg -- ATAU 20 fitur penuh jika
RUN_FEATURE_SELECTION=False saat training), jadi TIDAK perlu diubah manual kalau susunan
fitur berubah lagi di re-run berikutnya.

Fungsi skrip ini:
1. Memuat model LightGBM + RobustScaler + daftar fitur terpilih dari deployment_bundle.joblib
   (folder saved_models/Deployment_Model_Multimodal).
2. Memuat cache fitur ECG+PPG (ecg_ppg_multimodal_v1_features.csv, hasil STEP 1
   train_lightgbm_multimodal_STRUCTURED.py) & menerapkan pembersihan outlier + fitur
   turunan (sd1, sd2, sd1_sd2, rel_rmssd, cv_rr) IDENTIK dengan STEP 1.1 skrip training.
3. Memilih 100 sampel data uji acak representatif (50 Normal, 50 Aritmia), seed=42 (sama
   spt versi ECG-only lama, supaya konvensi "seed 42 utk sampel uji" konsisten).
4. Menghitung probabilitas & prediksi di Python (scaler + model dari bundle).
5. Mengekspor sampel tsb ke:
   - 'test_samples_100.h'   (header C, langsung siap compile -- ditulis LANGSUNG ke folder
      sketch ECG PPG config/Test_Offline_Consistency_Multimodal, TIDAK perlu disalin manual
      lagi spt versi lama)
   - 'test_samples_100.csv' (tabel acuan verifikasi utk lampiran Bab IV)
========================================================================================
"""
import os, sys, joblib
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
import numpy as np
import pandas as pd

BASE_DIR    = r"D:\ITERA 2026\TA"
MODEL_DIR   = os.path.join(BASE_DIR, "saved_models", "Deployment_Model_Multimodal")
BUNDLE_PKL  = os.path.join(MODEL_DIR, "deployment_bundle.joblib")
CSV_CACHE   = os.path.join(BASE_DIR, "output_preprocessing", "ecg_ppg_multimodal_v1_features.csv")
SKETCH_DIR  = os.path.join(BASE_DIR, "ECG PPG config", "Test_Offline_Consistency_Multimodal")

if not os.path.exists(BUNDLE_PKL):
    raise FileNotFoundError(
        f"Bundle model tidak ditemukan: {BUNDLE_PKL}. Jalankan dulu "
        f"train_lightgbm_multimodal_STRUCTURED.py sampai STEP 6 selesai."
    )
if not os.path.exists(CSV_CACHE):
    raise FileNotFoundError(
        f"Cache fitur tidak ditemukan: {CSV_CACHE}. Jalankan dulu STEP 1 "
        f"train_lightgbm_multimodal_STRUCTURED.py (ekstraksi fitur ECG+PPG)."
    )
os.makedirs(SKETCH_DIR, exist_ok=True)

bundle    = joblib.load(BUNDLE_PKL)
clf       = bundle['model']
scaler    = bundle['scaler']
features  = list(bundle['features'])          # generik -- ikut apa pun hasil training terakhir
opt_thr   = float(bundle['threshold'])
tag       = bundle.get('tag', 'ECG+PPG Multimodal')

print(f"Model dimuat  : {tag}")
print(f"Jumlah fitur  : {len(features)} -> {features}")
print(f"Threshold     : {opt_thr:.6f}")

df = pd.read_csv(CSV_CACHE)

# ---- Outlier removal (IDENTIK STEP 1.1 train_lightgbm_multimodal_STRUCTURED.py) ----
OUTLIER_COLS = ['bpm', 'mean_rr', 'sdnn', 'rmssd', 'r_amp_mean', 'qrs_width_mean',
                'st_level_mean', 'bpm_ppg', 'sdnn_ppg']
for col in OUTLIER_COLS:
    lo, hi = df[col].quantile(0.005), df[col].quantile(0.995)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)

# ---- Fitur turunan (IDENTIK STEP 1.1) ----
df['sd1']       = df['rmssd'] / np.sqrt(2)
sd2_sq          = 2 * df['sdnn'] ** 2 - 0.5 * df['rmssd'] ** 2
df['sd2']       = np.sqrt(sd2_sq.clip(lower=0.01))
df['sd1_sd2']   = df['sd1'] / (df['sd2'] + 1e-6)
df['rel_rmssd'] = df['rmssd'] / (df['sdnn'] + 1e-6)
df['cv_rr']     = df['sdnn'] / (df['mean_rr'] + 1e-6)

missing = [f for f in features if f not in df.columns]
if missing:
    raise KeyError(f"Kolom fitur berikut tidak ada di dataframe setelah fitur turunan: {missing}")

# Ambil 50 sampel Normal (0) dan 50 sampel Aritmia (1) secara acak deterministik
np.random.seed(42)
df_norm = df[df['label'] == 0].sample(n=50, random_state=42)
df_arrh = df[df['label'] == 1].sample(n=50, random_state=42)
df_100  = pd.concat([df_norm, df_arrh]).sample(frac=1.0, random_state=42).reset_index(drop=True)

X_100_raw = df_100[features].values
y_100_gt  = df_100['label'].values

# Hitung inferensi di Python (scaler + model dari bundle, sama persis dgn training)
X_100_scaled = scaler.transform(X_100_raw)
probs_py = clf.predict_proba(X_100_scaled)[:, 1]
preds_py = (probs_py >= opt_thr).astype(int)

# 1. Simpan CSV Acuan
df_export = df_100[features].copy()
df_export['ground_truth'] = y_100_gt
df_export['prob_python']  = np.round(probs_py, 6)
df_export['pred_python']  = preds_py
csv_out = os.path.join(SKETCH_DIR, "test_samples_100.csv")
df_export.to_csv(csv_out, index=True)
print(f"OK - Tabel 100 sampel acuan tersimpan di: {csv_out}")

# 2. Generate Header C (test_samples_100.h) -- LANGSUNG ke folder sketch Arduino
header_path = os.path.join(SKETCH_DIR, "test_samples_100.h")
with open(header_path, "w", encoding="utf-8") as f:
    f.write("/**\n")
    f.write(f" * test_samples_100.h -- Dataset Verifikasi Konsistensi Python vs C ESP32\n")
    f.write(f" * Model: {tag} ({len(features)} fitur) -- Berdasarkan Standar Bab III Sub-bab 3.6.9.A TA\n")
    f.write(f" * Urutan fitur (WAJIB SAMA dgn scaler_params.h di folder ini): {features}\n")
    f.write(f" * Decision Threshold: {opt_thr:.6f}\n")
    f.write(" */\n\n")
    f.write("#ifndef TEST_SAMPLES_100_H\n")
    f.write("#define TEST_SAMPLES_100_H\n\n")
    f.write("#define NUM_TEST_SAMPLES 100\n")
    f.write(f"#define NUM_FEATURES     {len(features)}\n\n")

    f.write("// 100 Sampel Fitur Mentah (Sebelum RobustScaler)\n")
    f.write("static const double TEST_SAMPLES_RAW[NUM_TEST_SAMPLES][NUM_FEATURES] = {\n")
    for i, row in enumerate(X_100_raw):
        row_str = ", ".join([f"{v:.6f}" for v in row])
        f.write(f"    {{ {row_str} }}{',' if i < len(X_100_raw)-1 else ''} // Sampel {i+1}\n")
    f.write("};\n\n")

    gt_str = ", ".join(map(str, y_100_gt))
    f.write("// Ground Truth Label Aktual (0 = Normal, 1 = Aritmia)\n")
    f.write(f"static const int GROUND_TRUTH[NUM_TEST_SAMPLES] = {{\n    {gt_str}\n}};\n\n")

    prob_str = ", ".join([f"{p:.6f}" for p in probs_py])
    f.write("// Probabilitas Inferensi Python (predict_proba[:, 1])\n")
    f.write(f"static const double PYTHON_PROB[NUM_TEST_SAMPLES] = {{\n    {prob_str}\n}};\n\n")

    pred_str = ", ".join(map(str, preds_py))
    f.write("// Prediksi Biner Python (1 = Aritmia jika Prob >= Threshold)\n")
    f.write(f"static const int PYTHON_PRED[NUM_TEST_SAMPLES] = {{\n    {pred_str}\n}};\n\n")

    f.write("#endif // TEST_SAMPLES_100_H\n")

print(f"OK - Header C 100 sampel tersimpan LANGSUNG di sketch: {header_path}")
print(f"   - Total Sampel  : 100 (50 Normal, 50 Aritmia)")
print(f"   - Akurasi Python: {np.mean(preds_py == y_100_gt)*100:.2f}%")
print(f"   - Buka '{SKETCH_DIR}' di Arduino IDE, compile & upload ke ESP32.")
