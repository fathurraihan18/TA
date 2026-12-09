"""
========================================================================================
PELATIHAN & EKSPOR MODEL LIGHTGBM FINAL -- ECG+PPG MULTIMODAL (EARLY FUSION) -- MIT-BIH
Tugas Akhir: Muhammad Fathur Raihan - NIM 122430139 - ITERA 2026
========================================================================================
TUJUAN SKRIP INI

Skrip ini adalah JALUR PRODUKSI: melatih & meng-ekspor SATU model LightGBM final --
ECG+PPG multimodal (early fusion, feature-level, PPG disimulasikan dari ECG lewat model
PTT/Pulse Transit Time) -- ke kode C (m2cgen) siap deploy di ESP32. Model ini WAJIB
memakai fitur gabungan ECG+PPG sesuai judul TA & arsitektur early fusion (BAB II & III
draf skripsi), TERLEPAS dari hasil perbandingan performa thd model ECG-only.

PERBANDINGAN Model A (ECG-only) vs Model B (ECG+PPG) TIDAK LAGI ADA DI SKRIP INI.
Versi sebelumnya melatih & membandingkan keduanya berdampingan (utk membuktikan
kontribusi kuantitatif PPG secara jujur di BAB IV) -- eksperimen pembanding itu SEKARANG
dipindah sepenuhnya ke `Training_LightGBM.ipynb` (Bagian 15, "STEP 5 -- Tabel
Perbandingan Model A vs Model B", termasuk grafik batang berdampingan), supaya skrip ini
bisa dijalankan cepat & berulang hanya utk menghasilkan artefak deployment dari
konfigurasi yang sudah teruji. Kalau butuh angka pembanding ECG-only vs ECG+PPG utk
BAB IV, jalankan notebook itu -- BUKAN skrip ini.

Fungsi ekstraksi fitur (STEP 1) tetap menghitung KEDUA modalitas sekaligus dalam satu
pass per rekaman (16 fitur ECG + 4 fitur PPG simulasi, efisien, tidak ada pemrosesan
ganda) -- hanya langkah PELATIHAN & EKSPOR-nya yang sekarang murni utk model gabungan.

========================================================================================
ASAL-USUL MODEL SIMULASI PPG DI SKRIP INI -- KOREKSI ATRIBUSI (PENTING, baca sebelum sidang)

Investigasi forensik terhadap __pycache__/train_lightgbm_multimodal_fusion.cpython-313.pyc
(bytecode dari versi SANGAT LAMA train_lightgbm_multimodal_fusion.py, sebelum cabang PPG-
nya dihapus) menemukan bahwa PPG DULU disimulasikan dengan model constant-delay (PTT):

    PTT ~ N(230ms, 8ms)  ->  interval P-P PPG = interval R-R ECG + selisih PTT antar-detak

TELAH DICEK ULANG langsung terhadap teks lengkap Millan, C.A.; Giron, N.A.; Lopez, D.M.
(2020), "Analysis of Relevant Features from Photoplethysmographic Signals for Atrial
Fibrillation Classification," Int. J. Environ. Res. Public Health, 17, 498 -- dan
KLAIM "sesuai model PTT Millan et al. (2020)" pada versi skrip sebelumnya TIDAK AKURAT.
Faktanya (Bagian 2.2 & Kesimpulan paper tsb.):
  - Paper itu SENDIRI TIDAK PERNAH mensimulasikan sinyal/puncak PPG. Karena tidak ada
    dataset publik ECG+PPG berlabel AF, mereka justru MEMAKAI INTERVAL R-R ECG APA ADANYA
    sebagai pengganti interval PPG -- TANPA transformasi/pergeseran apa pun -- dengan
    dasar argumen "ECG & PPG hanya berbeda delay PTT yang nyaris konstan, dan indeks
    korelasi antar-interval keduanya sangat dekat 1" (mereka MENGUTIP studi lain, Gil, E.
    et al. (2010), Physiol. Meas. 31, 1271-1290, utk klaim korelasi ini -- bukan hasil
    eksperimen mereka sendiri).
  - Gambar 1 pada paper itu (perbandingan puncak ECG vs PPG) BUKAN data/eksperimen asli
    mereka -- captionnya sendiri menyatakan diambil dari Sanchez, D.M. (2014), Sevilla,
    6, 116 -- hanya dipakai sebagai ilustrasi konsep delay PTT, bukan bukti empiris paper.
  - Paper itu TIDAK memberi angka PTT numerik apa pun, dan TIDAK memiliki model variasi/
    jitter PTT antar-detak sama sekali (delay dianggap konstan -> secara matematis
    interval P-P akan identik dengan interval R-R jika delaynya benar-benar konstan).

KESIMPULAN: premis KUALITATIF "ECG & PPG hanya berbeda delay PTT yang (hampir) konstan,
korelasi antar-interval ~1" ADALAH akurat dikutip dari paper tsb. Tetapi PROSEDUR SIMULASI
di skrip ini (menggeser tiap R-peak sejauh PTT + jitter Gaussian untuk menghasilkan puncak
PPG sintetis) BUKAN metode yang dipakai Millan et al. (2020) -- itu adalah KONSTRUKSI/
EKSTENSI milik proyek TA ini sendiri. Sitasi yang LEBIH TEPAT & LEBIH BARU untuk bagian
jitter-nya adalah Ajtay, B.E.; Beres, S.; Hejjel, L. (2023), "The oscillating pulse
arrival time as a physiological explanation regarding the difference between ECG- and
Photoplethysmogram-derived heart rate variability parameters," Biomedical Signal
Processing and Control, 79, 104033 -- paper ini memberi rumus eksplisit
PPI(n) = RRI(n) - PAT(n-1) + PAT(n) (interval P-P PPG = interval R-R ECG + SELISIH pulse
arrival time antar-detak berurutan), yang SECARA ALJABAR identik dgn operasi
simulate_ppg_peak_samples() di bawah (geser tiap R-peak sejauh PAT/PTT lalu hitung ulang
interval), dan membuktikan variasi PAT antar-detak ini nyata secara fisiologis (terkait
respirasi) -- bukan sekadar asumsi pemrograman. CATATAN JUJUR: paper Ajtay et al. (2023)
TIDAK memberi angka SD PAT dalam ms, jadi nilai PTT_JITTER_MS=10ms di bawah TETAP berstatus
"nilai umum literatur (~150-250ms utk PTT_MS, jitter dipilih sbg proporsi kecil dari itu)",
BUKAN angka yang diambil langsung dari Ajtay et al. atau paper manapun -- lihat docstring
simulate_ppg_ptt.py & fungsi simulate_ppg_peak_samples() di bawah untuk detail. Nilai ini
bisa diubah lewat konstanta PTT_MS / PTT_JITTER_MS di bawah tanpa mengubah kode lain.

Kesimpulan "PPG cuma duplikat ECG" pada iterasi lama TIDAK dipakai mentah-mentah di sini
-- skrip ini MENGUJI ULANG klaim itu (lihat Training_LightGBM.ipynb Bagian 15 utk hasil
uji-nya) dengan metodologi yang sudah bebas data-leakage (StratifiedGroupKFold per-pasien
+ SMOTEENN hanya di training fold), yang TIDAK dipakai pada skrip lama (skrip lama pakai
StratifiedKFold biasa, rawan bocor antar-pasien). Perlu dicatat: jika PTT benar-benar
konstan tanpa jitter (spt asumsi implisit Millan et al. 2020), fitur PPG akan SECARA
MATEMATIS identik dengan fitur ECG (delta = 0) -- jitter Gaussian di skrip ini yang
membuat fitur PPG punya informasi yang (berpotensi) berbeda dari fitur ECG.

========================================================================================
CATATAN METODOLOGI -- SMOTEENN + scale_pos_weight & smoothing temporal

Skrip ini memakai kombinasi SMOTEENN (resampling di training fold) + `scale_pos_weight`
(dihitung SETELAH SMOTEENN, per fold) sbg strategi penyeimbangan kelas, dan smoothing
temporal (majority-vote antar-window per rekaman) sbg langkah pasca-prediksi -- keduanya
identik Training_LightGBM.ipynb. SMOTEENN sendiri (vs SMOTE polos) SUDAH diverifikasi
lebih baik lewat perbandingan head-to-head sebelumnya (+3-4 poin presisi, diuji train-
fold-only, hasil tervalidasi & reproducible).

KOREKSI (28 Sep 2026): versi skrip sebelumnya mengklaim kombinasi SMOTEENN+scale_pos_
weight ini "terbukti kombinasi terbaik dari 5 metode yang diuji head-to-head (Bagian 9B
notebook referensi)" -- klaim ini TIDAK AKURAT dan sudah dihapus. Section "Bagian 9B"
tsb tidak pernah ada, dan tidak ada kode eksperimen perbandingan 5-metode di manapun
dalam proyek ini (sudah diperiksa langsung). `scale_pos_weight` ditambahkan berdasar
praktik umum LightGBM utk data imbalanced, BUKAN hasil head-to-head yang terverifikasi
di proyek ini. Kalau BAB IV ingin mengklaim "kombinasi terbaik dari N metode", jalankan
dulu perbandingan riilnya (mis. ditambahkan sbg bagian baru di notebook) sebelum sidang --
jangan mengutip eksperimen yang tidak ada kodenya.

========================================================================================
METODOLOGI (diwariskan utuh dari train_lightgbm_multimodal_fusion.py yang tervalidasi):

1. Evaluasi INTER-PATIENT: StratifiedGroupKFold dengan group = ID rekaman (=ID pasien),
   satu pasien HANYA muncul di salah satu sisi train/test. Mencegah model "menghafal"
   baseline HRV pasien tertentu.
2. RobustScaler & SMOTEENN di-fit HANYA pada training fold di setiap iterasi CV --
   TIDAK PERNAH pada seluruh dataset sebelum split (mencegah kebocoran fitur/label).
3. `scale_pos_weight` dihitung SETELAH SMOTEENN pada tiap fold training (identik
   Training_LightGBM.ipynb Bagian 10.1) -- lihat catatan metodologi di atas soal status
   pembuktiannya.
4. Smoothing temporal (majority-vote win=SMOOTH_WINDOW antar-window per rekaman,
   identik Training_LightGBM.ipynb Bagian 10.4) diterapkan SETELAH threshold optimal
   dipilih dari OOF mentah -- dilaporkan sbg metrik "final" terpisah dari OOF mentah.
5. Pencarian hyperparameter dibatasi ukuran kode C m2cgen (<=1800 KB, margin aman dari
   partisi app0 huge_app 3072 KB pada ESP32 4MB flash).
6. 6 metrik resmi (dicek otomatis thd target BAB IV di STEP 5): Akurasi, Sensitivitas,
   Spesifisitas, Presisi, F1-Score, AUC-ROC.
7. Fitur ECG (16, identik train_lightgbm_multimodal_fusion.py): BPM, Mean_RR, SDNN,
   RMSSD, SD1, SD2, SD1/SD2, pNN50 (asli, Task Force ESC/NASPE 1996), rel_RMSSD, CV_RR,
   r_amp_mean/std, qrs_width_mean/std, st_level_mean/std.
8. Fitur PPG tambahan (4): bpm_ppg, mean_pp_ppg, sdnn_ppg, rmssd_ppg -- SEMUA dihitung
   dari interval P-P hasil simulasi PTT, dengan fungsi ekstraksi HRV YANG SAMA (generik,
   domain-agnostic) yang dipakai untuk fitur ECG.
9. (Opsional, STEP 4) Seleksi fitur berbasis feature-importance, memangkas vektor fusi
   ke subset paling berpengaruh sambil MEWAJIBKAN minimal MIN_PPG_FEATURES fitur PPG
   tetap ada -- utk optimasi memori ESP32 tanpa menghilangkan modalitas PPG.

Referensi kunci:
- Ajtay, B.E.; Beres, S.; Hejjel, L. (2023). "The oscillating pulse arrival time as a
  physiological explanation regarding the difference between ECG- and Photoplethysmogram-
  derived heart rate variability parameters." Biomedical Signal Processing and Control,
  79, 104033. -- SUMBER UTAMA utk model jitter PTT/PAT antar-detak di
  simulate_ppg_peak_samples() (rumus PPI(n)=RRI(n)-PAT(n-1)+PAT(n), lebih tepat & lebih
  baru drpd Millan et al. 2020 utk bagian ini -- lihat catatan atribusi di atas).
- Millan, C.A.; Giron, N.A.; Lopez, D.M. (2020). IJERPH 17, 498. -- SUMBER premis kualitatif
  "ECG & PPG hanya berbeda delay PTT (hampir) konstan"; TIDAK disitasi sbg sumber metode
  simulasi PPG (lihat catatan atribusi di atas -- paper ini sendiri tidak mensimulasikan PPG).
- Gil, E.; Orini, M.; Bailon, R.; Vergara, J.M.; Mainardi, L.; Laguna, P. (2010). "Photo-
  plethysmography pulse rate variability as a surrogate measurement of heart rate
  variability during non-stationary conditions." Physiol. Meas. 31, 1271-1290. -- sumber
  yang DIKUTIP Millan et al. (2020) utk klaim korelasi interval ECG-PPG ~1.
- Elhaj, F.A. et al. (2016). Comput. Methods Programs Biomed. (PMC6260536).
- Task Force of ESC/NASPE (1996); Malik et al. (1996) -- standar metrik HRV.
- Batista et al. (2004) -- SMOTEENN vs SMOTE.
CATATAN: model PTT+jitter (PTT_MS/PTT_JITTER_MS di bawah) adalah desain proyek TA ini
sendiri, TIDAK diklaim sbg reproduksi metode dari paper manapun di atas -- jika BAB IV/
metodologi mengutip sumber utk pergeseran+jitter, cari dulu 'jurnal terbaru' sblm sidang
(paper PTT-simulasi/estimasi lain di luar 2 di atas belum diverifikasi keberadaannya).
========================================================================================
"""

