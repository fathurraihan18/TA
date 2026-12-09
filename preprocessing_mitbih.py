"""
=============================================================================
PREPROCESSING & KLASIFIKASI ARITMIA - MIT-BIH ARRHYTHMIA DATABASE
=============================================================================
Metodologi sesuai Bab 3 Tugas Akhir:
  1. Filtering     : Bandpass Butterworth orde-4 (0.5 - 40 Hz)
  2. Normalisasi   : Z-score normalization per segmen
  3. Segmentasi    : Sliding window 10 detik, overlap 50%
  4. Deteksi R-peak: Algoritma Pan-Tompkins
  5. Ekstraksi Fitur: BPM, Mean RR, SDNN, RMSSD
  6. Pembagian Data: 80/20 + SMOTE oversampling
  7. Validasi      : Stratified 5-Fold Cross Validation
  8. Tuning        : Bayesian Optimization LightGBM
  9. Evaluasi      : Confusion matrix, Accuracy, Sensitivity, Specificity,
                    Precision, F1-Score
=============================================================================
"""

import os
import warnings
warnings.filterwarnings('ignore')

import numpy as np
import pandas as pd
import wfdb
import matplotlib
matplotlib.use('Agg')  # non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
import seaborn as sns

from scipy.signal import butter, filtfilt, find_peaks
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_score
from sklearn.metrics import (confusion_matrix, accuracy_score, classification_report,
                             roc_curve, auc, ConfusionMatrixDisplay)
from sklearn.preprocessing import StandardScaler
from imblearn.over_sampling import SMOTE
from bayes_opt import BayesianOptimization
import lightgbm as lgb
import joblib
import json

# ============================================================
# KONFIGURASI
# ============================================================
DATASET_PATH   = r"d:\ITERA 2026\TA\mit-bih-arrhythmia-database-1.0.0"
OUTPUT_PATH    = r"d:\ITERA 2026\TA\output_preprocessing"
FS             = 360          # Sampling frequency MIT-BIH
LOWCUT         = 0.5          # Hz - low cutoff bandpass
HIGHCUT        = 40.0         # Hz - high cutoff bandpass
FILTER_ORDER   = 4            # Butterworth order
WINDOW_SEC     = 10           # Window duration (detik)
OVERLAP        = 0.5          # 50% overlap
WINDOW_SAMPLES = int(WINDOW_SEC * FS)   # 3600 samples per window
STEP_SAMPLES   = int(WINDOW_SAMPLES * (1 - OVERLAP))  # 1800 samples step

os.makedirs(OUTPUT_PATH, exist_ok=True)
os.makedirs(os.path.join(OUTPUT_PATH, "figures"), exist_ok=True)

# ============================================================
# DAFTAR SEMUA RECORD MIT-BIH
# ============================================================
RECORDS = [
    '100','101','102','103','104','105','106','107','108','109',
    '111','112','113','114','115','116','117','118','119','121',
    '122','123','124','200','201','202','203','205','207','208',
    '209','210','212','213','214','215','217','219','220','221',
    '222','223','228','230','231','232','233','234'
]

# Label aritmia MIT-BIH -> biner (0=Normal, 1=Aritmia)
# N, · = Normal; semua lainnya = Aritmia
NORMAL_BEATS = {'N', '·', 'L', 'R', 'e', 'j'}
ARRHYTHMIA_BEATS = {
    'A', 'a', 'J', 'S', 'V', 'E', 'F',
    '/', 'f', 'Q', '!', 'x', '|', '"', '~',
    '+', '[', ']', 'p', 't', 'u', '`'
}

# ============================================================
# BAGIAN 1: BANDPASS BUTTERWORTH FILTER
# ============================================================
def butterworth_bandpass(lowcut, highcut, fs, order=4):
    """
    Desain filter Butterworth bandpass.
    H(s) = 1 / sqrt(1 + (s/wc)^2n)
    """
    nyq  = 0.5 * fs
    low  = lowcut  / nyq
    high = highcut / nyq
    b, a = butter(order, [low, high], btype='band')
    return b, a

def apply_bandpass_filter(signal, lowcut=LOWCUT, highcut=HIGHCUT, fs=FS, order=FILTER_ORDER):
    """Terapkan Butterworth bandpass filter pada sinyal ECG."""
    b, a = butterworth_bandpass(lowcut, highcut, fs, order)
    filtered = filtfilt(b, a, signal)
    return filtered

# ============================================================
# BAGIAN 2: Z-SCORE NORMALIZATION
# ============================================================
def zscore_normalize(segment):
    """
    z = (x - mu) / sigma
    Normalisasi per segmen agar amplitudo seragam.
    """
    mu    = np.mean(segment)
    sigma = np.std(segment)
    if sigma < 1e-8:
        return segment - mu
    return (segment - mu) / sigma

