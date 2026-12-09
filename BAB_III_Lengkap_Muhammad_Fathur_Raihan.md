# BAB III
# METODOLOGI PENELITIAN

---

## 3.1 Jenis Penelitian

Penelitian ini merupakan penelitian eksperimental rekayasa (*engineering experimental research*) yang bersifat kuantitatif. Penelitian dilakukan dengan merancang, membangun, dan menguji prototipe sistem deteksi aritmia jantung berbasis integrasi sinyal ECG dan PPG menggunakan model machine learning LightGBM yang diimplementasikan secara langsung pada mikrokontroler ESP32. Pendekatan yang digunakan adalah pengembangan sistem berbasis TinyML (*Tiny Machine Learning*), yaitu implementasi model klasifikasi ringan pada perangkat embedded dengan sumber daya terbatas untuk inferensi secara *real-time*.

---

## 3.2 Waktu dan Tempat Penelitian

Pelaksanaan penelitian dan penyusunan Tugas Akhir ini berlangsung pada akhir Semester Ganjil Tahun Ajaran 2025/2026 di bulan Desember 2025 dan dilanjutkan pada Semester Genap 2026/2027. Penelitian dan pengujian alat dilaksanakan di Laboratorium Instrumentasi Teknik Biomedis, Lantai 4, Institut Teknologi Sumatera (ITERA). Pemilihan lokasi ini didasarkan pada ketersediaan fasilitas yang memadai untuk pengembangan dan pengujian perangkat biomedis, termasuk ruangan dengan kondisi yang terkontrol yang penting untuk meminimalkan interferensi elektromagnetik selama akuisisi sinyal ECG dan PPG.

---

## 3.3 Alat dan Bahan

Alat dan bahan yang digunakan dalam penelitian ini mencakup perangkat keras, perangkat lunak, dan sumber data yang mendukung seluruh proses perancangan, implementasi, dan pengujian sistem. Rincian alat dan bahan disajikan pada Tabel 3.1.

**Tabel 3.1 Daftar Alat dan Bahan Penelitian**

| No | Alat dan Bahan | Spesifikasi / Keterangan | Fungsi |
|----|----------------|--------------------------|--------|
| 1 | ESP32 DevKitC V4 | Dual-core 240 MHz, RAM 520 KB, Flash 4 MB | Mikrokontroler utama untuk akuisisi data, inferensi model, dan output hasil |
| 2 | Sensor ECG AD8232 | Single-lead, gain 100x, bandwidth 0,5–40 Hz | Akuisisi sinyal elektrokardiogram satu sadapan |
| 3 | Sensor PPG MAX30102 | LED merah 660 nm & IR 880 nm, I2C, 18-bit ADC | Akuisisi sinyal photoplethysmography |
| 4 | Elektroda ECG (3 sadapan) | Elektroda Ag/AgCl disposable | Menghantarkan sinyal listrik jantung dari kulit ke sensor AD8232 |
| 5 | LCD TFT ILI9341 + XPT2046 | 2,8 inci, 240×320 piksel, SPI, touchscreen | Menampilkan hasil klasifikasi, grafik sinyal, dan parameter lainnya |
| 6 | Baterai Li-Ion 18650 | 3,7V, 3000 mAh | Sumber daya portabel untuk sistem |
| 7 | Modul TP4056 + Step-up MT3608 | Charger baterai + boost converter 5V | Manajemen pengisian daya dan regulasi tegangan |
| 8 | PCB Prototipe / Breadboard | FR4, 2-layer | Mengintegrasikan semua komponen elektronik secara rapi |
| 9 | Kabel Jumper / Wiring | — | Penghubung antarkomponen |
| 10 | Multimeter Digital | Resolusi 0,1 mV, akurasi ±1% | Pengukuran tegangan dan verifikasi koneksi rangkaian |
| 11 | Osiloskop (opsional) | ≥50 MHz | Verifikasi kualitas sinyal ECG dan PPG sebelum digitalisasi |
| 12 | Laptop (Workstation) | Intel Core i5, RAM 8 GB | Pengembangan kode, analisis data, dan pembuatan laporan |
| 13 | Google Colab Pro | GPU T4, RAM 25 GB | Pelatihan model LightGBM dan eksperimen optimasi model |
| 14 | Python 3.11 + Library (scikit-learn, LightGBM, NumPy, pandas, WFDB) | — | Pipeline pra-pemrosesan, pelatihan, evaluasi, dan konversi model |
| 15 | Arduino IDE 2.x | — | Pemrograman mikrokontroler ESP32 |
| 16 | PySerial | — | Komunikasi serial antara PC dan prototipe ESP32 |
| 17 | m2cgen (Model to Code Generator) | v0.10+ | Konversi model LightGBM ke kode C murni untuk ESP32 |
| 18 | MIT-BIH Arrhythmia Database | PhysioNet, 47 rekaman, 360 Hz | Sumber data ECG untuk pelatihan dan validasi model |
| 19 | WFDB Python Toolbox | — | Pembacaan dan pemrosesan data MIT-BIH |

---

## 3.4 Dataset Penelitian

### 3.4.1 Pemilihan Dataset

Pemilihan dataset merupakan salah satu langkah kritis dalam penelitian berbasis machine learning karena kualitas dan representativitas data secara langsung memengaruhi kemampuan generalisasi model yang dihasilkan. Penelitian ini menggunakan **MIT-BIH Arrhythmia Database** sebagai sumber data utama untuk pelatihan dan validasi model LightGBM.

#### a. MIT-BIH Arrhythmia Database (Dataset Utama)

MIT-BIH Arrhythmia Database merupakan dataset ECG klinis yang dikembangkan oleh Massachusetts Institute of Technology (MIT) dan Beth Israel Hospital (BIH) dan tersedia secara publik melalui platform PhysioNet. Dataset ini terdiri atas **47 rekaman ECG dua sadapan** (lead II dan V1/V5) dari 47 subjek yang berbeda, direkam pada frekuensi sampling **360 Hz** dengan resolusi 11-bit dan rentang ±5 mV. Setiap rekaman memiliki durasi ±30 menit dan telah diberi anotasi *beat-by-beat* oleh **dua ahli kardiologi** berpengalaman secara independen.

Pemilihan MIT-BIH sebagai dataset utama didasarkan pada sejumlah alasan ilmiah yang kuat, yaitu:

- **Standar internasional dan benchmark global:** MIT-BIH merupakan dataset yang paling banyak digunakan dalam penelitian klasifikasi aritmia berbasis machine learning dan deep learning, sehingga hasil penelitian ini dapat dibandingkan secara langsung dengan studi-studi terdahulu yang menggunakan dataset yang sama.
- **Kualitas anotasi yang terverifikasi:** Setiap denyut jantung dalam dataset ini telah diberi label oleh dua kardiolog secara independen, menghasilkan anotasi yang sangat akurat dan dapat dipercaya sebagai *ground truth*.
- **Ketersediaan fitur ECG yang komprehensif:** Rekaman berkualitas tinggi dengan sampling rate 360 Hz memungkinkan ekstraksi fitur temporal (RR interval, SDNN, RMSSD, BPM) secara akurat menggunakan algoritma Pan-Tompkins.
- **Aksesibilitas publik dan reproduksibilitas:** Dataset tersedia secara bebas melalui PhysioNet, sehingga penelitian ini bersifat *reproducible* dan dapat diverifikasi oleh peneliti lain.
- **Kesesuaian dengan pendekatan berbasis fitur:** Karena penelitian ini menggunakan pendekatan berbasis fitur HRV (bukan *raw signal segmentation*), MIT-BIH sangat sesuai karena anotasi *beat-level*-nya memungkinkan perhitungan interval RR yang presisi.
- **Relevansi dengan penelitian sebelumnya (Alfarizy, 2025):** Penelitian referensi yang menjadi dasar pengembangan ini juga menggunakan MIT-BIH, sehingga perbandingan performa model dapat dilakukan secara adil.

