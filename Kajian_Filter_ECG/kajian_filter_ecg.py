
"""Kajian filter ECG untuk wearable AD8232: apakah morfologi PQRST tetap terjaga?

Menjalankan percobaan terkontrol pada MIT-BIH (resample ke fs perangkat = 200 Hz):
  A  = sinyal asli MIT-BIH  (domain data TRAINING model; fitur dihitung tanpa filter digital)
  B  = A setelah rantai analog AD8232 (HPF 2-pole 0.5 Hz + LPF 2-pole 40 Hz) + ADC 12-bit ESP32
       -> inilah sinyal yg SEBENARNYA diterima firmware (selalu ada, apa pun filter digitalnya)
  B + filter digital kandidat (kausal/real-time maupun fase-nol/offline).

Metrik (didefinisikan SAMA dgn firmware & Training_LightGBM.ipynb):
  r_amp, lebar QRS (ambang 30%), level ST (R+80 ms) -> pergeseran fitur dlm satuan "skala training"
  (RobustScaler scale dari scaler_params.h). Pergeseran > ~0.25 skala = berisiko menggeser prediksi.
  nRMSE per segmen (P / QRS / ST-T), dlm % amplitudo R, utk menilai kerusakan morfologi PQRST.

Skenario: bersih, baseline wander, 50 Hz, EMG, gerak elektroda, gabungan (noise SINTETIS, sebelum rantai analog)
          + 'konfusi laju sampel' (alat sebenarnya ~50 Hz tapi filter/firmware mengira 200 Hz).

Jalankan:  python kajian_filter_ecg.py            (hasil: tabel di terminal + kajian_filter_ecg.png, ditimpa tiap run)
"""
import os
import sys
import warnings

import numpy as np
import pywt
import wfdb
from scipy import signal as sg

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
MITBIH_DIR = os.path.join(os.path.dirname(HERE), "mit-bih-arrhythmia-database-1.0.0")
RECORDS = ["100", "101", "103", "105", "112", "113", "115", "117", "121", "122", "123", "202"]
FS_SRC, FS_HI, FS = 360, 1000, 200
SEG_S, SKIP_S, WIN_S = 130, 12, 10
COUNTS_PER_MV = 1.1 / 3.3 * 4095          # gain total ~1100 (asumsi firmware: ADC_TO_MV) -> ~1365 hitungan/mV
ADC_SIGMA_LSB = 15                         # derau ADC ESP32 tipikal 10-30 LSB (sumber komunitas) -- anggapan konservatif
SCALE = {"r_amp": 0.8738872, "qrs": 22.1834, "st": 0.1026085, "qrs_sd": 10.23905, "st_sd": 0.0640778}  # scaler_params.h
Z_RISK = 0.25                              # batas "berisiko" (satuan skala training)
rng_master = np.random.default_rng(21)


# ───────────────────────── fitur beat (replika firmware/ArrhythmiaDetector.cpp & notebook) ──────────────────
def beat_feats(sig, r_idx, fs_assumed=200.0):
    half, off = int(110 * fs_assumed / 1000.0), int(80 * fs_assumed / 1000.0)
    lo, hi = r_idx - half, r_idx + half
    if lo < 0 or hi + off >= len(sig):
        return None
    w = sig[lo:hi + 1]
    base = (w[:5].mean() + w[-5:].mean()) / 2.0
    dev = np.abs(w - base)
    slo, shi = max(0, half - 5), min(len(dev), half + 6)
    pk = slo + int(np.argmax(dev[slo:shi]))
    amp = float(dev[pk])
    if amp < 1e-6:
        return None
    above = dev > 0.3 * amp
    left = right = pk
    while left > 0 and above[left - 1]:
        left -= 1
    while right < len(above) - 1 and above[right + 1]:
        right += 1
    return amp, (right - left) * (1000.0 / fs_assumed), float(sig[r_idx + off] - base)


def refine_r(sig, r_guess, span=10):
    lo, hi = max(0, r_guess - span), min(len(sig), r_guess + span + 1)
    if hi - lo < 3:
        return None
    seg = sig[lo:hi]
    return lo + int(np.argmax(np.abs(seg - np.median(seg))))


def seg_arrays(sig, r_idx, fs=200):
    """Potongan beat [-250,+400] ms, offset-nya dibuang dgn baseline ala firmware."""
    a, b = int(0.25 * fs), int(0.40 * fs)
    lo, hi = r_idx - a, r_idx + b
    if lo < 0 or hi >= len(sig):
        return None
    w = sig[lo:hi + 1]
    h = int(110 * fs / 1000.0)
    ww = sig[r_idx - h:r_idx + h + 1]
    base = (ww[:5].mean() + ww[-5:].mean()) / 2.0
    return w - base


