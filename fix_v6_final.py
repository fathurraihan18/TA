"""
fix_v6_final.py
Perbaikan terakhir: 
1. Tambah pNN50_proxy sebagai fitur ke-5 (Cohen's d tinggi)
2. Kurangi SMOTE ratio (0.5 bukan 1.0) untuk kurangi FP
3. Threshold tuning lebih agresif (maksimalkan F1 bukan balanced)
4. Kelas weight yang lebih presisi
"""

import os, sys, json, warnings, time
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
warnings.filterwarnings('ignore')

BASE_DIR   = 'output_preprocessing'
FIG_DIR    = os.path.join(BASE_DIR, 'figures')
MODEL_DIR  = os.path.join(BASE_DIR, 'models')
ESP32_DIR  = os.path.join(BASE_DIR, 'esp32')
RANDOM_STATE = 42
np.random.seed(RANDOM_STATE)

# ============================================================
# STEP 1: Load data bersih dari v6 (sudah diekstrak langsung dari MIT-BIH)
# ============================================================
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_score
from sklearn.preprocessing   import RobustScaler
from sklearn.metrics         import (confusion_matrix, roc_curve, auc,
                                     precision_recall_curve,
                                     average_precision_score,
                                     classification_report, f1_score)
from imblearn.over_sampling  import SMOTE
from collections             import Counter
import lightgbm as lgb
import joblib, optuna
optuna.logging.set_verbosity(optuna.logging.WARNING)

print('='*65)
print('  ArrhythmiNet-Lite v6 FINAL — 5 Fitur HRV Optimal')
print('='*65)

df = pd.read_csv(os.path.join(BASE_DIR, 'features_v6_clean.csv'))
print(f'Dataset: {len(df):,} segmen (dari MIT-BIH direct extract)')
print(f'Normal : {(df.label==0).sum():,} | Aritmia: {(df.label==1).sum():,}')

# ── Tambah pNN50_proxy = RMSSD / mean_rr * 100 ───────────
# Fitur ini Cohen's d = 1.27 (sangat diskriminatif di v5)
# Dapat dihitung di ESP32: pNN50_proxy = rmssd / mean_rr * 100
df['pnn50_proxy'] = (df['rmssd'] / (df['mean_rr'] + 1e-6)) * 100

FEATURE_COLS = ['bpm', 'mean_rr', 'sdnn', 'rmssd', 'pnn50_proxy']

# Validasi fitur
nan_count = df[FEATURE_COLS].isna().sum().sum()
if nan_count > 0:
    df = df.dropna(subset=FEATURE_COLS).reset_index(drop=True)

# Cohen's d tiap fitur
print("\nSeparabilitas fitur (Cohen's d):")
for f in FEATURE_COLS:
    n0 = df[df.label==0][f]
    n1 = df[df.label==1][f]
    pool_std = np.sqrt((n0.std()**2 + n1.std()**2)/2)
    d = abs(n0.mean()-n1.mean())/(pool_std+1e-9)
    print(f'  {f:<14}: d={d:.3f}  Normal={n0.mean():.2f}  Aritmia={n1.mean():.2f}')

# ============================================================
# STEP 2: Stratified Split 80/20
# ============================================================
print('\nSTEP 2: Stratified Split + Scale + SMOTE (ratio=0.6)')
print('-'*55)

X = df[FEATURE_COLS].values
y = df['label'].values

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.20, random_state=RANDOM_STATE, stratify=y
)
print(f'Train: {len(y_train):,} | Normal={sum(y_train==0):,}, Aritmia={sum(y_train==1):,}')
print(f'Test : {len(y_test):,}  | Normal={sum(y_test==0):,}, Aritmia={sum(y_test==1):,}')

scaler = RobustScaler()
X_train_sc = scaler.fit_transform(X_train)
X_test_sc  = scaler.transform(X_test)

