# Rencana Pengujian 10 Subjek Manusia (Multi-Kondisi, ECG+PPG Tergabung)
**Tugas Akhir — Muhammad Fathur Raihan (122430139) — Teknik Biomedis ITERA**
**Status: DRAF RENCANA — perlu dikonfirmasi ke pembimbing/penguji sebelum eksekusi (lihat Bagian 8)**

---

## 0. Keputusan yang sudah diambil (hasil diskusi hari ini)

1. **PPG digabung ke pengujian 10 subjek multi-kondisi** (bukan protokol kalibrasi terpisah spt draf awal) — satu sesi per subjek merekam ECG+PPG sekaligus di tiap kondisi, PPG dibandingkan ke pulse oximeter referensi pada kondisi yang sama.
2. **Pipeline penyimpanan data dirancang baru** (firmware WiFi→CSV lama tidak ditemukan di folder `D:\ITERA 2026\TA`; kemungkinan ada di sketchbook Arduino lain yang belum terhubung ke sesi ini — bisa dicari lagi kapan saja kalau ternyata dibutuhkan).

## ⚠️ 1. Prasyarat KRITIS yang belum terpenuhi — baca dulu sebelum apa pun

Firmware ECG+PPG yang sudah diuji hardware sejauh ini (`MITBIH_HW_Replay_Test/`) memakai **interval P-P PPG hasil SIMULASI** dari Python (`simulate_ppg_peak_samples`, model PTT+jitter), disuntik lewat `onPPGBeat()` — **BUKAN deteksi puncak sistolik PPG asli dari sensor MAX30102**. Ini disebutkan eksplisit di komentar `ArrhythmiaDetector.h`:

> *"Firmware Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102 (sensor PPG SUNGGUHAN) perlu pembaruan TERPISAH (deteksi puncak sistolik PPG real dari MAX30102, bukan simulasi) — BELUM dikerjakan di update ini."*

**Artinya: sebelum 10 subjek manusia bisa direkam, firmware deteksi puncak PPG real-time dari sinyal MAX30102 sungguhan HARUS ditulis dan diverifikasi dulu** (mis. algoritma deteksi puncak berbasis turunan/threshold adaptif pada gelombang PPG, analog dengan deteksi R-peak ECG yang sudah ada). Tanpa ini, pengujian 10 subjek tidak bisa jalan — bukan soal pipeline data, tapi soal firmware akuisisi PPG itu sendiri. Saya bisa bantu mengerjakan ini begitu Bapak/Ibu konfirmasi kapan mau mulai — beri tahu saja.

---

## 2. Tujuan Pengujian

Membuktikan **bagaimana hardware (ESP32 + AD8232 + MAX30102) mengklasifikasikan aritmia dan mengukur PPG pada manusia sungguhan**, di beberapa kondisi fisiologis berbeda (istirahat, tenang, setelah aktivitas fisik), sebagaimana diminta penguji — melengkapi uji offline (MIT-BIH replay) yang sudah selesai.

**Catatan metodologis penting (perlu didiskusikan ke pembimbing):** karena subjek adalah **sukarelawan sehat** (bukan pasien aritmia terdiagnosis), ground-truth aritmia untuk hampir semua window kemungkinan besar akan **NORMAL** di semua kondisi. Ini artinya fokus pengujian pada subjek manusia **bergeser dari sensitivitas (mendeteksi aritmia asli) ke spesifisitas/false-positive rate** — yaitu, apakah hardware **tidak salah** mengklasifikasikan variasi HR fisiologis normal (terutama setelah lari — HR tinggi, kemungkinan artefak gerak) sebagai aritmia. Ini pengujian yang berbeda tujuannya dari uji MIT-BIH (yang menguji akurasi klasifikasi pada rekaman beranotasi ground-truth aritmia asli), dan sebaiknya dijelaskan sebagai demikian di laporan — bukan sebagai "uji akurasi klasifikasi aritmia" biasa.

---

## 3. Populasi, Sampel, & Kriteria

- **Jumlah subjek:** 10 (mengikuti perhitungan ukuran sampel di draf TA Bab 3: n = Z²·p·(1-p)/E², Z=1.96, p=0.90, E=0.18 → n≈10.67 → dibulatkan 10).
- **Teknik sampling:** purposive/criterion sampling (sesuai draf).
- **Kriteria inklusi/eksklusi:** gunakan yang sudah ada di draf TA Bab 3 (belum disalin ulang di sini — mohon cross-check `FIX_Draf TA (LAST).docx` supaya konsisten dgn yang sudah ditinjau penguji). Poin tambahan yang perlu dipastikan masuk kriteria mengingat ada kondisi "setelah lari":
  - Subjek dalam kondisi sehat, tidak ada riwayat penyakit jantung/gangguan irama jantung, tidak ada kontraindikasi aktivitas fisik ringan (lari di tempat/naik-turun tangga).
  - Tidak dalam kondisi kelelahan berat/sakit pada hari pengujian.