import os, sys, time, json, warnings
from datetime import datetime
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")   # skrip batch/headless -- simpan gambar langsung, tidak buka jendela
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import seaborn as sns

warnings.filterwarnings('ignore')
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

import wfdb
import lightgbm as lgb
import m2cgen as m2c
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import RobustScaler
from sklearn.metrics import (confusion_matrix, roc_curve, auc, accuracy_score,
                              recall_score, precision_score, f1_score, balanced_accuracy_score,
                              precision_recall_curve, average_precision_score)
from imblearn.combine import SMOTEENN
import joblib

plt.rcParams.update({
    "font.size": 11, "axes.titlesize": 12, "axes.labelsize": 11,
    "axes.grid": True, "grid.alpha": 0.3,
    "axes.spines.top": False, "axes.spines.right": False,
    "savefig.dpi": 300, "savefig.bbox": "tight",
})
COLOR_N, COLOR_A, COLOR_ECG, COLOR_PPG = "#4C72B0", "#C44E52", "#4C72B0", "#DD8452"

# ════════════════════════════════════════════════════════════════════════
# KONFIGURASI
# ════════════════════════════════════════════════════════════════════════
BASE_DIR   = r"D:\ITERA 2026\TA"
MITBIH_DIR = os.path.join(BASE_DIR, "mit-bih-arrhythmia-database-1.0.0")
OUT_DATA   = os.path.join(BASE_DIR, "output_preprocessing")
OUT_MODEL  = os.path.join(BASE_DIR, "saved_models", "Deployment_Model_Multimodal")
OUT_FIG    = os.path.join(BASE_DIR, "figures_jurnal")

os.makedirs(OUT_MODEL, exist_ok=True)
os.makedirs(OUT_FIG, exist_ok=True)

RANDOM_STATE = 21
np.random.seed(RANDOM_STATE)
PPG_RNG = np.random.default_rng(RANDOM_STATE)   # generator jitter PTT (reproducible)

ALL_RECORDS = [
    '100', '101', '102', '103', '104', '105', '106', '107', '108', '109',
    '111', '112', '113', '114', '115', '116', '117', '118', '119', '121',
    '122', '123', '124', '200', '201', '202', '203', '205', '207', '208',
    '209', '210', '212', '213', '214', '215', '217', '219', '220', '221',
    '222', '223', '228', '230', '231', '232', '233', '234'
]

