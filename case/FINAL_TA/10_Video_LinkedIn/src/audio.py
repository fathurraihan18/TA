# Foley-style sound design driven by the same event lists as the picture. usage: python3 audio.py ch1 [out.wav]
import json, sys, wave, numpy as np
SR = 44100; DUR = 16.0; N = int(SR * DUR)
rng = np.random.default_rng(7)

def band_noise(n, lo, hi):
    x = rng.standard_normal(n); X = np.fft.rfft(x); f = np.fft.rfftfreq(n, 1 / SR)
    m = np.clip((f - lo) / (lo * 0.25 + 1), 0, 1) * np.clip((hi - f) / (hi * 0.25 + 1), 0, 1)
    y = np.fft.irfft(X * m, n); return y / (np.max(np.abs(y)) + 1e-9)

def expenv(n, atk, dec):
    t = np.arange(n) / SR; a = np.clip(t / max(atk, 1e-4), 0, 1); return a * np.exp(-t / dec)

def tone(f, dur, atk=0.003, dec=0.05, harm=(1, 0.0, 0.0)):
    n = int(dur * SR); t = np.arange(n) / SR; y = 0
    for i, h in enumerate(harm):
        if h: y = y + h * np.sin(2 * np.pi * f * (i + 1) * t)
    return y * expenv(n, atk, dec)

def whoosh(dur, lo, hi, shape='up', peak=0.5):
    n = int(dur * SR); x = band_noise(n, lo, hi); t = np.linspace(0, 1, n)
    e = {'up': np.sin(np.pi * t ** 1.6) ** 2, 'down': np.sin(np.pi * t ** 0.6) ** 2, 'mid': np.sin(np.pi * t) ** 2}[shape]
    return x * e * peak

def thump(f0=75, dur=0.16, dec=0.045):
    n = int(dur * SR); t = np.arange(n) / SR
    ph = 2 * np.pi * (f0 * t + 0.5 * (-f0 * 0.5 / dur) * t * t); return np.sin(ph) * expenv(n, 0.002, dec)

def click(amp=1.0):
    n = int(0.012 * SR); x = band_noise(n, 1500, 9000); return x * np.exp(-np.arange(n) / SR / 0.0018) * amp

def put(buf, t0, sig, gain=1.0, pan=0.0):
    i = int(t0 * SR)
    if i < 0 or i >= N: return
    s = sig[: N - i] * gain; l = np.sqrt(0.5 * (1 - pan)); r = np.sqrt(0.5 * (1 + pan))
    buf[0, i:i + len(s)] += s * l; buf[1, i:i + len(s)] += s * r

def reverb(buf, wet=0.12, rt=0.28):
    n = int(rt * 3 * SR); t = np.arange(n) / SR
    for ch in range(2):
        ir = rng.standard_normal(n) * np.exp(-t / (rt / 3)); ir[: int(0.004 * SR)] = 0; ir /= np.sqrt(np.sum(ir ** 2))
        L = len(buf[ch]) + n; w = np.fft.irfft(np.fft.rfft(buf[ch], L) * np.fft.rfft(ir, L), L)[: len(buf[ch])]
        buf[ch] = buf[ch] + wet * w

def build(ch):
    ev = json.load(open(f'events_{ch}.json')); buf = np.zeros((2, N))
    put(buf, 0.04, whoosh(0.55, 1200, 5000, 'up', 0.35), 0.55, -0.1)
    put(buf, 15.25, whoosh(0.65, 1000, 4500, 'down', 0.35), 0.5, 0.1)
    if ch == 'ch1':
        for e in ev:
            t = e['t']; pan = -0.15 + 0.07 * e['k']
            put(buf, t, thump(95, 0.12, 0.03), 0.30, pan); put(buf, t, click(), 0.8, pan)
            put(buf, t + 0.004, tone(1500, 0.16, 0.002, 0.05, (1, 0.35, 0.15)), 0.95, pan)
            put(buf, t + 0.30, tone(780, 0.2, 0.01, 0.06), 0.14, pan)     # soft T wave tick
    elif ch == 'ch2':
        for e in ev:
            t = e['t']; f = 1046 * 2 ** ((e['spo2'] - 100) / 12)       # pitch falls one semitone per % SpO2 (oximeter style)
            put(buf, t - 0.12, whoosh(0.42, 500, 3200, 'mid', 0.5), 0.45, 0.0)  # blood surge
            put(buf, t + 0.02, tone(f, 0.16, 0.004, 0.06, (1, 0.35, 0.15)), 0.95, 0.05)
            put(buf, t + 0.02, click(), 0.3, 0.05)
    else:
        for e in ev:
            t = e['t']; ty = e['type']
            if ty == 'window': put(buf, t, click(), 0.8); put(buf, t, thump(130, 0.1, 0.02), 0.2)
            elif ty == 'sweep': put(buf, t, whoosh(0.34, 1200, 5200, 'up', 0.5), 0.55, -0.2)
            elif ty == 'prob': put(buf, t, tone(520 + 900 * e['p'], 0.14, 0.003, 0.05, (1, 0.2, 0.05)), 0.6, 0.2)
            elif ty == 'vote':
                put(buf, t, click(), 0.5)
                if e.get('flip'):
                    put(buf, t + 0.02, tone(660, 0.3, 0.004, 0.12, (1, 0.2, 0.0)), 0.9); put(buf, t + 0.2, tone(494, 0.5, 0.004, 0.22, (1, 0.2, 0.0)), 0.9)
            elif ty == 'rpeak5': put(buf, t, click(), 0.10 if not e['pvc'] else 0.2); put(buf, t, thump(95, 0.08, 0.02), 0.04 if not e['pvc'] else 0.1)
    reverb(buf, 0.10, 0.26)
    return buf

def write(buf, path):
    y = np.clip(buf, -1, 1); a = (y.T * 32767).astype('<i2')
    with wave.open(path, 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(a.tobytes())

if __name__ == '__main__':
    ch = sys.argv[1]; out = sys.argv[2] if len(sys.argv) > 2 else f'audio_{ch}_raw.wav'
    buf = build(ch); g = float(sys.argv[3]) if len(sys.argv) > 3 else 0.1
    buf *= g; buf = np.tanh(buf * 1.0) if False else buf; write(buf, out); print(ch, 'peak', float(np.max(np.abs(buf))))