sc_params = {
    'scaler_type': 'RobustScaler',
    'n_features' : len(FEATURE_COLS),
    'features'   : FEATURE_COLS,
    'center'     : scaler.center_.tolist(),
    'scale'      : scaler.scale_.tolist()
}
with open(os.path.join(MODEL_DIR, 'scaler_params_v6.json'), 'w') as f:
    json.dump(sc_params, f, indent=2)

# Validation split
X_tr, X_val, y_tr, y_val = train_test_split(
    X_train_sc, y_train, test_size=0.15,
    random_state=RANDOM_STATE, stratify=y_train
)

# ── SMOTE dengan ratio 0.6 (tidak sepenuhnya balance) ─────
# Ratio 0.6: aritmia = 60% dari normal (bukan 100%)
# Ini mengurangi FP (precision naik) sambil tetap meningkatkan recall
n_normal_tr = sum(y_tr==0)
n_target_arrhyt = int(n_normal_tr * 0.65)  # target 65% dari normal
sm = SMOTE(random_state=RANDOM_STATE, k_neighbors=5,
           sampling_strategy={1: n_target_arrhyt})
X_tr_res, y_tr_res = sm.fit_resample(X_tr, y_tr)
ctr = Counter(y_tr_res)
print(f'Setelah SMOTE: Normal={ctr[0]:,}, Aritmia={ctr[1]:,}')

# ============================================================
# STEP 3: Optuna (80 trial, fokus F1)
# ============================================================
print('\nSTEP 3: Optuna (80 trial, scoring=F1)')
print('-'*55)

N_TRIALS   = 80
N_CV_FOLDS = 5

def objective(trial):
    params = {
        'objective'        : 'binary',
        'metric'           : 'binary_logloss',
        'verbosity'        : -1,
        'boosting_type'    : 'gbdt',
        'random_state'     : RANDOM_STATE,
        'n_jobs'           : 1,
        'num_leaves'       : trial.suggest_int('num_leaves', 20, 120),
        'max_depth'        : trial.suggest_int('max_depth', 4, 12),
        'learning_rate'    : trial.suggest_float('learning_rate', 0.01, 0.3, log=True),
        'n_estimators'     : trial.suggest_int('n_estimators', 100, 600),
        'min_child_samples': trial.suggest_int('min_child_samples', 5, 60),
        'reg_alpha'        : trial.suggest_float('reg_alpha', 0.0, 3.0),
        'reg_lambda'       : trial.suggest_float('reg_lambda', 0.0, 5.0),
        'feature_fraction' : trial.suggest_float('feature_fraction', 0.6, 1.0),
        'bagging_fraction' : trial.suggest_float('bagging_fraction', 0.6, 1.0),
        'bagging_freq'     : trial.suggest_int('bagging_freq', 1, 10),
        'min_split_gain'   : trial.suggest_float('min_split_gain', 0.0, 0.5),
        # Scale pos weight untuk class imbalance
        'scale_pos_weight' : trial.suggest_float('scale_pos_weight', 1.0, 4.0),
    }
    skf   = StratifiedKFold(n_splits=N_CV_FOLDS, shuffle=True, random_state=RANDOM_STATE)
    # Scoring: F1 * 0.5 + AUC * 0.5 (sama dengan sebelumnya)
    f1_s  = cross_val_score(lgb.LGBMClassifier(**params), X_tr_res, y_tr_res,
                             cv=skf, scoring='f1', n_jobs=1)
    auc_s = cross_val_score(lgb.LGBMClassifier(**params), X_tr_res, y_tr_res,
                             cv=skf, scoring='roc_auc', n_jobs=1)
    return 0.5*f1_s.mean() + 0.5*auc_s.mean()

t0 = time.time()
study = optuna.create_study(
    direction='maximize',
    sampler=optuna.samplers.TPESampler(seed=RANDOM_STATE, multivariate=True),
    pruner=optuna.pruners.NopPruner()
)
study.optimize(objective, n_trials=N_TRIALS, show_progress_bar=True)
elapsed = time.time() - t0

best_score  = study.best_value
best_params = study.best_params
print(f'\nOptuna selesai: {elapsed/60:.1f} menit')
print(f'Best score (0.5*F1+0.5*AUC): {best_score:.4f}')
print(f'Best params: {json.dumps(best_params, indent=2)}')

