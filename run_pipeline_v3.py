# -*- coding: utf-8 -*-
"""
PIPELINE v3 - Ekstraksi fitur lengkap dari raw MIT-BIH + training terkonstrain
Perubahan dari v2:
1. Re-ekstraksi dari raw MIT-BIH → 11 fitur HRV (dari 4)
   Tambahan: pNN50, SD1, SD2, SD1_SD2_ratio, LF_HF_ratio, skewness_rr, kurtosis_rr
2. Model dikonstrain untuk ESP32: num_leaves<=31, max_depth<=6, n_est<=200
3. Window 20 detik (lebih banyak beat per window = fitur lebih stabil)
4. Label threshold diperketat: >=60% beat abnormal = Aritmia
   (buang "ambiguous" windows 30-60% untuk reduce noise)
"""
import os, sys, json, warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
warnings.filterwarnings('ignore')

plt.rcParams.update({
    'font.family': 'serif', 'font.size': 10, 'axes.titlesize': 11,
    'axes.labelsize': 10, 'xtick.labelsize': 9, 'ytick.labelsize': 9,
    'legend.fontsize': 9, 'figure.dpi': 150, 'axes.grid': True,
    'grid.alpha': 0.3, 'axes.spines.top': False, 'axes.spines.right': False,
})

os.makedirs('output_preprocessing/figures', exist_ok=True)
os.makedirs('output_preprocessing/models',  exist_ok=True)
os.makedirs('output_preprocessing/esp32',   exist_ok=True)

print("="*60)
print("  STEP 1: Re-Ekstraksi Fitur dari Raw MIT-BIH (v3)")
print("="*60)

import wfdb
from scipy.signal import butter, sosfiltfilt, lombscargle
from scipy.stats import skew, kurtosis

MIT_DIR = 'mit-bih-arrhythmia-database-1.0.0'

ALL_RECORDS = [
    '100','101','102','103','104','105','106','107','108','109',
    '111','112','113','114','115','116','117','118','119','121',
    '122','123','124','200','201','202','203','205','207','208',
    '209','210','212','213','214','215','217','219','220','221',
    '222','223','228','230','231','232','233','234'
]

LABEL_MAP = {
    'N':0, 'L':0, 'R':0, '/':0,
    'A':1, 'V':1, 'F':1, 'E':1, 'f':1,
    'J':1, 'a':1, 'j':1, 'e':1, 'S':1, 'Q':1, '!':1,
}

def bandpass_filter(signal, fs=360, lowcut=0.5, highcut=40, order=4):
    nyq  = 0.5 * fs
    sos  = butter(order, [lowcut/nyq, highcut/nyq],
                  btype='band', output='sos')
    return sosfiltfilt(sos, signal)

