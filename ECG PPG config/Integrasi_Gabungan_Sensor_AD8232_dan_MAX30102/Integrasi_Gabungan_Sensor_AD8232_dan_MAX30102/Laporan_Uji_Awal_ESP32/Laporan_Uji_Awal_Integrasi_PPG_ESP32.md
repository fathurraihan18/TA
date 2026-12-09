# Laporan Uji Awal — Integrasi PPG Sungguhan (MAX30102) ke Firmware Deteksi Aritmia

**Tanggal pengujian:** 27 September 2026
**Firmware yang diuji:** `Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102.ino`
**Board:** ESP32 Dev Module (COM3), via Arduino IDE 2.3.2
**Peneliti:** Muhammad Fathur Raihan — NIM 122430139, Teknik Biomedis, ITERA

## 1. Latar Belakang Singkat

Firmware `Integrasi_Gabungan...` sebelumnya sudah membaca sensor MAX30102 fisik secara real-time (deteksi beat via `checkForBeat()` dari library SparkFun), tetapi hasil deteksi beat PPG-nya hanya dipakai untuk tampilan LCD dan belum pernah dikirim ke `ArrhythmiaDetector`. Model klasifikasi yang dipakai juga masih model 16-fitur ECG-only lama, bukan model 8-fitur ECG+PPG multimodal yang sudah divalidasi di uji ablasi hardware (Model A vs Model B, MIT-BIH replay).

Pada sesi ini dilakukan tiga perubahan (rinci ada di `CHANGELOG_PPG_Real.md`): mengganti model+kelas detektor ke versi 8-fitur ECG+PPG tervalidasi, menyambungkan interval P-P asli dari `checkForBeat()` ke `arrDet.onPPGBeat()`, dan memperbaiki tampilan footer LCD supaya sesuai urutan fitur baru. Laporan ini mendokumentasikan hasil uji pertama perubahan tersebut pada hardware fisik.

## 2. Hasil Compile & Upload

Kode berhasil di-*compile* tanpa error — ini kompilasi pertama sejak model diganti dari 16 menjadi 8 fitur, sehingga sekaligus memastikan tidak ada masalah ukuran/tipe array atau referensi API yang lolos dari pengecekan kode manual sebelumnya. Upload ke ESP32 melalui COM3 juga berhasil:

```
Wrote 422480 bytes (236325 compressed) at 0x00010000 in 3.9 seconds (867.9 kbit/s).
Hash of data verified.
Hard resetting via RTS pin...
```

![Upload berhasil](01_upload_sukses.jpg)
*Gambar 1. Output Arduino IDE menunjukkan upload berhasil dan hash terverifikasi.*

Setelah reset, board berjalan stabil — diamati melalui Serial Monitor, data telemetri (`ecgRaw,ecgAC,ecgBPM,leadsOff,ppgIR,ppgRed,ppgBPM,spo2,fingerOn,arrhythmia,prob`) mengalir terus-menerus tanpa crash atau reboot loop.

## 3. Observasi Fungsional: PPG Bekerja, Klasifikasi Menunggu ECG

Saat diamati langsung melalui kamera dan Serial Monitor dengan sensor MAX30102 dipasang di jari namun elektrode AD8232 belum menempel di tubuh, didapat baris data:

```
ecgRaw=4095 (railed), ecgBPM=0, leadsOff=1, ppgBPM=82, spo2=98, fingerOn=1, prob=0.00
```

![PPG bekerja, ECG leads-off](02_ppg_ok_ecg_leadsoff.jpg)
*Gambar 2. Layar LCD menampilkan status "LEADS OFF" dan gelombang PPG yang bersih; Serial Monitor mengonfirmasi BPM-PPG=82 dan SpO2=98% valid, tetapi probabilitas aritmia tetap 0.00.*

Ini menunjukkan sensor PPG bekerja sempurna (BPM dan SpO2 valid, jari terdeteksi), tetapi klasifikasi tidak berjalan karena elektrode ECG tidak menempel (`leadsOff=1`, `ecgBPM=0`). Ini **bukan bug**, melainkan konsekuensi langsung dari strategi *early fusion* (*feature-level fusion*) yang dipakai pada model 8-fitur: enam dari delapan fitur berasal dari ECG, sehingga model membutuhkan minimal 4 beat ECG **dan** 4 beat PPG valid dalam window 10 detik terakhir sebelum bisa menghasilkan verdict apa pun. Penjelasan lebih lengkap beserta rujukan akademis (Baltrušaitis, Ahuja, & Morency, 2017/2019) sudah ditambahkan sebagai klarifikasi di BAB I draf TA.

## 4. Status & Rekomendasi

| Aspek | Status |
|---|---|
| Compile kode 8-fitur ECG+PPG | ✅ Berhasil, tanpa error |
| Upload ke ESP32 fisik | ✅ Berhasil, hash terverifikasi |
| Firmware berjalan tanpa crash (idle, ~15 detik) | ✅ Stabil |
| Sensor PPG (BPM, SpO2, deteksi jari) | ✅ Valid & real-time |
| Klasifikasi fusi ECG+PPG dengan kedua sensor terpasang penuh | ⏳ Belum diuji — perlu sesi dengan elektrode + jari terpasang bersamaan |
| Stabilitas jangka panjang (freeze/reset saat dipegang/dipakai) | ⚠️ Perlu diselidiki lebih lanjut (lihat catatan malam ini di `CHANGELOG_PPG_Real.md`) |

Langkah berikut yang disarankan sebelum sesi 10 subjek: uji singkat dengan elektrode AD8232 **dan** klip jari MAX30102 terpasang bersamaan untuk memastikan footer `BPM(ECG) | BPM(PPG) | CV-RR | Kondisi` terisi dan verdict aritmia benar-benar terupdate setiap ~5 detik.
