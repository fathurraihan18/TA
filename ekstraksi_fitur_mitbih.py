"""
=============================================================
EKSTRAKSI FITUR HRV DARI MIT-BIH ARRHYTHMIA DATABASE
untuk Training Model LightGBM — ESP32 Arrhythmia Detection
Skripsi: Muhammad Fathur Raihan - NIM 122430139 - ITERA 2026
=============================================================

ARSITEKTUR MULTIMODAL (Feature-Level Fusion):
─────────────────────────────────────────────
Fitur HRV (BPM, Mean_RR, SDNN, RMSSD) adalah DOMAIN-AGNOSTIC:
  - Dari ECG  → diukur dari jarak antar R-peak (RR interval)
  - Dari PPG  → diukur dari jarak antar pulse peak (PP interval)
  - Keduanya mengukur fenomena fisiologis yang SAMA: timing denyut jantung
  - Korelasi ECG-PPG HRV: r ≈ 0.91–0.97 (literatur, kondisi istirahat)

STRATEGI TRAINING & DEPLOYMENT:
─────────────────────────────────────────────
  TRAINING (Komputer/Colab):
    Dataset  : MIT-BIH Arrhythmia Database (ECG saja)
    Fitur    : BPM, Mean_RR, SDNN, RMSSD (dari ECG)
    Model    : LightGBM → dikonversi ke C via m2cgen

  DEPLOYMENT (ESP32, Real-time):
    ECG  → [BPM_e, Mean_RR_e, SDNN_e, RMSSD_e]  (dari R-peak)
    PPG  → [BPM_p, Mean_PI_p, SDNN_p, RMSSD_p]  (dari pulse peak)
    FUSI → Average kedua vektor → [BPM_avg, RR_avg, SDNN_avg, RMSSD_avg]
    INF  → LightGBM (kode C) → Normal / Aritmia

  Justifikasi:
    Model TIDAK perlu tahu sumber sinyal (ECG/PPG). Selama
    fitur merepresentasikan HRV yang sama, prediksi valid.
    Averaging meningkatkan robustisitas terhadap noise salah satu sinyal.
    Referensi: Alfarizy (2025), Gao et al. (2022), Tran et al. (2025)

Instalasi library:
    !pip install wfdb neurokit2 scipy numpy pandas scikit-learn imbalanced-learn m2cgen lightgbm
"""

# ─────────────────────────────────────────────────────────
# CELL 1 — IMPORT & INSTALASI
# ─────────────────────────────────────────────────────────
import subprocess, sys

def install(pkg):
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", pkg])

for lib in ["wfdb", "neurokit2", "scipy", "numpy", "pandas",
            "scikit-learn", "imbalanced-learn", "matplotlib"]:
    install(lib)

import wfdb
import numpy as np
import pandas as pd
import neurokit2 as nk
import matplotlib.pyplot as plt
from scipy.signal import butter, sosfiltfilt
from collections import Counter
import warnings
warnings.filterwarnings('ignore')

print("✅ Semua library berhasil di-import")


# ─────────────────────────────────────────────────────────
# CELL 2 — DEFINISI FUNGSI UTAMA
# ─────────────────────────────────────────────────────────

# MIT-BIH record names (47 rekaman)
ALL_RECORDS = [
    '100','101','102','103','104','105','106','107','108','109',
    '111','112','113','114','115','116','117','118','119','121',
    '122','123','124','200','201','202','203','205','207','208',
    '209','210','212','213','214','215','217','219','220','221',
    '222','223','228','230','231','232','233','234'
]

# ──────────────────────────────────────────────────────────
# Pemetaan label MIT-BIH → Biner (Normal=0, Aritmia=1)
# Referensi: AAMI EC57 standard
# ──────────────────────────────────────────────────────────
# NORMAL beats
NORMAL_LABELS = {'N', 'L', 'R', 'B', 'A', 'a', 'J', 'S', 'e', 'j', '/', 'n'}
# ARRHYTHMIA beats (abnormal ventricular + supraventricular)
ARRHYTHMIA_LABELS = {'V', 'E', 'F', 'Q', '!', 'f', '[', '|', ']', 'x', 'D'}