# Standar Label AAMI EC57 (identik train_lightgbm_multimodal_fusion.py)
NORMAL_SYM     = {'N', 'L', 'R', 'e', 'j'}
ARRHYTHMIA_SYM = {'A', 'a', 'J', 'S', 'V', 'F', 'E', '/', 'f', 'Q', '!', '[', ']'}
VALID_SYM      = NORMAL_SYM | ARRHYTHMIA_SYM

FS         = 360           # Hz, sampling rate MIT-BIH
WIN_SAMP   = FS * 10        # window 10 detik
STEP_SAMP  = WIN_SAMP // 2  # overlap 50%
MIN_BEATS  = 5
ARRHYT_THR = 0.15
RR_MIN_MS, RR_MAX_MS = 200.0, 2000.0

QRS_HALF_WIN_MS = 110
QRS_HALF_WIN_SAMP = int(QRS_HALF_WIN_MS * FS / 1000.0)
ST_OFFSET_MS = 80
ST_OFFSET_SAMP = int(ST_OFFSET_MS * FS / 1000.0)

# --- Model PTT (simulasi PPG dari ECG) -- lihat docstring modul untuk justifikasi ---
PTT_MS = 190.0          # delay rata-rata PTT (ms); literatur umum ~150-250ms
PTT_JITTER_MS = 10.0     # SD variasi PTT antar-denyut (0.0 = delay benar-benar konstan)

MAX_C_SIZE_KB = 1800.0   # margin aman ESP32 huge_app (app0 = 3072 KB)

USE_SCALE_POS_WEIGHT = True   # SMOTEENN + scale_pos_weight (lihat catatan metodologi di atas)
SMOOTH_WINDOW = 11             # majority-vote window (identik Training_LightGBM.ipynb Bagian 10.4)

# --- Seleksi fitur opsional (STEP 4) -- WAJIB menyisakan modalitas PPG ---
RUN_FEATURE_SELECTION = True   # set False utk skip STEP 4 & langsung deploy 20 fitur penuh
MIN_PPG_FEATURES = 2           # minimal fitur _ppg yg WAJIB tetap ada di subset manapun
FEATURE_SELECTION_KS = [8, 10, 12, 14, 16, 18, 20]  # ukuran subset yg diuji (20 = penuh)
SELECTION_TOLERANCE_POIN = 1.0  # subset dianggap "setara" model penuh jika BalAcc selisih < ini

OFFICIAL_TARGETS = [
    # (nama, key metrik, ambang batas Tabel Batas Toleransi Performa draf TA)
    ("Akurasi",       'accuracy',     0.85),
    ("Sensitivitas",  'sensitivity',  0.85),
    ("Spesifisitas",  'specificity',  0.80),
    ("Presisi",       'precision',    0.80),
    ("F1-Score",      'f1',           0.82),
]
OFFICIAL_AUC_TARGET = 0.85


# ════════════════════════════════════════════════════════════════════════
# EKSTRAKSI FITUR -- ECG + SIMULASI PPG
# ════════════════════════════════════════════════════════════════════════

def extract_hrv_from_intervals(iv_ms):
    """4 fitur HRV dasar (BPM, Mean, SDNN, RMSSD) dari sebuah array interval waktu (ms).
    Generik/domain-agnostic: dipakai untuk interval R-R ECG MAUPUN interval P-P PPG
    (justifikasi: keduanya sama-sama mengukur timing detak jantung, Millan et al. 2020)."""
    iv = np.array(iv_ms, dtype=np.float64)
    if len(iv) < 2:
        return None
    mean_iv = float(np.mean(iv))
    bpm = 60000.0 / mean_iv if mean_iv > 0 else 0.0
    sdnn = float(np.std(iv, ddof=1))
    diff = np.diff(iv)
    rmssd = float(np.sqrt(np.mean(diff ** 2))) if len(diff) > 0 else 0.0
    return bpm, mean_iv, sdnn, rmssd


def extract_features_from_rr(rr_ms):
    """4 fitur HRV dasar + pNN50 ASLI dari interval R-R ECG (dipertahankan identik
    train_lightgbm_multimodal_fusion.py agar hasil ECG-only tetap 100% reproduksi
    baseline yang sudah tervalidasi)."""
    base = extract_hrv_from_intervals(rr_ms)
    if base is None:
        return None
    bpm, mean_rr, sdnn, rmssd = base
    diff = np.diff(np.array(rr_ms, dtype=np.float64))
    pnn50 = float(np.mean(np.abs(diff) > 50.0)) * 100 if len(diff) > 0 else 0.0
    return bpm, mean_rr, sdnn, rmssd, pnn50


def beat_morphology(sig, r_idx):
    """Amplitudo puncak-R, lebar QRS (ms), level ST (~80ms pasca R-peak) di sekitar
    sample r_idx. Identik train_lightgbm_multimodal_fusion.py."""
    lo, hi = r_idx - QRS_HALF_WIN_SAMP, r_idx + QRS_HALF_WIN_SAMP
    if lo < 0 or hi + ST_OFFSET_SAMP >= len(sig):
        return None
    window = sig[lo:hi + 1]
    baseline = (np.mean(window[:5]) + np.mean(window[-5:])) / 2.0
    dev = np.abs(window - baseline)
    center = QRS_HALF_WIN_SAMP
    search_lo, search_hi = max(0, center - 5), min(len(dev), center + 6)
    peak_local = search_lo + int(np.argmax(dev[search_lo:search_hi]))
    peak_amp = float(dev[peak_local])
    if peak_amp < 1e-6:
        return None
    thr = 0.3 * peak_amp
    above = dev > thr
    left = right = peak_local
    while left > 0 and above[left - 1]:
        left -= 1
    while right < len(above) - 1 and above[right + 1]:
        right += 1
    width_ms = (right - left) * (1000.0 / FS)
    st_level = float(sig[r_idx + ST_OFFSET_SAMP] - baseline)
    return peak_amp, width_ms, st_level


def simulate_ppg_peak_samples(beat_samps, ptt_ms=PTT_MS, ptt_jitter_ms=PTT_JITTER_MS):
    """Simulasikan lokasi puncak sistolik PPG dari lokasi R-peak ECG dgn model constant-
    delay (PTT) + jitter Gaussian antar-denyut.

    Premis KUALITATIF (ECG & PPG hanya berbeda delay PTT yang hampir konstan) dikutip dari
    Millan et al. (2020) Bagian 2.2 -- TAPI paper itu sendiri TIDAK mensimulasikan PPG
    (mereka memakai interval R-R ECG apa adanya sbg proxy PPG, tanpa transformasi/jitter
    apa pun; lihat catatan atribusi di docstring modul).

    Komponen JITTER (variasi PTT antar-detak) di fungsi ini disitasi dari Ajtay, B.E.;
    Beres, S.; Hejjel, L. (2023), Biomedical Signal Processing and Control, 79, 104033 --
    paper ini memberi rumus PPI(n) = RRI(n) - PAT(n-1) + PAT(n) yang SECARA ALJABAR identik
    dgn operasi di bawah (geser tiap R-peak sejauh PAT/PTT lalu hitung ulang interval), dan
    membuktikan variasi PAT ini nyata secara fisiologis (terkait respirasi). Paper tsb TIDAK
    memberi angka SD PAT dalam ms, jadi ptt_jitter_ms=10.0 tetap "nilai umum literatur",
    bukan angka yang diambil langsung dari Ajtay et al. Pergeseran+jitter di fungsi ini
    scr keseluruhan adalah EKSTENSI milik proyek TA ini, bukan reproduksi metode Millan et
    al. (2020). Beroperasi di level POSISI SAMPEL (bukan level interval yang sudah
    dihitung), berbeda dari implementasi lama yang ditemukan di __pycache__."""
    n = len(beat_samps)
    ptt_samp_mean = (ptt_ms / 1000.0) * FS
    ptt_samp_jitter = (ptt_jitter_ms / 1000.0) * FS
    jitter = PPG_RNG.normal(0.0, ptt_samp_jitter, size=n) if ptt_samp_jitter > 0 else np.zeros(n)
    ppg_peaks = np.asarray(beat_samps, dtype=np.float64) + ptt_samp_mean + jitter
    return ppg_peaks