# ============================================================
# BAGIAN 3: DETEKSI R-PEAK (ALGORITMA PAN-TOMPKINS)
# ============================================================
def pan_tompkins_detector(ecg_filtered, fs=FS):
    """
    Implementasi Pan-Tompkins R-peak detection algorithm.
    Langkah:
      1. Differentiator  : memperkuat kemiringan kompleks QRS
      2. Squaring        : membuat semua nilai positif & menekan noise kecil
      3. Moving average  : menghaluskan sinyal
      4. Adaptive thresholding : deteksi puncak adaptif
    """
    # --- Differentiasi ---
    diff_ecg = np.diff(ecg_filtered)
    
    # --- Squaring ---
    squared = diff_ecg ** 2
    
    # --- Moving window integration (150 ms) ---
    win_size = int(0.15 * fs)
    if win_size < 1:
        win_size = 1
    kernel   = np.ones(win_size) / win_size
    mwi      = np.convolve(squared, kernel, mode='same')
    
    # --- Deteksi puncak dengan adaptive threshold ---
    # Jarak minimum antar R-peak: 200 ms (menghindari deteksi T-wave)
    min_dist = int(0.2 * fs)
    
    # Threshold awal = 50% dari max sinyal MWI
    threshold = 0.5 * np.max(mwi)
    
    peaks, props = find_peaks(mwi, height=threshold, distance=min_dist)
    
    # Jika terlalu sedikit puncak, turunkan threshold
    if len(peaks) < 2:
        threshold = 0.3 * np.max(mwi)
        peaks, props = find_peaks(mwi, height=threshold, distance=min_dist)
    
    # Offset karena diferensiasi menggeser indeks
    peaks = np.clip(peaks + 1, 0, len(ecg_filtered) - 1)
    
    return peaks

# ============================================================
# BAGIAN 4: EKSTRAKSI FITUR
# ============================================================
def extract_features(r_peaks, fs=FS):
    """
    Ekstraksi 4 fitur HRV dari posisi R-peak:
      1. BPM       : Beats Per Minute
      2. Mean RR   : Rata-rata interval RR (ms)
      3. SDNN      : Standar deviasi interval RR (ms)
      4. RMSSD     : Root Mean Square of Successive Differences (ms)
    """
    if len(r_peaks) < 2:
        return None
    
    # Interval RR dalam milidetik
    rr_intervals = np.diff(r_peaks) / fs * 1000.0  # ms
    
    # Filter interval RR yang tidak fisiologis (200-2000 ms = 30-300 bpm)
    rr_intervals = rr_intervals[(rr_intervals >= 200) & (rr_intervals <= 2000)]
    
    if len(rr_intervals) < 1:
        return None
    
    # 1. BPM - Kecepatan detak jantung rata-rata
    bpm = 60000.0 / np.mean(rr_intervals)
    
    # 2. Mean RR - Rata-rata interval antar R-peak
    mean_rr = np.mean(rr_intervals)
    
    # 3. SDNN - Standar deviasi interval RR
    sdnn = np.std(rr_intervals)
    
    # 4. RMSSD - Akar kuadrat rata-rata selisih RR berurutan
    if len(rr_intervals) >= 2:
        successive_diff = np.diff(rr_intervals)
        rmssd = np.sqrt(np.mean(successive_diff ** 2))
    else:
        rmssd = 0.0
    
    return {
        'bpm'    : bpm,
        'mean_rr': mean_rr,
        'sdnn'   : sdnn,
        'rmssd'  : rmssd
    }

# ============================================================
# BAGIAN 5: LABELING SEGMEN (berdasarkan anotasi)
# ============================================================
def get_segment_label(annotations, seg_start, seg_end):
    """
    Tentukan label segmen berdasarkan anotasi beat di dalam jendela.
    Jika ada 1 beat aritmia -> label = 1 (Aritmia)
    Semua beat normal       -> label = 0 (Normal)
    """
    # Cari semua anotasi dalam rentang segmen
    mask  = (annotations.sample >= seg_start) & (annotations.sample < seg_end)
    beats = [annotations.symbol[i] for i in np.where(mask)[0]]
    
    if not beats:
        return None  # Tidak ada beat -> skip
    
    # Jika ada beat aritmia, beri label 1
    for beat in beats:
        if beat in ARRHYTHMIA_BEATS:
            return 1
    
    # Semua beat normal
    return 0