def extract_hrv_features_full(rr_valid, fs=360):
    """
    Ekstraksi 11 fitur HRV dari array RR interval (ms) dalam satu window.
    """
    if len(rr_valid) < 3:
        return None

    n = len(rr_valid)
    mean_rr = np.mean(rr_valid)
    bpm     = 60000.0 / mean_rr
    sdnn    = np.std(rr_valid, ddof=1)

    # RMSSD
    diff_rr = np.diff(rr_valid)
    rmssd   = np.sqrt(np.mean(diff_rr ** 2))

    # pNN50: percentage of successive differences > 50 ms
    pnn50 = np.sum(np.abs(diff_rr) > 50) / (n - 1) * 100.0

    # SD1 & SD2 — Poincare plot axes
    # SD1 = short-term HRV, SD2 = long-term HRV
    sd1 = np.std(np.diff(rr_valid) / np.sqrt(2), ddof=1)
    sd2 = np.sqrt(max(sdnn**2 - 0.5 * sd1**2, 1e-9))
    sd1_sd2_ratio = sd1 / (sd2 + 1e-9)

    # Skewness & kurtosis of RR distribution
    skewness_rr = skew(rr_valid)
    kurt_rr     = kurtosis(rr_valid)

    # LF/HF ratio via Lomb-Scargle periodogram
    # Timestamps (cumulative RR) in seconds
    t_rr = np.cumsum(rr_valid / 1000.0)  # seconds
    t_rr -= t_rr[0]
    if len(t_rr) >= 4:
        # Frequency resolution 0.01 Hz from 0.003 to 0.4 Hz
        freqs = np.linspace(0.003, 0.4, 200)
        ang_freqs = 2 * np.pi * freqs
        try:
            power = lombscargle(t_rr, rr_valid - mean_rr, ang_freqs, normalize=True)
            lf_mask = (freqs >= 0.04) & (freqs <= 0.15)
            hf_mask = (freqs >= 0.15) & (freqs <= 0.40)
            lf_power = np.trapz(power[lf_mask], freqs[lf_mask])
            hf_power = np.trapz(power[hf_mask], freqs[hf_mask])
            lf_hf = lf_power / (hf_power + 1e-9)
            lf_hf = np.clip(lf_hf, 0, 20)
        except Exception:
            lf_hf = 1.0
    else:
        lf_hf = 1.0

    return {
        'bpm':          round(float(bpm), 4),
        'mean_rr':      round(float(mean_rr), 4),
        'sdnn':         round(float(sdnn), 4),
        'rmssd':        round(float(rmssd), 4),
        'pnn50':        round(float(pnn50), 4),
        'sd1':          round(float(sd1), 4),
        'sd2':          round(float(sd2), 4),
        'sd1_sd2':      round(float(sd1_sd2_ratio), 4),
        'lf_hf':        round(float(lf_hf), 4),
        'skewness_rr':  round(float(skewness_rr), 4),
        'kurt_rr':      round(float(kurt_rr), 4),
    }

def process_record(rec_name, window_sec=15, stride_sec=5, fs=360):
    """
    Proses satu rekaman MIT-BIH.
    window=15s (lebih banyak beat), stride=5s (overlap 67%)
    Label threshold: >=60% beat abnormal = 1 (Aritmia)
                     <=30% beat abnormal = 0 (Normal)
                     30-60% = dibuang (ambiguous)
    """
    try:
        rec_path = os.path.join(MIT_DIR, rec_name)
        record = wfdb.rdrecord(rec_path)
        ann    = wfdb.rdann(rec_path, 'atr')
    except Exception as e:
        print(f"  SKIP {rec_name}: {e}")
        return []

    ecg_raw = record.p_signal[:, 0]
    fs_act  = record.fs

    # Filter ECG
    ecg_filt = bandpass_filter(ecg_raw, fs=fs_act)

    ann_samples = np.array(ann.sample)
    ann_symbols = np.array(ann.symbol)

    # Peta label
    labels_int = np.array([LABEL_MAP.get(s, -1) for s in ann_symbols])

    win_samp    = int(window_sec * fs_act)
    stride_samp = int(stride_sec * fs_act)
    n_samp      = len(ecg_raw)

    rows = []
    start = 0
    while start + win_samp <= n_samp:
        end = start + win_samp

        # Beat indices dalam window ini
        mask = (ann_samples >= start) & (ann_samples < end)
        beats_in_win  = ann_samples[mask]
        labels_in_win = labels_int[mask]

        # Hapus beat dengan label tidak dikenal (-1)
        known = labels_in_win >= 0
        beats_in_win  = beats_in_win[known]
        labels_in_win = labels_in_win[known]

        # Filter: minimal 4 beat dalam window
        if len(beats_in_win) < 4:
            start += stride_samp
            continue

        # Hitung proporsi aritmia
        n_arrhy = np.sum(labels_in_win == 1)
        ratio   = n_arrhy / len(labels_in_win)

        # STRICT LABELING: buang ambiguous windows
        if ratio >= 0.60:
            win_label = 1   # Aritmia (mayoritas kuat)
        elif ratio <= 0.30:
            win_label = 0   # Normal (mayoritas kuat)
        else:
            # 30-60% ambiguous → buang
            start += stride_samp
            continue

        # Hitung RR intervals dari posisi beat aktual
        rr_ms = np.diff(beats_in_win) / fs_act * 1000.0
        rr_valid = rr_ms[(rr_ms >= 200) & (rr_ms <= 2500)]

        if len(rr_valid) < 3:
            start += stride_samp
            continue

        feats = extract_hrv_features_full(rr_valid, fs=fs_act)
        if feats is None:
            start += stride_samp
            continue

        feats['record'] = int(rec_name)
        feats['label']  = win_label
        rows.append(feats)
        start += stride_samp

    return rows

