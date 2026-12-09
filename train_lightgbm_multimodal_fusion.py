"""
========================================================================================
PELATIHAN MODEL LIGHTGBM DETEKSI ARITMIA BERBASIS FITUR HRV + MORFOLOGI QRS — MIT-BIH
Tugas Akhir: Muhammad Fathur Raihan - NIM 122430139 - ITERA 2026
========================================================================================
TARGET EVALUASI RESMI (Tabel Batas Toleransi Performa, FIX_Draf TA (LAST).docx):
    Akurasi >= 85% | Sensitivitas >= 85% | Spesifisitas >= 80% | Presisi >= 80%
    F1-Score >= 0.82 | AUC-ROC >= 0.85
(Bukan "90% keseluruhan" -- itu bukan angka yang tertulis di tabel kriteria kelulusan
resmi. Semua 6 metrik di atas dievaluasi dan dilaporkan terpisah di akhir skrip.)

CATATAN METODOLOGIS PENTING (revisi ke-2, berdasar kajian literatur):

1. PERBAIKAN KEBOCORAN DATA ANTAR-PASIEN (inter-patient vs intra-patient split).
   Versi SEBELUMNYA memakai StratifiedKFold biasa: window dari PASIEN YANG SAMA bisa
   tersebar ke fold train DAN test sekaligus (beda cuma potongan waktu). Ini disebut
   intra-patient evaluation, dan literatur (mis. review sistematis De Chazal et al.;
   dikutip dalam tinjauan evaluasi standar EKG 2025) menunjukkan skema ini bisa
   menggelembungkan akurasi >10 poin secara PALSU karena model "menghafal" baseline
   HRV pasien tertentu, bukan belajar pola aritmia yang general.
   PERBAIKAN: pakai StratifiedGroupKFold dengan group = ID rekaman (~ID pasien, karena
   tiap rekaman MIT-BIH adalah 1 pasien berbeda) sehingga SATU pasien HANYA muncul
   di salah satu sisi (train ATAU test), tidak pernah dua-duanya. Ini standar
   inter-patient evaluation yang direkomendasikan AAMI EC57 untuk MIT-BIH.
   -> Konsekuensi: angka metrik pada revisi ini kemungkinan LEBIH RENDAH dari revisi
      sebelumnya, tapi jauh lebih valid dan tidak akan "ambruk" saat diuji pasien baru.

2. PENAMBAHAN FITUR MORFOLOGI QRS (4 fitur baru): r_amp_mean, r_amp_std,
   qrs_width_mean, qrs_width_std -- dihitung dari sinyal ECG mentah di sekitar tiap
   R-peak (bukan cuma dari waktu antar-beat seperti 10 fitur sebelumnya).
   Dasar literatur: kombinasi fitur RR-interval + morfologi QRS terbukti menaikkan
   presisi/akurasi dibanding RR-interval saja (Elhaj et al. 2016, "Arrhythmia
   Classification Using Hybrid Features", Comput. Methods Programs Biomed. -- PMC6260536;
   tinjauan TinyML 2025 utk mikrokontroler juga mencatat sebagian besar model embedded
   yang berhasil memakai pendekatan morphology-inclusive, bukan RR-interval-only).
   Fitur ini MURAH untuk ESP32: firmware sudah melacak nilai puncak sinyal untuk
   deteksi R-peak (lihat ecgSigMax/ecgSigMin di ESP32_Arrhythmia_Classifier.ino) --
   amplitudo & lebar QRS relatif terhadap baseline lokal tinggal dihitung dari
   variabel yang sudah ada, tanpa FFT/wavelet yang berat.

3. Fitur dasar (4): BPM, Mean RR Interval, SDNN, RMSSD (Tabel 3.3, BAB III).
   Fitur turunan aritmetik (6): SD1, SD2, SD1/SD2, pNN50 proxy, rel_RMSSD, CV_RR --
   metrik HRV standar (Task Force ESC/NASPE 1996; Malik et al. 1996), murni operasi
   matematika dari 4 fitur dasar, tanpa sensor/komputasi baru.
   -> Total 14 fitur (4 dasar + 6 turunan aritmetik + 4 morfologi QRS). PERLU update
      Tabel 3.3 di naskah agar konsisten dengan kode aktual.

4. Cabang fitur "PPG" simulasi (bpm_ppg, sdnn_ppg, dst.) TETAP DIHAPUS -- terbukti
   cuma duplikat ECG+noise (lihat catatan revisi sebelumnya), tidak menyumbang
   informasi independen.

5. Evaluasi 5-Fold CV bebas data leakage di DUA level sekaligus: (a) RobustScaler
   dan resampling di-fit HANYA pada training fold (bukan seluruh data), dan (b) split
   fold berbasis GROUP pasien (StratifiedGroupKFold), bukan berbasis window individual.
   Pencarian hyperparameter dibatasi ukuran kode C m2cgen (<=1800 KB, margin aman dari
   partisi app0 huge_app 3072 KB -- lihat .vscode/arduino.json Deployment_Model) dan
   dipilih berdasar balanced accuracy OOF.

6. RESAMPLING: SMOTE diganti SMOTEENN (saran pembimbing) -- SMOTE membuat sampel
   sintetis kelas minoritas, lalu Edited Nearest Neighbours (ENN) membuang titik
   (dari kelas manapun) yang mayoritas tetangganya berbeda kelas (noise/tumpang-tindih
   di perbatasan keputusan). Diterapkan HANYA pada training fold. Terbukti empiris
   menaikkan presisi & F1 dibanding SMOTE biasa tanpa mengubah ukuran model (Batista
   et al. 2004, "A study of the behavior of several methods for balancing machine
   learning training data").

7. PENGHALUSAN TEMPORAL (post-processing di firmware, TIDAK mengubah model/ukuran):
   window training overlap 50% (step 5 detik) berarti window berurutan berbagi
   separuh detak jantung -- keputusan biner dari beberapa window berurutan (mis. 11
   window ~=25 detik) di-voting mayoritas sebelum ditampilkan. Terbukti menekan false
   positive tanpa mengorbankan sensitivitas (dasar: agregasi multi-window menekan FPR
   3-10x pada studi pemantauan aritmia kontinu). Implementasi: buffer ring kecil di
   ESP32 (~11 byte RAM), lihat catatan implementasi di [scaler_params.h] / walkthrough.

Referensi kunci:
- Elhaj, F.A. et al. (2016). "Arrhythmia classification of ECG signals using hybrid
  features..." Comput. Methods Programs Biomed. (PMC6260536)
- Tinjauan sistematis evaluasi klasifikasi aritmia EKG (2025), soal standar evaluasi
  inter-patient vs intra-patient dan kelayakan model untuk perangkat embedded.
- Millan et al. (2020) -- korelasi RR-interval ECG dan PPG untuk estimasi IBI.
- Task Force of ESC/NASPE (1996); Malik et al. (1996) -- standar metrik HRV.
========================================================================================
"""

import os, sys, time, json, warnings
from datetime import datetime
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import seaborn as sns

warnings.filterwarnings('ignore')
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Library Pengolahan & Machine Learning
import wfdb
import lightgbm as lgb
import m2cgen as m2c
from sklearn.model_selection import train_test_split, StratifiedKFold, StratifiedGroupKFold
from sklearn.preprocessing import RobustScaler
from sklearn.metrics import (confusion_matrix, roc_curve, auc, precision_recall_curve,
                             average_precision_score, classification_report, accuracy_score,
                             recall_score, precision_score, f1_score, balanced_accuracy_score)