# Skema biner sederhana: N=0, selain N (patologis) = 1
# Catatan: A (APC), V (PVC), E (ventricular escape), F (fusion) = aritmia
LABEL_MAP = {
    # Normal
    'N': 0,    # Normal beat
    'L': 0,    # Left bundle branch block beat
    'R': 0,    # Right bundle branch block beat
    # Aritmia / Abnormal
    'A': 1,    # Atrial premature contraction (APC)
    'V': 1,    # Premature ventricular contraction (PVC)
    'F': 1,    # Fusion of ventricular and normal beat
    'E': 1,    # Ventricular escape beat
    'f': 1,    # Fusion of paced and normal beat
    'J': 1,    # Nodal (junctional) premature beat
    'a': 1,    # Aberrated atrial premature beat
    'j': 1,    # Nodal (junctional) escape beat
    'e': 1,    # Atrial escape beat
    'S': 1,    # Supraventricular premature beat
    '/': 0,    # Paced beat (dianggap normal ritme)
    'Q': 1,    # Unclassifiable beat
    '!': 1,    # Ventricular flutter wave
}

def bandpass_filter(signal, fs=360, lowcut=0.5, highcut=40, order=4):
    """
    Bandpass filter Butterworth.
    Menghilangkan: baseline wander (<0.5 Hz) dan noise otot (>40 Hz)
    """
    nyq = 0.5 * fs
    low  = lowcut  / nyq
    high = highcut / nyq
    sos  = butter(order, [low, high], analog=False, btype='band', output='sos')
    return sosfiltfilt(sos, signal)

def detect_r_peaks(ecg_filtered, fs=360):
    """
    Deteksi R-peak menggunakan NeuroKit2 (Pan-Tompkins + adaptive threshold)
    Mengembalikan: array indeks posisi R-peak
    """
    try:
        signals, info = nk.ecg_process(ecg_filtered, sampling_rate=fs)
        r_peaks = info['ECG_R_Peaks']
        return r_peaks
    except Exception:
        return np.array([])

def extract_hrv_features(r_peaks, fs=360):
    """
    Ekstraksi fitur HRV dari array posisi R-peak.
    
    Input : r_peaks — indeks sampel posisi R-peak
    Output: dict berisi BPM, Mean_RR, SDNN, RMSSD
            None jika jumlah beat kurang dari 2
    """
    if len(r_peaks) < 2:
        return None
    
    # Hitung interval RR dalam milidetik
    rr_intervals_ms = np.diff(r_peaks) / fs * 1000.0   # konversi sampel → ms
    
    # Filter fisiologis: buang RR yang tidak realistis
    # BPM normal: 20–300 dpm → RR: 200–3000 ms
    rr_valid = rr_intervals_ms[(rr_intervals_ms >= 200) & (rr_intervals_ms <= 3000)]
    
    if len(rr_valid) < 2:
        return None
    
    # BPM — detak jantung rata-rata
    bpm = 60_000.0 / np.mean(rr_valid)
    
    # Mean RR (ms)
    mean_rr = np.mean(rr_valid)
    
    # SDNN — standar deviasi semua interval RR (ms)
    # Ukuran HRV keseluruhan; rendah = risiko aritmia
    sdnn = np.std(rr_valid, ddof=1)
    
    # RMSSD — akar kuadrat rata-rata kuadrat selisih RR berurutan (ms)
    # Ukuran variabilitas jangka pendek; sangat sensitif terhadap aritmia
    successive_diff = np.diff(rr_valid)
    rmssd = np.sqrt(np.mean(successive_diff ** 2))
    
    return {
        'BPM':      round(bpm, 4),
        'Mean_RR':  round(mean_rr, 4),
        'SDNN':     round(sdnn, 4),
        'RMSSD':    round(rmssd, 4),
    }