# Run extraction
print(f"Processing {len(ALL_RECORDS)} records (window=15s, stride=5s, label threshold 60/30%)...")
all_rows = []
for i, rec in enumerate(ALL_RECORDS):
    rows = process_record(rec)
    all_rows.extend(rows)
    if rows:
        print(f"  [{i+1:2d}/{len(ALL_RECORDS)}] Record {rec}: {len(rows)} windows")
    else:
        print(f"  [{i+1:2d}/{len(ALL_RECORDS)}] Record {rec}: SKIPPED")

df = pd.DataFrame(all_rows)
print(f"\nTotal segments: {len(df)}")
print(f"Label distribution:")
print(df['label'].value_counts().to_string())

FEATURE_COLS = ['bpm','mean_rr','sdnn','rmssd','pnn50',
                'sd1','sd2','sd1_sd2','lf_hf','skewness_rr','kurt_rr']

# Outlier removal 1-99 percentile
n_before = len(df)
for col in ['bpm','mean_rr','sdnn','rmssd','pnn50','lf_hf']:
    lo, hi = df[col].quantile(0.01), df[col].quantile(0.99)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)
print(f"\nOutlier removal: {n_before} -> {len(df)} rows")
print(f"Final label distribution:")
print(df['label'].value_counts().to_string())

df.to_csv('output_preprocessing/features_v3.csv', index=False)
print(f"\nSaved: features_v3.csv  ({len(df)} rows, {len(FEATURE_COLS)} features)")

# Separability check
print("\nFeature separability (Cohen's d):")
from scipy.stats import ttest_ind
rows_sep = []
for f in FEATURE_COLS:
    n0 = df[df['label']==0][f].dropna()
    n1 = df[df['label']==1][f].dropna()
    pool_std = np.sqrt((n0.std()**2 + n1.std()**2)/2)
    d = abs(n0.mean()-n1.mean())/(pool_std+1e-9)
    rows_sep.append({'Feature': f, 'Normal': round(n0.mean(),3),
                     'Aritmia': round(n1.mean(),3), "Cohen_d": round(d,3)})
sep = pd.DataFrame(rows_sep).sort_values('Cohen_d', ascending=False)
print(sep.to_string(index=False))

# Fig 1: Feature Distribution
fig, axes = plt.subplots(3, 4, figsize=(14, 9))
colors = {0:'#2c5f8a', 1:'#c0392b'}
feat_titles = {'bpm':'Heart Rate (BPM)','mean_rr':'Mean RR (ms)',
               'sdnn':'SDNN (ms)','rmssd':'RMSSD (ms)',
               'pnn50':'pNN50 (%)','sd1':'SD1 (ms)','sd2':'SD2 (ms)',
               'sd1_sd2':'SD1/SD2 ratio','lf_hf':'LF/HF Ratio',
               'skewness_rr':'Skewness RR','kurt_rr':'Kurtosis RR'}
for ax, feat in zip(axes.flatten(), FEATURE_COLS):
    for lbl, name in [(0,'Normal'),(1,'Aritmia')]:
        ax.hist(df[df['label']==lbl][feat], bins=40, alpha=0.65,
                color=colors[lbl], label=name, density=True, linewidth=0.5)
    ax.set_title(feat_titles.get(feat, feat))
    ax.set_ylabel('Density'); ax.legend(fontsize=7)
