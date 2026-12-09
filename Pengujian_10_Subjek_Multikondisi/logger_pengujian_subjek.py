#!/usr/bin/env python3
"""
logger_pengujian_subjek.py
---------------------------
Logger GUI untuk pengujian 10 subjek manusia (ECG+PPG, multi-kondisi).
Mendukung DUA mode koneksi ke ESP32 -- pilih salah satu di GUI:
  - WiFi (default, tanpa kabel, subjek bebas bergerak -- penting utk kondisi
    Pasca-Aktivitas), via polling HTTP endpoint /latest.
  - COM Serial (cadangan kalau WiFi lambat/delay/tidak stabil di lapangan),
    via baris "WINDOW,..." yg dicetak firmware ke Serial tiap window selesai.
    Catatan: mode ini butuh kabel USB, jadi subjek kurang leluasa bergerak.

ALUR:
  Hardware ESP32 (WiFi atau COM) --> GUI ini (polling) --> disimpan ke DUA
  tempat SEKALIGUS tiap window baru:
        1. SATU file CSV gabungan di laptop (SELALU berhasil, sumber data
           resmi/definitif -- tidak tergantung internet).
        2. Google Sheets (lewat Apps Script Web App, berlaku utk mode WiFi
           maupun COM) -- best-effort, cuma cadangan online. Kalau gagal,
           baris TETAP tersimpan di CSV lokal. Balasan Apps Script sering
           lambat; "balasan lambat" ≠ gagal (baris biasanya sudah masuk).
           Verifikasi akhir sesi: python sync_csv_ke_sheets.py

CARA PAKAI
----------
1. Nyalakan ESP32, lihat IP yang muncul di layar TFT alat (mode WiFi) atau
   catat nomor Port COM-nya di Device Manager (mode COM).
2. Jalankan:  python logger_pengujian_subjek.py
   (Kalau jendela logger SEBELUMNYA masih terbuka, GUI akan memperingatkan --
   JANGAN jalankan 2 instance bersamaan, itu pernah menyebabkan data
   duplikat/tercampur di CSV & Sheets.)
3. Pilih mode WiFi/COM, isi IP atau Port -> Hubungkan.
4. Atur nomor Subjek (otomatis aktif begitu angkanya diubah, tidak perlu lagi
   klik "Tetapkan" secara terpisah) -> pilih Kondisi -> (opsional) catat
   referensi pulse oximeter -> tekan REKAM. Tombol REKAM akan menolak aktif
   kalau Subjek/Kondisi belum ditetapkan (dicegah di awal, bukan baru
   ketahuan belakangan). Setiap ganti Subjek/Kondisi, GUI otomatis minta
   firmware reset riwayat klasifikasinya (endpoint /reset di WiFi, perintah
   'R' di COM -- butuh firmware terbaru) supaya voting-mayoritas tidak kebawa
   bias dari kondisi sebelumnya. Window "basi" (fitur identik dgn window
   sebelumnya, akibat jari/elektroda lepas) otomatis DILEWATI, tidak direkam.
5. Kalau REKAM aktif tapi tidak ada window baru tersimpan >18 detik, panel
   "Kontrol Akuisisi Data" akan memberi peringatan jelas (data mungkin hilang
   -- cek WiFi/COM & layar alat) -- INI PENTING, insiden sebelumnya pernah
   kehilangan 1 kondisi penuh tanpa operator sadar.
5b. MODE COM + "Simpan sinyal mentah + gambar tiap window" (default aktif): GUI
   menyalakan stream sinyal mentah di alat (perintah 'S'; baud 921600 -- firmware
   TERBARU wajib). Selama REKAM aktif tersimpan, di data_mentah\\sinyal\\<Subjek>\\<Kondisi>\\ :
     - <Subjek>_<Kondisi>_<tanggal_jam>_raw.csv : tiap sampel (ECG 200 Hz + PPG 100 Hz,
       penanda R-peak/denyut PPG yg dipakai alat, leads-off) -- sumber kebenaran: verdict
       bisa dihitung ulang offline dgn model yg sama.
     - <Subjek>_<Kondisi>_<tanggal_jam>_tNNN.png : gambar ECG+PPG TEPAT window 10 dtk yg
       baru dianalisis alat + parameter (verdict, HR, SpO2, HRV, QRS, ST, referensi
       operator, kualitas sinyal). Nama berpola sama dgn foto & kolom
       received_wall_clock di CSV, jadi bisa dicocokkan langsung.
   Label "Sinyal mentah: ECG xxx/dtk, PPG xxx/dtk" harus ~200/100; kalau di bawahnya
   ada sampel hilang. Utk ECG bersih: laptop pakai baterai (charger memasukkan
   dengung 50 Hz lewat ground USB).
6. File CSV gabungan tersimpan (append, tidak pernah menimpa) di:
   D:\\ITERA 2026\\TA\\Pengujian_10_Subjek_Multikondisi\\data_mentah\\armor_data_gabungan.csv
   Kolom "received_wall_clock" = jam dinding LAPTOP saat window diterima,
   dipakai mencocokkan presisi dgn timestamp nama file foto referensi/hardware
   (timestamp_unix_ms dari ESP32 TIDAK bisa dipakai utk ini -- ikut reset ke
   dekat nol tiap device reboot/freeze-recovery).
"""

import os
import csv
import json
import time
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime
from collections import deque

try:
    import requests
except ImportError:
    raise SystemExit(
        "Modul 'requests' belum terpasang. Jalankan dulu:\n    pip install requests"
    )