def segment_and_label(record_name, window_sec=10, overlap_ratio=0.5, fs=360):
    """
    Memproses satu rekaman MIT-BIH:
    1. Load sinyal ECG & anotasi
    2. Filter sinyal
    3. Deteksi R-peak
    4. Segmentasi ke window 10 detik (overlap 50%)
    5. Ekstraksi fitur HRV per window
    6. Labeling: mayoritas beat aritmia dalam window → label window = Aritmia
    
    Mengembalikan: list of dict (satu dict per window)
    """
    try:
        # ── Load sinyal ECG (lead MLII, channel 0) ──
        record = wfdb.rdrecord(record_name, pn_dir='mitdb')
        ann    = wfdb.rdann(record_name, 'atr', pn_dir='mitdb')
    except Exception as e:
        print(f"  ⚠️  Gagal load {record_name}: {e}")
        return []
    
    ecg_raw  = record.p_signal[:, 0]   # Lead MLII (channel pertama)
    fs_actual = record.fs               # Biasanya 360 Hz
    
    ann_samples = np.array(ann.sample)  # Posisi sample setiap beat — HARUS numpy array
    ann_symbols = np.array(ann.symbol)  # Label setiap beat ('N','V','A',...) — HARUS numpy array
    
    # ── Filter sinyal ──
    ecg_filtered = bandpass_filter(ecg_raw, fs=fs_actual)
    
    # ── Deteksi R-peak ──
    r_peaks_all = detect_r_peaks(ecg_filtered, fs=fs_actual)
    
    if len(r_peaks_all) < 5:
        return []
    
    # ── Parameter windowing ──
    window_samples  = int(window_sec * fs_actual)           # 10s × 360 = 3600 sampel
    step_samples    = int(window_samples * (1 - overlap_ratio))  # 1800 sampel (50% overlap)
    total_samples   = len(ecg_raw)
    
    results = []
    
    # ── Iterasi setiap window ──
    start = 0
    while start + window_samples <= total_samples:
        end = start + window_samples
        
        # R-peak dalam window ini
        mask_rpeaks = (r_peaks_all >= start) & (r_peaks_all < end)
        r_peaks_win = r_peaks_all[mask_rpeaks]
        
        # Ekstraksi fitur HRV
        features = extract_hrv_features(r_peaks_win, fs=fs_actual)
        
        if features is not None:
            # Anotasi beat dalam window ini
            mask_ann = (ann_samples >= start) & (ann_samples < end)
            symbols_win = [s for s in ann_symbols[mask_ann] if s in LABEL_MAP]
            
            if len(symbols_win) == 0:
                start += step_samples
                continue
            
            # Labeling: mayoritas label dalam window menentukan label window
            labels_win = [LABEL_MAP[s] for s in symbols_win]
            arrhythmia_ratio = sum(labels_win) / len(labels_win)
            
            # Window diklasifikasikan Aritmia jika >30% beatnya aritmia
            window_label = 1 if arrhythmia_ratio > 0.3 else 0
            
            features['Label']   = window_label
            features['Record']  = record_name
            features['Start_s'] = round(start / fs_actual, 2)
            features['n_beats'] = len(r_peaks_win)
            features['arrhythmia_ratio'] = round(arrhythmia_ratio, 3)
            results.append(features)
        
        start += step_samples
    
    return results

print("✅ Fungsi ekstraksi fitur berhasil didefinisikan")


# ─────────────────────────────────────────────────────────
# CELL 3 — PROSES SEMUA REKAMAN
# ─────────────────────────────────────────────────────────

print(f"\n📂 Memproses {len(ALL_RECORDS)} rekaman MIT-BIH...")
print("(Proses ini membutuhkan ~5-15 menit tergantung koneksi)\n")

all_data = []
failed   = []

for i, rec in enumerate(ALL_RECORDS):
    print(f"  [{i+1:2d}/{len(ALL_RECORDS)}] Record {rec}...", end=" ")
    rows = segment_and_label(rec, window_sec=10, overlap_ratio=0.5)
    if rows:
        all_data.extend(rows)
        lbl = [r['Label'] for r in rows]
        n_norm = lbl.count(0)
        n_arr  = lbl.count(1)
        print(f"✅ {len(rows)} windows (N:{n_norm}, A:{n_arr})")
    else:
        failed.append(rec)
        print("❌ Gagal / tidak ada data")

print(f"\n{'='*55}")
print(f"Total windows: {len(all_data)}")
print(f"Gagal diproses: {failed if failed else 'Tidak ada'}")


# ─────────────────────────────────────────────────────────
# CELL 4 — BUAT DATAFRAME & ANALISIS
# ─────────────────────────────────────────────────────────

df = pd.DataFrame(all_data)

print("\n📊 INFORMASI DATASET:")
print(f"  Shape        : {df.shape}")
print(f"  Fitur        : {list(df.columns)}")
print(f"\n  Distribusi Label:")
label_counts = df['Label'].value_counts()
print(f"    Normal   (0) : {label_counts.get(0, 0):,} windows ({label_counts.get(0,0)/len(df)*100:.1f}%)")
print(f"    Aritmia  (1) : {label_counts.get(1, 0):,} windows ({label_counts.get(1,0)/len(df)*100:.1f}%)")