#### b. Kelas Aritmia yang Digunakan

Dari total 15+ kelas anotasi dalam MIT-BIH, penelitian ini memfokuskan klasifikasi pada dua kelas utama sesuai dengan ruang lingkup dan keterbatasan sumber daya ESP32:

**Tabel 3.2 Kelas Aritmia yang Digunakan dalam Penelitian**

| Kelas | Label MIT-BIH | Keterangan | Jumlah Sampel (approx.) |
|-------|---------------|------------|--------------------------|
| Normal | N | Denyut jantung normal sinus rhythm (NSR) | ~75.000 beat |
| Aritmia (Abnormal) | A, V, L, R, P, dll. | Termasuk PVC, APC, LBBB, RBBB, dan aritmia lainnya | ~35.000 beat |

> Identifikasi kondisi laju detak jantung abnormal seperti takikardia (BPM > 100) dan bradikardia (BPM < 60) diproses di luar model ML menggunakan logika kondisional berbasis nilai BPM (*rule-based thresholding*) yang diimplementasikan pada ESP32.

#### c. Penanganan Ketidakseimbangan Kelas (*Class Imbalance*)

Ketidakseimbangan distribusi kelas antara Normal dan Aritmia diatasi menggunakan teknik **SMOTE** (*Synthetic Minority Over-sampling Technique*) pada data latih. Teknik ini menghasilkan sampel sintetis dari kelas minoritas berdasarkan interpolasi antar sampel tetangga terdekat, sehingga model tidak bias terhadap kelas mayoritas.

#### d. Keterbatasan Dataset dan Strategi Mitigasi

Keterbatasan utama adalah bahwa MIT-BIH hanya menyediakan sinyal ECG, sedangkan penelitian ini juga melibatkan sensor PPG (MAX30102). Oleh karena itu, fitur PPG pada fase pelatihan model disimulasikan melalui estimasi berdasarkan hubungan fisiologis antara interval RR (dari ECG) dan *pulse interval* (dari PPG). Pada fase pengujian sistem nyata, fitur PPG diperoleh langsung dari sensor MAX30102 yang terpasang pada prototipe.

---

## 3.5 Diagram Alir Penelitian

Penelitian ini dilaksanakan melalui serangkaian tahapan yang terstruktur dan sistematis, sebagaimana ditunjukkan pada Gambar 3.1. Secara garis besar, alur penelitian dibagi menjadi tiga fase utama: (1) Fase Persiapan dan Perancangan, (2) Fase Pengembangan Model dan Sistem, serta (3) Fase Pengujian dan Evaluasi.

```
[Gambar 3.1 Diagram Alir Tahapan Penelitian — Insert diagram alir di sini]
```

---

## 3.6 Langkah Penelitian

### 3.6.1 Studi Literatur

Studi literatur merupakan tahap awal yang bertujuan membangun landasan teori yang kuat dan mengidentifikasi celah penelitian (*research gap*). Kajian dilakukan secara komprehensif meliputi:

- Fisiologi kardiovaskular dan mekanisme aritmia jantung (NSR, PVC, APC, LBBB, RBBB)
- Teknologi sensor ECG AD8232 dan PPG MAX30102 beserta prinsip kerja dan karakteristik sinyalnya
- Algoritma Pan-Tompkins untuk deteksi R-peak dan ekstraksi fitur HRV
- Algoritma gradient boosting, khususnya LightGBM (*Light Gradient Boosting Machine*)
- Teknik TinyML: *model compression*, *feature selection*, dan *embedded inference*
- Pendekatan m2cgen untuk konversi model Python ke kode C pada mikrokontroler
- Penelitian terdahulu terkait deteksi aritmia berbasis ECG/PPG dan implementasi edge computing

### 3.6.2 Perancangan Sistem

Perancangan sistem dilakukan untuk menetapkan arsitektur keseluruhan prototipe, mulai dari komponen perangkat keras hingga alur pemrosesan data secara *end-to-end*. Tahapan ini mencakup penentuan spesifikasi teknis setiap komponen, kebutuhan daya untuk mendukung operasi portabel, serta antarmuka komunikasi antarmodul.

Arsitektur sistem dirancang dalam tiga subsistem utama yang saling terintegrasi, sebagaimana disajikan pada Gambar 3.2:

```
[Gambar 3.2 Blok Diagram Arsitektur Sistem — Insert blok diagram di sini]
```

- **Subsistem Akuisisi Sinyal:** terdiri atas sensor ECG AD8232 (sinyal listrik jantung, ADC 12-bit, 500 Hz) dan sensor PPG MAX30102 (sinyal optik aliran darah, I2C, 100 Hz), keduanya terhubung ke ESP32.
- **Subsistem Pemrosesan dan Inferensi:** mikrokontroler ESP32 DevKitC V4 sebagai unit kontrol utama yang menjalankan pipeline pra-pemrosesan sinyal (bandpass filter, deteksi R-peak), ekstraksi fitur (BPM, RR Interval, SDNN, RMSSD), dan inferensi model LightGBM hasil konversi m2cgen secara *real-time*.
- **Subsistem Output dan Visualisasi:** LCD TFT ILI9341 (2,8 inci, 240×320 px) untuk menampilkan hasil klasifikasi (Normal/Aritmia/Takikardia/Bradikardia), nilai BPM, grafik sinyal *real-time*, dan indikator peringatan visual (warna merah jika terdeteksi aritmia).

Komunikasi antarkomponen menggunakan protokol I²C (SDA: GPIO 21, SCL: GPIO 22) untuk sensor MAX30102; ADC internal ESP32 (GPIO 39/VN, 12-bit, 500 Hz) untuk sensor AD8232; serta protokol SPI (GPIO 18/19/23) untuk layar LCD ILI9341.

### 3.6.3 Perancangan Perangkat Keras

Perancangan perangkat keras mencakup pembuatan skematik rangkaian elektronik dan penentuan konfigurasi pin mikrokontroler ESP32 DevKitC V4 dengan seluruh komponen pendukung. Skematik lengkap ditunjukkan pada Gambar 3.3.

```
[Gambar 3.3 Skematik Rangkaian Prototipe Alat — Insert skematik di sini]
```

Konfigurasi koneksi antarkomponen pada ESP32 dijabarkan secara rinci pada Tabel 3.3.

**Tabel 3.3 Konfigurasi Pin Koneksi Komponen pada ESP32 DevKitC V4**

