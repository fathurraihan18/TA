# ARMOR: Implementasi Model LightGBM pada ESP32 untuk Pemantauan Aritmia Berbasis Sinyal ECG dan PPG

Tugas Akhir, Program Studi Teknik Biomedis, Fakultas Teknologi Industri, Institut Teknologi Sumatera (2026).
Penulis: Muhammad Fathur Raihan (122430139).

Perangkat portabel yang membaca ECG (AD8232) dan PPG (MAX30102), menghitung 8 fitur per jendela 10 detik, lalu menjalankan model LightGBM biner (Normal / Aritmia) langsung di ESP32. Hasil model digabung dengan aturan laju (bradikardia < 60 BPM, takikardia > 100 BPM) menjadi enam status yang tampil di layar TFT dan dikirim ke GUI logger di laptop.

> Bukan alat medis. Sistem divalidasi pada subjek sehat dan data MIT-BIH; belum diuji pada pasien aritmia.

## Gambaran sistem

**Alur penelitian.** Dari studi literatur sampai analisis hasil; cabang A pelatihan model (MIT-BIH), cabang B deployment dan pengujian.

<p align="center"><img src="Figure%20Draf/Gambar_3_1_Diagram_Alir_Penelitian.png" alt="Diagram alir penelitian" width="650"></p>

**Perangkat.** Skema rangkaian (kiri) dan prototipe jadi dengan elektroda ECG serta klip PPG (kanan).

<p align="center"><img src="Figure%20Draf/circuit_image%20(2).png" alt="Skema rangkaian" width="300"> &nbsp; <img src="Figure%20Draf/Prototype/WhatsApp%20Image%202026-11-07%20at%2020.12.22.jpeg" alt="Prototipe ARMOR" width="300"></p>

**Pemasangan pada subjek.** Elektroda RA, LA, RL di tubuh, klip PPG di jari, unit utama di pinggang.

<p align="center"><img src="Figure%20Draf/Fig04_Electrode_placement_male_torso.png" alt="Penempatan elektroda" width="320"></p>

**Mekanik.** Selungkup dan klip PPG cetak 3D (tampak terurai). Gambar teknik A3 ada di `Figure Draf/` (PDF).

<p align="center"><img src="Figure%20Draf/Fig01_Exploded_view_enclosure.png" alt="Selungkup tampak terurai" width="420"> &nbsp; <img src="Figure%20Draf/Fig14_Exploded_view_finger_clip.png" alt="Klip PPG tampak terurai" width="420"></p>

**Tampilan layar TFT.** (a) Normal, (b) bradikardia, (c) takikardia. Tiap layar menampilkan kurva ECG, kurva PPG, BPM, SpO2, dan status irama.

<p align="center"><img src="Figure%20Draf/gambar_4_14_multikondisi_tft.png" alt="Tampilan layar TFT tiga kondisi" width="600"></p>

## Hasil utama (dari naskah akhir)

| Aspek | Hasil |
|---|---|
| Model | LightGBM 8 fitur (6 ECG + 2 PPG), `max_depth` 3, `num_leaves` 8, `n_estimators` 60; kode C (m2cgen) 57,02 KB |
| Uji A, konsistensi offline di ESP32 | 100/100 prediksi identik dengan Python, selisih probabilitas maks 4,9 × 10⁻⁷, inferensi rerata 0,226 ms (maks 0,476 ms) |
| Uji B, replay MIT-BIH | 5 dari 6 titik uji sesuai label |
| Kalibrasi AD8232 vs simulator SKX-2000C | selisih 0,0 BPM pada 40–120 BPM; respons transisi laju ≤ 10,5 dtk |
| Kalibrasi MAX30102 vs pulse oximeter (6 subjek) | MAE laju nadi 0,77 BPM, MAE SpO2 0,67% |
| Uji 12 subjek sehat, 3 kondisi (36 pengukuran) | MAE laju jantung 1,31 BPM (RMSE 1,89 BPM), 100% dalam toleransi ≤ 5 BPM; MAE SpO2 1,89% |
| Belum tercapai | presisi 72,46% dan F1-score 80,55% (target 80% dan 0,82) |

**Metrik evaluasi model** (data uji MIT-BIH, target ≥ 80%): tiga varian, yaitu 20 fitur kandidat tanpa smoothing, 8 fitur terpilih tanpa smoothing, dan model akhir 8 fitur dengan smoothing 11 window.