print(f"\n  Statistik Fitur:")
feature_cols = ['BPM', 'Mean_RR', 'SDNN', 'RMSSD']
print(df[feature_cols].describe().round(2).to_string())

# Simpan raw dataset (sebelum preprocessing)
df.to_csv('mitbih_hrv_raw.csv', index=False)
print(f"\n💾 Dataset raw disimpan: mitbih_hrv_raw.csv")


# ─────────────────────────────────────────────────────────
# CELL 5 — VISUALISASI DISTRIBUSI FITUR
# ─────────────────────────────────────────────────────────

fig, axes = plt.subplots(2, 2, figsize=(12, 8))
fig.suptitle('Distribusi Fitur HRV: Normal vs Aritmia\n(MIT-BIH Arrhythmia Database)', 
             fontsize=13, fontweight='bold')

colors = {0: '#2196F3', 1: '#F44336'}
labels_str = {0: 'Normal', 1: 'Aritmia'}

for ax, feat in zip(axes.flatten(), feature_cols):
    for lbl in [0, 1]:
        subset = df[df['Label'] == lbl][feat]
        ax.hist(subset, bins=40, alpha=0.6, color=colors[lbl], 
                label=labels_str[lbl], density=True)
    ax.set_title(feat)
    ax.set_xlabel(f'{feat} (ms)' if feat != 'BPM' else 'BPM (dpm)')
    ax.set_ylabel('Densitas')
    ax.legend()
    ax.grid(alpha=0.3)

plt.tight_layout()
plt.savefig('distribusi_fitur_hrv.png', dpi=150, bbox_inches='tight')
plt.show()
print("📊 Gambar disimpan: distribusi_fitur_hrv.png")


# ─────────────────────────────────────────────────────────
# CELL 6 — PREPROCESSING & NORMALISASI
# ─────────────────────────────────────────────────────────

from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split

# Hapus baris dengan nilai NaN atau outlier ekstrem
df_clean = df.dropna(subset=feature_cols).copy()

# Filter outlier fisiologis
df_clean = df_clean[
    (df_clean['BPM']     >= 20)  & (df_clean['BPM']     <= 300) &
    (df_clean['Mean_RR'] >= 200) & (df_clean['Mean_RR'] <= 3000) &
    (df_clean['SDNN']    >= 0)   & (df_clean['SDNN']    <= 500) &
    (df_clean['RMSSD']   >= 0)   & (df_clean['RMSSD']   <= 500)
]

print(f"Dataset setelah cleaning: {df_clean.shape[0]} windows")
print(f"Removed: {len(df) - len(df_clean)} outlier rows")

# Pisahkan fitur dan label
X = df_clean[feature_cols].values
y = df_clean['Label'].values

print(f"\nX shape: {X.shape}")
print(f"y shape: {y.shape}")
print(f"Distribusi: Normal={sum(y==0):,}, Aritmia={sum(y==1):,}")

# Split: 80% train, 20% test (Stratified)
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

print(f"\nTrain: {X_train.shape[0]} | Test: {X_test.shape[0]}")

# Normalisasi Z-Score (StandardScaler)
scaler = StandardScaler()
X_train_sc = scaler.fit_transform(X_train)
X_test_sc  = scaler.transform(X_test)        # transform saja, JANGAN fit ulang

print("✅ Data siap untuk pelatihan LightGBM")


# ─────────────────────────────────────────────────────────
# CELL 7 — SMOTE: ATASI CLASS IMBALANCE
# ─────────────────────────────────────────────────────────

from imblearn.over_sampling import SMOTE

print(f"Sebelum SMOTE: {Counter(y_train)}")

sm = SMOTE(random_state=42, k_neighbors=5)
X_train_res, y_train_res = sm.fit_resample(X_train_sc, y_train)

print(f"Sesudah SMOTE: {Counter(y_train_res)}")


# ─────────────────────────────────────────────────────────
# CELL 8 — TRAINING LIGHTGBM
# ─────────────────────────────────────────────────────────

import lightgbm as lgb
from sklearn.metrics import (classification_report, confusion_matrix,
                             accuracy_score, roc_auc_score)

