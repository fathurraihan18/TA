# -*- coding: utf-8 -*-
"""
PIPELINE v2 — Perbaikan dari run_pipeline.py
Perubahan utama:
1. Kembali ke stratified random split (standard literatur, tidak ada distribusi shift)
2. Hapus early_stopping — Optuna sudah optimalkan n_estimators via CV
3. Ganti stress_index (sering di-cap) dengan log_sdnn_rmssd (lebih stabil)
4. Tambah fitur relative_rmssd = rmssd/sdnn (inversi hrv_balance)
5. Gunakan validasi terpisah dari train set untuk early stopping
"""
import os, sys, json, warnings
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import seaborn as sns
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
print("  STEP 1: Feature Engineering (v2)")
print("="*60)

df_raw = pd.read_csv('output_preprocessing/features_labeled.csv')
df = df_raw.copy()

# Feature Engineering v2
df['cv_rr']          = df['sdnn'] / (df['mean_rr'] + 1e-6)
df['pnn50_proxy']    = df['rmssd'] / (df['mean_rr'] + 1e-6)
# log(sdnn/rmssd) — lebih stabil dari stress_index, tidak perlu cap
df['log_sdnn_rmssd'] = np.log((df['sdnn'] / (df['rmssd'] + 1e-6)).clip(0.01, 100))
# relative_rmssd: RMSSD dominan = aritmia jangka pendek
df['rel_rmssd']      = df['rmssd'] / (df['sdnn'] + 1e-6)

# Outlier removal: clip IQR per fitur (1-99 pct)
n_before = len(df)
for col in ['bpm', 'mean_rr', 'sdnn', 'rmssd']:
    lo, hi = df[col].quantile(0.01), df[col].quantile(0.99)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)
removed = n_before - len(df)
print(f"Outlier removal: {n_before} -> {len(df)} rows (removed {removed})")

FEATURE_COLS = ['bpm', 'mean_rr', 'sdnn', 'rmssd',
                'cv_rr', 'pnn50_proxy', 'log_sdnn_rmssd', 'rel_rmssd']

df.to_csv('output_preprocessing/features_enhanced.csv', index=False)
print(f"Saved: features_enhanced.csv ({len(df)} rows, {len(FEATURE_COLS)} features)")

# Separability check
print("\nFeature separability (Cohen's d):")
from scipy import stats
rows = []
for f in FEATURE_COLS:
    n0 = df[df['label']==0][f]
    n1 = df[df['label']==1][f]
    pool_std = np.sqrt((n0.std()**2 + n1.std()**2)/2)
    d = abs(n0.mean()-n1.mean())/(pool_std+1e-9)
    rows.append({'Feature': f, 'Normal_mean': round(n0.mean(),3),
                 'Arrhy_mean': round(n1.mean(),3), "Cohen_d": round(d,3)})
sep_df = pd.DataFrame(rows).sort_values('Cohen_d', ascending=False)
print(sep_df.to_string(index=False))

# Fig 1: Feature Distribution
feat_plot = ['sdnn','rmssd','cv_rr','pnn50_proxy','log_sdnn_rmssd','rel_rmssd']
units  = {'sdnn':'ms','rmssd':'ms','cv_rr':'','pnn50_proxy':'',
          'log_sdnn_rmssd':'log','rel_rmssd':''}
titles = {'sdnn':'SDNN','rmssd':'RMSSD','cv_rr':'CV_RR (SDNN/RR)',
          'pnn50_proxy':'pNN50 Proxy (RMSSD/RR)',
          'log_sdnn_rmssd':'log(SDNN/RMSSD)','rel_rmssd':'Relative RMSSD'}
colors = {0:'#2c5f8a', 1:'#c0392b'}

fig, axes = plt.subplots(2, 3, figsize=(10, 6))
fig.suptitle('Distribution of HRV Features by Class\n(MIT-BIH Arrhythmia Database, n='+str(len(df))+')',
             fontsize=11, fontweight='bold', y=1.01)
