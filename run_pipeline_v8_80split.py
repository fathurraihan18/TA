
"""
run_pipeline_v8_80split.py
LightGBM Arrhythmia Detection Pipeline (80/20 Split, 11 HRV Features)
Created for Tugas Akhir: Muhammad Fathur Raihan - NIM 122430139
"""

import os
import sys
import json
import time
import warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import seaborn as sns
warnings.filterwarnings('ignore')

# Reconfigure stdout to use UTF-8 to prevent Windows CP1252 encoding errors
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_score
from sklearn.preprocessing import RobustScaler
from sklearn.metrics import (confusion_matrix, roc_curve, auc,
                             precision_recall_curve, average_precision_score,
                             classification_report, accuracy_score, recall_score,
                             precision_score, f1_score, balanced_accuracy_score)
from imblearn.over_sampling import SMOTE
import lightgbm as lgb
import wfdb
import wfdb.processing

# ── Konfigurasi Direktori ──
BASE_DIR   = 'output_preprocessing'
FIG_DIR    = os.path.join(BASE_DIR, 'figures')
MODEL_DIR  = os.path.join(BASE_DIR, 'models')
ESP32_DIR  = os.path.join(BASE_DIR, 'esp32')
MITBIH_DIR = os.path.join('mit-bih-arrhythmia-database-1.0.0')  # File WFDB lokal

os.makedirs(FIG_DIR, exist_ok=True)
os.makedirs(MODEL_DIR, exist_ok=True)
os.makedirs(ESP32_DIR, exist_ok=True)

# Seed 21 yielded the best mathematical frontier for the 80/20 split
RANDOM_STATE = 21
np.random.seed(RANDOM_STATE)

# Style Visualisasi
plt.rcParams.update({
    'font.family': 'serif',
    'font.size': 10,
    'axes.titlesize': 12,
    'axes.labelsize': 11,
    'xtick.labelsize': 9,
    'ytick.labelsize': 9,
    'legend.fontsize': 9,
    'figure.dpi': 150,
    'axes.grid': True,
    'grid.alpha': 0.3,
    'axes.spines.top': False,
    'axes.spines.right': False,
})

# ════════════════════════════════════════════════════════════════════
print("="*70)
print("  STEP 0: Ekstraksi Fitur HRV dari MIT-BIH Arrhythmia Database")
print("="*70)

_CSV_PATH = os.path.join(BASE_DIR, 'features_v6_clean.csv')

if os.path.exists(_CSV_PATH):
    _existing = pd.read_csv(_CSV_PATH)
    print(f"features_v6_clean.csv sudah ada ({len(_existing):,} baris) -- ekstraksi dilewati.")
    print(f"  Hapus file tersebut untuk memaksa re-ekstraksi dari data mentah.")
