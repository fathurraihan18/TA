# -*- coding: utf-8 -*-
"""
verify_consistency.py
Verification script to compare Python LightGBM model and exported C model predictions.
"""

import os
import sys
import json
import numpy as np
import pandas as pd
import joblib
import subprocess
import ctypes

# Reconfigure stdout to use UTF-8
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

BASE_DIR = 'output_preprocessing'
MODEL_PATH = os.path.join(BASE_DIR, 'models', 'lightgbm_model_v5.pkl')
SCALER_PATH = os.path.join(BASE_DIR, 'models', 'scaler_params_v5.json')
C_CODE_PATH = os.path.join(BASE_DIR, 'esp32', 'lightgbm_arrhythmia_v5.c')
DLL_PATH = os.path.join(BASE_DIR, 'esp32', 'lightgbm_arrhythmia_v5.dll')
TEST_DATA_PATH = os.path.join(BASE_DIR, 'features_labeled.csv')

print("="*65)
print("  CONSISTENCY VERIFICATION: Python vs C (m2cgen)")
print("="*65)

# 1. Load Python model and scaler params
if not os.path.exists(MODEL_PATH) or not os.path.exists(SCALER_PATH):
    print("❌ Error: Model or Scaler parameters not found! Run the training pipeline first.")
    sys.exit(1)

model = joblib.load(MODEL_PATH)
with open(SCALER_PATH, 'r') as f:
    scaler_params = json.load(f)

# Load evaluation results to get threshold
eval_json_path = os.path.join(BASE_DIR, 'evaluation_results_v5.json')
if os.path.exists(eval_json_path):
    with open(eval_json_path, 'r') as f:
        eval_data = json.load(f)
        threshold = eval_data.get('threshold', 0.5)
else:
    threshold = 0.5

print(f"Loaded Python Model: LightGBM ({model.n_estimators} estimators)")
print(f"Features: {scaler_params['features']}")
print(f"Classification Threshold: {threshold:.4f}")

# 2. Check for C Compiler and Compile C Code
compiler = None
for cmd in ['gcc', 'clang']:
    try:
        subprocess.run([cmd, '--version'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        compiler = cmd
        break
    except FileNotFoundError:
        continue

if compiler is None:
    print("\n⚠️ Warning: No GCC/Clang compiler found. Testing C compilation skipped.")
    print("You can verify consistency by running the C code on the ESP32 manually.")
    sys.exit(0)

print(f"Found C compiler: {compiler}")
print("Compiling C code to shared library (.dll)...")

try:
    # Compile C code as a DLL
    compile_cmd = [compiler, '-O3', '-shared', '-o', DLL_PATH, C_CODE_PATH]
    result = subprocess.run(compile_cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"❌ Error during compilation:\n{result.stderr}")
        sys.exit(1)
    print(f"Compiled successfully to: {DLL_PATH}")
except Exception as e:
    print(f"❌ Compilation exception: {e}")
    sys.exit(1)

# 3. Load compiled DLL using ctypes
try:
    c_lib = ctypes.CDLL(os.path.abspath(DLL_PATH))
    # m2cgen generates void score(double * input, double * output)
    c_lib.score.argtypes = [ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double)]
    c_lib.score.restype = None
    print("C Shared Library loaded successfully via ctypes.")
except Exception as e:
    print(f"❌ Error loading DLL: {e}")
    sys.exit(1)

# 4. Load dataset and select random samples for testing
df = pd.read_csv(TEST_DATA_PATH)
FEATURE_COLS = scaler_params['features']
# Filter out NaNs and outliers
for col in FEATURE_COLS:
    lo, hi = df[col].quantile(0.01), df[col].quantile(0.99)
    df = df[df[col].between(lo, hi)]
df = df.reset_index(drop=True)

# Take 200 random samples
np.random.seed(42)
sample_indices = np.random.choice(len(df), size=200, replace=False)
samples = df.loc[sample_indices, FEATURE_COLS].values
labels = df.loc[sample_indices, 'label'].values

# Manually scale using scaler parameters (RobustScaler: (X - center) / scale)
center = np.array(scaler_params['center'])
scale = np.array(scaler_params['scale'])
scaled_samples = (samples - center) / scale

# 5. Run prediction consistency comparison
print(f"\nRunning consistency check on {len(samples)} random test samples...")
discrepancies = 0
results = []

for idx in range(len(samples)):
    x_raw = samples[idx]
    x_scaled = scaled_samples[idx]
    
    # Python prediction
    py_prob = model.predict_proba([x_scaled])[0, 1]
    py_class = int(py_prob >= threshold)
    
    # C prediction
    c_arr = (ctypes.c_double * len(x_scaled))(*x_scaled)
    c_out = (ctypes.c_double * 2)()
    c_lib.score(c_arr, c_out)
    c_prob = c_out[1]  # output[1] is the probability of class 1 (aritmia)
    c_class = int(c_prob >= threshold)
    
    # Compare
    prob_diff = abs(py_prob - c_prob)
    class_match = (py_class == c_class)
    
    if prob_diff > 1e-6 or not class_match:
        discrepancies += 1
        print(f"  [MISMATCH] Sample {idx}:")
        print(f"    Raw Features : {x_raw}")
        print(f"    Python Prob  : {py_prob:.6f} -> Class {py_class}")
        print(f"    C Prob       : {c_prob:.6f} -> Class {c_class} (logit={c_score:.6f})")
        print(f"    Diff         : {prob_diff:.6e}")
    
    results.append({
        'index': idx,
        'features': x_raw.tolist(),
        'py_prob': py_prob,
        'c_prob': c_prob,
        'py_class': py_class,
        'c_class': c_class,
        'match': class_match
    })

print("-" * 65)
if discrepancies == 0:
    print("✅ SUCCESS: 100% Prediction Consistency! Python and C output matched perfectly.")
    print(f"Average probability difference: {np.mean([abs(r['py_prob'] - r['c_prob']) for r in results]):.2e}")
else:
    print(f"❌ FAILED: Found {discrepancies} mismatches out of {len(samples)} samples.")

# Cleanup DLL file after test
try:
    del c_lib
    # Try deleting compiled DLL (might be locked by ctypes until process ends)
    # os.remove(DLL_PATH)
except Exception:
    pass

sys.exit(discrepancies)