for ax, feat in zip(axes.flatten(), feat_plot):
    for lbl, lbl_name in [(0,'Normal'),(1,'Aritmia')]:
        ax.hist(df[df['label']==lbl][feat], bins=40, alpha=0.65,
                color=colors[lbl], label=lbl_name, density=True, linewidth=0.5)
    ax.set_title(titles[feat]); ax.set_xlabel(units[feat])
    ax.set_ylabel('Probability Density'); ax.legend(frameon=True)
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig1_feature_distribution.png',
            dpi=300, bbox_inches='tight')
plt.close()
print("Saved: fig1_feature_distribution.png")

print()
print("="*60)
print("  STEP 2: Model Training (v2 — stratified split, no early stopping)")
print("="*60)

from sklearn.model_selection import (StratifiedKFold, train_test_split,
                                      cross_val_score)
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

# Stratified random split 80:20 — consistent with literature
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.20, random_state=42, stratify=y
)
print(f"Train: {len(y_train)} | Test: {len(y_test)}")
print(f"Train class: Normal={sum(y_train==0)}, Aritmia={sum(y_train==1)}")
print(f"Test  class: Normal={sum(y_test==0)},  Aritmia={sum(y_test==1)}")

# Scaler
scaler = RobustScaler()
X_train_sc = scaler.fit_transform(X_train)
X_test_sc  = scaler.transform(X_test)

sc_params = {'center': scaler.center_.tolist(), 'scale': scaler.scale_.tolist(),
             'features': FEATURE_COLS, 'scaler_type': 'RobustScaler'}
with open('output_preprocessing/models/scaler_params.json','w') as f:
    json.dump(sc_params, f, indent=2)
print("Scaler saved.")

# Split training further for early-stopping validation (10% of train)
X_tr, X_val, y_tr, y_val = train_test_split(
    X_train_sc, y_train, test_size=0.125, random_state=42, stratify=y_train
)
print(f"Effective train: {len(y_tr)} | Val (ES): {len(y_val)}")

# SMOTE on training (not validation/test)
sm = SMOTE(random_state=42, k_neighbors=5)
X_tr_res, y_tr_res = sm.fit_resample(X_tr, y_tr)
print(f"After SMOTE: {Counter(y_tr_res)}")

# Optuna
def objective(trial):
    params = {
        'objective': 'binary', 'metric': 'binary_logloss',
        'verbosity': -1, 'boosting_type': 'gbdt',
        'random_state': 42, 'n_jobs': -1,
        'num_leaves':        trial.suggest_int('num_leaves', 20, 100),
        'max_depth':         trial.suggest_int('max_depth', 4, 14),
        'learning_rate':     trial.suggest_float('learning_rate', 0.01, 0.2, log=True),
        'n_estimators':      trial.suggest_int('n_estimators', 200, 800),
        'min_child_samples': trial.suggest_int('min_child_samples', 5, 50),
        'reg_alpha':         trial.suggest_float('reg_alpha', 0.0, 3.0),
        'reg_lambda':        trial.suggest_float('reg_lambda', 0.0, 5.0),
        'feature_fraction':  trial.suggest_float('feature_fraction', 0.5, 1.0),
        'bagging_fraction':  trial.suggest_float('bagging_fraction', 0.5, 1.0),
        'bagging_freq':      trial.suggest_int('bagging_freq', 1, 7),
        'min_split_gain':    trial.suggest_float('min_split_gain', 0.0, 0.5),
    }
    m = lgb.LGBMClassifier(**params)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    scores = cross_val_score(m, X_tr_res, y_tr_res, cv=skf, scoring='f1', n_jobs=-1)
    return scores.mean()

print("\nRunning Optuna optimization (100 trials)...")
study = optuna.create_study(direction='maximize',
                            sampler=optuna.samplers.TPESampler(seed=42))
study.optimize(objective, n_trials=100, show_progress_bar=True)

best_f1 = study.best_value
print(f"\nBest F1 (5-fold CV): {best_f1:.4f}")
print(f"Best params: {study.best_params}")