| Komponen | Pin Komponen | Pin ESP32 | Keterangan |
|----------|--------------|-----------|------------|
| AD8232 ECG | VCC | 3V3 | Suplai daya analog AD8232 (3,3V) |
| | GND | GND | Ground |
| | OUTPUT | GPIO 39 (VN) | Sinyal analog ECG (ADC 12-bit) |
| | LO- | GPIO 34 | Deteksi elektroda terlepas (negatif) |
| | LO+ | GPIO 35 | Deteksi elektroda terlepas (positif) |
| MAX30102 PPG | VIN | 5V | Suplai daya sensor PPG (5V) |
| | GND | GND | Ground |
| | SDA | GPIO 21 | Komunikasi data I2C |
| | SCL | GPIO 22 | Sinyal detak jam I2C |
| LCD TFT ILI9341 | VCC | 3V3 | Suplai daya layar LCD (3,3V) |
| | GND | GND | Ground |
| | SDI (MOSI) | GPIO 23 | Jalur data SPI MOSI |
| | SDO (MISO) | GPIO 19 | Jalur data SPI MISO |
| | SCK | GPIO 18 | Jalur detak jam SPI |
| | CS | GPIO 27 | Chip Select LCD |
| | D/C | GPIO 14 | Data/Command Register Select |
| | RESET | GPIO 13 | Sinyal reset keras LCD |
| XPT2046 (Touch) | T_CS | GPIO 25 | Chip Select panel sentuh |
| | T_IRQ | GPIO 26 | Sinyal interupsi sentuhan panel |
| Baterai + TP4056 | VIN (regulated) | VIN | Input daya ke ESP32 via boost converter 5V |

Sistem catu daya menggunakan baterai Li-Ion 18650 (3,7V, 3000 mAh) yang dilengkapi modul pengisi daya TP4056 sebagai rangkaian pengisian dan proteksi baterai. Output baterai dinaikkan ke 5V menggunakan modul step-up MT3608, kemudian disuplai ke pin VIN ESP32 dan diregulasi secara internal menjadi 3,3V untuk mensuplai sensor AD8232, MAX30102, dan LCD.

> **Catatan:** Desain casing 3D akan dilakukan secara terpisah menggunakan perangkat lunak CAD (SolidWorks atau Fusion 360) pada tahap berikutnya. Casing akan dirancang dengan memperhatikan: (1) penempatan sensor yang stabil dan tegak lurus terhadap titik pengukuran, (2) perlindungan komponen dari gangguan fisik dan interferensi cahaya ambien, serta (3) ergonomi dan portabilitas perangkat.

### 3.6.4 Pengembangan Firmware Akuisisi Sinyal

Firmware ESP32 dikembangkan menggunakan Arduino IDE dengan bahasa C/C++. Firmware dirancang dengan arsitektur berbasis *interrupt* untuk memastikan *sampling rate* yang konsisten dan deterministik, meliputi tahapan berikut:

- **Inisialisasi Sistem:** Konfigurasi ADC 12-bit pada GPIO 39 untuk *sampling* sinyal ECG pada frekuensi 500 Hz menggunakan *timer interrupt*; konfigurasi sensor MAX30102 melalui antarmuka I2C pada frekuensi 100 Hz; inisialisasi LCD TFT ILI9341 via SPI; dan *loading* fungsi prediksi model LightGBM yang telah dikonversi ke dalam kode C murni oleh m2cgen.
- **Akuisisi Data Real-Time:** Pembacaan simultan sinyal ECG dari ADC internal ESP32 dan sinyal PPG dari MAX30102 menggunakan mekanisme *timer interrupt* (hardware timer) untuk menjamin konsistensi waktu *sampling* tanpa *jitter*.
- **Pra-Pemrosesan On-Device:** Penerapan bandpass filter digital Butterworth orde 2 (implementasi Biquad IIR) dengan frekuensi *cutoff* 0,5 Hz dan 40 Hz untuk menghilangkan *baseline wander* dan noise otot. Deteksi R-peak menggunakan algoritma *adaptive threshold* berbasis turunan pertama sinyal.
- **Windowing:** Segmentasi sinyal menjadi jendela (*window*) berdurasi 10 detik dengan *overlap* 50% untuk perhitungan fitur secara berkelanjutan.
- **Ekstraksi Fitur dan Inferensi:** Perhitungan 4–6 fitur numerik (BPM, Mean RR, SDNN, RMSSD, Pulse Interval, PPG Amplitude) dari setiap jendela, diikuti dengan inferensi model LightGBM secara *on-device*.
- **Output:** Menampilkan hasil klasifikasi, nilai BPM, grafik sinyal ECG dan PPG, serta indikator warna pada layar LCD TFT ILI9341.

### 3.6.5 Kalibrasi dan Verifikasi Sistem

Tahap kalibrasi dan verifikasi sistem bertujuan untuk memastikan bahwa sensor ECG AD8232 dan sensor PPG MAX30102 berfungsi dengan akurasi yang memadai sebelum digunakan dalam akuisisi data penelitian. Tahap ini merupakan bagian dari **prosedur jaminan kualitas (*quality assurance*)** sistem dan termasuk dalam fase **pra-pengujian (*pre-test preparation*)**, bukan bagian dari pengujian utama sistem.

#### A. Verifikasi Sensor ECG AD8232

Verifikasi sensor AD8232 dilakukan untuk memastikan bahwa sinyal ECG yang dihasilkan merepresentasikan aktivitas listrik jantung secara akurat dan dapat digunakan sebagai dasar ekstraksi fitur temporal. Proses verifikasi mengacu pada prinsip evaluasi perangkat akuisisi sinyal biomedis sebagaimana ditetapkan dalam IEC 60601-2-25:2011 tentang persyaratan khusus keselamatan dasar dan kinerja esensial elektrokardiograf [x].

Verifikasi dilakukan melalui dua tahap. Pertama, pengujian fungsional sensor dilakukan menggunakan data ECG simulasi yang bersumber dari rekaman MIT-BIH Arrhythmia Database yang diputar ulang untuk memverifikasi respons filter dan gain sensor. Subjek sehat kemudian diukur untuk memvalidasi bahwa morfologi gelombang PQRST dapat teridentifikasi secara visual pada *serial plotter*, sekaligus menguji fungsi deteksi elektroda terlepas (*lead-off detection*) melalui pin LO+ dan LO-. Kedua, verifikasi *repeatability* dilakukan dengan melakukan pengukuran berulang sebanyak 10 kali pada subjek yang sama dalam kondisi istirahat, kemudian menghitung Koefisien Variasi (CV) dari nilai rata-rata interval RR yang terdeteksi. Sensor AD8232 dinyatakan layak apabila gelombang PQRST dapat teridentifikasi secara visual dengan jelas dan CV pembacaan interval RR berada di bawah 5%, yang mengindikasikan konsistensi deteksi yang memadai untuk keperluan ekstraksi fitur HRV [x].

**Tabel 3.4 Format Hasil Verifikasi *Repeatability* Sensor ECG AD8232**

| Parameter | Pengukuran ke-1 | ... | Pengukuran ke-10 | Rata-rata | SD | CV (%) | Status |
|-----------|----------------|-----|-----------------|-----------|-----|--------|--------|
| Mean RR (ms) | — | — | — | — | — | — | — |
| SDNN (ms) | — | — | — | — | — | — | — |
| BPM | — | — | — | — | — | — | — |

#### B. Verifikasi Sensor PPG MAX30102

Verifikasi sensor PPG MAX30102 difokuskan pada pengukuran laju denyut jantung (*heart rate*/BPM) karena parameter inilah yang secara langsung digunakan sebagai fitur dalam model klasifikasi. Acuan toleransi akurasi mengacu pada ISO 80601-2-61:2017 tentang persyaratan peralatan pemantau laju nadi (*pulse rate*), yang menetapkan bahwa deviasi pengukuran laju nadi perangkat tidak boleh melebihi ±5 denyut per menit (BPM) dari nilai referensi [x].