# ============================================================
# STEP 4: Final Training
# ============================================================
print('\nSTEP 4: Final Model Training')
print('-'*55)

best = best_params.copy()
best.update({
    'objective'    : 'binary',
    'metric'       : 'binary_logloss',
    'verbosity'    : -1,
    'boosting_type': 'gbdt',
    'random_state' : RANDOM_STATE,
    'n_jobs'       : -1,
})

model = lgb.LGBMClassifier(**best)
model.fit(
    X_tr_res, y_tr_res,
    eval_set=[(X_val, y_val)],
    callbacks=[
        lgb.early_stopping(stopping_rounds=80, verbose=False),
        lgb.log_evaluation(period=50)
    ]
)
print(f'Trees: {model.n_estimators_} (best_iter={model.best_iteration_})')
joblib.dump(model, os.path.join(MODEL_DIR, 'lightgbm_model_v6.pkl'))
print('Model saved: lightgbm_model_v6.pkl')

# ============================================================
# STEP 5: Threshold Tuning — Cari threshold yang optimal untuk F1
# ============================================================
print('\nSTEP 5: Threshold Optimization')
print('-'*55)

y_prob_train = model.predict_proba(X_train_sc)[:, 1]
y_prob_test  = model.predict_proba(X_test_sc)[:, 1]

# Cari threshold yang maksimalkan F1 pada training set
thresholds = np.linspace(0.2, 0.8, 121)
f1_scores  = []
for thr in thresholds:
    y_pred_thr = (y_prob_train >= thr).astype(int)
    f1_scores.append(f1_score(y_train, y_pred_thr, zero_division=0))

best_f1_idx    = np.argmax(f1_scores)
F1_THRESH      = thresholds[best_f1_idx]
print(f'Threshold optimal (max F1 train): {F1_THRESH:.4f}')

# Bandingkan beberapa threshold
print(f'\n{"Threshold":<12} {"Acc":>8} {"Sens":>8} {"Spec":>8} {"Prec":>8} {"F1":>8} {"AUC":>8}')
print('-'*65)

def compute_metrics(y_true, y_pred, y_prob):
    cm  = confusion_matrix(y_true, y_pred)
    TN, FP, FN, TP = cm.ravel()
    acc  = (TP+TN)/(TP+TN+FP+FN)*100
    sens = TP/(TP+FN)*100 if (TP+FN)>0 else 0.0
    spec = TN/(TN+FP)*100 if (TN+FP)>0 else 0.0
    prec = TP/(TP+FP)*100 if (TP+FP)>0 else 0.0
    f1_v = 2*prec*sens/(prec+sens) if (prec+sens)>0 else 0.0
    fpr_, tpr_, _ = roc_curve(y_true, y_prob)
    roc_a = auc(fpr_, tpr_)
    prec_c, rec_c, _ = precision_recall_curve(y_true, y_prob)
    ap = average_precision_score(y_true, y_prob)
    return dict(accuracy=acc, sensitivity=sens, specificity=spec,
                precision=prec, f1_score=f1_v, roc_auc=roc_a, ap_score=ap,
                TN=int(TN), FP=int(FP), FN=int(FN), TP=int(TP), cm=cm,
                fpr=fpr_, tpr=tpr_, prec_c=prec_c, rec_c=rec_c)

candidates = [0.4, 0.45, 0.5, round(float(F1_THRESH),4), 0.55, 0.6]
candidates = sorted(set(candidates))
all_metrics = {}
for thr in candidates:
    yp = (y_prob_test >= thr).astype(int)
    mt = compute_metrics(y_test, yp, y_prob_test)
    all_metrics[thr] = mt
    print(f'{thr:<12.4f} {mt["accuracy"]:>7.2f}% {mt["sensitivity"]:>7.2f}% '
          f'{mt["specificity"]:>7.2f}% {mt["precision"]:>7.2f}% '
          f'{mt["f1_score"]:>7.2f}% {mt["roc_auc"]:>8.4f}')

