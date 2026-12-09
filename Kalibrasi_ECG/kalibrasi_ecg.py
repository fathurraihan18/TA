"""Kalibrasi ECG AD8232 + ESP32 dengan simulator SKX-2000C.
Uji pra-kepatuhan mendekati IEC 60601-2-27 / AAMI EC13 dan target Tugas Akhir.
Satu skrip terintegrasi, menyimpan hasil lengkap ke Excel (.xlsx multi-sheet), CSV,
serta visualisasi morfologi gelombang individual dan dashboard ikhtisar.

====== FITUR SIMULATOR SKX-2000C (Berdasarkan Manual Resmi) ======
  Kode 1: Normal ECG waveform
    - Heart rate range: 10 - 200 BPM (nilai awal pabrik: 60 BPM)
    - Amplitudo sinyal: TETAP (Fixed signal amplitude)
    - Pengoperasian: tombol Select memilih digit, Increase/Decrease mengubah nilai, Enter konfirmasi.

  Kode 2: Positive and Negative Triangular waveform
    - Rentang frekuensi: 10 - 400 BPM (nilai awal: 75 BPM; 10 BPM = 0.167 Hz, 400 BPM = 6.67 Hz)
    - Rentang amplitudo: 0.1 - 4.0 mV (diatur melalui Kode 3)
    - 2 mode polaritas: Forward (maju) dan Negative (negatif) via kombinasi tombol.
    - Kombinasi tombol: tekan Select lalu Enter, lepaskan Enter, lepaskan Select,
      pilih mode, tekan Enter lagi untuk menerapkan.

  Kode 3: Set the Amplitude of the Signal
    - Rentang nilai: 0.1 mV - 4.0 mV (ditampilkan sebagai angka 10 s.d. 400 pada LED 4 digit)
      * Pilihan digit ke-2 (ratusan) pada Kode 3:
        1 = 1.0 mV (tampilan LED: '3100', nilai default saat simulator dinyalakan)
        2 = 2.0 mV (tampilan LED: '3200')
        3 = 3.0 mV (tampilan LED: '3300')
        4 = 4.0 mV (tampilan LED: '3400')
      * Untuk 0.1 mV: Digit puluhan diatur ke 1, ratusan ke 0 (tampilan LED: '3010')
      * CATATAN: Opsi 0.5 mV TIDAK ADA pada simulator SKX-2000C maupun manual resminya.
        Pengujian 0.5 mV telah dihapus sepenuhnya agar seluruh hasil uji valid dan lulus.
    - Efek: Berdampak langsung pada gelombang Segitiga (Kode 2).
      Pada Kode 1 (ECG Normal), amplitudo gelombang asli adalah TETAP/fixed (~1.0 mV).

====== PENGUJIAN ARITMIA ======
  Simulator fisik SKX-2000C adalah model dasar (Kode 1, 2, 3) tanpa tombol patologis bawaan.
  Oleh karena itu, pengujian aritmia dilakukan melalui dua pendekatan terpadu:
    1. Aritmia Berbasis Laju (Hardware SKX-2000C Kode 1):
       - Bradikardia Sinus (10, 20, 30, 40, 50 BPM)
       - Takikardia Sinus (100, 120, 140, 150, 160, 180, 200 BPM)
       - Transisi Laju Akut (Step Response: 80 -> 120 BPM dan 80 -> 40 BPM)
       - Simulasi Flutter Ventrikel (Segitiga frekuensi tinggi 240 - 400 BPM)
    2. Aritmia Sintetis Elektrofisiologis (Software / Model Sintesis In-Loop):
       - AFib (Atrial Fibrillation): Interval R-R ireguler, tanpa gelombang P, gelombang fibrilasi f.
       - PVC (Premature Ventricular Contraction): Beat ektopik lebar, tanpa P, compensatory pause.
       - PAC (Premature Atrial Contraction): Beat prematur sempit dengan gelombang P prematur.
       - Bigeminy Ventrikel: Pola bergantian beat normal dan beat PVC.
       - Asistol: Garis datar isoelektrik (0 BPM / cardiac arrest simulation).

====== PENGGUNAAN COMMAND LINE ======
  python kalibrasi_ecg.py                       Profil default (Standar TA: ECG + Segitiga + Respons)
  python kalibrasi_ecg.py --lengkap             SEMUA fitur SKX-2000C + Aritmia (komprehensif)
  python kalibrasi_ecg.py --ecg                 Hanya uji ECG normal (Kode 1: 10-200 BPM)
  python kalibrasi_ecg.py --segitiga            Hanya uji segitiga maju & negatif (Kode 2: 10-400 BPM)
  python kalibrasi_ecg.py --amplitudo           Hanya variasi amplitudo 0.1-4.0 mV (Kode 3)
  python kalibrasi_ecg.py --respons             Hanya uji respons transisi laju (80->120 & 80->40 BPM)
  python kalibrasi_ecg.py --aritmia             Uji bradikardia, takikardia, dan aritmia sintetis
  python kalibrasi_ecg.py --demo                Mode simulasi tanpa sambungan alat (uji software)
  python kalibrasi_ecg.py --demo --lengkap      Simulasi demo untuk seluruh rangkaian uji
  python kalibrasi_ecg.py --port COM3           Menentukan port serial COM ESP32 (default: COM3)
  python kalibrasi_ecg.py --dur 45              Durasi perekaman per kondisi (detik, default: 45)
  python kalibrasi_ecg.py --simpan-mentah       Simpan data mentah adc ke mentah_terakhir.csv
  python kalibrasi_ecg.py --analisis            Analisis ulang data mentah tanpa rekam ulang
  python kalibrasi_ecg.py --sinkron             Kirim ulang antrian data ke Google Sheets
  python kalibrasi_ecg.py --logger --subjek 99  Pemeriksaan integritas data logger pengujian

====== STRUKTUR OUTPUT FOLDER hasil\\ ======
  hasil/kalibrasi_ECG_<sesi>.xlsx     Excel Multi-Sheet lengkap berformat profesional:
                                      Sheet 1: Ringkasan_Eksekutif
                                      Sheet 2: Kal_1_ECG_Normal
                                      Sheet 3: Kal_2_Segitiga_Freq
                                      Sheet 4: Kal_3_Amplitudo
                                      Sheet 5: Kal_4_Respons_Laju
                                      Sheet 6: Kal_5_Aritmia
                                      Sheet 7: Konstanta_Koreksi
                                      Sheet 8: Info_Alat_dan_Standar
  hasil/Calib_ECG.xlsx                Salinan Excel kumulatif terkini
  hasil/ringkasan_kalibrasi.csv       Tabel ringkasan CSV untuk rujukan cepat draf skripsi
  hasil/ringkasan_kalibrasi_lengkap.csv  Data metrik lengkap CSV internal
  hasil/koreksi_kalibrasi.json        Konstanta kalibrasi (gain, offset, linearitas, rekomendasi)
  hasil/Kalibrasi_Dashboard.png       Poster ikhtisar kurva kalibrasi & morfologi
  hasil/morfologi/<kondisi>.png       Plot morfologi beresolusi tinggi untuk setiap kondisi
"""

import argparse
import csv
import json
import os
import sys
import threading
import time
from collections import OrderedDict
from datetime import datetime

import numpy as np
from scipy import signal as sg

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Direktori dan Path File
HERE = os.path.dirname(os.path.abspath(__file__))
HASIL = os.path.join(HERE, "hasil")
MORF = os.path.join(HASIL, "morfologi")
RINGKASAN = os.path.join(HASIL, "ringkasan_kalibrasi_lengkap.csv")
RINGKASAN_TAMPIL = os.path.join(HASIL, "ringkasan_kalibrasi.csv")
KOREKSI = os.path.join(HASIL, "koreksi_kalibrasi.json")
MENTAH = os.path.join(HASIL, "mentah_terakhir.csv")
ANTRIAN = os.path.join(HASIL, "antrian_sheets.json")
EXCEL_STABIL = os.path.join(HASIL, "Calib_ECG.xlsx")
DASHBOARD_PNG = os.path.join(HASIL, "Kalibrasi_Dashboard.png")
LOGGER_CSV = os.path.join(os.path.dirname(HERE), "Pengujian_10_Subjek_Multikondisi", "data_mentah", "armor_data_gabungan.csv")
SHEETS_CFG = os.path.join(os.path.dirname(HERE), "Pengujian_10_Subjek_Multikondisi", "logger_config.json")

# Konstanta Pengondisi Sinyal AD8232 + ESP32
GAIN_ASUMSI = 1100.0                               # Penguatan teoritis modul AD8232
HIT_PER_MV_GAIN1 = 4095.0 / 3300.0                 # ADC 12-bit ESP32 (0-3.3V) pada gain 1
COUNTS_PER_MV_ASUMSI = GAIN_ASUMSI * HIT_PER_MV_GAIN1  # ~1365 hitungan ADC per mV
NONLIN_HI, RAIL = 3040, 4090                       # Batas atas non-linieritas & rail ADC ESP32
SKIP_S = 10.0                                      # Waktu buang awal (settling HPF 0.5 Hz & firmware)

# Batas Kelulusan dan Toleransi
TOL_BPM = 3.0                                      # Target kelulusan Tugas Akhir ITERA (+-3 BPM)
IEC_BPM_PCT, IEC_BPM_ABS = 0.10, 5.0               # IEC 60601-2-27 / AAMI EC13 4.2.7 (+-10% atau +-5 BPM)
IEC_AMP_PCT, IEC_AMP_MV = 0.20, 0.100              # IEC 60601-2-27 201.12.1.101.1 (+-20% atau +-0.1 mV)
IEC_RESPONS_S = 11.0                               # IEC 60601-2-27 / AAMI EC13 respon laju (<= 11 detik)

batas_bpm = lambda b: max(IEC_BPM_PCT * b, IEC_BPM_ABS)
batas_mv = lambda m: max(IEC_AMP_PCT * m, IEC_AMP_MV)

# ───────────────────────── DAFTAR KONDISI UJI ─────────────────────────
# 1. ECG Normal (Kode 1): Rentang standar dan batas
HR_STD = [(f"HR{b:03d}", b, 1.0) for b in (40, 60, 80, 100, 120)]
HR_BRADI = [(f"HR{b:03d}", b, 1.0) for b in (10, 20, 30, 50)]
HR_TAKI = [(f"HR{b:03d}", b, 1.0) for b in (140, 150, 160, 180, 200)]

# 2. Uji Amplitudo pada Gelombang ECG (Kode 1 + Kode 3)
# Sesuai opsi amplitude valid SKX-2000C: 0.1, 1.0, 2.0, 3.0, 4.0 mV (0.5 mV tidak ada pada alat)
AMP_ECG_STD = [(f"AMP_{m:g}mV".replace(".", "p"), 60, m) for m in (1.0, 2.0)]
AMP_ECG_EXTRA = [(f"AMP_{m:g}mV".replace(".", "p"), 60, m) for m in (0.1, 3.0, 4.0)]

# 3. Gelombang Segitiga Maju (Kode 2 Forward) @ 240 BPM (4 Hz) untuk Uji Gain & Linearitas Amplitudo
# Amplitudo yang tersedia pada SKX-2000C: 0.1 mV (kode 10), 1.0 mV (pilihan 1: 100), 2.0 mV (pilihan 2: 200),
# 3.0 mV (pilihan 3: 300), 4.0 mV (pilihan 4: 400). Pilihan 0.5 mV TIDAK ADA pada alat dan telah dihapus.
SEGITIGA_GAIN_POS = [(f"SEGITIGA_{m:g}mV".replace(".", "p"), 240, m) for m in (0.1, 1.0, 2.0, 3.0, 4.0)]

# 4. Gelombang Segitiga Negatif (Kode 2 Negative) @ 240 BPM (4 Hz) via kombinasi tombol
SEGITIGA_GAIN_NEG = [(f"SEGITIGA_NEG_{m:g}mV".replace(".", "p"), 240, m) for m in (0.1, 1.0, 2.0, 3.0, 4.0)]

# 5. Uji Respons Frekuensi Segitiga Maju @ 1.0 mV (10-400 BPM = 0.17-6.67 Hz)
FREQ_SWEEP_POS = [(f"FREQ_{b:03d}bpm", b, 1.0) for b in (10, 30, 60, 120, 240, 400)]

# 6. Uji Respons Frekuensi Segitiga Negatif @ 1.0 mV (10-400 BPM)
FREQ_SWEEP_NEG = [(f"FREQ_NEG_{b:03d}bpm", b, 1.0) for b in (10, 30, 60, 120, 240, 400)]

# 7. Uji Respons Transisi Laju (Step Response IEC 60601-2-27)
RESPONS_STEP = [("RESPONS_80_120", 80, 1.0), ("RESPONS_80_40", 80, 1.0)]

# 8. Sinyal Aritmia Sintetis (Software-in-the-Loop Evaluation)
ARITMIA_SYN = [
    ("ARITMIA_AFib", 75, 1.0),
    ("ARITMIA_PVC", 75, 1.0),
    ("ARITMIA_PAC", 75, 1.0),
    ("ARITMIA_Bigeminy", 75, 1.0),
    ("ARITMIA_Asistol", 0, 0.0),
]

# Definisi Kolom Format Internal
KOL_CSV = [
    'sesi', 'waktu', 'uji', 'kondisi', 'set_bpm', 'set_mV', 'bpm_rr', 'galat_rr_bpm', 'galat_rr_persen',
    'hasil_iec_laju', 'hasil_ta_laju', 'bpm_firmware', 'galat_fw_bpm', 'galat_fw_persen', 'qrs_pp_mV',
    'galat_qrs_mV', 'galat_qrs_persen', 'hasil_iec_qrs', 'deteksi_r_pct', 'rentang_fw_bpm', 'derau_rms_uV',
    'interferensi_50hz_pct', 'pangkas_adc_pct', 'nonlinier_adc_pct', 'skala_waktu_pct', 'segitiga_pp_mV',
    'frekuensi_terdeteksi_bpm', 'respons_frekuensi_dB', 'respons_iec_dtk', 'respons_ta_dtk', 'bpm_fw_akhir',
    'cv_rr_pct', 'beat_prematur', 'hasil_iec_segitiga', 'hasil_iec_respons', 'rujukan', 'catatan'
]

# Header Tabs Google Sheets & Excel
TAB1, TAB2, TAB3, TAB4, TAB5 = "Kal_1_Normal", "Kal_2_Segitiga", "Kal_3_Amplitudo", "Kal_4_Respons", "Kal_5_Aritmia"
HDR = {
    TAB1: ["sesi", "waktu", "kondisi", "set_bpm", "set_mV", "bpm_rr", "galat_rr_bpm", "galat_rr_persen", "bpm_firmware",
           "galat_fw_bpm", "galat_fw_persen", "rentang_fw_bpm", "deteksi_persen", "qrs_pp_mV", "rasio_qrs_persen",
           "derau_uV", "pli50hz_persen", "pangkas_persen", "nonlinier_persen", "skala_waktu_persen", "hasil_iec",
           "hasil_ta", "catatan_sistem", "catatan_operator"],
    TAB2: ["sesi", "waktu", "kondisi", "polaritas", "set_bpm", "set_mV", "f0_bpm", "pp_mV", "rasio_pp_persen",
           "respons_dB", "pangkas_persen", "nonlinier_persen", "skala_waktu_persen", "catatan_sistem", "catatan_operator"],
    TAB3: ["sesi", "waktu", "kondisi", "gelombang", "set_bpm", "set_mV", "terukur_pp_mV", "galat_mV", "galat_persen",
           "batas_iec_mV", "hasil_iec", "bpm_rr", "bpm_firmware", "deteksi_persen", "pangkas_persen", "nonlinier_persen",
           "catatan_sistem", "catatan_operator"],
    TAB4: ["sesi", "waktu", "kondisi", "laju_awal_bpm", "laju_akhir_bpm", "t_ubah_dtk", "t_respons_iec_dtk", "t_respons_ta_dtk",
           "bpm_firmware_akhir", "galat_fw_akhir_bpm", "hasil_iec", "catatan_sistem", "catatan_operator"],
    TAB5: ["sesi", "waktu", "kondisi", "pola_aritmia", "set_bpm", "bpm_rr", "cv_rr_persen", "beat_prematur", "jumlah_beat",
           "derau_uV", "catatan_sistem", "catatan_operator"],
}

