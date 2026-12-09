# -*- coding: utf-8 -*-
"""
monitor_live_signals.py
========================================================================
PEMANTAU REAL-TIME SINYAL RAW PPG MAX30102 (TANPA FILTER)
Tugas Akhir ITERA 2026 — Sinyal Mentah Murni IR & RED + BPM + SpO2
========================================================================
Fitur:
1. Membaca data sinyal mentah murni (Raw RED & IR) + Hardware BPM & SpO2 dari ESP32.
2. Tanpa filter digital (tanpa lowpass/bandpass/notch/smoothing) untuk analisis objektif.
3. Menghitung metrik dasar: DC Baseline, AC Amplitude (Peak-to-Peak & RMS),
   Perfusion Index (PI%), Rasio R mentah, dan estimasi SpO2 RMS.
4. Visualisasi waveform mentah 4 panel + Spektrum FFT.
5. Menyimpan dataset mentah ke latest_ppg_dataset.csv dan plot ke latest_ppg_analysis.png.
========================================================================
"""

import sys
import os
import time
import re
from datetime import datetime
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.fft import rfft, rfftfreq

# ── Konfigurasi Path & Output ──────────────────────────────────────────
OUT_DIR = r"D:\ITERA 2026\TA\output_live_signals"
os.makedirs(OUT_DIR, exist_ok=True)

PPG_CSV = os.path.join(OUT_DIR, "latest_ppg_dataset.csv")
PPG_PNG = os.path.join(OUT_DIR, "latest_ppg_analysis.png")

COM_PORT = "AUTO"
DURATION_S = 7

if len(sys.argv) > 1 and not sys.argv[1].startswith("--"):
    COM_PORT = sys.argv[1]

if len(sys.argv) > 2 and not sys.argv[2].startswith("--"):
    try:
        DURATION_S = int(sys.argv[2])
    except ValueError:
        DURATION_S = 7

BAUD_RATE = 115200
DEFAULT_FS = 50  # Estimasi sample rate default (50-100 Hz)

try:
    import serial
    import serial.tools.list_ports
    HAS_PYSERIAL = True
except ImportError:
    HAS_PYSERIAL = False

# ══════════════════════════════════════════════════════════════════════
# PARSING SERIAL SINYAL RAW
# ══════════════════════════════════════════════════════════════════════

def parse_raw_serial_line(line):
    """
    Menerima baris serial dan mengekstrak:
    - RED raw
    - IR raw
    - BPM hardware (jika ada)
    - SpO2 hardware (jika ada)
    """
    if not line or line.startswith('=') or line.startswith('[') or 'not found' in line.lower() or 'signal' in line.lower() or 'bpm' in line.lower():
        return None

    # Format Key-Value
    kv = {}
    for k, v in re.findall(r'(IR|RED|BPM|AVG|SPO2)\s*[=:]\s*(-?\d+(?:\.\d+)?)', line, re.I):
        kv[k.upper()] = float(v)

    if 'IR' in kv and 'RED' in kv:
        bpm = kv.get('AVG', kv.get('BPM', np.nan))
        spo2 = kv.get('SPO2', np.nan)
        return kv['RED'], kv['IR'], bpm, spo2

    # Format numerik CSV: 'red, ir, bpm_inst, bpm_avg, spo2, spo2_valid'
    parts = [p.strip() for p in line.replace('>', '').replace('<', '').split(',')]
    try:
        nums = [float(p) for p in parts if p]
    except ValueError:
        return None

    if len(nums) >= 6:
        # Format lengkap Basic_MAX30102.ino: red, ir, bpm_inst, bpm_avg, spo2, spo2_valid
        return nums[0], nums[1], nums[3], nums[4]
    elif len(nums) >= 2:
        return nums[0], nums[1], np.nan, np.nan
    elif len(nums) == 1:
        return np.nan, nums[0], np.nan, np.nan

    return None

# ══════════════════════════════════════════════════════════════════════
# ANALISIS METRIK RAW (TANPA FILTER)
# ══════════════════════════════════════════════════════════════════════