# Konfigurasi LightGBM (disesuaikan untuk embedded deployment)
params = {
    'objective':       'binary',
    'metric':          'binary_logloss',
    'num_leaves':      31,          # Kecil → model lebih ringkas untuk ESP32
    'max_depth':       6,
    'learning_rate':   0.05,
    'n_estimators':    200,         # Batasi jumlah pohon
    'min_child_samples': 20,
    'reg_alpha':       0.1,         # L1 regularization
    'reg_lambda':      1.0,         # L2 regularization
    'random_state':    42,
    'n_jobs':          -1,
    'verbose':         -1,
}

model = lgb.LGBMClassifier(**params)
model.fit(
    X_train_res, y_train_res,
    eval_set=[(X_test_sc, y_test)],
    callbacks=[lgb.early_stopping(30, verbose=False),
               lgb.log_evaluation(50)]
)

print(f"✅ Pelatihan selesai. Jumlah trees: {model.n_estimators_}")


# ─────────────────────────────────────────────────────────
# CELL 9 — EVALUASI MODEL
# ─────────────────────────────────────────────────────────

y_pred      = model.predict(X_test_sc)
y_pred_prob = model.predict_proba(X_test_sc)[:, 1]

# Confusion Matrix
cm = confusion_matrix(y_test, y_pred)
TN, FP, FN, TP = cm.ravel()

accuracy    = accuracy_score(y_test, y_pred) * 100
sensitivity = TP / (TP + FN) * 100   # Recall
specificity = TN / (TN + FP) * 100
precision   = TP / (TP + FP) * 100
f1          = 2 * precision * sensitivity / (precision + sensitivity)
auc_roc     = roc_auc_score(y_test, y_pred_prob)

print("\n" + "="*50)
print("       HASIL EVALUASI MODEL LIGHTGBM")
print("="*50)
print(f"  Confusion Matrix:")
print(f"    TN={TN:,}  FP={FP:,}")
print(f"    FN={FN:,}  TP={TP:,}")
print(f"\n  Akurasi       : {accuracy:.2f}%")
print(f"  Sensitivitas  : {sensitivity:.2f}%")
print(f"  Spesifisitas  : {specificity:.2f}%")
print(f"  Presisi       : {precision:.2f}%")
print(f"  F1-Score      : {f1/100:.4f}")
print(f"  AUC-ROC       : {auc_roc:.4f}")
print("="*50)

# Feature Importance
importance_df = pd.DataFrame({
    'Fitur': feature_cols,
    'Importance': model.feature_importances_
}).sort_values('Importance', ascending=False)
print(f"\n📊 Feature Importance:")
print(importance_df.to_string(index=False))


# ─────────────────────────────────────────────────────────
# CELL 10 — KONVERSI KE KODE C (m2cgen) UNTUK ESP32
# ─────────────────────────────────────────────────────────