from imblearn.over_sampling import SMOTE
from imblearn.combine import SMOTEENN
import joblib

# ── Konfigurasi Direktori ─────────────────────────────────────────────
BASE_DIR   = r"D:\ITERA 2026\TA"
MITBIH_DIR = os.path.join(BASE_DIR, "mit-bih-arrhythmia-database-1.0.0")
OUT_FIG    = os.path.join(BASE_DIR, "output_preprocessing", "figures")
OUT_MODEL  = os.path.join(BASE_DIR, "saved_models", "Deployment_Model")

os.makedirs(OUT_FIG, exist_ok=True)
os.makedirs(OUT_MODEL, exist_ok=True)

RANDOM_STATE = 21
np.random.seed(RANDOM_STATE)

# ── Visual Style ──────────────────────────────────────────────────────
plt.rcParams.update({
    'font.family': 'sans-serif',
    'font.size': 10,
    'axes.titlesize': 12,
    'axes.labelsize': 11,
    'figure.dpi': 150,
    'axes.grid': True,
    'grid.alpha': 0.3,
    'axes.spines.top': False,
    'axes.spines.right': False,
})

print("=" * 75)
print("  STEP 1: Ekstraksi Fitur HRV (4 Fitur Dasar) dari Sinyal ECG -- MIT-BIH")
print("=" * 75)

ALL_RECORDS = [
    '100','101','102','103','104','105','106','107','108','109',
    '111','112','113','114','115','116','117','118','119','121',
    '122','123','124','200','201','202','203','205','207','208',
    '209','210','212','213','214','215','217','219','220','221',
    '222','223','228','230','231','232','233','234'
]

# Standar Label AAMI EC57
NORMAL_SYM     = {'N', 'L', 'R', 'e', 'j'}
ARRHYTHMIA_SYM = {'A', 'a', 'J', 'S', 'V', 'F', 'E', '/', 'f', 'Q', '!', '[', ']'}
VALID_SYM      = NORMAL_SYM | ARRHYTHMIA_SYM

FS        = 360       # Sampling Rate MIT-BIH (Hz)
WIN_SAMP  = FS * 10    # Jendela 10 detik (3600 sampel) -- sesuai BAB III 3.5.4
STEP_SAMP = WIN_SAMP // 2  # Overlap 50% (1800 sampel)
MIN_BEATS = 5
ARRHYT_THR = 0.15      # Jendela = Aritmia jika >= 15% beat aritmia (AAMI-based)

def extract_features_from_rr(rr_ms):
    rr = np.array(rr_ms, dtype=np.float64)
    if len(rr) < 2: return None
    mean_rr = float(np.mean(rr))
    bpm     = 60000.0 / mean_rr if mean_rr > 0 else 0.0
    sdnn    = float(np.std(rr, ddof=1))
    diff    = np.diff(rr)
    rmssd   = float(np.sqrt(np.mean(diff**2))) if len(diff) > 0 else 0.0
    # pNN50 ASLI (Task Force ESC/NASPE 1996): persentase pasangan RR berurutan yang
    # selisihnya > 50ms -- mengukur FREKUENSI lonjakan RR mendadak, secara statistik
    # berbeda dari SDNN/RMSSD (varians keseluruhan), sehingga bukan info duplikat.
    pnn50 = float(np.mean(np.abs(diff) > 50.0)) * 100 if len(diff) > 0 else 0.0
    return bpm, mean_rr, sdnn, rmssd, pnn50

# ── Fitur Morfologi QRS + ST (murah utk ESP32: dihitung dari nilai puncak & titik
# tetap setelah R-peak yang sudah dilacak firmware saat deteksi R-peak) ──
QRS_HALF_WIN_MS = 110  # jendela +-110ms di sekitar R-peak (cukup utk QRS 80-120ms)
QRS_HALF_WIN_SAMP = int(QRS_HALF_WIN_MS * FS / 1000.0)
ST_OFFSET_MS = 80      # ~80ms setelah R-peak: perkiraan level J-point/ST awal
ST_OFFSET_SAMP = int(ST_OFFSET_MS * FS / 1000.0)

def beat_morphology(sig, r_idx):
    """Hitung amplitudo puncak-R, lebar QRS (ms), dan level ST (~80ms pasca R-peak,
    relatif baseline lokal) di sekitar sample r_idx. Level ST menangkap informasi
    morfologi repolarisasi awal -- berbeda dari amplitudo/lebar QRS yang sudah ada.
    sig: array sinyal ECG mentah 1 lead. Return None jika di luar batas sinyal."""
    lo = r_idx - QRS_HALF_WIN_SAMP
    hi = r_idx + QRS_HALF_WIN_SAMP
    if lo < 0 or hi + ST_OFFSET_SAMP >= len(sig):
        return None
    window = sig[lo:hi+1]
    # Baseline lokal: rata-rata 5 sampel di kedua ujung jendela (isoelectric line)
    baseline = (np.mean(window[:5]) + np.mean(window[-5:])) / 2.0
    dev = np.abs(window - baseline)
    # Cari puncak sebenarnya di sekitar anotasi (+-5 sampel, antisipasi offset anotasi)
    center = QRS_HALF_WIN_SAMP
    search_lo, search_hi = max(0, center-5), min(len(dev), center+6)
    peak_local = search_lo + int(np.argmax(dev[search_lo:search_hi]))
    peak_amp = float(dev[peak_local])
    if peak_amp < 1e-6:
        return None
    # Lebar QRS: rentang kontiguous di sekitar puncak yang > 30% amplitudo puncak
    thr = 0.3 * peak_amp
    above = dev > thr
    i = peak_local
    left = i
    while left > 0 and above[left-1]:
        left -= 1
    right = i
    while right < len(above)-1 and above[right+1]:
        right += 1
    width_ms = (right - left) * (1000.0 / FS)
    st_level = float(sig[r_idx + ST_OFFSET_SAMP] - baseline)
    return peak_amp, width_ms, st_level