def process_record_multimodal(record_id):
    """Ekstraksi PER-WINDOW dalam SATU pass: 16 fitur ECG (HRV + morfologi QRS/ST) +
    4 fitur PPG simulasi (dari R-peak yang SAMA, digeser model PTT). Satu fungsi,
    satu pembacaan sinyal per rekaman -- tidak ada duplikasi pemrosesan."""
    rec_path = os.path.join(MITBIH_DIR, record_id)
    try:
        record = wfdb.rdrecord(rec_path)
        ann = wfdb.rdann(rec_path, 'atr')
    except Exception as e:
        print(f"  [SKIP] {record_id}: {e}")
        return []

    sig = record.p_signal[:, 0]
    total_samples = record.sig_len
    ann_samples = np.array(ann.sample)
    ann_symbols = np.array(ann.symbol)

    beat_mask = np.array([s in VALID_SYM for s in ann_symbols])
    ann_samples = ann_samples[beat_mask]
    ann_symbols = ann_symbols[beat_mask]

    segments = []
    for start in range(0, total_samples - WIN_SAMP + 1, STEP_SAMP):
        end = start + WIN_SAMP
        mask = (ann_samples >= start) & (ann_samples < end)
        beat_samps = ann_samples[mask]
        beat_syms = ann_symbols[mask]

        if len(beat_samps) < MIN_BEATS:
            continue

        # ---- Fitur ECG (16, identik train_lightgbm_multimodal_fusion.py) ----
        rr_ecg = np.diff(beat_samps) * (1000.0 / FS)
        valid_rr_ecg = rr_ecg[(rr_ecg >= RR_MIN_MS) & (rr_ecg <= RR_MAX_MS)]
        if len(valid_rr_ecg) < MIN_BEATS - 1:
            continue

        feats_ecg = extract_features_from_rr(valid_rr_ecg)
        if feats_ecg is None:
            continue
        bpm_e, mean_rr_e, sdnn_e, rmssd_e, pnn50_e = feats_ecg
        if not (20 <= bpm_e <= 300 and 200 <= mean_rr_e <= 3000):
            continue

        amps, widths, sts = [], [], []
        for r_samp in beat_samps:
            morph = beat_morphology(sig, int(r_samp))
            if morph is not None:
                amps.append(morph[0]); widths.append(morph[1]); sts.append(morph[2])
        if len(amps) < MIN_BEATS - 1:
            continue
        amps, widths, sts = np.array(amps), np.array(widths), np.array(sts)

        # ---- Fitur PPG simulasi (4, model PTT) -- pakai beat_samps YANG SAMA ----
        ppg_peaks = simulate_ppg_peak_samples(beat_samps)
        rr_ppg = np.diff(ppg_peaks) * (1000.0 / FS)
        valid_rr_ppg = rr_ppg[(rr_ppg >= RR_MIN_MS) & (rr_ppg <= RR_MAX_MS)]
        if len(valid_rr_ppg) < MIN_BEATS - 1:
            continue
        feats_ppg = extract_hrv_from_intervals(valid_rr_ppg)
        if feats_ppg is None:
            continue
        bpm_p, mean_pp_p, sdnn_p, rmssd_p = feats_ppg

        # ---- Label (AAMI, identik skrip tervalidasi) ----
        total_beats = len(beat_syms)
        arrhyt_beats = sum(1 for s in beat_syms if s in ARRHYTHMIA_SYM)
        arrhyt_ratio = arrhyt_beats / total_beats if total_beats > 0 else 0.0
        dangerous = any(s in {'!', '[', ']'} for s in beat_syms)
        label = 1 if (arrhyt_ratio >= ARRHYT_THR or dangerous) else 0

        segments.append({
            'bpm': round(bpm_e, 4), 'mean_rr': round(mean_rr_e, 4),
            'sdnn': round(sdnn_e, 4), 'rmssd': round(rmssd_e, 4), 'pnn50': round(pnn50_e, 4),
            'r_amp_mean': round(float(np.mean(amps)), 6), 'r_amp_std': round(float(np.std(amps)), 6),
            'qrs_width_mean': round(float(np.mean(widths)), 4), 'qrs_width_std': round(float(np.std(widths)), 4),
            'st_level_mean': round(float(np.mean(sts)), 6), 'st_level_std': round(float(np.std(sts)), 6),
            'bpm_ppg': round(bpm_p, 4), 'mean_pp_ppg': round(mean_pp_p, 4),
            'sdnn_ppg': round(sdnn_p, 4), 'rmssd_ppg': round(rmssd_p, 4),
            'record': int(record_id), 'label': int(label),
        })

    return segments


# ════════════════════════════════════════════════════════════════════════
# STEP 1: Ekstraksi / Muat Cache
# ════════════════════════════════════════════════════════════════════════
print("=" * 78)
print("  STEP 1: Ekstraksi Fitur ECG (16) + Simulasi PPG (4) dari MIT-BIH")
print(f"  Model PTT: {PTT_MS:.0f}ms +/- {PTT_JITTER_MS:.0f}ms jitter (lihat docstring modul)")
print("=" * 78)

CSV_CACHE = os.path.join(OUT_DATA, "ecg_ppg_multimodal_v1_features.csv")
if os.path.exists(CSV_CACHE):
    df_raw = pd.read_csv(CSV_CACHE)
    print(f"[OK] Memuat cache dataset ter-ekstraksi: {CSV_CACHE} ({len(df_raw):,} baris)")
else:
    print("Mengekstraksi fitur dari 48 rekaman MIT-BIH Database...")
    t0 = time.time()
    all_segs = []
    for i, rec in enumerate(ALL_RECORDS):
        segs = process_record_multimodal(rec)
        all_segs.extend(segs)
        n_arr = sum(1 for s in segs if s['label'] == 1)
        print(f"  [{i+1:2d}/48] Record {rec}: {len(segs):4d} segmen | Normal={len(segs)-n_arr}, Aritmia={n_arr}")
    df_raw = pd.DataFrame(all_segs)
    df_raw.to_csv(CSV_CACHE, index=False)
    print(f"\nEkstraksi selesai dalam {time.time()-t0:.1f} detik. Total: {len(df_raw):,} segmen.")


# ════════════════════════════════════════════════════════════════════════
# STEP 1.1: Outlier Removal + Fitur Turunan
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 78)
print("  STEP 1.1: Pembersihan Outlier (Quantile 0.5%-99.5%) & Fitur Turunan")
print("=" * 78)

n_before = len(df_raw)
OUTLIER_COLS = ['bpm', 'mean_rr', 'sdnn', 'rmssd', 'r_amp_mean', 'qrs_width_mean',
                'st_level_mean', 'bpm_ppg', 'sdnn_ppg']
df_clean = df_raw.copy()
for col in OUTLIER_COLS:
    lo, hi = df_clean[col].quantile(0.005), df_clean[col].quantile(0.995)
    df_clean = df_clean[df_clean[col].between(lo, hi)]
df_clean = df_clean.reset_index(drop=True)
print(f"[OK] Outlier removal: {n_before:,} -> {len(df_clean):,} segmen "
      f"(dibuang {n_before - len(df_clean):,} = {(n_before-len(df_clean))/n_before*100:.2f}%)")

# Fitur turunan arithmetic (identik train_lightgbm_multimodal_fusion.py -- HANYA dari
# kolom ECG, sesuai temuan forensik bahwa versi lama JUGA tidak menurunkan fitur non-
# linear dari kolom PPG; dipertahankan agar definisi fitur ECG tetap byte-reproducible
# dgn baseline train_lightgbm_multimodal_fusion.py)
df_clean['sd1'] = df_clean['rmssd'] / np.sqrt(2)
sd2_sq = 2 * df_clean['sdnn'] ** 2 - 0.5 * df_clean['rmssd'] ** 2
df_clean['sd2'] = np.sqrt(sd2_sq.clip(lower=0.01))
df_clean['sd1_sd2'] = df_clean['sd1'] / (df_clean['sd2'] + 1e-6)
df_clean['rel_rmssd'] = df_clean['rmssd'] / (df_clean['sdnn'] + 1e-6)
df_clean['cv_rr'] = df_clean['sdnn'] / (df_clean['mean_rr'] + 1e-6)

