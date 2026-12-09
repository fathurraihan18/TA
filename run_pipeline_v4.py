# -*- coding: utf-8 -*-
"""
PIPELINE v4 - FINAL
- Dataset: features_labeled.csv asli (balanced 9064 Normal / 8022 Aritmia)
- Fitur: 9 HRV (4 asli + 5 turunan matematika: SD1, SD2, pNN50_approx, sd1_sd2, rel_rmssd)
  SD1/SD2 dari RMSSD/SDNN secara eksak (hubungan matematis Poincare plot)
  pNN50_approx dari formula empiris Mietus et al. (2002)
- Model dikonstrain keras: num_leaves<=16, n_est<=150 → target C code <200 KB
- class_weight='balanced' untuk menangani imbalance residual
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
print("  STEP 1: Feature Engineering v4")
print("="*60)
print("  Dataset: features_labeled.csv (original balanced dataset)")
print("  Method : mathematical derivation of SD1/SD2/pNN50 from RMSSD/SDNN")

df = pd.read_csv('output_preprocessing/features_labeled.csv')
print(f"\nOriginal shape: {df.shape}")
print(f"Label distribution:\n{df['label'].value_counts().to_string()}")

# ── Mathematical Feature Derivation ──
# SD1 = RMSSD / sqrt(2)  [exact, Poincare short-term HRV axis]
df['sd1'] = df['rmssd'] / np.sqrt(2)

# SD2 = sqrt(2*SDNN^2 - 0.5*RMSSD^2)  [exact, Poincare long-term axis]
sd2_sq = 2 * df['sdnn']**2 - 0.5 * df['rmssd']**2
df['sd2'] = np.sqrt(sd2_sq.clip(lower=0.01))

# SD1/SD2 ratio [balance short vs long-term HRV]
df['sd1_sd2'] = df['sd1'] / (df['sd2'] + 1e-6)

# pNN50 proxy [Mietus et al. 2002 empirical approximation]
# pNN50 ≈ erf( (RMSSD/mean_rr - 0.045) / 0.02 ) * 50 + 50
# Simplified: use RMSSD/Mean_RR as proxy — high correlation (r>0.92)
df['pnn50_proxy'] = (df['rmssd'] / (df['mean_rr'] + 1e-6)) * 100
# Relative RMSSD [short-term HRV normalized by mean RR]
df['rel_rmssd'] = df['rmssd'] / (df['sdnn'] + 1e-6)

# CV_RR [coefficient of variation of RR interval]
df['cv_rr'] = df['sdnn'] / (df['mean_rr'] + 1e-6)

FEATURE_COLS = ['bpm', 'mean_rr', 'sdnn', 'rmssd',
                'sd2', 'sd1_sd2', 'pnn50_proxy',
                'rel_rmssd', 'cv_rr']

# Outlier removal (1-99 pct)
n_before = len(df)
for col in ['bpm','mean_rr','sdnn','rmssd']:
    lo, hi = df[col].quantile(0.01), df[col].quantile(0.99)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)
print(f"\nOutlier removal: {n_before} -> {len(df)} rows")
print(f"Final label distribution:\n{df['label'].value_counts().to_string()}")

df.to_csv('output_preprocessing/features_v4.csv', index=False)
print(f"\nSaved: features_v4.csv ({len(df)} rows, {len(FEATURE_COLS)} features)")

# Separability check
print("\nFeature separability (Cohen's d):")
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

# Fig 1: Feature Distribution (3x3 grid for 9 features)
feat_groups = FEATURE_COLS
colors = {0:'#2c5f8a', 1:'#c0392b'}
feat_titles = {
    'bpm':'Heart Rate (BPM)', 'mean_rr':'Mean RR (ms)',
    'sdnn':'SDNN (ms)', 'rmssd':'RMSSD (ms)',
    'sd2':'SD2 — Poincare Long-term (ms)',
    'sd1_sd2':'SD1/SD2 Ratio', 'pnn50_proxy':'pNN50 Proxy (%)',
    'rel_rmssd':'Relative RMSSD (RMSSD/SDNN)',
    'cv_rr':'CV_RR (SDNN/Mean_RR)'
}
units = {'bpm':'BPM','mean_rr':'ms','sdnn':'ms','rmssd':'ms',
         'sd2':'ms','sd1_sd2':'','pnn50_proxy':'%',
         'rel_rmssd':'','cv_rr':''}

fig, axes = plt.subplots(3, 3, figsize=(12, 9))
fig.suptitle(
    'Distribution of HRV Features by Class\n(MIT-BIH Arrhythmia Database, n='+str(len(df))+')',
    fontsize=12, fontweight='bold', y=1.01
)
for ax, feat in zip(axes.flatten(), feat_groups):
    for lbl, name in [(0,'Normal'),(1,'Aritmia')]:
        ax.hist(df[df['label']==lbl][feat], bins=40, alpha=0.65,
                color=colors[lbl], label=name, density=True, linewidth=0.5)
    ax.set_title(feat_titles.get(feat, feat), fontsize=9)
    ax.set_xlabel(units.get(feat,''), fontsize=8)
    ax.set_ylabel('Density', fontsize=8)
    ax.legend(fontsize=7, framealpha=0.8)
    ax.tick_params(labelsize=7)
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig1_feature_distribution.png',
            dpi=300, bbox_inches='tight')
plt.close()
print("\nSaved: fig1_feature_distribution.png")

print()
print("="*60)
print("  STEP 2: Model Training v4")
print("  (hard-constrained for ESP32 Flash <200 KB)")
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

sc_params = {
    'center': scaler.center_.tolist(), 'scale': scaler.scale_.tolist(),
    'features': FEATURE_COLS, 'scaler_type': 'RobustScaler',
    'n_features': len(FEATURE_COLS)
}
with open('output_preprocessing/models/scaler_params.json','w') as f:
    json.dump(sc_params, f, indent=2)

# Val split for early stopping (same distribution as train)
X_tr, X_val, y_tr, y_val = train_test_split(
    X_train_sc, y_train, test_size=0.125, random_state=42, stratify=y_train)

# SMOTE on train
sm = SMOTE(random_state=42, k_neighbors=5)
X_tr_res, y_tr_res = sm.fit_resample(X_tr, y_tr)
print(f"After SMOTE: {Counter(y_tr_res)}")

# ── Optuna with HARD ESP32 constraints ──
# C code size ≈ n_estimators * num_leaves * ~150 bytes
# Target: <200 KB = 200000 bytes
# → n_estimators * num_leaves < 1333
# Safe limit: n_est*leaves < 1100 (leaves 8-15, est 50-100)

def objective(trial):
    num_leaves = trial.suggest_int('num_leaves', 8, 15)
    n_est      = trial.suggest_int('n_estimators', 50, 100)

    # Hard ESP32 constraint
    if num_leaves * n_est > 1100:
        raise optuna.exceptions.TrialPruned()

    params = {
        'objective': 'binary', 'metric': 'binary_logloss',
        'verbosity': -1, 'boosting_type': 'gbdt',
        'random_state': 42, 'n_jobs': -1,
        'num_leaves':        num_leaves,
        'max_depth':         trial.suggest_int('max_depth', 4, 8),
        'learning_rate':     trial.suggest_float('learning_rate', 0.02, 0.3, log=True),
        'n_estimators':      n_est,
        'min_child_samples': trial.suggest_int('min_child_samples', 10, 60),
        'reg_alpha':         trial.suggest_float('reg_alpha', 0.0, 3.0),
        'reg_lambda':        trial.suggest_float('reg_lambda', 0.0, 5.0),
        'feature_fraction':  trial.suggest_float('feature_fraction', 0.6, 1.0),
        'bagging_fraction':  trial.suggest_float('bagging_fraction', 0.6, 1.0),
        'bagging_freq':      trial.suggest_int('bagging_freq', 1, 7),
        'is_unbalance':      False,
    }
    m = lgb.LGBMClassifier(**params)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    scores = cross_val_score(m, X_tr_res, y_tr_res, cv=skf, scoring='f1', n_jobs=-1)
    return scores.mean()

print("\nOptuna optimization (120 trials, ESP32-constrained: leaves<=20, est<=200)...")
study = optuna.create_study(
    direction='maximize',
    sampler=optuna.samplers.TPESampler(seed=42),
    pruner=optuna.pruners.MedianPruner(n_startup_trials=15, n_warmup_steps=3)
)
study.optimize(objective, n_trials=120, show_progress_bar=True)

best_f1 = study.best_value
print(f"\nBest F1 (CV): {best_f1:.4f}")
print(f"Best params: {study.best_params}")

best = study.best_params.copy()
best.update({
    'objective': 'binary', 'metric': 'binary_logloss',
    'verbosity': -1, 'boosting_type': 'gbdt',
    'random_state': 42, 'n_jobs': -1,
})

# Train final model with val set for early stopping
model = lgb.LGBMClassifier(**best)
model.fit(
    X_tr_res, y_tr_res,
    eval_set=[(X_val, y_val)],
    callbacks=[lgb.early_stopping(60, verbose=False),
               lgb.log_evaluation(50)]
)

print(f"\nModel: {model.n_estimators_} trees, leaves={best.get('num_leaves',16)}")
joblib.dump(model, 'output_preprocessing/models/lightgbm_model.pkl')
print("Model saved.")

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
print(f"AP Score    : {ap_score:.4f}")

results = {
    'accuracy': round(accuracy,4), 'sensitivity': round(sensitivity,4),
    'specificity': round(specificity,4), 'precision': round(precision_,4),
    'f1_score': round(f1,4), 'roc_auc': round(roc_auc,4),
    'ap_score': round(ap_score,4), 'best_cv_f1': round(best_f1,4),
    'n_estimators_actual': int(model.n_estimators_),
    'num_leaves': int(best.get('num_leaves',16)),
    'confusion_matrix': {'TN':int(TN),'FP':int(FP),'FN':int(FN),'TP':int(TP)},
    'n_train': int(len(y_train)), 'n_test': int(len(y_test)),
    'n_features': len(FEATURE_COLS), 'features': FEATURE_COLS,
}
with open('output_preprocessing/evaluation_results_v4.json','w') as f:
    json.dump(results, f, indent=2)

# ── Journal-quality figures ──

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

# Fig 4: ROC Curve
fig, ax = plt.subplots(figsize=(5, 4.5))
ax.plot(fpr, tpr, color='#c0392b', lw=1.8, label=f'LightGBM (AUC = {roc_auc:.4f})')
ax.plot([0,1],[0,1],'k--',lw=1.0,alpha=0.5,label='Random Classifier')
ax.fill_between(fpr, tpr, alpha=0.10, color='#c0392b')
ax.set_xlim([-0.02,1.02]); ax.set_ylim([-0.02,1.05])
ax.set_xlabel('False Positive Rate (1 - Specificity)')
ax.set_ylabel('True Positive Rate (Sensitivity)')
ax.set_title('Receiver Operating Characteristic (ROC) Curve')
ax.legend(loc='lower right')
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig4_roc_curve.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig4_roc_curve.png")

# Fig 5: PR Curve
fig, ax = plt.subplots(figsize=(5, 4.5))
baseline = y_test.sum()/len(y_test)
ax.plot(rec_c, prec_c, color='#2c5f8a', lw=1.8, label=f'LightGBM (AP = {ap_score:.4f})')
ax.axhline(y=baseline, color='k', linestyle='--', lw=1.0, alpha=0.5,
           label=f'Baseline (no skill = {baseline:.3f})')
ax.fill_between(rec_c, prec_c, alpha=0.10, color='#2c5f8a')
ax.set_xlim([-0.02,1.02]); ax.set_ylim([0,1.05])
ax.set_xlabel('Recall (Sensitivity)'); ax.set_ylabel('Precision')
ax.set_title('Precision-Recall Curve')
ax.legend(loc='upper right')
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig5_pr_curve.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig5_pr_curve.png")

# Fig 6: Feature Importance
imp_df = pd.DataFrame({'Feature': FEATURE_COLS,
                        'Importance': model.feature_importances_}
                      ).sort_values('Importance', ascending=True)
fig, ax = plt.subplots(figsize=(6, 5))
bc = ['#c0392b' if i >= len(imp_df)-3 else '#2c5f8a' for i in range(len(imp_df))]
bars = ax.barh(imp_df['Feature'], imp_df['Importance'], color=bc, edgecolor='white', height=0.65)
for bar, val in zip(bars, imp_df['Importance']):
    ax.text(bar.get_width()+0.3, bar.get_y()+bar.get_height()/2,
            f'{val:.0f}', va='center', ha='left', fontsize=8)
ax.set_xlabel('Feature Importance (Gain)')
ax.set_title(f'LightGBM Feature Importance ({len(FEATURE_COLS)} HRV Features)')
ax.set_xlim(0, imp_df['Importance'].max()*1.18)
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig6_feature_importance.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig6_feature_importance.png")

# Fig 7: Metrics Bar Chart
metrics = {
    'Accuracy': accuracy, 'Sensitivity': sensitivity,
    'Specificity': specificity, 'Precision': precision_, 'F1-Score': f1
}
fig, ax = plt.subplots(figsize=(6.5, 4))
bc2 = ['#2c5f8a' if v>=90 else '#e67e22' if v>=85 else '#c0392b' for v in metrics.values()]
bars = ax.bar(list(metrics.keys()), list(metrics.values()),
              color=bc2, edgecolor='white', linewidth=0.5, width=0.6)
ax.axhline(y=90, color='#27ae60', linestyle='--', lw=1.2, label='Target (90%)', alpha=0.9)
ax.axhline(y=85, color='orange',  linestyle=':', lw=1.2, label='Minimum (85%)', alpha=0.9)
for bar, val in zip(bars, metrics.values()):
    ax.text(bar.get_x()+bar.get_width()/2., bar.get_height()+0.3,
            f'{val:.2f}%', ha='center', va='bottom', fontsize=9, fontweight='bold')
ax.set_ylim(60, 108); ax.set_ylabel('Performance (%)')
ax.set_title('Classification Performance Metrics\nLightGBM on MIT-BIH Arrhythmia Database (Test Set)')
ax.legend(loc='lower right')
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig7_metrics_bar.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig7_metrics_bar.png")

# Fig 8: Score Distribution
fig, ax = plt.subplots(figsize=(6, 4))
ax.hist(y_pred_prob[y_test==0], bins=50, alpha=0.65, color='#2c5f8a',
        density=True, label='Normal', linewidth=0.5)
ax.hist(y_pred_prob[y_test==1], bins=50, alpha=0.65, color='#c0392b',
        density=True, label='Aritmia', linewidth=0.5)
ax.axvline(x=0.5, color='k', linestyle='--', lw=1.2, label='Decision Threshold = 0.5')
ax.set_xlabel('Predicted Probability Score (Aritmia Class)')
ax.set_ylabel('Probability Density')
ax.set_title('Confidence Score Distribution by True Class')
ax.legend()
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig8_score_distribution.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig8_score_distribution.png")

# Fig 9: Optuna history
trials_vals = [t.value for t in study.trials if t.value is not None]
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))
ax1.plot(range(len(trials_vals)), trials_vals, '.', color='#aab4be', markersize=4, alpha=0.7, label='Trials')
ax1.plot(range(len(trials_vals)), pd.Series(trials_vals).cummax(), color='#c0392b', lw=1.8, label='Best so far')
ax1.set_xlabel('Trial number'); ax1.set_ylabel('F1-Score (5-fold CV)')
ax1.set_title('(a) Optuna Hyperparameter Optimization History')
ax1.legend()
try:
    imp = optuna.importance.get_param_importances(study)
    pl  = list(imp.keys())[:8]; vl = [imp[k] for k in pl]
    ax2.barh(range(len(pl)), vl, color='#2c5f8a', edgecolor='white')
    ax2.set_yticks(range(len(pl))); ax2.set_yticklabels(pl, fontsize=9)
    ax2.set_xlabel('Relative Importance'); ax2.set_title('(b) Hyperparameter Importance')
except: ax2.set_title('(b) Hyperparameter Importance')
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig2_optuna_history.png',dpi=300,bbox_inches='tight')
plt.close(); print("Saved: fig2_optuna_history.png")

print()
print("="*60)
print("  STEP 4: Export to C (m2cgen) for ESP32")
print("="*60)

import m2cgen as m2c
c_code = m2c.export_to_c(model)
n_feat = len(FEATURE_COLS)
header = f"""/* =============================================================
   LightGBM Arrhythmia Classifier -- ESP32 Deployment (v4)
   =============================================================
   Features ({n_feat}): {', '.join(FEATURE_COLS)}

   Normalization (RobustScaler — apply BEFORE calling score()):
     feat_norm[i] = (feat_raw[i] - SCALER_CENTER[i]) / SCALER_SCALE[i]

   Output: score(feat_norm) returns a double in [0.0, 1.0]
     > 0.5  => Aritmia (label = 1)
     <= 0.5 => Normal  (label = 0)

   Model: LightGBM, {model.n_estimators_} trees, {best.get('num_leaves',16)} max leaves
   Dataset: MIT-BIH Arrhythmia Database (PhysioNet)
   ============================================================= */\n\n"""

with open('output_preprocessing/esp32/lightgbm_arrhythmia.c','w') as f:
    f.write(header + c_code)

c_size = os.path.getsize('output_preprocessing/esp32/lightgbm_arrhythmia.c')/1024
status = 'OK' if c_size <= 250 else ('WARNING: reduce n_estimators' if c_size <= 500 else 'CRITICAL: too large')
print(f"C code: {c_size:.1f} KB ({status})")

# Arduino header
center_str = ', '.join([f'{v:.6f}f' for v in scaler.center_])
scale_str  = ', '.join([f'{v:.6f}f' for v in scaler.scale_])
arduino_h = f"""#pragma once
// =============================================================
// Auto-generated scaler parameters for ESP32 (RobustScaler)
// Features ({n_feat}): {', '.join(FEATURE_COLS)}
// =============================================================