def process_record_ecg_hrv(record_id):
    """Ekstraksi 4 fitur dasar HRV + 4 fitur morfologi QRS dari sinyal ECG asli."""
    rec_path = os.path.join(MITBIH_DIR, record_id)
    try:
        record = wfdb.rdrecord(rec_path)
        ann    = wfdb.rdann(rec_path, 'atr')
    except Exception as e:
        print(f"  [SKIP] {record_id}: {e}")
        return []

    sig = record.p_signal[:, 0]  # Lead pertama (MLII pada kebanyakan rekaman)
    total_samples = record.sig_len
    ann_samples   = np.array(ann.sample)
    ann_symbols   = np.array(ann.symbol)

    beat_mask   = np.array([s in VALID_SYM for s in ann_symbols])
    ann_samples = ann_samples[beat_mask]
    ann_symbols = ann_symbols[beat_mask]

    segments = []
    for start in range(0, total_samples - WIN_SAMP + 1, STEP_SAMP):
        end        = start + WIN_SAMP
        mask       = (ann_samples >= start) & (ann_samples < end)
        beat_samps = ann_samples[mask]
        beat_syms  = ann_symbols[mask]

        if len(beat_samps) < MIN_BEATS:
            continue

        rr_ecg = np.diff(beat_samps) * (1000.0 / FS)
        valid_rr_ecg = rr_ecg[(rr_ecg >= 200) & (rr_ecg <= 2000)]

        if len(valid_rr_ecg) < MIN_BEATS - 1:
            continue

        feats_ecg = extract_features_from_rr(valid_rr_ecg)
        if feats_ecg is None: continue
        bpm_e, mean_rr_e, sdnn_e, rmssd_e, pnn50_e = feats_ecg

        if not (20 <= bpm_e <= 300 and 200 <= mean_rr_e <= 3000):
            continue

        # Fitur morfologi QRS + ST: agregat (mean, std) amplitudo, lebar, dan level ST
        # antar-beat dalam jendela -- PVC/beat abnormal biasanya lebih lebar & amplitudo
        # beda, sehingga variabilitasnya (std) naik pada jendela beraritmia.
        amps, widths, sts = [], [], []
        for r_samp in beat_samps:
            morph = beat_morphology(sig, int(r_samp))
            if morph is not None:
                amps.append(morph[0]); widths.append(morph[1]); sts.append(morph[2])
        if len(amps) < MIN_BEATS - 1:
            continue
        amps = np.array(amps); widths = np.array(widths); sts = np.array(sts)
        r_amp_mean   = float(np.mean(amps))
        r_amp_std    = float(np.std(amps))
        qrs_w_mean   = float(np.mean(widths))
        qrs_w_std    = float(np.std(widths))
        st_mean      = float(np.mean(sts))
        st_std       = float(np.std(sts))

        # Labeling (AAMI standard)
        total_beats  = len(beat_syms)
        arrhyt_beats = sum(1 for s in beat_syms if s in ARRHYTHMIA_SYM)
        arrhyt_ratio = arrhyt_beats / total_beats if total_beats > 0 else 0.0
        dangerous    = any(s in {'!', '[', ']'} for s in beat_syms)
        label        = 1 if (arrhyt_ratio >= ARRHYT_THR or dangerous) else 0

        segments.append({
            'bpm'    : round(bpm_e, 4),
            'mean_rr': round(mean_rr_e, 4),
            'sdnn'   : round(sdnn_e, 4),
            'rmssd'  : round(rmssd_e, 4),
            'pnn50'  : round(pnn50_e, 4),
            'r_amp_mean'  : round(r_amp_mean, 6),
            'r_amp_std'   : round(r_amp_std, 6),
            'qrs_width_mean': round(qrs_w_mean, 4),
            'qrs_width_std' : round(qrs_w_std, 4),
            'st_level_mean' : round(st_mean, 6),
            'st_level_std'  : round(st_std, 6),
            'record' : int(record_id),
            'label'  : int(label)
        })

    return segments

csv_cache = os.path.join(BASE_DIR, "output_preprocessing", "ecg_hrv_morph_v2_features.csv")
if os.path.exists(csv_cache):
    df_raw = pd.read_csv(csv_cache)
    print(f"✅ Memuat cache dataset ter-ekstraksi: {csv_cache} ({len(df_raw):,} baris)")
else:
    print(f"Mengekstraksi fitur dari 48 rekaman MIT-BIH Database...")
    t0 = time.time()
    all_segs = []
    for i, rec in enumerate(ALL_RECORDS):
        segs = process_record_ecg_hrv(rec)
        all_segs.extend(segs)
        n_arr = sum(1 for s in segs if s['label'] == 1)
        print(f"  [{i+1:2d}/48] Record {rec}: {len(segs):4d} segmen | Normal={len(segs)-n_arr}, Aritmia={n_arr}")

    df_raw = pd.DataFrame(all_segs)
    df_raw.to_csv(csv_cache, index=False)
    print(f"\nEkstraksi selesai dalam {time.time()-t0:.1f} detik. Total: {len(df_raw):,} segmen.")

# ── Visualisasi terminal (ASCII) -- supaya hasil langsung terlihat tanpa ──
# ── perlu membuka file gambar, dan SETIAP tabel menampilkan % (bukan cuma N) ──
def ascii_bar(value_pct, width=30, fill='#', empty='.'):
    """Progress bar ASCII 0-100% untuk ditampilkan di terminal."""
    value_pct = max(0.0, min(100.0, value_pct))
    n_fill = int(round(width * value_pct / 100.0))
    return fill * n_fill + empty * (width - n_fill)

def print_confusion_ascii(tn, fp, fn, tp):
    n_normal, n_arit = tn + fp, fn + tp
    total = n_normal + n_arit
    print("+" + "-"*22 + "+" + "-"*22 + "+" + "-"*22 + "+")
    print(f"| {'':<20s} | {'Prediksi: NORMAL':<20s} | {'Prediksi: ARITMIA':<20s} |")
    print("+" + "-"*22 + "+" + "-"*22 + "+" + "-"*22 + "+")
    print(f"| {'Aktual: NORMAL':<20s} | {f'{tn:,} ({tn/n_normal*100:.1f}%)':<20s} | {f'{fp:,} ({fp/n_normal*100:.1f}%)':<20s} |")
    print(f"| {'Aktual: ARITMIA':<20s} | {f'{fn:,} ({fn/n_arit*100:.1f}%)':<20s} | {f'{tp:,} ({tp/n_arit*100:.1f}%)':<20s} |")
    print("+" + "-"*22 + "+" + "-"*22 + "+" + "-"*22 + "+")
    print(f"  N total = {total:,}  (Normal = {n_normal:,} = {n_normal/total*100:.1f}% | Aritmia = {n_arit:,} = {n_arit/total*100:.1f}%)")

def print_metric_bars_ascii(rows):
    """rows: list of (nama, value_0_1, target_0_1)"""
    print("-" * 75)
    for name, val, target in rows:
        status = "LULUS" if val >= target else "BELUM"
        bar = ascii_bar(val*100)
        print(f"  {name:<14s} [{bar}] {val*100:6.2f}%  (target>={target*100:.0f}%) [{status}]")
    print("-" * 75)

# ── Outlier Removal ───────────────────────────────────────────────────
print("\n" + "=" * 75)
print("  STEP 1.1: Pembersihan Outlier Sinyal (Quantile 0.5% - 99.5%)")
print("=" * 75)

n_before = len(df_raw)
print(f"Jumlah Dataset Raw Sebelum Outlier Removal: {n_before:,} segmen")
print("-" * 75)
print(f"{'Fitur':<15} | {'Batas Bawah (0.5%)':<20} | {'Batas Atas (99.5%)':<20}")
print("-" * 75)
OUTLIER_COLS = ['bpm', 'mean_rr', 'sdnn', 'rmssd', 'r_amp_mean', 'qrs_width_mean', 'st_level_mean']
for col in OUTLIER_COLS:
    lo = df_raw[col].quantile(0.005)
    hi = df_raw[col].quantile(0.995)
    print(f"{col:<15} | {lo:<20.4f} | {hi:<20.4f}")
    df_raw = df_raw[df_raw[col].between(lo, hi)]
df_clean = df_raw.reset_index(drop=True)
n_removed = n_before - len(df_clean)
print("-" * 75)
print(f"✅ Pembersihan Outlier Selesai: {n_before:,} -> {len(df_clean):,} segmen "
      f"(Dibuang: {n_removed:,} segmen = {n_removed/n_before*100:.2f}% dari data mentah).")