def seg_masks(fs=200):
    t = (np.arange(int(0.65 * fs) + 1) - int(0.25 * fs)) / fs * 1000.0
    return {"P": (t >= -250) & (t < -80), "QRS": (t >= -60) & (t <= 60), "ST-T": (t > 60)}


# ───────────────────────── noise sintetis (di masukan elektroda, mV) ─────────────────────────
def make_noise(kind, n, fs, rng):
    t = np.arange(n) / fs
    out = np.zeros(n)
    if kind in ("bw", "semua"):
        out += 0.30 * np.sin(2 * np.pi * 0.28 * t + rng.uniform(0, 6.28))        # napas
        out += 0.50 * np.sin(2 * np.pi * 0.07 * t + rng.uniform(0, 6.28))        # drift impedansi
        out += 0.15 * np.sin(2 * np.pi * 0.60 * t + rng.uniform(0, 6.28))        # ayunan badan
    if kind in ("pli", "semua"):
        am = 1.0 + 0.2 * np.sin(2 * np.pi * 0.1 * t)
        out += 0.12 * am * np.sin(2 * np.pi * 50.0 * t + rng.uniform(0, 6.28))   # 50 Hz sisa CMRR
    if kind in ("emg", "semua"):
        w = rng.normal(0, 1, n)
        sos = sg.butter(4, [20, 120], "band", fs=fs, output="sos")
        e = sg.sosfilt(sos, w)
        out += 0.06 * e / np.std(e)
    if kind in ("motion", "semua"):
        ev = rng.poisson(0.15 * n / fs)
        for _ in range(ev):
            i0 = int(rng.uniform(0, n * 0.95))
            amp = rng.normal(0, 1.0)
            tau = 0.4 * fs
            L = min(int(5 * tau), n - i0)
            out[i0:i0 + L] += amp * np.exp(-np.arange(L) / tau)
            Lb = min(int(0.5 * fs), n - i0)
            out[i0:i0 + Lb] += 0.3 * np.sin(2 * np.pi * rng.uniform(3, 8) * np.arange(Lb) / fs)
    return out


# ───────────────────────── rantai analog AD8232 + ADC ─────────────────────────
SOS_HP = sg.butter(2, 0.5, "hp", fs=FS_HI, output="sos")
SOS_LP = sg.butter(2, 40.0, "lp", fs=FS_HI, output="sos")


def analog_chain(x_hi):
    return sg.sosfilt(SOS_LP, sg.sosfilt(SOS_HP, x_hi))


def adc_sample(y_hi, fs_dev, rng, with_noise=True):
    k = FS_HI // fs_dev
    y = y_hi[::k]
    if with_noise:
        c = np.round(2048 + COUNTS_PER_MV * y + rng.normal(0, ADC_SIGMA_LSB, len(y)))
        return (c - 2048) / COUNTS_PER_MV
    return y


# ───────────────────────── filter kandidat (di fs perangkat) ─────────────────────────
def sos_causal(sos):
    return lambda y: sg.sosfilt(sos, y - y[0]) if False else sg.sosfilt(sos, y)


