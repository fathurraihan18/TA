# DRAFT REVISI PROPOSAL TUGAS AKHIR
Dokumen ini berisi draf materi revisi untuk proposal Tugas Akhir yang telah disusun dengan bahasa akademis tingkat menengah, mudah dipahami, mengalir secara alami, dan siap disalin ke bab terkait pada proposal Anda.

---

## 1. REVISI PENGUJIAN HIPOTESIS (UJI BINOMIAL)
*Bagian ini dapat disisipkan atau menggantikan penjelasan Uji Proporsi Satu Sampel pada Sub-bab **3.7.6 A (Hipotesis 1 — Akurasi Klasifikasi Model)**.*

### A. Konsep Dasar Uji Binomial
Uji binomial merupakan metode pengujian statistik non-parametrik yang digunakan untuk menguji hipotesis dari suatu populasi yang hanya memiliki dua kategori keluaran saling lepas (dikotomi), yaitu "Sukses" dan "Gagal". Dalam konteks evaluasi model *machine learning*, klasifikasi yang dilakukan oleh model LightGBM pada perangkat ESP32 terhadap setiap sampel data uji dinilai sebagai:
- **Sukses**: jika model memprediksi kelas dengan benar (sesuai dengan label kardiolog/aktual).
- **Gagal**: jika model salah memprediksi kelas (tidak sesuai dengan label aktual).

Uji ini dipilih karena sifatnya yang berupa *exact test* (uji tepat) yang menghitung probabilitas secara langsung berdasarkan distribusi peluang binomial, bukan berdasarkan aproksimasi atau pendekatan distribusi normal. Hal ini membuat kesimpulan yang diambil menjadi lebih valid dan presisi untuk membuktikan performa klasifikasi sistem.

### B. Hipotesis Statistik
Pengujian ini bertujuan membuktikan apakah akurasi klasifikasi model LightGBM secara signifikan melampaui batas minimal keberhasilan yang ditargetkan, yaitu sebesar 85% ($0{,}85$). Secara matematis, hipotesis dirumuskan sebagai berikut:
- **Hipotesis Nol ($H_{01}$)**: $p \le 0{,}85$
  (Akurasi model LightGBM hasil deployment pada ESP32 secara statistik kurang dari atau sama dengan target acuan 85%).
- **Hipotesis Alternatif ($H_{11}$)**: $p > 0{,}85$
  (Akurasi model LightGBM hasil deployment pada ESP32 secara statistik secara signifikan lebih besar dari target acuan 85%).

Di mana $p$ melambangkan probabilitas sukses (akurasi) model sesungguhnya pada populasi data.

### C. Rumus Uji Binomial
Pengujian hipotesis dilakukan secara satu arah (*one-tailed test*). Probabilitas kumulatif (*p-value*) untuk mendapatkan jumlah klasifikasi benar sebanyak $k$ atau lebih dari total $n$ sampel data uji, dengan asumsi probabilitas sukses di bawah hipotesis nol adalah $p_0$, dihitung menggunakan rumus distribusi peluang binomial kumulatif berikut:

$$P(X \ge k) = \sum_{i=k}^{n} \binom{n}{i} p_0^i (1 - p_0)^{n-i}$$

Di mana:
- $n$ = jumlah total sampel data uji yang digunakan dalam pengujian.
- $k$ = jumlah sampel yang berhasil diklasifikasikan dengan benar oleh model pada ESP32.
- $p_0$ = proporsi acuan target akurasi minimal (ditetapkan senilai $0{,}85$ atau $85\%$).
- $\binom{n}{i}$ = koefisien binomial yang menyatakan kombinasi $i$ sukses dari $n$ percobaan, dengan rumus:
  $$\binom{n}{i} = \frac{n!}{i! (n-i)!}$$
- $i$ = indeks penjumlahan yang berjalan dari $k$ hingga $n$.

