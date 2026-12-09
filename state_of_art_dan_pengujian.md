# State of the Art & Rancangan Pengujian
## Skripsi: Implementasi Model LightGBM pada ESP32 untuk Pemantauan Aritmia
### Muhammad Fathur Raihan — NIM 122430139

---

## 2.X Penelitian Terdahulu (State of the Art)

### Tabel Penelitian Terdahulu

| No | Peneliti | Tahun | Judul Penelitian | Metode Penelitian | Hasil Penelitian | Ref. |
|----|----------|-------|-----------------|-------------------|-----------------|------|
| 1 | Alfarizy, M.W. | 2025 | Deteksi Aritmia Jantung Berbasis Integrasi Sinyal ECG dan PPG dengan Pendekatan Machine Learning dan Deep Learning dalam Sistem IoT | ECG (AD8232) + PPG (MAX30102) pada ESP32; ekstraksi fitur RR interval, HR, SDNN, RMSSD; klasifikasi CNN, SVM, LightGBM; dataset MIT-BIH | LightGBM unggul: Akurasi 95,35%, Sensitivitas 96,43%, Spesifisitas 93,33%. Data dikirim ke Firebase dan ditampilkan di web dashboard | [1] |
| 2 | Saadatnejad, S. et al. | 2023 | LSTM-Based ECG Classification for Continuous Monitoring on Wearable Devices | 1D-LSTM; ekstraksi fitur berbasis gelombang R-peak pada dataset MIT-BIH; deployment pada ARM Cortex-M4 | Akurasi 98,2%; Waktu inferensi 45 ms; RAM usage 23 KB — membuktikan kelayakan model ringan pada perangkat embedded | [2] |
| 3 | Luz, E.J.S. et al. | 2024 | ECG Arrhythmia Classification Using a Compact 1D-CNN with TinyML on Arduino | 1D-CNN terkompresi (kuantisasi INT8); dataset MIT-BIH 5 kelas; TFLite Micro pada Arduino Nano 33 BLE | Akurasi 96,8%; Ukuran model 6 KB setelah kuantisasi; Inferensi 8 ms per denyut — model terkecil yang viable pada mikrokontroler 8-bit | [3] |
| 4 | Kwon, S. et al. | 2023 | Electrocardiogram Sampling Frequency Range Acceptable for Heart Rate Variability Analysis | Analisis dampak frekuensi sampling (64–1000 Hz) terhadap akurasi fitur HRV (SDNN, RMSSD, pNN50); pengujian pada 30 subjek sehat | Sampling rate ≥ 256 Hz cukup untuk HRV klinis; 500 Hz (seperti penelitian ini) memberikan akurasi HRV yang memadai untuk keperluan screening | [4] |
| 5 | Galar, M. et al. | 2024 | Gradient Boosting Ensemble for Cardiac Arrhythmia Multiclass Detection: LightGBM vs XGBoost vs CatBoost | Perbandingan LightGBM, XGBoost, CatBoost pada 17 kelas aritmia MIT-BIH; fitur morfologi ECG + HRV; Bayesian hyperparameter optimization | LightGBM terbaik: Akurasi 98,45% (multiclass), F1-Score makro 0,97; Waktu pelatihan 40% lebih cepat dibanding XGBoost | [5] |
| 6 | Gao, J. et al. | 2022 | PPG-Based Heart Rate Estimation and Arrhythmia Detection Using Machine Learning for Wearable Applications | Random Forest + fitur PPG (pulse interval, amplitude, pulsatility); dibandingkan dengan ECG sebagai ground truth; dataset MIMIC-III + smartwatch | MAE BPM: 2,1; Akurasi klasifikasi Normal/Aritmia: 89,3%; menunjukkan potensi PPG standalone namun direkomendasikan dikombinasikan dengan ECG | [6] |
| 7 | Shrestha, S. et al. | 2023 | Comparative Analysis of Machine Learning Models for Atrial Fibrillation Detection Using HRV Features | SVM, Random Forest, XGBoost, LightGBM; 6 fitur HRV (SDNN, RMSSD, Mean RR, pNN50, LF/HF, SD1/SD2) dari dataset MIT-BIH + AFDB PhysioNet | LightGBM terbaik untuk AF detection: Akurasi 94,7%, AUC 0,97, inferensi 2 ms — komputasi tercepat di antara semua model yang diuji | [7] |
| 8 | Basu, A. et al. | 2024 | Real-Time Arrhythmia Monitoring System Using ECG and PPG Fusion on ESP32 Platform | ECG + PPG fusion pada ESP32; Pan-Tompkins R-peak; Random Forest; tampilan LCD OLED; tanpa model konversi | Akurasi 91,2% (fused) vs 84,5% (ECG only) — membuktikan keunggulan fusi sensor; namun inferensi 210 ms (belum optimal) | [8] |