---

## 4. Desain Kondisi

| Kondisi | Definisi operasional (usulan) | Durasi persiapan | Durasi rekam |
|---|---|---|---|
| **A — Istirahat** | Duduk tenang di kursi, tidak beraktivitas, 5 menit sebelum rekam | 5 menit duduk | 2 menit |
| **B — Tenang** | Berbaring terlentang (supine), relaksasi (mis. napas teratur, mata tertutup), 10 menit sebelum rekam | 10 menit berbaring | 2 menit |
| **C — Setelah aktivitas (lari)** | Lari di tempat / naik-turun tangga 3–5 menit sampai HR meningkat signifikan, rekam SEGERA (≤1 menit setelah berhenti) | 3–5 menit aktivitas | 2 menit |

**Catatan yang perlu dikonfirmasi ke pembimbing:** "istirahat" dan "tenang" berpotensi tumpang tindih secara konsep — usulan di atas membedakannya lewat **posisi tubuh** (duduk vs berbaring), yang secara fisiologis memang menghasilkan HRV berbeda (baring biasanya HRV lebih tinggi/vagal tone lebih dominan). Kalau penguji memaksudkan sesuatu yang lain (mis. "tenang" = setelah sesi relaksasi terpandu/napas dalam, bukan soal posisi), mohon dikoreksi.

**Urutan kondisi TIDAK dirandomisasi** (selalu A→B→C) — karena efek kondisi C (habis lari) butuh waktu pemulihan, tidak bisa "dibalik" ke posisi tengah tanpa washout period yang lama (tidak praktis utk sesi 1x per subjek). Ini keterbatasan desain yang wajar disebutkan di laporan (efek urutan/carry-over tidak bisa sepenuhnya dikontrol).

---

## 5. Prosedur Perekaman

Per subjek, per kondisi:
1. Pasang elektrode ECG (AD8232, 3-lead) + sensor PPG (MAX30102, jari) + **pulse oximeter referensi komersial** (jari tangan yang lain) secara bersamaan.
2. Tunggu masa settle sesuai tabel Bagian 4.
3. Rekam 2 menit: hardware menyimpan features+verdict tiap window (10s, step 5s → tumpang tindih 50%, sama seperti uji MIT-BIH), sekaligus operator mencatat pembacaan HR & SpO2 dari pulse oximeter referensi **setiap 15 detik** (manual, ditulis di lembar observasi atau diketik langsung — lihat skema CSV Bagian 6).
4. Lepas sensor sebentar antar kondisi bila perlu ganti posisi (B→C), pasang ulang sebelum kondisi berikutnya.

**Estimasi waktu per subjek:** briefing + informed consent (~5 menit) + pemasangan sensor (~5 menit) + kondisi A (~7 menit) + kondisi B (~12 menit) + kondisi C (~7 menit) + pelepasan sensor & debrief (~3 menit) ≈ **35–40 menit/subjek**, total ≈ 6–7 jam untuk 10 subjek (bisa dipecah beberapa hari).

---

## 6. Arsitektur Penyimpanan Data (dirancang baru)

Karena firmware WiFi→CSV lama tidak ditemukan, berikut rancangan baru — dioptimalkan utk **portabilitas** (pengujian kemungkinan tidak selalu di lab dgn WiFi tetap) dan **keamanan data** (data subjek manusia tidak boleh hilang, tidak seperti replay MIT-BIH yang bisa diulang kapan saja):

### Rekomendasi: SD card sebagai penyimpanan UTAMA + WiFi sebagai live-monitoring (opsional)

- **Alasan:** kalau hanya mengandalkan WiFi→CSV (streaming ke laptop), risiko kehilangan data riil kalau koneksi putus di tengah rekaman — padahal data subjek manusia tidak bisa direkam ulang semudah replay MIT-BIH. Modul SD card murah, sudah umum dipakai bareng ESP32, dan tidak bergantung jaringan.
- ESP32 menulis setiap window (tiap `STEP_MS`=5000ms, sama seperti evaluasi realtime yang sudah ada) sebagai satu baris CSV ke file di SD card, **dan** (kalau WiFi tersedia & terhubung ke hotspot HP/laptop) sekaligus mengirim baris yang sama lewat koneksi TCP sederhana ke skrip Python di laptop untuk **dipantau real-time** oleh operator (opsional, untuk kenyamanan operator melihat live tanpa buka Serial Monitor) — tapi SD card adalah sumber data resmi/definitif.
- Kalau Bapak/Ibu tetap ingin WiFi→CSV sebagai satu-satunya jalur (sesuai permintaan awal, tanpa SD card), saya bisa buat itu juga — beri tahu preferensinya (lihat Bagian 8).