def analyze_raw_ppg(timestamps, red_raw, ir_raw, hw_bpm_list, hw_spo2_list, fs):
    red_arr = np.asarray(red_raw, dtype=float)
    ir_arr  = np.asarray(ir_raw, dtype=float)
    t_arr   = np.asarray(timestamps, dtype=float)
    n = len(ir_arr)

    # 1. DC Baselines
    dc_ir  = float(np.mean(ir_arr))
    dc_red = float(np.nanmean(red_arr)) if not np.all(np.isnan(red_arr)) else 0.0

    # 2. AC Murni
    ac_ir_raw  = ir_arr - dc_ir
    ac_red_raw = (red_arr - dc_red) if dc_red > 0 else np.zeros_like(ir_arr)

    # 3. Amplitudo Denyut Mentah (Peak-to-Peak & RMS)
    p2p_ir  = float(np.ptp(ir_arr))
    p2p_red = float(np.ptp(red_arr)) if dc_red > 0 else 0.0

    rms_ir  = float(np.std(ac_ir_raw))
    rms_red = float(np.std(ac_red_raw)) if dc_red > 0 else 0.0

    # 4. Perfusion Index (PI %)
    pi_ir  = (rms_ir / max(dc_ir, 1.0)) * 100.0
    pi_red = (rms_red / max(dc_red, 1.0)) * 100.0 if dc_red > 0 else 0.0

    # 5. Rasio R Mentah & Estimasi SpO2
    r_ratio = np.nan
    spo2_est = np.nan
    if dc_red > 100 and dc_ir > 100 and rms_ir > 0:
        r_ratio = (rms_red / dc_red) / (rms_ir / dc_ir)
        spo2_calc = -23.3 * (r_ratio - 0.4) + 100.0
        if 50.0 <= spo2_calc <= 105.0:
            spo2_est = np.clip(spo2_calc, 70.0, 100.0)

    # 6. Status Jari
    finger_on = dc_ir > 30000.0

    # 7. Hardware metrics
    valid_bpms = [b for b in hw_bpm_list if not np.isnan(b) and b > 20]
    valid_spo2s = [s for s in hw_spo2_list if not np.isnan(s) and s > 60]
    last_hw_bpm = float(np.median(valid_bpms[-10:])) if len(valid_bpms) > 0 else np.nan
    last_hw_spo2 = float(np.median(valid_spo2s[-10:])) if len(valid_spo2s) > 0 else np.nan

    # 8. Spektrum FFT Mentah
    freqs = rfftfreq(n, 1.0 / fs)
    fft_ir = np.abs(rfft(ac_ir_raw)) / max(n, 1)

    pulse_mask = (freqs >= 0.6) & (freqs <= 3.5)
    bpm_fft = np.nan
    if np.any(pulse_mask) and finger_on:
        peak_idx = np.argmax(fft_ir[pulse_mask])
        peak_freq = freqs[pulse_mask][peak_idx]
        bpm_fft = peak_freq * 60.0

    return {
        'n_samples': n,
        'duration_s': float(t_arr[-1] - t_arr[0]) if n > 1 else 0.0,
        'fs': fs,
        'dc_ir': dc_ir,
        'dc_red': dc_red,
        'p2p_ir': p2p_ir,
        'p2p_red': p2p_red,
        'rms_ir': rms_ir,
        'rms_red': rms_red,
        'pi_ir': pi_ir,
        'pi_red': pi_red,
        'r_ratio': r_ratio,
        'spo2_est': spo2_est,
        'bpm_fft': bpm_fft,
        'hw_bpm': last_hw_bpm,
        'hw_spo2': last_hw_spo2,
        'finger_on': finger_on,
        'freqs': freqs,
        'fft_ir': fft_ir
    }

# ══════════════════════════════════════════════════════════════════════
# VISUALISASI DASHBOARD SINYAL RAW (4 PANEL)
# ══════════════════════════════════════════════════════════════════════