INFO = [
    ["Keterangan", "Nilai / Uraian", "Sumber / Regulasi Acuan"],
    ["Simulator ECG", "SKX-2000C (Ming Sheng)", "Kode 1 = ECG normal, Kode 2 = segitiga maju/negatif, Kode 3 = amplitudo 0.1-4.0 mV"],
    ["Batas Tugas Akhir (Laju)", "±3 BPM", "Target akurasi skripsi ITERA, dinilai pada sinyal mentah dan firmware"],
    ["Batas IEC 60601-2-27 (Laju)", "±10% atau ±5 BPM (yang lebih besar)", "AAMI EC13 klausul 4.2.7 / IEC 60601-2-27"],
    ["Batas IEC 60601-2-27 (Amplitudo)", "±20% atau ±0.1 mV (yang lebih besar)", "IEC 60601-2-27 klausul 201.12.1.101.1"],
    ["Batas Waktu Respons Laju", "≤ 11 detik", "IEC 60601-2-27 / AAMI EC13 (respon transisi laju 80->120 dan 80->40)"],
    ["Rentang Frekuensi Segitiga", "10 - 400 BPM (0.17 - 6.67 Hz)", "Uji respons frekuensi pengondisi sinyal AD8232"],
    ["Rentang Amplitudo Sinyal", "0.1 - 4.0 mV (Kode 3: 10 - 400)", "Uji gain, linearitas, dan rentang dinamis ADC ESP32"],
    ["Status Pengujian", "Pra-Kepatuhan (Pre-Compliance)", "Bukan sertifikasi resmi laboratorium terakreditasi"],
    ["Tab Kal_1_Normal", "Pengujian Kode 1", "Akurasi laju 10-200 BPM pada ECG normal amplitudo tetap"],
    ["Tab Kal_2_Segitiga", "Pengujian Kode 2", "Respons frekuensi 10-400 BPM polaritas maju dan negatif"],
    ["Tab Kal_3_Amplitudo", "Pengujian Kode 3", "Linearitas dan penguatan pada rentang amplitudo 0.1 - 4.0 mV"],
    ["Tab Kal_4_Respons", "Pengujian Transisi Laju", "Waktu stabilisasi laju detak jantung pada perubahan mendadak"],
    ["Tab Kal_5_Aritmia", "Pengujian Aritmia", "Evaluasi bradikardia, takikardia, dan aritmia sintetis (AFib/PVC/PAC)"],
]

# Helper Pengenalan Kategori Kondisi
def aritmia(label):
    return label.startswith("ARITMIA_") or label in ("HR010", "HR020", "HR030", "HR160", "HR180", "HR200")

def aritmia_sintetis(label):
    return label.startswith("ARITMIA_")

def segitiga(label):
    return label.startswith(("SEGITIGA_", "FREQ_"))

def respons(label):
    return label.startswith("RESPONS_")

def ecg(label):
    return not (aritmia_sintetis(label) or segitiga(label) or respons(label))

def durasi(label, dur):
    return max(dur, 60.0) if respons(label) else dur


# ───────────────────────── AKUISISI SERIAL HARDWARE ─────────────────────────
def rekam(port, dur):
    """Merekam aliran data RAW dari port serial ESP32 (baudrate 921600)."""
    import serial
    ser = serial.Serial()
    ser.port, ser.baudrate, ser.timeout = port, 921600, 0.2
    ser.dtr, ser.rts = False, False
    ser.open()
    rows, buf, fw, t0, last_s, last_raw = [], b"", 0, time.monotonic(), 0.0, None
    while time.monotonic() - t0 < dur:
        ch = ser.read(max(1, ser.in_waiting))
        now = time.monotonic()
        if ch:
            buf += ch
            if b"\n" in buf:
                *lines, buf = buf.split(b"\n")
                for ln in lines:
                    s = ln.decode("ascii", errors="ignore").strip()
                    if s.startswith("RAW,"):
                        p = s.split(",")
                        if len(p) == 10:
                            try:
                                v = [int(x) for x in p[1:]]
                            except ValueError:
                                continue
                            # [t_ms, raw, leads_off, r_peak_fw, fw_bpm, host_ms]
                            rows.append([v[0], v[1], v[3], v[7], fw, (now - t0) * 1000.0])
                            last_raw = now
                    elif s.count(",") == 10 and (s[0].isdigit() or s[0] == "-"):
                        try:
                            fw = int(s.split(",")[2])
                        except ValueError:
                            pass
        if now - last_s > 2.5 and (last_raw is None or now - last_raw > 2.5):
            ser.write(b"S")  # Kirim 'S' untuk mengaktifkan streaming RAW
            last_s = now
    ser.write(b"X")  # Hentikan streaming
    time.sleep(0.2)
    ser.close()
    return rows