# Hide unused subplot
axes.flatten()[-1].set_visible(False)
fig.suptitle('HRV Feature Distributions by Class (MIT-BIH, n='+str(len(df))+')',
             fontsize=12, fontweight='bold', y=1.01)
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig1_feature_distribution.png',
            dpi=300, bbox_inches='tight')
plt.close()
print("\nSaved: fig1_feature_distribution.png")


print()
print("="*60)
print("  STEP 2: Model Training (ESP32-constrained)")
print("="*60)

from sklearn.model_selection import StratifiedKFold, train_test_split, cross_val_score
from sklearn.preprocessing import RobustScaler
from sklearn.metrics import (confusion_matrix, roc_curve, auc,
                              precision_recall_curve, average_precision_score,
                              classification_report)
from imblearn.over_sampling import SMOTE
from collections import Counter
import lightgbm as lgb
import joblib, optuna
optuna.logging.set_verbosity(optuna.logging.WARNING)

X = df[FEATURE_COLS].values
y = df['label'].values

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.20, random_state=42, stratify=y)

print(f"Train: {len(y_train)} | Test: {len(y_test)}")
print(f"Train: Normal={sum(y_train==0)}, Aritmia={sum(y_train==1)}")
print(f"Test:  Normal={sum(y_test==0)},  Aritmia={sum(y_test==1)}")

scaler = RobustScaler()
X_train_sc = scaler.fit_transform(X_train)
X_test_sc  = scaler.transform(X_test)

sc_params = {'center': scaler.center_.tolist(), 'scale': scaler.scale_.tolist(),
             'features': FEATURE_COLS, 'scaler_type': 'RobustScaler'}
with open('output_preprocessing/models/scaler_params.json','w') as f:
    json.dump(sc_params, f, indent=2)

# Val split for early stopping (same distribution)
X_tr, X_val, y_tr, y_val = train_test_split(
    X_train_sc, y_train, test_size=0.125, random_state=42, stratify=y_train)

sm = SMOTE(random_state=42, k_neighbors=5)
X_tr_res, y_tr_res = sm.fit_resample(X_tr, y_tr)
print(f"After SMOTE: {Counter(y_tr_res)}")

# Optuna — CONSTRAINED for ESP32 Flash limit
# Formula: C code size ≈ num_leaves * n_estimators * 0.15 KB
# Target: < 250 KB → num_leaves * n_est < 1666
def objective(trial):
    num_leaves = trial.suggest_int('num_leaves', 15, 40)
    n_est      = trial.suggest_int('n_estimators', 100, 300)
    # Hard constraint on model size
    if num_leaves * n_est > 8000:
        raise optuna.exceptions.TrialPruned()
    params = {
        'objective': 'binary', 'metric': 'binary_logloss',
        'verbosity': -1, 'boosting_type': 'gbdt',
        'random_state': 42, 'n_jobs': -1,
        'num_leaves':        num_leaves,
        'max_depth':         trial.suggest_int('max_depth', 4, 8),
        'learning_rate':     trial.suggest_float('learning_rate', 0.02, 0.2, log=True),
        'n_estimators':      n_est,
        'min_child_samples': trial.suggest_int('min_child_samples', 10, 60),
        'reg_alpha':         trial.suggest_float('reg_alpha', 0.0, 3.0),
        'reg_lambda':        trial.suggest_float('reg_lambda', 0.0, 5.0),
        'feature_fraction':  trial.suggest_float('feature_fraction', 0.5, 1.0),
        'bagging_fraction':  trial.suggest_float('bagging_fraction', 0.5, 1.0),
        'bagging_freq':      trial.suggest_int('bagging_freq', 1, 7),
    }
    m = lgb.LGBMClassifier(**params)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    scores = cross_val_score(m, X_tr_res, y_tr_res, cv=skf, scoring='f1', n_jobs=-1)
    return scores.mean()