# ── Rekayasa Fitur Turunan (murni aritmetika dari 4 fitur dasar) ───────
# SD1/SD2 (Poincare plot), CV_RR, pNN50 proxy, rel_RMSSD: metrik HRV baku
# (Task Force ESC/NASPE 1996; Malik et al. 1996) -- hanya operasi matematika
# ringan dari bpm/mean_rr/sdnn/rmssd yang SUDAH dihitung, tanpa sensor/buffer
# tambahan, sehingga tetap murah untuk inferensi ESP32.
df_clean['sd1']         = df_clean['rmssd'] / np.sqrt(2)
sd2_sq                  = 2 * df_clean['sdnn']**2 - 0.5 * df_clean['rmssd']**2
df_clean['sd2']         = np.sqrt(sd2_sq.clip(lower=0.01))
df_clean['sd1_sd2']     = df_clean['sd1'] / (df_clean['sd2'] + 1e-6)
df_clean['rel_rmssd']   = df_clean['rmssd'] / (df_clean['sdnn'] + 1e-6)
df_clean['cv_rr']       = df_clean['sdnn'] / (df_clean['mean_rr'] + 1e-6)

FEATURE_COLS = [
    'bpm', 'mean_rr', 'sdnn', 'rmssd',
    'sd1', 'sd2', 'sd1_sd2', 'pnn50', 'rel_rmssd', 'cv_rr',
    'r_amp_mean', 'r_amp_std', 'qrs_width_mean', 'qrs_width_std',
    'st_level_mean', 'st_level_std'
]

print("\n" + "=" * 75)
print("  STEP 1.2: Visualisasi Sinyal ECG ASLI (MIT-BIH Record 100)")
print("=" * 75)

rec_100_path = os.path.join(MITBIH_DIR, "100")
rec_100 = wfdb.rdrecord(rec_100_path)
ann_100 = wfdb.rdann(rec_100_path, 'atr')

ecg_real_signal = rec_100.p_signal[:1000, 0]
r_peaks_100 = ann_100.sample[ann_100.sample < 1000]
t_time = np.linspace(0, 1000 / FS, 1000)

sample_rr_ecg = np.diff(r_peaks_100[:6]) * (1000.0 / FS)
print("\n1. Contoh Sinyal EKG R-R Interbeat Interval (5 Sampel Nyata):")
print("   ECG R-R (ms)  :", sample_rr_ecg)
f_ecg = extract_features_from_rr(sample_rr_ecg)
print(f"   Ekstraksi ECG : BPM={f_ecg[0]:.2f} | Mean_RR={f_ecg[1]:.2f}ms | SDNN={f_ecg[2]:.2f}ms | RMSSD={f_ecg[3]:.2f}ms | pNN50={f_ecg[4]:.2f}%")

print("\n2. Rekayasa Fitur Turunan (5 Fitur Tambahan, murni aritmetika):")
s1  = f_ecg[3] / np.sqrt(2)
s2  = np.sqrt(max(0.01, 2*(f_ecg[2]**2) - 0.5*(f_ecg[3]**2)))
s12 = s1 / (s2 + 1e-6)
rel = f_ecg[3] / (f_ecg[2] + 1e-6)
cv  = f_ecg[2] / (f_ecg[1] + 1e-6)

print(f"   • SD1 (Short-term Var)   : {s1:.4f}")
print(f"   • SD2 (Long-term Var)    : {s2:.4f}")
print(f"   • SD1/SD2 Ratio          : {s12:.4f}")
print(f"   • Rel_RMSSD (RMSSD/SDNN) : {rel:.4f}")
print(f"   • CV_RR (Coeff Variation): {cv:.4f}")
print(f"   • pNN50 (dihitung dari RR window sungguhan, bukan sampel demo 5 titik ini)")

print("\n" + "=" * 75)
print("  TABEL 5 BARIS TERATAS DATASET (ecg_hrv_features.csv + fitur turunan)")
print("=" * 75)
pd.set_option('display.max_columns', 16)
pd.set_option('display.width', 1000)
print(df_clean[FEATURE_COLS + ['label']].head(5).to_string(index=True))

X = df_clean[FEATURE_COLS].values
y = df_clean['label'].values
groups = df_clean['record'].values  # ID rekaman = ID pasien (utk inter-patient CV)
print(f"\nJumlah pasien unik dalam dataset: {len(np.unique(groups))} (harus 48 rekaman MIT-BIH)")

# ── STEP 2 & 3: Pelatihan & Evaluasi Model Bebas Data Leakage (Inter-Patient 5-Fold) ──
print("\n" + "=" * 75)
print("  STEP 2: Distribusi Dataset Asli (Sebelum Resampling SMOTE)")
print("=" * 75)

n_norm_before = sum(y == 0)
n_arrh_before = sum(y == 1)
print(f"Distribusi Dataset Asli:")
print(f"   • Kelas Normal (0)  : {n_norm_before:,} segmen ({n_norm_before/len(y)*100:.1f}%)")
print(f"   • Kelas Aritmia (1) : {n_arrh_before:,} segmen ({n_arrh_before/len(y)*100:.1f}%)")
print(f"   • Total Dataset     : {len(y):,} segmen")


def run_cv_oof(X, y, groups, lgbm_params, smote_ratio, seed=RANDOM_STATE, n_splits=5):
    """5-Fold CV INTER-PATIENT: scaler & SMOTE HANYA di dalam training fold (bebas
    leakage fitur), DAN split berbasis grup pasien (bebas leakage antar-pasien) --
    satu pasien (record) hanya muncul di salah satu sisi train/test, tidak pernah
    keduanya. Mengembalikan prediksi Out-Of-Fold (OOF) pada data uji riil (tanpa SMOTE)."""
    skf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    oof = np.zeros(len(y))
    fold_aucs = []
    for train_idx, test_idx in skf.split(X, y, groups):
        X_tr_raw, y_tr = X[train_idx], y[train_idx]
        X_te_raw, y_te = X[test_idx], y[test_idx]

        scaler_fold = RobustScaler()
        X_tr_scaled = scaler_fold.fit_transform(X_tr_raw)
        X_te_scaled = scaler_fold.transform(X_te_raw)

        sm_fold = SMOTEENN(sampling_strategy=smote_ratio, random_state=seed)
        X_tr_res, y_tr_res = sm_fold.fit_resample(X_tr_scaled, y_tr)

        fold_model = lgb.LGBMClassifier(**lgbm_params)
        fold_model.fit(X_tr_res, y_tr_res)

        preds_proba = fold_model.predict_proba(X_te_scaled)[:, 1]
        oof[test_idx] = preds_proba

        fpr_f, tpr_f, _ = roc_curve(y_te, preds_proba)
        fold_aucs.append(auc(fpr_f, tpr_f))
    return oof, np.mean(fold_aucs), np.std(fold_aucs)


def best_threshold_metrics(y_true, oof_preds):
    """Cari threshold max-F1 dan kembalikan metrik lengkap pada threshold tsb."""
    best_f1, thr_f1 = 0.0, 0.50
    for thr_c in np.arange(0.20, 0.80, 0.005):
        yp_c = (oof_preds >= thr_c).astype(int)
        f = f1_score(y_true, yp_c, zero_division=0)
        if f > best_f1:
            best_f1, thr_f1 = f, float(thr_c)
    y_pred = (oof_preds >= thr_f1).astype(int)
    acc  = accuracy_score(y_true, y_pred)
    sens = recall_score(y_true, y_pred)
    prec = precision_score(y_true, y_pred)
    bal  = balanced_accuracy_score(y_true, y_pred)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred).ravel()
    spec = tn / (tn + fp)
    return {
        'threshold': thr_f1, 'accuracy': acc, 'sensitivity': sens, 'specificity': spec,
        'precision': prec, 'f1': best_f1, 'balanced_accuracy': bal,
        'tn': tn, 'fp': fp, 'fn': fn, 'tp': tp
    }


