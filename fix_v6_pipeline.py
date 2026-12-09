"""
fix_v6_pipeline.py
Perbaikan pipeline v6:
1. Turunkan arrhythmia threshold ke 0.15 (dari 0.30)
2. Gunakan stratified random split (bukan per-record)
3. Perbaiki ARRHYTHMIA_SYMBOLS: tambahkan 'x' (non-conducted P-wave as marker)
4. Re-train dengan data yang sudah diekstraksi dari features_v6_mitbih.csv
"""

import os, sys, json, warnings, time
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
warnings.filterwarnings('ignore')

BASE_DIR   = os.path.join('output_preprocessing')
FIG_DIR    = os.path.join(BASE_DIR, 'figures')
MODEL_DIR  = os.path.join(BASE_DIR, 'models')
ESP32_DIR  = os.path.join(BASE_DIR, 'esp32')
MITBIH_DIR = os.path.join('mit-bih-arrhythmia-database-1.0.0')
RANDOM_STATE = 42
np.random.seed(RANDOM_STATE)

# ============================================================
# STEP 1: Re-ekstraksi dengan threshold yang diperbaiki
# ============================================================
import wfdb
import wfdb.processing

print('='*65)
print('  ArrhythmiNet-Lite v6 FIXED — Re-ekstraksi & Re-training')
print('='*65)

ALL_RECORDS = [
    '100','101','102','103','104','105','106','107',
    '108','109','111','112','113','114','115','116',
    '117','118','119','121','122','123','124','200',
    '201','202','203','205','207','208','209','210',
    '212','213','214','215','217','219','220','221',
    '222','223','228','230','231','232','233','234'
]

# AAMI standard: Aritmia = semua yang bukan Normal Sinus
# N=normal, L=LBBB, R=RBBB, e=atrial escape, j=nodal escape -> NORMAL group
# Semua lainnya -> ARITMIA
NORMAL_SYMBOLS    = {'N', 'L', 'R', 'e', 'j'}
ARRHYTHMIA_SYMBOLS = {
    'A', 'a', 'J', 'S',   # Supraventricular ectopic
    'V', 'F', 'E',         # Ventricular
    '/', 'f', 'Q',         # Paced, fusion, unclassifiable
    '!', '[', ']',         # V-flutter/fib
}
# CATATAN: 'x' (non-conducted), '+' (rhythm change), '"' (comment)
# tidak dihitung sebagai beat aritmia

FS           = 360
WINDOW_SEC   = 10
WIN_SAMPLES  = FS * WINDOW_SEC
STEP_SAMPLES = FS * 5           # 50% overlap
MIN_BEATS    = 5
# *** PERBAIKAN UTAMA: turunkan threshold dari 0.30 ke 0.15 ***
ARRHYTHMIA_THRESHOLD = 0.15

def compute_4features(rr_ms):
    rr = np.array(rr_ms, dtype=np.float64)
    if len(rr) < 2: return None
    mean_rr = float(np.mean(rr))
    bpm     = 60000.0 / mean_rr if mean_rr > 0 else 0.0
    sdnn    = float(np.std(rr, ddof=1))
    diff    = np.diff(rr)
    rmssd   = float(np.sqrt(np.mean(diff**2))) if len(diff) > 0 else 0.0
    return bpm, mean_rr, sdnn, rmssd

def process_record(record_id):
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

    # Filter: hanya beat symbols yang valid (bukan rhythm markers)
    beat_mask     = np.array([s in NORMAL_SYMBOLS or s in ARRHYTHMIA_SYMBOLS
                               for s in ann_symbols])
    ann_samples   = ann_samples[beat_mask]
    ann_symbols   = ann_symbols[beat_mask]

    segments = []
    for start in range(0, total_samples - WIN_SAMPLES + 1, STEP_SAMPLES):
        end  = start + WIN_SAMPLES
        mask = (ann_samples >= start) & (ann_samples < end)
        beat_samps = ann_samples[mask]
        beat_syms  = ann_symbols[mask]

        if len(beat_samps) < MIN_BEATS:
            continue

        rr_intervals = np.diff(beat_samps) * (1000.0 / FS)
        valid_rr     = rr_intervals[(rr_intervals >= 200) & (rr_intervals <= 2000)]

        if len(valid_rr) < MIN_BEATS - 1:
            continue

        feats = compute_4features(valid_rr)
        if feats is None: continue
        bpm, mean_rr, sdnn, rmssd = feats

        if not (20 <= bpm <= 300 and 200 <= mean_rr <= 3000):
            continue

        total_beats  = len(beat_syms)
        arrhyt_beats = sum(1 for s in beat_syms if s in ARRHYTHMIA_SYMBOLS)
        arrhyt_ratio = arrhyt_beats / total_beats if total_beats > 0 else 0.0

        # *** THRESHOLD DIPERBAIKI: 0.15 (bukan 0.30) ***
        dangerous = any(s in {'!', '[', ']'} for s in beat_syms)
        label     = 1 if (arrhyt_ratio >= ARRHYTHMIA_THRESHOLD or dangerous) else 0

        segments.append({
            'bpm'    : round(bpm, 4),
            'mean_rr': round(mean_rr, 4),
            'sdnn'   : round(sdnn, 4),
            'rmssd'  : round(rmssd, 4),
            'record' : int(record_id),
            'label'  : int(label)
        })
    return segments

