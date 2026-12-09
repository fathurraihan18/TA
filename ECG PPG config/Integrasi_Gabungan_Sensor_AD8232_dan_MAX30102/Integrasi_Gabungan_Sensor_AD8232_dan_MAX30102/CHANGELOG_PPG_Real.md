# Changelog: Integrasi PPG Sungguhan (MAX30102) ke Firmware Deteksi Aritmia

**File:** `ECG PPG config/Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102/Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102/`
**Tanggal:** 27 September 2026

## Ringkasan Masalah

Firmware ini sudah membaca sensor MAX30102 fisik (finger detection, SpO2 via metode RMS, BPM display via `checkForBeat()` dari library SparkFun `heartRate.h`) — TAPI hasil deteksi beat PPG-nya hanya dipakai untuk **tampilan LCD**, tidak pernah dikirim ke `ArrhythmiaDetector`. Model klasifikasi aritmia yang dipakai firmware ini masih model **16-fitur ECG-only lama** (`saved_models/Deployment_Model`), bukan model **8-fitur ECG+PPG multimodal** yang sudah divalidasi di pengujian hardware MIT-BIH (ablasi Model A vs Model B, lihat `Hasil_Uji_Ablasi_PPG_ModelA_vs_ModelB.md`).

## Perubahan yang Dilakukan

1. **Ganti model + kelas detektor** — 4 file diganti dengan versi tervalidasi dari `MITBIH_HW_Replay_Test/` (model ECG+PPG 8-fitur, sudah diuji hardware hari ini):
   - `ArrhythmiaDetector.h`, `ArrhythmiaDetector.cpp` — kelas dengan `onPPGBeat()`, 8 fitur `[cv_rr, r_amp_mean, qrs_width_mean, qrs_width_std, st_level_mean, st_level_std, bpm_ppg, rmssd_ppg]`.
   - `scaler_params.h`, `lgbm_aritmia_model.c` — parameter scaler & model LightGBM 8-fitur, threshold 0.450000.

2. **Sambungkan deteksi beat PPG asli ke classifier** — di `processPpgSample()`, tepat di titik yang SUDAH menghitung interval P-P asli dari `checkForBeat()` (real, dari sensor fisik — bukan simulasi), ditambahkan satu baris:
   ```cpp
   if (delta >= 350 && delta <= 1500) {
     arrDet.onPPGBeat((float)delta);   // <-- BARU
     ppgBeatPulseTime = now;
     ...
   ```
   Gate `350–1500ms` (40–171 BPM) dipakai APA ADANYA dari kode display yang sudah ada — bukan gate baru yang ditambahkan. Interval yang diteruskan ke model TIDAK melalui gate "plausible vs rata-rata" tambahan yang dipakai untuk kestabilan angka BPM di layar, supaya variabilitas beat-ke-beat asli (dibutuhkan untuk fitur `rmssd_ppg`) tidak terdistorsi oleh smoothing.

3. **Perbaiki tampilan footer LCD** — kode lama membaca `rawFeat[1]`/`rawFeat[2]` sebagai "meanRR"/"SDNN" (indeks itu valid di model 16-fitur lama). Di model 8-fitur baru, indeks yang sama berarti fitur berbeda (`r_amp_mean`/`qrs_width_mean`) — kalau tidak diperbaiki, layar akan menampilkan angka salah dengan label "RR"/"SDNN" yang menyesatkan. Diganti menampilkan `BPM(ECG)` vs `BPM(PPG)` berdampingan + `cv_rr` — selain benar, ini juga lebih informatif untuk uji subjek manusia (bisa cross-check visual kedua modalitas secara langsung).

## Perilaku Penting yang Perlu Diketahui (bukan bug, tapi konsekuensi desain)

Model 8-fitur mensyaratkan **minimal 4 beat ECG DAN minimal 4 beat PPG** dalam window 10 detik terakhir sebelum menghasilkan verdict apa pun (lihat `runInference_()`). Konsekuensinya:
- Kalau jari lepas dari sensor MAX30102 cukup lama (>beberapa detik, sampai riwayat PPG di window menipis <4 beat), **seluruh inferensi berhenti** — bukan cuma "kurang akurat", tapi tidak ada verdict/probabilitas baru sama sekali sampai jari terpasang lagi dan riwayat PPG terisi ulang.
- Ini relevan untuk uji 10 subjek: pada kondisi "setelah lari", kemungkinan jari bergerak/berkeringat sehingga sinyal PPG sempat terputus — perlu diantisipasi saat pengambilan data (mis. operator memastikan klip jari terpasang stabil, atau dicatat di kolom "catatan_operator" pada skema CSV kalau verdict sempat kosong).

## Belum Dilakukan / Perlu Verifikasi Lanjutan

- Threshold gate `350–1500ms` diwarisi dari kode display lama, BUKAN divalidasi ulang khusus untuk model 8-fitur — kalau di uji hardware nanti ternyata terlalu longgar/ketat (banyak beat PPG valid yang tertolak, atau sebaliknya derau ikut masuk), ini titik yang perlu disetel.
- **Verdict klasifikasi (BPM fusi + probabilitas aritmia) belum dikonfirmasi live** — uji compile+upload (lihat di bawah) dilakukan TANPA elektrode AD8232 terpasang ke tubuh dan TANPA jari di klip MAX30102, jadi wajar kalau probabilitas tetap 0.00 (riwayat beat ECG/PPG di window 10s tidak pernah cukup `n>=4`). Perlu satu sesi singkat dengan elektrode+jari terpasang sungguhan untuk melihat footer `BPM(ECG) | BPM(PPG) | CV-RR | Kondisi` terisi dan verdict aritmia berjalan, sebelum dipakai di sesi 10 subjek.

## Update 27 September 2026 — Hasil Compile & Upload ke Hardware

Kode di atas (model 8-fitur + `onPPGBeat()` real + footer fix) berhasil di-**compile dan upload ke ESP32 fisik** via Arduino IDE 2.3.2 (board "ESP32 Dev Module", COM3):

- Compile: **berhasil tanpa error** — ini kompilasi pertama sejak model diganti dari 16 fitur ke 8 fitur, jadi ini juga mengonfirmasi tidak ada masalah tipe/ukuran array atau referensi API yang lolos dari pengecekan kode manual sebelumnya.
- Upload: **berhasil** — "Wrote 422480 bytes (236325 compressed) at 0x00010000 in 3.9 seconds (867.9 kbit/s). Hash of data verified."
- Setelah reset, board **berjalan stabil** (diamati via Serial Monitor selama ±15 detik) — tidak ada crash/reboot loop/Guru Meditation Error, data telemetri (ADC ECG mentah, IR PPG mentah, flag status) mengalir terus-menerus tanpa terputus.
- **Belum diuji dengan sensor fisik terpasang ke tubuh** (lihat poin di atas) — hasil ini baru memverifikasi bahwa firmware kompil bersih dan tidak crash saat idle, BUKAN bahwa deteksi aritmia fusi ECG+PPG sudah benar secara fungsional pada data sensor sungguhan. Langkah berikut yang disarankan: pasang elektrode + klip jari, amati footer LCD dan Serial Monitor untuk memastikan `BPM(ECG)`/`BPM(PPG)` muncul dan verdict aritmia terupdate setiap ~5 detik (sesuai `STEP_MS`).