FEATURE_COLS_ECG = [
    'bpm', 'mean_rr', 'sdnn', 'rmssd',
    'sd1', 'sd2', 'sd1_sd2', 'pnn50', 'rel_rmssd', 'cv_rr',
    'r_amp_mean', 'r_amp_std', 'qrs_width_mean', 'qrs_width_std',
    'st_level_mean', 'st_level_std',
]  # 16 fitur dasar ECG -- identik train_lightgbm_multimodal_fusion.py
FEATURE_COLS_MULTI = FEATURE_COLS_ECG + ['bpm_ppg', 'mean_pp_ppg', 'sdnn_ppg', 'rmssd_ppg']  # 20 fitur (model final)

y = df_clean['label'].values
groups = df_clean['record'].values
X_multi = df_clean[FEATURE_COLS_MULTI].values
print(f"N = {len(y):,} segmen dari {len(np.unique(groups))} pasien unik (harus 48)")
print(f"Model final (ECG+PPG): {len(FEATURE_COLS_MULTI)} fitur")


# ════════════════════════════════════════════════════════════════════════
# FUNGSI CV & PENCARIAN HYPERPARAMETER
# ════════════════════════════════════════════════════════════════════════

def run_cv_oof(X, y, groups, lgbm_params, smote_ratio, seed=RANDOM_STATE, n_splits=5,
               use_scale_pos_weight=USE_SCALE_POS_WEIGHT):
    """5-Fold CV INTER-PATIENT bebas leakage: scaler & SMOTEENN HANYA di training fold,
    split berbasis grup pasien. Identik train_lightgbm_multimodal_fusion.py. Jika
    use_scale_pos_weight=True, scale_pos_weight dihitung SETELAH SMOTEENN tiap fold dan
    disuntikkan ke LightGBM -- identik Training_LightGBM.ipynb Bagian 10.1."""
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

        params_fold = dict(lgbm_params)
        if use_scale_pos_weight:
            n_neg = int(np.sum(y_tr_res == 0))
            n_pos = int(np.sum(y_tr_res == 1))
            params_fold['scale_pos_weight'] = n_neg / n_pos if n_pos > 0 else 1.0

        fold_model = lgb.LGBMClassifier(**params_fold)
        fold_model.fit(X_tr_res, y_tr_res)

        preds_proba = fold_model.predict_proba(X_te_scaled)[:, 1]
        oof[test_idx] = preds_proba

        fpr_f, tpr_f, _ = roc_curve(y_te, preds_proba)
        fold_aucs.append(auc(fpr_f, tpr_f))
    return oof, np.mean(fold_aucs), np.std(fold_aucs)


def metrics_from_binary_preds(y_true, y_pred):
    """Hitung 6 metrik resmi dari prediksi biner yang SUDAH ditentukan (dipakai baik utk
    OOF mentah maupun setelah smoothing temporal)."""
    acc = accuracy_score(y_true, y_pred)
    sens = recall_score(y_true, y_pred)
    prec = precision_score(y_true, y_pred, zero_division=0)
    f1 = f1_score(y_true, y_pred, zero_division=0)
    bal = balanced_accuracy_score(y_true, y_pred)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred).ravel()
    spec = tn / (tn + fp) if (tn + fp) > 0 else 0.0
    return {'accuracy': acc, 'sensitivity': sens, 'specificity': spec,
            'precision': prec, 'f1': f1, 'balanced_accuracy': bal,
            'tn': tn, 'fp': fp, 'fn': fn, 'tp': tp}


def best_threshold_metrics(y_true, oof_preds):
    best_f1, thr_f1 = 0.0, 0.50
    for thr_c in np.arange(0.20, 0.80, 0.005):
        yp_c = (oof_preds >= thr_c).astype(int)
        f = f1_score(y_true, yp_c, zero_division=0)
        if f > best_f1:
            best_f1, thr_f1 = f, float(thr_c)
    y_pred = (oof_preds >= thr_f1).astype(int)
    m = metrics_from_binary_preds(y_true, y_pred)
    m['threshold'] = thr_f1
    m['f1'] = best_f1
    return m


def smooth_majority_by_record(record_ids, raw_pred, win=SMOOTH_WINDOW):
    """Smoothing temporal via majority-vote dlm window ganjil, PER REKAMAN, identik
    Training_LightGBM.ipynb Bagian 10.4 (smooth_majority). Window overlap 50% antar-segmen
    berarti window berurutan berbagi separuh detak jantung -- voting mayoritas menekan
    false-positive terisolasi tanpa mengorbankan sensitivitas keseluruhan. Firmware ESP32
    mengimplementasikan ini sbg ring buffer kecil (~SMOOTH_WINDOW byte RAM)."""
    record_ids = np.asarray(record_ids)
    raw_pred = np.asarray(raw_pred)
    smoothed = np.zeros(len(raw_pred), dtype=int)
    half = win // 2
    for rec in np.unique(record_ids):
        idx = np.where(record_ids == rec)[0]
        raw = raw_pred[idx]
        n = len(raw)
        for i in range(n):
            lo, hi = max(0, i - half), min(n, i + half + 1)
            nb = raw[lo:hi]
            smoothed[idx[i]] = 1 if np.sum(nb) > len(nb) / 2 else 0
    return smoothed


# Ruang pencarian hyperparameter (identik train_lightgbm_multimodal_fusion.py, supaya
# hasil skrip ini tetap sebanding dgn baseline ECG-only tervalidasi).
BASE_PARAMS = {'objective': 'binary', 'metric': 'binary_logloss', 'verbosity': -1,
               'boosting_type': 'gbdt', 'random_state': RANDOM_STATE}

CANDIDATES = [
    # (label, n_estimators, num_leaves, max_depth, learning_rate,
    #  min_child_samples, reg_alpha, reg_lambda, feature_fraction, bagging_fraction, smote_ratio)
    ("Reg-D (depth2,leaves4,auto)",   50,  4, 2, 0.08, 30, 2.0, 3.0, 0.80, 0.80, 1.0),
    ("Reg-D-b (smote.65)",            50,  4, 2, 0.08, 30, 2.0, 3.0, 0.80, 0.80, 0.65),
    ("Reg-D-c (smote.8)",             50,  4, 2, 0.08, 30, 2.0, 3.0, 0.80, 0.80, 0.80),
    ("Deep2-A (n100,auto)",          100,  4, 2, 0.06, 30, 2.0, 3.0, 0.80, 0.80, 1.0),
    ("Reg-A (depth3,leaves8,auto)",   60,  8, 3, 0.05, 40, 3.0, 4.0, 0.70, 0.70, 1.0),
    ("Reg-B (depth3,leaves10,auto)",  80, 10, 3, 0.05, 35, 2.5, 3.5, 0.75, 0.75, 1.0),
    ("Grid-B (leaves20,n100,auto)",  100, 20, 4, 0.075, 18, 0.8, 1.5, 0.90, 0.85, 1.0),
    ("Baseline (v9,auto)",            95, 16, 4, 0.075, 22, 1.0, 1.8, 0.85, 0.85, 1.0),
]