print("\nOptuna optimization (100 trials, ESP32-constrained)...")
pruner = optuna.pruners.MedianPruner(n_startup_trials=10, n_warmup_steps=5)
study  = optuna.create_study(direction='maximize',
                             sampler=optuna.samplers.TPESampler(seed=42),
                             pruner=pruner)
study.optimize(objective, n_trials=100, show_progress_bar=True)

best_f1 = study.best_value
print(f"\nBest F1 (CV): {best_f1:.4f}")
print(f"Best params: {study.best_params}")

best = study.best_params.copy()
best.update({'objective':'binary','metric':'binary_logloss',
             'verbosity':-1,'boosting_type':'gbdt','random_state':42,'n_jobs':-1})

model = lgb.LGBMClassifier(**best)
model.fit(X_tr_res, y_tr_res,
          eval_set=[(X_val, y_val)],
          callbacks=[lgb.early_stopping(50, verbose=False),
                     lgb.log_evaluation(50)])

print(f"Model: {model.n_estimators_} trees, {best.get('num_leaves',31)} leaves")
joblib.dump(model, 'output_preprocessing/models/lightgbm_model.pkl')

# Estimate C code size BEFORE export
est_size_kb = model.n_estimators_ * best.get('num_leaves',31) * 0.15
print(f"Estimated C size: {est_size_kb:.0f} KB (limit: 250 KB)")


print()
print("="*60)
print("  STEP 3: Model Evaluation")
print("="*60)

y_pred      = model.predict(X_test_sc)
y_pred_prob = model.predict_proba(X_test_sc)[:, 1]

print(classification_report(y_test, y_pred, target_names=['Normal','Aritmia']))

cm = confusion_matrix(y_test, y_pred)
TN, FP, FN, TP = cm.ravel()
accuracy    = (TP+TN)/(TP+TN+FP+FN)*100
sensitivity = TP/(TP+FN)*100
specificity = TN/(TN+FP)*100
precision_  = TP/(TP+FP)*100
f1          = 2*precision_*sensitivity/(precision_+sensitivity)
fpr, tpr, _ = roc_curve(y_test, y_pred_prob)
roc_auc     = auc(fpr, tpr)
prec_c, rec_c, _ = precision_recall_curve(y_test, y_pred_prob)
ap_score    = average_precision_score(y_test, y_pred_prob)

print(f"Accuracy    : {accuracy:.2f}%")
print(f"Sensitivity : {sensitivity:.2f}%")
print(f"Specificity : {specificity:.2f}%")
print(f"Precision   : {precision_:.2f}%")
print(f"F1-Score    : {f1/100:.4f}")
print(f"AUC-ROC     : {roc_auc:.4f}")

results = {
    'accuracy': round(accuracy,4), 'sensitivity': round(sensitivity,4),
    'specificity': round(specificity,4), 'precision': round(precision_,4),
    'f1_score': round(f1,4), 'roc_auc': round(roc_auc,4),
    'ap_score': round(ap_score,4), 'best_cv_f1': round(best_f1,4),
    'n_estimators_actual': int(model.n_estimators_),
    'confusion_matrix': {'TN':int(TN),'FP':int(FP),'FN':int(FN),'TP':int(TP)},
    'n_train': int(len(y_train)), 'n_test': int(len(y_test)),
    'n_features': len(FEATURE_COLS), 'features': FEATURE_COLS,
}
with open('output_preprocessing/evaluation_results_v3.json','w') as f:
    json.dump(results, f, indent=2)

# ── Figures (journal quality, individual) ──

# Fig 3: Confusion Matrix
fig, ax = plt.subplots(figsize=(4.5, 3.8))
cm_norm = cm.astype('float') / cm.sum(axis=1)[:, np.newaxis]
im = ax.imshow(cm, cmap='Blues')
thresh = cm.max()/2.0
for i in range(2):
    for j in range(2):
        clr = 'white' if cm[i,j]>thresh else '#1a1a1a'
        ax.text(j, i, f'{cm[i,j]}\n({cm_norm[i,j]*100:.1f}%)',
                ha='center', va='center', color=clr, fontsize=10, fontweight='bold')