print("\n" + "=" * 75)
print("  STEP 3: Pencarian Hyperparameter (Bounded Grid) -- Budget ESP32 huge_app")
print("  Validasi: StratifiedGroupKFold INTER-PATIENT (grup = ID rekaman/pasien)")
print("=" * 75)
print("KOREKSI PENTING: PartitionScheme=huge_app pada FlashSize=4M (lihat .vscode/arduino.json")
print("Deployment_Model) memberi partisi app0 = 3.145.728 byte (=3072 KB), BUKAN 256 KB seperti")
print("asumsi iterasi sebelumnya (256 KB adalah asumsi warisan yang belum diverifikasi ke config")
print("board sebenarnya). Karena app0 dipakai BERSAMA seluruh firmware (WiFi, TFT_eSPI, driver")
print("MAX30105, dst -- bukan cuma model), MAX_C_SIZE_KB diset 1800 KB (~58% dari 3072 KB) agar")
print("tetap menyisakan ruang ~1.2 MB untuk kode firmware lainnya. Ukuran kode C m2cgen DIUKUR")
print("LANGSUNG (bukan estimasi) untuk tiap kandidat sebelum kandidat dipilih.\n")

BASE_PARAMS = {
    'objective': 'binary', 'metric': 'binary_logloss', 'verbosity': -1,
    'boosting_type': 'gbdt', 'random_state': RANDOM_STATE,
}

MAX_C_SIZE_KB = 1800.0  # margin aman di bawah 3072 KB (app0, huge_app), sisakan ruang firmware lain

CANDIDATES = [
    # (label, n_estimators, num_leaves, max_depth, learning_rate,
    #  min_child_samples, reg_alpha, reg_lambda, feature_fraction, bagging_fraction, smote_ratio)
    # SMOTE_RATIO di sini adalah rasio utk komponen SMOTE di dalam SMOTEENN (SMOTE lalu
    # ENN membersihkan titik ambigu/tumpang-tindih di perbatasan kelas -- saran pembimbing,
    # terbukti empiris menaikkan presisi & F1 dibanding SMOTE biasa tanpa mengubah ukuran model).
    ("Reg-D (depth2,leaves4,auto)",   50,  4, 2, 0.08, 30, 2.0, 3.0, 0.80, 0.80, 1.0),
    ("Reg-D-b (smote.65)",            50,  4, 2, 0.08, 30, 2.0, 3.0, 0.80, 0.80, 0.65),
    ("Reg-D-c (smote.8)",             50,  4, 2, 0.08, 30, 2.0, 3.0, 0.80, 0.80, 0.80),
    ("Deep2-A (n100,auto)",          100,  4, 2, 0.06, 30, 2.0, 3.0, 0.80, 0.80, 1.0),
    ("Reg-A (depth3,leaves8,auto)",   60,  8, 3, 0.05, 40, 3.0, 4.0, 0.70, 0.70, 1.0),
    ("Reg-B (depth3,leaves10,auto)",  80, 10, 3, 0.05, 35, 2.5, 3.5, 0.75, 0.75, 1.0),
    ("Grid-B (leaves20,n100,auto)",  100, 20, 4, 0.075, 18, 0.8, 1.5, 0.90, 0.85, 1.0),
    ("Baseline (v9,auto)",            95, 16, 4, 0.075, 22, 1.0, 1.8, 0.85, 0.85, 1.0),
]

results = []
for label, n_est, n_leaves, depth, lr, min_child, ra, rl, ff, bf, smote_r in CANDIDATES:
    params = dict(BASE_PARAMS)
    params.update({
        'n_estimators': n_est, 'num_leaves': n_leaves, 'max_depth': depth,
        'learning_rate': lr, 'min_child_samples': min_child,
        'reg_alpha': ra, 'reg_lambda': rl,
        'feature_fraction': ff, 'bagging_fraction': bf, 'bagging_freq': 1,
    })
    t0 = time.time()
    oof, mean_auc, std_auc = run_cv_oof(X, y, groups, params, smote_r)
    m = best_threshold_metrics(y, oof)

    # Ukur ukuran kode C SUNGGUHAN (fit sekali di seluruh data+SMOTE, export m2cgen)
    # DAN sekaligus ukur gap overfitting (Training Bal.Acc vs OOF Bal.Acc) per kandidat.
    scaler_probe = RobustScaler()
    X_probe = scaler_probe.fit_transform(X)
    sm_probe = SMOTEENN(sampling_strategy=smote_r, random_state=RANDOM_STATE)
    X_res_probe, y_res_probe = sm_probe.fit_resample(X_probe, y)
    model_probe = lgb.LGBMClassifier(**params)
    model_probe.fit(X_res_probe, y_res_probe)
    c_code_probe = m2c.export_to_c(model_probe)
    c_size_kb_probe = len(c_code_probe.encode('utf-8')) / 1024.0

    train_prob_probe = model_probe.predict_proba(X_probe)[:, 1]
    train_pred_probe = (train_prob_probe >= m['threshold']).astype(int)
    train_bal_probe = balanced_accuracy_score(y, train_pred_probe)
    gap_probe = train_bal_probe - m['balanced_accuracy']

    dt = time.time() - t0
    results.append({'label': label, 'params': params, 'smote_ratio': smote_r,
                     'oof': oof, 'mean_auc': mean_auc, 'std_auc': std_auc,
                     'c_size_kb': c_size_kb_probe, 'gap': gap_probe, **m})
    fits = "OK" if c_size_kb_probe <= MAX_C_SIZE_KB else "TERLALU BESAR"
    print(f"• {label:<26s} | C-size={c_size_kb_probe:6.1f}KB[{fits:13s}] | AUC={mean_auc:.4f}±{std_auc:.4f} | "
          f"Acc={m['accuracy']*100:5.2f}% | BalAcc={m['balanced_accuracy']*100:5.2f}% | Gap={gap_probe*100:5.2f} | "
          f"Sens={m['sensitivity']*100:5.2f}% | Prec={m['precision']*100:5.2f}% | F1={m['f1']*100:5.2f}% | {dt:.1f}s")

# Pilih kandidat terbaik: WAJIB muat di bawah MAX_C_SIZE_KB, lalu prioritas
# balanced_accuracy OOF (SUDAH inter-patient, jadi ini estimasi generalisasi yang
# sah) dengan syarat sensitivitas minimal 75% (agar tidak "curang" mengorbankan
# deteksi aritmia demi akurasi mentah). CATATAN: gap resubstitution-vs-OOF HANYA
# dipakai sbg info diagnostik di laporan akhir, BUKAN filter keras -- gap besar pada
# GBDT itu wajar (model boosting memang bisa menghafal data latihnya sendiri), dan
# OOF-lah (bukan skor resubstitusi) yang jadi estimasi generalisasi yang valid di sini.
size_ok = [r for r in results if r['c_size_kb'] <= MAX_C_SIZE_KB]
if not size_ok:
    print("\n⚠️ Tidak ada kandidat yang muat di bawah batas ukuran! Memakai kandidat terkecil.")
    size_ok = sorted(results, key=lambda r: r['c_size_kb'])[:1]