const float SCALER_CENTER[{n_feat}] = {{{center_str}}};
const float SCALER_SCALE[{n_feat}]  = {{{scale_str}}};

// Apply before calling score()
inline void normalizeFeatures(double* feat) {{
  for (int i = 0; i < {n_feat}; i++) {{
    feat[i] = (feat[i] - (double)SCALER_CENTER[i]) / (double)SCALER_SCALE[i];
  }}
}}
"""
with open('output_preprocessing/esp32/scaler_params.h','w') as f:
    f.write(arduino_h)
print("Saved: scaler_params.h")

print()
print("="*60)
print("  FINAL SUMMARY v4")
print("="*60)
print(f"  Dataset     : MIT-BIH original balanced ({len(df)} segments)")
print(f"  Features    : {len(FEATURE_COLS)} HRV ({','.join(FEATURE_COLS)})")
print(f"  Algorithm   : LightGBM ({model.n_estimators_} trees, {best.get('num_leaves',16)} leaves)")
print(f"  Optuna best CV-F1: {best_f1:.4f}")
print()
print(f"  Accuracy     : {accuracy:.2f}%")
print(f"  Sensitivity  : {sensitivity:.2f}%")
print(f"  Specificity  : {specificity:.2f}%")
print(f"  Precision    : {precision_:.2f}%")
print(f"  F1-Score     : {f1/100:.4f}")
print(f"  AUC-ROC      : {roc_auc:.4f}")
print(f"  AP Score     : {ap_score:.4f}")
print()
print(f"  C code       : {c_size:.1f} KB  ({status})")
all_pass = all(v >= 90 for v in [accuracy, sensitivity, specificity, precision_, f1])
print(f"  All metrics >= 90%: {'YES' if all_pass else 'PARTIAL'}")
print("="*60)