### D. Kriteria Pengambilan Keputusan
Tingkat signifikansi ($\alpha$) ditentukan sebesar $0{,}05$ (tingkat kepercayaan 95%). Keputusan pengujian didasarkan pada nilai *p-value* kumulatif yang diperoleh:
- Jika **$p\text{-value} < 0{,}05$**, maka **Hipotesis Nol ($H_{01}$) ditolak** dan **Hipotesis Alternatif ($H_{11}$) diterima**. Hal ini menunjukkan bahwa akurasi model yang dideploy secara statistik terbukti secara signifikan berada di atas target 85%.
- Jika **$p\text{-value} \ge 0{,}05$**, maka **Hipotesis Nol ($H_{01}$) gagal ditolak**, yang berarti performa akurasi model belum terbukti secara signifikan melampaui target 85%.

---

## 2. MEKANISME PENGUJIAN MODEL SETELAH DEPLOYMENT
*Bagian ini dapat ditambahkan pada Sub-bab **3.6.9 (Pengujian Sistem)** atau **3.7.3 (Pengujian Online)** untuk memperjelas bagaimana model diuji secara kuantitatif setelah ditanam ke dalam ESP32.*

### Mekanisme Pengujian Kinerja Model Terdeploy (On-Device Evaluation)
Pengujian performa klinis model (meliputi akurasi, sensitivitas, spesifisitas, dan F1-score) setelah proses deployment ke mikrokontroler ESP32 dilakukan menggunakan metode *Hardware-in-the-Loop* (HIL). Metode ini menyimulasikan aliran data biologis ke perangkat keras untuk mengevaluasi respons model secara riil pada sistem tertanam. Alur mekanisme pengujian dirancang sebagai berikut:

```mermaid
graph TD
    A[Workstation / Laptop] -- 1. Stream Fitur via UART/USB --> B[ESP32 DevKitC V4]
    B -- 2. Eksekusi Prediksi Model C --> B
    B -- 3. Catat Waktu dengan micros --> B
    B -- 4. Kirim Prediksi & Latensi via UART --> A
    A -- 5. Bandingkan dengan Ground Truth --> C[Perhitungan Confusion Matrix & Metrik Evaluasi]
```

1. **Penyusunan Data Uji pada Workstation:**
   Dataset uji dari MIT-BIH Arrhythmia Database yang berisi ribuan sampel detak jantung tidak disimpan di dalam ESP32 karena keterbatasan memori Flash dan RAM. Data fitur hasil ekstraksi (BPM, Mean RR, SDNN, RMSSD, Pulse Interval, dan PPG Amplitude) disimpan dan dikelola pada workstation (laptop).
2. **Transmisi Data Serial (PySerial):**
   Sebuah skrip berbasis Python dijalankan di laptop untuk membaca baris demi baris data uji. Fitur-fitur dari setiap sampel dikirimkan ke ESP32 melalui komunikasi serial UART (menggunakan modul USB-to-UART bawaan ESP32) dengan *baud rate* 115200 bps.
3. **Inferensi secara Real-Time pada ESP32:**
   ESP32 menerima kiriman data fitur melalui pin RX serial, melakukan pemisahan (*parsing*) data numerik, lalu memasukkannya ke dalam fungsi prediksi C murni (`predict()`) yang dihasilkan oleh m2cgen.
4. **Pengukuran Latensi Riil:**
   Untuk mengukur waktu inferensi secara presisi, ESP32 mencatat waktu mula menggunakan fungsi `micros()` sesaat sebelum fungsi prediksi dijalankan, dan mencatat waktu selesai tepat setelah prediksi diperoleh. Selisih waktu dalam mikrodetik ini dikonversi ke milidetik (ms).
5. **Transmisi Balik dan Evaluasi Akhir:**
   ESP32 mengirimkan kembali hasil prediksi kelas (0 untuk Normal, 1 untuk Aritmia) beserta waktu inferensi yang terukur ke laptop via jalur TX serial. Skrip Python pada laptop mengumpulkan seluruh output prediksi dari ESP32, mencocokkannya dengan label *ground truth* aktual, dan menyusun *confusion matrix* untuk menghitung nilai metrik evaluasi akhir (Akurasi, Sensitivitas, Spesifisitas, F1-Score, dan rata-rata Latensi).