# Train final model — NO early stopping, use best n_estimators from Optuna
best = study.best_params.copy()
best.update({'objective': 'binary', 'metric': 'binary_logloss',
             'verbosity': -1, 'boosting_type': 'gbdt',
             'random_state': 42, 'n_jobs': -1})

model = lgb.LGBMClassifier(**best)
# Use validation set for early stopping with same distribution
model.fit(
    X_tr_res, y_tr_res,
    eval_set=[(X_val, y_val)],
    callbacks=[lgb.early_stopping(50, verbose=False),
               lgb.log_evaluation(50)]
)

print(f"Model trained. Trees: {model.n_estimators_}")
joblib.dump(model, 'output_preprocessing/models/lightgbm_model.pkl')
print("Model saved.")

# Fig 2: Optuna history
trials_vals = [t.value for t in study.trials if t.value is not None]
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))
ax1.plot(range(len(trials_vals)), trials_vals, '.', color='#aab4be',
         markersize=4, alpha=0.7, label='Individual trials')
ax1.plot(range(len(trials_vals)), pd.Series(trials_vals).cummax(),
         color='#c0392b', lw=1.8, label='Best so far')
ax1.set_xlabel('Trial number'); ax1.set_ylabel('F1-Score (5-fold CV)')
ax1.set_title('(a) Optuna Optimization History'); ax1.legend()

try:
    imp = optuna.importance.get_param_importances(study)
    params_list = list(imp.keys())[:8]
    vals_list   = [imp[k] for k in params_list]
    ax2.barh(range(len(params_list)), vals_list, color='#2c5f8a', edgecolor='white')
    ax2.set_yticks(range(len(params_list)))
    ax2.set_yticklabels(params_list, fontsize=9)
    ax2.set_xlabel('Relative Importance')
    ax2.set_title('(b) Hyperparameter Importance')
except Exception as e:
    print(f"Importance plot skipped: {e}")
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig2_optuna_history.png',
            dpi=300, bbox_inches='tight')
plt.close()
print("Saved: fig2_optuna_history.png")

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
precision   = TP/(TP+FP)*100
f1          = 2*precision*sensitivity/(precision+sensitivity)
fpr, tpr, _ = roc_curve(y_test, y_pred_prob)
roc_auc     = auc(fpr, tpr)
prec_c, rec_c, _ = precision_recall_curve(y_test, y_pred_prob)
ap_score    = average_precision_score(y_test, y_pred_prob)

print(f"Accuracy    : {accuracy:.2f}%")
print(f"Sensitivity : {sensitivity:.2f}%")
print(f"Specificity : {specificity:.2f}%")
print(f"Precision   : {precision:.2f}%")
print(f"F1-Score    : {f1/100:.4f}")
print(f"AUC-ROC     : {roc_auc:.4f}")
print(f"AP Score    : {ap_score:.4f}")

results = {
    'accuracy': round(accuracy,4), 'sensitivity': round(sensitivity,4),
    'specificity': round(specificity,4), 'precision': round(precision,4),
    'f1_score': round(f1,4), 'roc_auc': round(roc_auc,4),
    'ap_score': round(ap_score,4), 'best_cv_f1': round(best_f1,4),
    'n_estimators': int(model.n_estimators_),
    'confusion_matrix': {'TN':int(TN),'FP':int(FP),'FN':int(FN),'TP':int(TP)},
    'best_hyperparams': best,
    'n_train': int(len(y_train)), 'n_test': int(len(y_test)),
    'n_features': len(FEATURE_COLS), 'features': FEATURE_COLS,
}
with open('output_preprocessing/evaluation_results_v2.json','w') as f:
    json.dump(results, f, indent=2)

# ── Figures ──
# Fig 3: Confusion Matrix
fig, ax = plt.subplots(figsize=(4.5, 3.8))
cm_norm = cm.astype('float') / cm.sum(axis=1)[:, np.newaxis]
im = ax.imshow(cm, cmap='Blues', vmin=0)
thresh = cm.max()/2.0
for i in range(2):
    for j in range(2):
        clr = 'white' if cm[i,j]>thresh else '#1a1a1a'
        ax.text(j, i, f'{cm[i,j]}\n({cm_norm[i,j]*100:.1f}%)',
                ha='center', va='center', color=clr, fontsize=10, fontweight='bold')