Verifikasi dilakukan dengan membandingkan nilai BPM yang dihitung dari sinyal PPG prototipe terhadap nilai BPM dari *pulse oximeter* komersial tersertifikasi sebagai alat referensi. Pengukuran BPM dilakukan secara simultan pada jari telunjuk subjek yang sama, dengan pengambilan data minimal 30 pengukuran pada 5 subjek yang berbeda dalam kondisi istirahat. Akurasi dievaluasi menggunakan Mean Absolute Error (MAE) antara nilai BPM prototipe dan referensi, sedangkan konsistensi pengukuran dievaluasi melalui Koefisien Variasi (CV) dari 10 pengukuran berulang pada subjek yang sama. Sensor MAX30102 dinyatakan layak apabila MAE nilai BPM tidak melebihi ±5 BPM dan CV pembacaan berulang berada di bawah 5%, sesuai dengan batas toleransi yang ditetapkan dalam ISO 80601-2-61:2017 [x]. Format dokumentasi hasil verifikasi disajikan pada Tabel 3.5.

**Tabel 3.5 Format Hasil Verifikasi Akurasi BPM Sensor PPG MAX30102**

| Subjek | BPM_referensi | BPM_MAX30102 | Deviasi Absolut (BPM) | Status |
|--------|--------------|--------------|----------------------|--------|
| Subjek 1 | — | — | — | — |
| Subjek 2 | — | — | — | — |
| ... | — | — | — | — |
| **Rata-rata (MAE)** | — | — | — | — |

Apabila hasil verifikasi salah satu atau kedua sensor tidak memenuhi batas toleransi yang ditetapkan, dilakukan pemeriksaan ulang terhadap koneksi komponen, stabilitas tegangan catu daya, dan konfigurasi firmware sebelum pengujian utama sistem dilaksanakan.

### 3.6.6 Pra-Pemrosesan Data dan Ekstraksi Fitur

Pra-pemrosesan data merupakan tahap kritis yang menentukan kualitas fitur yang diekstraksi dari sinyal ECG dan PPG.

#### A. Filtering — Bandpass Filter Butterworth

Untuk menghilangkan *noise* frekuensi rendah (*baseline wander*, 0–0,5 Hz) dan *noise* frekuensi tinggi (interferensi EMG/getaran otot, >40 Hz), diterapkan bandpass filter Butterworth orde 4 dengan frekuensi *cutoff* 0,5 Hz dan 40 Hz:

$$|H(j\omega)|^2 = \frac{1}{1 + \left(\frac{\omega}{\omega_c}\right)^{2n}} \quad \text{...(3.1)}$$

di mana $H(j\omega)$ adalah fungsi transfer filter, $\omega$ adalah frekuensi sudut sinyal masukan, $\omega_c$ adalah frekuensi *cutoff*, dan $n$ adalah orde filter.

#### B. Deteksi R-peak — Algoritma Pan-Tompkins

Deteksi R-peak pada sinyal ECG dilakukan menggunakan algoritma Pan-Tompkins yang terbukti *robust* terhadap berbagai jenis artefak. Algoritma ini meliputi: (1) *low-pass filter* (LPF), (2) *high-pass filter* (HPF), (3) diferensiasi sinyal, (4) kuadratur sinyal, (5) *moving window integration* (MWI), dan (6) *thresholding* adaptif. Deteksi puncak nadi pada sinyal PPG dilakukan menggunakan algoritma *peak detection* berbasis turunan pertama sinyal.

#### C. Normalisasi Z-Score

Normalisasi sinyal dilakukan menggunakan metode Z-score *normalization*:

$$x_{norm} = \frac{x - \mu}{\sigma} \quad \text{...(3.2)}$$

di mana $x$ adalah nilai asli sinyal, $\mu$ adalah nilai rata-rata segmen, dan $\sigma$ adalah standar deviasi segmen.

#### D. Segmentasi (*Windowing*)

Sinyal ECG dan PPG yang panjang dipotong menjadi segmen-segmen berdurasi **10 detik** menggunakan *sliding window* dengan *overlap* **50%**. Setiap segmen kemudian menjadi satu sampel yang akan diekstraksi fiturnya secara independen.

#### E. Ekstraksi Fitur

Strategi ekstraksi fitur *early fusion* (*feature-level fusion*) dipilih untuk menggabungkan fitur dari kedua sinyal menjadi satu vektor fitur sebelum klasifikasi.

**Tabel 3.6 Fitur yang Diekstraksi dari Sinyal ECG dan PPG**

| No | Fitur | Domain | Sumber Sinyal | Keterangan |
|----|-------|--------|---------------|------------|
| 1 | BPM (Beats Per Minute) | Waktu | ECG & PPG | Kecepatan detak jantung rata-rata dari interval RR |
| 2 | Mean RR | Waktu | ECG | Rata-rata interval antar puncak R (R-peak) |
| 3 | SDNN (ms) | HRV | ECG | Standar deviasi interval RR normal; indikator HRV |
| 4 | RMSSD (ms) | HRV | ECG | Akar kuadrat rata-rata selisih interval RR berurutan |
| 5 | Pulse Interval (ms) | Waktu | PPG | Rata-rata interval antar puncak nadi PPG |
| 6 | PPG Amplitude | Amplitudo | PPG | Amplitudo rata-rata puncak sinyal PPG (perfusi) |

### 3.6.7 Pelatihan dan Optimasi Model LightGBM

Model LightGBM dilatih dan dievaluasi pada komputer (Google Colab Pro) menggunakan Python 3.11 sebelum diimplementasikan pada ESP32.

#### A. Pembagian Dataset

Dataset dibagi dengan proporsi **80% training** dan **20% testing** menggunakan *stratified split* untuk menjaga distribusi kelas yang proporsional. Validasi performa model selama pelatihan dilakukan menggunakan **Stratified 5-Fold Cross Validation**.

#### B. Penanganan Ketidakseimbangan Kelas

Teknik **SMOTE** (*Synthetic Minority Over-sampling Technique*) diterapkan hanya pada data latih (bukan data uji) untuk mengatasi ketidakseimbangan kelas antara Normal dan Aritmia.

#### C. Optimasi Hyperparameter

Hyperparameter utama LightGBM dioptimasi menggunakan metode **Bayesian Optimization**.

**Tabel 3.7 Rentang Hyperparameter untuk Tuning Model LightGBM**

| Hyperparameter | Rentang Nilai | Keterangan |
|----------------|---------------|------------|
| num_leaves | 8 – 63 | Jumlah daun per pohon; semakin kecil, model semakin ringan |
| max_depth | 3 – 8 | Kedalaman maksimum pohon; dibatasi untuk ukuran embedded |
| learning_rate | 0,01 – 0,3 | Laju pembelajaran; lebih kecil = lebih akurat namun lebih lambat |
| n_estimators | 50 – 300 | Jumlah pohon; ditargetkan <200 untuk implementasi embedded |
| min_child_samples | 10 – 100 | Minimum sampel per daun; regularisasi terhadap overfitting |
| reg_alpha (L1) | 0 – 1 | Regularisasi L1 untuk *sparsity* model |
| reg_lambda (L2) | 0 – 10 | Regularisasi L2 untuk mencegah *overfitting* |