<p align="center"><img src="Figure%20Draf/gambar_4_10_metrik_evaluasi.png" alt="Metrik evaluasi model" width="620"></p>

**Kalibrasi AD8232 terhadap simulator SKX-2000C.**

<p align="center"><img src="Figure%20Draf/Gambar_3_8_Setup_Simulator_SKX2000C.png" alt="Setup simulator SKX-2000C" width="620"></p>

## Isi repositori

| Folder / file | Isi |
|---|---|
| `ECG PPG config/Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102/Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102/` | **Firmware akhir** yang dipakai: akuisisi ECG 200 Hz dan PPG ~100 Hz, detektor R-peak, `ArrhythmiaDetector` (fitur + inferensi + smoothing 11 window), layar TFT, server HTTP `/latest`, stream mentah lewat Serial |
| `ECG PPG config/Test_Offline_Consistency_Multimodal/` | Uji A: 100 vektor fitur di firmware dibandingkan dengan Python |
| `ECG PPG config/MITBIH_HW_Replay_Test/`, `..._ModelA_ECGonly/` | Uji B: replay sinyal MIT-BIH ke detektor (model ECG+PPG dan model ECG saja) |
| `ECG PPG config/Calib_ECG_AD8232/`, `Calib_PPG_MAX30102/`, `Basic_MAX30102_NEW/` | Sketsa uji sensor tunggal |
| `Pengujian_10_Subjek_Multikondisi/logger_pengujian_subjek.py` | **GUI logger** pengujian subjek (WiFi / COM), simpan CSV + Google Sheets |
| `Pengujian_10_Subjek_Multikondisi/AppsScript_TerimaData.gs` | Penerima data di Google Sheets (Apps Script Web App) |
| `Kalibrasi_ECG/kalibrasi_ecg.py`, `Kalibrasi_PPG/` | Skrip dan protokol kalibrasi sensor |
| `train_lightgbm_multimodal_STRUCTURED.py`, `Training_LightGBM.ipynb` | Pelatihan model dari MIT-BIH (fitur PPG disimulasikan) |
| `saved_models/Deployment_Model_Multimodal/` | Model terekspor: `lgbm_aritmia_model.c`, `scaler_params.h` |
| `Figure Draf/` | Figure naskah: diagram alir, foto prototipe dan layar TFT, setup simulator, gambar teknik selungkup dan klip PPG (PDF A3), Gerber PCB (`.zip`) |

## Perangkat keras

ESP32-DevKitC V4, AD8232, MAX30102 (HW-605), TFT ILI9488 3,5" + sentuh, baterai 18650 + TP4056 + saklar KCD11, PCB dua lapis, selungkup cetak 3D. Kalibrasi memakai simulator SKX-2000C, pembanding pulse oximeter ChoiceMed dan patient monitor Q7000.

| Komponen | Pin komponen | Pin ESP32 |
|---|---|---|
| AD8232 | OUTPUT / LO- / LO+ / VCC | GPIO 39 (VN) / GPIO 34 / GPIO 35 / 3V3 |
| MAX30102 | SDA / SCL / VIN | GPIO 21 / GPIO 22 / 5V |
| TFT ILI9488 | MOSI / MISO / SCK / CS / D/C / RESET | GPIO 23 / 19 / 18 / 27 / 14 / 13 |
| Panel sentuh | T_CS / T_IRQ (SPI bersama layar) | GPIO 25 / GPIO 26 |

Elektroda ECG RA, LA, RL dipasang di tubuh, klip PPG di ujung jari, unit utama di pinggang.

## Cara penggunaan

### 1. Unggah firmware

1. Arduino IDE / arduino-cli, board **ESP32 Dev Module** (core esp32 3.3.0), partisi `Huge APP`.
2. Pustaka: `TFT_eSPI` (atur `User_Setup.h` untuk ILI9488 dan pin di atas), `SparkFun MAX3010x Pulse and Proximity Sensor Library`.
3. Di folder firmware, salin `wifi_secrets.example.h` menjadi `wifi_secrets.h`, isi SSID dan password hotspot.
4. Buka `Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102.ino`, compile, upload.

```bash
arduino-cli compile --fqbn esp32:esp32:esp32 --upload -p COM3 "ECG PPG config/Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102/Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102"
```

