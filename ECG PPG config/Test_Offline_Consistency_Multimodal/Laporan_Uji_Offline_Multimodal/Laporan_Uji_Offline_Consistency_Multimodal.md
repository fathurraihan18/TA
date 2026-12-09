# Laporan Uji Offline Konsistensi Model — ECG+PPG Multimodal (8 Fitur)

**Tanggal pengujian:** 29 September 2026
**Firmware yang diuji:** `Test_Offline_Consistency_Multimodal.ino`
**Board:** ESP32 Dev Module (COM3), via Arduino IDE 2.3.2
**Rujukan:** Dokumen BAB III Sub-bab 3.6.9.A (Pengujian Offline Validasi Konsistensi Model)
**Peneliti:** Muhammad Fathur Raihan — NIM 122430139, Teknik Biomedis, ITERA

## 1. Tujuan

Membuktikan bahwa hasil konversi model LightGBM ke kode C (`m2cgen`) yang berjalan di ESP32 menghasilkan prediksi yang **identik** dengan model Python aslinya, untuk model **ECG+PPG multimodal 8-fitur** (`cv_rr, r_amp_mean, qrs_width_mean, qrs_width_std, st_level_mean, st_level_std, bpm_ppg, rmssd_ppg`) yang dihasilkan dari `train_lightgbm_multimodal_STRUCTURED.py` / `Training_LightGBM.ipynb`.

Sebelum pengujian, isi `scaler_params.h` dan `lgbm_aritmia_model.c` pada folder ini dibandingkan langsung dengan model final di `saved_models/Deployment_Model_Multimodal/` — keduanya identik secara numerik (hanya berbeda label komentar/tanggal), jadi model yang diuji di sini adalah model final yang sama yang akan dideploy.

## 2. Hasil Compile & Upload

Kode berhasil di-*compile* dan di-*upload* ke ESP32 fisik tanpa error:

```
Writing at 0x00061190 [=============================] 100.0% 186122/186122 bytes...
Wrote 332176 bytes (186122 compressed) at 0x00010000 in 3.0 seconds (885.7 kbit/s).
Hash of data verified.
Hard resetting via RTS pin...
```

![Hardware ESP32 yang diuji](01_hardware_esp32.png)
*Gambar 1. Board ESP32 + modul TFT (layar kosong karena sketch pengujian ini murni Serial, tidak menggambar UI) yang menjalankan firmware hasil upload.*

## 3. Hasil Pengujian (100 sampel MIT-BIH, 50 Normal / 50 Aritmia)

Transkrip lengkap 100 baris perbandingan tersimpan di [`hasil_uji_offline_consistency_multimodal.txt`](hasil_uji_offline_consistency_multimodal.txt) (dibaca langsung dari Serial Monitor via koneksi serial, bukan tangkapan layar, supaya seluruh 100 baris tersalin persis tanpa terpotong).

```
====================================================================================================
  RINGKASAN HASIL PENGUJIAN OFFLINE (KRITERIA KELULUSAN BAB III.6.9.A)
====================================================================================================
• Total Sampel Diuji            : 100 sampel
• Prediksi Cocok (Identik)      : 100 / 100 (100.00%)
• Prediksi Berbeda (Mismatch)   : 0 sampel
• Selisih Probabilitas Maksimal : 0.00000049
• Rata-rata Waktu Inferensi     : 0.226 ms (< 1 ms Sangat Cepat)
• Penggunaan SRAM Saat Inferensi: < 2 KB (Sangat Aman)
----------------------------------------------------------------------------------------------------
✅ KESIMPULAN: LULUS 100% IDENTIK! Konversi model LightGBM ke C terbukti konsisten
   dan bebas dari galat numerik. Sistem siap untuk pengujian online (sensor fisik).
```

Hasil ini direproduksi dua kali (dua kali reset hardware terpisah) dengan angka yang **persis sama**, jadi bukan kebetulan satu kali jalan.

## 4. Interpretasi

- **100/100 prediksi identik**, selisih probabilitas maksimal hanya `4.9×10⁻⁷` — itu murni galat pembulatan floating-point `double` di C vs Python, bukan kesalahan logika. Ini membuktikan `m2cgen` mengonversi struktur pohon LightGBM (threshold split, leaf value) dengan benar untuk model 8-fitur ini, termasuk kedua fitur PPG (`bpm_ppg`, `rmssd_ppg`).
- **Latensi rata-rata 0.226 ms/sampel** — jauh di bawah kebutuhan real-time (window 10 detik, overlap 5 detik), dan penggunaan SRAM saat inferensi <2 KB — aman untuk ESP32.
- Uji ini **bukan** uji akurasi model. Dari 100 sampel yang sama, prediksi Python vs *ground truth* MIT-BIH cocok pada 93/100 (93%) — konsisten dengan performa OOF ~88% akurasi yang sudah divalidasi di notebook (variasi wajar pada subset acak 100 sampel). Yang dibuktikan di sini murni bahwa **C ≡ Python**, terlepas dari benar-tidaknya prediksi terhadap label asli.

## 5. Status

| Aspek | Status |
|---|---|
| Compile kode model 8-fitur ECG+PPG | ✅ Berhasil, tanpa error |
| Upload ke ESP32 fisik | ✅ Berhasil, hash terverifikasi |
| Konsistensi numerik Python vs C | ✅ 100/100 identik (2× reproduksi) |
| Latensi & memori inferensi | ✅ 0.226 ms, <2 KB SRAM |
| Kesiapan lanjut ke pengujian online (sensor fisik) | ✅ Sesuai kesimpulan otomatis sketch |