def build_filters(fs=200):
    F = {}
    F["Tanpa filter digital (B)"] = (lambda y: y, "-", "kausal")
    a = 0.003
    F["DC-tracker firmware (a=0.003, ~0.1 Hz)"] = (lambda y: y - sg.lfilter([a], [1, -(1 - a)], y, zi=[(1 - a) * y[0]])[0], "HP", "kausal")
    F["HP orde-1 0.05 Hz (anjuran AHA real-time)"] = (lambda y: sg.sosfilt(sg.butter(1, 0.05, "hp", fs=fs, output="sos"), y), "HP", "kausal")
    F["HP orde-1 0.5 Hz kausal"] = (lambda y: sg.sosfilt(sg.butter(1, 0.5, "hp", fs=fs, output="sos"), y), "HP", "kausal")
    F["BP Butterworth 0.5-40 Hz orde-2 kausal (BAB III)"] = (lambda y: sg.sosfilt(sg.butter(2, [0.5, 40], "band", fs=fs, output="sos"), y), "BP", "kausal")
    F["BP Butterworth 0.5-40 Hz orde-4 fase-nol (skrip training)"] = (lambda y: sg.sosfiltfilt(sg.butter(4, [0.5, 40], "band", fs=fs, output="sos"), y), "BP", "offline")
    F["HP 0.67 Hz orde-2 fase-nol (acuan AHA/offline)"] = (lambda y: sg.sosfiltfilt(sg.butter(2, 0.67, "hp", fs=fs, output="sos"), y), "HP", "offline")
    F["Rata-rata bergerak 3 titik"] = (lambda y: np.convolve(y, np.ones(3) / 3, "same"), "LP", "tunda 1 smp")
    F["Rata-rata bergerak 5 titik"] = (lambda y: np.convolve(y, np.ones(5) / 5, "same"), "LP", "tunda 2 smp")
    F["Savitzky-Golay w=7 p=3"] = (lambda y: sg.savgol_filter(y, 7, 3), "LP", "tunda 3 smp")
    F["Savitzky-Golay w=11 p=3"] = (lambda y: sg.savgol_filter(y, 11, 3), "LP", "tunda 5 smp")
    nb, na = sg.iirnotch(50.0, 30.0, fs=fs)
    F["Notch 50 Hz (Q=30) kausal"] = (lambda y: sg.lfilter(nb, na, y), "NOTCH", "kausal")
    F["Median baseline (200 ms + 600 ms)"] = (lambda y: y - sg.medfilt(sg.medfilt(y, 41), 121), "BASELINE", "tunda 0.3 dtk")

    def wav_bl(y):
        n = len(y)
        c = pywt.wavedec(y, "db4", level=8)
        c[0] = np.zeros_like(c[0])
        return pywt.waverec(c, "db4")[:n]
    F["Wavelet db4 baseline (buang aproksimasi L8)"] = (wav_bl, "BASELINE", "offline")
    F["USULAN: SG w=7 p=3 + notch 50 Hz"] = (lambda y: sg.savgol_filter(sg.lfilter(nb, na, y), 7, 3), "KOMBINASI", "tunda 3 smp")
    return F


# ───────────────────────── data ─────────────────────────
def load_beats(rid):
    p = os.path.join(MITBIH_DIR, rid)
    rec = wfdb.rdrecord(p, sampto=FS_SRC * SEG_S, channels=[0])
    ann = wfdb.rdann(p, "atr", sampto=FS_SRC * SEG_S)
    x = rec.p_signal[:, 0].astype(float)
    idx, sym = np.array(ann.sample), np.array(ann.symbol)
    keep = []
    for i in range(1, len(idx) - 1):
        if sym[i] == "N" and sym[i - 1] == "N" and sym[i + 1] == "N":
            rr1, rr2 = (idx[i] - idx[i - 1]) / FS_SRC, (idx[i + 1] - idx[i]) / FS_SRC
            if 0.45 < rr1 < 1.6 and 0.45 < rr2 < 1.6 and idx[i] / FS_SRC > SKIP_S:
                keep.append(idx[i])
    x_hi = sg.resample_poly(x, 25, 9)
    return x_hi, np.round(np.array(keep) * FS_HI / FS_SRC).astype(int)


def pipeline_signals(x_hi, kind, rng, fs_dev=200):
    noise = make_noise(kind, len(x_hi), FS_HI, rng) if kind != "bersih" else 0.0
    y_hi = analog_chain(x_hi + noise)
    return adc_sample(y_hi, fs_dev, rng, with_noise=(kind != "ref"))


def extract_all(sig, r_hi, fs_dev, fs_assumed, delay_s=0.0):
    k = FS_HI // fs_dev
    out = []
    for r in r_hi:
        r0 = int(round(r / k + delay_s * fs_dev))
        rr = refine_r(sig, r0, span=max(2, int(0.05 * fs_dev)))
        if rr is None:
            out.append(None)
            continue
        f = beat_feats(sig, rr, fs_assumed)
        s = seg_arrays(sig, rr, fs_assumed) if fs_assumed == fs_dev else None
        out.append((rr, f, s))
    return out


def zshift(ref_f, f):
    """Pergeseran fitur level-window (rata-rata beat per 10 dtk) dlm satuan skala training."""
    return None