# ============================================================
# BAGIAN 6: PIPELINE UTAMA - PROSES SATU RECORD
# ============================================================
def process_record(record_name, record_path=DATASET_PATH):
    """
    Proses satu record MIT-BIH:
    1. Baca sinyal + anotasi
    2. Filter bandpass
    3. Segmentasi sliding window
    4. Normalisasi Z-score per segmen
    5. Deteksi R-peak Pan-Tompkins
    6. Ekstraksi fitur
    7. Labeling
    """
    try:
        # Baca record
        record  = wfdb.rdrecord(os.path.join(record_path, record_name))
        annot   = wfdb.rdann(os.path.join(record_path, record_name), 'atr')
        
        # Ambil lead MLII (channel 0) 
        ecg_raw = record.p_signal[:, 0].astype(np.float64)
        
        # --- Step 1: Bandpass Filter ---
        ecg_filtered = apply_bandpass_filter(ecg_raw)
        
        # --- Step 2: Segmentasi Sliding Window ---
        features_list = []
        
        n_samples  = len(ecg_filtered)
        seg_starts = range(0, n_samples - WINDOW_SAMPLES + 1, STEP_SAMPLES)
        
        for seg_start in seg_starts:
            seg_end     = seg_start + WINDOW_SAMPLES
            segment_raw = ecg_filtered[seg_start:seg_end]
            
            # --- Step 3: Z-score Normalisasi per segmen ---
            segment_norm = zscore_normalize(segment_raw)
            
            # --- Step 4: Label segmen ---
            label = get_segment_label(annot, seg_start, seg_end)
            if label is None:
                continue
            
            # --- Step 5: Deteksi R-peak (Pan-Tompkins) ---
            r_peaks = pan_tompkins_detector(segment_norm, fs=FS)
            
            if len(r_peaks) < 2:
                continue
            
            # --- Step 6: Ekstraksi Fitur ---
            feats = extract_features(r_peaks, fs=FS)
            if feats is None:
                continue
            
            feats['record'] = record_name
            feats['label']  = label
            features_list.append(feats)
        
        return features_list
    
    except Exception as e:
        print(f"  [SKIP] Record {record_name}: {e}")
        return []

# ============================================================
# VISUALISASI PREPROCESSING (untuk 1 record contoh)
# ============================================================
def visualize_preprocessing(record_name='100', record_path=DATASET_PATH):
    """
    Tampilkan langkah preprocessing secara visual pada satu record.
    """
    print(f"\n[VIZ] Visualisasi preprocessing record {record_name}...")
    
    record  = wfdb.rdrecord(os.path.join(record_path, record_name))
    annot   = wfdb.rdann(os.path.join(record_path, record_name), 'atr')
    ecg_raw = record.p_signal[:, 0].astype(np.float64)
    
    # Ambil 10 detik pertama untuk visualisasi
    seg_len = WINDOW_SAMPLES
    ecg_seg = ecg_raw[:seg_len]
    t       = np.arange(seg_len) / FS  # waktu dalam detik
    
    # Step 1: Filter
    ecg_filt = apply_bandpass_filter(ecg_seg)
    
    # Step 2: Normalisasi
    ecg_norm = zscore_normalize(ecg_filt)
    
    # Step 3: Deteksi R-peak
    r_peaks = pan_tompkins_detector(ecg_norm, fs=FS)
    
    # Plot
    fig = plt.figure(figsize=(16, 12))
    fig.patch.set_facecolor('#0d1117')
    gs  = gridspec.GridSpec(4, 1, hspace=0.5)
    
    colors = {
        'raw'    : '#58a6ff',
        'filt'   : '#3fb950',
        'norm'   : '#d2a8ff',
        'rpeak'  : '#ff7b72',
        'grid'   : '#21262d',
        'text'   : '#c9d1d9',
        'title'  : '#e6edf3'
    }
    
    def style_ax(ax, title, ylabel):
        ax.set_facecolor('#161b22')
        ax.set_title(title, color=colors['title'], fontsize=11, fontweight='bold', pad=8)
        ax.set_ylabel(ylabel, color=colors['text'], fontsize=9)
        ax.set_xlabel('Waktu (detik)', color=colors['text'], fontsize=9)
        ax.tick_params(colors=colors['text'])
        ax.spines['bottom'].set_color(colors['grid'])
        ax.spines['top'].set_color(colors['grid'])
        ax.spines['left'].set_color(colors['grid'])
        ax.spines['right'].set_color(colors['grid'])
        ax.grid(True, alpha=0.15, color=colors['grid'])
        ax.set_xlim([0, WINDOW_SEC])
    
    # --- Plot 1: Raw Signal ---
    ax1 = fig.add_subplot(gs[0])
    ax1.plot(t, ecg_seg, color=colors['raw'], linewidth=0.8, alpha=0.9)
    style_ax(ax1, f'① Sinyal ECG Mentah (Raw) — Record {record_name}', 'Amplitudo (mV)')
    
    # --- Plot 2: Filtered Signal ---
    ax2 = fig.add_subplot(gs[1])
    ax2.plot(t, ecg_filt, color=colors['filt'], linewidth=0.8, alpha=0.9)
    style_ax(ax2, '② Setelah Bandpass Filter Butterworth (0.5–40 Hz, Orde 4)', 'Amplitudo (mV)')
    
    # --- Plot 3: Normalized ---
    ax3 = fig.add_subplot(gs[2])
    ax3.plot(t, ecg_norm, color=colors['norm'], linewidth=0.8, alpha=0.9)
    style_ax(ax3, '③ Setelah Z-Score Normalisasi', 'Z-Score')
    
    # --- Plot 4: R-peak Detection ---
    ax4 = fig.add_subplot(gs[3])
    ax4.plot(t, ecg_norm, color=colors['norm'], linewidth=0.8, alpha=0.8, label='ECG Ternormalisasi')
    if len(r_peaks) > 0:
        valid_peaks = r_peaks[r_peaks < len(ecg_norm)]
        ax4.scatter(valid_peaks / FS, ecg_norm[valid_peaks],
                    color=colors['rpeak'], s=60, zorder=5, label=f'R-peak ({len(valid_peaks)} terdeteksi)')
    style_ax(ax4, f'④ Deteksi R-peak (Pan-Tompkins) — {len(r_peaks)} R-peak dalam {WINDOW_SEC} detik', 'Z-Score')
    ax4.legend(loc='upper right', fontsize=8, facecolor='#161b22',
               edgecolor=colors['grid'], labelcolor=colors['text'])
    
    # Title besar
    fig.suptitle(
        'Pipeline Pra-Pemrosesan Sinyal ECG — MIT-BIH Arrhythmia Database',
        fontsize=14, fontweight='bold', color=colors['title'], y=0.98
    )
    
    out_path = os.path.join(OUTPUT_PATH, "figures", "preprocessing_pipeline.png")
    plt.savefig(out_path, dpi=150, bbox_inches='tight', facecolor=fig.get_facecolor())
    plt.close()
    print(f"  → Gambar disimpan: {out_path}")
    return out_path