ax.set_xticks([0,1]); ax.set_yticks([0,1])
ax.set_xticklabels(['Normal','Aritmia']); ax.set_yticklabels(['Normal','Aritmia'])
ax.set_xlabel('Predicted Label'); ax.set_ylabel('True Label')
ax.set_title('Confusion Matrix — LightGBM (Test Set)'); ax.grid(False)
plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig3_confusion_matrix.png',dpi=300,bbox_inches='tight')
plt.close()
print("Saved: fig3_confusion_matrix.png")

# Fig 4: ROC
fig, ax = plt.subplots(figsize=(5,4.5))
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
plt.close()
print("Saved: fig4_roc_curve.png")

# Fig 5: PR Curve
fig, ax = plt.subplots(figsize=(5,4.5))
ax.plot(rec_c, prec_c, color='#2c5f8a', lw=1.8, label=f'LightGBM (AP = {ap_score:.4f})')
baseline = y_test.sum()/len(y_test)
ax.axhline(y=baseline, color='k', linestyle='--', lw=1.0, alpha=0.5,
           label=f'Baseline ({baseline:.3f})')
ax.fill_between(rec_c, prec_c, alpha=0.10, color='#2c5f8a')
ax.set_xlim([-0.02,1.02]); ax.set_ylim([0,1.05])
ax.set_xlabel('Recall (Sensitivity)'); ax.set_ylabel('Precision')
ax.set_title('Precision-Recall Curve'); ax.legend(loc='upper right')
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig5_pr_curve.png',dpi=300,bbox_inches='tight')
plt.close()
print("Saved: fig5_pr_curve.png")

# Fig 6: Feature Importance
imp_df = pd.DataFrame({'Feature': FEATURE_COLS,
                        'Importance': model.feature_importances_}
                      ).sort_values('Importance', ascending=True)
fig, ax = plt.subplots(figsize=(6,4))
bc = ['#c0392b' if i >= len(imp_df)-3 else '#2c5f8a' for i in range(len(imp_df))]
bars = ax.barh(imp_df['Feature'], imp_df['Importance'],
               color=bc, edgecolor='white', linewidth=0.5, height=0.65)
for bar, val in zip(bars, imp_df['Importance']):
    ax.text(bar.get_width()+0.5, bar.get_y()+bar.get_height()/2,
            f'{val:.0f}', va='center', ha='left', fontsize=8)
ax.set_xlabel('Feature Importance (Gain)')
ax.set_title('LightGBM Feature Importance')
ax.set_xlim(0, imp_df['Importance'].max()*1.18)
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig6_feature_importance.png',dpi=300,bbox_inches='tight')
plt.close()
print("Saved: fig6_feature_importance.png")

# Fig 7: Metrics Bar
metrics = {'Accuracy': accuracy, 'Sensitivity': sensitivity,
           'Specificity': specificity, 'Precision': precision, 'F1-Score': f1}
fig, ax = plt.subplots(figsize=(6.5,4))
bc2 = ['#2c5f8a' if v >= 90 else '#e67e22' if v >= 85 else '#c0392b'
       for v in metrics.values()]
bars = ax.bar(list(metrics.keys()), list(metrics.values()),
              color=bc2, edgecolor='white', linewidth=0.5, width=0.6)
ax.axhline(y=90, color='#27ae60', linestyle='--', lw=1.2,
           label='Target (90%)', alpha=0.8)
ax.axhline(y=85, color='orange', linestyle=':', lw=1.2,
           label='Minimum (85%)', alpha=0.8)
for bar, val in zip(bars, metrics.values()):
    ax.text(bar.get_x()+bar.get_width()/2., bar.get_height()+0.4,
            f'{val:.2f}%', ha='center', va='bottom', fontsize=9, fontweight='bold')