def search_best_model(model_tag, X, y, groups, feature_cols):
    """Jalankan seluruh CANDIDATES, ukur AUC/metrik OOF + ukuran kode C m2cgen untuk
    tiap kandidat, lalu pilih yang terbaik (balanced_accuracy OOF, wajib muat di bawah
    MAX_C_SIZE_KB, wajib sensitivitas >=75%). Fungsi ini generik (bisa dipanggil utk
    feature set apa pun) -- dipakai di sini utk model final ECG+PPG."""
    print(f"\n--- Pencarian Hyperparameter: {model_tag} ({len(feature_cols)} fitur) ---")
    results = []
    for label, n_est, n_leaves, depth, lr, min_child, ra, rl, ff, bf, smote_r in CANDIDATES:
        params = dict(BASE_PARAMS)
        params.update({'n_estimators': n_est, 'num_leaves': n_leaves, 'max_depth': depth,
                       'learning_rate': lr, 'min_child_samples': min_child,
                       'reg_alpha': ra, 'reg_lambda': rl,
                       'feature_fraction': ff, 'bagging_fraction': bf, 'bagging_freq': 1})
        t0 = time.time()
        oof, mean_auc, std_auc = run_cv_oof(X, y, groups, params, smote_r)
        m = best_threshold_metrics(y, oof)

        scaler_probe = RobustScaler()
        X_probe = scaler_probe.fit_transform(X)
        sm_probe = SMOTEENN(sampling_strategy=smote_r, random_state=RANDOM_STATE)
        X_res_probe, y_res_probe = sm_probe.fit_resample(X_probe, y)
        params_probe = dict(params)
        if USE_SCALE_POS_WEIGHT:
            n_neg_p, n_pos_p = int(np.sum(y_res_probe == 0)), int(np.sum(y_res_probe == 1))
            params_probe['scale_pos_weight'] = n_neg_p / n_pos_p if n_pos_p > 0 else 1.0
        model_probe = lgb.LGBMClassifier(**params_probe)
        model_probe.fit(X_res_probe, y_res_probe)
        c_code_probe = m2c.export_to_c(model_probe)
        c_size_kb_probe = len(c_code_probe.encode('utf-8')) / 1024.0

        train_prob_probe = model_probe.predict_proba(X_probe)[:, 1]
        train_pred_probe = (train_prob_probe >= m['threshold']).astype(int)
        gap_probe = balanced_accuracy_score(y, train_pred_probe) - m['balanced_accuracy']

        dt = time.time() - t0
        results.append({'label': label, 'params': params, 'smote_ratio': smote_r,
                        'oof': oof, 'mean_auc': mean_auc, 'std_auc': std_auc,
                        'c_size_kb': c_size_kb_probe, 'gap': gap_probe, **m})
        fits = "OK" if c_size_kb_probe <= MAX_C_SIZE_KB else "TERLALU BESAR"
        print(f"  {label:<26s} | C={c_size_kb_probe:6.1f}KB[{fits:13s}] | AUC={mean_auc:.4f}+-{std_auc:.4f} | "
              f"Acc={m['accuracy']*100:5.2f}% | Sens={m['sensitivity']*100:5.2f}% | "
              f"Prec={m['precision']*100:5.2f}% | F1={m['f1']*100:5.2f}% | {dt:.1f}s")

    size_ok = [r for r in results if r['c_size_kb'] <= MAX_C_SIZE_KB] or \
              sorted(results, key=lambda r: r['c_size_kb'])[:1]
    eligible = [r for r in size_ok if r['sensitivity'] >= 0.75] or size_ok
    best = max(eligible, key=lambda r: r['balanced_accuracy'])
    print(f"  >> Terpilih: {best['label']} (BalAcc OOF={best['balanced_accuracy']*100:.2f}%, "
          f"C-size={best['c_size_kb']:.1f}KB)")
    return best, feature_cols


def add_smoothed_metrics(best, record_ids, y_true, win=SMOOTH_WINDOW):
    """Terapkan smoothing temporal (majority-vote per rekaman) pada prediksi biner hasil
    threshold optimal `best`, lalu hitung metrik 'final' -- identik Training_LightGBM.ipynb
    Bagian 10-11 (angka yang dilaporkan sbg hasil resmi notebook SETELAH smoothing).
    Disimpan sbg best['smoothed'] tanpa mengubah threshold/kandidat yg sudah terpilih
    (pemilihan kandidat & threshold tetap berbasis OOF mentah, spt notebook)."""
    y_pred_raw = (best['oof'] >= best['threshold']).astype(int)
    y_pred_smooth = smooth_majority_by_record(record_ids, y_pred_raw, win=win)
    best['smoothed'] = metrics_from_binary_preds(y_true, y_pred_smooth)
    return best


# ════════════════════════════════════════════════════════════════════════
# STEP 2: Pencarian Hyperparameter & Pelatihan Model Final (ECG+PPG, 20 Fitur)
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 78)
print("  STEP 2: MODEL FINAL -- ECG+PPG MULTIMODAL (20 Fitur, +4 fitur simulasi PTT)")
print("=" * 78)
best_multi, cols_multi = search_best_model("Model Final (ECG+PPG)", X_multi, y, groups, FEATURE_COLS_MULTI)
best_multi = add_smoothed_metrics(best_multi, groups, y)
print(f"  >> Setelah smoothing temporal (win={SMOOTH_WINDOW}): "
      f"Acc={best_multi['smoothed']['accuracy']*100:.2f}% | "
      f"Sens={best_multi['smoothed']['sensitivity']*100:.2f}% | "
      f"BalAcc={best_multi['smoothed']['balanced_accuracy']*100:.2f}%")


# ════════════════════════════════════════════════════════════════════════
# STEP 3: Feature Importance -- Kontribusi Fitur PPG pada Model Final
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 78)
print("  STEP 3: Kontribusi Fitur PPG pada Model Final (Feature Importance)")
print("=" * 78)
scaler_fi = RobustScaler()
X_multi_scaled = scaler_fi.fit_transform(X_multi)
sm_fi = SMOTEENN(sampling_strategy=best_multi['smote_ratio'], random_state=RANDOM_STATE)
X_multi_res, y_multi_res = sm_fi.fit_resample(X_multi_scaled, y)
model_fi = lgb.LGBMClassifier(**best_multi['params'])
model_fi.fit(X_multi_res, y_multi_res)
importances_multi = model_fi.feature_importances_
imp_df = pd.DataFrame({'fitur': FEATURE_COLS_MULTI, 'importance': importances_multi})
imp_df = imp_df.sort_values('importance', ascending=False).reset_index(drop=True)
total_imp = imp_df['importance'].sum()
ppg_imp_share = imp_df[imp_df['fitur'].str.endswith('_ppg')]['importance'].sum() / total_imp * 100
print(imp_df.to_string(index=False))
print(f"\n[INFO] Total kontribusi 4 fitur PPG terhadap total feature importance: {ppg_imp_share:.2f}%")
print(f"       (4/{len(FEATURE_COLS_MULTI)} = {4/len(FEATURE_COLS_MULTI)*100:.1f}% dari jumlah fitur -- "
      f"bandingkan dengan {ppg_imp_share:.2f}% di atas untuk menilai apakah PPG 'ditarik masuk' "
      f"lebih dari porsi wajarnya, atau malah diabaikan model.)")


# ════════════════════════════════════════════════════════════════════════
# STEP 4 (OPSIONAL): Seleksi Fitur -- pangkas vektor fusi, WAJIB sisakan PPG
# ════════════════════════════════════════════════════════════════════════
def build_feature_subset(imp_df_sorted, k, all_cols, min_ppg=MIN_PPG_FEATURES):
    """Ambil top-k fitur berdasar importance, lalu PAKSA minimal `min_ppg` fitur ber-
    akhiran _ppg ikut serta (menggantikan fitur ECG paling tidak penting jika perlu) --
    supaya subset manapun tetap memenuhi arsitektur early fusion ECG+PPG wajib."""
    ranked = imp_df_sorted['fitur'].tolist()
    subset = ranked[:k]
    ppg_in_subset = [f for f in subset if f.endswith('_ppg')]
    ppg_ranked_all = [f for f in ranked if f.endswith('_ppg')]
    missing_ppg = [f for f in ppg_ranked_all if f not in subset][:max(0, min_ppg - len(ppg_in_subset))]
    if missing_ppg:
        non_ppg_in_subset_by_rank_asc = [f for f in reversed(subset) if not f.endswith('_ppg')]
        for f_missing in missing_ppg:
            if non_ppg_in_subset_by_rank_asc:
                drop = non_ppg_in_subset_by_rank_asc.pop(0)
                subset[subset.index(drop)] = f_missing
    # urutkan subset sesuai urutan asli FEATURE_COLS_MULTI supaya konsisten dgn scaler/model
    subset = [c for c in all_cols if c in subset]
    return subset