# ============================================================
# MAIN - PEMROSESAN SELURUH DATASET
# ============================================================
def main():
    print("=" * 70)
    print("  PIPELINE PRA-PEMROSESAN MIT-BIH ARRHYTHMIA DATABASE")
    print("=" * 70)
    
    # ─── VISUALISASI PREPROCESSING ───
    viz_path = visualize_preprocessing(record_name='100')
    
    # ─── PROSES SEMUA RECORD ───
    print(f"\n[1/9] Memproses {len(RECORDS)} record MIT-BIH...")
    all_features = []
    
    for i, rec in enumerate(RECORDS):
        print(f"  [{i+1:2d}/{len(RECORDS)}] Memproses record {rec}...", end=' ')
        feats = process_record(rec)
        all_features.extend(feats)
        print(f"→ {len(feats)} segmen")
    
    print(f"\n  Total segmen diekstraksi: {len(all_features)}")
    
    # ─── BUAT DATAFRAME ───
    print("\n[2/9] Membuat DataFrame fitur...")
    df = pd.DataFrame(all_features)
    
    print(f"\n  Distribusi label:")
    label_counts = df['label'].value_counts()
    print(f"    Normal  (0): {label_counts.get(0, 0)} segmen")
    print(f"    Aritmia (1): {label_counts.get(1, 0)} segmen")
    print(f"    Rasio   : {label_counts.get(1, 0) / max(label_counts.get(0, 1), 1):.2f}")
    
    # Simpan dataset mentah
    csv_raw = os.path.join(OUTPUT_PATH, "features_raw.csv")
    df.to_csv(csv_raw, index=False)
    print(f"\n  Dataset mentah disimpan: {csv_raw}")
    
    # ─── PLOT DISTRIBUSI FITUR ───
    print("\n[3/9] Visualisasi distribusi fitur...")
    plot_feature_distribution(df)
    
    # ─── PEMBAGIAN FITUR DAN LABEL ───
    X = df[['bpm', 'mean_rr', 'sdnn', 'rmssd']].values
    y = df['label'].values
    
    # ─── PEMBAGIAN TRAIN/TEST 80/20 ───
    print("\n[4/9] Pembagian data train/test (80/20)...")
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )
    print(f"  Train: {len(X_train)} sampel | Test: {len(X_test)} sampel")
    
    # ─── SMOTE OVERSAMPLING ───
    print("\n[5/9] Menerapkan SMOTE pada data train...")
    train_counts = pd.Series(y_train).value_counts()
    print(f"  Sebelum SMOTE -> Normal: {train_counts.get(0, 0)}, Aritmia: {train_counts.get(1, 0)}")
    
    smote = SMOTE(random_state=42)
    X_train_sm, y_train_sm = smote.fit_resample(X_train, y_train)
    
    train_counts_sm = pd.Series(y_train_sm).value_counts()
    print(f"  Setelah SMOTE -> Normal: {train_counts_sm.get(0, 0)}, Aritmia: {train_counts_sm.get(1, 0)}")
    
    # ─── BAYESIAN HYPERPARAMETER TUNING ───
    print("\n[6/9] Bayesian Optimization Hyperparameter LightGBM...")
    
    def lgb_cv_score(num_leaves, max_depth, learning_rate,
                     n_estimators, min_child_samples, reg_lambda):
        """Fungsi objektif untuk Bayesian Optimization."""
        params = {
            'num_leaves'      : int(num_leaves),
            'max_depth'       : int(max_depth),
            'learning_rate'   : learning_rate,
            'n_estimators'    : int(n_estimators),
            'min_child_samples': int(min_child_samples),
            'reg_lambda'      : reg_lambda,
            'reg_alpha'       : 0.0,
            'objective'       : 'binary',
            'metric'          : 'binary_logloss',
            'verbosity'       : -1,
            'random_state'    : 42,
            'n_jobs'          : -1
        }
        model  = lgb.LGBMClassifier(**params)
        skf    = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
        scores = cross_val_score(model, X_train_sm, y_train_sm,
                                 cv=skf, scoring='accuracy', n_jobs=-1)
        return scores.mean()
    
    # Rentang hyperparameter (sesuai Tabel 3.4)
    pbounds = {
        'num_leaves'       : (8, 63),
        'max_depth'        : (3, 10),
        'learning_rate'    : (0.01, 0.3),
        'n_estimators'     : (50, 500),
        'min_child_samples': (10, 100),
        'reg_lambda'       : (0, 10)
    }
    
    optimizer = BayesianOptimization(
        f=lgb_cv_score,
        pbounds=pbounds,
        random_state=42,
        verbose=0
    )
    
    print("  Menjalankan 5 iterasi random + 15 iterasi Bayesian...")
    optimizer.maximize(init_points=5, n_iter=15)
    
    best_params = optimizer.max['params']
    best_score  = optimizer.max['target']
    print(f"\n  ✓ Best CV Accuracy : {best_score:.4f} ({best_score*100:.2f}%)")
    print(f"  ✓ Best Hyperparameter:")
    for k, v in best_params.items():
        print(f"      {k:20s} = {v:.4f}")
    
    # ─── STRATIFIED 5-FOLD CROSS VALIDATION ───
    print("\n[7/9] Stratified 5-Fold Cross Validation...")
    
    final_params = {
        'num_leaves'       : int(best_params['num_leaves']),
        'max_depth'        : int(best_params['max_depth']),
        'learning_rate'    : best_params['learning_rate'],
        'n_estimators'     : int(best_params['n_estimators']),
        'min_child_samples': int(best_params['min_child_samples']),
        'reg_lambda'       : best_params['reg_lambda'],
        'reg_alpha'        : 0.0,
        'objective'        : 'binary',
        'metric'           : 'binary_logloss',
        'verbosity'        : -1,
        'random_state'     : 42,
        'n_jobs'           : -1
    }
    
    final_model = lgb.LGBMClassifier(**final_params)
    skf    = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_acc = cross_val_score(final_model, X_train_sm, y_train_sm,
                              cv=skf, scoring='accuracy', n_jobs=-1)
    cv_f1  = cross_val_score(final_model, X_train_sm, y_train_sm,
                              cv=skf, scoring='f1', n_jobs=-1)
    
    print(f"\n  Stratified 5-Fold CV Results:")
    print(f"    Fold Accuracy : {cv_acc}")
    print(f"    Mean Accuracy : {cv_acc.mean():.4f} ± {cv_acc.std():.4f}")
    print(f"    Mean F1-Score : {cv_f1.mean():.4f} ± {cv_f1.std():.4f}")
    
    # ─── PELATIHAN MODEL FINAL ───
    print("\n[8/9] Melatih model LightGBM final pada seluruh data train...")
    final_model.fit(X_train_sm, y_train_sm)
    
    # ─── EVALUASI PADA TEST SET ───
    print("\n[9/9] Evaluasi model pada data test...")
    y_pred      = final_model.predict(X_test)
    y_pred_prob = final_model.predict_proba(X_test)[:, 1]
    
    # Confusion matrix
    cm = confusion_matrix(y_test, y_pred)
    TN, FP, FN, TP = cm.ravel()
    
    # Metrik evaluasi
    accuracy    = (TP + TN) / (TP + TN + FP + FN)
    sensitivity = TP / (TP + FN) if (TP + FN) > 0 else 0.0   # Recall
    specificity = TN / (TN + FP) if (TN + FP) > 0 else 0.0
    precision   = TP / (TP + FP) if (TP + FP) > 0 else 0.0
    f1_score    = 2 * precision * sensitivity / (precision + sensitivity) if (precision + sensitivity) > 0 else 0.0
    
    # ROC-AUC
    fpr, tpr, _ = roc_curve(y_test, y_pred_prob)
    roc_auc     = auc(fpr, tpr)
    
    print("\n" + "=" * 50)
    print("  HASIL EVALUASI MODEL LightGBM")
    print("=" * 50)
    print(f"  Accuracy    : {accuracy:.4f}  ({accuracy*100:.2f}%)")
    print(f"  Sensitivity : {sensitivity:.4f}  ({sensitivity*100:.2f}%)")
    print(f"  Specificity : {specificity:.4f}  ({specificity*100:.2f}%)")
    print(f"  Precision   : {precision:.4f}  ({precision*100:.2f}%)")
    print(f"  F1-Score    : {f1_score:.4f}  ({f1_score*100:.2f}%)")
    print(f"  ROC-AUC     : {roc_auc:.4f}")
    print(f"\n  Confusion Matrix:")
    print(f"    TN={TN}  FP={FP}")
    print(f"    FN={FN}  TP={TP}")
    print("=" * 50)
    
    # ─── VISUALISASI HASIL ───
    print("\n  Membuat visualisasi hasil evaluasi...")
    plot_evaluation_results(cm, fpr, tpr, roc_auc, final_model,
                             cv_acc, y_test, y_pred_prob,
                             accuracy, sensitivity, specificity, precision, f1_score)
    
    # ─── SIMPAN MODEL DAN HASIL ───
    model_path = os.path.join(OUTPUT_PATH, "lightgbm_arrhythmia.pkl")
    joblib.dump(final_model, model_path)
    print(f"\n  Model disimpan: {model_path}")
    
    results = {
        "accuracy"      : float(accuracy),
        "sensitivity"   : float(sensitivity),
        "specificity"   : float(specificity),
        "precision"     : float(precision),
        "f1_score"      : float(f1_score),
        "roc_auc"       : float(roc_auc),
        "cv_mean_acc"   : float(cv_acc.mean()),
        "cv_std_acc"    : float(cv_acc.std()),
        "confusion_matrix": {"TN": int(TN), "FP": int(FP), "FN": int(FN), "TP": int(TP)},
        "best_hyperparams": {k: float(v) for k, v in best_params.items()},
        "total_segments": len(all_features),
        "train_samples" : len(X_train_sm),
        "test_samples"  : len(X_test)
    }
    
    json_path = os.path.join(OUTPUT_PATH, "evaluation_results.json")
    with open(json_path, 'w') as f:
        json.dump(results, f, indent=2)
    print(f"  Hasil evaluasi disimpan: {json_path}")
    
    # Simpan dataset dengan fitur
    csv_path = os.path.join(OUTPUT_PATH, "features_labeled.csv")
    df.to_csv(csv_path, index=False)
    print(f"  Dataset fitur disimpan: {csv_path}")
    
    print("\n✓ Pipeline selesai!")
    return results