ax.set_ylim(60, 108); ax.set_ylabel('Performance (%)')
ax.set_title('Classification Performance Metrics — LightGBM on MIT-BIH Test Set')
ax.legend(loc='lower right')
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig7_metrics_bar.png',dpi=300,bbox_inches='tight')
plt.close()
print("Saved: fig7_metrics_bar.png")

# Fig 8: Confidence Score Distribution
fig, ax = plt.subplots(figsize=(6,4))
ax.hist(y_pred_prob[y_test==0], bins=50, alpha=0.65, color='#2c5f8a',
        density=True, label='Normal', linewidth=0.5)
ax.hist(y_pred_prob[y_test==1], bins=50, alpha=0.65, color='#c0392b',
        density=True, label='Aritmia', linewidth=0.5)
ax.axvline(x=0.5, color='k', linestyle='--', lw=1.2, label='Decision Threshold=0.5')
ax.set_xlabel('Predicted Probability (Aritmia Class)')
ax.set_ylabel('Probability Density')
ax.set_title('Confidence Score Distribution by True Class')
ax.legend()
plt.tight_layout()
plt.savefig('output_preprocessing/figures/fig8_score_distribution.png',dpi=300,bbox_inches='tight')
plt.close()
print("Saved: fig8_score_distribution.png")

print()
print("="*60)
print("  STEP 4: Export to C (m2cgen)")
print("="*60)

import m2cgen as m2c
c_code = m2c.export_to_c(model)
header = """/* ============================================================
   LightGBM Arrhythmia Classifier -- ESP32 Deployment
   Features (8): bpm, mean_rr, sdnn, rmssd,
                 cv_rr, pnn50_proxy, log_sdnn_rmssd, rel_rmssd
   Output: score() > 0.5 -> Aritmia (1), else Normal (0)
   Dataset: MIT-BIH Arrhythmia Database
   ============================================================ */\n\n"""
with open('output_preprocessing/esp32/lightgbm_arrhythmia.c','w') as f:
    f.write(header + c_code)
c_size = os.path.getsize('output_preprocessing/esp32/lightgbm_arrhythmia.c')/1024
print(f"C code: {c_size:.1f} KB {'(OK)' if c_size<=300 else '(WARNING: too large)'}")

center_str = ', '.join([f'{v:.6f}f' for v in scaler.center_])
scale_str  = ', '.join([f'{v:.6f}f' for v in scaler.scale_])
arduino_h  = f"""#pragma once
// Auto-generated RobustScaler parameters for ESP32
// Features: {', '.join(FEATURE_COLS)}
const float SCALER_CENTER[8] = {{{center_str}}};
const float SCALER_SCALE[8]  = {{{scale_str}}};
inline void normalizeFeatures(double* feat) {{
  for (int i = 0; i < 8; i++) feat[i] = (feat[i]-SCALER_CENTER[i])/SCALER_SCALE[i];
}}
"""
with open('output_preprocessing/esp32/scaler_params.h','w') as f:
    f.write(arduino_h)
print("Saved: scaler_params.h")

print()
print("="*60)
print("  FINAL SUMMARY")
print("="*60)
print(f"  Dataset     : MIT-BIH ({len(df)} segments, stratified 80:20 split)")
print(f"  Features    : {len(FEATURE_COLS)} HRV features")
print(f"  Algorithm   : LightGBM ({model.n_estimators_} trees)")
print(f"  Optuna best CV F1 : {best_f1:.4f}")
print()
print(f"  Accuracy     : {accuracy:.2f}%")
print(f"  Sensitivity  : {sensitivity:.2f}%")
print(f"  Specificity  : {specificity:.2f}%")
print(f"  Precision    : {precision:.2f}%")
print(f"  F1-Score     : {f1/100:.4f}")
print(f"  AUC-ROC      : {roc_auc:.4f}")
print()
print(f"  C code size  : {c_size:.1f} KB")
all_pass = all(v >= 90 for v in [accuracy, sensitivity, specificity, precision, f1])
print(f"  All metrics >= 90%: {'YES' if all_pass else 'Partial'}")
print("="*60)