def plot_raw_dashboard(timestamps, red_raw, ir_raw, metrics, session_id):
    fig = plt.figure(figsize=(15, 10), dpi=120)
    plt.suptitle(f"PEMANTAU SINYAL RAW PPG MAX30102 (TANPA FILTER) — SESI: {session_id}",
                 fontsize=13, fontweight='bold', y=0.98)

    t_arr = np.asarray(timestamps)
    ir_arr = np.asarray(ir_raw)
    red_arr = np.asarray(red_raw)

    # Subplot 1: Sinyal RAW Penuh
    ax1 = plt.subplot(2, 2, 1)
    ax1.plot(t_arr, ir_arr, color='#0284c7', linewidth=1.3, label=f"Raw IR (DC={metrics['dc_ir']:.0f})")
    if not np.all(np.isnan(red_arr)):
        ax1.plot(t_arr, red_arr, color='#ea580c', linewidth=1.3, label=f"Raw RED (DC={metrics['dc_red']:.0f})")
    ax1.set_title("1. Sinyal ADC Mentah (Raw Counts)", fontweight='bold')
    ax1.set_xlabel("Waktu (detik)")
    ax1.set_ylabel("Nilai ADC (18-bit)")
    ax1.grid(True, alpha=0.3)
    ax1.legend(loc='upper right', fontsize=8)

    # Subplot 2: AC Pulsatile Mentah
    ax2 = plt.subplot(2, 2, 2)
    ac_ir = ir_arr - metrics['dc_ir']
    ax2.plot(t_arr, ac_ir, color='#0284c7', linewidth=1.3, label=f"IR AC (Vpp={metrics['p2p_ir']:.0f}, RMS={metrics['rms_ir']:.1f})")
    if not np.all(np.isnan(red_arr)) and metrics['dc_red'] > 0:
        ac_red = red_arr - metrics['dc_red']
        ax2.plot(t_arr, ac_red, color='#ea580c', linewidth=1.2, linestyle='--', label=f"RED AC (Vpp={metrics['p2p_red']:.0f}, RMS={metrics['rms_red']:.1f})")
    ax2.set_title(f"2. Denyut AC Mentah (IR PI={metrics['pi_ir']:.3f}%)", fontweight='bold')
    ax2.set_xlabel("Waktu (detik)")
    ax2.set_ylabel("Amplitudo AC Relatif")
    ax2.grid(True, alpha=0.3)
    ax2.legend(loc='upper right', fontsize=8)

    # Subplot 3: Spektrum Frekuensi FFT Mentah
    ax3 = plt.subplot(2, 2, 3)
    freqs = metrics['freqs']
    fft_ir = metrics['fft_ir']
    ax3.plot(freqs, fft_ir, color='#0d9488', linewidth=1.3, label='Spektrum FFT IR Raw')
    ax3.axvspan(0.6, 3.5, color='#10b981', alpha=0.15, label='Rentang Denyut (36-210 BPM)')
    if not np.isnan(metrics['bpm_fft']):
        ax3.axvline(x=metrics['bpm_fft'] / 60.0, color='red', linestyle=':', label=f"Puncak: {metrics['bpm_fft']:.0f} BPM")
    ax3.set_xlim(0, min(15.0, metrics['fs'] / 2.0))
    ax3.set_title("3. Spektrum Frekuensi FFT Raw (0 - 15 Hz)", fontweight='bold')
    ax3.set_xlabel("Frekuensi (Hz)")
    ax3.set_ylabel("Magnitudo")
    ax3.grid(True, alpha=0.3)
    ax3.legend(loc='upper right', fontsize=8)

    # Subplot 4: Matriks Evaluasi & Ringkasan Sensor
    ax4 = plt.subplot(2, 2, 4)
    ax4.axis('off')

    status_str = "TERPASANG (FINGER ON)" if metrics['finger_on'] else "LEPAS / TIDAK ADA JARI"
    hw_bpm_str = f"{metrics['hw_bpm']:.0f} bpm" if not np.isnan(metrics['hw_bpm']) else "--"
    hw_spo2_str = f"{metrics['hw_spo2']:.0f} %" if not np.isnan(metrics['hw_spo2']) else "--"

    summary_text = (
        f"=================================================================\n"
        f"        RINGKASAN ANALISIS SINYAL RAW MAX30102 (NO FILTER)\n"
        f"=================================================================\n"
        f" • Status Jari       : {status_str}\n"
        f" • Durasi Rekaman    : {metrics['duration_s']:.2f} s ({metrics['n_samples']} sampel @ {metrics['fs']:.1f} Hz)\n"
        f" -----------------------------------------------------------------\n"
        f" [PENGUKURAN HARDWARE SPARKFUN]\n"
        f"  - Heart Rate (BPM) : {hw_bpm_str}\n"
        f"  - Saturasi SpO2    : {hw_spo2_str}\n"
        f" -----------------------------------------------------------------\n"
        f" [KARAKTERISTIK SINYAL RAW]\n"
        f"  - IR Baseline (DC) : {metrics['dc_ir']:.0f} counts (AC RMS = {metrics['rms_ir']:.1f})\n"
        f"  - RED Baseline(DC) : {metrics['dc_red']:.0f} counts (AC RMS = {metrics['rms_red']:.1f})\n"
        f"  - Perfusion Index  : IR = {metrics['pi_ir']:.3f} % | RED = {metrics['pi_red']:.3f} %\n"
        f"  - Rasio R Mentah   : {metrics['r_ratio']:.4f}\n"
        f"  - Estimasi SpO2    : {metrics['spo2_est']:.1f} %\n"
        f"  - Peak FFT Rate    : {metrics['bpm_fft']:.0f} BPM\n"
        f"================================================================="
    )

    ax4.text(0.01, 0.95, summary_text, family='monospace', fontsize=8.5, va='top',
             bbox=dict(boxstyle='round', facecolor='#f8fafc', edgecolor='#cbd5e1', alpha=0.95))

    plt.tight_layout(rect=[0, 0, 1, 0.96])
    plt.savefig(PPG_PNG, dpi=150)
    plt.close(fig)

# ══════════════════════════════════════════════════════════════════════
# REKAMAN LIVE SERIAL RAW
# ══════════════════════════════════════════════════════════════════════