selected_multi = best_multi
cols_selected = FEATURE_COLS_MULTI
if RUN_FEATURE_SELECTION:
    print("\n" + "=" * 78)
    print("  STEP 4: Seleksi Fitur (opsional) -- pangkas vektor fusi ECG+PPG")
    print(f"  (WAJIB minimal {MIN_PPG_FEATURES} fitur PPG di subset manapun -- early fusion)")
    print("=" * 78)
    sel_results = []
    for k in sorted(set(FEATURE_SELECTION_KS)):
        if k >= len(FEATURE_COLS_MULTI):
            subset_cols = list(FEATURE_COLS_MULTI)
            k_actual = len(subset_cols)
        else:
            subset_cols = build_feature_subset(imp_df, k, FEATURE_COLS_MULTI)
            k_actual = len(subset_cols)
        n_ppg_sel = sum(1 for c in subset_cols if c.endswith('_ppg'))
        X_k = df_clean[subset_cols].values
        oof_k, mean_auc_k, std_auc_k = run_cv_oof(X_k, y, groups, best_multi['params'], best_multi['smote_ratio'])
        m_k = best_threshold_metrics(y, oof_k)

        scaler_k = RobustScaler()
        X_k_scaled = scaler_k.fit_transform(X_k)
        sm_k = SMOTEENN(sampling_strategy=best_multi['smote_ratio'], random_state=RANDOM_STATE)
        X_k_res, y_k_res = sm_k.fit_resample(X_k_scaled, y)
        params_k = dict(best_multi['params'])
        if USE_SCALE_POS_WEIGHT:
            n_neg_k, n_pos_k = int(np.sum(y_k_res == 0)), int(np.sum(y_k_res == 1))
            params_k['scale_pos_weight'] = n_neg_k / n_pos_k if n_pos_k > 0 else 1.0
        model_k = lgb.LGBMClassifier(**params_k)
        model_k.fit(X_k_res, y_k_res)
        c_size_k = len(m2c.export_to_c(model_k).encode('utf-8')) / 1024.0

        sel_results.append({'k': k_actual, 'cols': subset_cols, 'n_ppg': n_ppg_sel,
                             'oof': oof_k, 'mean_auc': mean_auc_k, 'c_size_kb': c_size_k,
                             'smote_ratio': best_multi['smote_ratio'], 'params': best_multi['params'], **m_k})
        print(f"  K={k_actual:2d} fitur (PPG={n_ppg_sel}) | C={c_size_k:6.1f}KB | AUC={mean_auc_k:.4f} | "
              f"Acc={m_k['accuracy']*100:5.2f}% | Sens={m_k['sensitivity']*100:5.2f}% | "
              f"BalAcc={m_k['balanced_accuracy']*100:5.2f}%")

    full_balacc = best_multi['balanced_accuracy']
    setara = [r for r in sel_results
              if r['sensitivity'] >= 0.75
              and (full_balacc - r['balanced_accuracy']) * 100 <= SELECTION_TOLERANCE_POIN]
    if setara:
        selected = min(setara, key=lambda r: r['k'])  # subset TERKECIL yg masih setara
    else:
        selected = max(sel_results, key=lambda r: r['balanced_accuracy'])
    cols_selected = selected['cols']
    selected_multi = dict(selected)
    selected_multi = add_smoothed_metrics(selected_multi, groups, y)
    print(f"\n  >> Subset terpilih utk deployment: K={selected['k']} fitur "
          f"({selected['n_ppg']} PPG) -- BalAcc OOF={selected['balanced_accuracy']*100:.2f}% "
          f"(vs {full_balacc*100:.2f}% model 20-fitur penuh, toleransi {SELECTION_TOLERANCE_POIN} poin), "
          f"C-size={selected['c_size_kb']:.1f}KB (vs {best_multi['c_size_kb']:.1f}KB penuh)")
    print(f"     Fitur terpilih: {cols_selected}")


# ════════════════════════════════════════════════════════════════════════
# STEP 5: RINGKASAN METRIK MODEL FINAL vs TARGET RESMI TA (BAB IV)
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 78)
print("  STEP 5: RINGKASAN METRIK MODEL FINAL vs TARGET RESMI TA")
print("=" * 78)

winner = selected_multi                       # hasil STEP 4 jika RUN_FEATURE_SELECTION, else best_multi penuh
cols_final = cols_selected                     # 20 fitur penuh, atau subset hasil seleksi (min. MIN_PPG_FEATURES PPG)
n_ppg_final = sum(1 for c in cols_final if c.endswith('_ppg'))
tag_final = (f"ECG+PPG Multimodal (seleksi fitur, {len(cols_final)} fitur)"
             if cols_final != FEATURE_COLS_MULTI else "ECG+PPG Multimodal (20 fitur penuh)")
print(f"Model yang di-deploy: {tag_final} -- {n_ppg_final} PPG, {len(cols_final)-n_ppg_final} ECG")

print(f"\n{'Metrik':<15} | {'OOF (raw)':>10} | {'+Smoothing':>11} | {'Target':>7} | {'Status':>6}")
print("-" * 62)
n_pass = 0
for name, key, target in OFFICIAL_TARGETS:
    raw_val = winner[key]
    sm_val = winner['smoothed'][key]
    passed = sm_val >= target
    n_pass += int(passed)
    status = "LOLOS" if passed else "GAGAL"
    print(f"{name:<15} | {raw_val*100:9.2f}% | {sm_val*100:10.2f}% | {target*100:6.0f}% | {status:>6}")
auc_pass = winner['mean_auc'] >= OFFICIAL_AUC_TARGET
n_pass += int(auc_pass)
print(f"{'AUC-ROC':<15} | {winner['mean_auc']:10.4f} | {'--':>11} | {OFFICIAL_AUC_TARGET:6.2f} | "
      f"{'LOLOS' if auc_pass else 'GAGAL':>6}")
print("-" * 62)
print(f"\n>>> {n_pass}/6 target resmi TA terpenuhi (5 metrik dinilai dari OOF+Smoothing, AUC dari OOF).")
print("\n[INFO] Perbandingan kuantitatif thd Model A (ECG-only) TIDAK dijalankan di skrip ini --")
print("       lihat Training_LightGBM.ipynb (Bagian 15) untuk tabel & grafik perbandingan lengkap.")


# ════════════════════════════════════════════════════════════════════════
# STEP 6: Export Model ke C (m2cgen) untuk ESP32
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 78)
print("  STEP 6: Export Model ECG+PPG Multimodal ke C (m2cgen) untuk ESP32")
print("=" * 78)

X_final = df_clean[cols_final].values
scaler_final = RobustScaler()
X_final_scaled = scaler_final.fit_transform(X_final)
sm_final = SMOTEENN(sampling_strategy=winner['smote_ratio'], random_state=RANDOM_STATE)
X_final_res, y_final_res = sm_final.fit_resample(X_final_scaled, y)
params_final = dict(winner['params'])
if USE_SCALE_POS_WEIGHT:
    n_neg_f, n_pos_f = int(np.sum(y_final_res == 0)), int(np.sum(y_final_res == 1))
    params_final['scale_pos_weight'] = n_neg_f / n_pos_f if n_pos_f > 0 else 1.0
clf_final = lgb.LGBMClassifier(**params_final)
clf_final.fit(X_final_res, y_final_res)

code_c = m2c.export_to_c(clf_final)
c_model_path = os.path.join(OUT_MODEL, "lgbm_aritmia_model.c")
with open(c_model_path, "w", encoding="utf-8") as f:
    f.write(f"// Model LightGBM Deteksi Aritmia ({tag_final}, {len(cols_final)} fitur) -- m2cgen\n")
    f.write(code_c)
c_size_kb = os.path.getsize(c_model_path) / 1024.0
print(f"[OK] Kode C tersimpan: {c_model_path} ({c_size_kb:.2f} KB)")