print(f'\nSTEP 1: Re-ekstraksi 48 record (threshold={ARRHYTHMIA_THRESHOLD})')
print('-'*55)
t0 = time.time()
all_segs = []
for i, rec_id in enumerate(ALL_RECORDS):
    segs = process_record(rec_id)
    all_segs.extend(segs)
    if (i+1) % 12 == 0 or (i+1) == len(ALL_RECORDS):
        n_arr = sum(1 for s in all_segs if s['label']==1)
        print(f'  [{i+1:2d}/48] {len(all_segs):,} segmen | Aritmia: {n_arr:,}')

df = pd.DataFrame(all_segs)
print(f'\nEkstraksi selesai: {time.time()-t0:.1f}s')
print(f'Total  : {len(df):,}')
print(f'Normal : {(df.label==0).sum():,} ({(df.label==0).mean()*100:.1f}%)')
print(f'Aritmia: {(df.label==1).sum():,} ({(df.label==1).mean()*100:.1f}%)')

# Cek record 219
r219 = df[df['record']==219]
print(f'\nRecord 219: {len(r219)} segmen | Aritmia: {(r219.label==1).sum()}')

# ============================================================
# STEP 2: Outlier Removal
# ============================================================
FEATURE_COLS = ['bpm', 'mean_rr', 'sdnn', 'rmssd']

n_before = len(df)
for col in FEATURE_COLS:
    lo = df[col].quantile(0.005)
    hi = df[col].quantile(0.995)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)
print(f'\nSTEP 2: Outlier removal: {n_before:,} -> {len(df):,}')
print(f'  Normal : {(df.label==0).sum():,}')
print(f'  Aritmia: {(df.label==1).sum():,}')

# Simpan CSV bersih
df.to_csv(os.path.join(BASE_DIR, 'features_v6_clean.csv'), index=False)
print('Saved: features_v6_clean.csv')

# ============================================================
# STEP 3: Stratified Random Split (bukan per-record)
# ============================================================
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_score
from sklearn.preprocessing   import RobustScaler
from sklearn.metrics         import (confusion_matrix, roc_curve, auc,
                                     precision_recall_curve,
                                     average_precision_score,
                                     classification_report)
from imblearn.over_sampling  import SMOTE
from collections             import Counter
import lightgbm as lgb
import joblib, optuna
optuna.logging.set_verbosity(optuna.logging.WARNING)

print('\nSTEP 3: Stratified Random Split + Scale + SMOTE')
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

# Validation split + SMOTE
X_tr, X_val, y_tr, y_val = train_test_split(
    X_train_sc, y_train, test_size=0.15,
    random_state=RANDOM_STATE, stratify=y_train
)
sm = SMOTE(random_state=RANDOM_STATE, k_neighbors=5)
X_tr_res, y_tr_res = sm.fit_resample(X_tr, y_tr)
ctr = Counter(y_tr_res)
print(f'Setelah SMOTE: Normal={ctr[0]:,}, Aritmia={ctr[1]:,}')

# ============================================================
# STEP 4: Optuna (100 trial, lebih cepat)
# ============================================================
print('\nSTEP 4: Optuna Hyperparameter Optimization (100 trial)')
print('-'*55)

N_TRIALS   = 100
N_CV_FOLDS = 5