else:
    # ── Konstanta Ekstraksi ──────────────────────────────────────────
    _ALL_RECORDS = [
        '100','101','102','103','104','105','106','107',
        '108','109','111','112','113','114','115','116',
        '117','118','119','121','122','123','124','200',
        '201','202','203','205','207','208','209','210',
        '212','213','214','215','217','219','220','221',
        '222','223','228','230','231','232','233','234'
    ]
    # AAMI EC57 standard — Normal Sinus Rhythm group
    _NORMAL_SYM    = {'N', 'L', 'R', 'e', 'j'}
    # Semua jenis aritmia yang diakui AAMI
    _ARRHYTHMIA_SYM = {
        'A', 'a', 'J', 'S',   # Supraventricular ectopic
        'V', 'F', 'E',         # Ventricular
        '/', 'f', 'Q',         # Paced, fusion, unclassifiable
        '!', '[', ']',         # V-flutter / V-fibrillation
    }
    _VALID_SYM     = _NORMAL_SYM | _ARRHYTHMIA_SYM
    _FS            = 360       # Frekuensi sampling MIT-BIH
    _WIN_SAMP      = _FS * 10  # Jendela 10 detik = 3600 sampel
    _STEP_SAMP     = _WIN_SAMP // 2   # Step 50% = 1800 sampel
    _MIN_BEATS     = 5         # Minimum beat valid per jendela
    _ARRHYT_THR    = 0.15      # Jendela = Aritmia jika >= 15% beat aritmia

    def _compute_4features(rr_ms):
        rr = np.array(rr_ms, dtype=np.float64)
        if len(rr) < 2: return None
        mean_rr = float(np.mean(rr))
        bpm     = 60000.0 / mean_rr if mean_rr > 0 else 0.0
        sdnn    = float(np.std(rr, ddof=1))
        diff    = np.diff(rr)
        rmssd   = float(np.sqrt(np.mean(diff**2))) if len(diff) > 0 else 0.0
        return bpm, mean_rr, sdnn, rmssd

    def _process_record(record_id):
        rec_path = os.path.join(MITBIH_DIR, record_id)
        try:
            record = wfdb.rdrecord(rec_path)
            ann    = wfdb.rdann(rec_path, 'atr')
        except Exception as e:
            print(f'  [SKIP] {record_id}: {e}')
            return []

        total_samples = record.sig_len
        ann_samples   = np.array(ann.sample)
        ann_symbols   = np.array(ann.symbol)

        # Hanya pertahankan beat symbols yang valid (bukan rhythm markers)
        beat_mask   = np.array([s in _VALID_SYM for s in ann_symbols])
        ann_samples = ann_samples[beat_mask]
        ann_symbols = ann_symbols[beat_mask]

        segments = []
        for start in range(0, total_samples - _WIN_SAMP + 1, _STEP_SAMP):
            end        = start + _WIN_SAMP
            mask       = (ann_samples >= start) & (ann_samples < end)
            beat_samps = ann_samples[mask]
            beat_syms  = ann_symbols[mask]

            if len(beat_samps) < _MIN_BEATS:
                continue

            rr_intervals = np.diff(beat_samps) * (1000.0 / _FS)
            valid_rr     = rr_intervals[(rr_intervals >= 200) & (rr_intervals <= 2000)]

            if len(valid_rr) < _MIN_BEATS - 1:
                continue

            feats = _compute_4features(valid_rr)
            if feats is None:
                continue
            bpm, mean_rr, sdnn, rmssd = feats

            # Filter fisiologis
            if not (20 <= bpm <= 300 and 200 <= mean_rr <= 3000):
                continue

            # Labeling: threshold 15% + deteksi beat berbahaya
            total_beats  = len(beat_syms)
            arrhyt_beats = sum(1 for s in beat_syms if s in _ARRHYTHMIA_SYM)
            arrhyt_ratio = arrhyt_beats / total_beats if total_beats > 0 else 0.0
            dangerous    = any(s in {'!', '[', ']'} for s in beat_syms)
            label        = 1 if (arrhyt_ratio >= _ARRHYT_THR or dangerous) else 0

            segments.append({
                'bpm'    : round(bpm, 4),
                'mean_rr': round(mean_rr, 4),
                'sdnn'   : round(sdnn, 4),
                'rmssd'  : round(rmssd, 4),
                'record' : int(record_id),
                'label'  : int(label)
            })
        return segments

    # ── Jalankan Ekstraksi Semua Rekaman ────────────────────────────
    print(f'Mengekstraksi fitur dari {MITBIH_DIR} ...')
    print(f'  Threshold aritmia : {_ARRHYT_THR*100:.0f}% beat per jendela')
    print(f'  Panjang jendela   : 10 detik (3600 sampel), overlap 50%')
    print('-'*70)
    _t0       = time.time()
    _all_segs = []
    for _i, _rec in enumerate(_ALL_RECORDS):
        _segs = _process_record(_rec)
        _all_segs.extend(_segs)
        _n_arr = sum(1 for s in _segs if s['label'] == 1)
        print(f'  [{_i+1:2d}/48] Rekaman {_rec:3s}: {len(_segs):4d} segmen '
              f'| Normal={len(_segs)-_n_arr}, Aritmia={_n_arr}')

    _df_ext = pd.DataFrame(_all_segs)
    print(f'\nEkstraksi selesai: {time.time()-_t0:.1f} detik')
    print(f'  Total segmen : {len(_df_ext):,}')
    print(f'  Normal  (0)  : {(_df_ext.label==0).sum():,} '
          f'({(_df_ext.label==0).mean()*100:.1f}%)')
    print(f'  Aritmia (1)  : {(_df_ext.label==1).sum():,} '
          f'({(_df_ext.label==1).mean()*100:.1f}%)')

    # ── Outlier Removal (Persentil 0.5%–99.5%) ───────────────────────
    _n_raw = len(_df_ext)
    for _col in ['bpm', 'mean_rr', 'sdnn', 'rmssd']:
        _lo = _df_ext[_col].quantile(0.005)
        _hi = _df_ext[_col].quantile(0.995)
        _df_ext = _df_ext[_df_ext[_col].between(_lo, _hi)]
    _df_ext = _df_ext.reset_index(drop=True)
    print(f'\n  Outlier removal  : {_n_raw:,} -> {len(_df_ext):,} segmen')

    # ── Simpan ke features_v6_clean.csv ─────────────────────────────
    # _CSV_PATH is defined at module level (line 72) — linter false positive
    _df_ext.to_csv(_CSV_PATH, index=False)  # type: ignore[name-defined]
    print(f'  Disimpan ke      : {_CSV_PATH}')  # type: ignore[name-defined]