# Panel visualisasi (tren BPM/klasifikasi + parameter) opsional matplotlib
try:
    import matplotlib
    matplotlib.use("TkAgg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    MATPLOTLIB_OK = True
except ImportError:
    MATPLOTLIB_OK = False

# Gambar sinyal mentah (mode COM) butuh numpy; scipy hanya utk filter TAMPILAN PPG
# (kalau tidak ada, PPG ditampilkan dgn pengurangan rata-rata bergerak biasa).
try:
    import numpy as np
except ImportError:
    np = None
try:
    from scipy import signal as sp_signal
except ImportError:
    sp_signal = None
SIGNAL_IMAGES_OK = MATPLOTLIB_OK and (np is not None)

# Mode koneksi alternatif via kabel USB/Serial (selain WiFi) -- opsional,
# dipakai kalau WiFi lambat/tidak stabil di lapangan. Firmware tetap mencetak
# baris "WINDOW,..." ke Serial setiap window selesai (lihat loop() di .ino),
# independen dari jalur WiFi/HTTP.
try:
    import serial as pyserial
    PYSERIAL_OK = True
except ImportError:
    PYSERIAL_OK = False

OUTPUT_DIR = r"D:\ITERA 2026\TA\Pengujian_10_Subjek_Multikondisi\data_mentah"
CSV_PATH = os.path.join(OUTPUT_DIR, "armor_data_gabungan.csv")
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logger_config.json")
LOCK_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logger.lock")

# URL Apps Script Web App
DEFAULT_APPS_SCRIPT_URL = ""   # isi di logger_config.json (lihat logger_config.example.json); URL Web App = akses tulis ke Sheet

POLL_INTERVAL_S = 1.0
HTTP_TIMEOUT_S = 2.0
# Apps Script menjalankan doPost lalu membalas lewat redirect ke
# script.googleusercontent.com; balasan diukur ~1,5-5 detik dan kadang jauh lebih
# lambat. Pesan "Read timed out" pada host googleusercontent berarti skrip SUDAH
# jalan & baris SUDAH ditambahkan -- cuma balasannya yg lambat. Rekonsiliasi
# CSV vs Sheet (230 baris): 23 dari 23 baris sesi COM terakhir ada di Sheet
# walau log menampilkan "Read timed out"; yg benar2 hilang cuma 1 baris.
SHEETS_CONNECT_TIMEOUT_S = 6.0
SHEETS_READ_TIMEOUT_S = 40.0
SHEETS_CONNECT_RETRIES = 2     # ulangi HANYA kalau belum tersambung ke Google
SHEETS_RETRY_BACKOFF_S = 2.0
SHEETS_WORKERS = 2
# Baud HARUS sama dgn Serial.begin() di firmware. 921600 (dulu 115200) karena stream
# sinyal mentah ~8 KB/s tidak muat nyaman di 115200. Firmware lama (115200) + GUI ini
# = tidak ada data terbaca -> upload firmware terbaru dulu.
SERIAL_BAUD = 921600
LEGACY_BAUD = 115200           # firmware sebelum stream mentah -- dicoba otomatis kalau 921600 sunyi
BAUD_PROBE_S = 7.0             # lama menunggu baris valid di satu baud sebelum ganti baud
SERIAL_NO_DATA_WARN_S = 25     # setelah sekian detik tanpa baris valid dari alat -> peringatan
LIVE_SHOW_S = 6.0              # panjang sinyal langsung yang ditampilkan di GUI (detik)
LIVE_REFRESH_MS = 150          # laju segar tampilan langsung
RAW_STALL_RESEND_S = 2.5       # kirim ulang 'S' (nyalakan stream) kalau belum ada baris RAW masuk
ECG_FS = 200                   # Hz, laju sampel ECG di firmware (SPS)
RAW_BUF_SECONDS = 40           # riwayat sampel mentah di memori utk memotong window 10 dtk
WINDOW_S = 10.0                # panjang window analisis di firmware (WINDOW_MS)
ADC_TO_MV = 3300.0 / (4095.0 * 1100.0)   # SAMA dgn konversi mV di ArrhythmiaDetector.cpp
SIGNAL_DIR = os.path.join(OUTPUT_DIR, "sinyal")
KONDISI_FILE_LABEL = {"istirahat": "Duduk", "tenang": "Berbaring", "lari": "PascaAktivitas"}
# Window step di firmware = 5 detik -- kalau REKAM aktif & subjek/kondisi
# sudah ditetapkan tapi tidak ada baris baru tersimpan selama ini, kemungkinan
# besar data HILANG DIAM-DIAM (device freeze/reset, WiFi putus, dll -- lihat
# insiden S01 kondisi "tenang" yg datanya nol padahal foto bukti ada).
REC_STALE_WARN_S = 18

KONDISI_OPTIONS = [
    ("istirahat", "A - Baseline Duduk (Istirahat)"),
    ("tenang",    "B - Baseline Berbaring (Tenang)"),
    ("lari",      "C - Pasca-Aktivitas (Lari/Tangga)"),
]

# PENTING: "received_wall_clock" DITAMBAHKAN DI AKHIR (bukan disisipkan di
# tengah) supaya baris LAMA di armor_data_gabungan.csv (207 baris, header versi
# sebelum kolom ini ada) tidak ikut bergeser posisi kolomnya -- baris lama
# cukup tidak punya nilai di kolom ini (dibaca sbg kosong/NaN oleh pandas),
# baris baru terisi normal. Lihat ensure_csv_header() utk migrasi header otomatis.
CSV_COLUMNS = [
    "subject_id", "kondisi", "timestamp_unix_ms", "t_rel_s",
    "verdict", "prob", "beat_count_window",
    "bpm_ecg", "bpm_ppg", "rmssd_ppg",
    "cv_rr", "r_amp_mean", "qrs_width_mean", "qrs_width_std",
    "st_level_mean", "st_level_std",
    "ref_hr_pulseox", "ref_spo2_pulseox", "catatan_operator",
    "received_wall_clock",
]

# ── PALET WARNA DASHBOARD (DARK THEME MODERN & INTERAKTIF) ──────────────
THEME = {
    "bg_root": "#0a0e17",           # Dark background canvas utama
    "bg_card": "#131b28",           # Permukaan card / container
    "bg_subcard": "#1c2637",        # Nested card / tombol / slot metrik
    "bg_card_head": "#0f1622",      # Header strip tiap card
    "bg_input": "#090d15",          # Inset input field / terminal log
    "border": "#28374d",            # Garis tepi subtle
    "border_light": "#374b68",      # Garis tepi terang / hover
    "text_primary": "#f8fafc",      # Teks utama (putih terang, tajam)
    "text_secondary": "#cbd5e1",    # Teks label (slate terang)
    "text_muted": "#8495ab",        # Teks petunjuk / catatan halus
    "accent_cyan": "#22d3ee",       # Aksen ECG / status cyan
    "accent_orange": "#fb923c",     # Aksen PPG / denyut nadi
    "accent_green": "#4ade80",      # Aksen sukses / normal / siap
    "accent_red": "#f87171",        # Aksen bahaya / aritmia / putus
    "accent_blue": "#0284c7",       # Aksen tombol utama / link
    "accent_purple": "#c084fc",     # Aksen variasi interval / metrik
    "accent_amber": "#fbbf24",      # Aksen peringatan / perhatian
    # Status badges semantik untuk Dark Theme:
    "badge_green_bg": "#0d2b1a",
    "badge_green_fg": "#4ade80",
    "badge_green_border": "#166534",
    "badge_red_bg": "#341417",
    "badge_red_fg": "#f87171",
    "badge_red_border": "#991b1b",
    "badge_amber_bg": "#33220c",
    "badge_amber_fg": "#fbbf24",
    "badge_amber_border": "#854d0e",
    # Tombol aksi interaktif:
    "btn_primary": "#0284c7",
    "btn_primary_hover": "#0369a1",
    "btn_rec_start": "#15803d",
    "btn_rec_start_hover": "#16a34a",
    "btn_rec_stop": "#dc2626",
    "btn_rec_stop_hover": "#b91c1c",
    "btn_subcard_hover": "#27354c",
}



def ensure_csv_header():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    is_new = not os.path.exists(CSV_PATH) or os.path.getsize(CSV_PATH) == 0
    if is_new:
        with open(CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerow(CSV_COLUMNS)
        return is_new

    # File sudah ada (data lama S01-S05) -- cek apakah header-nya versi lama
    # (kolom baru ditambahkan belakangan, mis. "received_wall_clock"). Kalau
    # header lama PERSIS cocok sbg awalan (prefix) dari CSV_COLUMNS sekarang,
    # cukup timpa BARIS HEADER saja (baris 1) ke versi baru -- baris data lama
    # di bawahnya TIDAK disentuh sama sekali, cuma akan kosong di kolom baru
    # itu saat dibaca ulang (aman, bukan pergeseran posisi kolom).
    try:
        with open(CSV_PATH, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            old_header = next(reader, [])
    except Exception:
        old_header = []

    if old_header and old_header != CSV_COLUMNS:
        if CSV_COLUMNS[:len(old_header)] == old_header:
            with open(CSV_PATH, "r", encoding="utf-8-sig", newline="") as f:
                rest = f.read().split("\n", 1)
                body = rest[1] if len(rest) > 1 else ""
            with open(CSV_PATH, "w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerow(CSV_COLUMNS)
                f.write(body)
        # Kalau BUKAN sekadar prefix (skema lama benar2 beda), sengaja TIDAK
        # diapa-apakan -- lebih aman biarkan operator sadar manual drpd GUI
        # menebak dan berisiko merusak data lama.
    return is_new


def count_existing_rows():
    if not os.path.exists(CSV_PATH):
        return 0
    try:
        with open(CSV_PATH, "r", encoding="utf-8-sig") as f:
            n = sum(1 for line in f if line.strip())
        return max(0, n - 1)
    except Exception:
        return 0


def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


def ppg_display_filter(ir):
    """Filter HANYA utk tampilan PPG: bandpass 0.5-6 Hz zero-phase (scipy); tanpa scipy,
    pengurangan rata-rata bergerak. Fitur & verdict TIDAK memakai ini (dihitung di alat)."""
    try:
        if sp_signal is None:
            raise ValueError("scipy tidak ada")
        sos = sp_signal.butter(2, [0.5, 6.0], btype="band", fs=100.0, output="sos")
        return sp_signal.sosfiltfilt(sos, ir - ir.mean())
    except Exception:
        k = 150
        return ir - np.convolve(ir, np.ones(k) / k, mode="same")


def render_signal_png(job):
    """Satu gambar: ECG + PPG (kiri) dan panel parameter (kanan). Dipakai utk gambar tiap
    window 10 dtk (job["w"] = hasil window itu) dan gambar manual (job["w"] bisa None).
    Dipanggil dari thread gambar (API OO matplotlib, tanpa pyplot) -- aman terhadap UI."""
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    S = np.asarray(job["samples"], dtype=float)   # t_ms, ecg_raw, ecg_ac, loff, ir, red, fresh, rpk, pbt
    has_w = bool(job["w"])
    live = job.get("live") or {}
    w = dict(job["w"]) if has_w else {}
    if not has_w:      # belum ada window selesai (gambar manual awal sesi): pakai HR langsung dari alat
        w["bpm_ecg"], w["bpm_ppg"] = live.get("ecg_bpm", 0), live.get("ppg_bpm", 0)
    row = job["row"]
    BG, AX_BG, GRID, TXT = "#2b2b2b", "#1e1e1e", "#4a4a4a", "#e5e7eb"
    ECG_C, PPG_C, MARK_PPG = "#32e332", "#22d3ee", "#fb923c"

    t_end = float(job["ts_ms"])
    tx = (S[:, 0] - t_end) / 1000.0 + WINDOW_S            # 0 .. 10 detik
    ecg = S[:, 2] * ADC_TO_MV                              # AC setelah baseline lambat, dalam mV
    loff = S[:, 3] > 0
    cover_s = max((S[-1, 0] - S[0, 0]) / 1000.0 + 1.0 / ECG_FS, 1e-6)
    fs_eff = len(S) / cover_s

    fig = Figure(figsize=(12.5, 6.9), dpi=110, facecolor=BG)
    FigureCanvasAgg(fig)
    gs = fig.add_gridspec(2, 2, width_ratios=[3.7, 1.3], hspace=0.30, wspace=0.10,
                          left=0.055, right=0.985, top=0.885, bottom=0.145)
    ax_e, ax_p = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[1, 0])
    panel = fig.add_subplot(gs[:, 1])
    for ax in (ax_e, ax_p):
        ax.set_facecolor(AX_BG)
        ax.grid(True, color=GRID, alpha=0.35, linewidth=0.6)
        ax.tick_params(colors=TXT, labelsize=8)
        for sp in ax.spines.values():
            sp.set_color(GRID)
        ax.set_xlim(0, WINDOW_S)
    panel.set_facecolor(BG)
    panel.axis("off")

    # ── ECG ──
    ax_e.plot(tx, ecg, color=ECG_C, linewidth=1.0, label="ECG (AC)")
    lo, hi = np.percentile(ecg, [0.5, 99.5])
    pad = max((hi - lo) * 0.15, 0.05)
    ax_e.set_ylim(lo - pad, hi + pad)
    if loff.any():
        ax_e.fill_between(tx, lo - pad, hi + pad, where=loff, color="#ef4444", alpha=0.20,
                          step="mid", label="Leads OFF")
    r_idx = np.where(S[:, 7] > 0)[0]
    rx, ry = [], []
    for i in r_idx:
        a, b = max(0, i - 10), min(len(ecg), i + 11)
        k = a + int(np.argmax(np.abs(ecg[a:b])))
        rx.append(tx[k]); ry.append(ecg[k])
    if rx:
        ax_e.plot(rx, ry, "o", color="#ef4444", markersize=6, label="R-peak (dipakai alat)")
    ax_e.set_ylabel("Amplitudo (mV)", color=TXT, fontsize=9)
    ax_e.set_title(f"ECG (AD8232)  |  HR {w.get('bpm_ecg', 0):.0f} bpm  |  {len(r_idx)} R-peak valid",
                   color=ECG_C, fontsize=10, loc="left")
    # Legenda di baris judul (di atas grafik), bukan di dalam -- di dalam ia menutupi
    # R-peak/puncak PPG di sisi kanan.
    ax_e.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=3, borderaxespad=0.2, fontsize=7,
                frameon=False, labelcolor=TXT)
    ax_e.tick_params(labelbottom=False)

    # ── PPG ──
    fresh = S[:, 6] > 0
    tp, ir = tx[fresh], S[fresh, 4]
    finger = bool(job.get("finger"))
    if len(ir) >= 40 and np.ptp(ir) > 0:
        ppg = ppg_display_filter(ir)
        ax_p.plot(tp, ppg, color=PPG_C, linewidth=1.4, label="PPG IR (tampilan terfilter)")
        plo, phi = np.percentile(ppg, [0.5, 99.5])
        ppad = max((phi - plo) * 0.2, 1.0)
        ax_p.set_ylim(plo - ppad, phi + ppad)
        bx, by = [], []
        for t_b in tx[S[:, 8] > 0]:
            m = np.abs(tp - t_b) <= 0.15
            if m.any():
                j = int(np.argmax(ppg[m]))
                bx.append(tp[m][j]); by.append(ppg[m][j])
        if bx:
            ax_p.plot(bx, by, "o", color=MARK_PPG, markersize=6, label="Denyut PPG (dipakai alat)")
        ax_p.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2, borderaxespad=0.2, fontsize=7,
                    frameon=False, labelcolor=TXT)
    else:
        ax_p.text(0.5, 0.5, "Tidak ada sinyal PPG", transform=ax_p.transAxes, ha="center",
                  color="#9ca3af", fontsize=11)
    spo2 = job.get("spo2") or 0
    ax_p.set_title(f"PPG (MAX30102)  |  HR {w.get('bpm_ppg', 0):.0f} bpm  |  SpO2 "
                   f"{('%d%%' % spo2) if spo2 else '-'}  |  jari {'terdeteksi' if finger else 'TIDAK terdeteksi'}",
                   color=PPG_C, fontsize=10, loc="left")
    ax_p.set_xlabel("Waktu dalam window (detik)", color=TXT, fontsize=9)
    ax_p.set_ylabel("Amplitudo (a.u.)", color=TXT, fontsize=9)

    # ── Panel parameter ──
    verdict = int(w.get("verdict", 0)) if has_w else 0
    prob = float(w.get("prob", 0.0)) if has_w else 0.0
    def val(key, fmt):          # tanpa window, w hanya berisi HR langsung (bpm_ecg/bpm_ppg)
        return format(float(w[key]), fmt) if key in w else "-"
    def pair(k1, k2, fmt):
        a, b = val(k1, fmt), val(k2, fmt)
        return "-" if "-" in (a, b) else f"{a}±{b}"
    y = 0.985
    def put(txt, color=TXT, size=9, weight="normal", dy=0.043, mono=True, **kw):
        nonlocal y
        panel.text(0.0, y, txt, transform=panel.transAxes, color=color, fontsize=size,
                   fontweight=weight, va="top", family="monospace" if mono else None, **kw)
        y -= dy
    if has_w:
        put("ARITMIA" if verdict else "NORMAL", color="white", size=15, weight="bold", dy=0.085, mono=False,
            bbox=dict(boxstyle="round,pad=0.35", fc="#7f1d1d" if verdict else "#064e3b",
                      ec="#ef4444" if verdict else "#10b981"))
        put(f"prob. aritmia {prob*100:5.1f}% ({prob:.3f})", size=8.5)
        put("verdict = voting 11 window", color="#9ca3af", size=7.5, dy=0.06)
    else:
        put("MENUNGGU WINDOW", color="white", size=12, weight="bold", dy=0.085, mono=False,
            bbox=dict(boxstyle="round,pad=0.35", fc="#374151", ec="#6b7280"))
        put("belum ada hasil analisis", size=8.5)
        put("(butuh ±15 dtk sinyal valid)", color="#9ca3af", size=7.5, dy=0.06)
    put("DETAK", color=PPG_C, weight="bold", dy=0.036)
    put(f"HR ECG   {val('bpm_ecg', '.1f').rjust(7)} bpm")
    put(f"HR PPG   {val('bpm_ppg', '.1f').rjust(7)} bpm")
    put(f"SpO2     {(str(spo2) if spo2 else '-').rjust(7)} %")
    put(f"RMSSD PPG{val('rmssd_ppg', '.1f').rjust(7)} ms", dy=0.058)
    put("HRV & MORFOLOGI", color=PPG_C, weight="bold", dy=0.036)
    put(f"CV RR    {val('cv_rr', '.4f').rjust(7)}")
    put(f"R-amp    {val('r_amp_mean', '.3f').rjust(7)} mV")
    put(f"QRS      {pair('qrs_width_mean', 'qrs_width_std', '.1f')} ms")
    put(f"ST       {pair('st_level_mean', 'st_level_std', '.3f')} mV")
    beats = str(int(w["beat_count"])) if has_w and "beat_count" in w else "-"
    put(f"Beat/win {beats.rjust(7)}", dy=0.058)
    ref_hr, ref_sp = row.get("ref_hr_pulseox", ""), row.get("ref_spo2_pulseox", "")
    put("REFERENSI (operator)", color=PPG_C, weight="bold", dy=0.036)
    put(f"HR {ref_hr or '-'} bpm | SpO2 {ref_sp or '-'} %")
    note = (row.get("catatan_operator") or "").strip()
    put(("Cat: " + note[:26]) if note else "Cat: -", size=8, dy=0.058)
    put("KUALITAS SINYAL", color=PPG_C, weight="bold", dy=0.036)
    put(f"ECG {len(S)} smp ({fs_eff:.0f} Hz)", size=8.5)
    put(f"PPG {int(fresh.sum())} smp", size=8.5)
    put(f"Leads OFF {loff.mean()*100:.0f}% waktu", size=8.5)

    t_part = (f"t = {job['t_rel_s']:.0f} s dari awal kondisi" if job.get("t_rel_s") is not None
              else "gambar manual")
    fig.suptitle(f"{job['subject']}  |  {dict(KONDISI_OPTIONS).get(job['kondisi'], 'Kondisi belum dipilih')}  |  "
                 f"{job['wall']}  |  {t_part}",
                 color="white", fontsize=12, fontweight="bold", x=0.055, ha="left", y=0.965)
    if job.get("param_note"):
        fig.text(0.055, 0.050, job["param_note"], color="#fbbf24", fontsize=8)
    fig.text(0.055, 0.022,
             "ECG = sinyal AC yg diproses detektor di alat (tanpa filter tambahan). PPG difilter 0.5-6 Hz "
             "HANYA utk tampilan. Fitur & verdict dihitung di alat dari sinyal mentah.",
             color="#9ca3af", fontsize=7)
    fig.savefig(job["path"], dpi=110, facecolor=BG)


class LoggerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("ARMOR | Pencatatan Pengujian ECG + PPG")
        # Tinggi jendela dibatasi ke layar: 920 px melebihi layar efektif 864 px (1080p @125%),
        # sehingga bagian bawah (tombol REKAM, log) keluar layar. 75 px = bilah judul + taskbar.
        win_w = min(1240, self.root.winfo_screenwidth() - 20)
        win_h = min(920, self.root.winfo_screenheight() - 75)
        self.root.geometry(f"{win_w}x{win_h}")
        self.root.minsize(min(1100, win_w), min(700, win_h))
        self.root.configure(bg=THEME["bg_root"])
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        # Style TTK untuk Dark Theme
        self.style = ttk.Style()
        try:
            if "clam" in self.style.theme_names():
                self.style.theme_use("clam")
            self.style.configure(
                "TSpinbox",
                fieldbackground=THEME["bg_input"],
                background=THEME["bg_subcard"],
                foreground=THEME["text_primary"],
                arrowcolor=THEME["text_secondary"],
                bordercolor=THEME["border"],
                lightcolor=THEME["border"],
                darkcolor=THEME["border"],
            )
        except Exception:
            pass

        self.cfg = load_config()
        self._check_other_instance_running()

        self.polling = False
        self.poll_thread = None
        self.conn_mode = "wifi"   # "wifi" atau "com" -- lihat _build_modern_ui
        self.serial_conn = None
        self.recording = False
        self.subject_id = None
        self.kondisi_key = None
        self.ref_hr = ""
        self.ref_spo2 = ""
        self.note_once = ""
        self.window_start_ms = None
        self.row_count = 0
        self.last_seen_ts = None
        self.sheets_ok_count = 0
        self.sheets_unconf_count = 0   # balasan lambat (timeout baca) -- biasanya SUDAH masuk
        self.sheets_fail_count = 0     # gagal tersambung ke Google (pasti belum masuk)
        self.prev_feat_sig = None      # tanda tangan fitur window sebelumnya (deteksi window basi)
        self.stale_skipped = 0
        # Jam dinding LAPTOP saat window TERSIMPAN terakhir (time.monotonic(),
        # bukan ts_ms dari ESP32 -- ts_ms ikut reset ke ~0 tiap device reboot,
        # jadi TIDAK BISA dipakai mendeteksi "sudah berapa lama tidak ada data
        # masuk". Dipakai _poll_ui_queue utk peringatan "data berhenti masuk"
        # -- insiden S01 kondisi "tenang" yg datanya nol sama sekali padahal
        # foto buktinya ada, seharusnya tertangkap lewat ini kalau sudah aktif.
        self.last_saved_monotonic = None
        self.stale_warned = False

        # Buffer rolling utk visualisasi real-time tren parameter (60 window terakhir)
        self.viz_t = deque(maxlen=60)
        self.viz_bpm_ecg = deque(maxlen=60)
        self.viz_bpm_ppg = deque(maxlen=60)
        self.viz_prob = deque(maxlen=60)
        self.viz_verdict = deque(maxlen=60)

        # ── Sinyal MENTAH (khusus mode COM) ──
        # raw_enabled = cermin bool dari checkbox (dibaca thread serial; Tk var tidak
        # boleh disentuh dari thread lain). Buffer menampung RAW_BUF_SECONDS detik sampel
        # terakhir utk memotong tepat 10 dtk window yg baru selesai dianalisis alat.
        self.raw_enabled_var = tk.BooleanVar(value=bool(self.cfg.get("raw_capture", SIGNAL_IMAGES_OK)))
        self.raw_enabled = self.raw_enabled_var.get()
        self.raw_lock = threading.Lock()
        self.raw_buf = deque(maxlen=ECG_FS * RAW_BUF_SECONDS)
        # Telemetri 20 Hz alat (baris 11 kolom): angka LANGSUNG tanpa menunggu window pertama.
        self.telem = {"ecg_bpm": 0, "ppg_bpm": 0, "spo2": 0, "finger": 0, "leads_off": 1, "t": None}
        self.legacy_fw = False         # True = alat masih firmware lama (115200, tanpa stream RAW)
        self.have_window = False       # sudah ada hasil window sejak tersambung?
        self.last_window_w = None      # window valid terakhir (utk gambar manual)
        self.last_window_mono = None
        self.plot_tab = "trend"        # "live" (sinyal langsung, mode COM) atau "trend"
        self.live_ylim = {}
        self.raw_rec_lock = threading.Lock()
        self.raw_rec_file = None
        self.raw_rec_writer = None
        self.raw_rec_key = None
        self.raw_rec_flush_t = 0.0
        self._last_raw_mono = None     # kapan baris RAW terakhir masuk (thread serial)
        self._last_valid_mono = None   # kapan baris valid APA PUN terakhir masuk
        self._rate_n = self._rate_ppg = 0
        self._rate_t0 = self._rate_t1 = None
        self.img_count = 0

        self.ui_queue = queue.Queue()
        self.sheets_queue = queue.Queue()
        for _ in range(SHEETS_WORKERS):
            threading.Thread(target=self._sheets_worker, daemon=True).start()
        self.img_queue = queue.Queue(maxsize=60)
        threading.Thread(target=self._image_worker, daemon=True).start()

        self._build_modern_ui()
        # Trace pada subject_var baru nyala SETELAH nilai awal "1" di-set oleh
        # IntVar(value=1) -- jadi tanpa baris ini, Subjek #1 yg sudah tertulis
        # di spinner TIDAK otomatis aktif sampai operator mengubah angkanya.
        # Dipanggil manual sekali di sini supaya benar2 tidak ada celah "lupa".
        self._safe_set_subject()
        is_new = ensure_csv_header()
        self.row_count = 0 if is_new else count_existing_rows()
        self.rowcount_lbl.config(text=f"{self.row_count}")
        self.chip_csv.config(text=f"Tersimpan: {self.row_count} baris")
        self._log(f"[LOGGER] File CSV siap: {CSV_PATH} ({'File baru dibuat' if is_new else str(self.row_count) + ' baris data terdahulu'})")
        self.root.after(100, self._poll_ui_queue)
        self.root.after(LIVE_REFRESH_MS, self._update_live)

    # ── LOCK FILE: CEGAH 2 INSTANCE GUI JALAN BERSAMAAN ──────────────────
    # Ditemukan dari forensik data S05: kondisi "tenang" punya DUA deret
    # window yg hampir sama tapi beda ~200ms, dgn kondisi/subjek yg bisa beda
    # -- pola yg cocok dgn 2 proses GUI independen SAMA-SAMA polling ESP32 yg
    # sama dan SAMA-SAMA menulis ke armor_data_gabungan.csv yg sama (gampang
    # kejadian saat buru-buru: klik 2x run di VS Code, jendela lama ternyata
    # belum benar2 tertutup). Lock file + heartbeat ini mendeteksi & memperingatkan
    # kalau itu terjadi lagi.
    def _check_other_instance_running(self):
        try:
            if os.path.exists(LOCK_PATH):
                age_s = time.time() - os.path.getmtime(LOCK_PATH)
                if age_s < 5:
                    proceed = messagebox.askyesno(
                        "GUI lain terdeteksi masih berjalan",
                        "Sepertinya SATU LAGI jendela logger ini sudah aktif "
                        "(lock file masih 'hidup', diperbarui <5 detik lalu).\n\n"
                        "Menjalankan 2 instance sekaligus akan membuat data "
                        "DUPLIKAT/TERCAMPUR di CSV & Sheets (ini pernah terjadi).\n\n"
                        "Lanjutkan membuka jendela BARU ini juga? (Disarankan: Tidak -- "
                        "tutup dulu jendela lain sebelum lanjut)"
                    )
                    if not proceed:
                        self.root.destroy()
                        raise SystemExit(0)
        except SystemExit:
            raise
        except Exception:
            pass
        self._write_lock_heartbeat()

    def _write_lock_heartbeat(self):
        try:
            with open(LOCK_PATH, "w", encoding="utf-8") as f:
                f.write(str(os.getpid()))
        except Exception:
            pass
        self.root.after(2000, self._write_lock_heartbeat)

    # ── HELPER UI: HOVER EFFECTS & CARD BUILDER ─────────────────────────
    def _bind_hover(self, widget, normal_bg, hover_bg):
        widget.bind("<Enter>", lambda e: widget.config(bg=hover_bg) if widget["state"] != "disabled" else None)
        widget.bind("<Leave>", lambda e: widget.config(bg=normal_bg) if widget["state"] != "disabled" else None)

    def _create_card(self, parent, title_text, icon=""):
        card = tk.Frame(parent, bg=THEME["bg_card"], highlightbackground=THEME["border"], highlightthickness=1)
        header = tk.Frame(card, bg=THEME["bg_card_head"], height=28)
        header.pack(fill="x", side="top")
        full_title = f"{icon}  {title_text}" if icon else title_text
        lbl = tk.Label(header, text=full_title, font=("Segoe UI", 9, "bold"),
                       bg=THEME["bg_card_head"], fg=THEME["text_primary"], padx=10, pady=3)
        lbl.pack(side="left")
        body = tk.Frame(card, bg=THEME["bg_card"], padx=10, pady=4)
        body.pack(fill="both", expand=True)
        return card, body

    # ── BUILD MODERN UI ──────────────────────────────────────────────────
    def _build_modern_ui(self):
        # 1. TOP NAVBAR / HEADER BAR
        top_bar = tk.Frame(self.root, bg=THEME["bg_card"], highlightbackground=THEME["border"], highlightthickness=1, height=54)
        top_bar.pack(fill="x", side="top", padx=10, pady=(8, 6))

        # Brand / Title
        brand_frame = tk.Frame(top_bar, bg=THEME["bg_card"])
        brand_frame.pack(side="left", padx=12, pady=6)
        
        t_frame = tk.Frame(brand_frame, bg=THEME["bg_card"])
        t_frame.pack(anchor="w")
        tk.Label(t_frame, text="ARMOR  /  PENCATATAN PENGUJIAN", font=("Segoe UI", 12, "bold"),
             bg=THEME["bg_card"], fg=THEME["text_primary"]).pack(side="left")
        badge_hw = tk.Label(t_frame, text="ECG + PPG", font=("Segoe UI", 8, "bold"),
                            bg=THEME["badge_green_bg"], fg=THEME["badge_green_fg"],
                            highlightbackground=THEME["badge_green_border"], highlightthickness=1,
                            padx=7, pady=1)
        badge_hw.pack(side="left", padx=8)


        # Status Chips (Right side of topbar)
        status_bar = tk.Frame(top_bar, bg=THEME["bg_card"])
        status_bar.pack(side="right", padx=12, pady=6)

        self.chip_wifi = tk.Label(status_bar, text="Alat: belum terhubung", font=("Segoe UI", 8, "bold"),
                                  bg=THEME["badge_red_bg"], fg=THEME["badge_red_fg"], padx=9, pady=4,
                                  highlightbackground=THEME["badge_red_border"], highlightthickness=1)
        self.chip_wifi.pack(side="left", padx=4)

        self.chip_sheets = tk.Label(status_bar, text="Online: menunggu rekaman", font=("Segoe UI", 8, "bold"),
                                    bg=THEME["bg_subcard"], fg=THEME["text_secondary"], padx=9, pady=4,
                                    highlightbackground=THEME["border"], highlightthickness=1)
        self.chip_sheets.pack(side="left", padx=4)

        self.chip_csv = tk.Label(status_bar, text="Tersimpan: 0 baris", font=("Segoe UI", 8, "bold"),
                                 bg=THEME["bg_subcard"], fg=THEME["text_secondary"], padx=9, pady=4,
                                 highlightbackground=THEME["border"], highlightthickness=1)
        self.chip_csv.pack(side="left", padx=4)

        # 2. MAIN CONTAINER (TWO PANELS: LEFT CONTROL, RIGHT TELEMETRY)
        main_body = tk.Frame(self.root, bg=THEME["bg_root"])
        main_body.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        # Panel Kiri (Control & Data Setup) - Lebar tetap responsif
        left_panel = tk.Frame(main_body, bg=THEME["bg_root"], width=390)
        left_panel.pack(side="left", fill="y", padx=(0, 6))
        left_panel.pack_propagate(False)

        # Panel Kanan (Visualisasi, Metric Grid & Live Log)
        right_panel = tk.Frame(main_body, bg=THEME["bg_root"])
        right_panel.pack(side="right", fill="both", expand=True, padx=(4, 0))

        # ── KONTROL PANEL KIRI ──
        # Card 1: Koneksi ESP32 (WiFi atau COM Serial) & Sheets
        c_conn, b_conn = self._create_card(left_panel, "01  Koneksi alat")
        c_conn.pack(fill="x", pady=(0, 6))

        # Pemilih mode: WiFi (default, tanpa kabel) atau COM Serial (cadangan
        # kalau WiFi lambat/delay/tidak stabil di lapangan -- keluhan nyata
        # dari pengujian 5 subjek: "pembacaan tidak real time, sangat delay").
        mode_row = tk.Frame(b_conn, bg=THEME["bg_card"])
        mode_row.pack(fill="x", pady=(0, 4))
        tk.Label(mode_row, text="Koneksi:", font=("Segoe UI", 9, "bold"), bg=THEME["bg_card"],
                 fg=THEME["text_primary"], width=9, anchor="w").pack(side="left")
        self.mode_btn_wifi = tk.Button(mode_row, text="WiFi", font=("Segoe UI", 8, "bold"),
                                       relief="flat", bd=0, padx=10, pady=3, cursor="hand2",
                                       command=lambda: self._set_conn_mode("wifi"))
        self.mode_btn_wifi.pack(side="left", padx=(0, 4))
        self.mode_btn_com = tk.Button(mode_row, text="USB Serial", font=("Segoe UI", 8, "bold"),
                                      relief="flat", bd=0, padx=10, pady=3, cursor="hand2",
                                      command=lambda: self._set_conn_mode("com"))
        self.mode_btn_com.pack(side="left")

        # Baris WiFi (IP)
        self.ip_row = tk.Frame(b_conn, bg=THEME["bg_card"])
        self.ip_row.pack(fill="x", pady=2)
        tk.Label(self.ip_row, text="IP ESP32:", font=("Segoe UI", 9, "bold"), bg=THEME["bg_card"],
                 fg=THEME["text_primary"], width=9, anchor="w").pack(side="left")
        self.ip_var = tk.StringVar(value=self.cfg.get("esp32_ip", ""))
        self.ip_entry = tk.Entry(self.ip_row, textvariable=self.ip_var, font=("Consolas", 10, "bold"),
                                 bg=THEME["bg_input"], fg=THEME["text_primary"],
                                 insertbackground=THEME["accent_cyan"],
                                 highlightbackground=THEME["border"], highlightcolor=THEME["accent_cyan"],
                                 highlightthickness=1, relief="flat")
        self.ip_entry.pack(side="left", fill="x", expand=True, padx=(2, 6), ipady=3)

        # Baris COM Serial (port) -- disembunyikan sampai mode "com" dipilih
        self.com_row = tk.Frame(b_conn, bg=THEME["bg_card"])
        tk.Label(self.com_row, text="Port COM:", font=("Segoe UI", 9, "bold"), bg=THEME["bg_card"],
                 fg=THEME["text_primary"], width=9, anchor="w").pack(side="left")
        self.com_var = tk.StringVar(value=self.cfg.get("com_port", "COM3"))
        self.com_entry = tk.Entry(self.com_row, textvariable=self.com_var, font=("Consolas", 10, "bold"),
                                  bg=THEME["bg_input"], fg=THEME["text_primary"],
                                  insertbackground=THEME["accent_cyan"],
                                  highlightbackground=THEME["border"], highlightcolor=THEME["accent_cyan"],
                                  highlightthickness=1, relief="flat")
        self.com_entry.pack(side="left", fill="x", expand=True, padx=(2, 6), ipady=3)
        self.mode_row = mode_row

        # (Opsi "Simpan sinyal mentah + gambar" ada di bar tab panel kanan -- panel kiri sudah
        # penuh di layar 864 px; panel kanan elastis. Lihat _build_right_telemetry_panel.)

        self.connect_btn = tk.Button(b_conn, text="Hubungkan ke alat", font=("Segoe UI", 9, "bold"),
                         bg=THEME["btn_primary"], fg="#ffffff", activebackground=THEME["btn_primary_hover"],
                         activeforeground="#ffffff", relief="flat", bd=0, padx=12, pady=5,
                                     command=self.toggle_connect, cursor="hand2")
        self.connect_btn.pack(fill="x", pady=(3, 0))
        self._bind_hover(self.connect_btn, THEME["btn_primary"], THEME["btn_primary_hover"])

        self._set_conn_mode("wifi")   # set tampilan awal + style tombol mode

        # Status text koneksi
        self.conn_status_lbl = tk.Label(b_conn, text="Belum terhubung. Periksa alamat IP di layar alat.",
                                        font=("Segoe UI", 8, "bold"), bg=THEME["bg_card"], fg=THEME["accent_red"], anchor="w")
        self.conn_status_lbl.pack(fill="x", pady=(3, 4))

        # Sheets row (compact)
        sheets_row = tk.Frame(b_conn, bg=THEME["bg_card"])
        sheets_row.pack(fill="x", pady=(4, 0))
        tk.Label(sheets_row, text="Apps Script:", font=("Segoe UI", 8, "bold"), bg=THEME["bg_card"],
                 fg=THEME["text_secondary"], width=9, anchor="w").pack(side="left")
        self.sheets_url_var = tk.StringVar(value=self.cfg.get("apps_script_url", DEFAULT_APPS_SCRIPT_URL))
        self.sheets_entry = tk.Entry(sheets_row, textvariable=self.sheets_url_var, font=("Consolas", 8),
                                     bg=THEME["bg_input"], fg=THEME["text_secondary"],
                                     insertbackground=THEME["accent_cyan"],
                                     highlightbackground=THEME["border"], highlightthickness=1, relief="flat")
        self.sheets_entry.pack(side="left", fill="x", expand=True, padx=(2, 0), ipady=2)
        self.sheets_status_lbl = tk.Label(b_conn, text="Salinan online: siap (opsional)",
                                          font=("Segoe UI", 8), bg=THEME["bg_card"], fg=THEME["text_muted"], anchor="w")
        # (Tidak di-pack: layar efektif 864 px tak muat; ringkasan Sheets sudah ada di chip "Online:" bilah atas.)

        # Card 2: Subjek & Protokol Kondisi
        c_subj, b_subj = self._create_card(left_panel, "02  Subjek dan kondisi")
        c_subj.pack(fill="x", pady=(0, 6))

        # Baris Subjek
        subj_row = tk.Frame(b_subj, bg=THEME["bg_card"])
        subj_row.pack(fill="x", pady=2)
        tk.Label(subj_row, text="Subjek:", font=("Segoe UI", 9, "bold"), bg=THEME["bg_card"],
                 fg=THEME["text_primary"], width=9, anchor="w").pack(side="left")
        self.subject_var = tk.IntVar(value=1)
        # Tombol "Tetapkan" DIHAPUS TOTAL (bukan cuma dibuat opsional) atas
        # permintaan eksplisit -- itu penyebab data S01 dkk tidak terekam krn
        # operator lupa menekannya di tengah pengujian yg hectic. Sekarang
        # TIDAK ADA cara utk lupa: subjek aktif OTOMATIS & SATU-SATUNYA jalan
        # begitu angkanya berubah (spinner +/- atau diketik langsung).
        self.subject_var.trace_add("write", lambda *a: self._safe_set_subject())

        # Stepper tombol - dan +
        step_frame = tk.Frame(subj_row, bg=THEME["bg_card"])
        step_frame.pack(side="left")
        
        btn_dec = tk.Button(step_frame, text="◀", font=("Segoe UI", 8, "bold"), bg=THEME["bg_subcard"],
                            fg=THEME["text_primary"], activebackground=THEME["btn_subcard_hover"], relief="flat", bd=0,
                            highlightbackground=THEME["border"], highlightthickness=1,
                            command=lambda: self._adjust_subject(-1), padx=7, pady=2, cursor="hand2")
        btn_dec.pack(side="left")
        self._bind_hover(btn_dec, THEME["bg_subcard"], THEME["btn_subcard_hover"])

        self.subj_spin = ttk.Spinbox(step_frame, from_=1, to=99, textvariable=self.subject_var, width=4)
        self.subj_spin.pack(side="left", padx=4)

        btn_inc = tk.Button(step_frame, text="▶", font=("Segoe UI", 8, "bold"), bg=THEME["bg_subcard"],
                            fg=THEME["text_primary"], activebackground=THEME["btn_subcard_hover"], relief="flat", bd=0,
                            highlightbackground=THEME["border"], highlightthickness=1,
                            command=lambda: self._adjust_subject(+1), padx=7, pady=2, cursor="hand2")
        btn_inc.pack(side="left")
        self._bind_hover(btn_inc, THEME["bg_subcard"], THEME["btn_subcard_hover"])

        self.subject_lbl = tk.Label(b_subj, text="Subjek belum dipilih",
                        font=("Segoe UI", 9, "bold"), bg=THEME["badge_amber_bg"], fg=THEME["badge_amber_fg"],
                        padx=8, pady=2, anchor="w", highlightbackground=THEME["badge_amber_border"], highlightthickness=1)
        self.subject_lbl.pack(fill="x", pady=(3, 4))

        # Kondisi Buttons (Interactive Cards)
        # (Label "Pilih kondisi pengujian:" dibuang -- judul kartu sudah "Subjek dan kondisi".)
        self.kondisi_btns = {}
        for key, label in KONDISI_OPTIONS:
            btn = tk.Button(b_subj, text=f"[   ]  {label}", font=("Segoe UI", 8),
                            bg=THEME["bg_subcard"], fg=THEME["text_secondary"],
                            activebackground=THEME["btn_primary"], activeforeground="#ffffff",
                            relief="flat", bd=0, anchor="w", padx=9, pady=3,
                            highlightbackground=THEME["border"], highlightthickness=1,
                            command=lambda k=key: self.set_kondisi(k), cursor="hand2")
            btn.pack(fill="x", pady=2)
            self._bind_hover(btn, THEME["bg_subcard"], THEME["btn_subcard_hover"])
            self.kondisi_btns[key] = btn

        self.kondisi_lbl = tk.Label(b_subj, text="Kondisi belum dipilih",
                                    font=("Segoe UI", 8, "bold"), bg=THEME["bg_card"], fg=THEME["text_muted"], anchor="w")
        # (Tidak di-pack: tombol kondisi yang aktif sudah disorot biru -- baris ini cuma mengulang.)

        # Card 3: Referensi Pulse Oximeter & Catatan
        c_ref, b_ref = self._create_card(left_panel, "Referensi dan catatan  /  opsional")
        c_ref.pack(fill="x", pady=(0, 6))

        ref_row = tk.Frame(b_ref, bg=THEME["bg_card"])
        ref_row.pack(fill="x", pady=2)

        # HR Input
        tk.Label(ref_row, text="HR:", font=("Segoe UI", 9, "bold"), bg=THEME["bg_card"],
                 fg=THEME["text_primary"]).pack(side="left")
        self.ref_hr_var = tk.StringVar()
        hr_entry = tk.Entry(ref_row, textvariable=self.ref_hr_var, width=5, font=("Consolas", 10, "bold"),
                            bg=THEME["bg_input"], fg=THEME["text_primary"],
                            insertbackground=THEME["accent_cyan"],
                            highlightbackground=THEME["border"], highlightthickness=1, relief="flat")
        hr_entry.pack(side="left", padx=(3, 8), ipady=2)

        # SpO2 Input
        tk.Label(ref_row, text="SpO2%:", font=("Segoe UI", 9, "bold"), bg=THEME["bg_card"],
                 fg=THEME["text_primary"]).pack(side="left")
        self.ref_spo2_var = tk.StringVar()
        spo2_entry = tk.Entry(ref_row, textvariable=self.ref_spo2_var, width=5, font=("Consolas", 10, "bold"),
                              bg=THEME["bg_input"], fg=THEME["text_primary"],
                              insertbackground=THEME["accent_cyan"],
                              highlightbackground=THEME["border"], highlightthickness=1, relief="flat")
        spo2_entry.pack(side="left", padx=(3, 8), ipady=2)

        btn_catat = tk.Button(ref_row, text="Simpan referensi", font=("Segoe UI", 8, "bold"),
                      bg=THEME["btn_primary"], fg="#ffffff",
                      activebackground=THEME["btn_primary_hover"], relief="flat", bd=0, padx=8, pady=3,
                              command=self.catat_ref, cursor="hand2")
        btn_catat.pack(side="right")
        self._bind_hover(btn_catat, THEME["btn_primary"], THEME["btn_primary_hover"])

        self.ref_lbl = tk.Label(b_ref, text="Referensi terakhir: belum ada",
                                font=("Segoe UI", 8), bg=THEME["bg_card"], fg=THEME["text_muted"], anchor="w")
        self.ref_lbl.pack(fill="x", pady=(2, 6))

        # Catatan Operator
        note_row = tk.Frame(b_ref, bg=THEME["bg_card"])
        note_row.pack(fill="x", pady=(2, 0))
        self.note_var = tk.StringVar()
        self.note_entry = tk.Entry(note_row, textvariable=self.note_var, font=("Segoe UI", 8),
                                   bg=THEME["bg_input"], fg=THEME["text_primary"],
                                   insertbackground=THEME["accent_cyan"],
                                   highlightbackground=THEME["border"], highlightthickness=1, relief="flat")
        self.note_entry.pack(side="left", fill="x", expand=True, padx=(0, 6), ipady=3)
        btn_tempel = tk.Button(note_row, text="Pakai sekali", font=("Segoe UI", 8, "bold"),
                               bg=THEME["bg_subcard"], fg=THEME["text_primary"],
                               activebackground=THEME["btn_subcard_hover"], relief="flat", bd=0, padx=8, pady=3,
                               highlightbackground=THEME["border"], highlightthickness=1,
                               command=self.tempel_catatan, cursor="hand2")
        btn_tempel.pack(side="right")
        self._bind_hover(btn_tempel, THEME["bg_subcard"], THEME["btn_subcard_hover"])

        self.note_hint_lbl = tk.Label(b_ref, text="Catatan akan ditambahkan ke data berikutnya.",
                                      font=("Segoe UI", 8), bg=THEME["bg_card"], fg=THEME["text_muted"], anchor="w")
        self.note_hint_lbl.pack(fill="x", pady=(1, 0))

        # Card 4: Action Card Rekam (High Impact)
        c_rec, b_rec = self._create_card(left_panel, "03  Pencatatan")
        c_rec.pack(fill="x", pady=(0, 2))

        self.record_btn = tk.Button(b_rec, text="MULAI REKAM DATA",
                                    font=("Segoe UI", 11, "bold"),
                        bg=THEME["btn_rec_start"], fg="#ffffff",
                        activebackground=THEME["btn_rec_start_hover"], activeforeground="#ffffff",
                                    relief="flat", bd=0, pady=6,
                                    command=self.toggle_recording, cursor="hand2")
        self.record_btn.pack(fill="x", pady=(2, 4))
        self._bind_hover(self.record_btn, THEME["btn_rec_start"], THEME["btn_rec_start_hover"])

        rec_stat_row = tk.Frame(b_rec, bg=THEME["bg_card"])
        rec_stat_row.pack(fill="x")
        
        stat_box1 = tk.Frame(rec_stat_row, bg=THEME["bg_subcard"], padx=6, pady=2,
                             highlightbackground=THEME["border"], highlightthickness=1)
        stat_box1.pack(side="left", fill="both", expand=True, padx=(0, 4))
        tk.Label(stat_box1, text="STATUS REKAMAN", font=("Segoe UI", 8, "bold"),
             bg=THEME["bg_subcard"], fg=THEME["text_secondary"]).pack(anchor="w")
        self.rec_status_text = tk.Label(stat_box1, text="SIAP", font=("Segoe UI", 9, "bold"),
                        bg=THEME["bg_subcard"], fg=THEME["accent_green"])
        self.rec_status_text.pack(anchor="w")

        stat_box2 = tk.Frame(rec_stat_row, bg=THEME["bg_subcard"], padx=6, pady=2,
                             highlightbackground=THEME["border"], highlightthickness=1)
        stat_box2.pack(side="right", fill="both", expand=True, padx=(4, 0))
        tk.Label(stat_box2, text="DATA TERSIMPAN", font=("Segoe UI", 8, "bold"),
             bg=THEME["bg_subcard"], fg=THEME["text_secondary"]).pack(anchor="w")
        self.rowcount_lbl = tk.Label(stat_box2, text="0", font=("Consolas", 11, "bold"),
                                     bg=THEME["bg_subcard"], fg=THEME["accent_cyan"])
        self.rowcount_lbl.pack(anchor="w")

        # Indikator kesehatan rekam: insiden S01 kondisi "tenang" (foto bukti
        # ADA, baris CSV NOL) kemungkinan besar terjadi krn data berhenti
        # masuk diam-diam sementara operator tidak sadar (chip WiFi dulu juga
        # tidak update -- sudah diperbaiki terpisah). Label ini kasih
        # peringatan VISIBLE kalau REKAM aktif tapi tidak ada baris baru
        # tersimpan > REC_STALE_WARN_S detik.
        self.rec_health_lbl = tk.Label(b_rec, text="", font=("Segoe UI", 8, "bold"),
                                       bg=THEME["bg_card"], fg=THEME["text_muted"], anchor="w")
        self.rec_health_lbl.pack(fill="x", pady=(6, 0))

        # ── PANEL KANAN (TELEMETRI REAL-TIME & VISUALISASI) ──
        self._build_right_telemetry_panel(right_panel)

    def _build_right_telemetry_panel(self, parent):
        # 1. Diagnostic / Classification Banner Card
        top_diag = tk.Frame(parent, bg=THEME["bg_card"], highlightbackground=THEME["border"], highlightthickness=1)
        top_diag.pack(fill="x", pady=(0, 6))

        diag_inner = tk.Frame(top_diag, bg=THEME["bg_card"], padx=10, pady=5)
        diag_inner.pack(fill="x")

        # Left side: Verdict Banner
        self.class_lbl = tk.Label(diag_inner, text="Menunggu data dari alat",
                      font=("Segoe UI", 12, "bold"),
                      bg=THEME["bg_subcard"], fg=THEME["text_secondary"],
                      highlightbackground=THEME["border"], highlightthickness=1,
                                  padx=14, pady=8, anchor="center")
        self.class_lbl.pack(side="left", fill="x", expand=True, padx=(0, 10))

        # Right side: Arrhythmia Probability Badge
        prob_box = tk.Frame(diag_inner, bg=THEME["bg_subcard"], padx=12, pady=6,
                            highlightbackground=THEME["border"], highlightthickness=1)
        prob_box.pack(side="right")
        tk.Label(prob_box, text="SKOR DETEKSI", font=("Segoe UI", 7, "bold"),
                 bg=THEME["bg_subcard"], fg=THEME["text_secondary"]).pack(anchor="w")
        self.prob_lbl = tk.Label(prob_box, text="-- % (0.000)", font=("Consolas", 12, "bold"),
                     bg=THEME["bg_subcard"], fg=THEME["text_primary"])
        self.prob_lbl.pack(anchor="w")

        # 2. Ringkasan metrik dalam kisi sederhana
        c_param, b_param = self._create_card(
            parent, "Pembacaan terbaru  /  HR & SpO2 langsung, fitur per window 10 detik")
        c_param.pack(fill="x", pady=(0, 6))

        # Eight readouts in two rows, without nested card borders.
        param_grid = tk.Frame(b_param, bg=THEME["bg_card"])
        param_grid.pack(fill="x")

        self.param_defs = [
            ("bpm_ecg", "Detak jantung · ECG", "bpm", THEME["accent_cyan"]),
            ("bpm_ppg", "Denyut nadi · PPG", "bpm", THEME["accent_orange"]),
            ("rmssd_ppg", "Variasi denyut · RMSSD", "ms", THEME["accent_green"]),
            ("cv_rr", "Variasi interval · CV RR", "rasio", THEME["accent_purple"]),
            ("r_amp_mean", "Amplitudo puncak R", "mV", THEME["accent_cyan"]),
            ("qrs_width", "Durasi kompleks QRS", "ms", THEME["accent_orange"]),
            ("st_level", "Level segmen ST", "mV", THEME["accent_green"]),
            ("beat_count", "Jumlah denyut", "per window", THEME["text_secondary"]),
            ("spo2", "Saturasi oksigen · SpO2", "%", THEME["accent_green"]),
            ("sinyal", "Status sinyal", "", THEME["text_secondary"]),
        ]

        self.param_vals = {}
        for i, (key, title, unit, color) in enumerate(self.param_defs):
            r, c = divmod(i, 4)
            tile = tk.Frame(param_grid, bg=THEME["bg_subcard"],
                            highlightbackground=THEME["border"], highlightthickness=1,
                            padx=10, pady=3)
            tile.grid(row=r, column=c, columnspan=3 if key == "sinyal" else 1,
                      sticky="nsew", padx=3, pady=3)
            param_grid.columnconfigure(c, weight=1)

            t_box = tk.Frame(tile, bg=THEME["bg_subcard"])
            t_box.pack(fill="x")
            tk.Label(t_box, text=title, font=("Segoe UI", 8, "bold"),
                     bg=THEME["bg_subcard"], fg=THEME["text_secondary"]).pack(side="left")
            tk.Label(t_box, text=unit, font=("Segoe UI", 8, "bold"),
                     bg=THEME["bg_subcard"], fg=color).pack(side="right")

            v_lbl = tk.Label(tile, text="-", font=("Consolas", 10 if key == "sinyal" else 14, "bold"),
                         bg=THEME["bg_subcard"], fg=color)
            v_lbl.pack(anchor="w", pady=(1 if key != "sinyal" else 7, 0))
            self.param_vals[key] = v_lbl

        # 3. Trend Plot Panel (Matplotlib Dark Styled)
        c_plot, b_plot = self._create_card(parent, "Sinyal langsung dan tren")
        c_plot.pack(fill="both", expand=True, pady=(0, 6))

        # Baris tab + tombol simpan -- hanya tampil di mode COM (sinyal mentah tidak lewat WiFi).
        self.plot_tabs = tk.Frame(b_plot, bg=THEME["bg_card"])
        self.tab_live_btn = tk.Button(self.plot_tabs, text="Sinyal langsung", font=("Segoe UI", 8, "bold"),
                                      relief="flat", bd=0, padx=10, pady=3, cursor="hand2",
                                      command=lambda: self._show_plot_tab("live"))
        self.tab_live_btn.pack(side="left", padx=(0, 4))
        self.tab_trend_btn = tk.Button(self.plot_tabs, text="Tren per window", font=("Segoe UI", 8, "bold"),
                                       relief="flat", bd=0, padx=10, pady=3, cursor="hand2",
                                       command=lambda: self._show_plot_tab("trend"))
        self.tab_trend_btn.pack(side="left")
        self.save_fig_btn = tk.Button(self.plot_tabs, text="Simpan gambar sekarang",
                                      font=("Segoe UI", 8, "bold"), relief="flat", bd=0, padx=10, pady=3,
                                      bg=THEME["btn_primary"], fg="#ffffff",
                                      activebackground=THEME["btn_primary_hover"], activeforeground="#ffffff",
                                      cursor="hand2", command=self.save_figure_now)
        self.save_fig_btn.pack(side="right")
        self._bind_hover(self.save_fig_btn, THEME["btn_primary"], THEME["btn_primary_hover"])
        # Opsi sinyal mentah di bar yg sama (hanya mode COM; stream 200 Hz tidak lewat WiFi).
        self.raw_chk = tk.Checkbutton(
            self.plot_tabs, text="Simpan sinyal + gambar tiap window (0)",
            variable=self.raw_enabled_var, font=("Segoe UI", 8, "bold"), anchor="e",
            bg=THEME["bg_card"], fg=THEME["text_secondary"], selectcolor=THEME["bg_input"],
            activebackground=THEME["bg_card"], activeforeground=THEME["text_primary"],
            highlightthickness=0, bd=0, cursor="hand2",
            state="normal" if SIGNAL_IMAGES_OK else "disabled")
        self.raw_chk.pack(side="right", padx=(0, 10))
        self.raw_enabled_var.trace_add("write", lambda *a: self._on_raw_toggle())

        # Label status di bawah TIDAK di-pack (memakan satu baris di layar sempit): laju sampel
        # ditampilkan di judul kanan grafik langsung, jumlah gambar di teks kotak centang.
        self.plot_status = tk.Frame(b_plot, bg=THEME["bg_card"])
        self.raw_rate_lbl = tk.Label(self.plot_status, text="Sinyal mentah: belum aktif",
                                     font=("Segoe UI", 8), bg=THEME["bg_card"],
                                     fg=THEME["text_muted"], anchor="w")
        self.raw_rate_lbl.pack(side="left")
        self.raw_img_lbl = tk.Label(self.plot_status,
                                    text="Gambar tersimpan: 0" if SIGNAL_IMAGES_OK
                                    else "Gambar nonaktif (butuh numpy+matplotlib)",
                                    font=("Segoe UI", 8), bg=THEME["bg_card"],
                                    fg=THEME["text_muted"], anchor="e")
        self.raw_img_lbl.pack(side="right")

        self.plot_area = tk.Frame(b_plot, bg=THEME["bg_card"])
        self.plot_area.pack(fill="both", expand=True)

        if MATPLOTLIB_OK:
            fig = Figure(figsize=(7.5, 1.7), dpi=92, facecolor=THEME["bg_card"])
            self.ax1 = fig.add_subplot(211)
            self.ax2 = fig.add_subplot(212)
            self.ax1.set_facecolor(THEME["bg_input"])
            self.ax2.set_facecolor(THEME["bg_input"])
            fig.tight_layout(pad=1.6)
            self.viz_fig = fig
            self.viz_canvas = FigureCanvasTkAgg(fig, master=self.plot_area)
            self.viz_canvas.get_tk_widget().pack(fill="both", expand=True)
            self._redraw_viz_plot()
            if SIGNAL_IMAGES_OK:
                self._build_live_figure()
        else:
            tk.Label(b_plot, text="matplotlib tidak terpasang -- visualisasi grafik dinonaktifkan.\n(Install dengan: pip install matplotlib)",
                     bg=THEME["bg_card"], fg=THEME["accent_red"], font=("Segoe UI", 9)).pack(pady=20)

        # 4. Console Log Live (Terminal Dark Style)
        c_log, b_log = self._create_card(parent, "Aktivitas terbaru")
        c_log.pack(fill="x", pady=(0, 0))

        # Tombol "Bersihkan" di bar judul kartu (hemat satu baris penuh; subjudul lama cuma
        # mengulang judul kartu). Layar efektif 864 px sempit, ruang dipakai utk sinyal langsung.
        log_hdr = c_log.winfo_children()[0]
        btn_clr_log = tk.Button(log_hdr, text="Bersihkan", font=("Segoe UI", 7, "bold"),
                                bg=THEME["bg_subcard"], fg=THEME["text_secondary"],
                                activebackground=THEME["btn_subcard_hover"], relief="flat", bd=0, padx=7, pady=1,
                                highlightbackground=THEME["border"], highlightthickness=1,
                                command=self._clear_log, cursor="hand2")
        btn_clr_log.pack(side="right", padx=6, pady=2)
        self._bind_hover(btn_clr_log, THEME["bg_subcard"], THEME["btn_subcard_hover"])

        log_box = tk.Frame(b_log, bg=THEME["bg_input"], highlightbackground=THEME["border"], highlightthickness=1)
        log_box.pack(fill="x")

        self.log_text = tk.Text(log_box, height=4, state="disabled", font=("Consolas", 8),
                                bg=THEME["bg_input"], fg=THEME["text_secondary"], relief="flat", bd=0,
                                insertbackground=THEME["accent_cyan"], selectbackground="#1e3a5f")
        self.log_text.pack(fill="both", expand=True, side="left", padx=4, pady=4)

        # Style tags inside log text for rich syntax coloring
        self.log_text.tag_config("timestamp", foreground=THEME["text_muted"])
        self.log_text.tag_config("saved", foreground=THEME["accent_green"], font=("Consolas", 8, "bold"))
        self.log_text.tag_config("warn", foreground=THEME["accent_amber"], font=("Consolas", 8, "bold"))
        self.log_text.tag_config("alert", foreground=THEME["accent_red"], font=("Consolas", 8, "bold"))
        self.log_text.tag_config("logger", foreground=THEME["accent_cyan"])
        self.log_text.tag_config("default", foreground=THEME["text_secondary"])

        scroll = tk.Scrollbar(log_box, command=self.log_text.yview, bg=THEME["bg_subcard"], troughcolor=THEME["bg_input"])
        scroll.pack(side="right", fill="y")
        self.log_text["yscrollcommand"] = scroll.set

    def _adjust_subject(self, delta):
        try:
            val = int(self.subject_var.get()) + delta
            if 1 <= val <= 99:
                self.subject_var.set(val)
        except Exception:
            self.subject_var.set(1)

    def _clear_log(self):
        self.log_text.config(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.config(state="disabled")

    # ── PANEL VISUALISASI PLOT UPDATE ────────────────────────────────────
    def _update_visualization(self, w):
        bpm_ecg = w.get("bpm_ecg", 0.0)
        bpm_ppg = w.get("bpm_ppg", 0.0)
        prob = w.get("prob", 0.0)
        verdict = w.get("verdict", 0)

        # Update Banner Klasifikasi
        if verdict:
            self.class_lbl.config(
                text="Indikasi aritmia terdeteksi",
                bg=THEME["badge_red_bg"], fg=THEME["badge_red_fg"], highlightbackground=THEME["badge_red_border"]
            )
            self.prob_lbl.config(text=f"{prob*100:.1f}% ({prob:.3f})", fg=THEME["accent_red"])
        else:
            self.class_lbl.config(
                text="Tidak terdeteksi indikasi aritmia",
                bg=THEME["badge_green_bg"], fg=THEME["badge_green_fg"], highlightbackground=THEME["badge_green_border"]
            )
            self.prob_lbl.config(text=f"{prob*100:.1f}% ({prob:.3f})", fg=THEME["accent_green"])

        # Update Parameter Cards
        self.param_vals["bpm_ecg"].config(text=f"{bpm_ecg:.1f}")
        self.param_vals["bpm_ppg"].config(text=f"{bpm_ppg:.1f}")
        self.param_vals["rmssd_ppg"].config(text=f"{w.get('rmssd_ppg', 0.0):.2f}")
        self.param_vals["cv_rr"].config(text=f"{w.get('cv_rr', 0.0):.4f}")
        self.param_vals["r_amp_mean"].config(text=f"{w.get('r_amp_mean', 0.0):.3f}")
        self.param_vals["qrs_width"].config(
            text=f"{w.get('qrs_width_mean', 0.0):.1f} ± {w.get('qrs_width_std', 0.0):.1f}")
        self.param_vals["st_level"].config(
            text=f"{w.get('st_level_mean', 0.0):.4f} ± {w.get('st_level_std', 0.0):.4f}")
        self.param_vals["beat_count"].config(text=f"{w.get('beat_count', 0)}")

        if MATPLOTLIB_OK:
            t = w.get("ts_ms", 0) / 1000.0
            self.viz_t.append(t)
            self.viz_bpm_ecg.append(bpm_ecg)
            self.viz_bpm_ppg.append(bpm_ppg)
            self.viz_prob.append(prob)
            self.viz_verdict.append(verdict)
            self._redraw_viz_plot()

    def _redraw_viz_plot(self):
        self.ax1.clear()
        self.ax2.clear()

        self.ax1.set_facecolor(THEME["bg_input"])
        self.ax2.set_facecolor(THEME["bg_input"])

        # Border axes spines
        for ax in (self.ax1, self.ax2):
            for spine in ax.spines.values():
                spine.set_color(THEME["border"])
                spine.set_linewidth(1.0)

        if self.viz_t:
            t0 = self.viz_t[0]
            xs = [t - t0 for t in self.viz_t]

            # Subplot 1: Tren Heart Rate (ECG vs PPG)
            self.ax1.plot(xs, list(self.viz_bpm_ecg), "-o", label="BPM ECG",
                          color=THEME["accent_cyan"], ms=4.0, lw=1.8)
            self.ax1.plot(xs, list(self.viz_bpm_ppg), "-s", label="BPM PPG",
                          color=THEME["accent_orange"], ms=4.0, lw=1.8)
            self.ax1.legend(loc="upper right", fontsize=8,
                            facecolor=THEME["bg_subcard"], edgecolor=THEME["border"],
                            labelcolor=THEME["text_secondary"])

            # Subplot 2: Bar Probabilitas Aritmia
            colors = [THEME["accent_red"] if v else THEME["accent_green"] for v in self.viz_verdict]
            bar_w = max(0.6, (xs[-1] - xs[0]) / max(len(xs), 1) * 0.6) if len(xs) > 1 else 0.6
            self.ax2.bar(xs, list(self.viz_prob), color=colors, width=bar_w,
                         edgecolor=THEME["border"], alpha=0.95)
            self.ax2.axhline(0.5, color=THEME["accent_red"], linestyle="--", linewidth=1.2, alpha=0.8, label="Ambang (0,5)")
            self.ax2.set_ylim(0, 1)
            self.ax2.set_xlabel("Waktu relatif (detik)", fontsize=8, fontweight="bold", color=THEME["text_secondary"])

        self.ax1.set_ylabel("Detak (bpm)", fontsize=8, fontweight="bold", color=THEME["text_secondary"])
        self.ax1.tick_params(colors=THEME["text_muted"], labelsize=8)
        self.ax1.grid(True, color=THEME["border"], linestyle="--", alpha=0.7)

        self.ax2.set_ylabel("Skor deteksi", fontsize=8, fontweight="bold", color=THEME["text_secondary"])
        self.ax2.tick_params(colors=THEME["text_muted"], labelsize=8)
        self.ax2.grid(True, color=THEME["border"], linestyle="--", alpha=0.7)

        self.viz_fig.tight_layout(pad=1.6)
        self.viz_canvas.draw_idle()

    # ── TAMPILAN SINYAL LANGSUNG + ANGKA LANGSUNG (mode COM) ─────────────
    def _build_live_figure(self):
        ECG_C, PPG_C = "#32e332", "#22d3ee"      # lime / cyan, sama dgn gambar yg disimpan
        fig = Figure(figsize=(7.5, 1.75), dpi=92, facecolor=THEME["bg_card"])   # tinggi awal kecil; widget meregang mengisi sisa
        ax_e, ax_p = fig.add_subplot(211), fig.add_subplot(212)
        for ax in (ax_e, ax_p):
            ax.set_facecolor(THEME["bg_input"])
            ax.grid(True, color=THEME["border"], linestyle="--", alpha=0.6)
            ax.tick_params(colors=THEME["text_muted"], labelsize=8)
            for sp in ax.spines.values():
                sp.set_color(THEME["border"])
            ax.set_xlim(-LIVE_SHOW_S, 0)
        ax_e.tick_params(labelbottom=False)
        ax_e.set_ylabel("ECG (mV)", fontsize=8, color=THEME["text_secondary"])
        ax_p.set_ylabel("PPG (a.u.)", fontsize=8, color=THEME["text_secondary"])
        ax_p.set_xlabel("detik (0 = sekarang)", fontsize=8, color=THEME["text_secondary"])
        (self.l_ecg,) = ax_e.plot([], [], color=ECG_C, lw=1.0)
        (self.l_rpk,) = ax_e.plot([], [], "o", color="#ef4444", ms=5)
        (self.l_ppg,) = ax_p.plot([], [], color=PPG_C, lw=1.3)
        (self.l_pbt,) = ax_p.plot([], [], "o", color="#fb923c", ms=5)
        self.live_title_e = ax_e.set_title("ECG (AD8232)", loc="left", color=ECG_C, fontsize=9)
        self.live_title_p = ax_p.set_title("PPG (MAX30102)", loc="left", color=PPG_C, fontsize=9)
        # Judul kanan = laju sampel aktual (harus ~200 utk ECG, ~100 utk PPG).
        self.live_rate_e = ax_e.set_title("", loc="right", color=THEME["text_muted"], fontsize=8)
        self.live_rate_p = ax_p.set_title("", loc="right", color=THEME["text_muted"], fontsize=8)
        kw = dict(ha="center", va="center", fontsize=10, fontweight="bold")
        self.live_note_e = ax_e.text(0.5, 0.5, "", transform=ax_e.transAxes, color=THEME["accent_amber"], **kw)
        self.live_note_p = ax_p.text(0.5, 0.5, "", transform=ax_p.transAxes, color=THEME["accent_amber"], **kw)
        self.live_fig, self.lax_e, self.lax_p = fig, ax_e, ax_p
        self.live_canvas = FigureCanvasTkAgg(fig, master=self.plot_area)
        self.live_widget = self.live_canvas.get_tk_widget()
        # tight_layout dihitung ulang hanya saat ukuran widget berubah (bukan tiap redraw 150 ms:
        # constrained layout ~150 ms/draw = CPU habis). Tanpa ini margin ikut ukuran awal yg mungil.
        self._live_relayout_job = None
        self.live_widget.bind("<Configure>", self._on_live_resize, add="+")

    def _on_live_resize(self, _event=None):
        if self._live_relayout_job is not None:
            self.root.after_cancel(self._live_relayout_job)
        self._live_relayout_job = self.root.after(120, self._live_relayout)

    def _live_relayout(self):
        self._live_relayout_job = None
        try:
            self.live_fig.tight_layout(pad=1.2)
            self.live_canvas.draw_idle()
        except Exception:
            pass

    def _show_plot_tab(self, name):
        if name == "live" and not hasattr(self, "live_widget"):
            name = "trend"
        self.plot_tab = name
        if MATPLOTLIB_OK and hasattr(self, "viz_canvas") and hasattr(self, "live_widget"):
            if name == "live":
                self.viz_canvas.get_tk_widget().pack_forget()
                self.live_widget.pack(fill="both", expand=True)
            else:
                self.live_widget.pack_forget()
                self.viz_canvas.get_tk_widget().pack(fill="both", expand=True)
        active, other = ((self.tab_live_btn, self.tab_trend_btn) if name == "live"
                         else (self.tab_trend_btn, self.tab_live_btn))
        active.config(bg=THEME["btn_primary"], fg="#ffffff")
        other.config(bg=THEME["bg_subcard"], fg=THEME["text_muted"])

    def _update_live(self):
        try:
            if self.conn_mode == "com" and self.polling:
                self._update_live_numbers()
                if self.plot_tab == "live":
                    self._update_live_plot()
        except Exception as e:
            if not getattr(self, "_live_err_logged", False):
                self._live_err_logged = True
                self._log(f"[WARN] Tampilan langsung error (aplikasi & perekaman tetap jalan): {e}")
        self.root.after(LIVE_REFRESH_MS, self._update_live)

    def _update_live_numbers(self):
        # Angka dari telemetri 20 Hz alat -- tampil begitu tersambung, TANPA menunggu window
        # pertama (±15 dtk). Fitur per-window (RMSSD, CV RR, QRS, ST, ...) tetap per window.
        tm = self.telem
        if tm["t"] is None or time.monotonic() - tm["t"] > 2.0:
            self.param_vals["spo2"].config(text="-")
            self.param_vals["sinyal"].config(text="Menunggu data langsung dari alat ...",
                                             fg=THEME["badge_amber_fg"])
            return
        ecg_ok, finger = tm["leads_off"] == 0, tm["finger"] == 1
        self.param_vals["bpm_ecg"].config(text=str(tm["ecg_bpm"]) if ecg_ok and tm["ecg_bpm"] > 0 else "-")
        self.param_vals["bpm_ppg"].config(text=str(tm["ppg_bpm"]) if finger and tm["ppg_bpm"] > 0 else "-")
        self.param_vals["spo2"].config(text=str(tm["spo2"]) if finger and tm["spo2"] > 0 else "-")
        self.param_vals["sinyal"].config(
            text=("ECG: elektroda terpasang" if ecg_ok else "ECG: ELEKTRODA LEPAS") + "   ·   "
                 + ("PPG: jari terdeteksi" if finger else "PPG: jari TIDAK terdeteksi"),
            fg=THEME["accent_green"] if (ecg_ok and finger) else THEME["badge_amber_fg"])
        if not self.have_window:
            self.class_lbl.config(text="Sinyal masuk. Menunggu hasil analisis window pertama (±15 detik)",
                                  bg=THEME["bg_subcard"], fg=THEME["text_secondary"],
                                  highlightbackground=THEME["border"])
            self.prob_lbl.config(text="-- % (0.000)", fg=THEME["text_primary"])

    def _update_live_plot(self):
        with self.raw_lock:
            data = list(self.raw_buf)[-int(ECG_FS * (LIVE_SHOW_S + 4)):]
        stale = self._last_raw_mono is None or time.monotonic() - self._last_raw_mono > 2.0
        if self.legacy_fw or not self.raw_enabled or len(data) < 40 or stale:
            if self.legacy_fw:
                msg = "Sinyal langsung butuh firmware terbaru (upload ulang)"
            elif not self.raw_enabled:
                msg = "Sinyal mentah dimatikan -- centang 'Simpan sinyal mentah'"
            elif len(data) < 40:
                msg = "Menunggu aliran sinyal mentah dari alat ..."
            else:
                msg = "Aliran sinyal berhenti -- cek kabel/alat"
            self.live_note_e.set_text(msg); self.live_note_e.set_color(THEME["accent_amber"])
            self.live_note_p.set_text("")
            for ln in (self.l_ecg, self.l_rpk, self.l_ppg, self.l_pbt):
                ln.set_data([], [])
            self.live_canvas.draw_idle()
            return
        S = np.asarray(data, dtype=float)
        tx = (S[:, 0] - S[-1, 0]) / 1000.0
        show = tx >= -LIVE_SHOW_S
        ecg = S[:, 2] * ADC_TO_MV
        ye = ecg[show]
        self.l_ecg.set_data(tx[show], ye)
        lo, hi = np.percentile(ye, [0.2, 99.8])
        pad = max((hi - lo) * 0.12, 0.05)
        self.lax_e.set_ylim(lo - pad, hi + pad)
        rx, ry = [], []
        for i in np.where(show & (S[:, 7] > 0))[0]:
            a, b = max(0, i - 10), min(len(ecg), i + 11)
            k = a + int(np.argmax(np.abs(ecg[a:b])))
            rx.append(tx[k]); ry.append(ecg[k])
        self.l_rpk.set_data(rx, ry)
        if S[-1, 3] > 0:
            self.live_note_e.set_text("ELEKTRODA ECG LEPAS"); self.live_note_e.set_color(THEME["accent_red"])
        else:
            self.live_note_e.set_text("")

        fresh = S[:, 6] > 0
        tp, ir = tx[fresh], S[fresh, 4]
        tm = self.telem
        if len(ir) >= 40 and np.ptp(ir) > 0:
            ppg = ppg_display_filter(ir)
            sh = tp >= -LIVE_SHOW_S
            self.l_ppg.set_data(tp[sh], ppg[sh])
            plo, phi = np.percentile(ppg[sh], [0.2, 99.8])
            ppad = max((phi - plo) * 0.15, 1.0)
            self.lax_p.set_ylim(plo - ppad, phi + ppad)
            bx, by = [], []
            for t_b in tx[show & (S[:, 8] > 0)]:
                m = np.abs(tp - t_b) <= 0.15
                if m.any():
                    j = int(np.argmax(ppg[m]))
                    bx.append(tp[m][j]); by.append(ppg[m][j])
            self.l_pbt.set_data(bx, by)
        else:
            self.l_ppg.set_data([], []); self.l_pbt.set_data([], [])
        self.live_note_p.set_text("" if tm["finger"] == 1 else "Jari tidak terdeteksi")
        self.live_note_p.set_color(THEME["accent_amber"])
        hr_e = tm["ecg_bpm"] if tm["leads_off"] == 0 and tm["ecg_bpm"] > 0 else "-"
        hr_p = tm["ppg_bpm"] if tm["finger"] == 1 and tm["ppg_bpm"] > 0 else "-"
        sp = tm["spo2"] if tm["finger"] == 1 and tm["spo2"] > 0 else "-"
        self.live_title_e.set_text(f"ECG (AD8232)  |  HR {hr_e} bpm")
        self.live_title_p.set_text(f"PPG (MAX30102)  |  HR {hr_p} bpm  |  SpO2 {sp}%")
        ecg_hz, ppg_hz, rate_ok = getattr(self, "live_rate", (0.0, 0.0, True))
        if ecg_hz > 0:
            color = THEME["accent_green"] if rate_ok else THEME["accent_amber"]
            warn = "" if rate_ok else "  -- sampel hilang!"
            self.live_rate_e.set_text(f"{ecg_hz:.0f} sampel/dtk{warn}"); self.live_rate_e.set_color(color)
            self.live_rate_p.set_text(f"{ppg_hz:.0f} sampel/dtk"); self.live_rate_p.set_color(color)
        self.live_canvas.draw_idle()

    def save_figure_now(self):
        # Simpan gambar sekarang: 10 dtk sinyal ECG+PPG terakhir + parameter, tanpa menunggu
        # window berikutnya & tanpa perlu REKAM aktif (setara tombol "Save Figure" GUI lama).
        if not SIGNAL_IMAGES_OK:
            messagebox.showinfo("Tidak tersedia", "Gambar sinyal butuh numpy + matplotlib.")
            return
        if self.conn_mode != "com" or not self.polling or self.legacy_fw:
            messagebox.showinfo("Belum ada sinyal", "Gambar sinyal butuh koneksi USB Serial ke alat "
                                                    "dengan firmware terbaru.")
            return
        with self.raw_lock:
            data = list(self.raw_buf)
        if len(data) < 100 or self._last_raw_mono is None or time.monotonic() - self._last_raw_mono > 2.0:
            messagebox.showinfo("Belum ada sinyal", "Belum ada aliran sinyal mentah dari alat saat ini.")
            return
        ts_end = data[-1][0]
        samples = [s for s in data if s[0] >= ts_end - WINDOW_S * 1000]
        now = datetime.now()
        subject = self.subject_id or "S00"
        label = KONDISI_FILE_LABEL.get(self.kondisi_key, "TanpaKondisi")
        path = os.path.join(SIGNAL_DIR, subject, label,
                            f"{subject}_{label}_{now.strftime('%Y%m%d_%H%M%S')}_manual.png")
        if self.last_window_w:
            age = time.monotonic() - self.last_window_mono
            w, note = dict(self.last_window_w), (f"Parameter fitur = window terakhir "
                                                  f"(selesai {age:.0f} dtk sebelum gambar ini)")
        else:
            w, note = None, "Belum ada window selesai -- hanya HR/SpO2 langsung yang tersedia"
        job = {"path": path, "samples": samples, "subject": subject, "kondisi": self.kondisi_key,
               "wall": now.strftime("%Y-%m-%d %H:%M:%S"), "t_rel_s": None, "ts_ms": ts_end, "w": w,
               "row": {"ref_hr_pulseox": self.ref_hr, "ref_spo2_pulseox": self.ref_spo2,
                       "catatan_operator": self.note_once},
               "spo2": self.telem.get("spo2", 0), "finger": self.telem.get("finger", 0),
               "live": dict(self.telem), "param_note": note, "manual": True}
        try:
            self.img_queue.put_nowait(job)
        except queue.Full:
            self._log("[WARN] Antrean gambar penuh -- coba lagi sebentar lagi.")

    # ── AKSI TOMBOL & KONTROL SISTEM (PRESERVED SYSTEM LOGIC) ────────────
    def _idle_conn_text(self):
        if self.conn_mode == "com":
            return "Belum terhubung. Pilih port COM alat lalu klik Hubungkan."
        return "Belum terhubung. Periksa alamat IP di layar alat."

    def _set_conn_mode(self, mode):
        if self.polling:
            messagebox.showwarning("Sedang terhubung", "Putuskan koneksi dulu sebelum ganti mode WiFi/COM.")
            return
        self.conn_mode = mode
        if hasattr(self, "conn_status_lbl"):
            self.conn_status_lbl.config(text=self._idle_conn_text(), fg=THEME["accent_red"])
        # after=mode_row: pack() ulang tanpa ini menaruh baris di URUTAN PALING AKHIR
        # (di bawah tombol Hubungkan & kolom Apps Script) -- bug tata letak lama.
        if mode == "wifi":
            self.com_row.pack_forget()
            self.ip_row.pack(fill="x", pady=2, after=self.mode_row)
            self.mode_btn_wifi.config(bg=THEME["btn_primary"], fg="#ffffff")
            self.mode_btn_com.config(bg=THEME["bg_subcard"], fg=THEME["text_muted"])
        else:
            self.ip_row.pack_forget()
            self.com_row.pack(fill="x", pady=2, after=self.mode_row)
            self.mode_btn_com.config(bg=THEME["btn_primary"], fg="#ffffff")
            self.mode_btn_wifi.config(bg=THEME["bg_subcard"], fg=THEME["text_muted"])
        # Panel kanan dibangun SETELAH panel kiri, jadi saat pemanggilan awal belum ada.
        if hasattr(self, "plot_tabs"):
            if mode == "com":
                self.plot_tabs.pack(fill="x", pady=(0, 3), before=self.plot_area)
                self._show_plot_tab("live" if SIGNAL_IMAGES_OK else "trend")
            else:
                self.plot_tabs.pack_forget()
                self._show_plot_tab("trend")

    def toggle_connect(self):
        if self.polling:
            self.polling = False
            if self.serial_conn is not None:
                try:
                    if self.raw_enabled:
                        self.serial_conn.write(b"X")   # matikan stream mentah di alat
                except Exception:
                    pass
                try:
                    self.serial_conn.close()
                except Exception:
                    pass
                self.serial_conn = None
            self._close_raw_recorder()
            self.raw_rate_lbl.config(text="Sinyal mentah: belum aktif", fg=THEME["text_muted"])
            self.connect_btn.config(text="Hubungkan ke alat", bg=THEME["btn_primary"], activebackground=THEME["btn_primary_hover"])
            self._bind_hover(self.connect_btn, THEME["btn_primary"], THEME["btn_primary_hover"])
            self.conn_status_lbl.config(text=self._idle_conn_text(), fg=THEME["accent_red"])
            self.chip_wifi.config(text="Alat: belum terhubung", bg=THEME["badge_red_bg"], fg=THEME["badge_red_fg"], highlightbackground=THEME["badge_red_border"])
            self._log("[LOGGER] Diputuskan.")
            return

        if self.conn_mode == "wifi":
            ip = self.ip_var.get().strip()
            if not ip:
                messagebox.showwarning("IP belum diisi", "Ketik IP ESP32 dulu (lihat layar TFT alat).")
                return
            try:
                r = requests.get(f"http://{ip}/", timeout=HTTP_TIMEOUT_S)
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}")
            except Exception as e:
                messagebox.showerror("Gagal terhubung", f"Tidak bisa menghubungi http://{ip}/\n\n{e}\n\n"
                                      "Pastikan laptop & ESP32 di jaringan WiFi yang SAMA, dan IP sudah benar.")
                return
            self.cfg["esp32_ip"] = ip
            self.cfg["apps_script_url"] = self.sheets_url_var.get().strip()
            save_config(self.cfg)

            self.polling = True
            self.poll_thread = threading.Thread(target=self._poll_loop, args=(ip,), daemon=True)
            self.poll_thread.start()
            conn_desc = f"WiFi ({ip})"
        else:
            if not PYSERIAL_OK:
                messagebox.showerror("pyserial tidak terpasang",
                                      "Mode COM butuh pyserial. Jalankan dulu:\n    pip install pyserial")
                return
            port = self.com_var.get().strip()
            if not port:
                messagebox.showwarning("Port belum diisi", "Ketik nomor Port COM dulu (lihat Device Manager).")
                return
            try:
                self.serial_conn = pyserial.Serial(port, SERIAL_BAUD, timeout=1)
            except Exception as e:
                messagebox.showerror("Gagal buka Port COM", f"Tidak bisa membuka {port}:\n\n{e}\n\n"
                                      "Pastikan kabel USB terpasang, driver CP210x terpasang, dan port "
                                      "tidak sedang dipakai aplikasi lain (mis. Arduino IDE Serial Monitor).")
                return
            self.cfg["com_port"] = port
            self.cfg["raw_capture"] = bool(self.raw_enabled_var.get())
            save_config(self.cfg)

            with self.raw_lock:
                self.raw_buf.clear()
            self._last_raw_mono = self._last_valid_mono = None
            self._rate_n = self._rate_ppg = 0
            self._rate_t0 = self._rate_t1 = None
            self.legacy_fw = False
            self.have_window = False
            self.telem["t"] = None
            self.polling = True
            self.poll_thread = threading.Thread(target=self._serial_poll_loop, args=(self.serial_conn,), daemon=True)
            self.poll_thread.start()
            conn_desc = f"COM Serial ({port})"

        self.connect_btn.config(text="Putuskan koneksi", bg=THEME["btn_rec_stop"], activebackground=THEME["btn_rec_stop_hover"])
        self._bind_hover(self.connect_btn, THEME["btn_rec_stop"], THEME["btn_rec_stop_hover"])
        self.conn_status_lbl.config(text=f"Terhubung melalui {conn_desc}", fg=THEME["accent_green"])
        self.chip_wifi.config(text=f"Alat: terhubung ({conn_desc})", bg=THEME["badge_green_bg"], fg=THEME["badge_green_fg"], highlightbackground=THEME["badge_green_border"])
        self._log(f"[LOGGER] Terhubung ke ESP32 via {conn_desc}.")

    def _trigger_device_reset(self):
        # Minta firmware kosongkan riwayat/voting-mayoritas (lihat endpoint
        # GET /reset di .ino) supaya klasifikasi kondisi BARU tidak kebawa bias
        # dari kondisi SEBELUMNYA (mis. abis "lari" lanjut "istirahat" -- tanpa
        # ini, beberapa window pertama istirahat bisa masih "aritmia" krn sisa
        # voting dari lari). Mode WiFi: GET /reset. Mode COM: kirim byte 'R' lewat
        # Serial (firmware membacanya di loop()). Firmware lama yg belum di-reflash
        # mengabaikan 'R' begitu saja -- tidak berbahaya.
        # Non-blocking supaya tidak macetkan UI.
        if not self.polling:
            return
        if self.conn_mode == "com":
            try:
                if self.serial_conn is not None:
                    self.serial_conn.write(b"R")
            except Exception:
                pass
            return
        ip = self.ip_var.get().strip()
        if not ip:
            return
        def _worker():
            try:
                requests.get(f"http://{ip}/reset", timeout=HTTP_TIMEOUT_S)
            except Exception:
                pass   # best-effort -- kalau gagal, smoothing di firmware cuma butuh ~55s utk flush sendiri
        threading.Thread(target=_worker, daemon=True).start()

    def _safe_set_subject(self):
        # Dipanggil dari trace tk.IntVar -- bisa fire saat field sedang kosong
        # sebentar (mis. user backspace angka lama sebelum ketik yg baru),
        # IntVar.get() akan error di keadaan transien itu. Abaikan saja,
        # nilai valid berikutnya akan memicu trace lagi.
        try:
            self.set_subject()
        except Exception:
            pass

    def set_subject(self):
        new_id = f"S{self.subject_var.get():02d}"
        # Guard: dulu window_start_ms (dasar hitung t_rel_s) di-reset SETIAP
        # kali tombol "Tetapkan" ditekan, termasuk kalau nilainya SAMA dgn
        # subjek yg sudah aktif (gampang kepencet ulang krn gugup/buru-buru
        # saat pengujian) -- itu diam-diam memotong t_rel_s balik ke 0 di
        # tengah rekaman & bikin t_rel_s negatif utk window yg sudah lewat.
        # Lihat pola ini nyata di data S05 kondisi "tenang" (2 deret t_rel_s
        # tumpang tindih utk kondisi yg sama).
        changed = (new_id != self.subject_id)
        self.subject_id = new_id
        if changed:
            self.window_start_ms = None
            self._trigger_device_reset()
        self.subject_lbl.config(
            text=f"Subjek terpilih: {self.subject_id}  |  Siap merekam",
            bg=THEME["badge_green_bg"], fg=THEME["badge_green_fg"], highlightbackground=THEME["badge_green_border"]
        )
        self._log(f"[LOGGER] subject_id aktif: {self.subject_id}")

    def set_kondisi(self, key):
        changed = (key != self.kondisi_key)
        self.kondisi_key = key
        if changed:
            self.window_start_ms = None
            # Minta firmware kosongkan voting-mayoritas 11-window supaya
            # klasifikasi kondisi baru tidak kebawa bias dari kondisi
            # sebelumnya (lihat _trigger_device_reset -- ini kandidat kuat
            # penyebab verdict "nyangkut" ARITMIA di data S01/S03/S04).
            self._trigger_device_reset()
        label = dict(KONDISI_OPTIONS)[key]
        self.kondisi_lbl.config(text=f"Kondisi terpilih: {label}", fg=THEME["accent_cyan"])
        for k, b in self.kondisi_btns.items():
            k_label = dict(KONDISI_OPTIONS)[k]
            if k == key:
                b.config(text=f"✓  {k_label}", bg=THEME["btn_primary"], fg="#ffffff", font=("Segoe UI", 8, "bold"),
                         highlightbackground=THEME["accent_cyan"])
                self._bind_hover(b, THEME["btn_primary"], THEME["btn_primary_hover"])
            else:
                b.config(text=f"{k_label}", bg=THEME["bg_subcard"], fg=THEME["text_secondary"], font=("Segoe UI", 8, "normal"),
                         highlightbackground=THEME["border"])
                self._bind_hover(b, THEME["bg_subcard"], THEME["btn_subcard_hover"])
        self._log(f"[LOGGER] kondisi aktif: {key} ({label}) -- t_rel_s mulai dari 0 di window berikutnya")

    def catat_ref(self):
        self.ref_hr = self.ref_hr_var.get().strip()
        self.ref_spo2 = self.ref_spo2_var.get().strip()
        self.ref_lbl.config(
            text=f"Referensi tersimpan: {self.ref_hr or '-'} bpm / {self.ref_spo2 or '-'}% · {datetime.now().strftime('%H:%M:%S')}",
            fg=THEME["accent_green"]
        )
        self._log(f"[LOGGER] ref_hr_pulseox={self.ref_hr}  ref_spo2_pulseox={self.ref_spo2}")

    def tempel_catatan(self):
        self.note_once = self.note_var.get().strip()
        self.note_hint_lbl.config(text=f"Akan disertakan sekali: \"{self.note_once[:30]}...\"", fg=THEME["accent_green"])
        self._log(f"[LOGGER] catatan ditempel ke SATU baris berikutnya: \"{self.note_once}\"")
        self.note_var.set("")

    def toggle_recording(self):
        if not self.recording:
            # Dulu baru ketahuan "subjek/kondisi belum ditetapkan" lewat SATU
            # baris log biasa setelah window pertama terlewat (gampang tidak
            # kebaca saat pengujian lagi hectic). Sekarang dicegat di SINI,
            # tepat saat tombol REKAM ditekan, dgn popup yg tidak mungkin
            # terlewat.
            if self.subject_id is None or self.kondisi_key is None:
                missing = []
                if self.subject_id is None:
                    missing.append("Nomor Subjek")
                if self.kondisi_key is None:
                    missing.append("Kondisi Pengujian")
                messagebox.showwarning(
                    "Belum lengkap",
                    "Belum bisa mulai rekam -- " + " & ".join(missing) + " belum ditetapkan.\n\n"
                    "Atur dulu di panel kiri, baru tekan REKAM lagi."
                )
                return
        self.recording = not self.recording
        if self.recording:
            self.last_saved_monotonic = time.monotonic()
            self.stale_warned = False
            self.record_btn.config(
                text="SELESAI REKAM",
                bg=THEME["btn_rec_stop"], activebackground=THEME["btn_rec_stop_hover"]
            )
            self._bind_hover(self.record_btn, THEME["btn_rec_stop"], THEME["btn_rec_stop_hover"])
            self.rec_status_text.config(text="MEREKAM", fg=THEME["accent_red"])
            self._log("[LOGGER] >>> REKAM AKTIF -- window masuk sekarang DITULIS ke CSV + Sheets.")
        else:
            self.record_btn.config(
                text="MULAI REKAM DATA",
                bg=THEME["btn_rec_start"], activebackground=THEME["btn_rec_start_hover"]
            )
            self._bind_hover(self.record_btn, THEME["btn_rec_start"], THEME["btn_rec_start_hover"])
            self.rec_status_text.config(text="SIAP", fg=THEME["accent_green"])
            self._log("[LOGGER] >>> Rekam berhenti -- window masuk TIDAK ditulis.")

    # ── THREAD POLLING HTTP (BACKGROUND) ─────────────────────────────────
    def _poll_loop(self, ip):
        url = f"http://{ip}/latest"
        fail_streak = 0
        conn_lost_notified = False
        while self.polling:
            t0 = time.time()
            try:
                r = requests.get(url, timeout=HTTP_TIMEOUT_S)
                r.raise_for_status()
                w = r.json()
                if conn_lost_notified:
                    self.ui_queue.put(("conn_restored", ip))
                    conn_lost_notified = False
                fail_streak = 0
                if w.get("has_result"):
                    self.ui_queue.put(("window", w))
            except Exception as e:
                fail_streak += 1
                if fail_streak in (1, 5) or fail_streak % 30 == 0:
                    self.ui_queue.put(("log", f"[WARN] Polling ESP32 gagal ({fail_streak}x): {e}"))
                # Chip "Terhubung" dulu cuma di-set sekali saat awal klik Hubungkan,
                # tidak pernah balik jadi "Terputus" walau polling gagal berkali-kali
                # -- operator bisa salah kira alat masih kirim data. 5x gagal beruntun
                # (~5 detik) baru dianggap putus sungguhan, supaya 1 hiccup sesaat tidak
                # langsung memicu status alarm palsu.
                if fail_streak == 5 and not conn_lost_notified:
                    self.ui_queue.put(("conn_lost", None))
                    conn_lost_notified = True
            dt = time.time() - t0
            time.sleep(max(0.0, POLL_INTERVAL_S - dt))

    # ── THREAD POLLING SERIAL/COM (BACKGROUND, MODE ALTERNATIF) ──────────
    def _serial_poll_loop(self, ser):
        # Baca MASSAL (in_waiting) lalu pecah per baris -- bukan readline(): readline()
        # pyserial membaca 1 byte per panggilan sistem, tidak cukup cepat utk ~9 KB/s
        # (stream RAW 200 Hz) di Windows. Jenis baris yg dikenali (lihat _handle_serial_line):
        #   WINDOW,...  hasil window 10 dtk   -> _handle_window() yg SAMA dgn jalur WiFi
        #   RAW,...     sampel ECG/PPG mentah -> buffer + file CSV mentah + gambar
        #   telemetri   11 kolom, 20 Hz       -> dipakai hanya utk SpO2/HR PPG di gambar
        buf = b""
        t_open = time.monotonic()
        t_tick = t_open
        last_s_cmd = 0.0
        warned_nodata = False
        # Deteksi baud otomatis: firmware baru 921600, firmware lama 115200. Tanpa ini, GUI
        # baru + firmware lama = layar kosong tanpa penjelasan. Baris "valid" = WINDOW/RAW/
        # telemetri 11 kolom (sampah di baud salah & teks boot ROM tidak lolos), jadi aman.
        bauds = [SERIAL_BAUD, LEGACY_BAUD]
        baud_i, t_baud, locked = 0, t_open, False
        while self.polling:
            try:
                chunk = ser.read(max(1, ser.in_waiting))
            except Exception as e:
                if not self.polling:
                    break
                self.ui_queue.put(("log", f"[WARN] Baca Serial gagal: {e}"))
                time.sleep(0.5)
                continue
            if chunk:
                buf += chunk
                if b"\n" in buf:
                    *lines, buf = buf.split(b"\n")
                    for ln in lines:
                        self._handle_serial_line(ln)
                elif len(buf) > 8192:      # sampah tanpa newline -- jangan tumbuh tanpa batas
                    buf = buf[-1024:]
            now = time.monotonic()

            # Nyalakan stream mentah: kirim 'S' selama belum ada baris RAW masuk. Ini juga
            # memulihkan stream otomatis setelah alat reboot (default setelah boot = MATI).
            if (self.raw_enabled and not self.legacy_fw and now - last_s_cmd >= RAW_STALL_RESEND_S
                    and (self._last_raw_mono is None or now - self._last_raw_mono > RAW_STALL_RESEND_S)):
                try:
                    ser.write(b"S")
                except Exception:
                    pass
                last_s_cmd = now

            if not locked:
                if self._last_valid_mono is not None:
                    locked = True
                    if bauds[baud_i] == SERIAL_BAUD:
                        self.ui_queue.put(("log", f"[LOGGER] Data valid pada {bauds[baud_i]} baud (firmware terbaru)."))
                    else:
                        self.legacy_fw = True
                        self.ui_queue.put(("log", f"[WARN] Alat memakai firmware LAMA ({bauds[baud_i]} baud): angka & "
                                                  f"hasil window tampil, tapi SINYAL LANGSUNG & gambar butuh firmware "
                                                  f"terbaru (upload ulang)."))
                        self.ui_queue.put(("legacy_fw", None))
                elif now - t_baud > BAUD_PROBE_S:
                    baud_i = (baud_i + 1) % len(bauds)
                    try:
                        ser.baudrate = bauds[baud_i]
                        ser.reset_input_buffer()
                    except Exception:
                        pass
                    buf = b""
                    t_baud = now

            if not warned_nodata and self._last_valid_mono is None and now - t_open > SERIAL_NO_DATA_WARN_S:
                warned_nodata = True
                self.ui_queue.put(("log", f"[WARN] {SERIAL_NO_DATA_WARN_S}+ detik tanpa data valid dari alat "
                                          f"(mencoba {SERIAL_BAUD} & {LEGACY_BAUD} baud). Alat butuh beberapa detik "
                                          f"setelah port dibuka (reset + sambung WiFi); kalau tetap kosong: cek port COM, "
                                          f"tutup Serial Monitor Arduino, atau tekan tombol EN di alat."))

            if now - t_tick >= 1.0:
                t_tick = now
                if self.raw_enabled and not self.legacy_fw:
                    if self._rate_n and self._rate_t0 is not None:
                        span = (self._rate_t1 - self._rate_t0) / 1000.0 + 1.0 / ECG_FS
                        self.ui_queue.put(("raw_rate", (self._rate_n / span, self._rate_ppg / span)))
                    else:
                        self.ui_queue.put(("raw_rate", (0.0, 0.0)))
                self._rate_n = self._rate_ppg = 0
                self._rate_t0 = self._rate_t1 = None

    def _handle_serial_line(self, ln):
        try:
            line = ln.decode("ascii", errors="ignore").strip()
            if not line:
                return
            now = time.monotonic()
            if line.startswith("RAW,"):
                p = line.split(",")
                if len(p) != 10:
                    return
                s = tuple(int(x) for x in p[1:])   # t_ms, ecg_raw, ecg_ac, loff, ir, red, fresh, rpk, pbt
                with self.raw_lock:
                    if self.raw_buf and s[0] < self.raw_buf[-1][0] - 1000:
                        self.raw_buf.clear()        # jam alat mundur = alat reboot -> buang riwayat lama
                    self.raw_buf.append(s)
                self._last_raw_mono = self._last_valid_mono = now
                self._rate_n += 1
                self._rate_ppg += s[6]
                if self._rate_t0 is None:
                    self._rate_t0 = s[0]
                self._rate_t1 = s[0]
                self._record_raw_sample(s)
            elif line.startswith("WINDOW,"):
                p = line.split(",")
                if len(p) < 14:
                    return
                self._last_valid_mono = now
                w = {
                    "has_result": True,
                    "ts_ms": int(float(p[1])),
                    "verdict": int(float(p[2])),
                    "prob": float(p[3]),
                    "beat_count": int(float(p[4])),
                    "bpm_ecg": float(p[5]),
                    "cv_rr": float(p[6]),
                    "r_amp_mean": float(p[7]),
                    "qrs_width_mean": float(p[8]),
                    "qrs_width_std": float(p[9]),
                    "st_level_mean": float(p[10]),
                    "st_level_std": float(p[11]),
                    "bpm_ppg": float(p[12]),
                    "rmssd_ppg": float(p[13]),
                }
                self.ui_queue.put(("window", w))
            elif line in ("RAW_ON", "RAW_OFF", "RESET_OK"):
                self._last_valid_mono = now
                self.ui_queue.put(("log", f"[LOGGER] Alat: {line}"))
            elif line.count(",") == 10 and (line[0].isdigit() or line[0] == "-"):
                p = line.split(",")        # telemetri: ecgRaw,ecgAC,bpm,leadsOff,ir,red,ppgBPM,spo2,fingerOn,arr,prob
                self.telem = {"ecg_bpm": int(p[2]), "ppg_bpm": int(p[6]), "spo2": int(p[7]),
                              "finger": int(p[8]), "leads_off": int(p[3]), "t": now}
                self._last_valid_mono = now
        except (ValueError, IndexError):
            pass    # baris terpotong/rusak di awal koneksi -- abaikan saja

    # ── REKAM SINYAL MENTAH + GAMBAR (khusus mode COM) ───────────────────
    def _raw_dir(self, subject, kondisi):
        return os.path.join(SIGNAL_DIR, subject, KONDISI_FILE_LABEL.get(kondisi, kondisi))

    def _record_raw_sample(self, s):
        # Dipanggil dari thread serial utk TIAP sampel. Menulis hanya saat REKAM aktif & subjek
        # + kondisi sudah ditetapkan; file baru tiap ganti subjek/kondisi/mulai-rekam.
        subject, kondisi = self.subject_id, self.kondisi_key
        if not (self.raw_enabled and self.recording and subject and kondisi):
            if self.raw_rec_file is not None:
                self._close_raw_recorder()
            return
        with self.raw_rec_lock:
            key = (subject, kondisi)
            if self.raw_rec_key != key or self.raw_rec_file is None:
                self._close_raw_recorder_locked()
                folder = self._raw_dir(subject, kondisi)
                os.makedirs(folder, exist_ok=True)
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                path = os.path.join(folder, f"{subject}_{KONDISI_FILE_LABEL.get(kondisi, kondisi)}_{stamp}_raw.csv")
                self.raw_rec_file = open(path, "w", newline="", encoding="utf-8")
                self.raw_rec_writer = csv.writer(self.raw_rec_file)
                self.raw_rec_writer.writerow(["t_device_ms", "t_laptop_unix", "ecg_raw", "ecg_ac", "leads_off",
                                              "ppg_ir", "ppg_red", "ppg_fresh", "r_peak", "ppg_beat"])
                self.raw_rec_key = key
                self.ui_queue.put(("log", f"[LOGGER] Sinyal mentah direkam ke {path}"))
            self.raw_rec_writer.writerow([s[0], f"{time.time():.3f}", s[1], s[2], s[3], s[4], s[5], s[6], s[7], s[8]])
            if time.monotonic() - self.raw_rec_flush_t > 1.0:
                self.raw_rec_file.flush()
                self.raw_rec_flush_t = time.monotonic()

    def _close_raw_recorder_locked(self):
        if self.raw_rec_file is not None:
            try:
                self.raw_rec_file.close()
            except Exception:
                pass
        self.raw_rec_file = self.raw_rec_writer = self.raw_rec_key = None

    def _close_raw_recorder(self):
        with self.raw_rec_lock:
            self._close_raw_recorder_locked()

    def _on_raw_toggle(self):
        self.raw_enabled = bool(self.raw_enabled_var.get())
        if self.polling and self.conn_mode == "com" and self.serial_conn is not None:
            try:
                self.serial_conn.write(b"S" if self.raw_enabled else b"X")
            except Exception:
                pass
        if not self.raw_enabled:
            self._close_raw_recorder()
            self.raw_rate_lbl.config(text="Sinyal mentah: dimatikan", fg=THEME["text_muted"])

    def _queue_signal_image(self, w, row, t_rel_s):
        # Potong TEPAT 10 dtk sampel mentah yg berakhir di ts_ms window ini (jam alat yg
        # sama dgn baris RAW) -> itulah sinyal yg barusan dianalisis detektor.
        if not (SIGNAL_IMAGES_OK and self.raw_enabled and self.conn_mode == "com" and self.polling) \
                or self.legacy_fw:
            return
        ts = int(w["ts_ms"])
        with self.raw_lock:
            samples = [s for s in self.raw_buf if ts - WINDOW_S * 1000 <= s[0] <= ts]
        if len(samples) < 100:
            self._log("[WARN] Gambar sinyal dilewati: sampel mentah window ini belum ada "
                      "(stream mentah belum aktif / alat baru reboot).")
            return
        wall = row["received_wall_clock"]
        stamp = wall.replace("-", "").replace(":", "").replace(" ", "_")
        label = KONDISI_FILE_LABEL.get(self.kondisi_key, self.kondisi_key)
        path = os.path.join(self._raw_dir(self.subject_id, self.kondisi_key),
                            f"{self.subject_id}_{label}_{stamp}_t{int(round(t_rel_s)):03d}.png")
        job = {"path": path, "samples": samples, "subject": self.subject_id, "kondisi": self.kondisi_key,
               "wall": wall, "t_rel_s": t_rel_s, "ts_ms": ts, "w": dict(w), "row": dict(row),
               "spo2": self.telem.get("spo2", 0), "finger": self.telem.get("finger", 0)}
        try:
            self.img_queue.put_nowait(job)
        except queue.Full:
            self._log("[WARN] Antrean gambar penuh -- satu gambar dilewati (CSV & sinyal mentah tetap aman).")

    def _image_worker(self):
        while True:
            job = self.img_queue.get()
            try:
                os.makedirs(os.path.dirname(job["path"]), exist_ok=True)
                render_signal_png(job)
                self.ui_queue.put(("img_saved", job["path"]))
                if job.get("manual"):
                    self.ui_queue.put(("log", f"[LOGGER] Gambar sinyal tersimpan: {job['path']}"))
            except Exception as e:
                self.ui_queue.put(("log", f"[WARN] Gagal menyimpan gambar sinyal: {e}"))

    def _post_to_sheets_async(self, row_dict):
        url = self.sheets_url_var.get().strip()   # dibaca di thread UI (Tk tidak thread-safe)
        if not url:
            return
        self.sheets_queue.put((url, row_dict))

    def _sheets_worker(self):
        # Antrean + sedikit worker (bukan 1 thread baru per baris): koneksi TLS
        # dipakai ulang (Session keep-alive -> balasan lebih cepat), urutan kirim
        # terjaga, dan satu balasan macet tidak menahan semua baris di belakangnya.
        session = requests.Session()
        while True:
            url, row = self.sheets_queue.get()
            result, err = "fail", None
            for attempt in range(SHEETS_CONNECT_RETRIES + 1):
                try:
                    resp = session.post(url, json=row,
                                        timeout=(SHEETS_CONNECT_TIMEOUT_S, SHEETS_READ_TIMEOUT_S))
                    if resp.status_code == 200:
                        result, err = "ok", None
                    else:
                        result, err = "fail", f"HTTP {resp.status_code}"
                    break
                except requests.exceptions.ReadTimeout:
                    # Request SUDAH terkirim & dijalankan Apps Script; hanya balasannya
                    # yg lambat. JANGAN kirim ulang -- itu bikin baris dobel di Sheet.
                    result, err = "unconfirmed", None
                    break
                except requests.exceptions.ConnectionError as e:
                    # Belum sampai ke Google (DNS/koneksi gagal) -> aman diulang.
                    result, err = "fail", e
                    if attempt < SHEETS_CONNECT_RETRIES:
                        time.sleep(SHEETS_RETRY_BACKOFF_S * (attempt + 1))
                except Exception as e:
                    result, err = "fail", e
                    break
            if result == "fail":
                self.ui_queue.put(("log", f"[WARN] Kirim ke Sheets gagal (baris tetap aman di CSV): {err}"))
            elif result == "unconfirmed":
                self.ui_queue.put(("log", "[INFO] Sheets: balasan Apps Script lambat (>"
                                          f"{SHEETS_READ_TIMEOUT_S:.0f} dtk), baris biasanya SUDAH masuk. "
                                          "CSV aman; cek lengkap di akhir sesi dgn sync_csv_ke_sheets.py"))
            self.ui_queue.put(("sheets_result", (result, self.sheets_queue.qsize())))

    def _refresh_sheets_status(self, pending=0):
        ok, unc, fail = self.sheets_ok_count, self.sheets_unconf_count, self.sheets_fail_count
        parts = [f"{ok} terkonfirmasi"]
        if unc:
            parts.append(f"{unc} balasan lambat (kemungkinan sudah masuk)")
        if fail:
            parts.append(f"{fail} gagal terkirim")
        if pending:
            parts.append(f"{pending} antre")
        self.sheets_status_lbl.config(text="Google Sheets: " + ", ".join(parts))
        if fail:
            self.chip_sheets.config(text=f"Online: {ok} ok / {fail} gagal",
                                    bg=THEME["badge_red_bg"], fg=THEME["badge_red_fg"],
                                    highlightbackground=THEME["badge_red_border"])
        elif unc:
            self.chip_sheets.config(text=f"Online: {ok} ok / {unc} lambat",
                                    bg=THEME["badge_amber_bg"], fg=THEME["badge_amber_fg"],
                                    highlightbackground=THEME["badge_amber_border"])
        else:
            self.chip_sheets.config(text=f"Online: {ok} tersimpan",
                                    bg=THEME["badge_green_bg"], fg=THEME["badge_green_fg"],
                                    highlightbackground=THEME["badge_green_border"])

    # ── JEMBATAN THREAD -> UI ────────────────────────────────────────────
    def _poll_ui_queue(self):
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "log":
                    self._log(payload)
                elif kind == "window":
                    self._handle_window(payload)
                elif kind == "sheets_result":
                    result, pending = payload
                    if result == "ok":
                        self.sheets_ok_count += 1
                    elif result == "unconfirmed":
                        self.sheets_unconf_count += 1
                    else:
                        self.sheets_fail_count += 1
                    self._refresh_sheets_status(pending)
                elif kind == "raw_rate":
                    ecg_hz, ppg_hz = payload
                    ok = abs(ecg_hz - ECG_FS) <= 10 and abs(ppg_hz - ECG_FS / 2) <= 8
                    self.live_rate = (ecg_hz, ppg_hz, ok)    # ditampilkan di judul kanan grafik langsung
                    if ecg_hz == 0:
                        self.raw_rate_lbl.config(text="Sinyal mentah: menunggu aliran dari alat ...",
                                                 fg=THEME["badge_amber_fg"])
                    else:
                        self.raw_rate_lbl.config(
                            text=f"Sinyal mentah: ECG {ecg_hz:.0f}/dtk, PPG {ppg_hz:.0f}/dtk"
                                 + ("" if ok else "  (di bawah target 200/100 -- sampel hilang!)"),
                            fg=THEME["accent_green"] if ok else THEME["badge_amber_fg"])
                elif kind == "legacy_fw":
                    self.raw_rate_lbl.config(text="Firmware lama: sinyal mentah tidak tersedia (upload firmware terbaru)",
                                             fg=THEME["badge_amber_fg"])
                elif kind == "img_saved":
                    self.img_count += 1
                    self.raw_img_lbl.config(text=f"Gambar tersimpan: {self.img_count} "
                                                 f"(terakhir: {os.path.basename(payload)})")
                    self.raw_chk.config(text=f"Simpan sinyal + gambar tiap window ({self.img_count})")
                elif kind == "conn_lost":
                    self.conn_status_lbl.config(text="Koneksi terputus. Periksa WiFi/USB dan alat.", fg=THEME["accent_red"])
                    self.chip_wifi.config(text="Alat: terputus", bg=THEME["badge_red_bg"], fg=THEME["badge_red_fg"],
                                          highlightbackground=THEME["badge_red_border"])
                elif kind == "conn_restored":
                    self.conn_status_lbl.config(text=f"Koneksi pulih melalui {payload}", fg=THEME["accent_green"])
                    self.chip_wifi.config(text=f"Alat: terhubung ({payload})", bg=THEME["badge_green_bg"], fg=THEME["badge_green_fg"],
                                          highlightbackground=THEME["badge_green_border"])
        except queue.Empty:
            pass
        self._update_rec_health()
        self.root.after(100, self._poll_ui_queue)

    def _update_rec_health(self):
        if not self.recording or self.last_saved_monotonic is None:
            self.rec_health_lbl.config(text="", bg=THEME["bg_card"])
            return
        idle_s = time.monotonic() - self.last_saved_monotonic
        if idle_s < REC_STALE_WARN_S:
            self.rec_health_lbl.config(
                text=f"Data tersimpan {idle_s:.0f} detik lalu", fg=THEME["accent_green"], bg=THEME["bg_card"])
            self.stale_warned = False
        else:
            self.rec_health_lbl.config(
                text=f"Belum ada data valid tersimpan {idle_s:.0f} detik. Periksa koneksi, layar alat, "
                     f"jari di sensor PPG, dan elektroda ECG.",
                fg=THEME["badge_amber_fg"], bg=THEME["badge_amber_bg"])
            if not self.stale_warned:
                self.stale_warned = True
                self._log(f"[WARN] REKAM aktif tapi tidak ada window VALID baru >{REC_STALE_WARN_S:.0f}s "
                          f"-- data berhenti masuk (cek koneksi/alat, jari di PPG, elektroda ECG).")

    def _handle_window(self, w):
        ts_ms = w.get("ts_ms", 0)
        if ts_ms == 0 or ts_ms == self.last_seen_ts:
            return   # belum ada hasil / window sama seperti sebelumnya
        self.last_seen_ts = ts_ms

        # Guard window BASI: firmware lama memajukan ts_ms walau inferensi dilewati
        # (jari/elektroda lepas -> <4 beat), sehingga fitur+probabilitas lama
        # tercatat sbg "window baru" (S04-lari: 21 dari 22 baris identik). Dua window
        # sungguhan tidak mungkin identik di 9 nilai kontinu sekaligus, jadi yg
        # identik = basi -> jangan direkam & jangan digambar. Berlaku utk WiFi & COM,
        # termasuk kalau firmware belum di-reflash.
        sig = tuple(w.get(k) for k in ("prob", "cv_rr", "r_amp_mean", "qrs_width_mean",
                                       "qrs_width_std", "st_level_mean", "st_level_std",
                                       "bpm_ppg", "rmssd_ppg"))
        if sig == self.prev_feat_sig:
            self.stale_skipped += 1
            self._log(f"[WARN] Window basi DILEWATI (fitur identik dgn window sebelumnya -- sinyal "
                      f"ECG/PPG tidak cukup: jari lepas? elektroda longgar?). Total dilewati: {self.stale_skipped}")
            return
        self.prev_feat_sig = sig
        self.have_window = True
        self.last_window_w = dict(w)          # utk gambar manual "Simpan gambar sekarang"
        self.last_window_mono = time.monotonic()

        self._update_visualization(w)  # tampilkan tren + klasifikasi, lepas dari status rekam

        if not self.recording:
            self._log(f"[abaikan, tidak rekam] verdict={w['verdict']} prob={w['prob']:.3f} "
                      f"bpm_ecg={w['bpm_ecg']:.0f} bpm_ppg={w['bpm_ppg']:.0f}")
            return
        if self.subject_id is None or self.kondisi_key is None:
            self._log("[WARN] Window masuk tapi subjek/kondisi belum ditetapkan -- DILEWATI.")
            return

        if self.window_start_ms is None:
            self.window_start_ms = ts_ms
        t_rel_s = (ts_ms - self.window_start_ms) / 1000.0

        # Format rapi dengan jumlah desimal yang presisi, seragam, dan konsisten
        def _fmt(val, decimals=4):
            try:
                if val is None or val == "":
                    return ""
                return f"{float(val):.{decimals}f}"
            except (ValueError, TypeError):
                return str(val) if val is not None else ""

        row = {
            "subject_id": str(self.subject_id),
            "kondisi": str(self.kondisi_key),
            "timestamp_unix_ms": int(ts_ms),
            "t_rel_s": _fmt(t_rel_s, 2),
            "verdict": int(w.get("verdict", 0)),
            "prob": _fmt(w.get("prob", 0.0), 4),
            "beat_count_window": int(w.get("beat_count", 0)),
            "bpm_ecg": _fmt(w.get("bpm_ecg", 0.0), 2),
            "bpm_ppg": _fmt(w.get("bpm_ppg", 0.0), 2),
            "rmssd_ppg": _fmt(w.get("rmssd_ppg", 0.0), 4),
            "cv_rr": _fmt(w.get("cv_rr", 0.0), 4),
            "r_amp_mean": _fmt(w.get("r_amp_mean", 0.0), 4),
            "qrs_width_mean": _fmt(w.get("qrs_width_mean", 0.0), 4),
            "qrs_width_std": _fmt(w.get("qrs_width_std", 0.0), 4),
            "st_level_mean": _fmt(w.get("st_level_mean", 0.0), 4),
            "st_level_std": _fmt(w.get("st_level_std", 0.0), 4),
            "ref_hr_pulseox": str(self.ref_hr).strip() if self.ref_hr is not None else "",
            "ref_spo2_pulseox": str(self.ref_spo2).strip() if self.ref_spo2 is not None else "",
            "catatan_operator": str(self.note_once).strip().replace("\n", " ").replace("\r", "") if self.note_once else "",
            # Jam dinding LAPTOP saat window ini DITERIMA (bukan ts_ms dari ESP32,
            # yg reset tiap device reboot -- lihat catatan CSV_COLUMNS). Dipakai
            # utk mencocokkan presisi dgn waktu di nama file foto (format HH:MM).
            "received_wall_clock": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

        # 1) CSV lokal -- SELALU, ini sumber data resmi (format rapi, encoding utf-8-sig)
        with open(CSV_PATH, "a", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerow([row[c] for c in CSV_COLUMNS])
        self.last_saved_monotonic = time.monotonic()
        self.note_once = ""
        self.note_hint_lbl.config(text="Catatan akan ditambahkan ke data berikutnya.", fg=THEME["text_muted"])
        self.row_count += 1
        self.rowcount_lbl.config(text=f"{self.row_count}")
        self.chip_csv.config(text=f"Tersimpan: {self.row_count} baris")

        # 2) Google Sheets -- best-effort, tidak memblokir/menggagalkan simpan CSV.
        self._post_to_sheets_async(row)

        # 3) Gambar sinyal ECG+PPG window ini (hanya mode COM + stream mentah aktif).
        self._queue_signal_image(w, row, t_rel_s)

        self._log(f"[{self.subject_id}/{self.kondisi_key}] t={t_rel_s:6.1f}s  verdict={w['verdict']}  "
                  f"prob={w['prob']:.3f}  bpm_ecg={w['bpm_ecg']:.0f}  bpm_ppg={w['bpm_ppg']:.0f}  "
                  f"[TERSIMPAN #{self.row_count}]")

    def _log(self, text):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_text.config(state="normal")
        self.log_text.insert("end", f"[{ts}] ", "timestamp")
        
        if "[TERSIMPAN" in text:
            self.log_text.insert("end", f"{text}\n", "saved")
        elif "[WARN]" in text or "gagal" in text.lower():
            self.log_text.insert("end", f"{text}\n", "warn")
        elif "ARITMIA" in text or "verdict=1" in text:
            self.log_text.insert("end", f"{text}\n", "alert")
        elif "[LOGGER]" in text:
            self.log_text.insert("end", f"{text}\n", "logger")
        else:
            self.log_text.insert("end", f"{text}\n", "default")
            
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def on_close(self):
        self.polling = False
        if self.serial_conn is not None:
            try:
                if self.raw_enabled:
                    self.serial_conn.write(b"X")
            except Exception:
                pass
            try:
                self.serial_conn.close()
            except Exception:
                pass
        self._close_raw_recorder()
        self.cfg["raw_capture"] = bool(self.raw_enabled_var.get())
        self.cfg["esp32_ip"] = self.ip_var.get().strip()
        self.cfg["apps_script_url"] = self.sheets_url_var.get().strip()
        save_config(self.cfg)
        try:
            if os.path.exists(LOCK_PATH):
                os.remove(LOCK_PATH)
        except Exception:
            pass
        self.root.destroy()


def main():
    root = tk.Tk()
    LoggerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