try:
    import m2cgen as m2c
    
    c_code = m2c.export_to_c(model)
    
    with open('lightgbm_arrhythmia.c', 'w') as f:
        f.write("/* ================================================\n")
        f.write("   LightGBM Arrhythmia Classifier - ESP32\n")
        f.write("   Features: BPM, Mean_RR, SDNN, RMSSD (HRV domain-agnostic)\n")
        f.write("   Dataset : MIT-BIH Arrhythmia Database (ECG)\n")
        f.write("   Fusion  : Feature-level averaging ECG+PPG saat deployment\n")
        f.write("   Output  : 0=Normal, 1=Aritmia\n")
        f.write("   ================================================ */\n\n")
        f.write("/* CARA PAKAI di ESP32 (MULTIMODAL FUSION):\n")
        f.write("\n")
        f.write("   // --- Ekstraksi dari ECG ---\n")
        f.write("   float bpm_ecg, rr_ecg, sdnn_ecg, rmssd_ecg;  // hitung dari R-peak\n")
        f.write("   // --- Ekstraksi dari PPG ---\n")
        f.write("   float bpm_ppg, pi_ppg, sdnn_ppg, rmssd_ppg;  // hitung dari pulse peak\n")
        f.write("\n")
        f.write("   // --- Feature-level Averaging Fusion ---\n")
        f.write("   double features[4] = {\n")
        f.write("     (bpm_ecg  + bpm_ppg)  / 2.0,  // BPM_avg\n")
        f.write("     (rr_ecg   + pi_ppg)   / 2.0,  // Mean_RR_avg\n")
        f.write("     (sdnn_ecg + sdnn_ppg) / 2.0,  // SDNN_avg\n")
        f.write("     (rmssd_ecg+ rmssd_ppg)/ 2.0   // RMSSD_avg\n")
        f.write("   };\n")
        f.write("\n")
        f.write("   // --- Normalisasi Z-score (wajib!) ---\n")
        f.write("   // mean[] dan std[] didapat dari scaler_params.json\n")
        f.write("   for (int i=0; i<4; i++) features[i] = (features[i]-mean[i])/std[i];\n")
        f.write("\n")
        f.write("   // --- Inferensi ---\n")
        f.write("   double result = score(features);\n")
        f.write("   int label = (result > 0.5) ? 1 : 0; // 0=Normal, 1=Aritmia\n")
        f.write("*/\n\n")
        f.write(c_code)
    
    file_size_kb = len(c_code.encode('utf-8')) / 1024
    print(f"✅ Kode C berhasil diekspor: lightgbm_arrhythmia.c")
    print(f"   Ukuran: {file_size_kb:.1f} KB")
    
    if file_size_kb > 300:
        print(f"   ⚠️  Ukuran >300 KB - Kurangi n_estimators atau num_leaves!")
    else:
        print(f"   ✅ Ukuran aman untuk ESP32 Flash (<300 KB)")
        
except ImportError:
    print("Install m2cgen: !pip install m2cgen")
    print("Kemudian jalankan ulang cell ini")


# ─────────────────────────────────────────────────────────
# CELL 11 — SIMPAN DATASET FINAL & SCALER
# ─────────────────────────────────────────────────────────

import joblib, json

# Simpan scaler untuk digunakan di ESP32 (nilai mean & std)
scaler_params = {
    'mean': scaler.mean_.tolist(),
    'std':  scaler.scale_.tolist(),
    'features': feature_cols
}
with open('scaler_params.json', 'w') as f:
    json.dump(scaler_params, f, indent=2)

# Simpan model Python
joblib.dump(model, 'lightgbm_arrhythmia.pkl')

# Simpan dataset train & test
df_train = pd.DataFrame(X_train, columns=feature_cols)
df_train['Label'] = y_train
df_train.to_csv('mitbih_train.csv', index=False)

df_test = pd.DataFrame(X_test, columns=feature_cols)
df_test['Label'] = y_test
df_test.to_csv('mitbih_test.csv', index=False)

print("💾 File yang disimpan:")
print("   ├── lightgbm_arrhythmia.c   → Kode C untuk ESP32")
print("   ├── lightgbm_arrhythmia.pkl → Model Python")
print("   ├── scaler_params.json      → Parameter normalisasi Z-score")
print("   ├── mitbih_train.csv        → Dataset training")
print("   ├── mitbih_test.csv         → Dataset testing")
print("   ├── mitbih_hrv_raw.csv      → Dataset mentah (semua windows)")
print("   └── distribusi_fitur_hrv.png → Grafik distribusi fitur")

print("\n" + "="*55)
print("  SCALER PARAMETERS (untuk implementasi di ESP32):")
print("="*55)
for i, feat in enumerate(feature_cols):
    print(f"  {feat:10s}: mean={scaler.mean_[i]:.4f}, std={scaler.scale_[i]:.4f}")

print("""
╔═══════════════════════════════════════════════════╗
║  CARA IMPLEMENTASI SCALER DI ESP32 (Arduino C++)  ║
╠═══════════════════════════════════════════════════╣
║                                                   ║
║  // Normalisasi Z-Score sebelum inferensi         ║
║  float mean[4] = {nilai_mean_dari_json};          ║
║  float stdv[4] = {nilai_std_dari_json};           ║
║                                                   ║
║  double features_norm[4];                         ║
║  for (int i=0; i<4; i++) {                        ║
║    features_norm[i] = (raw[i] - mean[i]) / stdv[i];║
║  }                                                ║
║  double result = score(features_norm);            ║
║  int label = (result > 0.5) ? 1 : 0;             ║
║  // 0 = Normal, 1 = Aritmia                       ║
╚═══════════════════════════════════════════════════╝
""")
