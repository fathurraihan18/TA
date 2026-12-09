"""
========================================================================================
GENERATOR 100 SAMPEL UJI KONSISTENSI OFFLINE (PYTHON vs C ESP32)
Mengacu pada BAB III Sub-bab 3.6.9 A (Pengujian Offline Validasi Konsistensi Konversi Model)
Tugas Akhir: Muhammad Fathur Raihan - NIM 122430139 - ITERA 2026
========================================================================================
Fungsi skrip ini:
1. Memuat model LightGBM dan RobustScaler terbaru dari deployment_bundle.joblib.
2. Memilih 100 sampel data uji acak representatif (50 Normal, 50 Aritmia) dari MIT-BIH.
3. Menghitung probabilitas dan prediksi di Python.
4. Mengekspor sampel tersebut ke dalam:
   - 'test_samples_100.h' (Header C siap compile langsung di ESP32)
   - 'test_samples_100.csv' (Tabel acuan verifikasi untuk Bab IV Tugas Akhir)
========================================================================================
"""

import os, sys, joblib
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
import numpy as np
import pandas as pd

BASE_DIR   = r"D:\ITERA 2026\TA"
OUT_MODEL  = os.path.join(BASE_DIR, "saved_models", "Deployment_Model")
CSV_CACHE  = os.path.join(BASE_DIR, "output_preprocessing", "ecg_hrv_morph_v2_features.csv")
BUNDLE_PKL = os.path.join(OUT_MODEL, "deployment_bundle.joblib")

if not os.path.exists(BUNDLE_PKL):
    raise FileNotFoundError(f"Bundle model tidak ditemukan: {BUNDLE_PKL}. Jalankan train_lightgbm_multimodal_fusion.py terlebih dahulu.")

bundle = joblib.load(BUNDLE_PKL)
clf         = bundle['model']
scaler      = bundle['scaler']
features    = bundle['features']
opt_thr     = bundle['threshold']

df = pd.read_csv(CSV_CACHE)
for col in ['bpm', 'mean_rr', 'sdnn', 'rmssd', 'r_amp_mean', 'qrs_width_mean', 'st_level_mean']:
    lo = df[col].quantile(0.005)
    hi = df[col].quantile(0.995)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)

df['sd1']         = df['rmssd'] / np.sqrt(2)
sd2_sq            = 2 * df['sdnn']**2 - 0.5 * df['rmssd']**2
df['sd2']         = np.sqrt(sd2_sq.clip(lower=0.01))
df['sd1_sd2']     = df['sd1'] / (df['sd2'] + 1e-6)
df['rel_rmssd']   = df['rmssd'] / (df['sdnn'] + 1e-6)
df['cv_rr']       = df['sdnn'] / (df['mean_rr'] + 1e-6)

# Ambil 50 sampel Normal (0) dan 50 sampel Aritmia (1) secara acak deterministik
np.random.seed(42)
df_norm = df[df['label'] == 0].sample(n=50, random_state=42)
df_arrh = df[df['label'] == 1].sample(n=50, random_state=42)
df_100  = pd.concat([df_norm, df_arrh]).sample(frac=1.0, random_state=42).reset_index(drop=True)

X_100_raw = df_100[features].values
y_100_gt  = df_100['label'].values

# Hitung inferensi di Python
X_100_scaled = scaler.transform(X_100_raw)
probs_py = clf.predict_proba(X_100_scaled)[:, 1]
preds_py = (probs_py >= opt_thr).astype(int)

# 1. Simpan CSV Acuan
df_export = df_100[features].copy()
df_export['ground_truth']   = y_100_gt
df_export['prob_python']    = np.round(probs_py, 6)
df_export['pred_python']    = preds_py
csv_out = os.path.join(OUT_MODEL, "test_samples_100.csv")
df_export.to_csv(csv_out, index=True)
print(f"✅ Tabel 100 sampel acuan tersimpan di: {csv_out}")

# 2. Generate Header C (test_samples_100.h)
header_path = os.path.join(OUT_MODEL, "test_samples_100.h")
with open(header_path, "w", encoding="utf-8") as f:
    f.write("/**\n")
    f.write(" * test_samples_100.h — Dataset Verifikasi Konsistensi Python vs C ESP32\n")
    f.write(" * Berdasarkan Standar Bab III Sub-bab 3.6.9.A Tugas Akhir\n")
    f.write(f" * Decision Threshold: {opt_thr:.6f}\n")
    f.write(" */\n\n")
    f.write("#ifndef TEST_SAMPLES_100_H\n")
    f.write("#define TEST_SAMPLES_100_H\n\n")
    f.write("#define NUM_TEST_SAMPLES 100\n")
    f.write(f"#define NUM_FEATURES     {len(features)}\n\n")
    
    # Raw samples array
    f.write("// 100 Sampel Fitur Mentah (Sebelum RobustScaler)\n")
    f.write("static const double TEST_SAMPLES_RAW[NUM_TEST_SAMPLES][NUM_FEATURES] = {\n")
    for i, row in enumerate(X_100_raw):
        row_str = ", ".join([f"{v:.6f}" for v in row])
        f.write(f"    {{ {row_str} }}{',' if i < len(X_100_raw)-1 else ''} // Sampel {i+1}\n")
    f.write("};\n\n")
    
    # Ground truth labels
    gt_str = ", ".join(map(str, y_100_gt))
    f.write("// Ground Truth Label Aktual (0 = Normal, 1 = Aritmia)\n")
    f.write(f"static const int GROUND_TRUTH[NUM_TEST_SAMPLES] = {{\n    {gt_str}\n}};\n\n")
    
    # Python Predicted Probabilities
    prob_str = ", ".join([f"{p:.6f}" for p in probs_py])
    f.write("// Probabilitas Inferensi Python (predict_proba[:, 1])\n")
    f.write(f"static const double PYTHON_PROB[NUM_TEST_SAMPLES] = {{\n    {prob_str}\n}};\n\n")
    
    # Python Binary Predictions
    pred_str = ", ".join(map(str, preds_py))
    f.write("// Prediksi Biner Python (1 = Aritmia jika Prob >= Threshold)\n")
    f.write(f"static const int PYTHON_PRED[NUM_TEST_SAMPLES] = {{\n    {pred_str}\n}};\n\n")
    
    f.write("#endif // TEST_SAMPLES_100_H\n")

print(f"✅ Header C 100 sampel tersimpan di   : {header_path}")
print(f"   • Total Sampel  : 100 (50 Normal, 50 Aritmia)")
print(f"   • Akurasi Python: {np.mean(preds_py == y_100_gt)*100:.2f}%")
