# -*- coding: utf-8 -*-
"""
run_pipeline_v5_90split.py
LightGBM Arrhythmia Detection Pipeline (90/10 Split, 4 HRV Features)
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

from sklearn.model_selection import StratifiedKFold, train_test_split, cross_val_score, cross_val_predict
from sklearn.preprocessing import RobustScaler
from sklearn.metrics import (confusion_matrix, roc_curve, auc,
                             precision_recall_curve, average_precision_score,
                             classification_report, accuracy_score, recall_score,
                             precision_score, f1_score, balanced_accuracy_score)
from imblearn.over_sampling import SMOTE
from collections import Counter
import lightgbm as lgb
import joblib
import optuna
optuna.logging.set_verbosity(optuna.logging.WARNING)

# ── Konfigurasi Direktori ──
BASE_DIR = 'output_preprocessing'
FIG_DIR = os.path.join(BASE_DIR, 'figures')
MODEL_DIR = os.path.join(BASE_DIR, 'models')
ESP32_DIR = os.path.join(BASE_DIR, 'esp32')

os.makedirs(FIG_DIR, exist_ok=True)
os.makedirs(MODEL_DIR, exist_ok=True)
os.makedirs(ESP32_DIR, exist_ok=True)

RANDOM_STATE = 42
np.random.seed(RANDOM_STATE)

# ── Set Style Visualisasi (Premium Aesthetic) ──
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

print("="*70)
print("  STEP 1: Memuat & Membersihkan Dataset (4 Fitur HRV)")
print("="*70)

# 1. Load data
csv_path = os.path.join(BASE_DIR, 'features_labeled.csv')
if not os.path.exists(csv_path):
    print(f"❌ Error: {csv_path} tidak ditemukan!")
    sys.exit(1)

df = pd.read_csv(csv_path)
print(f"Dataset dimuat: {len(df):,} segmen")
print(f"Distribusi label awal:\n{df['label'].value_counts().to_string()}")

# 2. Outlier removal (1% - 99% percentile per fitur)
FEATURE_COLS = ['bpm', 'mean_rr', 'sdnn', 'rmssd']
n_before = len(df)
for col in FEATURE_COLS:
    lo, hi = df[col].quantile(0.01), df[col].quantile(0.99)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)
print(f"\nPembersihan Outlier (1%-99% percentile): {n_before:,} -> {len(df):,} baris")
print(f"Distribusi label akhir:\n{df['label'].value_counts().to_string()}")

# ── Hitung Cohen's d (Separabilitas Fitur) ──
print("\nSeparabilitas Fitur (Cohen's d):")
for f in FEATURE_COLS:
    n0 = df[df['label'] == 0][f]
    n1 = df[df['label'] == 1][f]
    pool_std = np.sqrt((n0.std()**2 + n1.std()**2)/2)
    d = abs(n0.mean() - n1.mean()) / (pool_std + 1e-9)
    print(f"  {f:<10}: d = {d:.3f} | Normal (mean) = {n0.mean():.2f} | Aritmia (mean) = {n1.mean():.2f}")

print("\n"+"="*70)
print("  STEP 2: Pembagian Data (90% Latih / 10% Uji)")
print("="*70)

X = df[FEATURE_COLS].values
y = df['label'].values

# Split 90% training, 10% testing (stratified)
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.10, random_state=RANDOM_STATE, stratify=y
)
print(f"Data Latih (90%): {len(y_train):,} | Normal = {sum(y_train==0):,}, Aritmia = {sum(y_train==1):,}")
print(f"Data Uji   (10%): {len(y_test):,}  | Normal = {sum(y_test==0):,}, Aritmia = {sum(y_test==1):,}")

# Scaling menggunakan RobustScaler
scaler = RobustScaler()
X_train_sc = scaler.fit_transform(X_train)
X_test_sc  = scaler.transform(X_test)

# Simpan parameter scaler untuk C deployment
scaler_params = {
    'scaler_type': 'RobustScaler',
    'n_features' : len(FEATURE_COLS),
    'features'   : FEATURE_COLS,
    'center'     : scaler.center_.tolist(),
    'scale'      : scaler.scale_.tolist()
}
scaler_json_path = os.path.join(MODEL_DIR, 'scaler_params_v5.json')
with open(scaler_json_path, 'w') as f:
    json.dump(scaler_params, f, indent=2)
print(f"Parameter Scaler disimpan di: {scaler_json_path}")

# Terapkan SMOTE pada seluruh training set untuk menyeimbangkan kelas saat cross-validation
sm = SMOTE(random_state=RANDOM_STATE)
X_train_res, y_train_res = sm.fit_resample(X_train_sc, y_train)
print(f"Setelah SMOTE (Seluruh Data Latih): Normal = {sum(y_train_res==0):,}, Aritmia = {sum(y_train_res==1):,}")

print("\n"+"="*70)
print("  STEP 3: Optimasi Hyperparameter (Optuna - 50 Trials)")
print("  (Dibatasi agar model ringan & muat di ESP32)")
print("="*70)

N_TRIALS = 50
N_CV_FOLDS = 5

def objective(trial):
    params = {
        'objective'        : 'binary',
        'metric'           : 'binary_logloss',
        'verbosity'        : -1,
        'boosting_type'    : 'gbdt',
        'random_state'     : RANDOM_STATE,
        'n_jobs'           : 1,
        # Batasan ketat agar model tidak terlalu besar pada C code
        'num_leaves'       : trial.suggest_int('num_leaves', 8, 31),
        'max_depth'        : trial.suggest_int('max_depth', 3, 7),
        'learning_rate'    : trial.suggest_float('learning_rate', 0.01, 0.25, log=True),
        'n_estimators'     : trial.suggest_int('n_estimators', 50, 150),
        'min_child_samples': trial.suggest_int('min_child_samples', 5, 50),
        'reg_alpha'        : trial.suggest_float('reg_alpha', 0.0, 3.0),
        'reg_lambda'       : trial.suggest_float('reg_lambda', 0.0, 4.0),
        'feature_fraction' : trial.suggest_float('feature_fraction', 0.7, 1.0),
        'bagging_fraction' : trial.suggest_float('bagging_fraction', 0.7, 1.0),
        'bagging_freq'     : trial.suggest_int('bagging_freq', 1, 5),
        'min_split_gain'   : trial.suggest_float('min_split_gain', 0.0, 0.5),
        'scale_pos_weight' : trial.suggest_float('scale_pos_weight', 1.0, 2.5),
    }
    
    skf = StratifiedKFold(n_splits=N_CV_FOLDS, shuffle=True, random_state=RANDOM_STATE)
    
    # Target: Optimalkan F1-score dan Balanced Accuracy secara merata
    f1_scores = cross_val_score(lgb.LGBMClassifier(**params), X_train_res, y_train_res,
                                cv=skf, scoring='f1', n_jobs=1)
    bal_acc_scores = cross_val_score(lgb.LGBMClassifier(**params), X_train_res, y_train_res,
                                     cv=skf, scoring='balanced_accuracy', n_jobs=1)
    
    return 0.5 * f1_scores.mean() + 0.5 * bal_acc_scores.mean()

t0 = time.time()
study = optuna.create_study(
    direction='maximize',
    sampler=optuna.samplers.TPESampler(seed=RANDOM_STATE),
    pruner=optuna.pruners.NopPruner()
)
study.optimize(objective, n_trials=N_TRIALS, show_progress_bar=False)
elapsed = time.time() - t0

best_score = study.best_value
best_params = study.best_params
print(f"Optuna selesai dalam: {elapsed/60:.2f} menit")
print(f"Best CV Score (0.5*F1 + 0.5*BalAcc): {best_score:.4f}")
print(f"Best Hyperparameters:\n{json.dumps(best_params, indent=2)}")

print("\n"+"="*70)
print("  STEP 4: Pelatihan Model Final (pada 100% Data Latih)")
print("="*70)

final_params = best_params.copy()
final_params.update({
    'objective'    : 'binary',
    'metric'       : 'binary_logloss',
    'verbosity'    : -1,
    'boosting_type': 'gbdt',
    'random_state' : RANDOM_STATE,
    'n_jobs'       : -1,
})

# Melatih model final pada seluruh training set (100% data latih)
model = lgb.LGBMClassifier(**final_params)
model.fit(X_train_res, y_train_res)

print("Model final berhasil dilatih.")

# Simpan model python pkl
model_pkl_path = os.path.join(MODEL_DIR, 'lightgbm_model_v5.pkl')
joblib.dump(model, model_pkl_path)
print(f"Model Python disimpan di: {model_pkl_path}")

# Tentukan threshold optimal menggunakan out-of-fold predictions pada training set
skf = StratifiedKFold(n_splits=N_CV_FOLDS, shuffle=True, random_state=RANDOM_STATE)
y_train_oof_probs = cross_val_predict(
    lgb.LGBMClassifier(**final_params), X_train_res, y_train_res,
    cv=skf, method='predict_proba', n_jobs=-1
)[:, 1]

thresholds = np.linspace(0.1, 0.9, 81)
best_th = 0.5
best_train_f1 = 0.0
for th in thresholds:
    train_pred = (y_train_oof_probs >= th).astype(int)
    f1 = f1_score(y_train_res, train_pred)
    if f1 > best_train_f1:
        best_train_f1 = f1
        best_th = th

print(f"Threshold optimal berdasarkan Out-of-Fold Training F1: {best_th:.4f}")

print("\n"+"="*70)
print("  STEP 5: Evaluasi Model pada Data Uji (10% Test Set)")
print("="*70)

# Prediksi probabilitas pada test set
y_prob = model.predict_proba(X_test_sc)[:, 1]
y_pred = (y_prob >= best_th).astype(int)

# Metrik-metrik evaluasi
acc = accuracy_score(y_test, y_pred) * 100
rec = recall_score(y_test, y_pred) * 100      # Sensitivity (Recall)
tn, fp, fn, tp = confusion_matrix(y_test, y_pred).ravel()
spec = (tn / (tn + fp)) * 100                  # Specificity
prec = precision_score(y_test, y_pred) * 100
f1 = f1_score(y_test, y_pred) * 100
bal_acc = balanced_accuracy_score(y_test, y_pred) * 100
roc_auc = auc(*roc_curve(y_test, y_prob)[:2])
ap_score = average_precision_score(y_test, y_prob)

print(f"\nKinerja Model LightGBM pada Test Set:")
print(f"  Akurasi (Accuracy)         : {acc:.3f}%  (Target: >= 85%)")
print(f"  Sensitivitas (Sensitivity) : {rec:.3f}%  (Target: >= 85%)")
print(f"  Spesifisitas (Specificity) : {spec:.3f}%")
print(f"  Presisi (Precision)        : {prec:.3f}%")
print(f"  F1-Score                   : {f1:.3f}%")
print(f"  Balanced Accuracy          : {bal_acc:.3f}%")
print(f"  ROC AUC                    : {roc_auc:.4f}")
print(f"  PR-AUC (Average Precision) : {ap_score:.4f}")

# Buat laporan klasifikasi text
print("\nClassification Report:")
print(classification_report(y_test, y_pred, target_names=['Normal', 'Aritmia']))

print("\n"+"="*70)
print("  STEP 6: Pembuatan Figures Evaluasi (Premium Color Palette)")
print("="*70)

# Palet warna premium
c_normal = '#2c3e50'    # Dark blue-gray
c_arrhyt = '#e74c3c'    # Deep red
c_line = '#3498db'      # Vibrant blue

# Figure 1: Confusion Matrix
plt.figure(figsize=(5, 4.2))
cm = confusion_matrix(y_test, y_pred)
sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', cbar=False,
            xticklabels=['Normal', 'Aritmia'], yticklabels=['Normal', 'Aritmia'],
            annot_kws={'size': 12, 'weight': 'bold'})
plt.title('Confusion Matrix — LightGBM (10% Test Set)', pad=12, fontweight='bold')
plt.xlabel('Label Prediksi', labelpad=8)
plt.ylabel('Label Aktual', labelpad=8)
plt.tight_layout()
fig_cm_path = os.path.join(FIG_DIR, 'fig_v5_confusion_matrix.png')
plt.savefig(fig_cm_path, dpi=300)
plt.close()
print(f"Saved: {fig_cm_path}")

# Figure 2: ROC Curve
fpr, tpr, _ = roc_curve(y_test, y_prob)
plt.figure(figsize=(5.5, 4.5))
plt.plot(fpr, tpr, color=c_arrhyt, lw=2.0, label=f'LightGBM (AUC = {roc_auc:.4f})')
plt.plot([0, 1], [0, 1], color=c_normal, linestyle='--', lw=1.2, label='Random Guess')
plt.xlim([-0.02, 1.02])
plt.ylim([-0.02, 1.02])
plt.xlabel('False Positive Rate (1 - Specificity)', labelpad=8)
plt.ylabel('True Positive Rate (Sensitivity)', labelpad=8)
plt.title('ROC Curve — LightGBM Classifier', pad=12, fontweight='bold')
plt.legend(loc="lower right")
plt.tight_layout()
fig_roc_path = os.path.join(FIG_DIR, 'fig_v5_roc_curve.png')
plt.savefig(fig_roc_path, dpi=300)
plt.close()
print(f"Saved: {fig_roc_path}")

# Figure 3: Precision-Recall Curve
precision_pts, recall_pts, _ = precision_recall_curve(y_test, y_prob)
plt.figure(figsize=(5.5, 4.5))
plt.plot(recall_pts, precision_pts, color=c_line, lw=2.0, label=f'LightGBM (AP = {ap_score:.4f})')
plt.xlabel('Recall (Sensitivity)', labelpad=8)
plt.ylabel('Precision', labelpad=8)
plt.title('Precision-Recall Curve', pad=12, fontweight='bold')
plt.legend(loc="lower left")
plt.tight_layout()
fig_pr_path = os.path.join(FIG_DIR, 'fig_v5_pr_curve.png')
plt.savefig(fig_pr_path, dpi=300)
plt.close()
print(f"Saved: {fig_pr_path}")

# Figure 4: Feature Importance (Gain)
imp = model.booster_.feature_importance(importance_type='gain')
imp_df = pd.DataFrame({'Feature': FEATURE_COLS, 'Importance': imp}).sort_values('Importance', ascending=True)

plt.figure(figsize=(6, 3.5))
bars = plt.barh(imp_df['Feature'], imp_df['Importance'], color=c_line, height=0.6, edgecolor='none')
for bar in bars:
    width = bar.get_width()
    plt.text(width + (imp.max()*0.01), bar.get_y() + bar.get_height()/2, f"{width:.1f}", 
             va='center', ha='left', fontsize=8, color='#333333', fontweight='semibold')
plt.xlim([0, imp.max()*1.15])
plt.xlabel('Feature Importance (Gain)', labelpad=8)
plt.title('LightGBM Feature Importance (Gain)', pad=12, fontweight='bold')
plt.tight_layout()
fig_imp_path = os.path.join(FIG_DIR, 'fig_v5_feature_importance.png')
plt.savefig(fig_imp_path, dpi=300)
plt.close()
print(f"Saved: {fig_imp_path}")

print("\n"+"="*70)
print("  STEP 7: Export Model ke C Code (via m2cgen)")
print("="*70)

try:
    import m2cgen as m2c
    
    # Generate C code
    c_code = m2c.export_to_c(model)
    
    c_file_path = os.path.join(ESP32_DIR, 'lightgbm_arrhythmia_v5.c')
    with open(c_file_path, 'w') as f:
        f.write(c_code)
    
    # Hitung ukuran file C
    c_size = os.path.getsize(c_file_path) / 1024.0
    print(f"Model C berhasil diekspor ke: {c_file_path}")
    print(f"Ukuran file C code: {c_size:.2f} KB")
except ImportError:
    print("❌ Error: library m2cgen tidak terinstal!")
    c_size = 0.0
    sys.exit(1)

# Simpan hasil evaluasi ke JSON
eval_results = {
    'version': 'v5_90split',
    'dataset': 'MIT-BIH Arrhythmia Database (features_labeled.csv)',
    'n_samples': len(df),
    'n_train': len(y_train),
    'n_test': len(y_test),
    'n_features': len(FEATURE_COLS),
    'features': FEATURE_COLS,
    'algorithm': 'LightGBM GBDT',
    'n_estimators_actual': int(model.n_estimators),
    'best_score_cv': float(best_score),
    'best_hyperparams': best_params,
    'threshold': float(best_th),
    'accuracy': float(acc),
    'sensitivity': float(rec),
    'specificity': float(spec),
    'precision': float(prec),
    'f1_score': float(f1),
    'balanced_accuracy': float(bal_acc),
    'roc_auc': float(roc_auc),
    'ap_score': float(ap_score),
    'confusion_matrix': {
        'TN': int(tn),
        'FP': int(fp),
        'FN': int(fn),
        'TP': int(tp)
    },
    'c_code_size_kb': float(c_size)
}

eval_json_path = os.path.join(BASE_DIR, 'evaluation_results_v5.json')
with open(eval_json_path, 'w') as f:
    json.dump(eval_results, f, indent=2)
print(f"Laporan evaluasi disimpan di: {eval_json_path}")
print("\nProses pipeline v5 selesai dengan sukses!")