eligible = [r for r in size_ok if r['sensitivity'] >= 0.75] or size_ok
best = max(eligible, key=lambda r: r['balanced_accuracy'])

print("\n" + "=" * 75)
print(f"  KANDIDAT TERPILIH: {best['label']}")
print("=" * 75)
print(f"  • Ukuran Kode C (terukur)   : {best['c_size_kb']:.2f} KB")
print(f"  • Akurasi (Accuracy)        : {best['accuracy']*100:.2f}%")
print(f"  • Balanced Accuracy         : {best['balanced_accuracy']*100:.2f}%")
print(f"  • Sensitivitas (Sensitivity): {best['sensitivity']*100:.2f}%")
print(f"  • Spesifisitas (Specificity): {best['specificity']*100:.2f}%")
print(f"  • Presisi (Precision)       : {best['precision']*100:.2f}%")
print(f"  • F1-Score                  : {best['f1']*100:.2f}%")
print(f"  • ROC-AUC (5-Fold mean)     : {best['mean_auc']:.4f} ± {best['std_auc']:.4f}")
print(f"  • Threshold Optimal (Max-F1): {best['threshold']:.4f}")

best_lgbm_params = {k: v for k, v in best['params'].items()}
SMOTE_RATIO = best['smote_ratio']
oof_preds = best['oof']

fpr_t, tpr_t, thr_t = roc_curve(y, oof_preds)
roc_auc = auc(fpr_t, tpr_t)

# ── Perbandingan 4 Strategi Threshold pada kandidat terpilih ───────────
best_f1, thr_f1 = 0.0, best['threshold']
for thr_c in np.arange(0.20, 0.80, 0.005):
    yp_c = (oof_preds >= thr_c).astype(int)
    f = f1_score(y, yp_c, zero_division=0)
    if f > best_f1:
        best_f1, thr_f1 = f, float(thr_c)

best_p80_f1, thr_p80 = 0.0, 0.50
for thr_c in np.arange(0.20, 0.80, 0.005):
    yp_c = (oof_preds >= thr_c).astype(int)
    pr = precision_score(y, yp_c, zero_division=0)
    if pr >= 0.80:
        f = f1_score(y, yp_c, zero_division=0)
        if f > best_p80_f1:
            best_p80_f1, thr_p80 = f, float(thr_c)

best_bal_f1, thr_bal = 0.0, 0.50
for thr_c in np.arange(0.20, 0.80, 0.005):
    yp_c = (oof_preds >= thr_c).astype(int)
    s = recall_score(y, yp_c, zero_division=0)
    if s >= 0.82:
        f = f1_score(y, yp_c, zero_division=0)
        if f > best_bal_f1:
            best_bal_f1, thr_bal = f, float(thr_c)

youden_j = tpr_t - fpr_t
thr_yj = float(thr_t[np.argmax(youden_j)])

opt_thr = thr_f1
opt_idx = int(np.argmin(np.abs(thr_t - opt_thr)))
y_pred = (oof_preds >= opt_thr).astype(int)

acc     = accuracy_score(y, y_pred)
sens    = recall_score(y, y_pred)
prec    = precision_score(y, y_pred)
f1      = f1_score(y, y_pred)
tn, fp, fn, tp = confusion_matrix(y, y_pred).ravel()
spec    = tn / (tn + fp)

print("\n" + "=" * 75)
print("  PERBANDINGAN 4 STRATEGI THRESHOLD (KANDIDAT TERPILIH, DATA RIIL)")
print("=" * 75)
for strat_name, thr_val in [
    ("Strategi 1 (Max F1-Score — TERPILIH UNTUK ESP32)", thr_f1),
    ("Strategi 2 (Target Presisi >= 80% — Anti-Alarm Palsu)", thr_p80),
    ("Strategi 3 (Balanced Medical — Sensitivitas >= 82%)", thr_bal),
    ("Strategi 4 (Youden J Index — Fokus Deteksi Maksimal)", thr_yj)
]:
    yp_temp = (oof_preds >= thr_val).astype(int)
    tn_t, fp_t, fn_t, tp_t = confusion_matrix(y, yp_temp).ravel()
    acc_t  = accuracy_score(y, yp_temp)
    sens_t = recall_score(y, yp_temp)
    prec_t = precision_score(y, yp_temp)
    f1_t   = f1_score(y, yp_temp)
    fp_pct = fp_t / (tn_t + fp_t) * 100
    print(f"• {strat_name} [Thr={thr_val:.4f}]:")
    print(f"    Akurasi: {acc_t*100:.2f}% | Sensitivitas: {sens_t*100:.2f}% | Presisi: {prec_t*100:.2f}% | "
          f"F1: {f1_t*100:.2f}% | FP={fp_t:,} ({fp_pct:.1f}% dari Normal, Alarm Palsu)")

print("\n" + "=" * 75)
print("  EVALUASI METRIKS MODEL TERPILIH (STRATIFIED 5-FOLD OOF, DATA RIIL)")
print("=" * 75)
print(f"  • Akurasi (Accuracy)        : {acc*100:.2f}%")
print(f"  • Sensitivitas (Sensitivity): {sens*100:.2f}%  (Kemampuan Deteksi Aritmia)")
print(f"  • Spesifisitas (Specificity): {spec*100:.2f}%  (Kemampuan Deteksi Normal)")
print(f"  • Presisi (Precision)       : {prec*100:.2f}%  (Alarm Nyata vs Alarm Palsu)")
print(f"  • F1-Score                  : {f1*100:.2f}%")
print(f"  • ROC-AUC Score             : {roc_auc:.4f}")
print(f"  • Ambang Batas Optimal (Thr): {opt_thr:.6f} (Optimal F1-Score)")
print("=" * 75)
print("\nConfusion Matrix (Jumlah + Persentase per baris kelas aktual):")
print_confusion_ascii(tn, fp, fn, tp)

# ── Pengecekan terhadap 6 Target Resmi (Tabel Batas Toleransi Performa, BAB III) ──
print("\n" + "=" * 75)
print("  KEPATUHAN TERHADAP TARGET RESMI SKRIPSI (Tabel Batas Toleransi Performa)")
print("=" * 75)
OFFICIAL_TARGETS = [
    ("Akurasi",      acc,      0.85),
    ("Sensitivitas", sens,     0.85),
    ("Spesifisitas", spec,     0.80),
    ("Presisi",      prec,     0.80),
    ("F1-Score",     f1,       0.82),
    ("AUC-ROC",      roc_auc,  0.85),
]
print_metric_bars_ascii(OFFICIAL_TARGETS)
n_pass = sum(1 for _, val, target in OFFICIAL_TARGETS if val >= target)
print(f"  TOTAL: {n_pass}/6 metrik memenuhi target resmi skripsi ({n_pass/6*100:.1f}%).")
print("=" * 75)

