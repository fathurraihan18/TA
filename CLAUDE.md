# ARMOR: catatan proyek (dibaca otomatis tiap sesi)

Tugas Akhir Muhammad Fathur Raihan (Teknik Biomedis, ITERA, 2026). Perangkat portabel pemantau aritmia: ECG (AD8232) + PPG (MAX30102), model LightGBM berjalan di ESP32. Bukan alat medis; baru diuji pada 12 subjek sehat dan data MIT-BIH. Balas dalam bahasa Indonesia yang wajar, tanpa tanda pisah panjang (em dash atau en dash).

## Hardware
- ESP32-DevKitC V4. AD8232: OUTPUT GPIO 39, LO- GPIO 34, LO+ GPIO 35, VCC 3V3. MAX30102 (HW-605): SDA 21, SCL 22, VIN 5V.
- TFT ILI9488 3,5" 480x320 + sentuh: MOSI 23, MISO 19, SCK 18, CS 27, D/C 14, RESET 13, T_CS 25, T_IRQ 26.
- Elektroda 3 lead (RA, LA, RL), klip PPG di jari, unit utama di pinggang. PCB dua lapis custom (Gerber di `Figure Draf/`).
- Daya: README `main` menulis 18650 + TP4056 + saklar KCD11. Gambar teknik di branch `claude/cover-3d-ecg-ppg` memakai baterai PALO 103450 + modul powerbank + gland PG7 + saklar KCD11. Belum dipastikan mana yang terpasang di unit nyata; tanyakan sebelum menulis ke naskah.
- Kalibrasi: simulator SKX-2000C (ECG), pulse oximeter ChoiceMed dan patient monitor Q7000 (PPG).

## Cara kerja (firmware akhir)
Folder `ECG PPG config/Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102/...`
- ECG disampel 200 Hz (timer). DC dibuang, R-peak dengan adaptive threshold, refractory 400 ms. Tanpa filter tambahan di jalur fitur.
- PPG MAX30102 sample rate 400, deteksi denyut `checkForBeat()` (SparkFun). Gerbang interval 350 sampai 1500 ms. SpO2 metode RMS (buffer 100, geser 25, offset -2). Jari terdeteksi bila IR > 36000 (lepas < 32000).
- Jendela 10 detik, langkah 5 detik (overlap 50%). Syarat minimal 4 beat ECG dan 4 interval PPG; kalau jari lepas lama, inferensi berhenti.
- 8 fitur, urutan wajib sama dengan `scaler_params.h`: cv_rr, r_amp_mean, qrs_width_mean, qrs_width_std, st_level_mean, st_level_std (ECG), bpm_ppg, rmssd_ppg (PPG). RobustScaler, ambang keputusan 0,45.
- Model LightGBM biner (max_depth 3, num_leaves 8, 60 pohon), dikonversi m2cgen ke C (57,02 KB). Majority vote 11 jendela sebelum keputusan akhir.
- Enam status di layar: NORMAL (60 sampai 100 BPM), BRADIKARDIA (< 60), TAKIKARDIA (> 100), ARITMIA, ARITMIA+BRADIKARDIA, ARITMIA+TAKIKARDIA. Kelas laju dari BPM ECG; status irama butuh PPG.
- Keluaran: layar TFT (kurva ECG, PPG, BPM, SpO2, status), HTTP `GET /latest` (JSON, WiFi), Serial 921600 baud (sinyal mentah). GUI logger laptop di `Pengujian_10_Subjek_Multikondisi/`, simpan CSV dan Google Sheets.

## Model dan data
- Latih dari MIT-BIH (`train_lightgbm_multimodal_STRUCTURED.py`), StratifiedGroupKFold per rekaman, SMOTEENN dan scale_pos_weight hanya di fold latih. Fitur PPG saat latih disimulasikan dari R-peak (PTT + jitter), belum dari sensor nyata.
- Metrik OOF sebelum smoothing: akurasi 87,99%, sensitivitas 90,66%, spesifisitas 86,98%, presisi 72,46%, F1 0,8055, AUC 0,9338. Setelah smoothing 11: akurasi 89,01%, sensitivitas 90,22%, spesifisitas 88,56%. Target presisi 80% dan F1 0,82 belum tercapai.
- Uji: konsistensi ESP32 vs Python 100/100 identik, inferensi rerata 0,226 ms. Kalibrasi AD8232 selisih 0,0 BPM (40 sampai 120 BPM). MAX30102 MAE nadi 0,77 BPM, SpO2 0,67%. 12 subjek, 3 kondisi: MAE laju 1,31 BPM, SpO2 1,89%.

## Mekanik (dikerjakan di sesi cloud "3D cover design for medical device")
- Selungkup cetak 3D: shell depan 109,8 x 63,5 x 34,4 mm, back plate 133 x 63,5 x 8,5 mm, 4 sekrup M3 x 8 flat head ke 3 penahan (strip 62 mm di dinding atas, strip 24 mm dan blok 10 mm di dinding bawah, lubang pilot 2,7 mm, 4,8 mm tinggi). Penahan sudah dicetak pengguna (Des 2026); batang 62 mm punya tonjolan 4,8 mm di sekitar lubang dan sisanya 2,4 mm.
- Klip PPG empat bagian (A rahang bawah, B rahang atas, C tutup bawah, D shim pegas). STL, gambar teknik A3, render, 16 gambar jurnal (label Inggris) dan foto latar polos ada di branch `claude/cover-3d-ecg-ppg`, folder `case/FINAL_TA/` (README dan VERIFIKASI.txt di sana).
- Konvensi warna elektroda di gambar: RA merah (bawah klavikula kanan), LA kuning (kiri), RL hijau (perut kanan bawah). Torso ilustrasi laki-laki.

## Hal yang masih terbuka atau perlu hati-hati
- Bab III (`BAB_III_Lengkap_...md`) masih draf lama: menyebut ILI9341 2,8", ECG 500 Hz, 4 sampai 6 fitur, Butterworth + Pan-Tompkins. Firmware akhir: ILI9488 3,5", 200 Hz, 8 fitur. Naskah akhir mengikuti README.
- Gambar metrik di naskah menunjukkan presisi 74,9% dan F1 81,8%, sedangkan tabel 72,46% dan 80,55%. Perlu keputusan mana yang dipakai.
- Fitur amplitudo (r_amp, st_level) dikonversi ke mV dengan asumsi gain AD8232 = 1100, belum dikalibrasi. Anggap kurang andal dibanding fitur waktu.
- Artefak gerak saat berlari bisa memicu aritmia palsu. Baterai 34 mm lebih panjang dari ruang kosong 27,8 mm, perlu dimiringkan dan diberi isolasi 1 mm.
- Jangan pernah menulis rahasia (SSID, password, URL Apps Script) ke repo; pakai `wifi_secrets.h` dan `logger_config.json` yang tidak di-commit.
