# -*- coding: utf-8 -*-
"""
Interactive Test Bench for LightGBM Arrhythmia Classifier (v4)
Allows testing the model by:
1. Entering manual heart rate & HRV values
2. Running a demo using real random samples from the MIT-BIH dataset
3. Filtering and testing on a specific patient record (e.g. 219)
4. Running batch prediction on a custom CSV file
"""
import os, sys, json, joblib, warnings
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')
warnings.filterwarnings('ignore')

# 1. Configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(SCRIPT_DIR, 'output_preprocessing', 'models', 'lightgbm_model.pkl')
SCALER_PATH = os.path.join(SCRIPT_DIR, 'output_preprocessing', 'models', 'scaler_params.json')
DATA_PATH = os.path.join(SCRIPT_DIR, 'output_preprocessing', 'features_v4.csv')

# Check if model exists
if not os.path.exists(MODEL_PATH) or not os.path.exists(SCALER_PATH):
    print("Error: Model or Scaler parameters not found! Please run the training pipeline first.")
    sys.exit(1)

# Load model and scaler params
print("Loading model...")
model = joblib.load(MODEL_PATH)
with open(SCALER_PATH, 'r') as f:
    scaler_params = json.load(f)

# Scaler variables
centers = np.array(scaler_params['center'])
scales = np.array(scaler_params['scale'])
features_list = scaler_params['features']

print(f"Model loaded successfully with {model.n_estimators_} trees.")
print(f"Features expected ({len(features_list)}): {features_list}\n")

def derive_features(bpm, mean_rr, sdnn, rmssd):
    """
    Derives the 5 mathematical Poincaré and HRV ratio features
    from the 4 basic features measured by sensors.
    """
    sd1 = rmssd / np.sqrt(2)
    sd2_sq = 2 * (sdnn**2) - 0.5 * (rmssd**2)
    sd2 = np.sqrt(max(0.01, sd2_sq))
    
    sd1_sd2 = sd1 / (sd2 + 1e-6)
    pnn50_proxy = (rmssd / (mean_rr + 1e-6)) * 100
    rel_rmssd = rmssd / (sdnn + 1e-6)
    cv_rr = sdnn / (mean_rr + 1e-6)
    
    feat_dict = {
        'bpm': bpm,
        'mean_rr': mean_rr,
        'sdnn': sdnn,
        'rmssd': rmssd,
        'sd2': sd2,
        'sd1_sd2': sd1_sd2,
        'pnn50_proxy': pnn50_proxy,
        'rel_rmssd': rel_rmssd,
        'cv_rr': cv_rr
    }
    return [feat_dict[f] for f in features_list]

def predict(feature_vector):
    """
    Scales the feature vector and runs the LightGBM classifier prediction.
    """
    scaled_vector = (np.array(feature_vector) - centers) / scales
    scaled_vector = scaled_vector.reshape(1, -1)
    
    prob = model.predict_proba(scaled_vector)[0, 1]
    pred = int(prob >= 0.5)
    return pred, prob

def print_test_sample(record_id, true_label, bpm, mean_rr, sdnn, rmssd):
    """
    Runs prediction and prints inputs, derived features, and outputs in detail.
    """
    features = derive_features(bpm, mean_rr, sdnn, rmssd)
    pred, prob = predict(features)
    
    result_str = "ARITMIA ⚠️" if pred == 1 else "NORMAL  ✅"
    true_str = "Aritmia" if true_label == 1 else "Normal"
    status = "Tepat (MATCH)" if pred == true_label else "Meleset (MISMATCH)"
    
    print("-" * 65)
    print(f"Patient Record: {record_id} | Label Sebenarnya: {true_str}")
    print("-" * 65)
    print(f"  [Input Sensor Utama]")
    print(f"    - BPM         : {bpm:.1f} bpm")
    print(f"    - Mean RR     : {mean_rr:.1f} ms")
    print(f"    - SDNN        : {sdnn:.1f} ms")
    print(f"    - RMSSD       : {rmssd:.1f} ms")
    print(f"  [Fitur Turunan Matematika (Auto-Calculated)]")
    print(f"    - SD2         : {features[4]:.2f} ms")
    print(f"    - SD1/SD2     : {features[5]:.3f}")
    print(f"    - pNN50 Proxy : {features[6]:.2f} %")
    print(f"    - Rel RMSSD   : {features[7]:.3f}")
    print(f"    - CV_RR       : {features[8]:.3f}")
    print("-" * 65)
    print(f"  🚀 Hasil Prediksi : {result_str} (Confidence: {prob*100:.2f}%)")
    print(f"  🔍 Status Evaluasi: {status}")
    print("-" * 65)
    print()

