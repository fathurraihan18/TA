"""
========================================================================================
GENERATOR scaler_params.h -- RobustScaler + Threshold (16 Fitur HRV + Morfologi)
Tugas Akhir: Muhammad Fathur Raihan - NIM 122430139 - ITERA 2026
========================================================================================
Sumber data (prioritas):
  1. robust_scaler_params.json  (diekspor bersama deployment_bundle.joblib -- disarankan,
     tidak butuh unpickle sehingga aman lintas versi scikit-learn/lightgbm)
  2. deployment_bundle.joblib   (fallback jika file JSON di atas tidak ada)

PERBAIKAN vs versi lama:
  - Versi lama hardcode 11 fitur & membaca dari "saved_models/lgbm_aritmia_model.joblib"
    (path & jumlah fitur SUDAH TIDAK SESUAI sejak fitur HRV diperluas jadi 16 dan
    pipeline pindah ke "deployment_bundle.joblib"). Menjalankan skrip lama akan
    menimpa scaler_params.h dengan file 11-fitur yang SALAH / bisa FileNotFoundError.
  - Versi ini otomatis mengikuti jumlah fitur (N_FEATURES) dari sumber data, bukan
    hardcode 16 -- supaya tidak basi lagi kalau jumlah fitur berubah lagi ke depannya.
  - Output SEKARANG ditulis ke folder Deployment_Model ini (bukan ke saved_models/
    langsung) supaya sejalan dengan lgbm_aritmia_model.c & export_100_test_samples.py.

PENTING SETELAH MENJALANKAN SKRIP INI:
  scaler_params.h yang baru HARUS disalin manual ke folder sketch ESP32 yang memakainya:
    - ECG PPG config/Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102/.../scaler_params.h
    - ESP32_Arrhythmia_Classifier/scaler_params.h (jika masih dipakai)
  (Arduino IDE tidak otomatis symlink/copy header antar folder sketch.)
========================================================================================
"""

import os, json, datetime

BASE_DIR    = r"D:\ITERA 2026\TA"
MODEL_DIR   = os.path.join(BASE_DIR, "saved_models", "Deployment_Model")
JSON_SRC    = os.path.join(MODEL_DIR, "robust_scaler_params.json")
BUNDLE_PKL  = os.path.join(MODEL_DIR, "deployment_bundle.joblib")
OUT_PATH    = os.path.join(MODEL_DIR, "scaler_params.h")


def load_from_json(path):
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    return {
        "features": list(d["feature_names"]),
        "center": [float(v) for v in d["center"]],
        "scale": [float(v) for v in d["scale"]],
        "threshold": float(d["threshold"]),
        "metrics_note": d.get("model_training", "N/A"),
    }


def load_from_joblib(path):
    import joblib
    import numpy as np
    bundle = joblib.load(path)
    scaler = bundle["scaler"]
    features = list(bundle.get("features", bundle.get("feature_columns", [])))
    center = np.asarray(scaler.center_, dtype=float)
    scale = np.asarray(scaler.scale_, dtype=float)
    scale = [1.0 if s == 0.0 else float(s) for s in scale]
    threshold = float(bundle.get("threshold", 0.5))
    return {
        "features": features,
        "center": [float(v) for v in center],
        "scale": scale,
        "threshold": threshold,
        "metrics_note": bundle.get("model_training", "N/A"),
    }


def main():
    if os.path.exists(JSON_SRC):
        data = load_from_json(JSON_SRC)
        src_used = JSON_SRC
    elif os.path.exists(BUNDLE_PKL):
        data = load_from_joblib(BUNDLE_PKL)
        src_used = BUNDLE_PKL
    else:
        raise FileNotFoundError(
            f"Tidak ditemukan sumber data scaler: {JSON_SRC} maupun {BUNDLE_PKL}. "
            f"Jalankan ulang notebook training/export dulu untuk menghasilkan salah satunya."
        )

    n_feat = len(data["features"])
    assert n_feat == len(data["center"]) == len(data["scale"]), \
        "Jumlah feature_names, center, dan scale harus sama panjang."

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines = []
    lines.append("#ifndef SCALER_PARAMS_H")
    lines.append("#define SCALER_PARAMS_H")
    lines.append("")
    lines.append("/**")
    lines.append(f" * scaler_params.h -- Deteksi Aritmia: {n_feat} Fitur (HRV timing + morfologi QRS/ST)")
    lines.append(f" * Generated: {now_str}")
    lines.append(f" * Sumber   : {os.path.basename(src_used)}")
    lines.append(f" * Metode   : {data['metrics_note']}")
    lines.append(" *")
    lines.append(f" * Urutan {n_feat} Fitur WAJIB SAMA (harus identik dengan FEATURE_COLS training & urutan input[] di lgbm_aritmia_model.c):")
    for i, feat in enumerate(data["features"]):
        lines.append(f" *   [{i}] {feat}")
    lines.append(" */")
    lines.append("")
    lines.append(f"#define N_FEATURES          {n_feat}")
    lines.append(f"#define DECISION_THRESHOLD  {data['threshold']:.6f}f")
    lines.append("")
    lines.append(f"// RobustScaler Center (Median) -- {n_feat} Fitur")
    lines.append(f"static const double SCALER_CENTER[{n_feat}] = {{")
    lines.append("    " + ", ".join(f"{v:.12f}" for v in data["center"]))
    lines.append("};")
    lines.append("")
    lines.append(f"// RobustScaler Scale (IQR) -- {n_feat} Fitur")
    lines.append(f"static const double SCALER_SCALE[{n_feat}] = {{")
    lines.append("    " + ", ".join(f"{v:.12f}" for v in data["scale"]))
    lines.append("};")
    lines.append("")
    lines.append("#endif // SCALER_PARAMS_H")
    lines.append("")

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Berhasil menulis: {OUT_PATH}")
    print(f"Sumber data     : {src_used}")
    print(f"Jumlah fitur    : {n_feat}")
    print(f"Threshold       : {data['threshold']:.6f}")
    print("INGAT: salin scaler_params.h ini ke folder sketch ESP32 yang memakainya (lihat komentar di atas file ini).")


if __name__ == "__main__":
    main()