### Skema CSV (satu baris = satu window hasil inferensi)

| Kolom | Tipe | Keterangan |
|---|---|---|
| `subject_id` | string | kode anonim, mis. `S01`–`S10` (BUKAN nama asli — lihat Bagian 7) |
| `kondisi` | string | `istirahat` / `tenang` / `lari` |
| `timestamp_unix_ms` | int | waktu ESP32 (millis() sejak boot; dicatat offset ke waktu nyata di log operator) |
| `t_rel_s` | float | detik relatif sejak mulai rekam kondisi ini |
| `verdict` | int (0/1) | 0=NORMAL, 1=ARITMIA (smoothed majority-vote-11) |
| `prob` | float | probabilitas mentah model |
| `beat_count_window` | int | jumlah beat dalam window 10s |
| `bpm_ecg` | float | BPM dari RR interval ECG |
| `bpm_ppg` | float | BPM dari interval P-P PPG (fitur `bpm_ppg`) |
| `rmssd_ppg` | float | fitur `rmssd_ppg` |
| `cv_rr`, `r_amp_mean`, `qrs_width_mean`, `qrs_width_std`, `st_level_mean`, `st_level_std` | float | 6 fitur ECG lain yang dipakai model 8-fitur |
| `ref_hr_pulseox` | float | dicatat manual tiap 15 detik oleh operator, interpolasi/isi kosong (NaN) di baris lain |
| `ref_spo2_pulseox` | float | idem |
| `catatan_operator` | string | mis. "gerakan tangan", "elektrode lepas sebentar", dll — penting utk audit outlier |

File terpisah per subjek: `S01_hasil.csv`, `S02_hasil.csv`, dst., disimpan di SD card lalu disalin ke folder `D:\ITERA 2026\TA\Pengujian_10_Subjek_Multikondisi\data_mentah\` setelah setiap sesi.

---

## 7. Informed Consent & Etika Penelitian

- **Draf formulir informed consent** dibuat terpisah: lihat file `Formulir_Informed_Consent_Draft.md` (disimpan di folder yang sama) — mohon ditinjau & disesuaikan sebelum dipakai.
- **Anonimisasi:** subjek diberi kode (S01–S10), nama asli HANYA ada di lembar consent fisik/terpisah yang disimpan aman oleh peneliti, TIDAK ikut masuk ke file CSV data.
- **Pertanyaan yang perlu dikonfirmasi ke pembimbing/institusi (saya tidak bisa memastikan ini sendiri):** apakah penelitian ini butuh **persetujuan komite etik penelitian** (mis. dari fakultas/ITERA atau RS mitra) sebelum boleh merekrut subjek manusia — banyak institusi mewajibkan ini walau risikonya minimal. Mohon dicek ke pembimbing sebelum mulai merekrut.

---

## 8. Hal yang Perlu Dikonfirmasi Sebelum Eksekusi

1. **[KRITIS]** Kapan mulai mengerjakan firmware deteksi puncak PPG real-time dari MAX30102 (prasyarat mutlak, lihat Bagian 1)?
2. Definisi operasional "istirahat" vs "tenang" — apakah beda posisi tubuh (usulan saya) sudah sesuai maksud penguji?
3. Alat referensi: pulse oximeter merek/model apa yang tersedia? (menentukan akurasi pembanding sesuai AAMI EC13 ±3 BPM atau ISO 80601-2-61 ±5 BPM)
4. SD card sebagai penyimpanan utama (rekomendasi saya) — setuju, atau tetap ingin WiFi→CSV sebagai satu-satunya jalur?
5. Perlu izin etik penelitian atau tidak?
6. Kriteria inklusi/eksklusi final — apakah yang di draf TA lama masih berlaku, atau perlu ditambah poin terkait aktivitas fisik (lari)?

Setelah poin-poin ini terjawab, saya lanjutkan ke: (a) menulis firmware deteksi PPG real MAX30102, (b) menulis firmware WiFi/SD→CSV sesuai skema di atas, (c) finalisasi formulir informed consent.