# ============================================================
# VISUALISASI DISTRIBUSI FITUR
# ============================================================
def plot_feature_distribution(df):
    """Plot distribusi 4 fitur berdasarkan label."""
    features  = ['bpm', 'mean_rr', 'sdnn', 'rmssd']
    feat_labels = ['BPM (Beats Per Minute)', 'Mean RR (ms)', 'SDNN (ms)', 'RMSSD (ms)']
    
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    fig.patch.set_facecolor('#0d1117')
    fig.suptitle('Distribusi Fitur HRV — Normal vs Aritmia', 
                 fontsize=14, fontweight='bold', color='#e6edf3', y=1.01)
    
    colors_dist = ['#3fb950', '#ff7b72']
    
    for idx, (feat, label, ax) in enumerate(zip(features, feat_labels, axes.flat)):
        ax.set_facecolor('#161b22')
        
        for cls, color, name in zip([0, 1], colors_dist, ['Normal', 'Aritmia']):
            data = df[df['label'] == cls][feat].dropna()
            ax.hist(data, bins=40, alpha=0.65, color=color, label=name, density=True)
            ax.axvline(data.mean(), color=color, linestyle='--', linewidth=1.5, alpha=0.9)
        
        ax.set_title(label, color='#e6edf3', fontsize=11, fontweight='bold')
        ax.set_xlabel('Nilai', color='#c9d1d9', fontsize=9)
        ax.set_ylabel('Densitas', color='#c9d1d9', fontsize=9)
        ax.tick_params(colors='#c9d1d9')
        ax.spines['bottom'].set_color('#21262d')
        ax.spines['top'].set_color('#21262d')
        ax.spines['left'].set_color('#21262d')
        ax.spines['right'].set_color('#21262d')
        ax.grid(True, alpha=0.12, color='#21262d')
        ax.legend(fontsize=9, facecolor='#0d1117', edgecolor='#21262d',
                  labelcolor='#c9d1d9')
    
    plt.tight_layout()
    out_path = os.path.join(OUTPUT_PATH, "figures", "feature_distribution.png")
    plt.savefig(out_path, dpi=150, bbox_inches='tight', facecolor=fig.get_facecolor())
    plt.close()
    print(f"  → Gambar disimpan: {out_path}")