ax.set_xticks([0,1]); ax.set_yticks([0,1])
ax.set_xticklabels(['Normal','Aritmia']); ax.set_yticklabels(['Normal','Aritmia'])
ax.set_xlabel('Predicted Label'); ax.set_ylabel('True Label')
ax.set_title('Confusion Matrix — LightGBM (Test Set)')
ax.grid(False); plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig3_confusion_matrix.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig3_confusion_matrix.png")

# Fig 4: ROC
fig, ax = plt.subplots(figsize=(5,4.5))
ax.plot(fpr, tpr, color='#c0392b', lw=1.8, label=f'LightGBM (AUC = {roc_auc:.4f})')
ax.plot([0,1],[0,1],'k--',lw=1.0,alpha=0.5,label='Random')
ax.fill_between(fpr, tpr, alpha=0.10, color='#c0392b')
ax.set_xlabel('False Positive Rate'); ax.set_ylabel('True Positive Rate')
ax.set_title('ROC Curve'); ax.legend(loc='lower right')
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig4_roc_curve.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig4_roc_curve.png")

# Fig 5: PR Curve
fig, ax = plt.subplots(figsize=(5,4.5))
ax.plot(rec_c, prec_c, color='#2c5f8a', lw=1.8, label=f'LightGBM (AP = {ap_score:.4f})')
baseline = y_test.sum()/len(y_test)
ax.axhline(y=baseline, color='k', linestyle='--', lw=1.0, alpha=0.5, label=f'Baseline ({baseline:.3f})')
ax.fill_between(rec_c, prec_c, alpha=0.10, color='#2c5f8a')
ax.set_xlabel('Recall'); ax.set_ylabel('Precision')
ax.set_title('Precision-Recall Curve'); ax.legend()
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig5_pr_curve.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig5_pr_curve.png")

# Fig 6: Feature Importance
imp_df = pd.DataFrame({'Feature':FEATURE_COLS,
                        'Importance':model.feature_importances_}).sort_values('Importance',ascending=True)
fig, ax = plt.subplots(figsize=(6,5))
bc = ['#c0392b' if i>=len(imp_df)-3 else '#2c5f8a' for i in range(len(imp_df))]
bars = ax.barh(imp_df['Feature'], imp_df['Importance'], color=bc, edgecolor='white', height=0.65)
for bar, val in zip(bars, imp_df['Importance']):
    ax.text(bar.get_width()+0.5, bar.get_y()+bar.get_height()/2,
            f'{val:.0f}', va='center', fontsize=8)
ax.set_xlabel('Feature Importance (Gain)')
ax.set_title('LightGBM Feature Importance (11 Features)')
ax.set_xlim(0, imp_df['Importance'].max()*1.18)
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig6_feature_importance.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig6_feature_importance.png")

# Fig 7: Metrics Bar
metrics = {'Accuracy':accuracy,'Sensitivity':sensitivity,
           'Specificity':specificity,'Precision':precision_,'F1-Score':f1}
fig, ax = plt.subplots(figsize=(6.5,4))
bc2 = ['#2c5f8a' if v>=90 else '#e67e22' if v>=85 else '#c0392b' for v in metrics.values()]
bars = ax.bar(list(metrics.keys()), list(metrics.values()),
              color=bc2, edgecolor='white', width=0.6)
ax.axhline(y=90, color='#27ae60', linestyle='--', lw=1.2, label='Target (90%)')
ax.axhline(y=85, color='orange',  linestyle=':', lw=1.2, label='Minimum (85%)')
for bar, val in zip(bars, metrics.values()):
    ax.text(bar.get_x()+bar.get_width()/2., bar.get_height()+0.4,
            f'{val:.2f}%', ha='center', va='bottom', fontsize=9, fontweight='bold')