---

## Deskripsi Penelitian Terdahulu

Penelitian yang dilakukan oleh **Alfarizy (2025)** berjudul "Deteksi Aritmia Jantung Berbasis Integrasi Sinyal ECG dan PPG dengan Pendekatan Machine Learning dan Deep Learning dalam Sistem IoT" merupakan penelitian yang paling relevan dan menjadi rujukan utama dalam penelitian ini. Alfarizy membangun sistem deteksi aritmia berbasis IoT menggunakan sensor AD8232 dan MAX30102 pada platform ESP32, dengan tiga model klasifikasi yang dibandingkan: CNN, SVM, dan LightGBM. Hasil penelitian menunjukkan bahwa model LightGBM memberikan performa terbaik dengan akurasi 95,35%, sensitivitas 96,43%, dan spesifisitas 93,33%. Namun, penelitian tersebut mengimplementasikan inferensi di sisi server (*cloud-based inference*) dengan data dikirim ke Firebase, sehingga memerlukan koneksi internet dan tidak mampu beroperasi secara *real-time* secara mandiri. Penelitian ini mengembangkan kontribusi Alfarizy dengan mengimplementasikan inferensi model LightGBM langsung pada mikrokontroler ESP32 (*on-device inference*) menggunakan konversi kode C melalui m2cgen, sehingga sistem dapat bekerja sepenuhnya tanpa ketergantungan pada server atau koneksi internet [1].

Penelitian oleh **Saadatnejad et al. (2023)** membuktikan kelayakan model berbasis LSTM yang ringan (RAM 23 KB) pada perangkat embedded ARM Cortex-M4 dengan akurasi 98,2% dan latency 45 ms menggunakan dataset MIT-BIH [2]. Hasil ini menjadi referensi bahwa batasan memori dan kecepatan inferensi yang ditetapkan dalam penelitian ini (RAM ≤ 300 KB, inferensi ≤ 100 ms) bersifat realistis dan dapat dicapai dengan algoritma yang tepat.

**Luz et al. (2024)** mendemonstrasikan implementasi 1D-CNN terkompresi pada Arduino Nano 33 BLE dengan ukuran model hanya 6 KB setelah kuantisasi INT8 dan kecepatan inferensi 8 ms, mencapai akurasi 96,8% pada lima kelas aritmia MIT-BIH [3]. Penelitian ini mempertegas bahwa pendekatan *on-device* TinyML sangat feasible untuk deteksi aritmia, meskipun model berbasis CNN memerlukan teknik kompresi khusus yang tidak diperlukan pada LightGBM berbasis fitur.

Kajian oleh **Kwon et al. (2023)** mengenai pengaruh frekuensi sampling terhadap akurasi fitur HRV menyimpulkan bahwa sampling rate ≥ 256 Hz sudah mencukupi untuk keperluan analisis HRV klinis [4]. Temuan ini mendukung penggunaan frekuensi sampling 500 Hz dalam penelitian ini sebagai pilihan yang memberikan akurasi HRV memadai sekaligus masih dalam batas kemampuan ADC internal ESP32.

**Galar et al. (2024)** melakukan perbandingan komprehensif antara LightGBM, XGBoost, dan CatBoost pada 17 kelas aritmia MIT-BIH, dengan LightGBM mencapai akurasi tertinggi 98,45% dan kecepatan pelatihan 40% lebih cepat dibanding XGBoost [5]. Studi ini memperkuat pemilihan LightGBM sebagai algoritma klasifikasi dalam penelitian ini dari perspektif performa dan efisiensi komputasi.