center_str = ", ".join(f"{v:.12f}" for v in scaler_final.center_)
scale_str = ", ".join(f"{v:.12f}" for v in scaler_final.scale_)
feature_list_comment = "\n".join(f" *   [{i}] {c}" for i, c in enumerate(cols_final))
header_content = f"""#ifndef SCALER_PARAMS_H
#define SCALER_PARAMS_H

/**
 * scaler_params.h -- Model: {tag_final} ({len(cols_final)} Fitur)
 * Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
 * Validasi: StratifiedGroupKFold INTER-PATIENT (5-fold, grup = pasien/rekaman) +
 *           SMOTEENN & scale_pos_weight hanya di training fold (Training_LightGBM.ipynb)
 * Metrik OOF (sblm smoothing) -- Akurasi: {winner['accuracy']*100:.2f}%, Sensitivitas: {winner['sensitivity']*100:.2f}%,
 * Spesifisitas: {winner['specificity']*100:.2f}%, Presisi: {winner['precision']*100:.2f}%,
 * F1: {winner['f1']:.4f}, ROC-AUC: {winner['mean_auc']:.4f}
 * Metrik setelah smoothing temporal (win={SMOOTH_WINDOW}) -- Akurasi: {winner['smoothed']['accuracy']*100:.2f}%,
 * Sensitivitas: {winner['smoothed']['sensitivity']*100:.2f}%, Spesifisitas: {winner['smoothed']['specificity']*100:.2f}%,
 * Presisi: {winner['smoothed']['precision']*100:.2f}%, F1: {winner['smoothed']['f1']:.4f}
 *
 * WAJIB: firmware menerapkan majority-vote smoothing window={SMOOTH_WINDOW} pada
 * SMOOTH_WINDOW prediksi biner berurutan (ring buffer ~{SMOOTH_WINDOW} byte RAM) sebelum
 * dipakai sbg keputusan akhir -- identik metodologi Training_LightGBM.ipynb Bagian 10.
 *
 * Urutan fitur WAJIB SAMA:
{feature_list_comment}
 */

#define N_FEATURES          {len(cols_final)}
#define DECISION_THRESHOLD  {winner['threshold']:.6f}f

static const double SCALER_CENTER[{len(cols_final)}] = {{
    {center_str}
}};

static const double SCALER_SCALE[{len(cols_final)}] = {{
    {scale_str}
}};

#endif // SCALER_PARAMS_H
"""
scaler_h_path = os.path.join(OUT_MODEL, "scaler_params.h")
with open(scaler_h_path, "w", encoding="utf-8") as f:
    f.write(header_content)
print(f"[OK] Header scaler tersimpan: {scaler_h_path}")

joblib.dump({'model': clf_final, 'scaler': scaler_final, 'features': cols_final,
             'threshold': winner['threshold'], 'tag': tag_final},
            os.path.join(OUT_MODEL, "deployment_bundle.joblib"))
print(f"[OK] Bundle model tersimpan: {os.path.join(OUT_MODEL, 'deployment_bundle.joblib')}")


# ════════════════════════════════════════════════════════════════════════
# STEP 7: Visualisasi Ringkasan Hasil (siap publikasi)
# ════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 78)
print("  STEP 7: Visualisasi Ringkasan Hasil (siap publikasi)")
print("=" * 78)

y_pred_best = (winner['oof'] >= winner['threshold']).astype(int)
cm = confusion_matrix(y, y_pred_best)
cm_pct = cm.astype(float) / cm.sum(axis=1, keepdims=True) * 100
fpr_v, tpr_v, _ = roc_curve(y, winner['oof'])
prec_pts, rec_pts, _ = precision_recall_curve(y, winner['oof'])
ap_score = average_precision_score(y, winner['oof'])

imp_final = pd.DataFrame({'fitur': cols_final, 'importance': clf_final.feature_importances_})
imp_final = imp_final.sort_values('importance', ascending=True).reset_index(drop=True)
colors_imp_final = [COLOR_PPG if f.endswith('_ppg') else COLOR_ECG for f in imp_final['fitur']]

eval_rows = [("Akurasi", winner['smoothed']['accuracy']),
             ("Sensitivitas", winner['smoothed']['sensitivity']),
             ("Spesifisitas", winner['smoothed']['specificity']),
             ("Presisi", winner['smoothed']['precision']),
             ("F1-Score", winner['smoothed']['f1']),
             ("AUC-ROC", winner['mean_auc'])]
eval_names = [r[0] for r in eval_rows]
eval_values = [r[1] * 100 for r in eval_rows]

n0_before, n1_before = int((y == 0).sum()), int((y == 1).sum())
n0_after, n1_after = int((y_final_res == 0).sum()), int((y_final_res == 1).sum())

fig, axs = plt.subplots(2, 3, figsize=(18, 10.5))
fig.suptitle(f"Evaluasi Model LightGBM Deteksi Aritmia ({tag_final}, n={len(y):,} window)",
             fontsize=14)

annot_cm = np.array([[f"{cm[i, j]:,}\n({cm_pct[i, j]:.1f}%)" for j in range(2)] for i in range(2)])
sns.heatmap(cm, annot=annot_cm, fmt='', cmap='Blues', cbar=False, ax=axs[0, 0],
            xticklabels=['Normal', 'Aritmia'], yticklabels=['Normal', 'Aritmia'],
            annot_kws={'size': 11, 'weight': 'bold'})
axs[0, 0].set_title("(a) Confusion Matrix (OOF)")
axs[0, 0].set_xlabel("Prediksi Model"); axs[0, 0].set_ylabel("Aktual")

axs[0, 1].plot(fpr_v, tpr_v, color=COLOR_ECG, linewidth=2, label=f"AUC = {winner['mean_auc']:.3f}")
axs[0, 1].plot([0, 1], [0, 1], color='gray', linestyle='--', linewidth=1, label='Acak (AUC = 0.50)')
axs[0, 1].set_title("(b) Kurva ROC (OOF)")
axs[0, 1].set_xlabel("False Positive Rate"); axs[0, 1].set_ylabel("True Positive Rate")
axs[0, 1].set_aspect('equal'); axs[0, 1].legend(fontsize=9, loc='lower right')

axs[0, 2].plot(rec_pts, prec_pts, color=COLOR_PPG, linewidth=2, label=f"AP = {ap_score:.3f}")
axs[0, 2].set_title("(c) Kurva Precision-Recall (OOF)")
axs[0, 2].set_xlabel("Recall (Sensitivitas)"); axs[0, 2].set_ylabel("Precision")
axs[0, 2].legend(fontsize=9, loc='lower left')

axs[1, 0].barh(imp_final['fitur'], imp_final['importance'], color=colors_imp_final)
axs[1, 0].set_title("(d) Feature Importance (Model Final)")
axs[1, 0].set_xlabel("Importance (jumlah split)")
axs[1, 0].legend(handles=[mpatches.Patch(color=COLOR_ECG, label='Fitur ECG'),
                           mpatches.Patch(color=COLOR_PPG, label='Fitur PPG')],
                  loc='lower right', fontsize=8)

bars_eval = axs[1, 1].bar(eval_names, eval_values, color=COLOR_ECG, edgecolor='white', linewidth=0.7)
for rect, v in zip(bars_eval, eval_values):
    axs[1, 1].text(rect.get_x() + rect.get_width() / 2, v + 1.5, f"{v:.1f}%",
                    ha='center', fontsize=9, fontweight='bold')
axs[1, 1].set_ylim(0, 105)
axs[1, 1].set_title("(e) Ringkasan Evaluasi Model")
axs[1, 1].set_ylabel("Skor (%)")
axs[1, 1].tick_params(axis='x', labelrotation=20)

bar_x = np.arange(2)
w = 0.35
b1 = axs[1, 2].bar(bar_x - w/2, [n0_before, n1_before], width=w, color=COLOR_N, label='Sebelum SMOTEENN')
b2 = axs[1, 2].bar(bar_x + w/2, [n0_after, n1_after], width=w, color=COLOR_A, label='Setelah SMOTEENN')
for bars, total in [(b1, n0_before + n1_before), (b2, n0_after + n1_after)]:
    for bar in bars:
        h = bar.get_height()
        axs[1, 2].text(bar.get_x() + bar.get_width() / 2, h, f"{h:,.0f}\n({h/total*100:.1f}%)",
                        ha='center', va='bottom', fontsize=8)
axs[1, 2].set_xticks(bar_x); axs[1, 2].set_xticklabels(['Normal', 'Aritmia'])
axs[1, 2].set_title("(f) Distribusi Kelas, Sebelum vs Sesudah Resampling")
axs[1, 2].set_ylabel("Jumlah Window"); axs[1, 2].legend(fontsize=8)

plt.tight_layout()
RESULT_FIG_PATH = os.path.join(OUT_FIG, "ringkasan_evaluasi_model.png")
plt.savefig(RESULT_FIG_PATH, dpi=300, bbox_inches='tight')
plt.close()
print(f"[OK] Gambar ringkasan evaluasi tersimpan: {RESULT_FIG_PATH}")

print("\n" + "=" * 78)
print("  SELESAI. Lihat STEP 5 di atas untuk kepatuhan internal thd target resmi TA,")
print(f"  dan {RESULT_FIG_PATH} untuk gambar ringkasan siap publikasi.")
print("=" * 78)