def run_demo():
    if not os.path.exists(DATA_PATH):
        print(f"Error: Dataset {DATA_PATH} tidak ditemukan untuk demo.")
        return
    
    print("\nLoading dataset untuk mengambil sampel acak...")
    df = pd.read_csv(DATA_PATH)
    normals = df[df['label'] == 0].sample(2, random_state=np.random.randint(1, 1000))
    arrhythmias = df[df['label'] == 1].sample(2, random_state=np.random.randint(1, 1000))
    
    print("\n=============================================================")
    print("       DEMO PREDIKSI MODEL MENGGUNAKAN SAMPEL MIT-BIH")
    print("=============================================================\n")
    
    for idx, row in pd.concat([normals, arrhythmias]).iterrows():
        print_test_sample(
            record_id=int(row['record']),
            true_label=int(row['label']),
            bpm=float(row['bpm']),
            mean_rr=float(row['mean_rr']),
            sdnn=float(row['sdnn']),
            rmssd=float(row['rmssd'])
        )

def run_record_test(record_id):
    if not os.path.exists(DATA_PATH):
        print(f"Error: Dataset {DATA_PATH} tidak ditemukan.")
        return
        
    print(f"\nLoading dataset untuk menyaring Record Pasien {record_id}...")
    df = pd.read_csv(DATA_PATH)
    
    patient_df = df[df['record'] == record_id]
    if len(patient_df) == 0:
        print(f"Error: Record ID '{record_id}' tidak ditemukan di dataset MIT-BIH!")
        available = sorted(df['record'].unique())
        print(f"Record yang tersedia: {available}")
        return
        
    print(f"Ditemukan {len(patient_df)} sampel untuk Pasien {record_id}.")
    n_show = min(5, len(patient_df))
    print(f"Menampilkan {n_show} sampel acak dari pasien ini:")
    
    samples = patient_df.sample(n_show, random_state=42)
    for idx, row in samples.iterrows():
        print_test_sample(
            record_id=int(row['record']),
            true_label=int(row['label']),
            bpm=float(row['bpm']),
            mean_rr=float(row['mean_rr']),
            sdnn=float(row['sdnn']),
            rmssd=float(row['rmssd'])
        )

def run_file_prediction(csv_path):
    if not os.path.exists(csv_path):
        print(f"Error: File CSV '{csv_path}' tidak ditemukan!")
        return
        
    print(f"\nLoading custom dataset: {csv_path} ...")
    try:
        df = pd.read_csv(csv_path)
    except Exception as e:
        print(f"Error saat membaca file CSV: {e}")
        return
        
    # Check for required basic columns
    req_cols = ['bpm', 'mean_rr', 'sdnn', 'rmssd']
    missing = [c for c in req_cols if c not in df.columns]
    if missing:
        print(f"Error: File CSV kekurangan kolom wajib: {missing}")
        print("Pastikan file CSV memiliki kolom: bpm, mean_rr, sdnn, rmssd")
        return
        
    print(f"Memproses {len(df)} baris data...")
    
    predictions = []
    probabilities = []
    
    # Process row by row
    for idx, row in df.iterrows():
        features = derive_features(
            bpm=float(row['bpm']),
            mean_rr=float(row['mean_rr']),
            sdnn=float(row['sdnn']),
            rmssd=float(row['rmssd'])
        )
        pred, prob = predict(features)
        predictions.append(pred)
        probabilities.append(prob)
        
    # Add to dataframe
    df['predicted_class'] = predictions
    df['predicted_label'] = ['Aritmia' if p == 1 else 'Normal' for p in predictions]
    df['confidence_score'] = probabilities
    
    # Save output
    base, ext = os.path.splitext(csv_path)
    output_path = f"{base}_predicted.csv"
    df.to_csv(output_path, index=False)
    
    print("\n" + "="*60)
    print("             HASIL BATCH PREDIKSI SELESAI")
    print("="*60)
    print(f" Total Baris Diproses: {len(df)}")
    print(f" Hasil Klasifikasi:")
    print(f"   - Normal          : {predictions.count(0)} sampel")
    print(f"   - Aritmia         : {predictions.count(1)} sampel")
    print(f" Rata-rata Confidence : {np.mean(probabilities)*100:.2f}%")
    
    # If original csv has 'label', calculate accuracy
    if 'label' in df.columns:
        correct = sum(df['label'] == df['predicted_class'])
        acc = (correct / len(df)) * 100
        print(f" Akurasi Evaluasi     : {acc:.2f}% (Tepat {correct} dari {len(df)} baris)")
        
    print(f" Output disimpan ke   : {output_path}")
    print("="*60 + "\n")