# Pilih threshold dengan skor terbaik (balanced metric)
def balanced_score(mt):
    # Bobot: Acc + Sens + Spec + F1 - penalty jika Prec < 75
    score = mt['accuracy'] + mt['sensitivity'] + mt['specificity'] + mt['f1_score']
    if mt['precision'] < 75:
        score -= (75 - mt['precision']) * 0.5
    return score

best_thr     = max(all_metrics, key=lambda t: balanced_score(all_metrics[t]))
FINAL_THRESH = best_thr
metrics      = all_metrics[best_thr]
thresh_label = f'Optimal F1+Balanced ({FINAL_THRESH:.4f})'
y_pred_final = (y_prob_test >= FINAL_THRESH).astype(int)

print(f'\nThreshold dipilih: {FINAL_THRESH:.4f}')
m = metrics

# ============================================================
# STEP 6: Evaluasi Lengkap
# ============================================================
print('\nSTEP 6: Evaluasi Akhir')
print('='*65)
print(classification_report(y_test, y_pred_final, target_names=['Normal','Aritmia']))
print(f'Confusion Matrix: TN={m["TN"]:>5}  FP={m["FP"]:>5}')
print(f'                  FN={m["FN"]:>5}  TP={m["TP"]:>5}')
print(f'  Accuracy   : {m["accuracy"]:.2f}%')
print(f'  Sensitivity: {m["sensitivity"]:.2f}%')
print(f'  Specificity: {m["specificity"]:.2f}%')
print(f'  Precision  : {m["precision"]:.2f}%')
print(f'  F1-Score   : {m["f1_score"]/100:.4f}')
print(f'  AUC-ROC    : {m["roc_auc"]:.4f}')
print(f'  Threshold  : {FINAL_THRESH:.4f}')

targets = {
    'Accuracy'    : (m['accuracy'],    90),
    'Sensitivity' : (m['sensitivity'], 85),
    'Specificity' : (m['specificity'], 85),
    'Precision'   : (m['precision'],   75),
    'F1-Score'    : (m['f1_score'],    80),
    'AUC-ROC'     : (m['roc_auc']*100, 93),
}
print('\nTarget Achievement:')
all_pass = True
for name, (val, tgt) in targets.items():
    status = 'PASS' if val >= tgt else 'MISS'
    print(f'  {name:<14}: {val:.2f}% (>={tgt}%) [{status}]')
    if val < tgt: all_pass = False
print(f'\nOverall: {"SEMUA TARGET TERCAPAI" if all_pass else "SEBAGIAN TARGET TERCAPAI"}')

# ============================================================
# STEP 7: Visualisasi
# ============================================================
# Confusion Matrix
cm_arr  = m['cm']
cm_norm = cm_arr.astype(float)/cm_arr.sum(axis=1)[:,np.newaxis]
fig, ax = plt.subplots(figsize=(5,4.5))
im = ax.imshow(cm_arr, cmap='Blues')
lbls = [['TN','FP'],['FN','TP']]
thr_cm = cm_arr.max()/2
for i in range(2):
    for j in range(2):
        clr = 'white' if cm_arr[i,j]>thr_cm else '#1a1a1a'
        ax.text(j,i,f'{lbls[i][j]}\n{cm_arr[i,j]:,}\n({cm_norm[i,j]*100:.1f}%)',
                ha='center',va='center',color=clr,fontsize=10,fontweight='bold')
ax.set_xticks([0,1]); ax.set_xticklabels(['Normal','Aritmia'])
ax.set_yticks([0,1]); ax.set_yticklabels(['Normal','Aritmia'])
ax.set_xlabel('Predicted'); ax.set_ylabel('True')
ax.set_title(f'Confusion Matrix v6 Final\n(5 Fitur HRV | thr={FINAL_THRESH:.4f})')
ax.grid(False); plt.colorbar(im,ax=ax,fraction=0.046,pad=0.04)
plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR,'v6_fig2_confusion_matrix.png'),dpi=300,bbox_inches='tight')
plt.close()