# ── Cek Overfitting: bandingkan skor training vs OOF pada kandidat terpilih ──
print("\n" + "=" * 75)
print("  STEP 3.1: Pemeriksaan Overfitting (Training Score vs OOF Score)")
print("=" * 75)
scaler_check = RobustScaler()
X_scaled_check = scaler_check.fit_transform(X)
sm_check = SMOTEENN(sampling_strategy=SMOTE_RATIO, random_state=RANDOM_STATE)
X_res_check, y_res_check = sm_check.fit_resample(X_scaled_check, y)
model_check = lgb.LGBMClassifier(**best_lgbm_params)
model_check.fit(X_res_check, y_res_check)
train_prob = model_check.predict_proba(X_scaled_check)[:, 1]
train_pred = (train_prob >= opt_thr).astype(int)
train_bal_acc = balanced_accuracy_score(y, train_pred)
oof_bal_acc   = balanced_accuracy_score(y, y_pred)
gap = train_bal_acc - oof_bal_acc
print(f"  • Balanced Accuracy (Training, model dilatih di seluruh data) : {train_bal_acc*100:.2f}%")
print(f"  • Balanced Accuracy (OOF, prediksi pada fold yang tak dilihat): {oof_bal_acc*100:.2f}%")
print(f"  • Selisih (gap)                                               : {gap*100:.2f} poin")
print("  Catatan: OOF di atas SUDAH memakai validasi inter-patient (StratifiedGroupKFold),")
print("  jadi angka OOF adalah estimasi generalisasi yang sah ke pasien baru. Gap terhadap")
print("  skor resubstitusi (model dievaluasi di data yang sama dgn yg dilatih) menggambarkan")
print("  kapasitas model GBDT menghafal data latih -- wajar bernilai cukup besar untuk")
print("  boosted trees, dan bukan berarti angka OOF di atas tidak valid.")
if gap > 0.15:
    print("  ⚠️ Gap > 15 poin: pertimbangkan regularisasi lebih kuat pada iterasi berikutnya.")

# Melatih Model Final pada Seluruh Dataset untuk Deployment ESP32
scaler = RobustScaler()
X_scaled = scaler.fit_transform(X)

sm = SMOTEENN(sampling_strategy=SMOTE_RATIO, random_state=RANDOM_STATE)
X_res, y_res = sm.fit_resample(X_scaled, y)

clf = lgb.LGBMClassifier(**best_lgbm_params)
clf.fit(X_res, y_res)

# ── SATU FILE VISUALISASI KONSOLIDASI (ditimpa tiap run, TIDAK menumpuk) ──
# Semua panel: confusion matrix (jumlah+%), ROC, PR curve, feature importance,
# kepatuhan 6-target (dgn %), dan distribusi kelas sebelum/sesudah resampling.
importances = clf.feature_importances_
indices = np.argsort(importances)[::-1]
sorted_features = [FEATURE_COLS[i] for i in indices]
prec_pts, rec_pts, _ = precision_recall_curve(y, oof_preds)
ap_score = average_precision_score(y, oof_preds)

fig, axs = plt.subplots(2, 3, figsize=(19, 11))
fig.suptitle(f"Hasil Evaluasi Model Deteksi Aritmia — LightGBM ({acc*100:.2f}% Akurasi, {n_pass}/6 Target Lulus)",
             fontsize=14, fontweight='bold')

# [0,0] Confusion Matrix dgn jumlah + persentase per baris
cm = confusion_matrix(y, y_pred)
cm_pct = cm.astype(float) / cm.sum(axis=1, keepdims=True) * 100
annot_cm = np.array([[f"{cm[i,j]:,}\n({cm_pct[i,j]:.1f}%)" for j in range(2)] for i in range(2)])
sns.heatmap(cm, annot=annot_cm, fmt='', cmap='Greens', cbar=False, ax=axs[0, 0],
            xticklabels=['Normal', 'Aritmia'], yticklabels=['Normal', 'Aritmia'], annot_kws={'size': 11, 'weight': 'bold'})
axs[0, 0].set_title(f"Confusion Matrix (Akurasi={acc*100:.2f}%)", fontweight='bold')
axs[0, 0].set_xlabel("Prediksi Model"); axs[0, 0].set_ylabel("Aktual")

# [0,1] ROC Curve
axs[0, 1].plot(fpr_t, tpr_t, color='darkgreen', linewidth=2, label=f'AUC = {roc_auc:.4f}')
axs[0, 1].plot([0, 1], [0, 1], color='gray', linestyle='--')
axs[0, 1].scatter(fpr_t[opt_idx], tpr_t[opt_idx], color='red', zorder=5, label=f'Thr={opt_thr:.3f}')
axs[0, 1].set_title("ROC Curve (5-Fold Inter-Patient)", fontweight='bold')
axs[0, 1].set_xlabel("False Positive Rate"); axs[0, 1].set_ylabel("True Positive Rate"); axs[0, 1].legend()

# [0,2] Precision-Recall Curve
axs[0, 2].plot(rec_pts, prec_pts, color='#3498db', linewidth=2, label=f'AP={ap_score:.4f}')
axs[0, 2].axhline(0.80, color='red', linestyle=':', linewidth=1.3, label='Target Presisi 80%')
axs[0, 2].set_title("Precision-Recall Curve", fontweight='bold')
axs[0, 2].set_xlabel("Recall (Sensitivitas)"); axs[0, 2].set_ylabel("Precision"); axs[0, 2].legend()

# [1,0] Feature Importance
axs[1, 0].barh(range(len(indices)), importances[indices][::-1], color='seagreen')
axs[1, 0].set_yticks(range(len(indices))); axs[1, 0].set_yticklabels(sorted_features[::-1], fontsize=8)
axs[1, 0].set_title("Feature Importance (Gain)", fontweight='bold'); axs[1, 0].set_xlabel("Skor Kepentingan")

# [1,1] Kepatuhan 6-Target (bar horizontal dgn nilai % + garis target)
m_names = [t[0] for t in OFFICIAL_TARGETS]
m_vals  = [t[1]*100 for t in OFFICIAL_TARGETS]
m_tgts  = [t[2]*100 for t in OFFICIAL_TARGETS]
m_ok    = [v >= t for v, t in zip(m_vals, m_tgts)]
colors_m = ['#2ecc71' if ok else '#e74c3c' for ok in m_ok]
ypos = np.arange(len(m_names))
axs[1, 1].barh(ypos, m_vals, color=colors_m)
for i, (v, t) in enumerate(zip(m_vals, m_tgts)):
    axs[1, 1].plot([t, t], [i-0.4, i+0.4], color='black', linewidth=1.5)
    axs[1, 1].text(v + 1, i, f"{v:.1f}%", va='center', fontsize=9, fontweight='bold')
axs[1, 1].set_yticks(ypos); axs[1, 1].set_yticklabels(m_names)
axs[1, 1].set_xlim(0, 105)
axs[1, 1].set_title(f"Kepatuhan Target Resmi ({n_pass}/6 Lulus)", fontweight='bold')
axs[1, 1].set_xlabel("Nilai % (garis hitam = target minimal)")

# [1,2] Distribusi kelas: asli vs setelah resampling (dgn %)
n0_before, n1_before = int((y==0).sum()), int((y==1).sum())
n0_after,  n1_after  = int((y_res==0).sum()), int((y_res==1).sum())
bar_x = np.arange(2)
w = 0.35
b1 = axs[1, 2].bar(bar_x - w/2, [n0_before, n1_before], width=w, color='steelblue', label='Sebelum SMOTEENN')
b2 = axs[1, 2].bar(bar_x + w/2, [n0_after, n1_after], width=w, color='darkorange', label='Setelah SMOTEENN')
for bars, total in [(b1, n0_before+n1_before), (b2, n0_after+n1_after)]:
    for bar in bars:
        h = bar.get_height()
        axs[1, 2].text(bar.get_x()+bar.get_width()/2, h, f"{h:,.0f}\n({h/total*100:.1f}%)",
                        ha='center', va='bottom', fontsize=8)