def run_live_raw_ppg(selected_port, duration):
    session_id = f"raw_ppg_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    print("=" * 75)
    print(f" MEREKAM SINYAL RAW MURNI MAX30102: {session_id}")
    print(f" Port: {selected_port} | Durasi: {duration}s | Filter: NONE (Murni Mentah)")
    print("=" * 75)

    red_raw, ir_raw, hw_bpm, hw_spo2, timestamps = [], [], [], [], []
    t_start = time.time()
    ser = None

    try:
        ser = serial.Serial(selected_port, BAUD_RATE, timeout=1.0)
        ser.reset_input_buffer()
        time.sleep(0.3)

        while (time.time() - t_start) < (duration + 1.0):
            line = ser.readline().decode('utf-8', errors='ignore').strip()
            parsed = parse_raw_serial_line(line)
            if parsed is None:
                continue

            r_val, ir_val, bpm_val, spo2_val = parsed
            red_raw.append(r_val)
            ir_raw.append(ir_val)
            hw_bpm.append(bpm_val)
            hw_spo2.append(spo2_val)
            timestamps.append(round(time.time() - t_start, 4))

        ser.close()

    except Exception as e:
        if ser and ser.is_open:
            ser.close()
        print(f"[ERROR] Gagal membaca port {selected_port}: {e}")
        print("Pastikan Serial Monitor di VS Code / Arduino IDE sudah DITUTUP!")
        return False

    if len(ir_raw) < 20:
        print(f"[ERROR] Data terlalu sedikit ({len(ir_raw)} sampel diterima). Pastikan ESP32 aktif.")
        return False

    t_arr = np.asarray(timestamps)
    diffs = np.diff(t_arr)
    fs_actual = 1.0 / float(np.median(diffs)) if len(diffs) > 0 and np.median(diffs) > 0 else DEFAULT_FS

    metrics = analyze_raw_ppg(timestamps, red_raw, ir_raw, hw_bpm, hw_spo2, fs_actual)

    print(f"\n[HASIL] {len(ir_raw)} sampel raw berhasil direkam ({metrics['duration_s']:.2f} detik @ {fs_actual:.1f} Hz)")
    print(f" • Status Jari       : {'FINGER ON (Terdeteksi)' if metrics['finger_on'] else 'NO FINGER (Lepas)'}")
    print(f" • Hardware BPM      : {metrics['hw_bpm']:.0f} bpm | SpO2: {metrics['hw_spo2']:.0f} %")
    print(f" • IR Baseline (DC)  : {metrics['dc_ir']:.0f} | AC RMS = {metrics['rms_ir']:.1f} | PI = {metrics['pi_ir']:.3f}%")
    print(f" • RED Baseline (DC) : {metrics['dc_red']:.0f} | AC RMS = {metrics['rms_red']:.1f} | PI = {metrics['pi_red']:.3f}%")
    if not np.isnan(metrics['r_ratio']):
        print(f" • Rasio R Mentah    : {metrics['r_ratio']:.4f}  -->  Estimasi SpO2 = {metrics['spo2_est']:.1f}%")
    if not np.isnan(metrics['bpm_fft']):
        print(f" • Puncak Frekuensi  : {metrics['bpm_fft']:.0f} BPM")

    df = pd.DataFrame({
        'time_s': timestamps,
        'red_raw': red_raw,
        'ir_raw': ir_raw,
        'hw_bpm': hw_bpm,
        'hw_spo2': hw_spo2
    })
    df.to_csv(PPG_CSV, index=False)
    print(f"\n[CSV] Disimpan : {PPG_CSV}")

    plot_raw_dashboard(timestamps, red_raw, ir_raw, metrics, session_id)
    print(f"[PNG] Disimpan : {PPG_PNG}")

    return True

# ══════════════════════════════════════════════════════════════════════
# MAIN ENTRYPOINT
# ══════════════════════════════════════════════════════════════════════

def main():
    print("=" * 75)
    print(" MONITOR LIVE SINYAL RAW MAX30102 (TANPA FILTER)")
    print("=" * 75)

    if not HAS_PYSERIAL:
        print("[ERROR] pyserial belum terpasang. Jalankan: pip install pyserial")
        return

    ports = [p.device for p in serial.tools.list_ports.comports()]
    print(f"[INFO] Port Serial Terdeteksi: {ports}")

    selected_port = COM_PORT
    if selected_port.upper() == "AUTO" or selected_port not in ports:
        if len(ports) > 0:
            selected_port = ports[0]
            print(f"[INFO] Menggunakan port serial: {selected_port}")
        else:
            print("[ERROR] Tidak ada port COM terdeteksi.")
            return

    while True:
        run_live_raw_ppg(selected_port, DURATION_S)
        if not sys.stdin.isatty():
            break
        print("-" * 75)
        ans = input("[INPUT] Rekam sesi berikutnya? (y/n) [default: n]: ").strip().lower()
        if ans != 'y':
            print("[INFO] Selesai.")
            break

if __name__ == "__main__":
    main()