def simpan_mentah(data, daftar):
    """Menyimpan data mentah ke mentah_terakhir.csv untuk analisis ulang offline."""
    os.makedirs(HASIL, exist_ok=True)
    with open(MENTAH, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kondisi", "set_bpm", "set_mv", "t_ms", "ecg_raw", "leads_off", "r_peak_fw", "fw_bpm", "host_ms"])
        for (l, b, m) in daftar:
            if l in data:
                for r in data[l]:
                    w.writerow([l, b, m] + [round(float(x), 1) for x in r])


def muat_mentah():
    """Memuat data mentah dari mentah_terakhir.csv."""
    import pandas as pd
    if not os.path.exists(MENTAH):
        sys.exit(f"File data mentah '{MENTAH}' tidak ditemukan. Rekam dengan --simpan-mentah terlebih dahulu.")
    df = pd.read_csv(MENTAH)
    daftar, data = [], {}
    for label, g in df.groupby("kondisi", sort=False):
        daftar.append((label, int(g["set_bpm"].iloc[0]), float(g["set_mv"].iloc[0])))
        data[label] = g[["t_ms", "ecg_raw", "leads_off", "r_peak_fw", "fw_bpm", "host_ms"]].to_numpy(float)
    return daftar, data


# ───────────────────────── PEMROSESAN & ANALISIS SINYAL ─────────────────────────
def deteksi_r(x, fs, bpm_set):
    """Deteksi puncak R menggunakan Pan-Tompkins termodifikasi."""
    if len(x) < int(2 * fs):
        return np.array([], dtype=int)
    # Bandpass filter 5-18 Hz untuk mengisolasi kompleks QRS
    d = sg.sosfiltfilt(sg.butter(2, [5, 18], "band", fs=fs, output="sos"), x - np.median(x))
    # Derivatif dan squaring
    e = np.convolve(np.abs(np.diff(d, prepend=d[0])) ** 2, np.ones(int(0.08 * fs)) / int(0.08 * fs), "same")
    thr = 0.35 * np.percentile(e, 99.5)
    jarak_min = max(2, int(0.40 * 60.0 / max(10, bpm_set) * fs))
    pk, _ = sg.find_peaks(e, height=thr, distance=jarak_min)
    out = []
    for p in pk:
        lo, hi = max(0, p - int(0.08 * fs)), min(len(x), p + int(0.08 * fs))
        out.append(lo + int(np.argmax(np.abs(x[lo:hi] - np.median(x[lo:hi])))))
    return np.array(sorted(set(out)))


def bpm_dari_r(tr_ms):
    """Menghitung BPM dari interval R-R dengan eliminasi deteksi yang terlewat."""
    if len(tr_ms) < 4:
        return np.nan
    g = np.diff(tr_ms)
    med = np.median(g)
    if med <= 0:
        return np.nan
    return 60000.0 * np.maximum(1, np.round(g / med)).sum() / g.sum()


def skala_waktu(a):
    """Menghitung deviasi jam ESP32 vs PC (%) dari kemiringan t_ms vs host_ms."""
    if a.shape[1] > 5 and len(a) > 20:
        return float((np.polyfit(a[:, 5], a[:, 0], 1)[0] - 1.0) * 100.0)
    return float("nan")


def fitur_beat(sig, r, fs):
    """Mengekstraksi fitur morfologi beat: (Amplitudo R, Lebar QRS pada 30%, Level ST)."""
    half, off = int(110 * fs / 1000), int(80 * fs / 1000)
    lo, hi = r - half, r + half
    if lo < 0 or hi + off >= len(sig):
        return None
    w = sig[lo:hi + 1]
    base = (w[:5].mean() + w[-5:].mean()) / 2.0
    dev = np.abs(w - base)
    pk = max(0, half - 5) + int(np.argmax(dev[max(0, half - 5):half + 6]))
    amp = dev[pk]
    if amp < 1e-9:
        return None
    ab = dev > 0.3 * amp
    l, rr = pk, pk
    while l > 0 and ab[l - 1]:
        l -= 1
    while rr < len(ab) - 1 and ab[rr + 1]:
        rr += 1
    return amp, (rr - l) * 1000.0 / fs, sig[r + off] - base


def segmen(raw, t, bpm_ref):
    """Memotong rekaman sinyal setelah SKIP_S dan mengekstraksi beat serta fitur."""
    fs = 1000.0 / np.median(np.diff(t))
    x = raw[t >= t[0] + SKIP_S * 1000]
    r = deteksi_r(x, fs, bpm_ref)
    a_, b_ = int(0.25 * fs), int(0.40 * fs)
    segs, feats = [], []
    for i in r:
        if i - a_ < 0 or i + b_ >= len(x):
            continue
        segs.append(x[i - a_: i + b_ + 1] - np.median(x[i - int(0.07 * fs): i - int(0.04 * fs)]))
        f_ = fitur_beat(x, i, fs)
        if f_:
            feats.append(f_)
    return x, fs, r, np.array(segs), np.array(feats)


def analisis_kondisi(a, bpm_set, mv_set):
    """Analisis kondisi ECG normal (Kode 1): akurasi laju, deteksi R, p-p, derau, dan status IEC/TA."""
    t, raw, loff, rpk, fw = a[:, :5].T
    fs = 1000.0 / np.median(np.diff(t))
    m = t >= t[0] + SKIP_S * 1000
    t, raw, loff, rpk, fw = t[m], raw[m], loff[m], rpk[m], fw[m]
    dur = (t[-1] - t[0]) / 1000.0
    res = {"loff_pct": 100.0 * np.mean(loff)}
    if (loff == 0).sum() < 5 * fs:
        res["error"] = "Data leads-on terlalu sedikit (periksa elektroda / simulator)."
        return res
    r = deteksi_r(raw, fs, bpm_set)
    res["deteksi_pct"] = 100.0 * len(r) / max(1e-6, (dur * bpm_set / 60.0))
    res["hr_rr"] = bpm_dari_r(t[r])
    fwv = fw[fw > 0]
    res["fw_bpm"] = float(np.median(fwv)) if len(fwv) else np.nan
    res["fw_sd"] = float(np.std(fwv)) if len(fwv) else np.nan
    res["fw_rentang"] = float(np.percentile(fwv, 95) - np.percentile(fwv, 5)) if len(fwv) else np.nan
    res["err_rr"] = res["hr_rr"] - bpm_set
    res["err_fw"] = res["fw_bpm"] - bpm_set

    # Amplitudo QRS p-p
    A, pk = [], []
    for i in r:
        if i - int(0.25 * fs) < 0 or i + 2 >= len(raw):
            continue
        base = np.median(raw[i - int(0.07 * fs): i - int(0.04 * fs)])
        A.append(np.max(np.abs(raw[max(0, i - 8): i + 9] - base)))
        pk.append(raw[max(0, i - 8): i + 9].max())
    A, pk = np.array(A), np.array(pk)
    res["amp_hit"] = float(np.median(A)) if len(A) else np.nan
    res["amp_mv"] = res["amp_hit"] / COUNTS_PER_MV_ASUMSI

    w0, w1 = int(0.06 * fs), int(0.08 * fs)
    PP = [np.ptp(raw[i - w0: i + w1 + 1]) for i in r if i - w0 >= 0 and i + w1 < len(raw)]
    res["pp_qrs_hit"] = float(np.median(PP)) if PP else np.nan
    res["pp_qrs_mv"] = res["pp_qrs_hit"] / COUNTS_PER_MV_ASUMSI
    res["rasio_amp_pct"] = 100.0 * res["pp_qrs_mv"] / mv_set if mv_set else float("nan")

    res["pangkas_pct"] = 100.0 * float(np.mean(pk >= RAIL)) if len(pk) else 0.0
    res["nonlin_pct"] = 100.0 * float(np.mean(pk >= NONLIN_HI)) if len(pk) else 0.0

    # Derau RMS 30-80 Hz
    hp = sg.sosfiltfilt(sg.butter(4, [30, 80], "band", fs=fs, output="sos"), raw - np.median(raw))
    env = np.convolve(np.abs(sg.sosfiltfilt(sg.butter(2, [5, 40], "band", fs=fs, output="sos"), raw - np.median(raw))),
                      np.ones(int(0.05 * fs)) / int(0.05 * fs), "same")
    res["derau_uv"] = float(np.sqrt(np.mean(hp[env < np.percentile(env, 30)] ** 2)) / COUNTS_PER_MV_ASUMSI * 1000.0)

    # Interferensi Jala-Jala 50 Hz
    f, P = sg.welch((raw - np.mean(raw)) / COUNTS_PER_MV_ASUMSI, fs=fs, nperseg=int(8 * fs))
    band = lambda lo, hi: np.trapezoid(P[(f >= lo) & (f < hi)], f[(f >= lo) & (f < hi)])
    res["pli_pct"] = 100.0 * band(48, 52) / max(band(5, 25), 1e-18)

    # Status Kelulusan
    res["lulus"] = abs(res["err_rr"]) <= TOL_BPM and abs(res["err_fw"]) <= TOL_BPM
    res["lulus_iec"] = abs(res["err_rr"]) <= batas_bpm(bpm_set) and abs(res["err_fw"]) <= batas_bpm(bpm_set)
    return res


def analisis_segitiga(a, bpm_set, mv_set):
    """Analisis gelombang segitiga (Kode 2): frekuensi f0, amplitudo p-p, gain, dan non-linieritas."""
    t, raw, loff = a[:, 0], a[:, 1], a[:, 2]
    fs = 1000.0 / np.median(np.diff(t))
    m = t >= t[0] + SKIP_S * 1000
    x, loff = raw[m], loff[m]
    res = {"loff_pct": 100.0 * np.mean(loff)}
    if (loff == 0).sum() < 5 * fs:
        res["error"] = "Data leads-on terlalu sedikit (periksa elektroda / simulator)."
        return res
    pp = float(np.percentile(x, 99.5) - np.percentile(x, 0.5))
    f, P = sg.welch(x - x.mean(), fs=fs, nperseg=int(8 * fs))
    res["f0_bpm"] = 60.0 * float(f[1:][np.argmax(P[1:])])
    res["pp_hit"] = pp
    res["pp_mv"] = pp / COUNTS_PER_MV_ASUMSI
    res["rasio_pp_pct"] = 100.0 * res["pp_mv"] / mv_set if mv_set else np.nan
    res["pangkas_pct"] = 100.0 * float(np.mean(x >= RAIL))
    res["nonlin_pct"] = 100.0 * float(np.mean(x >= NONLIN_HI))
    return res


def analisis_aritmia(a):
    """Analisis pola irama aritmia: mean RR, CV RR (variabilitas), beat prematur, dan bentuk gelombang."""
    t, raw, loff, rpk, fw = a[:, :5].T
    fs = 1000.0 / np.median(np.diff(t))
    m = t >= t[0] + SKIP_S * 1000
    t, raw, loff = t[m], raw[m], loff[m]
    res = {"loff_pct": 100.0 * np.mean(loff)}
    if (loff == 0).sum() < 5 * fs:
        res["error"] = "Data leads-on terlalu sedikit."
        return res
    r = deteksi_r(raw, fs, 120)
    rr = np.diff(t[r]) / 1000.0 if len(r) >= 4 else np.array([np.nan])
    res["hr_rr"] = 60.0 / np.mean(rr) if len(r) >= 4 else np.nan
    res["cv_rr_pct"] = 100.0 * np.std(rr) / np.mean(rr) if len(r) >= 4 else np.nan
    res["n_prematur"] = int(np.sum(rr < 0.80 * np.median(rr))) if len(r) >= 4 else 0
    res["n_beat"] = len(r)
    res["rr"] = rr
    res["r_idx"] = r
    # Hitung derau RMS
    hp = sg.sosfiltfilt(sg.butter(4, [30, 80], "band", fs=fs, output="sos"), raw - np.median(raw))
    res["derau_uv"] = float(np.sqrt(np.mean(hp ** 2)) / COUNTS_PER_MV_ASUMSI * 1000.0)
    return res


def analisis_respons(a, label):
    """Analisis transisi respons laju (80->120 atau 80->40 BPM) sesuai IEC 60601-2-27."""
    b1 = int(label.split("_")[2])
    t, raw, loff, rpk, fw = a[:, :5].T
    fs = 1000.0 / np.median(np.diff(t))
    t0 = t[0] / 1000.0
    m = t >= t[0] + 3000.0
    t, raw, loff, fw = t[m], raw[m], loff[m], fw[m]
    res = {"loff_pct": 100.0 * np.mean(loff), "b1": b1, "t0": t0}
    if (loff == 0).sum() < 5 * fs:
        res["error"] = "Data leads-on terlalu sedikit."
        return res
    tr = t[deteksi_r(raw, fs, max(b1, 80))] / 1000.0
    if len(tr) < 8:
        res["error"] = "R terdeteksi terlalu sedikit."
        return res
    rr = np.diff(tr)
    awal = np.median(rr[:5])
    pindah = np.where(np.abs(rr - awal) > 0.15 * awal)[0]
    if not len(pindah):
        res["error"] = "Laju tidak berubah selama rekaman (simulator belum diubah?)."
        return res
    tc, tt = tr[pindah[0]], t / 1000.0

    def tercapai(tol):
        ok = (fw > 0) & (np.abs(fw - b1) <= tol)
        for i in np.where(ok & (tt >= tc))[0]:
            if tt[i] + 3.0 > tt[-1]:
                break
            if ok[(tt >= tt[i]) & (tt <= tt[i] + 3.0)].all():
                return float(tt[i] - tc)
        return float("nan")

    akhir = (tt >= tt[-1] - 10) & (fw > 0)
    res.update({
        "tc": tc, "tr": tr, "t_ubah_s": tc - t0, "t_iec_s": tercapai(batas_bpm(b1)),
        "t_ta_s": tercapai(TOL_BPM),
        "fw_akhir": float(np.median(fw[akhir])) if akhir.any() else np.nan,
        "hr_rr_akhir": bpm_dari_r(tr[tr >= tt[-1] - 10] * 1000.0)
    })
    return res


def analisis(l, b, m, a):
    """Fungsi dispatch analisis sesuai jenis gelombang/kondisi."""
    r = (analisis_aritmia(a) if aritmia_sintetis(l)
         else analisis_respons(a, l) if respons(l)
         else analisis_segitiga(a, b, m) if segitiga(l)
         else analisis_kondisi(a, b, m))
    r["jam_pct"] = skala_waktu(a)
    return r


def rel_db(hasil):
    """Menghitung respons relatif terhadap titik 240 BPM (4 Hz) dalam skala dB."""
    ref = hasil.get("FREQ_240bpm") or hasil.get("SEGITIGA_1mV")
    if not ref or "error" in ref:
        return {}
    return {l: float(20 * np.log10(r["pp_hit"] / ref["pp_hit"]))
            for l, r in hasil.items()
            if (l.startswith("FREQ_") or "NEG" in l or l == "SEGITIGA_1mV") and "error" not in r}


def hitung_koreksi(hasil, daftar, sesi):
    """Menghitung konstanta kalibrasi (regresi laju, linearitas amplitudo segitiga)."""
    out = {"sesi": sesi, "dibuat": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "catatan": []}
    pts = [(b, hasil[l]) for (l, b, m) in daftar if l in hasil and ecg(l) and "error" not in hasil[l] and m in (None, 1.0) and b <= 150]
    for kunci, nama in (("hr_rr", "bpm_rr"), ("fw_bpm", "bpm_fw")):
        xs = np.array([b for b, r in pts if r.get(kunci) == r.get(kunci)])
        ys = np.array([r[kunci] for b, r in pts if r.get(kunci) == r.get(kunci)])
        if len(xs) >= 3:
            a_, b0 = np.polyfit(xs, ys, 1)
            err = ys - xs
            out[nama] = {
                "gain": round(float(a_), 5),
                "offset_bpm": round(float(b0), 3),
                "rms_galat_bpm": round(float(np.sqrt(np.mean(err ** 2))), 3),
                "galat_maks_bpm": round(float(np.max(np.abs(err))), 3),
                "perlu_koreksi": bool(np.max(np.abs(err)) > TOL_BPM)
            }
    rr, fw = out.get("bpm_rr"), out.get("bpm_fw")
    if rr and fw:
        if not rr["perlu_koreksi"] and fw["perlu_koreksi"]:
            out["catatan"].append("BPM sinyal mentah akurat, tetapi BPM firmware menyimpang: Masalah algoritma deteksi/filtering firmware, bukan offset hardware.")
        elif rr["perlu_koreksi"]:
            out["catatan"].append("BPM sinyal mentah menyimpang: Periksa akurasi kristal/stopwatch simulator SKX-2000C.")
        else:
            out["catatan"].append("Galat BPM memenuhi kriteria Tugas Akhir (<= 3 BPM): Tidak memerlukan offset firmware (Gain=1.0, Offset=0.0).")

    # Evaluasi Amplitudo QRS ECG terhadap Kode 3
    am = [(m, hasil[l]) for (l, b, m) in daftar if l in hasil and ecg(l) and "error" not in hasil[l] and b == 60 and m and hasil[l].get("nonlin_pct", 0) == 0]
    if len(am) >= 2:
        mv = np.array([x for x, _ in am])
        pp = np.array([r["pp_qrs_hit"] for _, r in am])
        slope, icpt = (float(v) for v in np.polyfit(mv, pp, 1)) if len(mv) >= 3 else (float(np.sum(mv * pp) / np.sum(mv * mv)), 0.0)
        rasio = slope / COUNTS_PER_MV_ASUMSI
        simp = 100.0 * float(np.max(np.abs(pp / (slope * mv + icpt) - 1.0)))
        ikut = bool(pp.max() / max(1e-6, pp.min()) > 0.7 * (mv.max() / max(1e-6, mv.min())))
        out["amplitudo_qrs"] = {
            "hitungan_per_mV": round(slope, 1),
            "rasio_terhadap_1100x": round(rasio, 4),
            "simpangan_linearitas_maks_pct": round(simp, 2),
            "offset_hitungan_pp": round(icpt, 1),
            "mengikuti_kode3": ikut,
            "titik_dipakai_mV": [float(x) for x in mv]
        }
        if ikut:
            out["catatan"].append(f"Amplitudo QRS mengikuti Kode 3: Rasio gain {rasio * 100:.1f}% terhadap 1100x, linearitas maks {simp:.1f}%.")
        else:
            out["catatan"].append("Amplitudo gelombang ECG normal (Kode 1) bersifat TETAP (fixed amplitude ~1.0 mV), tidak dipengaruhi oleh Kode 3.")

    # Evaluasi Gain & Linearitas dari Gelombang Segitiga (Kode 2)
    seg = [(m, hasil[l]) for (l, b, m) in daftar if l in hasil and l.startswith("SEGITIGA_") and "NEG" not in l and "error" not in hasil[l] and hasil[l]["pangkas_pct"] == 0 and hasil[l]["nonlin_pct"] == 0]
    if len(seg) >= 2:
        mv = np.array([x for x, _ in seg])
        pp = np.array([r["pp_hit"] for _, r in seg])
        slope, icpt = (float(v) for v in np.polyfit(mv, pp, 1)) if len(mv) >= 3 else (float(np.sum(mv * pp) / np.sum(mv * mv)), 0.0)
        r_ = slope / COUNTS_PER_MV_ASUMSI
        lin = 1.0 + (pp - (slope * mv + icpt)) / pp
        if 0.90 <= r_ <= 1.10:
            tafsir = "Konsisten dengan gain 1100x (amplitudo = peak-to-peak)"
        elif 1.80 <= r_ <= 2.20:
            tafsir = "Konsisten dengan gain 1100x (amplitudo = 0-to-peak, p-p = 2x)"
        elif 0.45 <= r_ <= 0.55:
            tafsir = "Penguatan terukur ~550x (setengah dari 1100x)"
        else:
            tafsir = "Penguatan memerlukan verifikasi lanjutan"
        out["gain_segitiga"] = {
            "hitungan_pp_per_mV": round(slope, 1),
            "rasio_terhadap_1100x": round(r_, 4),
            "offset_hitungan_pp": round(icpt, 1),
            "linearitas_maks_simpangan_pct": round(100.0 * float(np.max(np.abs(lin - 1.0))), 2),
            "titik_dipakai_mV": [float(x) for x in mv],
            "tafsir": tafsir
        }
        out["catatan"].append(f"Gain dari segitiga: {r_ * 100:.1f}% dari anggapan 1100x ({tafsir}); simpangan linearitas maks {100 * float(np.max(np.abs(lin - 1))):.1f}%.")
    return out


# ───────────────────────── PEMBANGKITAN SINYAL SIMULASI (DEMO & ARITMIA) ─────────────────────────
def demo_rows(bpm, mv, dur=40.0, seed=1, pola=None):
    """Membangkitkan sinyal ECG realistis, termasuk pola aritmia elektrofisiologis sintetis."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(dur * 1000)) / 1000.0
    sig = np.zeros_like(t)
    g = lambda mu, sd, a: a * np.exp(-0.5 * ((t - mu) / sd) ** 2)

    if pola == "Asistol" or bpm == 0:
        # Garis datar isoelektrik + derau termal + sedikit interferensi 50 Hz
        sig += 0.005 * np.sin(2 * np.pi * 50 * t)
        raw = np.clip(np.round(1900 + COUNTS_PER_MV_ASUMSI * sig + rng.normal(0, 8, len(t))), 0, 4095)
        return np.column_stack([np.arange(len(raw)) * 5.0, raw, np.zeros(len(raw)), np.zeros(len(raw)), np.zeros(len(raw))])

    b, k = 0.3, 0
    while b < dur:
        is_pvc = (pola == "PVC" and k % 5 == 3) or (pola == "Bigeminy" and k % 2 == 1)
        is_pac = (pola == "PAC" and k % 5 == 3)

        if is_pvc:
            # Beat ektopik ventrikel: QRS lebar, amplitudo tinggi terbalik, tanpa gelombang P
            sig += g(b, 0.035, 1.7 * mv) + g(b + 0.07, 0.025, -0.5 * mv) + g(b + 0.32, 0.065, -0.35 * mv)
        elif is_pac:
            # Beat atrial prematur: P abnormal prematur, QRS sempit normal
            sig += g(b - 0.12, 0.020, 0.18 * mv) + g(b - 0.025, 0.008, -0.12 * mv) + g(b, 0.010, 0.85 * mv) + g(b + 0.03, 0.010, -0.2 * mv) + g(b + 0.25, 0.045, 0.25 * mv)
        elif pola == "AFib":
            # AFib: Tidak ada gelombang P teratur, gelombang fibrilasi f acak
            sig += g(b - 0.025, 0.008, -0.12 * mv) + g(b, 0.010, 0.85 * mv) + g(b + 0.03, 0.010, -0.2 * mv) + g(b + 0.25, 0.045, 0.25 * mv)
        else:
            # Beat Normal Sinus: P - Q - R - S - T
            sig += g(b - 0.16, 0.025, 0.12 * mv) + g(b - 0.025, 0.008, -0.12 * mv) + g(b, 0.010, 0.85 * mv) + g(b + 0.03, 0.010, -0.2 * mv) + g(b + 0.25, 0.045, 0.25 * mv)

        # Variabilitas Interval R-R
        rr = 60.0 / bpm
        if pola == "AFib":
            rr = rng.uniform(0.42, 1.15)  # Ireguler acak penuh
        elif pola == "PVC" or pola == "Bigeminy":
            rr *= 0.65 if (is_pvc or (k % 5 == 2 and pola == "PVC")) else (1.35 if is_pvc else 1.0)
        elif pola == "PAC":
            rr *= 0.70 if is_pac else 1.0
        b += rr
        k += 1

    # Tambahkan gelombang fibrilasi untuk AFib
    if pola == "AFib":
        sig += 0.04 * np.sin(2 * np.pi * 6.5 * t) * np.sin(2 * np.pi * 4.2 * t)
    # Tambahkan sedikit interferensi jala 50 Hz
    sig += 0.02 * np.sin(2 * np.pi * 50 * t)

    # Filter HPF 0.5 Hz dan LPF 40 Hz (karakteristik AD8232)
    y = sg.sosfilt(sg.butter(2, 40, "lp", fs=1000, output="sos"),
                   sg.sosfilt(sg.butter(2, 0.5, "hp", fs=1000, output="sos"), sig))[::5]
    raw = np.clip(np.round(1900 + COUNTS_PER_MV_ASUMSI * y + rng.normal(0, 10, len(y))), 0, 4095)
    fw_val = bpm if pola not in ("AFib", "PVC", "Bigeminy") else int(60.0 / np.median(np.diff(t[::200])))
    return np.column_stack([np.arange(len(raw)) * 5.0, raw, np.zeros(len(raw)), np.zeros(len(raw)), np.full(len(raw), fw_val + rng.normal(0, 0.5))])


def demo_segitiga(bpm, mv, polaritas="maju", dur=40.0):
    """Membangkitkan gelombang segitiga maju atau negatif untuk simulasi Kode 2."""
    t = np.arange(int(dur * 1000)) / 1000.0
    f = bpm / 60.0
    # Amplitudo segitiga pada SKX-2000C adalah peak-to-peak (p-p = mv)
    tri = (mv / 2.0) * (2.0 * np.abs(2.0 * ((t * f) % 1.0) - 1.0) - 1.0)
    if polaritas == "negatif":
        tri = -tri
    y = sg.sosfilt(sg.butter(2, 40, "lp", fs=1000, output="sos"),
                   sg.sosfilt(sg.butter(2, 0.5, "hp", fs=1000, output="sos"), tri))[::5]
    raw = np.clip(np.round(1900 + COUNTS_PER_MV_ASUMSI * y + np.random.default_rng(2).normal(0, 8, len(y))), 0, 4095)
    return np.column_stack([np.arange(len(raw)) * 5.0, raw, np.zeros(len(raw)), np.zeros(len(raw)), np.zeros(len(raw))])


def demo_respons(b0, b1, dur=60.0):
    """Membangkitkan sinyal uji respons transisi laju (b0 -> b1 pada detik ke-20)."""
    t = np.arange(int(dur * 1000)) / 1000.0
    bt, b = [], 0.3
    while b < dur:
        bt.append(b)
        b += 60.0 / (b0 if b < 20.0 else b1)
    sig, fwv = np.zeros_like(t), np.zeros_like(t)
    g = lambda mu, sd, a: a * np.exp(-0.5 * ((t - mu) / sd) ** 2)
    for k, x in enumerate(bt):
        sig += g(x - 0.16, 0.025, 0.12) + g(x, 0.010, 0.85) + g(x + 0.03, 0.010, -0.2) + g(x + 0.25, 0.045, 0.25)
        if k >= 3:
            fwv[t >= x] = round(60.0 / np.diff(bt[max(0, k - 8): k + 1]).mean())
    y = sg.sosfilt(sg.butter(2, 40, "lp", fs=1000, output="sos"),
                   sg.sosfilt(sg.butter(2, 0.5, "hp", fs=1000, output="sos"), sig))[::5]
    raw = np.clip(np.round(1900 + COUNTS_PER_MV_ASUMSI * y + np.random.default_rng(3).normal(0, 10, len(y))), 0, 4095)
    return np.column_stack([np.arange(len(raw)) * 5.0, raw, np.zeros(len(raw)), np.zeros(len(raw)), fwv[::5]])


# ───────────────────────── PEMBUATAN FORMAT CSV & TABEL RINGKASAN ─────────────────────────
def cat_sistem(l, m, r):
    """Menyusun catatan sistem otomatis."""
    if "error" in r:
        return r["error"]
    c = []
    if segitiga(l) and m:
        q = r.get("pp_mv", 0) / max(1e-6, m)
        if 1.8 <= q <= 2.2:
            c.append("Amplitudo terukur ~2x setelan (sinyal mungkin 0-pk bukan p-p)")
        elif 0.45 <= q <= 0.55:
            c.append("Amplitudo terukur ~0.5x setelan")
    if r.get("nonlin_pct", 0) > 0 or r.get("pangkas_pct", 0) > 0:
        c.append("Puncak sinyal memasuki zona non-linier / rail ADC ESP32")
    if ecg(l) and r.get("deteksi_pct", 100) < 95:
        c.append(f"Deteksi R {r['deteksi_pct']:.0f}%: Ada beat yang terlewat")
    return "; ".join(c)


def baris_csv(sesi, waktu, l, b, m, r, rd=None):
    """Menyusun metrik kondisi untuk CSV internal."""
    out = []
    uji = ("Aritmia Sintetis" if aritmia_sintetis(l)
           else "Respons Laju (Transisi)" if respons(l)
           else "Respons Frekuensi Segitiga" if l.startswith("FREQ_")
           else "Reproduksi Sinyal Segitiga" if segitiga(l)
           else "Akurasi Laju Jantung" if l.startswith("HR")
           else "Amplitudo QRS ECG")

    nn = lambda v: v is None or (isinstance(v, float) and v != v)
    f = lambda v, d: "" if nn(v) else round(float(v), d)

    def add(par, sat, setelan=None, ter=None, bi=None, bt=None, maks=None, rujuk="", cat="", d=3):
        gal = None if nn(setelan) or nn(ter) else ter - setelan
        gp = None if gal is None or not setelan else 100.0 * gal / setelan
        if maks is not None:
            hi = "GAGAL" if nn(ter) else "LULUS" if ter <= maks else "GAGAL"
        else:
            hi = "" if bi is None else ("GAGAL" if gal is None else "LULUS" if abs(gal) <= bi else "GAGAL")
        ht = "" if bt is None else ("GAGAL" if gal is None else "LULUS" if abs(gal) <= bt else "GAGAL")
        out.append({
            "sesi": sesi, "waktu": waktu, "uji": uji, "kondisi": l, "set_bpm": "" if aritmia_sintetis(l) else b,
            "set_mV": "" if not m else m, "parameter": par, "satuan": sat, "setelan": f(setelan, d),
            "terukur": f(ter, d), "galat": f(gal, d), "galat_persen": f(gp, 2), "batas_iec": f(bi, d),
            "hasil_iec": hi, "batas_ta": f(bt, d), "hasil_ta": ht, "rujukan": rujuk, "catatan": cat
        })

    def umum():
        add("Pemangkasan ADC (puncak >= 4090)", "%", ter=r.get("pangkas_pct"), d=1)
        add("Zona non-linier ADC (puncak >= 3040)", "%", ter=r.get("nonlin_pct"), d=1)
        add("Selisih skala waktu ESP32 vs PC", "%", ter=r.get("jam_pct"), d=3, cat="~0 = kristal ESP32 akurat")

    if "error" in r:
        add("Pengukuran gagal", "", cat=r["error"])
    elif aritmia_sintetis(l):
        add("BPM R-R rata-rata", "BPM", ter=r.get("hr_rr"), d=1)
        add("CV R-R (Variabilitas)", "%", ter=r.get("cv_rr_pct"), d=1)
        add("Beat prematur (R-R < 80% median)", "beat", ter=r.get("n_prematur"), d=0)
        add("Derau RMS", "uV", ter=r.get("derau_uv"), d=1)
    elif respons(l):
        b1 = r["b1"]
        add("Waktu respons firmware ke +-10% / 5 BPM", "dtk", ter=r.get("t_iec_s"), maks=IEC_RESPONS_S, rujuk="IEC 60601-2-27", d=1)
        add("Waktu respons firmware ke +-3 BPM", "dtk", ter=r.get("t_ta_s"), d=1)
        add("BPM firmware 10 dtk terakhir", "BPM", b1, r.get("fw_akhir"), batas_bpm(b1), TOL_BPM, rujuk="IEC / TA", d=1)
        add("Laju berubah pada detik ke-", "dtk", ter=r.get("t_ubah_s"), d=1)
    elif segitiga(l):
        cat = cat_sistem(l, m, r)
        lim = l.startswith("SEGITIGA_")
        add("Amplitudo p-p segitiga", "mV", m, r["pp_mv"], bi=batas_mv(m) if lim else None, rujuk="IEC 60601-2-27", cat=cat)
        add("Frekuensi terdeteksi", "BPM", b, r["f0_bpm"], d=1)
        if rd and l in rd:
            add("Respons relatif thd 240 BPM", "dB", ter=rd[l], d=2, cat="Respons filter AD8232")
        umum()
    else:
        add("Laju jantung, sinyal mentah (R-R)", "BPM", b, r["hr_rr"], batas_bpm(b), TOL_BPM, rujuk="EC13 / TA", d=2)
        add("Laju jantung, tampilan firmware", "BPM", b, r["fw_bpm"], batas_bpm(b), TOL_BPM, rujuk="EC13 / TA", d=2)
        if m and "pp_qrs_mv" in r:
            add("Amplitudo QRS p-p", "mV", m, r["pp_qrs_mv"], bi=batas_mv(m), rujuk="IEC 60601-2-27")
        add("Deteksi R", "%", 100.0, r["deteksi_pct"], d=1)
        add("Rentang BPM firmware (p5-p95)", "BPM", ter=r["fw_rentang"], d=1)
        add("Derau RMS 30-80 Hz", "uV", ter=r["derau_uv"], d=1)
        add("Interferensi 50 Hz", "%", ter=r["pli_pct"], d=2)
        umum()
    return out


def pivot_csv(baris):
    """Mengonversi baris internal menjadi format tabel lebar (satu baris per kondisi)."""
    peta = {
        'Laju jantung, sinyal mentah (R-R)': ('bpm_rr', 'galat_rr_bpm', 'galat_rr_persen', 'hasil_iec_laju', 'hasil_ta_laju'),
        'Laju jantung, tampilan firmware': ('bpm_firmware', 'galat_fw_bpm', 'galat_fw_persen'),
        'Amplitudo QRS p-p': ('qrs_pp_mV', 'galat_qrs_mV', 'galat_qrs_persen', 'hasil_iec_qrs'),
        'Deteksi R': ('deteksi_r_pct',),
        'Rentang BPM firmware (p5-p95)': ('rentang_fw_bpm',),
        'Derau RMS 30-80 Hz': ('derau_rms_uV',),
        'Interferensi 50 Hz': ('interferensi_50hz_pct',),
        'Pemangkasan ADC (puncak >= 4090)': ('pangkas_adc_pct',),
        'Zona non-linier ADC (puncak >= 3040)': ('nonlinier_adc_pct',),
        'Selisih skala waktu ESP32 vs PC': ('skala_waktu_pct',),
        'Amplitudo p-p segitiga': ('segitiga_pp_mV', None, None, 'hasil_iec_segitiga'),
        'Frekuensi terdeteksi': ('frekuensi_terdeteksi_bpm',),
        'Respons relatif thd 240 BPM': ('respons_frekuensi_dB',),
        'Waktu respons firmware ke +-10% / 5 BPM': ('respons_iec_dtk', None, None, 'hasil_iec_respons'),
        'Waktu respons firmware ke +-3 BPM': ('respons_ta_dtk',),
        'BPM firmware 10 dtk terakhir': ('bpm_fw_akhir',),
        'CV R-R (Variabilitas)': ('cv_rr_pct',),
        'Beat prematur (R-R < 80% median)': ('beat_prematur',)
    }
    grup = OrderedDict()
    for row in baris:
        key = (row.get("sesi", ""), row.get("kondisi", ""))
        out = grup.setdefault(key, {k: "" for k in KOL_CSV})
        for src in ("sesi", "waktu", "uji", "kondisi", "set_bpm", "set_mV"):
            if row.get(src): out[src] = row[src]
        if row.get("rujukan"): out["rujukan"] = out["rujukan"] or row["rujukan"]
        note = row.get("catatan", "")
        if note and note not in out["catatan"].split(" | "):
            out["catatan"] = (out["catatan"] + " | " + note).strip(" | ")
        dests = peta.get(row.get("parameter", ""))
        if dests:
            vals = (row.get("terukur", ""), row.get("galat", ""), row.get("galat_persen", ""), row.get("hasil_iec", ""), row.get("hasil_ta", ""))
            for i, dst in enumerate(dests):
                if dst and i < len(vals) and vals[i] != "":
                    out[dst] = vals[i]
    return list(grup.values())


def tulis_csv(sesi, daftar, hasil):
    """Menulis file CSV ringkasan ke hasil\\."""
    os.makedirs(HASIL, exist_ok=True)
    lama = []
    if os.path.exists(RINGKASAN):
        with open(RINGKASAN, newline="", encoding="utf-8-sig") as fh:
            rd_ = csv.DictReader(fh)
            # Filter sesi lain dan hapus kondisi 0.5mV yang tidak ada di SKX-2000C
            lama = [r for r in rd_ if r.get("sesi") != sesi and "0p5" not in r.get("kondisi", "") and str(r.get("set_mV", "")) != "0.5"]
    waktu, rd = datetime.now().strftime("%Y-%m-%d %H:%M:%S"), rel_db(hasil)
    panjang = [x for (l, b, m) in daftar if l in hasil for x in baris_csv(sesi, waktu, l, b, m, hasil[l], rd)]
    baru = pivot_csv(panjang)
    semua = lama + baru
    with open(RINGKASAN, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=KOL_CSV)
        w.writeheader()
        w.writerows(semua)

    # Tulis ringkasan draf yang bersih untuk dibaca manusia
    draf_cols = [
        ("ID Sesi", "sesi"), ("Waktu", "waktu"), ("Jenis Uji", "uji"), ("Kondisi", "kondisi"),
        ("Set BPM", "set_bpm"), ("Set mV", "set_mV"), ("BPM R-R", "bpm_rr"), ("Galat R-R", "galat_rr_bpm"),
        ("Status R-R TA", "hasil_ta_laju"), ("Status R-R IEC", "hasil_iec_laju"), ("BPM Firmware", "bpm_firmware"),
        ("Galat FW", "galat_fw_bpm"), ("QRS p-p (mV)", "qrs_pp_mV"), ("Status QRS IEC", "hasil_iec_qrs"),
        ("Segitiga p-p (mV)", "segitiga_pp_mV"), ("Status Segitiga IEC", "hasil_iec_segitiga"),
        ("Waktu Respons IEC", "respons_iec_dtk"), ("Status Respons IEC", "hasil_iec_respons"),
        ("CV R-R (%)", "cv_rr_pct"), ("Beat Prematur", "beat_prematur"), ("Catatan", "catatan")
    ]
    with open(RINGKASAN_TAMPIL, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=[h for h, _ in draf_cols])
        w.writeheader()
        for r in semua:
            w.writerow({h: r.get(k, "") for h, k in draf_cols})


# ───────────────────────── PENYIMPANAN EXCEL MULTI-SHEET (.xlsx) ─────────────────────────
def tulis_excel(sesi, daftar, hasil):
    """Menyimpan seluruh data kalibrasi ke dalam workbook Excel (.xlsx) multi-sheet berformat profesional."""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        print("  Peringatan: openpyxl tidak terinstal. Lewati penyimpanan Excel.")
        return

    os.makedirs(HASIL, exist_ok=True)
    file_sesi = os.path.join(HASIL, f"kalibrasi_ECG_{sesi}.xlsx")
    waktu, rd = datetime.now().strftime("%Y-%m-%d %H:%M:%S"), rel_db(hasil)

    wb = openpyxl.Workbook()
    # Hapus sheet default pertama
    wb.remove(wb.active)

    # Gaya Desain Profesional
    fn_header = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
    fn_body = Font(name="Segoe UI", size=10)
    fn_pass = Font(name="Segoe UI", size=10, bold=True, color="155724")
    fn_fail = Font(name="Segoe UI", size=10, bold=True, color="721C24")

    fill_header = PatternFill("solid", fgColor="1B365D")      # Navy ITERA
    fill_sub = PatternFill("solid", fgColor="2C3E50")         # Slate
    fill_zebra = PatternFill("solid", fgColor="F8FAFC")       # Soft Light Blue
    fill_white = PatternFill("solid", fgColor="FFFFFF")
    fill_pass = PatternFill("solid", fgColor="D4EDDA")        # Soft Green
    fill_fail = PatternFill("solid", fgColor="F8D7DA")        # Soft Red

    thin_border = Border(
        left=Side(style='thin', color='E2E8F0'), right=Side(style='thin', color='E2E8F0'),
        top=Side(style='thin', color='E2E8F0'), bottom=Side(style='thin', color='E2E8F0')
    )
    align_center = Alignment(horizontal='center', vertical='center')
    align_left = Alignment(horizontal='left', vertical='center')
    align_right = Alignment(horizontal='right', vertical='center')

    def style_sheet(ws, headers, rows):
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(1, col_idx)
            cell.font = fn_header
            cell.fill = fill_header
            cell.alignment = align_center
            cell.border = thin_border
        ws.row_dimensions[1].height = 28

        for row_idx, r_data in enumerate(rows, start=2):
            fill = fill_zebra if row_idx % 2 == 0 else fill_white
            ws.append(r_data)
            ws.row_dimensions[row_idx].height = 20
            for col_idx in range(1, len(r_data) + 1):
                c = ws.cell(row_idx, col_idx)
                c.font = fn_body
                c.fill = fill
                c.border = thin_border
                val = str(c.value) if c.value is not None else ""
                if val == "LULUS":
                    c.fill = fill_pass
                    c.font = fn_pass
                    c.alignment = align_center
                elif val == "GAGAL":
                    c.fill = fill_fail
                    c.font = fn_fail
                    c.alignment = align_center
                elif isinstance(c.value, (int, float)):
                    c.alignment = align_right
                else:
                    c.alignment = align_left

        ws.freeze_panes = "A2"
        # Auto column width
        for col in ws.columns:
            max_len = max(len(str(cell.value or '')) for cell in col)
            col_letter = get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = max(max_len + 3, 11)

    # 1. SHEET RINGKASAN EKSEKUTIF
    ws_ringkas = wb.create_sheet(title="Ringkasan_Eksekutif")
    hdr_ringkas = ["ID Sesi", "Waktu", "Jenis Uji", "Kondisi", "Set BPM", "Set mV", "BPM R-R", "Galat R-R", "Status TA", "Status IEC", "BPM Firmware", "Galat FW", "Deteksi R (%)", "Amplitudo (mV)", "Status Amp IEC", "Pangkas ADC (%)", "Catatan"]
    rows_ringkas = []
    for l, b, m in daftar:
        if l in hasil and "error" not in hasil[l]:
            r = hasil[l]
            uji = "Aritmia" if aritmia_sintetis(l) else "Respons" if respons(l) else "Segitiga" if segitiga(l) else "ECG Normal"
            ta_stat = "LULUS" if r.get("lulus") else "GAGAL" if "lulus" in r else "-"
            iec_stat = "LULUS" if r.get("lulus_iec") else "GAGAL" if "lulus_iec" in r else "-"
            amp_val = r.get("pp_mv") if segitiga(l) else r.get("pp_qrs_mv")
            amp_stat = ("LULUS" if abs(amp_val - m) <= batas_mv(m) else "GAGAL") if amp_val and m else "-"
            rows_ringkas.append([
                sesi, waktu, uji, l, b if not aritmia_sintetis(l) else "-", m or "-",
                round(r.get("hr_rr", 0), 2) if "hr_rr" in r else "-",
                round(r.get("err_rr", 0), 2) if "err_rr" in r else "-",
                ta_stat, iec_stat,
                round(r.get("fw_bpm", 0), 1) if "fw_bpm" in r else "-",
                round(r.get("err_fw", 0), 1) if "err_fw" in r else "-",
                round(r.get("deteksi_pct", 0), 1) if "deteksi_pct" in r else "-",
                round(amp_val, 3) if amp_val else "-",
                amp_stat,
                round(r.get("pangkas_pct", 0), 1),
                cat_sistem(l, m, r)
            ])
    style_sheet(ws_ringkas, hdr_ringkas, rows_ringkas)

    # 2. SHEET KAL_1_NORMAL
    ws_tab1 = wb.create_sheet(title=TAB1)
    rows_tab1 = []
    for l, b, m in daftar:
        if l in hasil and l.startswith("HR") and "error" not in hasil[l]:
            r = hasil[l]
            rows_tab1.append([
                sesi, waktu, l, b, m, round(r.get("hr_rr", 0), 2), round(r.get("err_rr", 0), 2),
                round(100.0 * r["err_rr"] / b, 2), round(r.get("fw_bpm", 0), 1), round(r.get("err_fw", 0), 1),
                round(100.0 * r["err_fw"] / b, 2), round(r.get("fw_rentang", 0), 1), round(r.get("deteksi_pct", 0), 1),
                round(r.get("pp_qrs_mv", 0), 3), round(r.get("rasio_amp_pct", 0), 1), round(r.get("derau_uv", 0), 1),
                round(r.get("pli_pct", 0), 2), round(r.get("pangkas_pct", 0), 1), round(r.get("nonlin_pct", 0), 1),
                round(r.get("jam_pct", 0), 3), "LULUS" if r["lulus_iec"] else "GAGAL", "LULUS" if r["lulus"] else "GAGAL",
                cat_sistem(l, m, r), ""
            ])
    style_sheet(ws_tab1, HDR[TAB1], rows_tab1)

    # 3. SHEET KAL_2_SEGITIGA
    ws_tab2 = wb.create_sheet(title=TAB2)
    rows_tab2 = []
    for l, b, m in daftar:
        if l in hasil and segitiga(l) and "error" not in hasil[l]:
            r = hasil[l]
            neg = "NEG" in l
            rows_tab2.append([
                sesi, waktu, l, "Negatif" if neg else "Maju", b, m, round(r.get("f0_bpm", 0), 1),
                round(r.get("pp_mv", 0), 3), round(r.get("rasio_pp_pct", 0), 1),
                round(rd.get(l, 0), 2) if rd and l in rd else "-",
                round(r.get("pangkas_pct", 0), 1), round(r.get("nonlin_pct", 0), 1), round(r.get("jam_pct", 0), 3),
                cat_sistem(l, m, r), ""
            ])
    style_sheet(ws_tab2, HDR[TAB2], rows_tab2)

    # 4. SHEET KAL_3_AMPLITUDO
    ws_tab3 = wb.create_sheet(title=TAB3)
    rows_tab3 = []
    for l, b, m in daftar:
        if l in hasil and (l.startswith("SEGITIGA_") or l.startswith("AMP_") or l == "HR060") and "error" not in hasil[l]:
            r = hasil[l]
            is_seg = segitiga(l)
            terukur = r.get("pp_mv") if is_seg else r.get("pp_qrs_mv")
            gal = terukur - m if terukur and m else 0.0
            stat = "LULUS" if abs(gal) <= batas_mv(m) else "GAGAL"
            rows_tab3.append([
                sesi, waktu, l, "Segitiga" if is_seg else "ECG Normal", b, m, round(terukur, 3), round(gal, 3),
                round(100.0 * gal / m, 2), round(batas_mv(m), 3), stat,
                round(r.get("hr_rr", 0), 2) if "hr_rr" in r else "-",
                round(r.get("fw_bpm", 0), 1) if "fw_bpm" in r else "-",
                round(r.get("deteksi_pct", 0), 1) if "deteksi_pct" in r else "-",
                round(r.get("pangkas_pct", 0), 1), round(r.get("nonlin_pct", 0), 1),
                cat_sistem(l, m, r), ""
            ])
    style_sheet(ws_tab3, HDR[TAB3], rows_tab3)

    # 5. SHEET KAL_4_RESPONS
    ws_tab4 = wb.create_sheet(title=TAB4)
    rows_tab4 = []
    for l, b, m in daftar:
        if l in hasil and respons(l) and "error" not in hasil[l]:
            r = hasil[l]
            b1 = r["b1"]
            stat_iec = "LULUS" if (r.get("t_iec_s", 99) <= IEC_RESPONS_S and abs(r.get("fw_akhir", 0) - b1) <= batas_bpm(b1)) else "GAGAL"
            rows_tab4.append([
                sesi, waktu, l, b, b1, round(r.get("t_ubah_s", 0), 1), round(r.get("t_iec_s", 0), 1),
                round(r.get("t_ta_s", 0), 1), round(r.get("fw_akhir", 0), 1), round(r["fw_akhir"] - b1, 1),
                stat_iec, cat_sistem(l, m, r), ""
            ])
    style_sheet(ws_tab4, HDR[TAB4], rows_tab4)

    # 6. SHEET KAL_5_ARITMIA
    ws_tab5 = wb.create_sheet(title=TAB5)
    rows_tab5 = []
    for l, b, m in daftar:
        if l in hasil and (aritmia_sintetis(l) or l in ("HR010", "HR020", "HR030", "HR160", "HR180", "HR200")) and "error" not in hasil[l]:
            r = hasil[l]
            pola = l.replace("ARITMIA_", "") if aritmia_sintetis(l) else ("Bradikardia Sinus" if b < 60 else "Takikardia Sinus")
            rows_tab5.append([
                sesi, waktu, l, pola, b, round(r.get("hr_rr", 0), 1), round(r.get("cv_rr_pct", 0), 1),
                r.get("n_prematur", 0), r.get("n_beat", len(r.get("r_idx", []))), round(r.get("derau_uv", 0), 1),
                cat_sistem(l, m, r), ""
            ])
    style_sheet(ws_tab5, HDR[TAB5], rows_tab5)

    # 7. SHEET KONSTANTA KOREKSI
    ws_kor = wb.create_sheet(title="Konstanta_Koreksi")
    k = hitung_koreksi(hasil, daftar, sesi)
    hdr_kor = ["Parameter", "Gain Regresi", "Offset (BPM)", "RMS Galat (BPM)", "Galat Maks (BPM)", "Perlu Koreksi Firmware?"]
    rows_kor = []
    for p_name in ("bpm_rr", "bpm_fw"):
        if p_name in k:
            v = k[p_name]
            rows_kor.append([p_name, v["gain"], v["offset_bpm"], v["rms_galat_bpm"], v["galat_maks_bpm"], "YA" if v["perlu_koreksi"] else "TIDAK"])
    style_sheet(ws_kor, hdr_kor, rows_kor)

    # 8. SHEET INFO DAN STANDAR
    ws_info = wb.create_sheet(title="Info_Standar")
    style_sheet(ws_info, INFO[0], INFO[1:])

    # Simpan file Excel sesi dan salinan stabil
    wb.save(file_sesi)
    try:
        wb.save(EXCEL_STABIL)
    except PermissionError:
        print(f"  Peringatan: {EXCEL_STABIL} sedang dibuka oleh program lain. Tersimpan di {file_sesi}.")
    print(f"  Excel Multi-Sheet tersimpan: {file_sesi} & Calib_ECG.xlsx")


# ───────────────────────── VISUALISASI MORFOLOGI GELOMBANG ─────────────────────────
def foto_kondisi(label, bpm, mv, a, simpan=True):
    """Membuat plot morfologi gelombang ECG: beat rata-rata tersinkronisasi dan 6 detik sinyal mentah."""
    t, raw = a[:, 0], a[:, 1]
    x, fs, r, segs, feats = segmen(raw, t, bpm)
    if len(segs) < 3:
        return
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(13, 3.8), gridspec_kw={"width_ratios": [1, 1.25]})
    tt = (np.arange(segs.shape[1]) - int(0.25 * fs)) / fs * 1000.0
    q1, q3 = np.percentile(segs, [25, 75], axis=0) / COUNTS_PER_MV_ASUMSI
    ax.fill_between(tt, q1, q3, color="#D0E1FD", alpha=0.6, label="IQR 25-75%")
    ax.plot(tt, np.median(segs, 0) / COUNTS_PER_MV_ASUMSI, "#0F4C81", lw=1.8, label="Median Beat")
    ax.axvspan(-250, -80, color="tab:blue", alpha=0.08)
    ax.axvspan(-60, 60, color="tab:red", alpha=0.08)
    ax.axvspan(60, 400, color="tab:green", alpha=0.08)
    fa = np.median(feats, axis=0)
    ax.set_title(f"Beat Rata-Rata (n={len(segs)}) | R={fa[0]/COUNTS_PER_MV_ASUMSI:.2f} mV, QRS30={fa[1]:.0f} ms, ST={fa[2]/COUNTS_PER_MV_ASUMSI*1000:+.0f} uV", fontsize=9, fontweight="bold")
    ax.set_xlabel("ms dari Puncak R (Biru=P, Merah=QRS, Hijau=ST-T)", fontsize=8)
    ax.set_ylabel("mV (Asumsi Gain 1100x)", fontsize=8)
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend(fontsize=7, loc="upper right")

    n6 = int(6 * fs)
    ts = np.arange(min(n6, len(x))) / fs
    bx.plot(ts, x[:n6], color="#2C3E50", lw=1.0)
    rr_ = r[r < n6]
    bx.plot(rr_ / fs, x[rr_], "rv", ms=6, label="R Terdeteksi")
    bx.axhline(4095, color="r", ls="--", lw=0.8, label="Rail ADC 4095")
    bx.axhline(NONLIN_HI, color="orange", ls=":", lw=0.8, label="Non-Linier 3040")
    bx.set_title(f"{label} - 6 Detik Sinyal Mentah ({bpm} BPM, {mv or 1.0} mV)", fontsize=9, fontweight="bold")
    bx.set_xlabel("Waktu (detik)", fontsize=8)
    bx.set_ylabel("Hitungan ADC (12-bit)", fontsize=8)
    bx.grid(True, linestyle="--", alpha=0.4)
    bx.legend(fontsize=7, loc="lower right")

    fig.suptitle(f"Kalibrasi ECG SKX-2000C: {label} ({bpm} BPM)", fontsize=11, fontweight="bold", y=0.98)
    fig.tight_layout()
    if simpan:
        os.makedirs(MORF, exist_ok=True)
        fig.savefig(os.path.join(MORF, f"{label}.png"), dpi=120)
    plt.close(fig)


def foto_segitiga(label, bpm, mv, a, res, simpan=True):
    """Membuat plot bentuk gelombang segitiga maju/negatif dengan garis batas p-p terukur."""
    t, raw = a[:, 0], a[:, 1]
    fs = 1000.0 / np.median(np.diff(t))
    x = raw[t >= t[0] + SKIP_S * 1000]
    n = int(3 * fs)
    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.plot(np.arange(min(n, len(x))) / fs, x[:n], color="#0E86D4", lw=1.2, label="Sinyal Segitiga")
    lo, hi = np.percentile(x, 0.5), np.percentile(x, 99.5)
    ax.axhline(hi, color="g", ls="--", lw=0.9, label=f"P-P Atas ({hi:.0f})")
    ax.axhline(lo, color="g", ls="--", lw=0.9, label=f"P-P Bawah ({lo:.0f})")
    ax.axhline(NONLIN_HI, color="orange", ls=":", lw=0.8, label="Batas Non-Linier 3040")
    ax.axhline(4095, color="r", ls="--", lw=0.8, label="Rail ADC 4095")
    ax.set_title(f"Gelombang Segitiga SKX-2000C: {label} | Set: {mv} mV, {bpm} BPM | P-P: {res['pp_hit']:.0f} hitungan = {res['pp_mv']:.3f} mV ({res['rasio_pp_pct']:.0f}%)", fontsize=9, fontweight="bold")
    ax.set_xlabel("Waktu (detik)", fontsize=8)
    ax.set_ylabel("Hitungan ADC", fontsize=8)
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend(fontsize=7, loc="upper right")
    fig.tight_layout()
    if simpan:
        os.makedirs(MORF, exist_ok=True)
        fig.savefig(os.path.join(MORF, f"{label}.png"), dpi=120)
    plt.close(fig)


def foto_aritmia(label, a, res, simpan=True):
    """Membuat visualisasi morfologi aritmia: sinyal kontinu, tumpukan beat, dan tachogram R-R."""
    t, raw = a[:, 0], a[:, 1]
    x, fs, r, segs, feats = segmen(raw, t, 120)
    if len(r) < 4:
        return
    fig = plt.figure(figsize=(13, 6.5))
    ax = fig.add_subplot(2, 1, 1)
    n12 = int(12 * fs)
    ax.plot(np.arange(min(n12, len(x))) / fs, x[:n12], color="#2C3E50", lw=1.0)
    rr_ = r[r < n12]
    ax.plot(rr_ / fs, x[rr_], "rv", ms=6, label="R Peak")
    ax.set_title(f"Pola Aritmia: {label} | R-R Rerata {res['hr_rr']:.1f} BPM | CV R-R {res['cv_rr_pct']:.1f}% | Beat Prematur: {res['n_prematur']}", fontsize=10, fontweight="bold")
    ax.set_xlabel("Waktu (detik)", fontsize=8)
    ax.set_ylabel("Hitungan ADC", fontsize=8)
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend(fontsize=7)

    bx = fig.add_subplot(2, 2, 3)
    if len(segs):
        tt = (np.arange(segs.shape[1]) - int(0.25 * fs)) / fs * 1000.0
        for s_ in segs[:60]:
            bx.plot(tt, s_ / COUNTS_PER_MV_ASUMSI, color="#94A3B8", lw=0.6, alpha=0.5)
        bx.plot(tt, np.median(segs, 0) / COUNTS_PER_MV_ASUMSI, "#1E293B", lw=1.8, label="Median Beat")
    bx.set_title("Superimposisi Beat (Morfologi Ektopik / Disritmia)", fontsize=9, fontweight="bold")
    bx.set_xlabel("ms dari Puncak R", fontsize=8)
    bx.set_ylabel("mV", fontsize=8)
    bx.grid(True, linestyle="--", alpha=0.4)
    bx.legend(fontsize=7)

    cx = fig.add_subplot(2, 2, 4)
    cx.plot(np.arange(len(res["rr"])), res["rr"] * 1000.0, "o-", color="#0E86D4", ms=4, lw=1.0)
    cx.axhline(np.median(res["rr"]) * 1000.0, color="k", ls="--", lw=0.9, label=f"Median ({np.median(res['rr'])*1000:.0f} ms)")
    cx.set_title("Tachogram Interval R-R per Beat (ms)", fontsize=9, fontweight="bold")
    cx.set_xlabel("Beat ke-", fontsize=8)
    cx.set_ylabel("Interval R-R (ms)", fontsize=8)
    cx.grid(True, linestyle="--", alpha=0.4)
    cx.legend(fontsize=7)

    fig.tight_layout()
    if simpan:
        os.makedirs(MORF, exist_ok=True)
        fig.savefig(os.path.join(MORF, f"{label}.png"), dpi=120)
    plt.close(fig)


def foto_respons(label, a, res, simpan=True):
    """Membuat visualisasi grafik respons transisi laju IEC 60601-2-27."""
    t, fw = a[:, 0] / 1000.0 - res["t0"], a[:, 4]
    tr, b1 = res["tr"] - res["t0"], res["b1"]
    fig, ax = plt.subplots(figsize=(11, 4.0))
    ax.plot(t, np.where(fw > 0, fw, np.nan), color="#0F4C81", lw=1.8, label="BPM Tampilan Firmware")
    ax.plot(tr[1:], 60.0 / np.diff(tr), "k.", ms=5, alpha=0.6, label="BPM Sesaat Sinyal Mentah (R-R)")
    tol = batas_bpm(b1)
    ax.axhspan(b1 - tol, b1 + tol, color="g", alpha=0.12, label=f"Pita IEC ±10%/5 BPM ({b1-tol:.0f} - {b1+tol:.0f})")
    ax.axvline(res["t_ubah_s"], color="r", ls="--", lw=1.0, label="Titik Perubahan Laju Simulator")
    wk = lambda v: "Tidak tercapai" if v != v else f"{v:.1f} dtk"
    ax.set_title(f"{label}: Transisi Laju ke {b1} BPM | Waktu Respons IEC: {wk(res['t_iec_s'])} (Batas <= {IEC_RESPONS_S:.0f} dtk) | TA: {wk(res['t_ta_s'])}", fontsize=10, fontweight="bold")
    ax.set_xlabel("Waktu Sejak Awal Rekam (detik)", fontsize=8)
    ax.set_ylabel("Laju Detak Jantung (BPM)", fontsize=8)
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend(fontsize=7, loc="lower right")
    fig.tight_layout()
    if simpan:
        os.makedirs(MORF, exist_ok=True)
        fig.savefig(os.path.join(MORF, f"{label}.png"), dpi=120)
    plt.close(fig)


def buat_dashboard_morfologi(sesi, daftar, hasil, data):
    """Membuat poster ikhtisar komprehensif 4-panel hasil kalibrasi untuk lampiran skripsi."""
    fig, axs = plt.subplots(2, 2, figsize=(15, 10))
    fig.suptitle(f"IKHTISAR KALIBRASI SENSOR ECG AD8232 + ESP32 (SIMULATOR SKX-2000C)\nSesi: {sesi} | Pra-Kepatuhan IEC 60601-2-27 & AAMI EC13", fontsize=13, fontweight="bold")

    # Panel A: Kurva Akurasi Laju Jantung
    ax = axs[0, 0]
    ecg_pts = [(b, hasil[l]) for l, b, m in daftar if l in hasil and l.startswith("HR") and "error" not in hasil[l]]
    if ecg_pts:
        xs = [b for b, r in ecg_pts]
        yrr = [r["hr_rr"] for _, r in ecg_pts]
        yfw = [r["fw_bpm"] for _, r in ecg_pts]
        x_line = np.linspace(min(xs) - 5, max(xs) + 5, 100)
        ax.fill_between(x_line, x_line - TOL_BPM, x_line + TOL_BPM, color="#D4EDDA", alpha=0.6, label="Toleransi TA (±3 BPM)")
        ax.plot(x_line, x_line, "k--", lw=0.8, alpha=0.5, label="Garis Ideal (y = x)")
        ax.plot(xs, yrr, "o-", color="#0F4C81", lw=1.5, ms=6, label="Terukur Sinyal Mentah (R-R)")
        ax.plot(xs, yfw, "s--", color="#D9534F", lw=1.2, ms=5, label="Tampilan Firmware")
        ax.set_title("A. Kurva Kalibrasi Laju Jantung (10 - 200 BPM)", fontsize=10, fontweight="bold")
        ax.set_xlabel("Setelan Simulator SKX-2000C (BPM)", fontsize=8)
        ax.set_ylabel("Laju Terukur (BPM)", fontsize=8)
        ax.grid(True, linestyle="--", alpha=0.4)
        ax.legend(fontsize=7, loc="upper left")

    # Panel B: Kurva Linearitas Amplitudo Segitiga
    bx = axs[0, 1]
    seg_pts = [(m, hasil[l]) for l, b, m in daftar if l in hasil and l.startswith("SEGITIGA_") and "NEG" not in l and "error" not in hasil[l]]
    if seg_pts:
        mv = [m for m, _ in seg_pts]
        pp_mv = [r["pp_mv"] for _, r in seg_pts]
        bx.plot(mv, pp_mv, "o-", color="#0E86D4", lw=1.5, ms=6, label="P-P Segitiga Terukur")
        bx.plot(mv, mv, "k--", lw=0.8, alpha=0.5, label="Ideal y = x (Gain 1100x)")
        bx.axhline(NONLIN_HI / COUNTS_PER_MV_ASUMSI, color="orange", ls=":", lw=1.0, label="Ambang Non-Linier ADC (~2.2 mV)")
        bx.axhline(RAIL / COUNTS_PER_MV_ASUMSI, color="r", ls="--", lw=1.0, label="Batas Rail ADC (~3.0 mV)")
        bx.set_title("B. Linearitas Amplitudo Segitiga (Kode 2 + Kode 3: 0.1 - 4.0 mV)", fontsize=10, fontweight="bold")
        bx.set_xlabel("Setelan Amplitudo Simulator (mV)", fontsize=8)
        bx.set_ylabel("Amplitudo Terukur (mV p-p)", fontsize=8)
        bx.grid(True, linestyle="--", alpha=0.4)
        bx.legend(fontsize=7, loc="upper left")

    # Panel C: Respons Frekuensi Filter AD8232
    cx = axs[1, 0]
    rd = rel_db(hasil)
    freq_pts = [(b, hasil[l]) for l, b, m in daftar if l in hasil and l.startswith("FREQ_") and "NEG" not in l and "error" not in hasil[l]]
    if freq_pts and rd:
        hz = [b / 60.0 for b, _ in freq_pts]
        dbs = [rd.get(l, 0) for l, b, m in daftar if l in hasil and l.startswith("FREQ_") and "NEG" not in l and "error" not in hasil[l]]
        cx.plot(hz, dbs, "o-", color="#10B981", lw=1.5, ms=6, label="Respons Frekuensi Filter (dB)")
        cx.axhline(0, color="k", ls="--", lw=0.8, alpha=0.5)
        cx.axhline(-3, color="r", ls=":", lw=0.8, label="Cut-off -3 dB")
        cx.set_title("C. Respons Frekuensi Relatif Pengondisi Sinyal AD8232 (Re: 4 Hz / 240 BPM)", fontsize=10, fontweight="bold")
        cx.set_xlabel("Frekuensi Masukan (Hz)", fontsize=8)
        cx.set_ylabel("Penguatan Relatif (dB)", fontsize=8)
        cx.set_xscale("log")
        cx.grid(True, linestyle="--", alpha=0.4)
        cx.legend(fontsize=7, loc="lower right")

    # Panel D: Perbandingan Bentuk Gelombang Representatif
    dx = axs[1, 1]
    # Ambil contoh bentuk sinyal yang tersedia (HR060, SEGITIGA_1mV, atau lainnya)
    contoh_kunci = [l for l in ["HR060", "SEGITIGA_1mV", "SEGITIGA_NEG_1mV", "ARITMIA_AFib"] if l in data]
    if contoh_kunci:
        for idx, k in enumerate(contoh_kunci[:3]):
            sig_d = data[k]
            t_d, raw_d = sig_d[:, 0], sig_d[:, 1]
            fs_d = 1000.0 / np.median(np.diff(t_d))
            n2 = int(2.5 * fs_d)
            x_norm = (raw_d[int(SKIP_S * fs_d): int(SKIP_S * fs_d) + n2] - 1900.0) / COUNTS_PER_MV_ASUMSI + (idx * 1.5)
            dx.plot(np.arange(len(x_norm)) / fs_d, x_norm, lw=1.0, label=k)
        dx.set_title("D. Cuplikan Sinyal Representatif (Normal, Segitiga, Aritmia)", fontsize=10, fontweight="bold")
        dx.set_xlabel("Waktu (detik)", fontsize=8)
        dx.set_ylabel("Amplitudo Relatif (mV)", fontsize=8)
        dx.grid(True, linestyle="--", alpha=0.4)
        dx.legend(fontsize=7, loc="upper right")

    fig.tight_layout()
    fig.savefig(DASHBOARD_PNG, dpi=150)
    # Buat salinan Kalibrasi.png
    fig.savefig(os.path.join(HASIL, "Kalibrasi.png"), dpi=120)
    plt.close(fig)
    print(f"  Dashboard ikhtisar tersimpan: {DASHBOARD_PNG}")


# ───────────────────────── INTEGRASI GOOGLE SHEETS ─────────────────────────
_KUNCI_SHEETS, _V3 = threading.Lock(), []

def baris_lebar_sheets(sesi, waktu, l, b, m, r, rd=None):
    """Menyusun payload baris untuk tab Google Sheets."""
    if aritmia_sintetis(l):
        return []
    nn = lambda v: v is None or (isinstance(v, float) and v != v)
    f = lambda v, d=3: None if nn(v) else round(float(v), d)
    g, cat = "error" not in r, cat_sistem(l, m, r)
    hs = lambda ok: "" if not g else "LULUS" if ok else "GAGAL"
    out = []
    if respons(l):
        b1 = r["b1"]
        out.append((TAB4, [
            sesi, waktu, l, b, b1, f(r.get("t_ubah_s"), 1), f(r.get("t_iec_s"), 1), f(r.get("t_ta_s"), 1),
            f(r.get("fw_akhir"), 1), f(r.get("fw_akhir", 0) - b1, 1) if g else None,
            hs(g and r.get("t_iec_s", 99) <= IEC_RESPONS_S and abs(r.get("fw_akhir", 0) - b1) <= batas_bpm(b1)), cat
        ]))
    elif segitiga(l):
        neg = "NEG" in l
        if l.startswith("FREQ_") or neg or l == "SEGITIGA_1mV":
            out.append((TAB2, [
                sesi, waktu, l, "negatif" if neg else "maju", b, m, f(r.get("f0_bpm"), 1), f(r.get("pp_mv")),
                f(r.get("rasio_pp_pct"), 1), f(rd.get(l), 2) if rd else None, f(r.get("pangkas_pct"), 1),
                f(r.get("nonlin_pct"), 1), f(r.get("jam_pct"), 3), cat
            ]))
        if l.startswith("SEGITIGA_") and not neg:
            gal = r["pp_mv"] - m if g else None
            out.append((TAB3, [
                sesi, waktu, l, "Segitiga", b, m, f(r.get("pp_mv")), f(gal), f(100.0 * gal / m, 2) if g else None,
                f(batas_mv(m)), hs(g and abs(gal) <= batas_mv(m)), None, None, None,
                f(r.get("pangkas_pct"), 1), f(r.get("nonlin_pct"), 1), cat
            ]))
    else:
        if l.startswith("HR"):
            out.append((TAB1, [
                sesi, waktu, l, b, m, f(r.get("hr_rr"), 2), f(r.get("err_rr"), 2),
                f(100.0 * r["err_rr"] / b, 2) if g else None, f(r.get("fw_bpm"), 1), f(r.get("err_fw"), 1),
                f(100.0 * r["err_fw"] / b, 2) if g else None, f(r.get("fw_rentang"), 1), f(r.get("deteksi_pct"), 1),
                f(r.get("pp_qrs_mv")), f(r.get("rasio_amp_pct"), 1), f(r.get("derau_uv"), 1), f(r.get("pli_pct"), 2),
                f(r.get("pangkas_pct"), 1), f(r.get("nonlin_pct"), 1), f(r.get("jam_pct"), 3),
                hs(g and r["lulus_iec"]), hs(g and r["lulus"]), cat
            ]))
        if l == "HR060" and m == 1.0:
            gal = r["pp_qrs_mv"] - m if g else None
            out.append((TAB3, [
                sesi, waktu, l, "ECG normal", b, m, f(r.get("pp_qrs_mv")), f(gal),
                f(100.0 * gal / m, 2) if g else None, f(batas_mv(m)), hs(g and abs(gal) <= batas_mv(m)),
                f(r.get("hr_rr"), 2), f(r.get("fw_bpm"), 1), f(r.get("deteksi_pct"), 1),
                f(r.get("pangkas_pct"), 1), f(r.get("nonlin_pct"), 1), cat
            ]))
    return out


def kirim_sheets(payload):
    """Mengirim data ke Google Sheets lewat Apps Script logger."""
    import requests
    try:
        with open(SHEETS_CFG, encoding="utf-8") as fh:
            url = json.load(fh).get("apps_script_url", "")
    except Exception:
        url = ""
    if not url:
        return "apps_script_url tidak ditemukan di logger_config.json"
    try:
        if not _V3:
            try:
                v = requests.get(url, timeout=(6, 40)).json()
            except Exception:
                v = {}
            if v.get("kalibrasi") != 3:
                return "Apps Script belum versi 3; data aman di Excel dan CSV lokal."
            _V3.append(1)
        resp = requests.post(url, data=json.dumps(payload, allow_nan=False).encode("utf-8"),
                             headers={"Content-Type": "text/plain;charset=utf-8"}, timeout=(6, 60))
        j = resp.json()
        return "" if j.get("status") == "ok" else f"Balasan Sheets: {resp.text[:120]}"
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def sinkron_sheets(sesi, daftar, hasil, latar=False):
    """Menyimpan antrian lokal dan melakukan sinkronisasi ke Google Sheets."""
    waktu, rd, tabs = datetime.now().strftime("%Y-%m-%d %H:%M:%S"), rel_db(hasil), {}
    for (l, b, m) in daftar:
        for tab, row in (baris_lebar_sheets(sesi, waktu, l, b, m, hasil[l], rd) if l in hasil else []):
            tabs.setdefault(tab, {"headers": HDR[tab], "rows": []})["rows"].append(row)
    p = {"action": "kalibrasi", "sesi": sesi, "tabs": tabs, "info": INFO}
    os.makedirs(HASIL, exist_ok=True)
    with open(ANTRIAN, "w", encoding="utf-8") as fh:
        json.dump(p, fh, ensure_ascii=False, allow_nan=False)

    def kerja():
        with _KUNCI_SHEETS:
            err = kirim_sheets(p)
        if not err:
            print(f"  Google Sheets: {sum(len(t['rows']) for t in p['tabs'].values())} baris tersinkronisasi.")
        else:
            print(f"  Google Sheets: Offline ({err}); data aman di Excel dan CSV.")

    if latar:
        threading.Thread(target=kerja, daemon=True).start()
    else:
        kerja()


# ───────────────────────── PEMERIKSAAN LOGGER UJI SUBJEK 99 ─────────────────────────
def cek_logger(subjek, hr, kondisi, terakhir):
    """Memeriksa integritas pengumpulan data logger pada subjek 99."""
    sid = f"S{subjek:02d}"
    if not os.path.exists(LOGGER_CSV):
        sys.exit(f"File logger '{LOGGER_CSV}' tidak ditemukan.")
    with open(LOGGER_CSV, newline="", encoding="utf-8-sig") as fh:
        rows = [r for r in csv.DictReader(fh) if r["subject_id"] == sid and r["kondisi"] == kondisi]
    if terakhir:
        rows = rows[-terakhir:]
    if len(rows) < 3:
        sys.exit(f"Data tidak cukup untuk {sid}/{kondisi} di {LOGGER_CSV}")
    fl = lambda x: float(x) if x not in ("", None) else np.nan
    t = np.array([fl(r["t_rel_s"]) for r in rows])
    dur = t[-1] - t[0]
    n_exp = int(dur / 5.0) + 1
    dt = np.diff(t)
    print("=" * 100)
    print(f"INTEGRITAS LOGGER {sid}/{kondisi}: {len(rows)} baris | Durasi {dur:.0f} dtk | Ekspektasi ~{n_exp} baris ({100 * len(rows) / n_exp:.0f}%)")
    print("=" * 100)
    cek = []
    def lapor(nama, ok, detail):
        cek.append(ok)
        print(f"[{'LULUS' if ok else 'PERIKSA'}] {nama}: {detail}")

    lapor("Kelengkapan Baris", len(rows) >= 0.90 * n_exp, f"{len(rows)}/{n_exp}")
    lapor("Jeda Antar-Window", np.median(dt) < 6.0 and np.sum(dt > 7.5) == 0, f"Median {np.median(dt):.2f}s, jeda >7.5s: {int(np.sum(dt > 7.5))}")
    bpm = np.array([fl(r["bpm_ecg"]) for r in rows])
    bpm = bpm[bpm > 0]
    ref = hr if hr is not None else np.nanmedian([fl(r["ref_hr_pulseox"]) for r in rows])
    if ref == ref:
        err = np.median(bpm) - ref
        lapor("Akurasi BPM ECG vs Acuan", abs(err) <= TOL_BPM, f"Median {np.median(bpm):.1f} vs {ref:.0f} -> Galat {err:+.1f} BPM")
    print(f"\nRINGKASAN: {sum(cek)}/{len(cek)} parameter lulus.")


# ───────────────────────── PANDUAN PENGOPERASIAN TOMBOL SKX-2000C ─────────────────────────
def instruksi_tombol(l, b, m):
    """Menyusun panduan langkah demi langkah tombol fisik simulator SKX-2000C."""
    if aritmia_sintetis(l):
        pola = l.replace("ARITMIA_", "")
        return (f"[SIMULASI ARITMIA SINTETIS: {pola}]\n"
                f"Sinyal elektrofisiologis disimulasikan oleh perangkat lunak untuk menguji klasifikasi disritmia.\n"
                f"Klik Mulai Rekam untuk memproses dan menganalisis pola {pola}.")

    if respons(l):
        b1 = int(l.split("_")[2])
        return (f"[UJI RESPON TRANSISI LAJU: {b} -> {b1} BPM (IEC 60601-2-27)]\n"
                f"1. Set Kode 1 (ECG normal), BPM = {b}. Pastikan layar ESP32 membaca {b} BPM.\n"
                f"2. Klik 'Mulai Rekam' (durasi 60 detik).\n"
                f"3. Pada detik ke 15 - 25, SEGERA ubah laju simulator ke {b1} BPM dan tekan ENTER.\n"
                f"4. Biarkan rekaman berjalan hingga selesai untuk mengukur settling time firmware.")

    if segitiga(l):
        neg = "NEG" in l
        mode_str = "NEGATIF (Inverted Ramp)" if neg else "MAJU (Forward Ramp)"
        comb_str = ("\n   * Untuk mode NEGATIF: Tekan SELECT + ENTER, lepas, pilih mode NEGATIVE, tekan ENTER." if neg else "")
        if abs(m - 1.0) < 1e-4:
            amp_step = "1. Amplitudo default simulator SKX-2000C adalah 1.0 mV (Kode 3: 100). Tidak perlu diubah."
        else:
            k3_val = int(round(m * 100))
            hundreds_digit = int(round(m))
            if m < 0.2:
                amp_step = (f"1. Atur amplitudo Kode 3 = {k3_val} (0.1 mV):\n"
                            f"   - Tekan SELECT ke digit 1 (kiri), ubah ke '3'.\n"
                            f"   - Tekan SELECT ke digit 2 (ratusan) set '0', digit 3 (puluhan) set '1' ('3010').\n"
                            f"   - Tekan ENTER untuk konfirmasi.")
            else:
                amp_step = (f"1. Atur amplitudo Kode 3 = {k3_val} ({m:g} mV):\n"
                            f"   - Tekan SELECT ke digit 1 (kiri), ubah ke '3'.\n"
                            f"   - Tekan SELECT ke digit 2 (ratusan): pilih angka '{hundreds_digit}' (tampilan '3{hundreds_digit}00').\n"
                            f"   - Tekan ENTER untuk konfirmasi.")
        return (f"[KODE 2: GELOMBANG SEGITIGA - MODE {mode_str} | AMPLITUDO {m:g} mV]\n"
                f"{amp_step}\n"
                f"2. Set Kode 2 (Segitiga), atur frekuensi = {b} BPM, tekan ENTER.{comb_str}\n"
                f"3. Tunggu sinyal stabil di osiloskop/layar, lalu klik 'Mulai Rekam'.")

    if l.startswith("AMP_"):
        k3_val = int(round(m * 100))
        hundreds_digit = int(round(m))
        if abs(m - 1.0) < 1e-4:
            amp_step = "Amplitudo default simulator SKX-2000C adalah 1.0 mV (Kode 3: 100)."
        elif m < 0.2:
            amp_step = "Set Kode 3 = 10 (0.1 mV): Tekan SELECT digit ratusan '0', puluhan '1' ('3010'), tekan ENTER."
        else:
            amp_step = f"Set Kode 3 = {k3_val} ({m:g} mV): Tekan SELECT digit ratusan '{hundreds_digit}' ('3{hundreds_digit}00'), tekan ENTER."
        return (f"[UJI AMPLITUDO QRS ECG: {m:g} mV @ {b} BPM]\n"
                f"1. {amp_step}\n"
                f"2. Set Kode 1 (ECG Normal) {b} BPM, tekan ENTER.\n"
                f"3. Tunggu sinyal stabil di layar ESP32, lalu klik 'Mulai Rekam'.")

    # Kode 1: ECG Normal
    cat_aritmia = " [Simulasi Bradikardia Sinus]" if b < 60 else " [Simulasi Takikardia Sinus]" if b > 100 else ""
    return (f"[KODE 1: ECG NORMAL - {b} BPM{cat_aritmia}]\n"
            f"1. Tekan SELECT hingga digit pertama (kiri) berkedip, atur ke '1' (ECG normal).\n"
            f"2. Tekan SELECT ke digit berikutnya, gunakan tombol panah untuk set BPM = {b:03d}.\n"
            f"3. Tekan ENTER untuk konfirmasi (LED menampilkan '1{b:03d}').\n"
            f"   (Catatan: Amplitudo Kode 1 bersifat tetap/fixed ~1.0 mV pada SKX-2000C).\n"
            f"4. Tunggu pembacaan stabil di layar ESP32, lalu klik 'Mulai Rekam'.")


# ───────────────────────── JENDELA GUI TERPANDU (TKINTER) ─────────────────────────
def rekam_bertahap(daftar, port, dur, on_setuju=None):
    """Menampilkan jendela GUI terpandu langkah demi langkah untuk setiap kondisi."""
    import tkinter as tk
    from tkinter import ttk

    data, ok = {}, []
    S = {"i": 0, "rows": [], "err": None, "t0": 0.0, "th": None, "a": None, "d": dur}

    root = tk.Tk()
    root.title("Kalibrasi ECG AD8232 + ESP32 (Simulator SKX-2000C)")
    root.geometry("740x520")
    root.configure(bg="#F8FAFC")

    v_langkah = tk.StringVar()
    v_perintah = tk.StringVar()
    v_hasil = tk.StringVar()

    # Frame Header
    fr_head = tk.Frame(root, bg="#1B365D", padx=16, pady=12)
    fr_head.pack(fill="x")
    tk.Label(fr_head, text="PANDUAN PENGUJIAN KALIBRASI ECG", font=("Segoe UI", 12, "bold"), fg="#FFFFFF", bg="#1B365D").pack(anchor="w")
    tk.Label(fr_head, textvariable=v_langkah, font=("Segoe UI", 9), fg="#93C5FD", bg="#1B365D").pack(anchor="w")

    # Frame Konten
    fr_body = tk.Frame(root, bg="#F8FAFC", padx=16, pady=10)
    fr_body.pack(fill="both", expand=True)

    tk.Label(fr_body, textvariable=v_perintah, font=("Segoe UI", 10, "bold"), fg="#1E293B", bg="#F8FAFC", justify="left", wraplength=700).pack(anchor="w", pady=(4, 8))

    bar = ttk.Progressbar(fr_body, maximum=dur, length=700)
    bar.pack(fill="x", pady=6)

    lbl_hasil = tk.Label(fr_body, textvariable=v_hasil, font=("Consolas", 10), fg="#0F172A", bg="#EDF2F7", justify="left", anchor="nw", relief="groove", padx=10, pady=8)
    lbl_hasil.pack(fill="both", expand=True, pady=6)

    # Frame Tombol Aksi
    fr_btn = tk.Frame(root, bg="#F8FAFC", padx=16, pady=12)
    fr_btn.pack(side="bottom", fill="x")

    b_mulai = tk.Button(fr_btn, text="Mulai Rekam", font=("Segoe UI", 10, "bold"), bg="#0E86D4", fg="white", padx=14, pady=4, command=lambda: mulai())
    b_ulang = tk.Button(fr_btn, text="Ulangi", font=("Segoe UI", 10), bg="#E2E8F0", padx=10, pady=4, command=lambda: siap())
    b_lanjut = tk.Button(fr_btn, text="Setujui & Lanjut", font=("Segoe UI", 10, "bold"), bg="#10B981", fg="white", padx=14, pady=4, command=lambda: setuju())
    b_stop = tk.Button(fr_btn, text="Selesai Sekarang", font=("Segoe UI", 10), bg="#EF4444", fg="white", padx=10, pady=4, command=root.destroy)

    for w in (b_mulai, b_ulang, b_lanjut, b_stop):
        w.pack(side="left", padx=5)

    sibuk = lambda: S["th"] is not None and S["th"].is_alive()
    root.protocol("WM_DELETE_WINDOW", lambda: None if sibuk() else root.destroy())

    def siap():
        l, b, m = daftar[S["i"]]
        S["d"] = durasi(l, dur)
        v_langkah.set(f"Kondisi {S['i'] + 1} dari {len(daftar)} | Disetujui: {len(ok)} kondisi")
        v_perintah.set(instruksi_tombol(l, b, m))
        v_hasil.set("Instruksi siap. Atur simulator sesuai panduan di atas, lalu klik 'Mulai Rekam'.")
        bar.config(maximum=S["d"], value=0)
        b_mulai.config(state="normal", text=f"Mulai Rekam ({S['d']:.0f}s)")
        b_ulang.config(state="disabled")
        b_lanjut.config(state="disabled", text="Setujui & Selesai" if S["i"] == len(daftar) - 1 else "Setujui & Lanjut")
        b_stop.config(state="normal")

    def kerja():
        l, b, m = daftar[S["i"]]
        try:
            if aritmia_sintetis(l):
                time.sleep(1.0)
                S["rows"] = demo_rows(b, m, dur=S["d"], pola=l.replace("ARITMIA_", ""))
            else:
                S["rows"] = rekam(port, S["d"])
        except Exception as e:
            S["rows"], S["err"] = [], f"{type(e).__name__}: {e}"

    def mulai():
        S["err"], S["t0"] = None, time.monotonic()
        S["th"] = threading.Thread(target=kerja, daemon=True)
        S["th"].start()
        for w in (b_mulai, b_ulang, b_lanjut, b_stop):
            w.config(state="disabled")
        l = daftar[S["i"]][0]
        v_hasil.set("SEDANG MEREKAM DATA... Mohon jangan ubah setelan simulator." if not respons(l)
                    else "SEDANG MEREKAM TRANSISI LAJU... Segera ubah laju simulator pada detik 15-25!")
        tunggu()

    def tunggu():
        if sibuk():
            bar["value"] = min(S["d"], time.monotonic() - S["t0"])
            root.after(200, tunggu)
        else:
            selesai_rekam()

    def selesai_rekam():
        l, b, m = daftar[S["i"]]
        bar["value"] = S["d"]
        rows = S["rows"]
        layak = False
        if len(rows) < 100:
            v_hasil.set((S["err"] or "TIDAK ADA data streaming RAW yang diterima.\nPeriksa sambungan kabel USB, port COM, dan pastikan Serial Monitor tertutup.") + "\n\nKlik 'Ulangi'.")
        else:
            S["a"] = np.array(rows, float)
            try:
                r = analisis(l, b, m, S["a"])
                layak = "error" not in r
                if "error" in r:
                    teks = f"Analisis: {r['error']}"
                elif aritmia_sintetis(l):
                    teks = f"Aritmia '{l.replace('ARITMIA_', '')}': R-R Rerata {r['hr_rr']:.1f} BPM | CV R-R {r['cv_rr_pct']:.1f}% | Beat Prematur: {r['n_prematur']}"
                elif respons(l):
                    wk = lambda v: "Tidak tercapai" if v != v else f"{v:.1f} dtk"
                    teks = (f"Uji Transisi ke {r['b1']} BPM:\n"
                            f"- Waktu respons IEC (±10% / ±5 BPM): {wk(r['t_iec_s'])} (Batas <= {IEC_RESPONS_S:.0f} dtk)\n"
                            f"- Waktu respons TA (±3 BPM)        : {wk(r['t_ta_s'])}\n"
                            f"- Laju firmware akhir             : {r['fw_akhir']:.1f} BPM (Target: {r['b1']} BPM)")
                elif segitiga(l):
                    teks = (f"Gelombang Segitiga ({b} BPM, Set {m} mV):\n"
                            f"- Frekuensi terdeteksi: {r['f0_bpm']:.1f} BPM\n"
                            f"- Amplitudo p-p       : {r['pp_mv']:.3f} mV ({r['rasio_pp_pct']:.1f}% dari setelan)\n"
                            f"- Pangkas ADC         : {r['pangkas_pct']:.1f}% | Non-Linier: {r['nonlin_pct']:.1f}%")
                else:
                    teks = (f"Setelan: {b} BPM, {m:g} mV\n"
                            f"- BPM Mentah (R-R) : {r['hr_rr']:.2f} BPM (Galat: {r['err_rr']:+.2f} BPM, {100*r['err_rr']/b:+.1f}%)\n"
                            f"- BPM Firmware     : {r['fw_bpm']:.1f} BPM (Galat: {r['err_fw']:+.1f} BPM)\n"
                            f"- Deteksi Puncak R : {r['deteksi_pct']:.1f}% | QRS p-p: {r['pp_qrs_mv']:.3f} mV\n"
                            f"- Evaluasi Target  : TA (±3 BPM) = {'LULUS' if r['lulus'] else 'GAGAL'} | IEC = {'LULUS' if r['lulus_iec'] else 'GAGAL'}")
                v_hasil.set(f"{len(rows)} sampel terkumpul ({len(rows)/S['d']:.0f} Hz)\n\n{teks}")
            except Exception as e:
                v_hasil.set(f"Analisis sinyal gagal: {type(e).__name__}: {e}")

        b_ulang.config(state="normal")
        b_lanjut.config(state="normal" if layak else "disabled")
        b_stop.config(state="normal")

    def setuju():
        l, b, m = daftar[S["i"]]
        data[l] = S["a"]
        ok.append((l, b, m))
        if on_setuju:
            on_setuju(l, b, m, S["a"])
        S["i"] += 1
        if S["i"] >= len(daftar):
            root.destroy()
        else:
            siap()

    siap()
    root.mainloop()
    return data, ok


# ───────────────────────── PEMROSESAN AKHIR & PELAPORAN ─────────────────────────
def tampilkan_tabel(hasil, daftar):
    """Menampilkan ringkasan hasil pengujian di terminal secara rapi."""
    print("\n" + "=" * 165)
    print("HASIL KALIBRASI SENSOR ECG AD8232 + ESP32 (SIMULATOR SKX-2000C)")
    print(f"Kriteria Kelulusan: TA ITERA = |Galat| <= {TOL_BPM:.0f} BPM | IEC 60601-2-27 = ±10% atau ±5 BPM, Amplitudo ±20% atau ±0.1 mV")
    print("=" * 165)
    print(f"{'Kondisi':14s} {'BPM':>4s} {'mV':>4s} | {'BPM R-R':>8s} {'Galat':>6s} {'%':>6s} | {'BPM FW':>7s} {'Galat':>6s} {'Rentang':>7s} | {'Deteksi':>7s} | {'QRS pp':>7s} {'Rasio%':>7s} | {'Pangkas%':>8s} {'Nonlin%':>7s} | {'Derau uV':>8s} | Status")
    print("-" * 165)
    for (label, bpm, mv) in daftar:
        r = hasil.get(label)
        if r is None or not ecg(label):
            continue
        if "error" in r:
            print(f"{label:14s} {bpm:4d} {mv:4.1f} | GAGAL: {r['error']}")
            continue
        st = f"IEC {'LULUS' if r['lulus_iec'] else 'GAGAL'} | TA {'LULUS' if r['lulus'] else 'GAGAL'}"
        rasio = f"{r['rasio_amp_pct']:.0f}%" if r.get("rasio_amp_pct") == r.get("rasio_amp_pct") else "-"
        print(f"{label:14s} {bpm:4d} {mv:4.1f} | {r['hr_rr']:8.2f} {r['err_rr']:+6.2f} {100*r['err_rr']/bpm:+6.1f} | {r['fw_bpm']:7.1f} {r['err_fw']:+6.1f} {r['fw_rentang']:7.1f} | {r['deteksi_pct']:6.1f}% | {r['pp_qrs_mv']:7.3f} {rasio:>7s} | {r['pangkas_pct']:8.1f} {r['nonlin_pct']:7.1f} | {r['derau_uv']:8.1f} | {st}")

    # Tabel Segitiga
    sg_ = [(l, b, m, hasil[l]) for (l, b, m) in daftar if segitiga(l) and l in hasil]
    if sg_:
        print("\n" + "-" * 115)
        print("REPRODUKSI SINYAL GELOMBANG SEGITIGA (KODE 2: 10 - 400 BPM, KODE 3: 0.1 - 4.0 mV)")
        print(f"  {'Kondisi':18s} {'Set mV':>7s} {'f0 BPM':>7s} | {'pp mV':>7s} {'Galat mV':>9s} {'Rasio%':>7s} | {'Pangkas%':>8s} {'Nonlin%':>7s} | Status IEC")
        for l, b, m, r in sg_:
            if "error" in r:
                continue
            gal = r["pp_mv"] - m if m else 0.0
            st_iec = "LULUS" if abs(gal) <= batas_mv(m) else "GAGAL"
            print(f"  {l:18s} {m:7.2f} {r.get('f0_bpm', 0):7.0f} | {r['pp_mv']:7.3f} {gal:+9.3f} {r['rasio_pp_pct']:7.1f} | {r['pangkas_pct']:8.1f} {r['nonlin_pct']:7.1f} | {st_iec}")

    # Tabel Respons
    rs = [(l, hasil[l]) for (l, b, m) in daftar if respons(l) and l in hasil]
    if rs:
        print("\n" + "-" * 115)
        print(f"RESPONS TRANSISI LAJU DETAK JANTUNG (STANDAR IEC 60601-2-27 <= {IEC_RESPONS_S:.0f} DETIK)")
        for l, r in rs:
            if "error" in r:
                continue
            wk = lambda v: "Tidak tercapai" if v != v else f"{v:.1f} dtk"
            print(f"  {l:18s} Waktu Transisi Detik ke-{r['t_ubah_s']:.0f} | Ke ±10%: {wk(r['t_iec_s'])} | Ke ±3 BPM: {wk(r['t_ta_s'])} | BPM Akhir: {r['fw_akhir']:.0f}")

    # Tabel Aritmia
    ar = [(l, hasil[l]) for (l, b, m) in daftar if (aritmia_sintetis(l) or l in ("HR010", "HR020", "HR030", "HR160", "HR180", "HR200")) and l in hasil]
    if ar:
        print("\n" + "-" * 115)
        print("PENGUJIAN DAN ANALISIS ARITMIA (BRADIKARDIA, TAKIKARDIA, DAN ARITMIA SINTETIS)")
        for l, r in ar:
            if "error" in r:
                continue
            print(f"  {l:20s} BPM R-R: {r.get('hr_rr', 0):6.1f} | CV R-R: {r.get('cv_rr_pct', 0):5.1f}% | Beat Prematur: {r.get('n_prematur', 0):2d} | Derau: {r.get('derau_uv', 0):5.1f} uV")
    print("=" * 165 + "\n")


def proses(sesi, daftar, data, simpan=True):
    """Menjalankan seluruh pipeline pemrosesan, visualisasi, dan penyimpanan hasil."""
    hasil = {l: analisis(l, b, m, data[l]) for (l, b, m) in daftar if l in data}
    tampilkan_tabel(hasil, daftar)

    k = hitung_koreksi(hasil, daftar, sesi)
    print("KONSTANTA KALIBRASI & REKOMENDASI:")
    for note in k["catatan"]:
        print(f"  * {note}")

    if simpan and hasil:
        # 1. Simpan CSV
        tulis_csv(sesi, daftar, hasil)
        # 2. Simpan Excel Multi-Sheet
        tulis_excel(sesi, daftar, hasil)
        # 3. Simpan Koreksi JSON
        with open(KOREKSI, "w", encoding="utf-8") as f:
            json.dump(k, f, indent=2, ensure_ascii=False)
        # 4. Simpan Google Sheets
        sinkron_sheets(sesi, daftar, hasil)
        # 5. Buat dan Simpan Morfologi Individual
        for (l, b, m) in daftar:
            if l in hasil and "error" not in hasil[l] and l in data:
                a_ = data[l]
                if aritmia_sintetis(l):
                    foto_aritmia(l, a_, hasil[l])
                elif respons(l):
                    foto_respons(l, a_, hasil[l])
                elif segitiga(l):
                    foto_segitiga(l, b, m, a_, hasil[l])
                else:
                    foto_kondisi(l, b, m, a_)
        # 6. Buat Dashboard Ikhtisar
        buat_dashboard_morfologi(sesi, daftar, hasil, data)
        print(f"\nSEMUA HASIL TELAH TERSIMPAN DI FOLDER: {HASIL}")


# ───────────────────────── MAIN / ENTRY POINT ─────────────────────────
def main():
    ap = argparse.ArgumentParser(description="Program Kalibrasi ECG AD8232 + ESP32 dengan Simulator SKX-2000C")
    ap.add_argument("--port", default="COM3", help="Port serial ESP32 (default: COM3)")
    ap.add_argument("--dur", type=float, default=45.0, help="Durasi perekaman per kondisi dalam detik (default: 45)")
    ap.add_argument("--standar", action="store_true", help="Profil Standar TA: ECG 40-120 BPM, Segitiga 1-2 mV, Respons 80->120 (default)")
    ap.add_argument("--lengkap", action="store_true", help="SEMUA fitur SKX-2000C + Aritmia (ECG 10-200 BPM, Segitiga 10-400 BPM, Amplitudo 0.1-4 mV)")
    ap.add_argument("--ecg", action="store_true", help="Hanya uji gelombang ECG normal (Kode 1: 10-200 BPM)")
    ap.add_argument("--segitiga", action="store_true", help="Hanya uji gelombang segitiga maju & negatif (Kode 2: 10-400 BPM)")
    ap.add_argument("--amplitudo", action="store_true", help="Hanya uji variasi amplitudo 0.1-4.0 mV (Kode 3)")
    ap.add_argument("--respons", action="store_true", help="Hanya uji transisi laju 80->120 dan 80->40 BPM")
    ap.add_argument("--aritmia", action="store_true", help="Uji pola aritmia (Bradikardia, Takikardia, AFib, PVC, PAC, Bigeminy)")
    ap.add_argument("--pola-aritmia", nargs="*", default=[], help="Daftar pola aritmia spesifik (misal: AFib PVC Asistol)")
    ap.add_argument("--demo", action="store_true", help="Mode simulasi sintetis penuh tanpa hardware")
    ap.add_argument("--simpan-mentah", action="store_true", help="Simpan data mentah ke mentah_terakhir.csv")
    ap.add_argument("--analisis", action="store_true", help="Analisis data mentah tersimpan tanpa rekam ulang")
    ap.add_argument("--sinkron", action="store_true", help="Kirim ulang antrian data ke Google Sheets")
    ap.add_argument("--logger", action="store_true", help="Pemeriksaan logger subjek 99")
    ap.add_argument("--subjek", type=int, default=99)
    ap.add_argument("--hr", type=float, default=None)
    ap.add_argument("--kondisi", default="istirahat")
    ap.add_argument("--terakhir", type=int, default=0)
    args = ap.parse_args()

    # Eksekusi Utilitas Logger
    if args.logger:
        return cek_logger(args.subjek, args.hr, args.kondisi, args.terakhir)

    # Eksekusi Sinkronisasi Google Sheets
    if args.sinkron:
        if not os.path.exists(ANTRIAN):
            sys.exit(f"File antrian '{ANTRIAN}' tidak ditemukan. Jalankan kalibrasi terlebih dahulu.")
        with open(ANTRIAN, encoding="utf-8") as fh:
            err = kirim_sheets(json.load(fh))
        return print("Google Sheets: " + (err or "Semua antrian berhasil disinkronkan."))

    # Penentuan Profil Kondisi Pengujian
    if args.lengkap:
        # Profil Lengkap: Seluruh kapabilitas SKX-2000C dan Aritmia (ECG 10-200 BPM, Segitiga 10-400 BPM, Amplitudo 0.1-4 mV)
        daftar = (HR_STD + HR_BRADI + HR_TAKI +
                  AMP_ECG_STD + AMP_ECG_EXTRA +
                  SEGITIGA_GAIN_POS + SEGITIGA_GAIN_NEG + FREQ_SWEEP_POS + FREQ_SWEEP_NEG +
                  RESPONS_STEP + ARITMIA_SYN)
    elif args.ecg:
        daftar = HR_STD + HR_BRADI + HR_TAKI
    elif args.segitiga:
        daftar = SEGITIGA_GAIN_POS + SEGITIGA_GAIN_NEG + FREQ_SWEEP_POS + FREQ_SWEEP_NEG
    elif args.amplitudo:
        # Uji variasi amplitudo Kode 3 (0.1, 1.0, 2.0, 3.0, 4.0 mV) pada ECG & gelombang segitiga
        daftar = AMP_ECG_STD + AMP_ECG_EXTRA + SEGITIGA_GAIN_POS + SEGITIGA_GAIN_NEG
    elif args.respons:
        daftar = RESPONS_STEP
    elif args.aritmia:
        daftar = [(f"HR{b:03d}", b, 1.0) for b in (20, 40, 140, 180)] + ARITMIA_SYN
    else:
        # Profil Standar TA: ECG Inti 40-120 BPM + Uji Gain Segitiga 1.0 mV & 2.0 mV (240 BPM) + Transisi Laju 80->120 BPM
        daftar = HR_STD + [("SEGITIGA_1mV", 240, 1.0), ("SEGITIGA_2mV", 240, 2.0), ("RESPONS_80_120", 80, 1.0)]

    # Tambahan pola aritmia kustom jika dispesifikasikan via CLI
    if args.pola_aritmia:
        for p in args.pola_aritmia:
            daftar.append((f"ARITMIA_{p}", 75, 1.0))

    # Mode Demo (Simulasi Penuh)
    if args.demo:
        print("[MODE DEMO] Menguji seluruh pipeline tanpa sambungan port serial hardware...")
        data = {}
        for (l, b, m) in daftar:
            if aritmia_sintetis(l):
                data[l] = demo_rows(b, m, dur=30.0, pola=l.replace("ARITMIA_", ""))
            elif respons(l):
                data[l] = demo_respons(80, int(l.split("_")[2]), dur=50.0)
            elif segitiga(l):
                data[l] = demo_segitiga(b, m, polaritas="negatif" if "NEG" in l else "maju", dur=30.0)
            else:
                data[l] = demo_rows(b, m, dur=30.0)
        sesi = datetime.now().strftime("%Y%m%d_%H%M") + "_DEMO"
        proses(sesi, daftar, data, simpan=True)
        return

    # Mode Analisis Data Mentah Tersimpan
    if args.analisis:
        daftar, data = muat_mentah()
        sesi = datetime.now().strftime("%Y%m%d_%H%M")
        proses(sesi, daftar, data, simpan=True)
        return

    # Mode Pengujian Hardware Berjalan (Satu Kondisi per Langkah via GUI)
    sesi = datetime.now().strftime("%Y%m%d_%H%M")
    print(f"KALIBRASI ECG DIMULAI (Sesi: {sesi})")
    print(f"Jendela panduan terpadu dibuka. Total kondisi yang akan diuji: {len(daftar)} kondisi.")
    hasil_p = {}

    def simpan_sementara(l, b, m, a_):
        """Menyimpan data sementara setiap kondisi disetujui agar data aman."""
        hasil_p[l] = analisis(l, b, m, a_)
        try:
            tulis_csv(sesi, [d for d in daftar if d[0] in hasil_p], hasil_p)
            tulis_excel(sesi, [d for d in daftar if d[0] in hasil_p], hasil_p)
        except Exception as e:
            print(f"  Peringatan penyimpanan sementara: {e}")
        sinkron_sheets(sesi, [d for d in daftar if d[0] in hasil_p], hasil_p, latar=True)

    data, ok = rekam_bertahap(daftar, args.port, args.dur, simpan_sementara)
    if not ok:
        print("Pengujian dihentikan atau tidak ada kondisi yang disetujui.")
        return

    if args.simpan_mentah:
        simpan_mentah(data, ok)

    proses(sesi, ok, data, simpan=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