> Dalam pemilihan hyperparameter final, terdapat pertimbangan *trade-off* antara akurasi dan efisiensi komputasi. Diperlukan konfigurasi yang memberikan keseimbangan antara akurasi ≥85% dengan ukuran model dan waktu inferensi yang memenuhi batasan hardware ESP32 (RAM ≤ 300 KB, waktu inferensi ≤ 100 ms).

### 3.6.8 Konversi dan Deployment Model pada ESP32

Model LightGBM yang telah dilatih dikonversi ke dalam kode C murni menggunakan library **m2cgen** (*Model to Code Generator*). Kode C yang dihasilkan kemudian diintegrasikan ke dalam firmware ESP32 sebagai fungsi prediksi tanpa memerlukan interpreter Python atau framework ML eksternal. Proses konversi:

- Ekspor model menggunakan `m2cgen.export_to_c(model)` yang menghasilkan file `.c` berisi fungsi `score()` atau `predict()` berbasis *decision tree traversal*.
- Optimasi dan pemeriksaan penggunaan memori (RAM dan Flash) pada ESP32 menggunakan perintah `xtensa-esp32-elf-size`.
- Integrasi fungsi model ke dalam firmware ESP32 menggunakan Arduino IDE.
- **Verifikasi numerik:** membandingkan output prediksi model C pada ESP32 dengan output model Python pada sampel data uji yang sama untuk memastikan konversi bebas dari kesalahan numerik.

### 3.6.9 Pengujian Sistem

Pengujian sistem dilakukan dalam dua tahap. **Pertama**, pengujian *offline* menggunakan dataset dari komputer untuk memvalidasi bahwa model yang telah diimplementasikan pada ESP32 menghasilkan prediksi yang identik dengan model pada komputer. **Kedua**, pengujian *online* menggunakan data yang diakuisisi langsung dari subjek manusia melalui prototipe fisik.

#### A. Pengujian Offline (Validasi Konsistensi Konversi Model)

Pengujian *offline* bertujuan memverifikasi bahwa kode C yang dihasilkan oleh m2cgen menghasilkan prediksi yang sepenuhnya identik dengan model Python aslinya, sehingga tidak terjadi penyimpangan numerik akibat proses konversi. Sebanyak 100 sampel dipilih secara acak dari data uji MIT-BIH, kemudian dijalankan secara bersamaan pada model Python (komputer) dan fungsi C yang dikompilasi pada ESP32. Pengujian ini dinyatakan lulus apabila tingkat keidentikan prediksi antara kedua implementasi mencapai 100% (*selisih = 0%*), sebagaimana ditetapkan dalam Tabel 3.13 (Kriteria No. 12).

#### B. Pengujian Online (Pengujian Sistem pada Subjek Manusia)

Pengujian *online* melibatkan akuisisi data langsung dari subjek manusia menggunakan prototipe fisik. Tahap ini bertujuan memverifikasi fungsionalitas sistem secara *end-to-end* pada kondisi penggunaan nyata, bukan untuk mengevaluasi akurasi klasifikasi model (karena tidak tersedia *ground truth* aritmia dari subjek sehat).

##### Teknik Pengambilan Sampel

Pengujian perangkat melibatkan subjek manusia dengan teknik *purposive sampling* (non-probabilitas) menggunakan *criterion sampling*, yaitu subjek dipilih berdasarkan kriteria inklusi dan eksklusi yang telah ditetapkan.

##### Perhitungan Ukuran Sampel Minimal

Untuk menguji kelayakan alat secara statistik, jumlah subjek minimal dihitung menggunakan rumus estimasi ukuran sampel populasi tak diketahui berikut:

$$n = \frac{Z^2 \cdot p \cdot (1-p)}{E^2} \quad \text{...(3.3)}$$

Dengan:

- $n$ : Ukuran sampel minimal pengujian
- $Z$ : Nilai skor standar normal pada tingkat kepercayaan 95% (bernilai 1,96)
- $p$ : Perkiraan proporsi akurasi model yang diharapkan (target akurasi minimal sistem ditetapkan sebesar 90% atau 0,90)
- $E$ : Batas *margin of error* yang dapat diterima dalam pengujian kelayakan awal ini (ditetapkan sebesar 18% atau 0,18)

Maka perhitungan matematisnya adalah:

$$\begin{align} n &= \frac{(1{,}96)^2 \cdot 0{,}90 \cdot (1-0{,}90)}{(0{,}18)^2} \\ n &= \frac{3{,}8416 \cdot 0{,}09}{0{,}0324} \\ n &= \frac{0{,}3457}{0{,}0324} \approx 10{,}67 \end{align} \quad \text{...(3.4)}$$

Merujuk pada hasil perhitungan di atas, nilai $n \approx 10{,}67$ dibulatkan ke atas menjadi **11**; namun mempertimbangkan keterbatasan kondisi dan waktu penelitian, jumlah partisipan yang dilibatkan dalam pengujian fungsionalitas alat ditetapkan sebanyak **10 subjek uji sehat**. Penetapan 10 subjek sehat ini dinilai realistis dan memadai untuk pembuktian awal ketepatan pembacaan sensor serta kecepatan respons sistem tertanam dalam memproses biosinyal.

**Tabel 3.8 Kriteria Inklusi dan Eksklusi Subjek Penelitian**

| Kriteria Inklusi | Kriteria Eksklusi |
|------------------|-------------------|
| Kelompok usia produktif mahasiswa, yaitu 17 hingga 25 tahun | Memiliki riwayat gangguan atau penyakit jantung kronis secara medis |
| Menyatakan kondisi fisik sehat bugar pada saat pengukuran berlangsung | Mengonsumsi obat-obatan yang memengaruhi irama detak jantung |
| Bersedia secara sukarela dan menandatangani surat persetujuan (*informed consent*) | Sedang dalam kondisi kelelahan fisik ekstrem pascaolahraga berat |
| Bersedia mengikuti instruksi tenang selama pengukuran berlangsung | Sedang mengalami gejala sakit infeksi akut seperti demam atau flu |

##### Prosedur Pengambilan Data

Setiap subjek diminta duduk tenang selama 5 menit sebelum pengukuran (*baseline rest period*) untuk menstabilkan kondisi fisiologis. Prototipe kemudian dipasang dengan elektroda ECG di posisi standar Lead I (elektroda RA pada pergelangan tangan kanan, LA pada pergelangan tangan kiri, RL pada pergelangan tangan kanan sebagai ground) dan sensor MAX30102 dijepit di ujung jari telunjuk tangan kanan. Perekaman sinyal dilakukan selama **5 menit** dalam posisi duduk istirahat. Nilai BPM dan hasil klasifikasi yang ditampilkan oleh prototipe dibandingkan dengan nilai referensi dari *pulse oximeter* komersial (*finger-clip* tersertifikasi) yang dipasang secara simultan pada jari yang lain, sebagai validasi fungsionalitas sederhana. Seluruh data pengujian didokumentasikan dalam format yang disajikan pada Tabel 3.9 (Pengujian Fungsionalitas Sistem pada Subjek Sehat).

> **Catatan metodologis:** Pengujian *online* ini bersifat uji fungsionalitas (*functional test*), bukan uji klinis diagnostik. Akurasi klasifikasi model terhadap aritmia divalidasi secara terpisah pada tahap pengujian *offline* menggunakan dataset MIT-BIH Arrhythmia Database yang telah dianotasi oleh kardiolog berpengalaman, sebagaimana dijelaskan pada sub-bab 3.6.8.

---

## 3.7 Interpretasi dan Analisis Data

### 3.7.1 Identifikasi Variabel Penelitian