# ============================================================
# VISUALISASI EVALUASI LENGKAP
# ============================================================
def plot_evaluation_results(cm, fpr, tpr, roc_auc, model,
                             cv_acc, y_test, y_pred_prob,
                             accuracy, sensitivity, specificity, precision, f1):
    """Buat dashboard visualisasi evaluasi model."""
    
    fig = plt.figure(figsize=(18, 12))
    fig.patch.set_facecolor('#0d1117')
    gs  = gridspec.GridSpec(2, 3, hspace=0.45, wspace=0.35)
    
    dark_bg   = '#161b22'
    grid_col  = '#21262d'
    text_col  = '#c9d1d9'
    title_col = '#e6edf3'
    green     = '#3fb950'
    red       = '#ff7b72'
    blue      = '#58a6ff'
    purple    = '#d2a8ff'
    
    # --- 1. Confusion Matrix ---
    ax1 = fig.add_subplot(gs[0, 0])
    ax1.set_facecolor(dark_bg)
    
    cm_pct = cm.astype(float) / cm.sum(axis=1, keepdims=True)
    im = ax1.imshow(cm_pct, cmap='Blues', vmin=0, vmax=1)
    
    classes = ['Normal', 'Aritmia']
    ax1.set_xticks([0, 1])
    ax1.set_yticks([0, 1])
    ax1.set_xticklabels(classes, color=text_col)
    ax1.set_yticklabels(classes, color=text_col)
    ax1.set_xlabel('Prediksi', color=text_col, fontsize=10)
    ax1.set_ylabel('Aktual', color=text_col, fontsize=10)
    ax1.set_title('Confusion Matrix', color=title_col, fontsize=11, fontweight='bold')
    ax1.tick_params(colors=text_col)
    
    for i in range(2):
        for j in range(2):
            val     = cm[i, j]
            pct_val = cm_pct[i, j]
            color   = 'white' if pct_val > 0.5 else text_col
            ax1.text(j, i, f'{val}\n({pct_val:.1%})', ha='center', va='center',
                     color=color, fontsize=12, fontweight='bold')
    
    # --- 2. ROC Curve ---
    ax2 = fig.add_subplot(gs[0, 1])
    ax2.set_facecolor(dark_bg)
    ax2.plot(fpr, tpr, color=blue, lw=2.5, label=f'ROC (AUC = {roc_auc:.3f})')
    ax2.plot([0, 1], [0, 1], color=grid_col, lw=1.5, linestyle='--', label='Random')
    ax2.fill_between(fpr, tpr, alpha=0.15, color=blue)
    ax2.set_xlabel('False Positive Rate', color=text_col, fontsize=10)
    ax2.set_ylabel('True Positive Rate', color=text_col, fontsize=10)
    ax2.set_title('Kurva ROC', color=title_col, fontsize=11, fontweight='bold')
    ax2.tick_params(colors=text_col)
    ax2.legend(fontsize=9, facecolor='#0d1117', edgecolor=grid_col, labelcolor=text_col)
    ax2.spines['bottom'].set_color(grid_col)
    ax2.spines['top'].set_color(grid_col)
    ax2.spines['left'].set_color(grid_col)
    ax2.spines['right'].set_color(grid_col)
    ax2.grid(True, alpha=0.12, color=grid_col)
    
    # --- 3. Metrik Bar Chart ---
    ax3 = fig.add_subplot(gs[0, 2])
    ax3.set_facecolor(dark_bg)
    
    metrics = ['Accuracy', 'Sensitivity', 'Specificity', 'Precision', 'F1-Score']
    values  = [accuracy, sensitivity, specificity, precision, f1]
    colors_bar = [green, blue, purple, '#ffa657', red]
    
    bars = ax3.barh(metrics, [v * 100 for v in values], color=colors_bar,
                    height=0.6, alpha=0.85)
    
    for bar, val in zip(bars, values):
        ax3.text(val * 100 + 0.5, bar.get_y() + bar.get_height() / 2,
                 f'{val*100:.2f}%', va='center', color=text_col, fontsize=9, fontweight='bold')
    
    ax3.axvline(85, color='white', linestyle='--', linewidth=1.2, alpha=0.5, label='Target ≥ 85%')
    ax3.set_xlim([0, 110])
    ax3.set_xlabel('Nilai (%)', color=text_col, fontsize=10)
    ax3.set_title('Metrik Evaluasi', color=title_col, fontsize=11, fontweight='bold')
    ax3.tick_params(colors=text_col)
    ax3.legend(fontsize=8, facecolor='#0d1117', edgecolor=grid_col, labelcolor=text_col)
    ax3.spines['bottom'].set_color(grid_col)
    ax3.spines['top'].set_color(grid_col)
    ax3.spines['left'].set_color(grid_col)
    ax3.spines['right'].set_color(grid_col)
    ax3.grid(True, alpha=0.12, color=grid_col, axis='x')
    
    # --- 4. Cross-Validation Fold Accuracy ---
    ax4 = fig.add_subplot(gs[1, 0])
    ax4.set_facecolor(dark_bg)
    
    folds = [f'Fold {i+1}' for i in range(len(cv_acc))]
    bar_colors = [green if v >= 0.85 else red for v in cv_acc]
    bars4 = ax4.bar(folds, cv_acc * 100, color=bar_colors, alpha=0.85, width=0.6)
    
    for bar, val in zip(bars4, cv_acc):
        ax4.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.3,
                 f'{val*100:.2f}%', ha='center', va='bottom', color=text_col, fontsize=9)
    
    ax4.axhline(cv_acc.mean() * 100, color=blue, linestyle='--', linewidth=1.5,
                label=f'Mean = {cv_acc.mean()*100:.2f}%')
    ax4.axhline(85, color='white', linestyle=':', linewidth=1.2, alpha=0.5, label='Target 85%')
    ax4.set_ylim([max(0, cv_acc.min() * 100 - 5), 105])
    ax4.set_ylabel('Accuracy (%)', color=text_col, fontsize=10)
    ax4.set_title('Stratified 5-Fold Cross Validation', color=title_col, fontsize=11, fontweight='bold')
    ax4.tick_params(colors=text_col)
    ax4.legend(fontsize=8, facecolor='#0d1117', edgecolor=grid_col, labelcolor=text_col)
    ax4.spines['bottom'].set_color(grid_col)
    ax4.spines['top'].set_color(grid_col)
    ax4.spines['left'].set_color(grid_col)
    ax4.spines['right'].set_color(grid_col)
    ax4.grid(True, alpha=0.12, color=grid_col, axis='y')
    
    # --- 5. Feature Importance ---
    ax5 = fig.add_subplot(gs[1, 1])
    ax5.set_facecolor(dark_bg)
    
    feat_names = ['BPM', 'Mean RR', 'SDNN', 'RMSSD']
    importances = model.feature_importances_
    sorted_idx  = np.argsort(importances)
    
    bar_colors5 = [green, blue, purple, '#ffa657']
    bars5 = ax5.barh([feat_names[i] for i in sorted_idx],
                      importances[sorted_idx], color=[bar_colors5[i] for i in sorted_idx],
                      height=0.6, alpha=0.85)
    
    for bar, val in zip(bars5, importances[sorted_idx]):
        ax5.text(val + 0.5, bar.get_y() + bar.get_height() / 2,
                 f'{val:.1f}', va='center', color=text_col, fontsize=9)
    
    ax5.set_xlabel('Importance Score', color=text_col, fontsize=10)
    ax5.set_title('Feature Importance LightGBM', color=title_col, fontsize=11, fontweight='bold')
    ax5.tick_params(colors=text_col)
    ax5.spines['bottom'].set_color(grid_col)
    ax5.spines['top'].set_color(grid_col)
    ax5.spines['left'].set_color(grid_col)
    ax5.spines['right'].set_color(grid_col)
    ax5.grid(True, alpha=0.12, color=grid_col, axis='x')
    
    # --- 6. Probability Distribution ---
    ax6 = fig.add_subplot(gs[1, 2])
    ax6.set_facecolor(dark_bg)
    
    normal_probs   = y_pred_prob[y_test == 0]
    aritmia_probs  = y_pred_prob[y_test == 1]
    
    ax6.hist(normal_probs, bins=30, alpha=0.65, color=green, label='Normal', density=True)
    ax6.hist(aritmia_probs, bins=30, alpha=0.65, color=red, label='Aritmia', density=True)
    ax6.axvline(0.5, color='white', linestyle='--', linewidth=1.5, label='Threshold 0.5')
    
    ax6.set_xlabel('Probabilitas Prediksi (Aritmia)', color=text_col, fontsize=10)
    ax6.set_ylabel('Densitas', color=text_col, fontsize=10)
    ax6.set_title('Distribusi Probabilitas Prediksi', color=title_col, fontsize=11, fontweight='bold')
    ax6.tick_params(colors=text_col)
    ax6.legend(fontsize=8, facecolor='#0d1117', edgecolor=grid_col, labelcolor=text_col)
    ax6.spines['bottom'].set_color(grid_col)
    ax6.spines['top'].set_color(grid_col)
    ax6.spines['left'].set_color(grid_col)
    ax6.spines['right'].set_color(grid_col)
    ax6.grid(True, alpha=0.12, color=grid_col)
    
    # Judul keseluruhan
    fig.suptitle(
        'Dashboard Evaluasi Model LightGBM — Deteksi Aritmia MIT-BIH',
        fontsize=15, fontweight='bold', color=title_col, y=1.01
    )
    
    out_path = os.path.join(OUTPUT_PATH, "figures", "evaluation_dashboard.png")
    plt.savefig(out_path, dpi=150, bbox_inches='tight', facecolor=fig.get_facecolor())
    plt.close()
    print(f"  → Dashboard evaluasi disimpan: {out_path}")

# ============================================================
if __name__ == "__main__":
    results = main()