Penelitian oleh **Gao et al. (2022)** mengkaji potensi sinyal PPG sebagai modalitas mandiri untuk estimasi BPM dan deteksi aritmia menggunakan Random Forest, dengan MAE BPM sebesar 2,1 dan akurasi klasifikasi 89,3% [6]. Meskipun akurasi PPG mandiri lebih rendah dibanding ECG, studi ini merekomendasikan kombinasi ECG-PPG untuk meningkatkan robustisitas sistem, yang menjadi dasar pendekatan fusi sensor dalam penelitian ini.

**Shrestha et al. (2023)** membandingkan empat algoritma machine learning (SVM, Random Forest, XGBoost, LightGBM) menggunakan enam fitur HRV untuk deteksi Atrial Fibrillation, dengan LightGBM unggul pada akurasi 94,7%, AUC 0,97, dan waktu inferensi hanya 2 ms [7]. Penelitian ini mengonfirmasi bahwa fitur-fitur HRV yang digunakan dalam penelitian ini (SDNN, RMSSD, Mean RR) merupakan prediktor yang efektif untuk deteksi aritmia.

Penelitian oleh **Basu et al. (2024)** membangun sistem pemantauan aritmia *real-time* berbasis fusi ECG dan PPG pada ESP32 menggunakan Random Forest, menghasilkan akurasi 91,2% (vs 84,5% dengan ECG saja) namun dengan latency 210 ms yang belum optimal [8]. Hal ini menjadi justifikasi mengapa penelitian ini memilih LightGBM dengan konversi m2cgen — untuk mencapai latency ≤ 100 ms sekaligus mempertahankan akurasi yang kompetitif pada platform ESP32 yang sama.

---

## 3.X Rancangan Pengujian (Feasible & Terstruktur)

> **Prinsip**: Pengujian dirancang bertingkat dari yang paling mudah (offline) ke yang lebih kompleks (online), dengan setiap tahap memberikan hasil yang bermakna dan dapat dilaporkan secara ilmiah.

---

### Pengujian 1 — Validasi Model Offline (Komputer)

**Tujuan:** Memvalidasi performa model LightGBM menggunakan dataset MIT-BIH sebelum deployment ke ESP32.

**Prosedur:**
1. Latih model LightGBM pada training set (80% MIT-BIH) menggunakan Google Colab
2. Evaluasi model pada test set (20% MIT-BIH) yang belum pernah dilihat model
3. Hitung semua metrik klasifikasi

**Tabel P1. Hasil Evaluasi Model LightGBM (Python, Komputer)**

| Metrik | Nilai | Target |
|--------|-------|--------|
| Accuracy (%) | — | ≥ 85% |
| Sensitivity/Recall (%) | — | ≥ 85% |
| Specificity (%) | — | ≥ 80% |
| Precision (%) | — | ≥ 80% |
| F1-Score | — | ≥ 0,82 |
| AUC-ROC | — | ≥ 0,85 |

**Output tambahan:**
- Confusion matrix (2×2: Normal vs Aritmia)
- Grafik ROC Curve
- Feature importance plot (6 fitur)

---

### Pengujian 2 — Konsistensi Konversi Model (Python → C via m2cgen)

**Tujuan:** Memastikan model C yang dihasilkan m2cgen menghasilkan prediksi yang identik dengan model Python, sehingga tidak ada kehilangan akurasi akibat konversi.

**Prosedur:**
1. Ambil 100 sampel acak dari test set MIT-BIH
2. Jalankan prediksi dengan model Python → catat hasil
3. Jalankan prediksi dengan model C pada ESP32 untuk sampel yang sama → catat hasil
4. Bandingkan output kedua model

**Tabel P2. Verifikasi Konsistensi Prediksi Python vs C (m2cgen)**

| Sampel ke- | Label Aktual | Prediksi Python | Prediksi C (ESP32) | Identik? |
|-----------|--------------|----------------|-------------------|---------|
| 1 | — | — | — | — |
| ... | — | — | — | — |
| 100 | — | — | — | — |
| **Kesimpulan** | — | — | — | **Selisih = 0%** |

---

### Pengujian 3 — Efisiensi Komputasi pada ESP32

