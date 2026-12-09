import csv
from pathlib import Path
from statistics import mean, median, stdev

INPUT = Path(__file__).with_name("kalibrasi_ppg.csv")
SPO2_OFFSET_CURRENT = -2  # firmware setting used when readings were recorded


def parse_pair(value):
    spo2, bpm = value.strip().split("/", maxsplit=1)
    return int(spo2), float(bpm)


rows = []
with INPUT.open(encoding="utf-8-sig", newline="") as f:
    reader = csv.reader(f, delimiter=";")
    next(reader, None)  # title row
    next(reader, None)  # column header
    subject = ""
    for line_no, row in enumerate(reader, start=3):
        if not row or len(row) < 5 or not any(cell.strip() for cell in row):
            continue
        if row[0].strip():
            subject = row[0].strip()
        ref_spo2, ref_bpm = parse_pair(row[2])
        dev_spo2, dev_bpm = parse_pair(row[3])
        rows.append({"subject": subject, "measurement": int(row[1]),
                     "ref_spo2": ref_spo2, "dev_spo2": dev_spo2,
                     "ref_bpm": ref_bpm, "dev_bpm": dev_bpm,
                     "note": row[4].strip()})


def summarize(metric, ref_key, dev_key):
    errors = [r[dev_key] - r[ref_key] for r in rows]
    abs_errors = [abs(e) for e in errors]
    print(f"\n{metric}: n={len(rows)}, bias={mean(errors):+.2f}, MAE={mean(abs_errors):.2f}, "
          f"median absolute error={median(abs_errors):.2f}, max absolute error={max(abs_errors):.2f}")
    print("Subjek | n | Bias | MAE")
    for subj in dict.fromkeys(r["subject"] for r in rows):
        group = [r for r in rows if r["subject"] == subj]
        err = [r[dev_key] - r[ref_key] for r in group]
        print(f"{subj} | {len(group)} | {mean(err):+.2f} | {mean(abs(x) for x in err):.2f}")

summarize("BPM", "ref_bpm", "dev_bpm")
summarize("SpO2 (percentage points)", "ref_spo2", "dev_spo2")
print("\nSpO2 integer correction candidates, assuming current firmware offset was active:")
for delta in range(-3, 4):
    mae = mean(abs((r["dev_spo2"] + delta) - r["ref_spo2"]) for r in rows)
    print(f"additional offset {delta:+d}: MAE={mae:.2f} pp")
print(f"\nCurrent firmware offset: {SPO2_OFFSET_CURRENT}. This CSV's closest integer adjustment is 0; do not change offset from this selected sample alone.")
print("Caution: readings selected for stability/proximity to reference are tuning data, not independent validation data.")