def main():
    # Handle command-line arguments directly
    if len(sys.argv) > 1:
        arg = sys.argv[1]
        if arg == '--demo':
            run_demo()
            return
        elif arg == '--record' and len(sys.argv) > 2:
            try:
                run_record_test(int(sys.argv[2]))
            except ValueError:
                print("Error: Record ID harus berupa angka.")
            return
        elif arg == '--file' and len(sys.argv) > 2:
            run_file_prediction(sys.argv[2])
            return

    # Interactive Menu
    while True:
        print("=" * 60)
        print("      TEST BENCH LIGHTGBM ARRHYTHMIA CLASSIFIER (v4)")
        print("=" * 60)
        print("Pilih opsi pengujian:")
        print("  1. Uji dengan Input Manual (BPM, Mean RR, SDNN, RMSSD)")
        print("  2. Uji Demo Menggunakan Sampel Acak Dataset MIT-BIH")
        print("  3. Uji Sampel dari Record Pasien MIT-BIH Tertentu")
        print("  4. Uji Batch Menggunakan File CSV Kustom Anda")
        print("  5. Keluar")
        print("=" * 60)
        
        try:
            choice = input("Masukkan pilihan (1-5): ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nKeluar...")
            break
            
        if choice == '1':
            print("\n--- MASUKKAN NILAI SENSOR ---")
            try:
                bpm = float(input("1. Heart Rate (BPM)    [contoh: 75.0]  : "))
                mean_rr = float(input("2. Mean RR (ms)        [contoh: 800.0] : "))
                sdnn = float(input("3. SDNN (ms)           [contoh: 40.0]  : "))
                rmssd = float(input("4. RMSSD (ms)          [contoh: 55.0]  : "))
                
                features = derive_features(bpm, mean_rr, sdnn, rmssd)
                pred, prob = predict(features)
                
                result_str = "ARITMIA ⚠️" if pred == 1 else "NORMAL  ✅"
                print("\n" + "="*50)
                print("                HASIL PREDIKSI")
                print("="*50)
                print(f" Vektor Fitur Lengkap (9 Fitur):")
                for name, val in zip(features_list, features):
                    print(f"   - {name:<12}: {val:.4f}")
                print("-"*50)
                print(f" Status Irama Jantung : {result_str}")
                print(f" Keyakinan (Confidence): {prob*100:.2f}%")
                print("="*50 + "\n")
                
            except ValueError:
                print("Error: Input harus berupa angka desimal!\n")
                
        elif choice == '2':
            run_demo()
        elif choice == '3':
            try:
                rec_str = input("Masukkan nomor Record Pasien MIT-BIH (misal 219, 100): ").strip()
                if rec_str:
                    run_record_test(int(rec_str))
            except ValueError:
                print("Error: Record ID harus berupa angka.\n")
        elif choice == '4':
            path_str = input("Masukkan path file CSV kustom Anda (misal d:/data.csv): ").strip()
            if path_str:
                # Remove quotes if pasted
                path_str = path_str.strip('"').strip("'")
                run_file_prediction(path_str)
        elif choice == '5':
            print("Keluar...")
            break
        else:
            print("Pilihan tidak valid, silakan masukkan angka 1-5.\n")

if __name__ == '__main__':
    main()