#### a. Variabel Bebas (*Independent Variables*)

Variabel bebas adalah variabel yang secara sengaja dimanipulasi atau dikendalikan oleh peneliti untuk mengamati pengaruhnya terhadap variabel terikat. Dalam penelitian ini, variabel bebas meliputi:

- **Hyperparameter model LightGBM:** meliputi `num_leaves`, `max_depth`, `n_estimators`, `learning_rate`, `min_child_samples`, `reg_alpha`, dan `reg_lambda`. Variasi nilai hyperparameter ini diharapkan memengaruhi akurasi klasifikasi dan efisiensi model.
- **Strategi ekstraksi fitur:** jumlah dan jenis fitur yang digunakan sebagai input model (kombinasi fitur ECG dan PPG).
- **Teknik pembagian dataset:** proporsi *training-test split* (80:20) dan penggunaan SMOTE.

#### b. Variabel Terikat (*Dependent Variables*)

Variabel terikat adalah variabel yang diamati dan diukur sebagai respons terhadap manipulasi variabel bebas. Dalam penelitian ini, variabel terikat meliputi:

- **Akurasi klasifikasi model (Accuracy):** proporsi prediksi yang benar dari total prediksi (%)
- **Sensitivitas/Recall (Sensitivity):** kemampuan model mendeteksi aritmia yang sesungguhnya ada (*True Positive Rate*)
- **Spesifisitas (Specificity):** kemampuan model mendeteksi kondisi normal yang sesungguhnya (*True Negative Rate*)
- **Presisi (Precision):** proporsi prediksi aritmia yang benar dari seluruh prediksi aritmia
- **F1-Score:** rata-rata harmonik antara Precision dan Recall
- **Ukuran model (Model Size):** total ukuran kode C hasil konversi m2cgen (dalam KB)
- **Penggunaan RAM (RAM Usage):** konsumsi memori SRAM ESP32 selama inferensi berlangsung (KB)
- **Waktu inferensi (Inference Latency):** waktu yang dibutuhkan ESP32 untuk menghasilkan satu prediksi (ms)

#### c. Variabel Kontrol (*Control Variables*)

Variabel kontrol adalah variabel yang dijaga konstan selama penelitian untuk mencegah bias pada hasil pengukuran. Dalam penelitian ini, variabel kontrol meliputi:

- **Dataset:** menggunakan MIT-BIH Arrhythmia Database secara eksklusif dan konsisten untuk seluruh eksperimen pelatihan dan validasi model
- **Platform hardware:** ESP32 DevKitC V4 (240 MHz, RAM 520 KB, Flash 4 MB) sebagai target *deployment*
- **Frekuensi sampling:** 500 Hz untuk ECG (ADC ESP32) dan 100 Hz untuk PPG (MAX30102)
- **Durasi window segmentasi:** 10 detik dengan *overlap* 50% untuk seluruh eksperimen
- **Bahasa pemrograman dan library:** Python 3.11, LightGBM, scikit-learn, dan m2cgen versi yang sama
- **Kondisi pengujian subjek:** dalam kondisi istirahat, di ruangan yang terkontrol (tanpa gangguan EMI berat)

### 3.7.2 Pengujian Offline — Evaluasi Performa Model Klasifikasi

Pengujian *offline* dilakukan sepenuhnya berbasis komputer menggunakan dataset MIT-BIH Arrhythmia Database. Kinerja model LightGBM dievaluasi menggunakan *confusion matrix* biner yang membandingkan hasil prediksi model dengan label aktual pada *testing set* (20% dari total dataset). Model mengklasifikasikan dua kategori, yaitu **Normal** dan **Aritmia (Abnormal)**. Identifikasi jenis gangguan berupa takikardia dan bradikardia tidak dilakukan oleh model *machine learning*, melainkan menggunakan logika kondisional berbasis nilai BPM yang diimplementasikan langsung pada ESP32.

#### A. Confusion Matrix

*Confusion matrix* merupakan representasi tabel dari kinerja model klasifikasi yang membandingkan label prediksi dengan label aktual. Untuk klasifikasi biner Normal/Aritmia, *confusion matrix* berukuran 2×2:

**Tabel 3.9 Desain Confusion Matrix Klasifikasi Aritmia**

| | **Prediksi: Normal** | **Prediksi: Aritmia** |
|---|---|---|
| **Aktual: Normal** | True Negative (TN) | False Positive (FP) |
| **Aktual: Aritmia** | False Negative (FN) | True Positive (TP) |

Keterangan:
- **True Positive (TP):** Data aritmia yang berhasil diklasifikasikan sebagai aritmia.
- **False Positive (FP):** Data normal yang salah diklasifikasikan sebagai aritmia.
- **False Negative (FN):** Data aritmia yang salah diklasifikasikan sebagai normal.
- **True Negative (TN):** Data normal yang berhasil diklasifikasikan sebagai normal.

Berdasarkan nilai TP, TN, FP, dan FN, dilakukan perhitungan metrik evaluasi berupa *accuracy*, *sensitivity*, *specificity*, *precision*, dan *F1-score* sebagai berikut:

$$\text{Akurasi} = \frac{TP + TN}{TP + TN + FP + FN} \quad \text{...(3.5)}$$

$$\text{Sensitivitas (Recall)} = \frac{TP}{TP + FN} \quad \text{...(3.6)}$$

$$\text{Spesifisitas} = \frac{TN}{TN + FP} \quad \text{...(3.7)}$$

$$\text{Presisi} = \frac{TP}{TP + FP} \quad \text{...(3.8)}$$

$$\text{F1-Score} = 2 \times \frac{\text{Presisi} \times \text{Recall}}{\text{Presisi} + \text{Recall}} \quad \text{...(3.9)}$$

#### B. Tabel Evaluasi Kinerja Model

**Tabel 3.10 Hasil Evaluasi Model LightGBM (Data Uji MIT-BIH)**

| Metrik | Formula | Nilai | Target Minimum |
|--------|---------|-------|----------------|
| Akurasi (%) | (TP+TN)/(TP+TN+FP+FN) × 100 | — | ≥ 85% |
| Sensitivitas (%) | TP/(TP+FN) × 100 | — | ≥ 85% |
| Spesifisitas (%) | TN/(TN+FP) × 100 | — | ≥ 80% |
| Presisi (%) | TP/(TP+FP) × 100 | — | ≥ 80% |
| F1-Score | 2×(P×R)/(P+R) | — | ≥ 0,82 |
| AUC-ROC | Integral kurva ROC | — | ≥ 0,85 |

### 3.7.3 Pengujian Online — Evaluasi Sistem Fisik (Prototipe)

Pengujian *online* merupakan tahap evaluasi terhadap prototipe fisik secara menyeluruh, mencakup kalibrasi sensor, pengukuran efisiensi komputasi, dan uji fungsionalitas pada subjek manusia. Pengujian ini dibagi menjadi tiga bagian berikut.

#### A. Kalibrasi Sensor ECG (AD8232)

Kalibrasi sensor AD8232 dilakukan menggunakan *Fluke ECG Simulator PS410* sebagai sumber sinyal ECG terstandar. Simulator ini mampu menghasilkan sinyal ECG sintetis dengan laju detak jantung yang terkontrol secara presisi, serta menyediakan pola gelombang abnormal bawaan (AFib dan PVC) yang digunakan untuk menguji kemampuan deteksi aritmia sistem tanpa melibatkan subjek manusia pada tahap awal. Kriteria kelulusan kalibrasi ECG: nilai BPM yang ditampilkan tidak boleh menyimpang lebih dari **±3 BPM** dari nilai referensi simulator (mengacu standar AAMI EC13), dan pola AFib serta PVC harus diklasifikasikan sebagai "Aritmia" tanpa pengecualian.