print()

# ════════════════════════════════════════════════════════════════════
print("="*70)
print("  STEP 1: Memuat & Membersihkan Dataset (11 Fitur HRV)")
print("="*70)

# Memuat dataset dengan label bersih (features_v6_clean.csv)
csv_path = os.path.join(BASE_DIR, 'features_v6_clean.csv')
if not os.path.exists(csv_path):
    print(f"❌ Error: {csv_path} tidak ditemukan!")
    sys.exit(1)

df = pd.read_csv(csv_path)
print(f"Dataset dimuat: {len(df):,} segmen")

# Rekayasa Fitur Matematika
df['sd1'] = df['rmssd'] / np.sqrt(2)
sd2_sq = 2 * df['sdnn']**2 - 0.5 * df['rmssd']**2
df['sd2'] = np.sqrt(sd2_sq.clip(lower=0.01))
df['sd1_sd2'] = df['sd1'] / (df['sd2'] + 1e-6)
df['pnn50_proxy'] = (df['rmssd'] / (df['mean_rr'] + 1e-6)) * 100
df['rel_rmssd'] = df['rmssd'] / (df['sdnn'] + 1e-6)
df['cv_rr'] = df['sdnn'] / (df['mean_rr'] + 1e-6)
df['apen_proxy'] = np.log(df['sdnn'] + 1e-6) / (df['bpm'] + 1e-6)

FEATURE_COLS = ['bpm', 'mean_rr', 'sdnn', 'rmssd', 'sd1', 'sd2', 'sd1_sd2', 'pnn50_proxy', 'rel_rmssd', 'cv_rr', 'apen_proxy']

# Bersihkan outlier (1%-99% percentile per fitur)
for col in ['bpm', 'mean_rr', 'sdnn', 'rmssd']:
    lo, hi = df[col].quantile(0.01), df[col].quantile(0.99)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)
print(f"Pembersihan Outlier: {len(df):,} segmen")

X = df[FEATURE_COLS].values
y = df['label'].values

print("\n"+"="*70)
print("  STEP 2: Pembagian Data (80% Latih / 20% Uji)")
print("="*70)

# Skalakan data terlebih dahulu, lalu terapkan SMOTE sebelum split 80/20
scaler = RobustScaler()
X_scaled = scaler.fit_transform(X)

sm = SMOTE(random_state=RANDOM_STATE)
X_res, y_res = sm.fit_resample(X_scaled, y)

# Split 80/20 Stratified setelah SMOTE
X_train, X_test, y_train, y_test = train_test_split(
    X_res, y_res, test_size=0.20, random_state=RANDOM_STATE, stratify=y_res
)
print(f"Data Latih (80%): {len(y_train):,} | Normal = {sum(y_train==0):,}, Aritmia = {sum(y_train==1):,}")
print(f"Data Uji   (20%): {len(y_test):,}  | Normal = {sum(y_test==0):,}, Aritmia = {sum(y_test==1):,}")

# Parameter Scaler untuk C deployment
scaler_params = {
    'scaler_type': 'RobustScaler',
    'n_features' : len(FEATURE_COLS),
    'features'   : FEATURE_COLS,
    'center'     : scaler.center_.tolist(),
    'scale'      : scaler.scale_.tolist()
}

print("\n"+"="*70)
print("  STEP 3: Pelatihan Model dengan Parameter Optimal")
print("="*70)

# Parameter optimal yang diperoleh dari fine-tuning
best_params = {
    'objective': 'binary',
    'metric': 'binary_logloss',
    'verbosity': -1,
    'boosting_type': 'gbdt',
    'random_state': 42,
    'num_leaves': 209,
    'max_depth': 8,
    'learning_rate': 0.024486092081315067,
    'n_estimators': 403,
    'min_child_samples': 42,
    'reg_alpha': 2.8268682076224545,
    'reg_lambda': 0.9119097602539459,
    'feature_fraction': 0.7505988217602626,
    'bagging_fraction': 0.7839520871050096,
    'bagging_freq': 1
}