Mekanisme ini memastikan bahwa model terdeploy dinilai kinerjanya secara objektif pada perangkat keras target, membuktikan tidak adanya degradasi performa akibat penyusunan ulang kode dari Python ke C, serta memastikan batas komputasi sistem terpenuhi.

### Mekanisme Pengisian Tabel Evaluasi Kinerja Model (Tabel 3.10)
Tabel 3.10 dirancang untuk membandingkan kinerja klasifikasi model LightGBM pada dua lingkungan komputasi yang berbeda: **lingkungan simulasi (Python di PC)** dan **lingkungan fisik perangkat keras target (C di ESP32)** menggunakan dataset uji yang sama (*MIT-BIH Arrhythmia Database*). Pengukuran untuk mengisi setiap bagian tabel tersebut diuraikan sebagai berikut:

1. **Pengukuran Kolom "Nilai Model Python":**
   * Skenario pengujian dijalankan sepenuhnya pada lingkungan Python di komputer.
   * Model LightGBM terlatih (`.pkl` atau `.txt`) mengevaluasi seluruh data uji (20% porsi uji dari MIT-BIH) secara *batch*.
   * Metrik evaluasi (Akurasi, Sensitivitas, Spesifisitas, Presisi, dan F1-Score) dihitung menggunakan modul `sklearn.metrics`.
   * Nilai metrik AUC-ROC dihitung menggunakan kurva ROC berdasarkan probabilitas kontinu (*continuous probability score*) yang dikeluarkan oleh model LightGBM Python.

2. **Pengukuran Kolom "Nilai Model C (ESP32)":**
   * Model LightGBM C murni yang di-*compile* pada firmware ESP32 diuji dengan mengalirkan data uji yang sama dengan skenario Python secara serial.
   * ESP32 menerima data fitur per sampel via UART (menggunakan PySerial di komputer), mengeksekusi fungsi `predict()`, dan mengembalikan nilai kelas hasil prediksi (0 atau 1) serta waktu eksekusi kembali ke komputer.
   * *Catatan khusus untuk metrik AUC-ROC:* Untuk menghitung metrik AUC-ROC pada model ESP32, model C dikonfigurasi untuk mengembalikan nilai akumulasi kontinu dari *leaf nodes* (*raw continuous scores*) ke komputer sebelum dilewatkan fungsi *thresholding*. Nilai kontinu inilah yang digunakan oleh skrip evaluasi pada komputer untuk menggambar kurva ROC model terdeploy.
   * Seluruh hasil prediksi terkumpul kemudian dibandingkan dengan *ground truth* (label asli) untuk menghitung metrik Akurasi, Sensitivitas, Spesifisitas, Presisi, F1-Score, dan AUC-ROC dari model terdeploy.

3. **Pengukuran Kolom "Selisih":**
   * Nilai selisih dihitung dengan mencari deviasi absolut antara kinerja model Python dan model terdeploy:
     $$\text{Selisih} = |\text{Nilai Model Python} - \text{Nilai Model C (ESP32)}|$$
   * Kolom selisih ini menjadi indikator vital untuk memvalidasi konsistensi numerik. Selisih yang ideal adalah 0% (atau berada dalam batas toleransi aproksimasi numerik yang sangat kecil), yang membuktikan tidak adanya degradasi kinerja akibat konversi dari floating-point 64-bit (Python) ke floating-point 32-bit (C pada ESP32).