**Tabel 3.11 Rancangan Pengujian Kalibrasi Sensor ECG AD8232**

| No | Kondisi Uji | BPM Referensi | BPM Terdeteksi | Galat (BPM) | Klasifikasi | Batas Toleransi | Status |
|----|-------------|---------------|----------------|-------------|-------------|-----------------|--------|
| 1 | Bradikardia (simulasi) | 40 BPM | — | — | — | ±3 BPM | — |
| 2 | Normal bawah | 60 BPM | — | — | — | ±3 BPM | — |
| 3 | Normal atas | 80 BPM | — | — | — | ±3 BPM | — |
| 4 | Takikardia (simulasi) | 120 BPM | — | — | — | ±3 BPM | — |
| 5 | Pola AFib (bawaan) | — | — | — | Aritmia | = Aritmia | — |
| 6 | Pola PVC (bawaan) | — | — | — | Aritmia | = Aritmia | — |

#### B. Kalibrasi Sensor PPG (MAX30102)

Kalibrasi sensor MAX30102 difokuskan pada akurasi pengukuran laju denyut jantung (BPM) yang diturunkan dari sinyal fotopletismografi. Karena tidak tersedianya simulator fisik PPG di laboratorium, kalibrasi dilakukan dengan metode komparatif — membandingkan luaran BPM dari prototipe dengan pembacaan *pulse oximeter finger-clip* medis terstandar yang dipasang pada jari yang sama secara simultan. Pengambilan data dilakukan pada minimal **5 subjek sehat** dalam kondisi istirahat, dengan 5 kali pengukuran berturut-turut per subjek (minimal 25 pasang data). Kalibrasi PPG dinyatakan lulus apabila selisih rata-rata BPM tidak melebihi **±5 BPM** sesuai ISO 80601-2-61:2017.

**Tabel 3.12 Rancangan Pengujian Kalibrasi Sensor PPG MAX30102**

| Subjek | Pengukuran ke- | BPM Referensi (Pulse Oximeter) | BPM Prototipe (MAX30102) | Selisih |BPM| | Status |
|--------|---------------|-------------------------------|--------------------------|-------------------|--------|
| S01 | 1 s.d. 5 | — | — | — | — |
| S02 | 1 s.d. 5 | — | — | — | — |
| S03 | 1 s.d. 5 | — | — | — | — |
| S04 | 1 s.d. 5 | — | — | — | — |
| S05 | 1 s.d. 5 | — | — | — | — |
| **Rata-rata (MAE)** | — | — | — | — | **Target ≤ ±5 BPM** |

#### C. Pengujian Efisiensi Komputasi pada ESP32

Tahap ini mengukur kinerja aktual model LightGBM ketika dijalankan pada perangkat keras ESP32. Parameter yang diukur meliputi waktu inferensi, penggunaan memori RAM, dan ukuran kode model dalam Flash. Pengukuran waktu inferensi dilakukan menggunakan fungsi `micros()` pada Arduino sebanyak **100 iterasi** untuk memperoleh nilai rata-rata, simpangan baku, dan persentil ke-95.

**Tabel 3.13 Hasil Pengujian Efisiensi Komputasi Model pada ESP32**

| Parameter | Nilai Min. | Nilai Maks. | Rata-rata | SD | Target | Status |
|-----------|-----------|-------------|-----------|-----|--------|--------|
| Waktu Inferensi (ms) | — | — | — | — | ≤ 100 ms | — |
| Penggunaan RAM (KB) | — | — | — | — | ≤ 300 KB | — |
| Ukuran Model Flash (KB) | — | — | — | — | ≤ 300 KB | — |
| Latensi Persentil-95 (ms) | — | — | — | — | ≤ 100 ms | — |

#### D. Pengujian Fungsionalitas Sistem pada Subjek Manusia

Pengujian fungsionalitas dilakukan untuk memverifikasi bahwa sistem dapat beroperasi secara *end-to-end* pada subjek manusia nyata. Setiap subjek diukur dalam posisi duduk tenang selama **5 menit** setelah periode istirahat minimal **15 menit**. Sistem diharapkan mengklasifikasikan seluruh subjek sehat sebagai "Normal"; hasil ini tidak digunakan untuk mengevaluasi akurasi model (karena tidak ada *ground truth* aritmia), melainkan untuk memverifikasi fungsionalitas *pipeline* secara menyeluruh.

**Tabel 3.14 Rancangan Pengujian Fungsionalitas Sistem pada Subjek Sehat**

| Subjek | J. Kelamin | Usia | BPM Referensi | BPM Sistem | Deviasi (BPM) | Klasifikasi Sistem | PQRST Terdeteksi? |
|--------|-----------|------|--------------|-----------|--------------|--------------------|-----------------|
| S01 | — | — | — | — | — | — | — |
| S02 | — | — | — | — | — | — | — |
| S03 | — | — | — | — | — | — | — |
| S04 | — | — | — | — | — | — | — |
| S05 | — | — | — | — | — | — | — |
| S06 | — | — | — | — | — | — | — |
| S07 | — | — | — | — | — | — | — |
| S08 | — | — | — | — | — | — | — |
| S09 | — | — | — | — | — | — | — |
| S10 | — | — | — | — | — | — | — |
| **Rata-rata** | — | — | — | — | **Target ≤ ±5 BPM** | **Target: Normal** | — |

### 3.7.4 Batas Toleransi Performa Sistem (Kriteria Keberhasilan)

Untuk menilai keberhasilan keseluruhan sistem secara terstruktur, berikut disajikan tabel toleransi performa yang merangkum seluruh kriteria keberhasilan penelitian beserta target yang telah ditetapkan.

**Tabel 3.15 Batas Toleransi Performa dan Kriteria Keberhasilan Sistem**

| No | Aspek Pengujian | Jenis Pengujian | Parameter | Target / Nilai Minimal | Metode Pengukuran | Keterangan |
|----|-----------------|----------------|-----------|------------------------|-------------------|------------|
| 1 | Performa Klasifikasi Model | **Offline** | Akurasi | ≥ 85% | *Confusion matrix* pada test set MIT-BIH | Sesuai hipotesis H₁₁ |
| 2 | | **Offline** | Sensitivitas | ≥ 85% | TP / (TP + FN) | Kemampuan mendeteksi aritmia |
| 3 | | **Offline** | Spesifisitas | ≥ 80% | TN / (TN + FP) | Kemampuan mendeteksi normal |
| 4 | | **Offline** | F1-Score | ≥ 0,82 | 2×Precision×Recall/(P+R) | Keseimbangan *precision-recall* |
| 5 | Konsistensi Konversi Model | **Offline** | Selisih prediksi (Python vs C) | = 0% | Uji pada 100 sampel identik | Model C harus identik dengan Python |
| 6 | Kalibrasi Sensor ECG | **Online** | Deviasi BPM (ECG) | ≤ ±3 BPM | Dibandingkan simulator *Fluke PS410* | Standar AAMI EC13 |
| 7 | Kalibrasi Sensor PPG | **Online** | Deviasi BPM (PPG) | ≤ ±5 BPM | Dibandingkan *pulse oximeter* referensi | Standar ISO 80601-2-61:2017 |
| 8 | Efisiensi Komputasi | **Online** | Waktu Inferensi | ≤ 100 ms | `micros()` pada ESP32 | Sesuai hipotesis H₁₂ |
| 9 | | **Online** | Penggunaan RAM | ≤ 300 KB | `xtensa-esp32-elf-size` / `idf.py size` | Dari total 520 KB RAM ESP32 |
| 10 | | **Online** | Ukuran Model Flash | ≤ 300 KB | Ukuran file .c kompilasi | Dari total 4 MB Flash ESP32 |
| 11 | Pengujian Subjek Manusia | **Online** | Deviasi BPM prototipe | ≤ ±5 BPM | Dibandingkan *pulse oximeter* simultan | Uji fungsionalitas awal |
| 12 | | **Online** | Klasifikasi subjek sehat | = "Normal" | Output sistem pada 10 subjek sehat | Verifikasi *pipeline* end-to-end |