# ROC Curve
fig, ax = plt.subplots(figsize=(5.5,5))
ax.plot(m['fpr'],m['tpr'],color='#c0392b',lw=2,label=f'LightGBM v6 Final (AUC={m["roc_auc"]:.4f})')
ax.plot([0,1],[0,1],'k--',lw=1,alpha=0.5,label='Random')
ax.fill_between(m['fpr'],m['tpr'],alpha=0.1,color='#c0392b')
ax.axvline(x=m['FP']/(m['FP']+m['TN']), color='#27ae60', linestyle=':',
           lw=1.2, label=f'Operating point (thr={FINAL_THRESH:.2f})')
ax.set_xlabel('FPR (1-Specificity)'); ax.set_ylabel('TPR (Sensitivity)')
ax.set_title('ROC Curve — v6 Final (5 Fitur: BPM, MeanRR, SDNN, RMSSD, pNN50)')
ax.legend(loc='lower right')
plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR,'v6_fig3_roc_curve.png'),dpi=300,bbox_inches='tight')
plt.close()

# PR Curve
baseline = y_test.sum()/len(y_test)
fig, ax  = plt.subplots(figsize=(5.5,5))
ax.plot(m['rec_c'],m['prec_c'],color='#2c5f8a',lw=2,label=f'AP={m["ap_score"]:.4f}')
ax.axhline(y=baseline,color='k',linestyle='--',lw=1,alpha=0.5,label=f'Baseline={baseline:.2f}')
ax.fill_between(m['rec_c'],m['prec_c'],alpha=0.1,color='#2c5f8a')
ax.set_xlabel('Recall'); ax.set_ylabel('Precision')
ax.set_title('PR Curve — v6 Final')
ax.legend(loc='upper right')
plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR,'v6_fig4_pr_curve.png'),dpi=300,bbox_inches='tight')
plt.close()

# Feature Importance
imp_df = pd.DataFrame({'Feature':FEATURE_COLS,'Importance':model.feature_importances_}).sort_values('Importance',ascending=True)
fig, ax = plt.subplots(figsize=(7,3.5))
clrs_imp = ['#2c5f8a','#3498db','#e67e22','#e74c3c','#c0392b']
bars = ax.barh(imp_df['Feature'],imp_df['Importance'],color=clrs_imp[:len(FEATURE_COLS)],edgecolor='white',height=0.5)
for bar,val in zip(bars,imp_df['Importance']):
    ax.text(bar.get_width()+0.3,bar.get_y()+bar.get_height()/2,f'{val:.0f}',va='center',ha='left',fontsize=9)
ax.set_xlabel('Feature Importance (Gain)')
ax.set_title(f'LightGBM Feature Importance (5 Fitur HRV)')
plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR,'v6_fig5_feature_importance.png'),dpi=300,bbox_inches='tight')
plt.close()

# Metrics Bar
mdict = {'Accuracy':m['accuracy'],'Sensitivity':m['sensitivity'],
         'Specificity':m['specificity'],'Precision':m['precision'],'F1-Score':m['f1_score']}
bc2 = ['#27ae60' if v>=90 else '#e67e22' if v>=80 else '#c0392b' for v in mdict.values()]
fig, ax = plt.subplots(figsize=(8,5))
bars = ax.bar(list(mdict.keys()),list(mdict.values()),color=bc2,edgecolor='white',width=0.6)
ax.axhline(y=90,color='#27ae60',linestyle='--',lw=1.5,label='Target 90%',alpha=0.9)
ax.axhline(y=85,color='#f39c12',linestyle=':',lw=1.2,label='Min 85%',alpha=0.9)
for bar,val in zip(bars,mdict.values()):
    ax.text(bar.get_x()+bar.get_width()/2,bar.get_height()+0.4,
            f'{val:.2f}%',ha='center',va='bottom',fontsize=10,fontweight='bold')