4. **Perbandingan Terhadap "Target Minimum":**
   * Nilai metrik pada kolom "Nilai Model C (ESP32)" dibandingkan langsung dengan nilai batas toleransi keberhasilan yang ditentukan di kolom "Target Minimum" (Akurasi & Sensitivitas $\ge 85\%$, Spesifisitas & Presisi $\ge 80\%$, F1-Score $\ge 0{,}82$, dan AUC-ROC $\ge 0{,}85$). Sistem dinyatakan berhasil apabila seluruh metrik model terdeploy memenuhi target tersebut.

---

## 3. PENGUATAN ALASAN TAMBAHAN PEMANTAUAN TAKIKARDIA DAN BRADIKARDIA
*Bagian ini dapat disisipkan pada Sub-bab **3.4.1 b (Kelas Aritmia yang Digunakan)** atau ditambahkan pada bagian perancangan sistem.*

### Penguatan Rationale Pemantauan Laju Jantung Kondisional
Meskipun klasifikasi utama model *machine learning* dibatasi pada dua kelas biner (**Normal** dan **Aritmia**), sistem ini mengintegrasikan fungsi pemantauan laju jantung kondisional (*rule-based*) untuk mendeteksi takikardia (BPM > 100) dan bradikardia (BPM < 60). Penambahan fitur ini memiliki landasan klinis dan teknis yang kuat, yaitu:

1. **Fungsi Pembatas Aktivitas Aman (*Early Warning System*):**
   Bagi pasien yang telah didiagnosis memiliki penyakit jantung atau aritmia, pemantauan detak jantung (BPM) secara waktu nyata berfungsi sebagai pemandu atau batasan aman dalam melakukan aktivitas fisik harian. Ketika pasien melakukan aktivitas berlebih dan detak jantungnya terdeteksi melebihi 100 BPM (takikardia), alat akan langsung memberikan alarm peringatan. Hal ini memberi tahu pasien untuk segera membatasi aktivitas dan beristirahat guna mencegah timbulnya serangan aritmia akut. Sebaliknya, deteksi bradikardia (BPM < 60) saat beraktivitas memberikan peringatan dini akan potensi terjadinya penurunan suplai oksigen ke otak yang dapat memicu pingsan (*syncope*).
2. **Pemisahan Kelainan Irama (Aritmia) dan Kelainan Laju Jantung (BPM):**
   Serangan aritmia tidak selalu disertai dengan lonjakan detak jantung yang ekstrem. Sebagai contoh, kondisi *Premature Ventricular Contraction* (PVC) atau blokade jantung dapat terjadi pada laju detak jantung yang tampak normal (60–100 BPM). Oleh karena itu, klasifikasi berbasis model *machine learning* difokuskan untuk mendeteksi ketidakteraturan pola detak jantung (ritme dan variabilitas), sementara logika ambang batas (*thresholding*) digunakan secara paralel untuk mendeteksi kelainan laju jantung kasar (BPM). Kombinasi ini menghasilkan sistem pemantauan yang lebih komprehensif.
3. **Optimalisasi Sumber Daya Komputasi Perangkat Tertanam:**
   Secara teknis, mengklasifikasikan kondisi takikardia dan bradikardia menggunakan model *machine learning* multi-kelas akan memperbesar ukuran model, membutuhkan memori RAM/Flash yang lebih banyak, serta memperlambat waktu inferensi pada ESP32. Penggunaan logika kondisional sederhana (jika BPM > 100 maka Takikardia; jika BPM < 60 maka Bradikardia) di luar model *machine learning* adalah strategi optimasi TinyML yang cerdas. Langkah ini menjaga model klasifikasi tetap ringan (biner) namun sistem tetap mampu memberikan alarm kondisi klinis yang lengkap.

---

## 4. PENDALAMAN PENJELASAN RMSSD, SDNN, DAN RR INTERVAL
*Bagian ini dapat disisipkan pada Sub-bab **3.6.6 E (Ekstraksi Fitur)** untuk memperjelas fitur HRV yang digunakan agar mudah dipahami.*

Dalam menganalisis variabilitas detak jantung atau *Heart Rate Variability* (HRV) untuk klasifikasi aritmia, digunakan tiga parameter temporal utama yang diturunkan dari sinyal ECG dan PPG. Berikut penjelasan mendalam mengenai masing-masing parameter agar lebih mudah dipahami:

### A. RR Interval (Interval RR)
Secara fisiologis, jantung manusia tidak berdetak dengan interval waktu yang kaku seperti detak jarum jam dinding. Jeda waktu antara satu denyutan dengan denyutan berikutnya selalu mengalami perubahan kecil yang dinamis. Pada rekaman sinyal ECG, satu siklus denyut jantung ditunjukkan oleh puncak gelombang tajam yang disebut puncak R (*R-peak*).
- **Definisi:** RR Interval adalah jarak waktu antara satu puncak R dengan puncak R berikutnya yang berturutan, yang diukur dalam satuan milidetik (ms). Pada sinyal PPG, parameter ini sepadan dengan *Pulse Interval* (jarak antar puncak gelombang nadi).
- **Peran klinis:** Interval RR merupakan data mentah paling dasar yang merepresentasikan durasi satu denyutan jantung. Jarak antar puncak R yang teratur menunjukkan irama jantung normal (*normal sinus rhythm*), sedangkan pola jarak yang berubah secara acak, terlalu rapat, atau terlalu renggang menjadi indikasi awal adanya gangguan konduksi listrik jantung (aritmia).

### B. SDNN (*Standard Deviation of Normal-to-Normal Intervals*)
- **Definisi:** SDNN adalah perhitungan standar deviasi (ukuran penyebaran statistik) dari seluruh interval RR normal yang tercatat dalam satu jendela waktu pengamatan (misalnya jendela 10 detik). Parameter ini menunjukkan seberapa jauh variasi interval RR menyimpang dari nilai rata-ratanya.
- **Peran klinis:** SDNN mencerminkan variabilitas detak jantung secara keseluruhan dalam jangka menengah hingga panjang. Nilai SDNN dipengaruhi oleh interaksi dinamis antara sistem saraf simpatis (yang mempercepat detak jantung saat aktif/stres) dan sistem saraf parasimpatis (yang memperlambat detak jantung saat istirahat). Pada kondisi tubuh yang sehat, nilai SDNN akan **tinggi**, menandakan jantung memiliki kemampuan adaptasi yang baik terhadap perubahan kondisi tubuh. Sebaliknya, nilai SDNN yang **rendah** menunjukkan ritme jantung yang kaku dan kurang adaptif, yang sering kali menjadi indikator klinis adanya disfungsi otonom atau penyakit jantung koroner.

### C. RMSSD (*Root Mean Square of Successive Differences*)
- **Definisi:** RMSSD diperoleh dengan menghitung selisih waktu antara dua interval RR yang bersebelahan, mengkuadratkan selisih tersebut, mencari nilai rata-ratanya dalam satu jendela waktu, dan diakhiri dengan menarik akar kuadrat dari hasil rata-rata tersebut. Secara sederhana, RMSSD mengukur perubahan drastis jeda detak jantung dari satu denyut ke denyut berikutnya.
- **Peran klinis:** RMSSD adalah parameter utama yang sangat sensitif untuk mengukur aktivitas **sistem saraf parasimpatis** (regulasi jantung jangka pendek). Saraf parasimpatis bertanggung jawab untuk memperlambat laju jantung dan menjaga stabilitasnya. Karena RMSSD fokus pada perbedaan cepat dari denyut ke denyut, metrik ini sangat efektif untuk mendeteksi ketidakteraturan ritme yang terjadi secara mendadak. Pada pasien dengan aritmia jenis *Atrial Fibrillation* (AFib) atau kontraksi prematur (PVC), jeda denyutan akan berubah sangat kacau dan tiba-tiba. Hal ini menyebabkan nilai RMSSD menyimpang secara signifikan dibandingkan dengan kondisi normal, menjadikannya fitur pembeda yang sangat kuat bagi model klasifikasi.

---

