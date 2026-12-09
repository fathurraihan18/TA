# -*- coding: utf-8 -*-
"""
simulate_ppg_ptt.py
========================================================================
SIMULASI FITUR PPG DARI ECG BERBASIS MODEL PULSE TRANSIT TIME (PTT)
Tugas Akhir ITERA 2026 -- Muhammad Fathur Raihan

Referensi utama:
  Millan, C.A.; Giron, N.A.; Lopez, D.M. (2020). "Analysis of Relevant
  Features from Photoplethysmographic Signals for Atrial Fibrillation
  Classification." Int. J. Environ. Res. Public Health, 17, 498.
  -> Bagian 2.2: "these signals only differ in a constant delay between
     the peak of the ECG signal and the peak of the PPG signal, commonly
     known as pulse transition time (PTT) ... correlation index between
     the two intervals is very close to 1."
  Gil, E. et al. (2010). "Photoplethysmography pulse rate variability as
  a surrogate measurement of HRV during non-stationary conditions."
  Physiol. Meas., 31, 1271-1290. (dikutip sebagai ref. [10] pada paper di atas)

PERBEDAAN DENGAN IMPLEMENTASI LAMA (cabang "PPG simulasi" yang DIHAPUS
dari train_lightgbm_multimodal_fusion.py -- lihat catatan revisi #4):
  Versi lama : menambahkan noise acak LANGSUNG ke NILAI FITUR ECG
               (mis. bpm_ppg = bpm_ecg + noise). Ini tidak memodelkan
               hubungan fisiologis apa pun -- wajar hasilnya "duplikat
               ECG + noise" tanpa informasi independen.
  Versi ini  : memodelkan PERGESERAN WAKTU KONSTAN (PTT) pada TITIK
               PUNCAK sinyal (bukan pada nilai fitur), sesuai Gambar 1
               Millan et al. (2020). Karena pergeserannya (hampir)
               konstan per denyut, INTERVAL antar-puncak (IBI) secara
               matematis HAMPIR SAMA -- inilah yang dibuktikan studi ini.

CATATAN PENTING: paper ini TIDAK memberi nilai PTT numerik spesifik
(hanya menyatakan "constant delay", lihat Gambar 1 & Bagian 2.2). Nilai
PTT jari-ke-dada pada literatur umum berkisar ~150-250 ms (median hasil
Gil et al. 2010, bervariasi antar-individu & tekanan darah) -- default
di bawah ini HANYA nilai umum yang bisa diubah, BUKAN angka yang berasal
dari Millan et al. (2020).
========================================================================
"""

import numpy as np


def simulate_ppg_peaks_from_ecg(r_peak_samples, fs, ptt_ms=190.0, ptt_jitter_ms=10.0,
                                 random_state=None):
    """
    Simulasikan lokasi puncak sistolik PPG dari lokasi R-peak ECG,
    berdasarkan model constant-delay (PTT) pada Millan et al. (2020) Fig. 1.

    ptt_ms         : delay rata-rata PTT (ms). Literatur umum ~150-250 ms;
                     BUKAN nilai dari paper Millan et al. (2020) -- lihat
                     CATATAN PENTING di docstring modul.
    ptt_jitter_ms  : SD variasi PTT antar-denyut, memodelkan kalimat asli
                     paper "beyond this remarkably constant time delay,
                     there is no major discrepancy". Set 0.0 untuk delay
                     benar-benar konstan.
    """
    rng = np.random.default_rng(random_state)
    r_peaks = np.asarray(r_peak_samples, dtype=float)
    n = len(r_peaks)

    ptt_samples_mean = (ptt_ms / 1000.0) * fs
    ptt_samples_jitter = (ptt_jitter_ms / 1000.0) * fs
    jitter = rng.normal(0.0, ptt_samples_jitter, size=n) if ptt_samples_jitter > 0 else np.zeros(n)

    ppg_peaks = r_peaks + ptt_samples_mean + jitter
    return np.round(ppg_peaks).astype(int)


def hrv_features_from_peaks(peak_samples, fs, prefix="ecg"):
    """4 fitur HRV dasar (domain-agnostic: berlaku untuk R-peak ECG maupun puncak PPG)."""
    peaks = np.asarray(peak_samples, dtype=float)
    if len(peaks) < 3:
        return None
    iv_ms = np.diff(peaks) * (1000.0 / fs)
    iv_ms = iv_ms[(iv_ms >= 300) & (iv_ms <= 2000)]
    if len(iv_ms) < 2:
        return None
    mean_iv = float(np.mean(iv_ms))
    bpm = 60000.0 / mean_iv
    sdnn = float(np.std(iv_ms, ddof=1))
    diffs = np.diff(iv_ms)
    rmssd = float(np.sqrt(np.mean(diffs ** 2)))
    return {
        f"bpm_{prefix}": round(bpm, 4),
        f"mean_iv_{prefix}": round(mean_iv, 4),
        f"sdnn_{prefix}": round(sdnn, 4),
        f"rmssd_{prefix}": round(rmssd, 4),
    }


def compare_ecg_vs_simulated_ppg(r_peak_samples, fs, ptt_ms=190.0, ptt_jitter_ms=10.0,
                                  random_state=21):
    """Bandingkan fitur HRV: R-peak ECG asli vs PPG hasil simulasi PTT."""
    ecg_feats = hrv_features_from_peaks(r_peak_samples, fs, prefix="ecg")
    ppg_peaks = simulate_ppg_peaks_from_ecg(r_peak_samples, fs, ptt_ms, ptt_jitter_ms, random_state)
    ppg_feats = hrv_features_from_peaks(ppg_peaks, fs, prefix="ppg")
    if ecg_feats is None or ppg_feats is None:
        return None

    diffs = {
        "delta_bpm_%": round(100 * abs(ecg_feats["bpm_ecg"] - ppg_feats["bpm_ppg"]) / ecg_feats["bpm_ecg"], 3),
        "delta_sdnn_%": round(100 * abs(ecg_feats["sdnn_ecg"] - ppg_feats["sdnn_ppg"]) / (ecg_feats["sdnn_ecg"] + 1e-9), 3),
        "delta_rmssd_%": round(100 * abs(ecg_feats["rmssd_ecg"] - ppg_feats["rmssd_ppg"]) / (ecg_feats["rmssd_ecg"] + 1e-9), 3),
    }
    return {"ecg": ecg_feats, "ppg_simulasi": ppg_feats, "selisih": diffs}


if __name__ == "__main__":
    fs_demo = 360  # sesuai sampling rate asli MIT-BIH
    rng = np.random.default_rng(0)
    ibi_demo = rng.normal(800, 40, size=60)  # ~75 bpm, variabilitas HRV normal
    r_peaks_demo = np.cumsum(ibi_demo) * fs_demo / 1000.0

    hasil = compare_ecg_vs_simulated_ppg(r_peaks_demo, fs_demo, ptt_ms=190, ptt_jitter_ms=10)
    print("=== Perbandingan Fitur HRV: ECG asli vs PPG simulasi (PTT-based) ===")
    print(f"ECG          : {hasil['ecg']}")
    print(f"PPG simulasi : {hasil['ppg_simulasi']}")
    print(f"Selisih (%)  : {hasil['selisih']}")