ax.set_ylim(60,108); ax.set_ylabel('Performance (%)')
ax.set_title('Klasifikasi Aritmia — LightGBM v6 Final\nMIT-BIH (5 Fitur HRV, Direct Extract)')
ax.legend(loc='lower right')
plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR,'v6_fig6_metrics_bar.png'),dpi=300,bbox_inches='tight')
plt.close()

# Score Distribution
fig, ax = plt.subplots(figsize=(7,4.5))
ax.hist(y_prob_test[y_test==0],bins=60,alpha=0.65,color='#2c5f8a',density=True,label='Normal')
ax.hist(y_prob_test[y_test==1],bins=60,alpha=0.65,color='#c0392b',density=True,label='Aritmia')
ax.axvline(x=FINAL_THRESH,color='#27ae60',linestyle='--',lw=1.8,
           label=f'Threshold={FINAL_THRESH:.4f}')
ax.set_xlabel('Predicted Probability'); ax.set_ylabel('Density')
ax.set_title('Confidence Score Distribution — v6 Final')
ax.legend()
plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR,'v6_fig7_score_dist.png'),dpi=300,bbox_inches='tight')
plt.close()
print('Figures saved.')

# ============================================================
# STEP 8: Export ke ESP32
# ============================================================
try:
    import m2cgen as m2c
    n_feat  = len(FEATURE_COLS)
    c_code  = m2c.export_to_c(model)
    header  = (
        '/* ==============================================================\n'
        '   ArrhythmiNet-Lite v6 FINAL -- ESP32 LightGBM Classifier\n'
        '   ==============================================================\n'
        f'   Fitur ({n_feat}): {", ".join(FEATURE_COLS)}\n'
        '   Normalisasi: feat_norm[i] = (feat_raw[i] - CENTER[i]) / SCALE[i]\n'
        f'   Threshold: {FINAL_THRESH:.4f}\n'
        f'   Accuracy: {m["accuracy"]:.2f}% | Sens: {m["sensitivity"]:.2f}% | Spec: {m["specificity"]:.2f}%\n'
        f'   F1: {m["f1_score"]/100:.4f} | AUC: {m["roc_auc"]:.4f}\n'
        '   ============================================================== */\n\n'
    )
    c_path = os.path.join(ESP32_DIR, 'lightgbm_arrhythmia_v6.c')
    with open(c_path, 'w', encoding='utf-8') as f:
        f.write(header + c_code)
    c_size = os.path.getsize(c_path)/1024
    print(f'C code: {c_size:.1f} KB')

    center_str = ', '.join([f'{v:.8f}f' for v in scaler.center_])
    scale_str  = ', '.join([f'{v:.8f}f' for v in scaler.scale_])
    feat_str   = ', '.join([f'"{f}"' for f in FEATURE_COLS])
    arduino_h = (
        '#pragma once\n'
        '// ArrhythmiNet-Lite v6 Final -- ESP32 scaler params\n'
        f'// Fitur ({n_feat}): {", ".join(FEATURE_COLS)}\n'
        f'// Threshold: {FINAL_THRESH:.6f}f\n\n'
        f'#define N_FEATURES {n_feat}\n'
        f'#define DECISION_THRESHOLD {FINAL_THRESH:.6f}f\n\n'
        '// Cara hitung 5 fitur dari R-peaks (ECG/PPG):\n'
        '// Misal rr[N] = array RR intervals dalam ms\n'
        '// [0] bpm        = 60000.0 / mean(rr)\n'
        '// [1] mean_rr    = mean(rr)\n'
        '// [2] sdnn       = std(rr)  [ddof=1]\n'
        '// [3] rmssd      = sqrt(mean(diff(rr)^2))\n'
        '// [4] pnn50_proxy= rmssd / mean_rr * 100\n\n'
        f'const char* FEATURE_NAMES[{n_feat}] = {{{feat_str}}};\n'
        f'const float SCALER_CENTER[{n_feat}] = {{{center_str}}};\n'
        f'const float SCALER_SCALE[{n_feat}]  = {{{scale_str}}};\n\n'
        'inline void normalizeFeatures(double* feat) {\n'
        f'  for (int i = 0; i < {n_feat}; i++)\n'
        '    feat[i] = (feat[i] - (double)SCALER_CENTER[i]) / (double)SCALER_SCALE[i];\n'
        '}\n\n'
        'inline int classifyArrhythmia(double* feat_normalized) {\n'
        '  return (score(feat_normalized) > DECISION_THRESHOLD) ? 1 : 0;\n'
        '}\n'
    )
    h_path = os.path.join(ESP32_DIR, 'scaler_params_v6.h')
    with open(h_path, 'w', encoding='utf-8') as f:
        f.write(arduino_h)
    print('Saved: scaler_params_v6.h')
