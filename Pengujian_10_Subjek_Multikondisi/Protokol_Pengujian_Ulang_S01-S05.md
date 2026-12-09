# Protokol Pengujian Ulang S01–S05 (Pasca Perbaikan Bug)

Alasan diulang: audit data lama menunjukkan 14/15 segmen subjek×kondisi
terkena bug voting-mayoritas yang tidak reset antar kondisi (verdict
"nyangkut" 100% atau 0%), plus 1 kondisi (S01-tenang) hilang total akibat
freeze hardware. Root cause sudah diperbaiki di firmware+GUI. Protokol ini
dipersingkat karena troubleshooting sudah selesai — fokusnya sekarang
**verifikasi tiap langkah SAAT itu juga**, bukan baru ketahuan di akhir hari.

---

## 0. Sebelum Berangkat (sekali saja)

- [ ] Firmware terbaru (dengan endpoint `/reset`, I2C 50kHz, WDT 4 detik) sudah
      di-**Upload** ke ESP32 (bukan cuma di-Verify).
- [ ] Pastikan hanya **SATU** jendela `logger_pengujian_subjek.py` yang akan
      dibuka sepanjang sesi. Kalau perlu restart GUI, tutup total dulu, cek
      tidak ada proses `python.exe` logger lain tersisa sebelum buka lagi.
- [ ] Siapkan folder foto baru per subjek dengan format nama **tanpa titik
      dua**: `S0X_KondisiSingkat_Hardware|Referensi_HHMM.heic` (lihat contoh
      di laporan sebelumnya).
- [ ] Catat bahwa jam internal monitor Q7000 **+36 menit** dari jam HP (sudah
      diverifikasi dari foto S01) — kalau sempat, sinkronkan jam Q7000 dulu
      supaya tidak perlu koreksi manual nanti.
- [ ] Cek fisik konektor layar TFT (yang retak) — pastikan tidak longgar
      sebelum dibawa, beri strain relief kalau belum.

## 1. Dry-Run Validasi Fix (WAJIB, 1 kali, ~5 menit, sebelum subjek pertama)

Tujuan: pastikan bug lama benar-benar tidak muncul lagi, sebelum komit ke 5 orang.

- [ ] Pasang alat ke 1 orang (boleh operator sendiri).
- [ ] Hubungkan GUI (WiFi atau COM), set Subjek "S00-TEST".
- [ ] Pilih kondisi **A (Duduk)**, rekam ~20 detik, perhatikan verdict di GUI.
- [ ] Ganti ke kondisi **C (Lari)** tanpa berhenti rekam, lakukan gerakan
      cepat sebentar di tempat (~15 detik) sampai verdict kemungkinan
      berubah ke ARITMIA/TAKIKARDIA (wajar saat gerak).
- [ ] Ganti balik ke kondisi **A (Duduk)**, diam total, amati 2–3 window
      pertama (~10–15 detik).
  - ✅ **Lolos** kalau verdict kembali ke NORMAL dalam 1-2 window pertama.
  - ❌ **Gagal** kalau verdict masih "nyangkut" ARITMIA lebih dari 3 window
        — STOP, jangan lanjut ke subjek asli, laporkan balik dulu.

## 2. Urutan & Durasi per Kondisi (per subjek)

Urutan tetap: **A → B → C** (baseline ringan dulu, aktivitas berat terakhir,
supaya tidak perlu cooldown panjang di tengah).

| # | Kondisi | Durasi rekam minimum | Catatan |
|---|---|---|---|
| A | Duduk (Istirahat) | **≥120 detik** (naik dari ~40s kemarin) | Diam, napas normal |
| B | Berbaring (Tenang) | **≥120 detik** | Rebahan, rileks |
| C | Pasca-Aktivitas (Lari/Tangga) | **≥120 detik** | Naik-turun tangga/lari di tempat 30-60 detik dulu, baru duduk & rekam |

Durasi dinaikkan dari sesi sebelumnya (banyak yang cuma 40-100 detik, cuma
8-20 window) supaya ada margin aman window yang terbuang di awal segmen.

## 3. Checklist per Kondisi (ulangi 3× per subjek)

1. [ ] Pilih tombol Kondisi yang benar di GUI (label berubah warna biru).
2. [ ] **Tunggu 3-5 detik** setelah ganti kondisi sebelum mulai rekam —
       beri waktu firmware menerima perintah `/reset` dan elektroda settle.
3. [ ] Cek chip status di GUI: **WiFi/COM hijau "Terhubung"** dan label
       Subjek sudah benar (otomatis, tidak perlu tombol lagi).
4. [ ] Tekan **MULAI REKAM**.
5. [ ] **Selama merekam, pantau label "Window terakhir tersimpan Xs lalu"**
       di panel Kontrol Akuisisi:
   - Hijau/normal → lanjut.
   - **Kuning/merah "TIDAK ADA DATA MASUK"** → STOP, jangan pindah kondisi
     dulu. Cek layar alat (putih kosong? reboot?), cek WiFi, baru lanjut
     rekam ATAU ulangi segmen kondisi ini dari awal.
6. [ ] Setelah durasi minimum tercapai, foto **Hardware** (layar ARMOR) dan
       **Referensi** (layar Q7000) hampir bersamaan.
7. [ ] Catat HR/SpO2 referensi manual di kolom GUI (opsional, cadangan kalau
       foto gagal).
8. [ ] Tekan **BERHENTI REKAM** sebelum pindah ke kondisi berikutnya.

## 4. Setelah Subjek Selesai

- [ ] Cek cepat jumlah baris CSV bertambah sesuai ekspektasi (durasi/5 detik
      per kondisi, kira-kira). Kalau jauh lebih sedikit dari dugaan →
      kemungkinan ada window hilang, cek log sebelum lanjut ke subjek berikutnya.
- [ ] Ganti nomor Subjek di GUI (otomatis aktif, tidak perlu tombol).

## 5. Perkiraan Waktu Total

3 kondisi × (~5 menit termasuk transisi/reset/foto) × 5 subjek ≈ **75-90 menit**
total — jauh lebih singkat dari sesi sebelumnya karena troubleshooting sudah
selesai; ini murni eksekusi protokol yang sudah matang.

## 6. Kalau Ada yang Gagal Lagi

Jangan diam-diam lanjut seperti kemarin. Berhenti sebentar, screenshot/foto
kondisi error di GUI (log merah/kuning), baru lanjut atau laporkan balik.