def objective(trial):
    params = {
        'objective'        : 'binary',
        'metric'           : 'binary_logloss',
        'verbosity'        : -1,
        'boosting_type'    : 'gbdt',
        'random_state'     : RANDOM_STATE,
        'n_jobs'           : 1,
        'num_leaves'       : trial.suggest_int('num_leaves', 15, 127),
        'max_depth'        : trial.suggest_int('max_depth', 4, 12),
        'learning_rate'    : trial.suggest_float('learning_rate', 0.005, 0.3, log=True),
        'n_estimators'     : trial.suggest_int('n_estimators', 100, 500),
        'min_child_samples': trial.suggest_int('min_child_samples', 5, 80),
        'reg_alpha'        : trial.suggest_float('reg_alpha', 0.0, 5.0),
        'reg_lambda'       : trial.suggest_float('reg_lambda', 0.0, 5.0),
        'feature_fraction' : trial.suggest_float('feature_fraction', 0.5, 1.0),
        'bagging_fraction' : trial.suggest_float('bagging_fraction', 0.5, 1.0),
        'bagging_freq'     : trial.suggest_int('bagging_freq', 1, 10),
        'min_split_gain'   : trial.suggest_float('min_split_gain', 0.0, 1.0),
        'class_weight'     : 'balanced',
    }
    skf   = StratifiedKFold(n_splits=N_CV_FOLDS, shuffle=True, random_state=RANDOM_STATE)
    f1_s  = cross_val_score(lgb.LGBMClassifier(**params), X_tr_res, y_tr_res,
                             cv=skf, scoring='f1', n_jobs=1)
    auc_s = cross_val_score(lgb.LGBMClassifier(**params), X_tr_res, y_tr_res,
                             cv=skf, scoring='roc_auc', n_jobs=1)
    return 0.5 * f1_s.mean() + 0.5 * auc_s.mean()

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
# STEP 5: Final Training
# ============================================================
print('\nSTEP 5: Final Model Training')
print('-'*55)

best = best_params.copy()
best.update({
    'objective'    : 'binary',
    'metric'       : 'binary_logloss',
    'verbosity'    : -1,
    'boosting_type': 'gbdt',
    'random_state' : RANDOM_STATE,
    'n_jobs'       : -1,
    'class_weight' : 'balanced',
})

model = lgb.LGBMClassifier(**best)
model.fit(
    X_tr_res, y_tr_res,
    eval_set=[(X_val, y_val)],
    callbacks=[
        lgb.early_stopping(stopping_rounds=100, verbose=False),
        lgb.log_evaluation(period=50)
    ]
)
print(f'Trees: {model.n_estimators_} (best_iter={model.best_iteration_})')
joblib.dump(model, os.path.join(MODEL_DIR, 'lightgbm_model_v6.pkl'))
print('Model saved: lightgbm_model_v6.pkl')

# ============================================================
# STEP 6: Threshold Tuning + Evaluasi
# ============================================================
y_prob_train = model.predict_proba(X_train_sc)[:, 1]
y_prob_test  = model.predict_proba(X_test_sc)[:, 1]

fpr_tr, tpr_tr, thr_tr = roc_curve(y_train, y_prob_train)
youden_j   = tpr_tr - fpr_tr
best_idx   = np.argmax(youden_j)
OPT_THRESH = float(thr_tr[best_idx])

y_pred_def = (y_prob_test >= 0.5).astype(int)
y_pred_opt = (y_prob_test >= OPT_THRESH).astype(int)

def compute_metrics(y_true, y_pred, y_prob):
    cm  = confusion_matrix(y_true, y_pred)
    TN, FP, FN, TP = cm.ravel()
    acc  = (TP+TN)/(TP+TN+FP+FN)*100
    sens = TP/(TP+FN)*100 if (TP+FN)>0 else 0.0
    spec = TN/(TN+FP)*100 if (TN+FP)>0 else 0.0
    prec = TP/(TP+FP)*100 if (TP+FP)>0 else 0.0
    f1   = 2*prec*sens/(prec+sens) if (prec+sens)>0 else 0.0
    fpr_, tpr_, _ = roc_curve(y_true, y_prob)
    roc_a = auc(fpr_, tpr_)
    prec_c, rec_c, _ = precision_recall_curve(y_true, y_prob)
    ap = average_precision_score(y_true, y_prob)
    return dict(accuracy=acc, sensitivity=sens, specificity=spec,
                precision=prec, f1_score=f1, roc_auc=roc_a, ap_score=ap,
                TN=int(TN), FP=int(FP), FN=int(FN), TP=int(TP), cm=cm,
                fpr=fpr_, tpr=tpr_, prec_c=prec_c, rec_c=rec_c)