def window_stats(beats_rr, feats, fs_dev, tag_t):
    """Kelompokkan fitur beat per window 10 dtk -> (mean amp, mean w, std w, mean st, std st)."""
    res = {}
    for t, f in zip(tag_t, feats):
        if f is None:
            continue
        res.setdefault(int(t // WIN_S), []).append(f)
    out = {}
    for k, v in res.items():
        if len(v) < 5:
            continue
        v = np.array(v)
        out[k] = np.array([v[:, 0].mean(), v[:, 1].mean(), v[:, 1].std(), v[:, 2].mean(), v[:, 2].std()])
    return out


Z_SCALE = np.array([SCALE["r_amp"], SCALE["qrs"], SCALE["qrs_sd"], SCALE["st"], SCALE["st_sd"]])
FEAT_NAMES = ["r_amp_mean", "qrs_width_mean", "qrs_width_std", "st_level_mean", "st_level_std"]


def main():
    rng = np.random.default_rng(21)
    filters = build_filters(FS)
    fnames = list(filters.keys())
    scen = ["bersih", "bw", "pli", "emg", "motion", "semua"]
    scen_label = {"bersih": "Bersih", "bw": "Baseline wander", "pli": "Powerline 50 Hz", "emg": "EMG", "motion": "Gerak elektroda", "semua": "Gabungan"}
    masks = seg_masks(FS)

    # akumulator
    acc_clean = {n: {"dR": [], "dW": [], "dST": [], "P": [], "QRS": [], "ST-T": [], "zmax_vsB": [], "zmax_vsA": []} for n in fnames}
    acc_noise = {s: {n: {"nrmse": [], "dST": [], "z": []} for n in fnames} for s in scen}
    examples = {}
    rmax = []
    n_beats_total = 0

    for rid in RECORDS:
        x_hi, r_hi = load_beats(rid)
        if len(r_hi) < 30:
            print(f"  [lewati] {rid}: beat N bersih terlalu sedikit ({len(r_hi)})")
            continue
        t_s = r_hi / FS_HI
        # sinyal A (domain training) dan referensi B bersih tanpa derau ADC
        A = sg.resample_poly(x_hi, 1, 5)
        B_ref = pipeline_signals(x_hi, "ref", rng)
        refA = extract_all(A, r_hi, FS, FS)
        refB = extract_all(B_ref, r_hi, FS, FS)
        okidx = [i for i in range(len(r_hi)) if refA[i] and refA[i][1] and refB[i] and refB[i][1] and refA[i][2] is not None and refB[i][2] is not None]
        n_beats_total += len(okidx)
        rmax += [refA[i][1][0] for i in okidx]
        wsA = window_stats(None, [refA[i][1] if i in okidx else None for i in range(len(r_hi))], FS, t_s)
        wsB = window_stats(None, [refB[i][1] if i in okidx else None for i in range(len(r_hi))], FS, t_s)

        for sc in scen:
            rng_s = np.random.default_rng(1000 + RECORDS.index(rid))
            y = pipeline_signals(x_hi, sc, rng_s)              # B (dengan derau skenario + derau ADC)
            for name in fnames:
                fn, _, _ = filters[name]
                z = fn(y)
                ex = extract_all(z, r_hi, FS, FS)
                feats = [ex[i][1] if (i in okidx and ex[i] and ex[i][1]) else None for i in range(len(r_hi))]
                ws = window_stats(None, feats, FS, t_s)
                # nRMSE beat (segmen) thd B bersih
                tot = []
                for i in okidx:
                    if not (ex[i] and ex[i][2] is not None):
                        continue
                    sref, s = refB[i][2], ex[i][2]
                    amp = refB[i][1][0]
                    tot.append(100 * np.sqrt(np.mean((s - sref) ** 2)) / amp)
                zs = []
                for k_, v in ws.items():
                    if k_ in wsB:
                        zs.append(np.abs(v - wsB[k_]) / Z_SCALE)
                zmax = float(np.median(np.max(np.array(zs), axis=1))) if zs else np.nan
                dst = [(ex[i][1][2] - refB[i][1][2]) * 1000 for i in okidx if ex[i] and ex[i][1]]
                acc_noise[sc][name]["nrmse"].append(float(np.mean(tot)) if tot else np.nan)
                acc_noise[sc][name]["dST"].append(float(np.median(np.abs(dst))) if dst else np.nan)
                acc_noise[sc][name]["z"].append(zmax)
                if sc == "bersih":
                    a = acc_clean[name]
                    dR = [100 * (ex[i][1][0] - refB[i][1][0]) / refB[i][1][0] for i in okidx if ex[i] and ex[i][1]]
                    dW = [ex[i][1][1] - refB[i][1][1] for i in okidx if ex[i] and ex[i][1]]
                    a["dR"].append(np.median(dR)); a["dW"].append(np.median(dW)); a["dST"].append(np.median(dst))
                    for seg, m in masks.items():
                        e = [100 * np.sqrt(np.mean((ex[i][2][m] - refB[i][2][m]) ** 2)) / refB[i][1][0] for i in okidx if ex[i] and ex[i][2] is not None]
                        a[seg].append(float(np.mean(e)))
                    a["zmax_vsB"].append(zmax)
                    zA = [np.abs(v - wsA[k_]) / Z_SCALE for k_, v in ws.items() if k_ in wsA]
                    a["zmax_vsA"].append(float(np.median(np.max(np.array(zA), axis=1))) if zA else np.nan)
                    if rid == "100" and "seg" not in examples:
                        pass
            if sc == "bersih" and rid == "100":
                # contoh beat (rata-rata) utk gambar
                def avg_beat(sig):
                    segs = []
                    for r in r_hi[:60]:
                        rr = refine_r(sig, int(round(r / 5)), 10)
                        s = seg_arrays(sig, rr) if rr else None
                        if s is not None:
                            segs.append(s)
                    return np.mean(segs, axis=0)
                examples["A (training / MIT-BIH)"] = avg_beat(A)
                examples["B (rantai AD8232)"] = avg_beat(B_ref)
                for nm in ["BP Butterworth 0.5-40 Hz orde-2 kausal (BAB III)", "BP Butterworth 0.5-40 Hz orde-4 fase-nol (skrip training)",
                           "Rata-rata bergerak 5 titik", "Savitzky-Golay w=7 p=3", "HP orde-1 0.5 Hz kausal", "Median baseline (200 ms + 600 ms)"]:
                    examples["B + " + nm] = avg_beat(filters[nm][0](B_ref))
        print(f"  rekaman {rid}: {len(okidx)} beat N bersih dipakai", flush=True)

    # ───────── Tabel 0: pergeseran domain per fitur akibat RANTAI ANALOG saja (B vs A) ─────────
    variants = {
        "AD8232 penuh (HP2 0.5 Hz + LP2 40 Hz)": (sg.butter(2, 0.5, "hp", fs=FS_HI, output="sos"), sg.butter(2, 40, "lp", fs=FS_HI, output="sos")),
        "hanya HPF 2-pole 0.5 Hz": (sg.butter(2, 0.5, "hp", fs=FS_HI, output="sos"), None),
        "hanya LPF 2-pole 40 Hz": (None, sg.butter(2, 40, "lp", fs=FS_HI, output="sos")),
        "HPF 2-pole 0.05 Hz + LPF 2-pole 40 Hz": (sg.butter(2, 0.05, "hp", fs=FS_HI, output="sos"), sg.butter(2, 40, "lp", fs=FS_HI, output="sos")),
        "HPF 2-pole 0.5 Hz + LPF 2-pole 100 Hz": (sg.butter(2, 0.5, "hp", fs=FS_HI, output="sos"), sg.butter(2, 100, "lp", fs=FS_HI, output="sos")),
    }
    dom = {k: [[] for _ in range(5)] for k in variants}
    for rid in RECORDS:
        x_hi, r_hi = load_beats(rid)
        if len(r_hi) < 30:
            continue
        t_s = r_hi / FS_HI
        A = sg.resample_poly(x_hi, 1, 5)
        exA = extract_all(A, r_hi, FS, FS)
        fA = [e[1] if (e and e[1]) else None for e in exA]
        wA = window_stats(None, fA, FS, t_s)
        for k, (shp, slp) in variants.items():
            y = x_hi.copy()
            if shp is not None:
                y = sg.sosfilt(shp, y)
            if slp is not None:
                y = sg.sosfilt(slp, y)
            ex = extract_all(y[::5], r_hi, FS, FS)
            w = window_stats(None, [e[1] if (e and e[1]) else None for e in ex], FS, t_s)
            for key in w:
                if key in wA:
                    d = w[key] - wA[key]
                    for j in range(5):
                        dom[k][j].append(d[j])
    print("\nTABEL 0 -- PERGESERAN FITUR AKIBAT RANTAI ANALOG SAJA (tanpa filter digital) terhadap domain training (A)")
    print("           median selisih per window 10 dtk; z = selisih / skala training (|z| > 0.25 = berisiko)")
    print(f"{'Rantai analog':42s}" + "".join(f"{n[:14]:>16s}" for n in FEAT_NAMES))
    rows0 = []
    for k in variants:
        meds = [float(np.median(dom[k][j])) for j in range(5)]
        zz = [m / Z_SCALE[j] for j, m in enumerate(meds)]
        rows0.append((k, meds, zz))
        cells = "".join(f"{m:+9.3f}({z:+5.2f})" for m, z in zip(meds, zz))
        print(f"{k:42s}{cells}")
    print("  satuan: r_amp mV | qrs ms | st mV")

    # ───────── konfusi laju sampel: alat nyata ~50 Hz, filter & firmware mengira 200 Hz ─────────
    conf = {}
    labels50 = [("200 Hz (benar), tanpa filter", 200, None),
                ("50 Hz, tanpa filter", 50, None),
                ("50 Hz + DC-tracker a=0.003 (utk 200 Hz)", 50, "DC-tracker firmware (a=0.003, ~0.1 Hz)"),
                ("50 Hz + HP orde-1 0.5 Hz (utk 200 Hz)", 50, "HP orde-1 0.5 Hz kausal"),
                ("50 Hz + BP 0.5-40 orde-2 (utk 200 Hz)", 50, "BP Butterworth 0.5-40 Hz orde-2 kausal (BAB III)"),
                ("50 Hz + MA 5 titik (utk 200 Hz)", 50, "Rata-rata bergerak 5 titik")]
    ex50 = {}
    for lab, fsd, fname in labels50:
        dR, dW, dST, zz = [], [], [], []
        for rid in RECORDS:
            x_hi, r_hi = load_beats(rid)
            if len(r_hi) < 30:
                continue
            t_s = r_hi / FS_HI
            B_ref = pipeline_signals(x_hi, "ref", rng)
            refB = extract_all(B_ref, r_hi, FS, FS)
            rng_s = np.random.default_rng(5000 + RECORDS.index(rid))
            y = pipeline_signals(x_hi, "bersih", rng_s, fs_dev=fsd)
            if fname:
                y = filters[fname][0](y)
            ex = extract_all(y, r_hi, fsd, 200)       # firmware mengira 200 Hz
            okb = [i for i in range(len(r_hi)) if refB[i] and refB[i][1] and ex[i] and ex[i][1]]
            dR += [100 * (ex[i][1][0] - refB[i][1][0]) / refB[i][1][0] for i in okb]
            dW += [ex[i][1][1] - refB[i][1][1] for i in okb]
            dST += [(ex[i][1][2] - refB[i][1][2]) * 1000 for i in okb]
            wsB = window_stats(None, [refB[i][1] if i in okb else None for i in range(len(r_hi))], FS, t_s)
            ws = window_stats(None, [ex[i][1] if i in okb else None for i in range(len(r_hi))], FS, t_s)
            zs = [np.abs(v - wsB[k_]) / Z_SCALE for k_, v in ws.items() if k_ in wsB]
            if zs:
                zz.append(float(np.median(np.max(np.array(zs), axis=1))))
            if rid == "100":
                segs = []
                for r in r_hi[:60]:
                    rr = refine_r(y, int(round(r / (FS_HI // fsd))), 4 if fsd == 50 else 10)
                    if rr is None:
                        continue
                    a_, b_ = int(0.25 * fsd), int(0.40 * fsd)
                    if rr - a_ < 0 or rr + b_ >= len(y):
                        continue
                    segs.append(y[rr - a_: rr + b_ + 1] - np.median(y[rr - a_: rr - int(0.15 * fsd)]))
                ex50[lab] = (fsd, np.mean(segs, axis=0))
        conf[lab] = (np.median(dR), np.median(dW), np.median(dST), np.nanmedian(zz))

    # ───────── ringkasan ─────────
    amp = np.array(rmax)
    print("\n" + "=" * 118)
    print(f"DATA: {len(RECORDS)} rekaman MIT-BIH (MLII), {n_beats_total} beat 'N' bersih | resample 200 Hz | rantai analog AD8232 HP2 0.5 Hz + LP2 40 Hz | ADC 12-bit sigma={ADC_SIGMA_LSB} LSB")
    print(f"Amplitudo R (MIT-BIH, tanpa AD8232): median {np.median(amp):.2f} mV, P90 {np.percentile(amp, 90):.2f} mV | beat > 1.4 mV: {100 * np.mean(amp > 1.4):.1f}%"
          f"  (batas pangkas keluaran gain ~1100 pd tengah-skala = +/-1.5 mV)")
    print("=" * 118)

    def med(v):
        return float(np.nanmedian(v))

    print("\nTABEL 1 -- SINYAL BERSIH: seberapa besar filter digital MENGUBAH morfologi (acuan = sinyal B tanpa filter digital)")
    print(f"{'Filter (di atas rantai AD8232)':58s} {'dR%':>6s} {'dQRS ms':>8s} {'dST uV':>7s} | {'P':>5s} {'QRS':>5s} {'ST-T':>5s} (nRMSE %R) | {'z vs B':>6s} {'z vs A':>6s}")
    rows1 = []
    for n in fnames:
        a = acc_clean[n]
        rows1.append([n, med(a["dR"]), med(a["dW"]), med(a["dST"]), med(a["P"]), med(a["QRS"]), med(a["ST-T"]), med(a["zmax_vsB"]), med(a["zmax_vsA"])])
        r = rows1[-1]
        flag = "  <-- RISIKO" if (r[7] > Z_RISK) else ""
        print(f"{n:58s} {r[1]:6.1f} {r[2]:8.1f} {r[3]:7.1f} | {r[4]:5.1f} {r[5]:5.1f} {r[6]:5.1f}             | {r[7]:6.2f} {r[8]:6.2f}{flag}")
    print(f"  (z = pergeseran fitur terbesar dari 5 fitur morfologi model dlm satuan skala training; > {Z_RISK:.2f} dianggap berisiko)")

    print("\nTABEL 2 -- DENGAN NOISE: nRMSE total vs sinyal bersih (% amplitudo R; makin KECIL makin baik; sel = rata-rata 12 rekaman)")
    hdr = f"{'Filter':58s}" + "".join(f"{scen_label[s][:13]:>15s}" for s in scen) + f"{'rata2':>8s}  {'dST uV (gabungan)':>18s}"
    print(hdr)
    rows2 = []
    for n in fnames:
        vals = [med([acc_noise[s][n]["nrmse"][i] for i in range(len(acc_noise[s][n]["nrmse"]))]) for s in scen]
        dst = med(acc_noise["semua"][n]["dST"])
        rows2.append([n] + vals + [dst])
        base = [med(acc_noise[s][fnames[0]]["nrmse"]) for s in scen]
        cells = "".join(f"{v:5.1f} ({100 * (v - b) / b:+4.0f}%)".rjust(15) for v, b in zip(vals, base))
        print(f"{n:58s}{cells}{np.mean(vals):8.1f}  {dst:18.1f}")
    print("  (dalam kurung: perubahan relatif terhadap 'Tanpa filter digital'; negatif = membaik)")

    print("\nTABEL 3 -- KONFUSI LAJU SAMPEL (alat sebenarnya ~50 Hz, firmware/filter mengira 200 Hz) vs 200 Hz benar; sinyal bersih")
    print(f"{'Kondisi':48s} {'dR%':>7s} {'dQRS ms':>8s} {'dST uV':>8s} {'z (skala training)':>20s}")
    for lab, v in conf.items():
        print(f"{lab:48s} {v[0]:7.1f} {v[1]:8.1f} {v[2]:8.1f} {v[3]:20.2f}")

    # ───────── gambar ─────────
    fig = plt.figure(figsize=(17, 11))
    gs = fig.add_gridspec(2, 3, hspace=0.38, wspace=0.62)
    # (a) respons frekuensi + tunda grup rantai analog & kandidat
    ax = fig.add_subplot(gs[0, 0])
    w_hz = np.logspace(-2, 2, 800)

    def resp(sos, fs):
        w_, h = sg.sosfreqz(sos, worN=w_hz, fs=fs)
        return 20 * np.log10(np.maximum(np.abs(h), 1e-6))
    chain = np.vstack([SOS_HP, SOS_LP])
    ax.semilogx(w_hz, resp(chain, FS_HI), "k", lw=2, label="AD8232 (HP2 0.5 + LP2 40)")
    ax.semilogx(w_hz, resp(np.vstack([chain, sg.butter(2, [0.5, 40], "band", fs=FS_HI, output="sos")]), FS_HI), "r--", label="AD8232 + BP2 kausal 0.5-40")
    ax.semilogx(w_hz, resp(np.vstack([chain, sg.butter(1, 0.05, "hp", fs=FS_HI, output="sos")]), FS_HI), "g:", lw=2, label="AD8232 + HP1 0.05 Hz")
    ax.axvspan(0.67, 40, color="y", alpha=0.12)
    ax.set_ylim(-40, 5); ax.set_xlabel("Hz"); ax.set_ylabel("dB"); ax.set_title("(a) Respons amplitudo", fontsize=10); ax.legend(fontsize=7); ax.grid(alpha=0.3)
    ax = fig.add_subplot(gs[0, 1])
    fgd = np.logspace(-1, 1.5, 600)

    def gd_ms(sos_):
        om = 2 * np.pi * fgd / FS_HI
        _, h = sg.sosfreqz(sos_, worN=om)
        return -np.gradient(np.unwrap(np.angle(h)), om) / FS_HI * 1000.0
    for sos_, st_, lb in [(chain, "k", "AD8232 saja"), (np.vstack([chain, sg.butter(2, [0.5, 40], "band", fs=FS_HI, output="sos")]), "r--", "+ BP2 kausal 0.5-40"),
                           (np.vstack([chain, sg.butter(1, 0.05, "hp", fs=FS_HI, output="sos")]), "g:", "+ HP1 0.05 Hz")]:
        ax.semilogx(fgd, gd_ms(sos_), st_, label=lb, lw=2 if st_ == "k" else 1.5)
    ax.set_ylim(-5, 600); ax.set_xlabel("Hz"); ax.set_ylabel("tunda grup (ms)")
    ax.set_title("(b) Tunda grup tak seragam => distorsi ST/T (HP 0.5 Hz)", fontsize=10); ax.legend(fontsize=7); ax.grid(alpha=0.3)
    # (c) beat contoh
    ax = fig.add_subplot(gs[0, 2])
    tt = (np.arange(len(examples["A (training / MIT-BIH)"])) - int(0.25 * FS)) / FS * 1000
    sty = {"A (training / MIT-BIH)": ("0.55", 3, "-"), "B (rantai AD8232)": ("k", 2, "-")}
    cols = plt.cm.tab10(np.arange(10))
    for j, (k_, v) in enumerate(examples.items()):
        c, lw, ls = sty.get(k_, (cols[j % 10], 1.2, "--"))
        ax.plot(tt, v, color=c, lw=lw, ls=ls, label=k_.replace("BP Butterworth ", "BP ").replace("(skrip training)", ""))
    ax.set_xlabel("ms dari puncak R"); ax.set_ylabel("mV"); ax.set_title("(c) Rata-rata beat normal (MIT-100): P - QRS - T", fontsize=10)
    ax.legend(fontsize=6, loc="lower right"); ax.grid(alpha=0.3)
    # (d) nRMSE segmen bersih
    ax = fig.add_subplot(gs[1, 0])
    show = [r for r in rows1 if r[0] != fnames[0]]
    y = np.arange(len(show))
    ax.barh(y - 0.25, [r[4] for r in show], 0.25, label="P")
    ax.barh(y, [r[5] for r in show], 0.25, label="QRS")
    ax.barh(y + 0.25, [r[6] for r in show], 0.25, label="ST-T")
    ax.set_yticks(y); ax.set_yticklabels([r[0][:34] for r in show], fontsize=6); ax.invert_yaxis()
    ax.set_xlabel("nRMSE (% amplitudo R) vs B"); ax.set_title("(d) Kerusakan morfologi per segmen (sinyal bersih)", fontsize=10); ax.legend(fontsize=7, loc="lower right"); ax.grid(alpha=0.3, axis="x")
    # (e) noise gabungan
    ax = fig.add_subplot(gs[1, 1])
    vals_all = [np.mean(r[1:7]) for r in rows2]
    cl = ["tab:red" if v > vals_all[0] * 1.05 else ("tab:green" if v < vals_all[0] * 0.95 else "0.6") for v in vals_all]
    ax.barh(np.arange(len(rows2)), vals_all, color=cl)
    ax.set_yticks(np.arange(len(rows2))); ax.set_yticklabels([r[0][:34] for r in rows2], fontsize=6); ax.invert_yaxis()
    ax.axvline(vals_all[0], color="k", ls="--", lw=1)
    ax.set_xlabel("nRMSE rata-rata 6 skenario (% R) - kecil = baik"); ax.set_title("(e) Noise: hijau = lebih baik, merah = lebih buruk, abu = setara", fontsize=10); ax.grid(alpha=0.3, axis="x")
    # (f) konfusi laju sampel
    ax = fig.add_subplot(gs[1, 2])
    for lab, (fsd, seg) in ex50.items():
        t_ = (np.arange(len(seg)) - int(0.25 * fsd)) / fsd * 1000
        if lab.startswith("200") or lab.startswith("50 Hz, tanpa"):
            ax.plot(t_, seg, marker="o" if fsd == 50 else None, ms=3, lw=1.6, label=lab)
    ax.set_xlabel("ms dari puncak R"); ax.set_ylabel("mV"); ax.set_title("(f) Beat yang sama pada 200 Hz vs 50 Hz (QRS hanya 1-2 sampel)", fontsize=10)
    ax.legend(fontsize=7); ax.grid(alpha=0.3)
    fig.suptitle("Kajian filter ECG wearable AD8232 - morfologi PQRST (MIT-BIH, 200 Hz, rantai AD8232 + ADC 12-bit)", fontsize=12)
    fig.savefig(os.path.join(HERE, "kajian_filter_ecg.png"), dpi=130, bbox_inches="tight")
    print("\nFigur: kajian_filter_ecg.png | tabel: hasil_kajian_filter_ecg.csv (keduanya ditimpa tiap run)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