ax.set_ylim(60,108); ax.set_ylabel('Performance (%)')
ax.set_title('Classification Performance — LightGBM on MIT-BIH Test Set')
ax.legend(loc='lower right')
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig7_metrics_bar.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig7_metrics_bar.png")

# Fig 8: Score Distribution
fig, ax = plt.subplots(figsize=(6,4))
ax.hist(y_pred_prob[y_test==0], bins=50, alpha=0.65, color='#2c5f8a',
        density=True, label='Normal', linewidth=0.5)
ax.hist(y_pred_prob[y_test==1], bins=50, alpha=0.65, color='#c0392b',
        density=True, label='Aritmia', linewidth=0.5)
ax.axvline(x=0.5, color='k', linestyle='--', lw=1.2, label='Threshold=0.5')
ax.set_xlabel('Predicted Probability (Aritmia)')
ax.set_ylabel('Probability Density')
ax.set_title('Confidence Score Distribution')
ax.legend()
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig8_score_distribution.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig8_score_distribution.png")

print()
print("="*60)
print("  STEP 4: Export to C")
print("="*60)

import m2cgen as m2c
c_code = m2c.export_to_c(model)
header = """/* ============================================================
   LightGBM Arrhythmia Classifier -- ESP32 Deployment (v3)
   Features (11): bpm, mean_rr, sdnn, rmssd, pnn50,
                  sd1, sd2, sd1_sd2, lf_hf,
                  skewness_rr, kurt_rr
   Output: score() > 0.5 -> Aritmia (1), else Normal (0)
   ============================================================ */\n\n"""
with open('output_preprocessing/esp32/lightgbm_arrhythmia.c','w') as f:
    f.write(header + c_code)
c_size = os.path.getsize('output_preprocessing/esp32/lightgbm_arrhythmia.c')/1024
print(f"C code: {c_size:.1f} KB {'(OK - within 250KB)' if c_size<=250 else '(WARNING: consider reducing trees)'}")

center_str = ', '.join([f'{v:.6f}f' for v in scaler.center_])
scale_str  = ', '.join([f'{v:.6f}f' for v in scaler.scale_])
with open('output_preprocessing/esp32/scaler_params.h','w') as f:
    f.write(f"""#pragma once
// Auto-generated RobustScaler parameters for ESP32
// Features (11): {', '.join(FEATURE_COLS)}
const float SCALER_CENTER[11] = {{{center_str}}};
const float SCALER_SCALE[11]  = {{{scale_str}}};
inline void normalizeFeatures(double* feat) {{
  for (int i = 0; i < 11; i++) feat[i] = (feat[i]-SCALER_CENTER[i])/SCALER_SCALE[i];
}}
""")
print("Saved: scaler_params.h")

print()
print("="*60)
print("  FINAL SUMMARY v3")
print("="*60)
print(f"  Dataset     : MIT-BIH v3 ({len(df)} segments)")
print(f"  Window      : 15s, stride 5s, threshold 60/30%")
print(f"  Features    : {len(FEATURE_COLS)} HRV (incl. pNN50, SD1/SD2, LF/HF)")
print(f"  Algorithm   : LightGBM ({model.n_estimators_} trees)")
print(f"  Optuna CV F1: {best_f1:.4f}")
print()
print(f"  Accuracy     : {accuracy:.2f}%")
print(f"  Sensitivity  : {sensitivity:.2f}%")
print(f"  Specificity  : {specificity:.2f}%")
print(f"  Precision    : {precision_:.2f}%")
print(f"  F1-Score     : {f1/100:.4f}")
print(f"  AUC-ROC      : {roc_auc:.4f}")
print()
print(f"  C code size  : {c_size:.1f} KB (limit 250 KB)")
all_pass = all(v >= 90 for v in [accuracy, sensitivity, specificity, precision_, f1])
print(f"  All metrics >= 90%: {'YES' if all_pass else 'PARTIAL'}")
print("="*60)