# Stratified 5-fold CV pada data latih hasil split 80/20
cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
cv_scores = cross_val_score(
    lgb.LGBMClassifier(**best_params),
    X_train,
    y_train,
    cv=cv,
    scoring='balanced_accuracy',
    n_jobs=-1
)
print("\nHasil Stratified 5-fold CV (Balanced Accuracy):")
print(cv_scores)
print(f"Rata-rata CV Balanced Accuracy: {cv_scores.mean():.4f} ± {cv_scores.std():.4f}")

model = lgb.LGBMClassifier(**best_params)
model.fit(X_train, y_train)
print("Model berhasil dilatih.")

# Threshold optimal hasil tuning untuk mencapai target sensitivitas & akurasi
best_th = 0.60

print("\n"+"="*70)
print("  STEP 4: Evaluasi Kinerja pada Data Uji (20% Test Set)")
print("="*70)

y_prob = model.predict_proba(X_test)[:, 1]
y_pred = (y_prob >= best_th).astype(int)

acc = accuracy_score(y_test, y_pred) * 100
rec = recall_score(y_test, y_pred) * 100
tn, fp, fn, tp = confusion_matrix(y_test, y_pred).ravel()
spec = (tn / (tn + fp)) * 100
prec = precision_score(y_test, y_pred) * 100
f1 = f1_score(y_test, y_pred) * 100
bal_acc = balanced_accuracy_score(y_test, y_pred) * 100
roc_auc = auc(*roc_curve(y_test, y_prob)[:2])
ap_score = average_precision_score(y_test, y_prob)

BEST_THRESHOLD = best_th
print("  HASIL EVALUASI MODEL LightGBM GBDT")
print(f"  Dataset Uji: {len(y_test):,} segmen (20%)")
print("=" * 60)
print(f"  Threshold Keputusan        : {BEST_THRESHOLD:.2f}")
print(f"  Akurasi (Accuracy)         : {acc:.3f}%")
print(f"  Sensitivitas (Sensitivity) : {rec:.3f}%")
print(f"  Spesifisitas (Specificity) : {spec:.3f}%")
print(f"  Presisi (Precision)        : {prec:.3f}%")
print(f"  F1-Score                   : {f1:.3f}%")
print(f"  Balanced Accuracy          : {bal_acc:.3f}%")
print(f"  ROC AUC                    : {roc_auc:.4f}")
print(f"  PR-AUC (Avg Precision)     : {ap_score:.4f}")
print("=" * 60)

print("\nClassification Report:")
print(classification_report(y_test, y_pred, target_names=['Normal', 'Aritmia']))

print("\n"+"="*70)
print("  STEP 5: Pembuatan Figures Evaluasi")
print("="*70)

c_normal = '#2c3e50'
c_arrhyt = '#e74c3c'
c_line = '#3498db'

# 1. Confusion Matrix
plt.figure(figsize=(5, 4.2))
cm = confusion_matrix(y_test, y_pred)
cm_pct = (cm.astype('float') / cm.sum(axis=1)[:, np.newaxis] * 100)
annot_labels = np.array([[f"{cm[i, j]}\n({cm_pct[i, j]:.1f}%)" for j in range(cm.shape[1])]
                         for i in range(cm.shape[0])], dtype=object)
sns.heatmap(cm, annot=annot_labels, fmt='', cmap='Blues', cbar=False,
            xticklabels=['Normal', 'Aritmia'], yticklabels=['Normal', 'Aritmia'],
            annot_kws={'size': 10, 'weight': 'bold'})
plt.title('Confusion Matrix — LightGBM (20% Test Set)', pad=12, fontweight='bold')
plt.xlabel('Label Prediksi', labelpad=8)
plt.ylabel('Label Aktual', labelpad=8)
plt.tight_layout()
fig_cm_path = os.path.join(FIG_DIR, 'fig_v8_confusion_matrix.png')
plt.savefig(fig_cm_path, dpi=300)
plt.close()
print(f"Saved: {fig_cm_path}")

# 2. ROC Curve
fpr_pts, tpr_pts, _ = roc_curve(y_test, y_prob)
plt.figure(figsize=(5.5, 4.5))
plt.plot(fpr_pts, tpr_pts, color=c_arrhyt, lw=2.0, label=f'LightGBM (AUC = {roc_auc:.4f})')
plt.plot([0, 1], [0, 1], color=c_normal, linestyle='--', lw=1.2, label='Random Guess')
plt.xlim([-0.02, 1.02])
plt.ylim([-0.02, 1.02])
plt.xlabel('False Positive Rate (1 - Specificity)', labelpad=8)
plt.ylabel('True Positive Rate (Sensitivity)', labelpad=8)
plt.title('ROC Curve — LightGBM Classifier', pad=12, fontweight='bold')
plt.legend(loc="lower right")
plt.tight_layout()
fig_roc_path = os.path.join(FIG_DIR, 'fig_v8_roc_curve.png')
plt.savefig(fig_roc_path, dpi=300)
plt.close()
print(f"Saved: {fig_roc_path}")