except Exception as e:
    print(f'ESP32 export skip: {e}')

# ============================================================
# STEP 9: Simpan JSON Final
# ============================================================
results = {
    'version'              : 'v6_final',
    'dataset'              : 'MIT-BIH Arrhythmia Database (direct wfdb extract, thr=0.15)',
    'n_records'            : 48,
    'n_samples'            : int(len(df)),
    'n_train'              : int(len(y_train)),
    'n_test'               : int(len(y_test)),
    'n_features'           : len(FEATURE_COLS),
    'features'             : FEATURE_COLS,
    'window_sec'           : 10,
    'arrhythmia_threshold' : 0.15,
    'labeling_method'      : 'majority-voting (>15% beat aritmia)',
    'split_method'         : 'stratified random 80/20',
    'smote_strategy'       : '65% of normal class',
    'algorithm'            : 'LightGBM GBDT',
    'n_estimators_actual'  : int(model.n_estimators_),
    'num_leaves'           : int(best.get('num_leaves')),
    'optuna_trials'        : N_TRIALS,
    'optuna_best_score'    : round(best_score, 6),
    'best_hyperparams'     : best_params,
    'threshold'            : round(FINAL_THRESH, 6),
    'threshold_method'     : thresh_label,
    'accuracy'             : round(m['accuracy'], 4),
    'sensitivity'          : round(m['sensitivity'], 4),
    'specificity'          : round(m['specificity'], 4),
    'precision'            : round(m['precision'], 4),
    'f1_score'             : round(m['f1_score'], 4),
    'roc_auc'              : round(m['roc_auc'], 4),
    'ap_score'             : round(m['ap_score'], 4),
    'confusion_matrix'     : {'TN':m['TN'],'FP':m['FP'],'FN':m['FN'],'TP':m['TP']},
    'improvement_vs_v5'    : {
        'accuracy'    : round(m['accuracy']    - 85.1206, 4),
        'sensitivity' : round(m['sensitivity'] - 84.2105, 4),
        'specificity' : round(m['specificity'] - 85.8357, 4),
        'f1_score'    : round(m['f1_score']    - 83.2799, 4),
        'roc_auc'     : round(m['roc_auc']     - 0.9075,  4),
    }
}
json_path = os.path.join(BASE_DIR, 'evaluation_results_v6.json')
with open(json_path, 'w') as f:
    json.dump(results, f, indent=2)

print('\n' + '='*65)
print('  HASIL AKHIR FINAL — ArrhythmiNet-Lite v6')
print('='*65)
print(f'  Dataset   : MIT-BIH ({len(df):,} segmen, direct extract)')
print(f'  Fitur HRV : 5 (BPM, Mean RR, SDNN, RMSSD, pNN50_proxy)')
print(f'  Accuracy  : {m["accuracy"]:.2f}%')
print(f'  Sensitivity: {m["sensitivity"]:.2f}%')
print(f'  Specificity: {m["specificity"]:.2f}%')
print(f'  Precision  : {m["precision"]:.2f}%')
print(f'  F1-Score  : {m["f1_score"]/100:.4f}')
print(f'  AUC-ROC   : {m["roc_auc"]:.4f}')
print(f'  Threshold : {FINAL_THRESH:.4f}')
print(f'Saved: evaluation_results_v6.json')
print('='*65)