### 3.7.6 Pengujian Hipotesis

Pengujian hipotesis dilakukan untuk menentukan apakah hasil yang diperoleh secara statistik mendukung hipotesis alternatif (H₁) atau hipotesis nol (H₀) yang telah dirumuskan pada Bab I.

#### A. Hipotesis 1 — Akurasi Klasifikasi Model

> **H₀₁:** Implementasi model LightGBM yang telah dioptimasi pada ESP32 tidak mampu mencapai akurasi klasifikasi aritmia ≥ 85%.
>
> **H₁₁:** Implementasi model LightGBM yang telah dioptimasi pada ESP32 mampu mencapai akurasi klasifikasi aritmia ≥ 85%.

Pengujian hipotesis akurasi menggunakan **uji proporsi satu sampel** (*one-sample proportion test*) dengan pendekatan **Wilson Score Interval**. Hipotesis H₁₁ diterima apabila batas bawah *confidence interval* 95% dari akurasi yang diperoleh pada test set ≥ 85%.

**Formula Wilson Score Interval:**

$$CI = \frac{\hat{p} + \frac{z^2}{2n} \pm z\sqrt{\frac{\hat{p}(1-\hat{p})}{n} + \frac{z^2}{4n^2}}}{1 + \frac{z^2}{n}} \quad \text{...(3.9)}$$

di mana $\hat{p}$ adalah akurasi yang diperoleh, $z = 1,96$ (Z-score untuk α = 0,05), dan $n$ adalah jumlah sampel uji.

#### B. Hipotesis 2 — Efisiensi Komputasi

> **H₀₂:** Model LightGBM yang telah dioptimasi tidak mampu berjalan dalam waktu inferensi ≤ 100 ms pada ESP32 dengan penggunaan RAM ≤ 300 KB.
>
> **H₁₂:** Model LightGBM yang telah dioptimasi mampu berjalan dalam waktu inferensi ≤ 100 ms pada ESP32 dengan penggunaan RAM ≤ 300 KB.

Pengujian hipotesis efisiensi menggunakan **uji t satu sampel** (*one-sample t-test*):

$$t = \frac{\bar{x} - \mu_0}{s/\sqrt{n}} \quad \text{...(3.10)}$$

di mana $\bar{x}$ adalah rata-rata waktu inferensi yang terukur, $\mu_0 = 100$ ms (nilai batas hipotesis nol), $s$ adalah standar deviasi waktu inferensi, dan $n = 100$ pengukuran. **H₁₂ diterima** apabila $t_{hitung} < -t_{(\alpha, n-1)}$ (*one-tailed test*, α = 0,05).

**Tabel 3.14 Ringkasan Pengujian Hipotesis Penelitian**

| Hipotesis | Parameter Uji | Nilai Batas (μ₀) | Metode Statistik | Kriteria Penerimaan H₁ |
|-----------|--------------|-----------------|------------------|------------------------|
| H₁₁ (Akurasi) | Akurasi model pada test set | p₀ = 85% | Wilson Score CI (95%) | Batas bawah CI ≥ 85% |
| H₁₂ (Inferensi) | Waktu inferensi rata-rata | μ₀ = 100 ms | One-sample t-test (α=0,05) | t_hitung < −t_(0,05, 99) |
| H₁₂ (RAM) | Penggunaan RAM saat inferensi | μ₀ = 300 KB | Pengukuran langsung | RAM terukur < 300 KB |

### 3.7.7 Perbandingan Performa dengan Penelitian Terdahulu

Untuk menempatkan hasil penelitian dalam konteks yang lebih luas, kinerja sistem yang dikembangkan akan dibandingkan dengan penelitian-penelitian terdahulu yang relevan.

**Tabel 3.15 Perbandingan dengan Penelitian Terdahulu**

| Penelitian | Tahun | Model | Dataset | Platform | Akurasi (%) |
|------------|-------|-------|---------|----------|-------------|
| Alfarizy | 2025 | LightGBM | MIT-BIH | Server (cloud) | 95,35% |
| Zambrano-de La Torre et al. | 2026 | TinyML (CNN) | Custom | Microcontroller | >90% |
| Fahoum et al. | 2026 | CNN (on-device) | Custom PPG | Embedded | >88% |
| **Penelitian ini** | **2026** | **LightGBM (m2cgen)** | **MIT-BIH** | **ESP32 (edge)** | **(target ≥ 85%)** |

### 3.7.8 Interpretasi Hasil dan Penarikan Kesimpulan

Interpretasi hasil penelitian dilakukan secara bertahap berdasarkan tiga rumusan masalah yang telah ditetapkan pada Bab I:

1. **Rumusan Masalah 1 (Perancangan dan Optimasi Model):** Evaluasi dilakukan dengan membandingkan performa model LightGBM sebelum dan sesudah optimasi *hyperparameter*, serta menganalisis *trade-off* antara akurasi, ukuran model, dan waktu inferensi.

2. **Rumusan Masalah 2 (Performa Model — Pengujian Offline):** Analisis *confusion matrix* dan metrik klasifikasi (Accuracy, Sensitivity, Specificity, F1-Score, AUC-ROC) pada *test set* MIT-BIH, serta pengujian hipotesis statistik untuk menentukan apakah target performa terpenuhi. Tahap ini sepenuhnya berbasis data historis sehingga bersifat *reproducible* dan *objective*.

3. **Rumusan Masalah 3 (Implementasi Sistem — Pengujian Online):** Evaluasi kecepatan inferensi, penggunaan memori (RAM dan Flash), kalibrasi sensor (ECG dan PPG), serta pengujian fungsionalitas *end-to-end* pada 10 subjek manusia sehat menggunakan prototipe fisik.

Kesimpulan akhir ditarik berdasarkan apakah seluruh kriteria keberhasilan pada Tabel 3.15 terpenuhi — baik kriteria **pengujian offline** (akurasi model, konsistensi konversi m2cgen) maupun kriteria **pengujian online** (kalibrasi sensor, efisiensi komputasi, fungsionalitas pada subjek) — dan apakah hipotesis H₁₁ dan H₁₂ diterima secara statistik. Hasil penelitian kemudian diinterpretasikan dalam konteks klinisnya sebagai alat bantu pemantauan mandiri (*self-monitoring*) bagi individu dengan risiko gangguan irama jantung, bukan sebagai perangkat diagnosis medis klinis.

---

*Muhammad Fathur Raihan — NIM 122430139 — Teknik Biomedis ITERA 2026*