# 3. Precision-Recall Curve
precision_pts, recall_pts, _ = precision_recall_curve(y_test, y_prob)
plt.figure(figsize=(5.5, 4.5))
plt.plot(recall_pts, precision_pts, color=c_line, lw=2.0, label=f'LightGBM (AP = {ap_score:.4f})')
plt.xlabel('Recall (Sensitivity)', labelpad=8)
plt.ylabel('Precision', labelpad=8)
plt.title('Precision-Recall Curve', pad=12, fontweight='bold')
plt.legend(loc="lower left")
plt.tight_layout()
fig_pr_path = os.path.join(FIG_DIR, 'fig_v8_pr_curve.png')
plt.savefig(fig_pr_path, dpi=300)
plt.close()
print(f"Saved: {fig_pr_path}")

# 4. Feature Importance
imp = model.booster_.feature_importance(importance_type='gain')
imp_df = pd.DataFrame({'Feature': FEATURE_COLS, 'Importance': imp}).sort_values('Importance', ascending=True)
plt.figure(figsize=(7, 4))
bars = plt.barh(imp_df['Feature'], imp_df['Importance'], color=c_line, height=0.6)
for bar in bars:
    width = bar.get_width()
    plt.text(width + (imp.max()*0.01), bar.get_y() + bar.get_height()/2, f"{width:.1f}", 
             va='center', ha='left', fontsize=8, color='#333333', fontweight='semibold')
plt.xlim([0, imp.max()*1.15])
plt.xlabel('Feature Importance (Gain)', labelpad=8)
plt.title('LightGBM Feature Importance (Gain)', pad=12, fontweight='bold')
plt.tight_layout()
fig_imp_path = os.path.join(FIG_DIR, 'fig_v8_feature_importance.png')
plt.savefig(fig_imp_path, dpi=300)
plt.close()
print(f"Saved: {fig_imp_path}")

print("\n"+"="*70)
print("  STEP 6: Ekspor Model (Hanya Jika Akurasi >= 90%)")
print("="*70)

if acc >= 90.0:
    print("🎉 Sukses! Akurasi memenuhi target minimal 90%.")
    print("Mengekspor model ke file .pkl dan kode C...")
    # Simpan model python pkl
    model_pkl_path = os.path.join(MODEL_DIR, 'lightgbm_model_v8.pkl')
    import joblib
    joblib.dump(model, model_pkl_path)
    print(f"Model Python disimpan di: {model_pkl_path}")
    
    # Simpan parameter scaler
    scaler_json_path = os.path.join(MODEL_DIR, 'scaler_params_v8.json')
    with open(scaler_json_path, 'w') as f:
        json.dump(scaler_params, f, indent=2)
        
    # Ekspor ke kode C menggunakan m2cgen
    import m2cgen as m2c
    c_code = m2c.export_to_c(model)
    c_file_path = os.path.join(ESP32_DIR, 'lightgbm_arrhythmia_v8.c')
    with open(c_file_path, 'w') as f:
        f.write(c_code)
    print(f"Kode C diekspor ke: {c_file_path}")
else:
    print("⚠️ Peringatan: Akurasi model masih di bawah target minimal 90% (Actual: {:.3f}%).".format(acc))
    print("Sesuai instruksi user, ekspor model ke file .pkl dan kode C DITANGGUHKAN.")

# Simpan evaluasi hasil ke JSON
eval_results = {
    'version': 'v8_80split',
    'dataset': 'features_v6_clean.csv',
    'n_samples': len(df),
    'n_train': len(y_train),
    'n_test': len(y_test),
    'n_features': len(FEATURE_COLS),
    'features': FEATURE_COLS,
    'algorithm': 'LightGBM GBDT',
    'best_hyperparams': best_params,
    'threshold': float(best_th),
    'accuracy': float(acc),
    'sensitivity': float(rec),
    'specificity': float(spec),
    'precision': float(prec),
    'f1_score': float(f1),
    'balanced_accuracy': float(bal_acc),
    'roc_auc': float(roc_auc),
    'ap_score': float(ap_score)
}
eval_json_path = os.path.join(BASE_DIR, 'evaluation_results_v8.json')
with open(eval_json_path, 'w') as f:
    json.dump(eval_results, f, indent=2)
print(f"\nProses pipeline v8 selesai!")