## 5. PENGUATAN PRINSIP FUSI MULTIMODAL MENGGUNAKAN EARLY FUSION
*Bagian ini dapat disisipkan pada Sub-bab **3.6.6 D** atau **E (Ekstraksi Fitur)** untuk memperkuat argumen pemilihan early fusion.*

### Penguatan Prinsip Penggabungan Fusi Multimodal (Early Fusion)
Penelitian ini menerapkan metode *early fusion* (fusi tingkat fitur/ *feature-level fusion*) untuk mengintegrasikan informasi fisiologis dari dua sensor yang berbeda, yaitu sinyal elektrik dari sensor ECG (AD8232) dan sinyal optik dari sensor PPG (MAX30102). Pemilihan metode *early fusion* didasarkan pada argumen ilmiah dan teknis berikut:

1. **Konsep Penyatuan Vektor Fitur:**
   Dalam skema *early fusion*, integrasi data dilakukan pada tahap awal sebelum proses klasifikasi oleh model dijalankan. Sinyal mentah dari ECG dan PPG diproses secara paralel untuk mendeteksi puncak gelombang masing-masing, kemudian diekstraksi menjadi fitur-fitur numerik. Fitur-fitur tersebut kemudian digabungkan (*concatenated*) secara langsung menjadi satu vektor fitur tunggal. Representasi penggabungan ini dapat dituliskan sebagai:
   $$\mathbf{X}_{\text{fusi}} = [BPM_{\text{ECG}}, MeanRR_{\text{ECG}}, SDNN_{\text{ECG}}, RMSSD_{\text{ECG}}, PulseInterval_{\text{PPG}}, Amplitude_{\text{PPG}}]$$
   Satu vektor gabungan inilah yang dikirim sebagai baris input tunggal ke model LightGBM untuk proses inferensi.
2. **Kelebihan Sisi Fisiologis (Mempelajari Hubungan Listrik-Hemodinamik):**
   Secara fisiologis, aktivitas listrik jantung (ECG) merupakan pemicu langsung dari kontraksi mekanis otot jantung yang memompa darah ke seluruh tubuh, yang kemudian terdeteksi sebagai gelombang nadi pada pembuluh darah perifer (PPG). Dengan menggabungkan fitur dari kedua domain ini ke dalam satu vektor input sebelum klasifikasi, model LightGBM dapat secara aktif mempelajari pola korelasi silang (*cross-correlation*) dan hubungan sebab-akibat antara sinyal listrik dan respons aliran darah. Informasi interaksi ini akan hilang jika kita menggunakan metode *late fusion* (yang mengklasifikasikan ECG dan PPG secara terpisah terlebih dahulu baru menggabungkan keputusan akhirnya).
3. **Efisiensi Komputasi pada Perangkat Tertanam (TinyML):**
   Mikrokontroler ESP32 memiliki keterbatasan memori dan daya komputasi. Metode *early fusion* menyederhanakan arsitektur sistem karena hanya memerlukan satu model klasifikasi LightGBM yang berjalan di memori ESP32. Dengan menyatukan fitur menjadi satu vektor tabular, model LightGBM dapat melakukan klasifikasi dengan sangat cepat (hanya berupa traversal pohon keputusan tunggal) dibandingkan jika harus menjalankan dua model klasifikasi terpisah untuk ECG dan PPG secara paralel (*late fusion*). Hal ini meminimalkan penggunaan RAM dan menghemat daya baterai perangkat portabel.
4. **Toleransi Gangguan (*Robustness*):**
   Penggabungan dua modalitas sensor dalam satu vektor fitur memberikan ketahanan ekstra bagi sistem. Jika salah satu sensor mengalami gangguan akibat gerakan tubuh (*motion artifact*) atau pergeseran elektroda, model LightGBM tetap dapat memberikan prediksi klasifikasi yang andal karena masih mendapatkan informasi penyeimbang dari fitur sensor lainnya yang saling melengkapi di dalam satu vektor fitur yang sama.
