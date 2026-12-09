"""OCR SpO2 alat & referensi dari panel kanan tangkapan layar (PNG) -> CSV (OCR per baris, cepat)."""
import glob, os, re, csv
import cv2
from rapidocr_onnxruntime import RapidOCR

ROOT = r"d:\ITERA 2026\TA\Pengujian_10_Subjek_Multikondisi\data_mentah\sinyal"
OUT = r"d:\ITERA 2026\TA\Pengujian_10_Subjek_Multikondisi\data_mentah\spo2_ocr_dari_png.csv"
ocr = RapidOCR()


def read(img, a, b):
    for da in (0, -3, 3):
        c = cv2.resize(img[a + da:b + da, 1025:1300], None, fx=2, fy=2)
        r, _ = ocr(c, use_det=False, use_cls=False, use_rec=True)
        if r:
            return r[0][1]
    return ""


def num(rx, s):
    m = re.search(rx, s)
    return m.group(1) if m else ""


files = sorted(glob.glob(ROOT + r"\*\*\*.png"))
with open(OUT, "w", newline="", encoding="utf8") as fh:
    w = csv.writer(fh)
    w.writerow(["file", "subjek", "kondisi", "t_s", "hr_ppg_alat", "spo2_alat", "hr_ref", "spo2_ref", "teks_spo2", "teks_ref"])
    for i, f in enumerate(files):
        name = os.path.basename(f)
        img = cv2.imread(f)
        tp, ts, tr = read(img, 233, 257), read(img, 257, 281), read(img, 486, 509)
        parts = f.split(os.sep)
        mt = re.search(r"_t(\d+)", name)
        w.writerow([name, parts[-3], parts[-2], int(mt.group(1)) if mt else "",
                    num(r"HR PPG\s*([\d.]+)", tp), num(r"Sp[O0o]2\s*(\d+)", ts),
                    num(r"HR\s*(\d+)", tr), num(r"Sp[O0o]2\s*(\d+)", tr), ts, tr])
        if i % 50 == 0:
            fh.flush(); print(i, len(files), name, ts, "|", tr, flush=True)
print("SELESAI")