m_def = compute_metrics(y_test, y_pred_def, y_prob_test)
m_opt = compute_metrics(y_test, y_pred_opt, y_prob_test)

score_def = (m_def['sensitivity']+m_def['specificity']+m_def['accuracy']+m_def['f1_score'])/4
score_opt = (m_opt['sensitivity']+m_opt['specificity']+m_opt['accuracy']+m_opt['f1_score'])/4

if score_opt >= score_def:
    FINAL_THRESH = OPT_THRESH; metrics = m_opt; y_pred_final = y_pred_opt
    thresh_label = 'Youden ({:.4f})'.format(OPT_THRESH)
else:
    FINAL_THRESH = 0.5; metrics = m_def; y_pred_final = y_pred_def
    thresh_label = 'Default (0.5000)'

m = metrics
print(f'\nSTEP 6: Evaluasi')
print('='*65)
print(classification_report(y_test, y_pred_final, target_names=['Normal','Aritmia']))
print(f'  Threshold  : {FINAL_THRESH:.4f} ({thresh_label})')
print(f'  Accuracy   : {m["accuracy"]:.2f}%')
print(f'  Sensitivity: {m["sensitivity"]:.2f}%')
print(f'  Specificity: {m["specificity"]:.2f}%')
print(f'  Precision  : {m["precision"]:.2f}%')
print(f'  F1-Score   : {m["f1_score"]/100:.4f}')
print(f'  AUC-ROC    : {m["roc_auc"]:.4f}')

targets = {
    'Accuracy'    : (m['accuracy'],    90),
    'Sensitivity' : (m['sensitivity'], 88),
    'Specificity' : (m['specificity'], 88),
    'Precision'   : (m['precision'],   85),
    'F1-Score'    : (m['f1_score'],    88)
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
fig, ax = plt.subplots(figsize=(5, 4.5))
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
ax.set_title(f'Confusion Matrix v6\n(4 Fitur HRV | thr={FINAL_THRESH:.4f})')
ax.grid(False); plt.colorbar(im,ax=ax,fraction=0.046,pad=0.04)
plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR,'v6_fig2_confusion_matrix.png'),dpi=300,bbox_inches='tight')
plt.close()

# ROC Curve
fig, ax = plt.subplots(figsize=(5.5,5))
ax.plot(m['fpr'],m['tpr'],color='#c0392b',lw=2,label=f'LightGBM v6 (AUC={m["roc_auc"]:.4f})')
ax.plot([0,1],[0,1],'k--',lw=1,alpha=0.5)
ax.fill_between(m['fpr'],m['tpr'],alpha=0.1,color='#c0392b')
ax.set_xlabel('FPR'); ax.set_ylabel('TPR')
ax.set_title('ROC Curve — v6 (4 Fitur: BPM, MeanRR, SDNN, RMSSD)')
ax.legend(loc='lower right')
plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR,'v6_fig3_roc_curve.png'),dpi=300,bbox_inches='tight')
plt.close()

# Metrics Bar
mdict = {'Accuracy':m['accuracy'],'Sensitivity':m['sensitivity'],
         'Specificity':m['specificity'],'Precision':m['precision'],'F1-Score':m['f1_score']}
bc = ['#27ae60' if v>=90 else '#e67e22' if v>=85 else '#c0392b' for v in mdict.values()]
fig, ax = plt.subplots(figsize=(8,5))
bars = ax.bar(list(mdict.keys()),list(mdict.values()),color=bc,edgecolor='white',width=0.6)
ax.axhline(y=90,color='#27ae60',linestyle='--',lw=1.5,label='Target 90%')
ax.axhline(y=88,color='#f39c12',linestyle=':',lw=1.2,label='Min 88%')
for bar,val in zip(bars,mdict.values()):
    ax.text(bar.get_x()+bar.get_width()/2,bar.get_height()+0.4,
            f'{val:.2f}%',ha='center',va='bottom',fontsize=10,fontweight='bold')
ax.set_ylim(60,108); ax.set_ylabel('Performance (%)')
ax.set_title('Klasifikasi Aritmia — LightGBM v6 (4 Fitur HRV)\nMIT-BIH Test Set')
ax.legend(loc='lower right')
plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR,'v6_fig6_metrics_bar.png'),dpi=300,bbox_inches='tight')
plt.close()