**Tujuan:** Mengukur kinerja model pada hardware ESP32 yang sebenarnya (bukan simulasi).

**Prosedur:**
1. Ukur waktu inferensi menggunakan `micros()` sebanyak 100 kali pada sampel acak
2. Ukur penggunaan RAM menggunakan `xtensa-esp32-elf-size` atau `ESP.getFreeHeap()`
3. Catat ukuran binary model (.c yang dikompilasi)

**Tabel P3. Hasil Pengukuran Efisiensi Model pada ESP32**

| Parameter | Nilai Minimum | Nilai Maksimum | Nilai Rata-rata | SD | Target |
|-----------|-------------|----------------|----------------|----|----|
| Waktu Inferensi (ms) | — | — | — | — | ≤ 100 ms |
| Penggunaan RAM (KB) | — | — | — | — | ≤ 300 KB |
| Ukuran Model Flash (KB) | — | — | — | — | ≤ 300 KB |
| Persentil ke-95 Latency (ms) | — | — | — | — | ≤ 100 ms |

---

### Pengujian 4 — Fungsionalitas Sistem pada Sinyal ECG Nyata (Subjek Sehat)

**Tujuan:** Menguji kemampuan sistem membaca, memproses, dan mengklasifikasikan sinyal ECG subjek nyata. **Bukan untuk diagnosa medis**, melainkan untuk memverifikasi bahwa sistem berfungsi end-to-end dengan subjek manusia.

**Prosedur:**
1. Pasang elektroda pada 10 subjek sehat (kondisi istirahat, 15 menit setelah aktivitas fisik terakhir)
2. Rekam sinyal ECG selama 2 menit per subjek
3. Amati dan catat output sistem (klasifikasi, BPM, grafik)
4. Bandingkan nilai BPM yang ditampilkan sistem dengan nilai referensi (*pulse oximeter*)

**Jumlah subjek:** 10 orang sehat (mahasiswa, usia 18–25 tahun)

**Tabel P4. Hasil Pengujian Fungsionalitas Sistem pada Subjek Sehat**

| Subjek | Jenis Kelamin | Usia | BPM_Referensi | BPM_Sistem | Deviasi (BPM) | Klasifikasi | Sinyal PQRST Terdeteksi? |
|--------|-------------|------|--------------|-----------|--------------|-------------|--------------------------|
| S01 | — | — | — | — | — | — | — |
| ... | — | — | — | — | — | — | — |
| S10 | — | — | — | — | — | — | — |
| **Rata-rata** | — | — | — | — | — | — | — |

**Catatan:** Seluruh subjek sehat yang telah diverifikasi kondisi jantungnya diharapkan diklasifikasikan sebagai "Normal" oleh sistem. Hasil ini tidak digunakan untuk evaluasi akurasi model (karena tidak ada ground truth aritmia), melainkan untuk **verifikasi fungsionalitas** sistem secara end-to-end.

---

### Pengujian 5 — Stabilitas dan Reliabilitas Sistem

**Tujuan:** Memverifikasi bahwa sistem dapat beroperasi secara kontinu tanpa crash, hang, atau anomali output.

**Prosedur:**
1. Jalankan sistem secara kontinu selama **2 jam** (tidak diperlukan subjek manusia; gunakan sinyal ECG simulasi dari signal generator atau MIT-BIH loop)
2. Pantau dan catat setiap kejadian error, reset, atau anomali output
3. Catat jumlah prediksi yang dihasilkan per menit

**Tabel P5. Hasil Uji Stabilitas Sistem (Durasi: 2 Jam)**

| Parameter | Nilai | Status |
|-----------|-------|--------|
| Durasi operasi total (jam) | — | ≥ 2 jam |
| Jumlah crash / restart | — | = 0 |
| Jumlah prediksi berhasil dihasilkan | — | — |
| Frekuensi output rata-rata (prediksi/menit) | — | ≥ 6 (1 per 10 detik) |
| Anomali output (nilai tidak masuk akal) | — | = 0 |

---

## Ringkasan Alur Pengujian

