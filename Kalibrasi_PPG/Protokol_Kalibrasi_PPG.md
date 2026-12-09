# PROTOKOL PENGUJIAN KALIBRASI SENSOR PPG (MAX30102)

**Dokumen Rujukan Metodologi Tugas Akhir (BAB III.7.3.B & Tabel 3.12)**  
**Standar Acuan:** ISO 80601-2-61:2017 (*Medical Electrical Equipment — Pulse Oximeters*)  
**Batas Toleransi Lulus:** Mean Absolute Error (MAE) $\le \pm 5\text{ BPM}$

---

## 1. Latar Belakang dan Tujuan
Pengujian kalibrasi sensor PPG (MAX30102) bertujuan untuk mengevaluasi akurasi pengukuran laju denyut jantung (*Heart Rate* / BPM) yang diturunkan dari sinyal fotopletismografi pada perangkat prototipe ARMOR. Karena laboratorium tidak memiliki simulator fisik sinyal optik PPG (seperti simulator ECG), kalibrasi dilakukan melalui **metode komparatif simultan** (*in-vivo simultaneous comparative method*) dengan membandingkan luaran prototipe terhadap instrumen medis terstandar (*Pulse Oximeter Finger-Clip*).

## 2. Peralatan Pengujian
1. **Perangkat Prototipe:** Sistem ARMOR (ESP32 + Sensor MAX30102 I2C).
2. **Alat Referensi:** *Pulse Oximeter Finger-Clip* Medis (terkalibrasi).
3. **Perangkat Lunak Akuisisi:** `logger_pengujian_subjek.py` pada antarmuka GUI (mode COM/WiFi).
4. **Formulir & Data:** `kalibrasi_ppg_input.csv` dan informed consent subjek.

---

## 3. Prosedur Pengambilan Data
Sesuai rancangan pada Bab III Subbab 3.7.3.B:
1. **Kriteria Subjek:** Minimal **5 subjek manusia sehat** (S01 s.d. S05).
2. **Kondisi Uji:** Subjek beristirahat dalam posisi duduk tenang minimal 5–10 menit sebelum pengukuran agar laju detak jantung stabil (kondisi *baseline* istirahat).
3. **Pemasangan Sensor:**
   - Sensor MAX30102 prototipe dipasang pada salah satu jari tangan (misal telunjuk tangan kiri).
   - Sensor *Pulse Oximeter* referensi dipasang pada jari tangan yang berdekatan atau jari tangan kontra-lateral pada posisi yang sejajar secara simultan.
4. **Jumlah Pengukuran:** 5 kali pengukuran berturut-turut untuk setiap subjek (interval jeda antarpengukuran ~15–30 detik). Total data terkumpul adalah minimal **25 pasang data**.
5. **Pencatatan:**
   - Nilai BPM dan SpO2 terbaca pada alat referensi dicatat pada kolom `ref_hr_pulseox` di GUI Logger atau langsung pada tabel input.
   - Nilai BPM yang dihitung oleh algoritma deteksi puncak PPG pada ARMOR dicatat sebagai `bpm_prototipe`.

---

## 4. Struktur File CSV Input (`kalibrasi_ppg_input.csv`)
File CSV dirancang secara efisien dan modular dengan struktur kolom:

| Kolom | Tipe Data | Deskripsi |
|-------|-----------|-----------|
| `subjek` | Teks | Kode subjek (`S01`, `S02`, ..., `S05`) |
| `pengukuran_ke` | Integer | Indeks pengambilan data ke- (1 s.d. 5) |
| `bpm_referensi` | Float/Int | Nilai Heart Rate dari Pulse Oximeter referensi |
| `bpm_prototipe` | Float | Nilai Heart Rate yang dibaca sensor MAX30102 ARMOR |
| `spo2_referensi` | Float/Int | Nilai saturasi oksigen referensi (%) |
| `spo2_prototipe` | Float/Int | Nilai saturasi oksigen prototipe ARMOR (%) |
| `kondisi` | Teks | Kondisi pengujian (`istirahat`) |
| `sumber_logger_catatan`| Teks | Timestamp / nomor window / catatan sesi logger |

---

## 5. Cara Menjalankan Evaluasi & Kalkulasi Otomatis
Jalankan skrip Python dari direktori `Kalibrasi_PPG`:

```bash
cd "D:\ITERA 2026\TA\Kalibrasi_PPG"
python proses_kalibrasi_ppg.py
```

Skrip secara otomatis akan:
1. Menghitung galat selisih mutlak: $|\text{BPM}_{\text{Prototipe}} - \text{BPM}_{\text{Referensi}}|$.
2. Menghitung Mean Absolute Error (MAE) per subjek dan MAE keseluruhan 25 data.
3. Memvalidasi kriteria kelulusan terhadap ambang batas ISO 80601-2-61:2017 ($\le \pm 5\text{ BPM}$).
4. Menyimpan file rekapitulasi:
   - `hasil/rekap_kalibrasi_ppg_terhitung.csv` (CSV hasil lengkap terhitung)
   - `hasil/tabel_3_12_hasil_kalibrasi_ppg.md` (Tabel Markdown siap disalin ke Bab III / Bab IV)
   - `hasil/grafik_kalibrasi_ppg.png` (Visualisasi Bland-Altman & Scatter Plot Korelasi)

---

## 6. Format Luaran untuk Tabel 3.12 Skripsi

Format ringkas per subjek:
```markdown
| Subjek | Pengukuran ke- | Rentang Ref. (BPM) | Rentang Proto. (BPM) | Rerata Selisih |BPM| | Status |
|:------:|:-------------:|:------------------:|:--------------------:|:-------------------:|:------:|
| S01 | 1 s.d. 5 | 90.0 - 95.0 | 87.5 - 94.0 | 3.30 | LULUS |
| S02 | 1 s.d. 5 | 86.0 - 89.0 | 85.0 - 89.1 | 1.80 | LULUS |
| S03 | 1 s.d. 5 | 77.0 - 84.0 | 75.2 - 85.8 | 1.46 | LULUS |
| S04 | 1 s.d. 5 | 70.0 - 73.0 | 68.9 - 74.4 | 2.82 | LULUS |
| S05 | 1 s.d. 5 | 81.0 - 87.0 | 83.5 - 87.0 | 2.78 | LULUS |
| **Rata-rata (MAE)** | **Total 25 Pengukuran** | **—** | **—** | **2.43** | **LULUS (Target ≤ ±5 BPM)** |
```
