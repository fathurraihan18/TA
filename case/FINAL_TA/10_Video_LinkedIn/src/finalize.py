# bring each chapter to about -17 LUFS integrated with a soft limiter at -1.5 dBFS
import sys, subprocess, re, wave, numpy as np
def read(p):
    w = wave.open(p); a = np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, 2).T / 32768.0; return a
def write(a, p):
    with wave.open(p, 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100); w.writeframes((np.clip(a, -1, 1).T * 32767).astype('<i2').tobytes())
def meas(p):
    o = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', p, '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr
    I = float(re.findall(r'I:\s+(-?[\d.]+) LUFS', o)[-1]); P = float(re.findall(r'Peak:\s+(-?[\d.]+) dBFS', o)[-1]); L = float(re.findall(r'LRA:\s+([\d.]+) LU', o)[-1]); return I, P, L
for ch in sys.argv[1:]:
    raw = read(f'audio_{ch}_raw.wav'); lim = 10 ** (-1.6 / 20); g = 1.0
    for it in range(8):
        y = lim * np.tanh(raw * g / lim); write(y, f'audio_{ch}.wav'); I, P, L = meas(f'audio_{ch}.wav')
        if abs(I + 17) < 0.25: break
        g *= 10 ** ((-17 - I) / 20)
    print(ch, 'gain', round(g, 2), 'I', I, 'peak', P, 'LRA', L)