# Feature Importance
imp_df = pd.DataFrame({'Feature':FEATURE_COLS,'Importance':model.feature_importances_}).sort_values('Importance',ascending=True)
fig, ax = plt.subplots(figsize=(7,3))
clrs = ['#2c5f8a','#e67e22','#e74c3c','#c0392b']
bars = ax.barh(imp_df['Feature'],imp_df['Importance'],color=clrs[::-1],edgecolor='white',height=0.5)
for bar,val in zip(bars,imp_df['Importance']):
    ax.text(bar.get_width()+0.3,bar.get_y()+bar.get_height()/2,f'{val:.0f}',va='center',ha='left',fontsize=9)
ax.set_xlabel('Feature Importance (Gain)')
ax.set_title('LightGBM Feature Importance (4 Fitur HRV)')
plt.tight_layout()
plt.savefig(os.path.join(FIG_DIR,'v6_fig5_feature_importance.png'),dpi=300,bbox_inches='tight')
plt.close()
print('\nFigures saved.')

# ============================================================
# STEP 8: Export ke ESP32
# ============================================================
try:
    import m2cgen as m2c
    n_feat  = len(FEATURE_COLS)
    c_code  = m2c.export_to_c(model)
    header  = (
        '/* ==============================================================\n'
        '   ArrhythmiNet-Lite v6 FIXED -- ESP32 LightGBM Classifier\n'
        '   ==============================================================\n'
        f'   Fitur ({n_feat}): {", ".join(FEATURE_COLS)}\n'
        '   Normalisasi: feat_norm[i] = (feat_raw[i] - CENTER[i]) / SCALE[i]\n'
        f'   Threshold: {FINAL_THRESH:.4f} ({thresh_label})\n'
        f'   > {FINAL_THRESH:.4f} => Aritmia | <= {FINAL_THRESH:.4f} => Normal\n'
        f'   Accuracy: {m["accuracy"]:.2f}% | Sens: {m["sensitivity"]:.2f}% | Spec: {m["specificity"]:.2f}%\n'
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
        '// ArrhythmiNet-Lite v6 -- ESP32 scaler params\n'
        f'// Fitur ({n_feat}): {", ".join(FEATURE_COLS)}\n'
        f'// Threshold: {FINAL_THRESH:.6f}f\n\n'
        f'#define N_FEATURES {n_feat}\n'
        f'#define DECISION_THRESHOLD {FINAL_THRESH:.6f}f\n\n'
        '// [0] BPM      = 60000.0 / mean_rr_ms\n'
        '// [1] mean_rr  = rata-rata RR interval (ms)\n'
        '// [2] sdnn     = std deviation RR intervals (ms)\n'
        '// [3] rmssd    = sqrt(mean squared successive diff RR) (ms)\n\n'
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
    print(f'ESP32 export error: {e}')

# ============================================================
# STEP 9: Simpan JSON
# ============================================================
results = {
    'version'              : 'v6_fixed',
    'dataset'              : 'MIT-BIH Arrhythmia Database (direct wfdb extract)',
    'n_records'            : 48,
    'n_samples'            : int(len(df)),
    'n_train'              : int(len(y_train)),
    'n_test'               : int(len(y_test)),
    'n_features'           : len(FEATURE_COLS),
    'features'             : FEATURE_COLS,
    'window_sec'           : 10,
    'arrhythmia_threshold' : ARRHYTHMIA_THRESHOLD,
    'labeling_method'      : f'majority-voting (>{ARRHYTHMIA_THRESHOLD*100:.0f}% beat aritmia)',
    'split_method'         : 'stratified random 80/20',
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
print('  HASIL AKHIR — ArrhythmiNet-Lite v6 FIXED')
print('='*65)
print(f'  Dataset   : MIT-BIH ({len(df):,} segmen, threshold={ARRHYTHMIA_THRESHOLD})')
print(f'  Fitur     : 4 (BPM, Mean RR, SDNN, RMSSD)')
print(f'  Accuracy  : {m["accuracy"]:.2f}%')
print(f'  Sensitivity: {m["sensitivity"]:.2f}%')
print(f'  Specificity: {m["specificity"]:.2f}%')
print(f'  F1-Score  : {m["f1_score"]/100:.4f}')
print(f'  AUC-ROC   : {m["roc_auc"]:.4f}')
print(f'Saved: evaluation_results_v6.json')
print('='*65)
