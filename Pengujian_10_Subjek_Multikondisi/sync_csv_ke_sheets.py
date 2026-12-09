#!/usr/bin/env python3
"""
sync_csv_ke_sheets.py
---------------------
Rekonsiliasi CSV lokal (sumber data resmi) vs Google Sheet (cadangan).
Jalankan di AKHIR SESI -- hitungan "gagal/lambat" di GUI tidak bisa dipercaya
sepenuhnya (balasan Apps Script sering lambat padahal baris sudah masuk), jadi
satu-satunya cara memastikan adalah membandingkan isi Sheet dgn CSV.

    python sync_csv_ke_sheets.py          # lapor saja (aman, tidak menulis apa pun)
    python sync_csv_ke_sheets.py --push   # kirim baris CSV yg BELUM ada di Sheet

Baris dicocokkan lewat (subject_id, kondisi, timestamp_unix_ms, t_rel_s), jadi
menjalankannya berulang tidak membuat baris dobel. Butuh Sheet bisa dibaca
lewat tautan (link sharing); URL Apps Script dibaca dari logger_config.json.
"""
import argparse
import csv
import io
import json
import os
import sys
import time

import requests

SHEET_ID = "1yVZxvgUHzpqgG0aAuayO7S905BhZFpDQnHd6NxwIOy0"
HERE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, "data_mentah", "armor_data_gabungan.csv")
CONFIG_PATH = os.path.join(HERE, "logger_config.json")
DEFAULT_URL = ""   # isi apps_script_url di logger_config.json


def key(r):
    return (r["subject_id"].strip(), r["kondisi"].strip(),
            round(float(r["timestamp_unix_ms"])), round(float(r["t_rel_s"]), 2))


def read_csv_rows(text):
    return [r for r in csv.DictReader(io.StringIO(text)) if r.get("subject_id")]


def fetch_sheet_rows():
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid=0"
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    return read_csv_rows(r.content.decode("utf-8-sig"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--push", action="store_true", help="kirim baris yg belum ada di Sheet")
    args = ap.parse_args()

    with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
        local = read_csv_rows(f.read())
    sheet_keys = {key(r) for r in fetch_sheet_rows()}
    missing = [r for r in local if key(r) not in sheet_keys]

    print(f"CSV lokal: {len(local)} baris | Sheet: {len(sheet_keys)} baris unik")
    print(f"Ada di CSV tapi BELUM di Sheet: {len(missing)} baris")
    for r in missing[:15]:
        print(f"   {r['subject_id']}/{r['kondisi']}  ts={r['timestamp_unix_ms']}  t_rel={r['t_rel_s']}")
    if len(missing) > 15:
        print(f"   ... dan {len(missing) - 15} lainnya")
    if not missing or not args.push:
        if missing:
            print("\n(Lapor saja. Tambahkan --push untuk mengirim baris di atas ke Sheet.)")
        return 0

    url = DEFAULT_URL
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            url = json.load(f).get("apps_script_url") or DEFAULT_URL
    except Exception:
        pass
    print(f"\nMengirim {len(missing)} baris ke Apps Script ...")
    for i, r in enumerate(missing, 1):
        try:
            requests.post(url, json=r, timeout=(6, 40))
            state = "terkirim"
        except requests.exceptions.ReadTimeout:
            state = "balasan lambat (diverifikasi di bawah)"   # JANGAN kirim ulang
        except Exception as e:
            state = f"GAGAL: {e}"
        print(f"  [{i}/{len(missing)}] {r['subject_id']}/{r['kondisi']} t={r['t_rel_s']}: {state}")

    time.sleep(3)
    sheet_keys = {key(r) for r in fetch_sheet_rows()}
    still = [r for r in local if key(r) not in sheet_keys]
    print(f"\nVerifikasi ulang: masih belum ada di Sheet = {len(still)} baris")
    return 0 if not still else 1


if __name__ == "__main__":
    sys.exit(main())