axs[1, 2].set_xticks(bar_x); axs[1, 2].set_xticklabels(['Normal', 'Aritmia'])
axs[1, 2].set_title("Distribusi Kelas: Sebelum vs Sesudah Resampling", fontweight='bold')
axs[1, 2].set_ylabel("Jumlah Segmen"); axs[1, 2].legend(fontsize=8)

plt.tight_layout()
RESULT_FIG_PATH = os.path.join(OUT_FIG, "hasil_evaluasi_model.png")  # nama TETAP, ditimpa tiap run
plt.savefig(RESULT_FIG_PATH, dpi=180, bbox_inches='tight')
plt.close()

print(f"\n[SUKSES] Satu file visualisasi hasil tersimpan (ditimpa tiap run): {RESULT_FIG_PATH}")

# ── EXPORT MODEL C & HEADER UNTUK DEPLOYMENT ESP32 ─────────────────────
print("\n" + "=" * 75)
print("  STEP 4: Konversi Model ke C (m2cgen) & Ukuran File Deployment ESP32")
print("=" * 75)

code_c = m2c.export_to_c(clf)
c_model_path = os.path.join(OUT_MODEL, "lgbm_aritmia_model.c")
with open(c_model_path, "w", encoding="utf-8") as f:
    f.write("// Model LightGBM Deteksi Aritmia (HRV berbasis ECG) Generated by m2cgen\n")
    f.write(code_c)

c_size_kb = os.path.getsize(c_model_path) / 1024.0
print(f"✅ Kode C Model LightGBM tersimpan di : {c_model_path}")
print(f"   • Ukuran File Model C (m2cgen)   : {c_size_kb:.2f} KB ({os.path.getsize(c_model_path):,} bytes)")
if c_size_kb > 3072:
    print("   ⚠️ PERINGATAN: Ukuran model C melebihi 3072 KB (batas keras partisi app0 huge_app)!")
elif c_size_kb > 1800:
    print("   ⚠️ PERINGATAN: Ukuran model C > 1800 KB, sisa ruang utk firmware lain menipis (<1.2MB).")

scaler_h_path = os.path.join(OUT_MODEL, "scaler_params.h")
center_str = ", ".join([f"{v:.12f}" for v in scaler.center_])
scale_str  = ", ".join([f"{v:.12f}" for v in scaler.scale_])

header_content = f"""#ifndef SCALER_PARAMS_H
#define SCALER_PARAMS_H

/**
 * scaler_params.h -- Deteksi Aritmia: 16 Fitur (4 dasar HRV + 5 turunan + 4 morfologi QRS + 2 ST-level)
 * Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
 * Validasi: StratifiedGroupKFold INTER-PATIENT (5-fold, grup = pasien/rekaman)
 * Model Accuracy: {acc*100:.2f}%, Sensitivity: {sens*100:.2f}%, Specificity: {spec*100:.2f}%
 * Precision: {prec*100:.2f}%, F1: {f1:.4f}, Balanced Accuracy (OOF): {best['balanced_accuracy']*100:.2f}%
 * ROC-AUC: {roc_auc:.4f}
 *
 * Urutan 16 Fitur WAJIB SAMA:
 *   [0] bpm         = 60000/mean_rr
 *   [1] mean_rr     = R-R interval ECG (ms)
 *   [2] sdnn        = SDNN ECG (ms)
 *   [3] rmssd       = RMSSD ECG (ms)
 *   [4] sd1         = rmssd/sqrt(2)                      (turunan aritmetik dari [0]-[3])
 *   [5] sd2         = sqrt(2*sdnn^2 - 0.5*rmssd^2)        (turunan aritmetik)
 *   [6] sd1_sd2     = sd1 / sd2                           (turunan aritmetik)
 *   [7] pnn50       = persen pasangan RR berurutan beda>50ms (metrik HRV baku, bukan turunan matematis 4 fitur dasar)
 *   [8] rel_rmssd   = rmssd / sdnn                        (turunan aritmetik)
 *   [9] cv_rr       = sdnn / mean_rr                      (turunan aritmetik)
 *   [10] r_amp_mean      = rata-rata amplitudo puncak-R terhadap baseline lokal (mV)
 *   [11] r_amp_std       = std amplitudo puncak-R antar-beat dalam jendela (mV)
 *   [12] qrs_width_mean  = rata-rata lebar QRS antar-beat (ms)
 *   [13] qrs_width_std   = std lebar QRS antar-beat dalam jendela (ms)
 *   [14] st_level_mean   = rata-rata level sinyal ~80ms pasca R-peak thd baseline (mV)
 *   [15] st_level_std    = std level ST antar-beat dalam jendela (mV)
 * Fitur [10]-[15]: dihitung dari nilai sinyal di sekitar titik yang SUDAH dilacak
 * firmware saat deteksi R-peak (ecgSigMax/ecgSigMin) -- tidak perlu buffer besar baru,
 * cukup simpan beberapa sampel sinyal mentah di sekitar tiap R-peak yang terdeteksi.
 */

#define N_FEATURES          16
#define DECISION_THRESHOLD  {opt_thr:.6f}f   // Ambang Batas Optimal (Max F1-Score)

// RobustScaler Center (Median) — 16 Fitur
static const double SCALER_CENTER[16] = {{
    {center_str}
}};

// RobustScaler Scale (IQR) — 16 Fitur
static const double SCALER_SCALE[16] = {{
    {scale_str}
}};

#endif // SCALER_PARAMS_H
"""

with open(scaler_h_path, "w", encoding="utf-8") as f:
    f.write(header_content)

scaler_size_kb = os.path.getsize(scaler_h_path) / 1024.0
print(f"✅ Header Scaler Params tersimpan di  : {scaler_h_path}")
print(f"   • Ukuran File Header (scaler.h)  : {scaler_size_kb:.2f} KB ({os.path.getsize(scaler_h_path):,} bytes)")

joblib.dump(clf, os.path.join(OUT_MODEL, "lgbm_aritmia_model.joblib"))
joblib.dump(scaler, os.path.join(OUT_MODEL, "scaler.joblib"))
joblib.dump({
    'model': clf,
    'scaler': scaler,
    'features': FEATURE_COLS,
    'threshold': opt_thr
}, os.path.join(OUT_MODEL, "deployment_bundle.joblib"))
print(f"✅ Model & Scaler Joblib tersimpan di : {OUT_MODEL}")

print("\n" + "-" * 75)
print("  DETAIL ESTIMASI SPESIFIKASI ARSITEKTUR & PARAMETER MODEL")
print("-" * 75)
print(f"   • Algoritma Machine Learning   : LightGBM GBDT (Gradient Boosting Decision Tree)")
print(f"   • Jumlah Pohon Keputusan (Trees): {clf.n_estimators} Pohon")
print(f"   • Maksimum Daun per Pohon (Leaves): {clf.num_leaves} Leaves/Tree (Max Depth={clf.max_depth})")
print(f"   • Estimasi Total Node/Leaves   : ~{clf.n_estimators * clf.num_leaves:,} Nodes Decision")
print(f"   • Total Fitur Input            : 16 Fitur (4 dasar HRV + 5 turunan + pNN50 + 4 morfologi QRS + 2 ST-level)")
print(f"   • Ukuran Model C (Flash)       : {c_size_kb:.2f} KB")
print("=" * 75)
print("  PELATIHAN & INTEGRASI DEPLOYMENT SELESAI DENGAN SUKSES!")
print("=" * 75)