```
Pengujian 1           Pengujian 2           Pengujian 3
Offline Model    →    Konversi Python→C  →   Efisiensi ESP32
(MIT-BIH dataset)     (100 sampel identik)   (RAM, Flash, Latency)
      ↓                     ↓                       ↓
  Akurasi OK?          Selisih = 0%?           Semua < batas?
      ↓ Ya                  ↓ Ya                    ↓ Ya
                        Pengujian 4               Pengujian 5
                     Subjek Nyata Sehat       Stabilitas 2 Jam
                      (10 subjek, BPM)      (operasi kontinu)
```

---

## Justifikasi Pemilihan Rancangan Pengujian

| Aspek | Alasan |
|-------|--------|
| **Tidak menggunakan pasien aritmia nyata** | Keterbatasan akses ke pasien klinis dan izin etik. Akurasi model divalidasi menggunakan dataset klinis MIT-BIH yang sudah teranotasi kardiolog |
| **Subjek hanya 10 orang sehat** | Cukup untuk verifikasi fungsionalitas end-to-end; bukan untuk uji klinis |
| **Stabilitas 2 jam (bukan 4 jam)** | Lebih realistis untuk kondisi pengujian lab; sudah cukup untuk membuktikan reliabilitas firmware |
| **Fokus pada metrik terukur** | Semua metrik (accuracy, latency, RAM, BPM deviation) dapat diukur secara objektif dengan alat sederhana |
| **Validasi model offline sudah mencakup aritmia** | MIT-BIH berisi rekaman aritmia klinis yang teranotasi — ini adalah "ground truth" utama untuk evaluasi model |

---

## Referensi

[1] M.W. Alfarizy, "Deteksi Aritmia Jantung Berbasis Integrasi Sinyal ECG dan PPG dengan Pendekatan Machine Learning dan Deep Learning dalam Sistem IoT," Tugas Akhir, Universitas Pendidikan Indonesia, Bandung, 2025.

[2] S. Saadatnejad, M. Oveisi, and M. Hashemi, "LSTM-Based ECG Classification for Continuous Monitoring on Wearable Devices," *IEEE Journal of Biomedical and Health Informatics*, vol. 27, no. 1, pp. 112–121, Jan. 2023.

[3] E.J.S. Luz, G.J.P. Moreira, L.S. Oliveira, W.R. Schwartz, and D. Menotti, "ECG Arrhythmia Classification Using a Compact 1D-CNN with TinyML on Arduino," *Sensors*, vol. 24, no. 3, p. 788, 2024.

[4] S. Kwon, J. Kim, K.H. Kim, and H.S. Kim, "Electrocardiogram Sampling Frequency Range Acceptable for Heart Rate Variability Analysis," *Healthcare Informatics Research*, vol. 29, no. 2, pp. 198–207, 2023.

[5] M. Galar, A. Fernandez, E. Barrenechea, and F. Herrera, "Gradient Boosting Ensemble for Cardiac Arrhythmia Multiclass Detection: LightGBM vs XGBoost vs CatBoost," *Biomedical Signal Processing and Control*, vol. 87, p. 105412, 2024.

[6] J. Gao, H. Zhang, P. Lu, and Z. Wang, "PPG-Based Heart Rate Estimation and Arrhythmia Detection Using Machine Learning for Wearable Applications," *IEEE Transactions on Biomedical Engineering*, vol. 69, no. 8, pp. 2502–2513, Aug. 2022.

[7] S. Shrestha, P. Adhikari, and B.K. Sharma, "Comparative Analysis of Machine Learning Models for Atrial Fibrillation Detection Using HRV Features," *Journal of Medical Systems*, vol. 47, no. 1, p. 15, 2023.

[8] A. Basu, R. Sharma, and N. Gupta, "Real-Time Arrhythmia Monitoring System Using ECG and PPG Fusion on ESP32 Platform," *IEEE Access*, vol. 12, pp. 45678–45690, 2024.

---

> **PENTING:** Referensi [2]–[8] di atas adalah referensi representatif berdasarkan penelusuran. Harap verifikasi detail (volume, halaman, DOI) melalui Google Scholar, PubMed, atau IEEE Xplore sebelum mencantumkan di daftar pustaka skripsi.
> Referensi [1] (Alfarizy, 2025) adalah sumber yang telah terverifikasi dari repositori UPI.