Saat menyala, layar menampilkan kurva ECG dan PPG, BPM, SpO2, status irama, serta IP WiFi. Tanpa WiFi alat tetap berjalan sebagai monitor mandiri. Kelas laju (bradikardia/takikardia) tampil dari BPM ECG saja; status irama normal/aritmia butuh PPG terpasang (minimal 4 interval nadi per jendela).

### 2. Uji setelah deploy

- **Uji A**: upload `Test_Offline_Consistency_Multimodal`, buka Serial Monitor; lulus bila seluruh 100 prediksi identik.
- **Uji B**: upload `MITBIH_HW_Replay_Test` (dan versi `ModelA_ECGonly` untuk ablasi PPG), bandingkan keputusan per segmen dengan label.
- **Kalibrasi ECG**: sambungkan simulator SKX-2000C (RA, LL, RL), tutup Serial Monitor/logger, lalu `python Kalibrasi_ECG/kalibrasi_ecg.py --lengkap`. Jendela memandu satu kondisi per klik (kode 1 ECG normal, kode 2 segitiga, kode 3 amplitudo). Rincian di `Kalibrasi_ECG/Protokol_Kalibrasi_ECG.md`. Toleransi: ±3 BPM terhadap simulator.
- **Kalibrasi PPG**: bandingkan MAX30102 dengan pulse oximeter (`Kalibrasi_PPG/`). Toleransi: ±5 BPM, SpO2 ±3%.

### 3. GUI logger pengujian subjek

```bash
pip install requests numpy scipy matplotlib pyserial
cd Pengujian_10_Subjek_Multikondisi
copy logger_config.example.json logger_config.json   # isi esp32_ip dan apps_script_url
python logger_pengujian_subjek.py
```

1. Pilih koneksi: **WiFi** (polling `/latest` tiap 1 detik, cocok untuk kondisi pasca-aktivitas) atau **COM** (USB 921600 baud, juga menyimpan sinyal mentah ECG/PPG dan gambar per window).
2. Isi ID subjek (S01–S12) dan kondisi: duduk istirahat (≥ 5 menit tenang), berbaring tenang (≥ 3 menit), pasca-aktivitas (laju > 100 BPM).
3. Isi nilai referensi (BPM patient monitor, SpO2 pulse oximeter), lalu rekam minimal 60 detik (6 window 10 detik) per kondisi.
4. Data tersimpan ganda: CSV lokal `data_mentah/armor_data_gabungan.csv` dan Google Sheets.

Tampilan GUI logger (subjek diburamkan pada foto pengujian):

<p align="center"><img src="Figure%20Draf/logger%20gui.png" alt="GUI logger" width="600"></p>
<p align="center"><img src="Figure%20Draf/gambar_4_13_subjek_blurred_cropped.jpg" alt="Pengujian pada subjek" width="260"></p>

### 4. Penyimpanan Google Sheets

Data pengujian: <https://docs.google.com/spreadsheets/d/1yVZxvgUHzpqgG0aAuayO7S905BhZFpDQnHd6NxwIOy0/edit?usp=sharing>

Untuk memakai sheet sendiri: buat spreadsheet, Extensions > Apps Script, tempel `AppsScript_TerimaData.gs`, Deploy sebagai Web App (Execute as: Me, Access: Anyone), lalu tempel URL Web App ke `logger_config.json`. Buka URL itu di browser: harus tampil `{"kalibrasi":3}`. Kirim ulang baris yang belum masuk dengan `python sync_csv_ke_sheets.py`.

## Melatih ulang model (opsional)

Unduh MIT-BIH Arrhythmia Database (PhysioNet) ke `mit-bih-arrhythmia-database-1.0.0/`, jalankan `train_lightgbm_multimodal_STRUCTURED.py` (validasi `StratifiedGroupKFold` per rekaman, SMOTEENN hanya di fold latih). Hasil ekspor masuk ke `saved_models/Deployment_Model_Multimodal/`; salin `lgbm_aritmia_model.c` dan `scaler_params.h` ke folder firmware.

## Keterbatasan

Fitur PPG saat pelatihan disimulasikan dari R-peak MIT-BIH, belum dari MAX30102 nyata. Pengujian hanya pada 12 subjek sehat. Artefak gerak saat berlari dapat memicu status aritmia palsu. Presisi dan F1-score belum mencapai target.

## Pembimbing

Rudi Setiawan, S.T., M.T.; Marlin Ramadhan Baidillah, Ph.D.; Nurul Maulidiyah, S.Si., M.Sc.
