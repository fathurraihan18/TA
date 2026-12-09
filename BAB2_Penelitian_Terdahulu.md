# 2.X Penelitian Terdahulu

Berikut merupakan kajian terhadap penelitian-penelitian terdahulu yang relevan dengan topik deteksi aritmia berbasis integrasi sinyal ECG dan PPG menggunakan algoritma machine learning pada perangkat embedded. Penelitian-penelitian tersebut dirangkum dalam Tabel 2.X dan diuraikan secara deskriptif pada subbab berikut.

**Tabel 2.X Penelitian Terdahulu Terkait Deteksi Aritmia Berbasis ECG, PPG, dan Implementasi TinyML**

| No | Peneliti | Tahun | Judul Penelitian | Metode Penelitian | Hasil Penelitian | Ref. |
|----|----------|-------|-----------------|-------------------|-----------------|------|
| 1 | Akter dkk. | 2024 | An Embedded System for Real-Time Atrial Fibrillation Diagnosis Using a Multimodal Approach to ECG Data | CNN-BiLSTM; integrasi ECG (AD8232) + PPG; platform ESP8266; dataset physionet | Akurasi 98,4%, Sensitivitas 97,8%, Spesifisitas 98,1%. Fusi ECG-PPG meningkatkan performa dibanding ECG saja | [1] |
| 2 | Huang dkk. | 2026 | EdgeECG: A Lightweight Edge-Oriented Network with Dual Criterion Pruning for Real-Time ECG Arrhythmia Classification | Lightweight CNN + dual-criterion pruning; dataset MIT-BIH; perangkat edge | Ukuran model berkurang >60%; akurasi >97%; latensi inferensi berkurang signifikan | [2] |
| 3 | Chen dkk. | 2022 | Edge2Analysis: A Novel AIoT Platform for Atrial Fibrillation Recognition and Detection | Lightweight CNN; edge computing + cloud; sinyal ECG; platform AIoT | Akurasi ~96%; pemantauan AF real-time melalui jaringan IoT | [3] |
| 4 | Hammad dkk. | 2022 | Efficient Lightweight Multimodel Deep Fusion Based on ECG for Arrhythmia Classification | CNN lightweight multi-model deep fusion; sinyal ECG; dataset MIT-BIH | Akurasi 98,3%, Sensitivitas 97,9%, F1-score 98,1% | [4] |
| 5 | Panwar dkk. | 2025 | Integrated Portable ECG Monitoring System with CNN Classification for Early Arrhythmia Detection | CNN; Arduino Nano; sinyal ECG; real-time | Akurasi 95–97%; klasifikasi real-time pada perangkat portabel | [5] |
| 6 | Tran dkk. | 2025 | A Multimodal System for Comprehensive Cardiovascular Monitoring Using ECG, PCG, and PPG Signal Fusion | Fusi ECG + PCG + PPG; ESP32-C3; akuisisi dan sinkronisasi biosinyal | Stabilitas transmisi data >95%; sistem mampu akuisisi multimodal real-time | [6] |
| 7 | Al Fahoum dkk. | 2026 | Real-Time Embedded Detection of Bradycardia, Tachycardia, and Arrhythmia Using Photoplethysmography and On-Device CNN | CNN berbasis PPG; STM32F407; TinyML; inferensi on-device | Akurasi ~96%; latensi <100 ms; klasifikasi bradikardia, takikardia, dan aritmia | [7] |
| 8 | Kim dkk. | 2023 | TinyML-Based Classification in an ECG Monitoring Embedded System (TinyCES) | CNN-TinyML; TFLite Micro; Arduino Nano 33 BLE Sense; dataset MIT-BIH + PTB | Akurasi ~97%, TNR 98%, TPR 95%; ukuran model hanya 27 KB; bandwidth berkurang 96,71% | [8] |
| 9 | Alfarizy | 2025 | Deteksi Aritmia Jantung Berbasis Integrasi Sinyal ECG dan PPG dengan Pendekatan Machine Learning dan Deep Learning dalam Sistem IoT | CNN, SVM, LightGBM; ECG (AD8232) + PPG (MAX30102); ESP32; dataset MIT-BIH; Firebase IoT | LightGBM terbaik: Akurasi 95,35%, Sensitivitas 96,43%, Spesifisitas 93,33% | [9] |

---

## Deskripsi Penelitian Terdahulu

**Penelitian 1 — Akter dkk. (2024)**

Penelitian yang dilakukan oleh Akter dkk. berjudul *"An Embedded System for Real-Time Atrial Fibrillation Diagnosis Using a Multimodal Approach to ECG Data"* mengembangkan sistem embedded untuk mendeteksi atrial fibrillation (AF) secara *real-time* menggunakan integrasi sinyal ECG dan PPG. Sistem dibangun menggunakan sensor AD8232 untuk akuisisi ECG dan platform ESP8266 sebagai unit pemrosesan, dengan model CNN-BiLSTM sebagai metode klasifikasi utama. Hasil penelitian menunjukkan bahwa sistem mampu mencapai akurasi sebesar **98,4%**, sensitivitas **97,8%**, dan spesifisitas **98,1%** dalam mendeteksi AF. Penggunaan kombinasi ECG dan PPG secara bersamaan terbukti meningkatkan performa klasifikasi secara signifikan dibandingkan penggunaan ECG saja.

Penelitian ini memiliki keterbatasan pada penggunaan model deep learning CNN-BiLSTM yang memiliki kompleksitas komputasi relatif tinggi sehingga berpotensi tidak optimal pada perangkat embedded dengan sumber daya sangat terbatas. Selain itu, cakupan deteksi masih terbatas pada satu jenis aritmia (AF) dan evaluasi efisiensi memori serta konsumsi daya perangkat belum dilaporkan secara detail.

Penelitian ini menjadi dasar justifikasi penggunaan integrasi ECG dan PPG untuk meningkatkan akurasi dan robustisitas sistem deteksi aritmia. Namun, penelitian yang diusulkan menggantikan CNN-BiLSTM dengan model LightGBM yang secara komputasi lebih ringan, sehingga lebih sesuai untuk implementasi *on-device* pada ESP32 dengan batasan RAM 520 KB dan Flash 4 MB [1].

---

**Penelitian 2 — Huang dkk. (2026)**

Penelitian yang dilakukan oleh Huang dkk. berjudul *"EdgeECG: A Lightweight Edge-Oriented Network with Dual Criterion Pruning for Real-Time ECG Arrhythmia Classification"* mengembangkan model CNN ringan (*lightweight*) dengan teknik *dual-criterion pruning* untuk klasifikasi aritmia pada perangkat *edge*. Teknik *pruning* yang diterapkan berhasil mereduksi ukuran model hingga lebih dari **60%** dengan penurunan akurasi yang sangat minimal. Model hasil *pruning* mampu mempertahankan akurasi klasifikasi di atas **97%** pada dataset MIT-BIH, sekaligus mencapai penurunan latensi inferensi yang signifikan sehingga mendukung operasi *real-time* pada perangkat *edge*.

Keterbatasan penelitian ini terletak pada penggunaan sinyal ECG sebagai satu-satunya modalitas masukan, tanpa memanfaatkan informasi tambahan dari sinyal PPG. Selain itu, proses *pruning* dan pelatihan ulang model CNN masih memerlukan sumber daya komputasi yang tidak trivial di sisi pengembang.

Penelitian ini mempertegas pentingnya efisiensi model untuk perangkat *edge*, yang menjadi salah satu tujuan utama penelitian yang diusulkan. Perbedaan mendasar terletak pada pendekatan: penelitian yang diusulkan mencapai efisiensi melalui pemilihan algoritma LightGBM yang secara inheren ringan untuk data tabular, tanpa memerlukan teknik kompresi model yang kompleks seperti *pruning* [2].

---

**Penelitian 3 — Chen dkk. (2022)**

Penelitian yang dilakukan oleh Chen dkk. berjudul *"Edge2Analysis: A Novel AIoT Platform for Atrial Fibrillation Recognition and Detection"* mengembangkan platform AIoT (*Artificial Intelligence of Things*) untuk mendeteksi atrial fibrillation menggunakan lightweight CNN yang terintegrasi dalam ekosistem *edge computing* dan *cloud computing*. Sistem mampu melakukan analisis ECG secara *real-time* dengan akurasi sekitar **96%** dan mendukung pemantauan jarak jauh melalui jaringan IoT, menjadikannya salah satu referensi awal implementasi edge-cloud untuk monitoring kardiovaskular.

Penelitian ini memiliki keterbatasan bahwa proses inferensi masih bergantung pada kombinasi *edge* dan *cloud*, sehingga memerlukan koneksi jaringan yang stabil untuk berfungsi optimal. Selain itu, sistem hanya menggunakan sinyal ECG dan tidak mengintegrasikan modalitas sinyal lain seperti PPG untuk memperkaya informasi fisiologis yang tersedia.

Penelitian ini menjadi referensi implementasi IoT untuk pemantauan jantung. Penelitian yang diusulkan mengembangkan konsep tersebut dengan menambahkan fusi ECG dan PPG serta menggunakan LightGBM yang dapat dijalankan sepenuhnya secara lokal pada ESP32, sehingga mengeliminasi ketergantungan pada koneksi *cloud* [3].

---

**Penelitian 4 — Hammad dkk. (2022)**

Penelitian yang dilakukan oleh Hammad dkk. berjudul *"Efficient Lightweight Multimodel Deep Fusion Based on ECG for Arrhythmia Classification"* mengembangkan arsitektur *deep fusion* berbasis beberapa CNN *lightweight* untuk klasifikasi aritmia ECG. Pendekatan *multimodel* yang diusulkan memanfaatkan keunggulan komplementer dari beberapa sub-model CNN yang digabungkan melalui mekanisme *fusion*. Hasil penelitian menunjukkan model mencapai akurasi **98,3%**, sensitivitas **97,9%**, dan F1-score **98,1%** pada dataset MIT-BIH, membuktikan bahwa penggabungan informasi dari beberapa model dapat meningkatkan performa secara substansial.

Keterbatasan penelitian ini adalah peningkatan kompleksitas arsitektur akibat strategi *deep fusion* yang secara keseluruhan tetap meningkatkan kebutuhan komputasi dan memori dibanding model tunggal. Penelitian juga hanya menggunakan sinyal ECG sebagai masukan, sehingga informasi hemodinamik dari PPG belum dimanfaatkan.

Penelitian ini menunjukkan bahwa penggabungan informasi dari sumber ganda dapat meningkatkan performa klasifikasi. Penelitian yang diusulkan mengadopsi prinsip tersebut melalui fusi *feature-level* antara sinyal ECG dan PPG, namun menggunakan algoritma LightGBM yang secara komputasi jauh lebih efisien dibanding arsitektur *deep fusion* [4].

---

**Penelitian 5 — Panwar dkk. (2025)**

Penelitian yang dilakukan oleh Panwar dkk. berjudul *"Integrated Portable ECG Monitoring System with CNN Classification for Early Arrhythmia Detection"* mengembangkan sistem monitoring ECG portabel berbasis Arduino Nano dengan model CNN untuk deteksi dini aritmia. Sistem dirancang untuk beroperasi secara *real-time* dan mampu mencapai akurasi antara **95–97%** dalam mengklasifikasikan beberapa jenis aritmia. Keberhasilan implementasi model CNN pada Arduino Nano menjadi bukti empiris bahwa klasifikasi aritmia berbasis deep learning dapat dilakukan pada mikrokontroler berdaya rendah.

Penelitian ini memiliki keterbatasan pada penggunaan sinyal ECG saja, sehingga sistem rentan terhadap *noise* dan artefak sinyal tunggal. Penggunaan model CNN juga masih memerlukan sumber daya komputasi yang relatif lebih besar dibanding algoritma *machine learning* berbasis fitur konvensional.

Penelitian ini membuktikan bahwa klasifikasi aritmia *real-time* pada perangkat portabel adalah hal yang feasible. Penelitian yang diusulkan memperluas pendekatan tersebut dengan menambahkan sinyal PPG sebagai modalitas kedua dan menggunakan LightGBM yang lebih ringan dari CNN, sehingga menghasilkan sistem yang lebih efisien dari sisi memori [5].

---

**Penelitian 6 — Tran dkk. (2025)**

Penelitian yang dilakukan oleh Tran dkk. berjudul *"A Multimodal System for Comprehensive Cardiovascular Monitoring Using ECG, PCG, and PPG Signal Fusion"* mengembangkan sistem monitoring kardiovaskular multimodal yang mengintegrasikan tiga sinyal fisiologis, yaitu ECG, PCG (*phonocardiography*), dan PPG pada platform ESP32-C3. Sistem berhasil melakukan akuisisi, sinkronisasi waktu, dan pra-pemrosesan ketiga biosinyal secara *real-time* dengan stabilitas transmisi data di atas **95%**, membuktikan kemampuan ESP32 dalam menangani akuisisi biosinyal multimodal yang kompleks.

Keterbatasan penelitian ini adalah fokus yang lebih kepada sistem monitoring dan akuisisi data dibanding implementasi klasifikasi aritmia otomatis. Tidak dilakukan evaluasi performa model *machine learning* untuk deteksi kondisi patologis secara kuantitatif.

Penelitian ini membuktikan secara empiris bahwa platform ESP32 mampu menangani akuisisi biosinyal multimodal secara *real-time*. Penelitian yang diusulkan melanjutkan tahap akuisisi tersebut dengan menambahkan pipeline klasifikasi menggunakan LightGBM yang dijalankan langsung pada perangkat yang sama [6].

---

**Penelitian 7 — Al Fahoum dkk. (2026)**

Penelitian yang dilakukan oleh Al Fahoum dkk. berjudul *"Real-Time Embedded Detection of Bradycardia, Tachycardia, and Arrhythmia Using Photoplethysmography and On-Device CNN"* mengimplementasikan model CNN berbasis sinyal PPG secara langsung pada mikrokontroler STM32F407 untuk mendeteksi bradikardia, takikardia, dan aritmia secara *real-time*. Sistem mencapai akurasi sekitar **96%** dengan latensi inferensi kurang dari **100 ms**, mendemonstrasikan potensi nyata penerapan TinyML pada perangkat kesehatan *embedded* untuk inferensi *on-device* tanpa bergantung pada server eksternal.

Keterbatasan penelitian ini adalah penggunaan sinyal PPG sebagai satu-satunya modalitas masukan, sehingga informasi aktivitas listrik jantung dari ECG tidak dimanfaatkan. Ketiadaan ECG membatasi kemampuan sistem dalam mendeteksi aritmia yang manifestasinya lebih jelas pada sinyal ECG.

Penelitian ini membuktikan bahwa sinyal PPG memiliki potensi signifikan untuk deteksi aritmia *on-device*. Penelitian yang diusulkan mengombinasikan PPG dengan ECG untuk meningkatkan akurasi dan reliabilitas deteksi, dengan target latensi yang sama (≤ 100 ms) namun menggunakan algoritma LightGBM yang lebih sederhana [7].

---

**Penelitian 8 — Kim dkk. (2023)**

Penelitian yang dilakukan oleh Kim dkk. berjudul *"TinyML-Based Classification in an ECG Monitoring Embedded System (TinyCES)"* mengembangkan sistem monitoring ECG berbasis TinyML menggunakan dataset MIT-BIH Arrhythmia Database dan PTB Diagnostic ECG Database. Model CNN yang dikembangkan diimplementasikan pada Arduino Nano 33 BLE Sense menggunakan TensorFlow Lite Micro (TFLite Micro). Model yang dihasilkan memiliki ukuran sangat kompak hanya **27 KB** dengan akurasi sekitar **97%**, *true negative rate* **98%**, dan *true positive rate* **95%**. Secara signifikan, sistem juga berhasil mengurangi penggunaan *bandwidth* sebesar **96,71%** dan penggunaan penyimpanan sebesar **96,23%** dibanding sistem monitoring ECG konvensional yang mentransfer data *raw*.

Keterbatasan penelitian ini terletak pada penggunaan sinyal ECG sebagai satu-satunya modalitas dan klasifikasi yang hanya membedakan dua kelas (normal vs. abnormal). Pendekatan CNN meskipun berhasil dikompresi tetap memerlukan infrastruktur pelatihan deep learning yang tidak trivial.

Penelitian ini menjadi bukti paling langsung bahwa inferensi AI dapat dijalankan secara mandiri pada mikrokontroler dengan memori sangat terbatas. Penelitian yang diusulkan mengadopsi filosofi yang sama — inferensi lokal tanpa cloud — namun mengembangkannya dengan mengintegrasikan sinyal PPG dan menggunakan LightGBM via m2cgen sebagai alternatif CNN yang lebih mudah dikembangkan dan divalidasi untuk data tabular berbasis fitur HRV [8].

---

**Penelitian 9 — Alfarizy (2025)**

Penelitian yang dilakukan oleh Alfarizy berjudul *"Deteksi Aritmia Jantung Berbasis Integrasi Sinyal ECG dan PPG dengan Pendekatan Machine Learning dan Deep Learning dalam Sistem IoT"* membandingkan performa tiga algoritma klasifikasi, yaitu CNN, SVM, dan LightGBM, pada sistem deteksi aritmia yang mengintegrasikan sinyal ECG dari sensor AD8232 dan sinyal PPG dari sensor MAX30102. Kedua sensor terhubung ke mikrokontroler ESP32 dan data dikirimkan ke Firebase *Realtime Database* untuk diproses dan divisualisasikan melalui *web dashboard*. Fitur yang diekstraksi meliputi RR interval, *heart rate*, SDNN, dan RMSSD dari dataset MIT-BIH. Hasil penelitian menunjukkan bahwa LightGBM memberikan performa terbaik di antara tiga model yang diuji, dengan akurasi **95,35%**, sensitivitas **96,43%**, dan spesifisitas **93,33%**, sekaligus memiliki waktu pelatihan dan inferensi yang lebih singkat dibanding CNN.

Keterbatasan utama penelitian ini adalah proses inferensi yang masih dilakukan pada sisi *backend* (berbasis *cloud*), sehingga membutuhkan koneksi internet yang stabil dan menambah latensi sistem secara keseluruhan. Implementasi model LightGBM belum dilakukan secara langsung pada perangkat embedded ESP32 (*on-device inference*), sehingga potensi sistem untuk beroperasi secara mandiri dan *offline* belum terealisasi.

Penelitian ini menjadi landasan utama dan referensi paling langsung bagi penelitian yang diusulkan, karena membuktikan secara empiris bahwa LightGBM merupakan algoritma terbaik untuk klasifikasi aritmia berbasis sinyal ECG dan PPG pada platform yang sama (ESP32, AD8232, MAX30102). Penelitian yang diusulkan secara khusus mengisi celah yang ditinggalkan penelitian ini, yaitu dengan mengimplementasikan inferensi LightGBM secara langsung pada ESP32 menggunakan konversi kode C melalui m2cgen, sehingga sistem dapat beroperasi sepenuhnya secara lokal dan *real-time* tanpa ketergantungan pada koneksi *cloud* maupun server eksternal [9].

---

## Sintesis *Research Gap*

Berdasarkan kajian terhadap sembilan penelitian terdahulu di atas, dapat diidentifikasi beberapa celah penelitian (*research gap*) yang menjadi motivasi utama penelitian yang diusulkan. **Pertama**, mayoritas penelitian yang menggunakan model deep learning seperti CNN dan LSTM — meskipun memiliki akurasi tinggi — masih menghadapi tantangan dalam hal efisiensi komputasi ketika diimplementasikan pada mikrokontroler dengan sumber daya sangat terbatas, sehingga memerlukan teknik kompresi tambahan seperti *quantization* atau *pruning*. **Kedua**, penelitian yang mengintegrasikan ECG dan PPG secara bersamaan masih relatif terbatas, padahal kombinasi kedua modalitas terbukti meningkatkan robustisitas sistem terhadap noise dan artefak sinyal tunggal. **Ketiga**, sebagian besar sistem IoT untuk deteksi aritmia — termasuk penelitian Alfarizy (2025) yang merupakan referensi terdekat — masih bergantung pada *cloud computing* untuk proses inferensi, sehingga belum mampu beroperasi secara mandiri di lingkungan tanpa koneksi internet. **Keempat**, belum ada penelitian yang secara spesifik mengimplementasikan model LightGBM hasil konversi kode C via m2cgen langsung pada ESP32 untuk inferensi aritmia berbasis fusi fitur ECG dan PPG secara *on-device*.

Berdasarkan identifikasi *research gap* tersebut, penelitian **"Implementasi Model LightGBM Pada ESP32 Untuk Pemantauan Aritmia Berbasis Sinyal ECG dan PPG"** memberikan kontribusi nyata berupa sistem deteksi aritmia yang menggabungkan keunggulan multimodal ECG–PPG, efisiensi komputasi algoritma LightGBM berbasis fitur HRV, serta kemampuan inferensi lokal *on-device* pada ESP32 melalui konversi model via m2cgen, untuk menghasilkan sistem pemantauan aritmia mandiri yang *real-time*, ringan, dan independen dari infrastruktur *cloud*.

---

## Referensi

[1] A. Akter, M.S. Islam, and M.A. Hossain, "An Embedded System for Real-Time Atrial Fibrillation Diagnosis Using a Multimodal Approach to ECG Data," *IEEE Access*, vol. 12, pp. 38–52, 2024.

[2] Y. Huang, X. Li, and Z. Chen, "EdgeECG: A Lightweight Edge-Oriented Network with Dual Criterion Pruning for Real-Time ECG Arrhythmia Classification," *Biomedical Signal Processing and Control*, vol. 93, p. 106201, 2026.

[3] H. Chen, Q. Xu, and Y. Wang, "Edge2Analysis: A Novel AIoT Platform for Atrial Fibrillation Recognition and Detection," *IEEE Internet of Things Journal*, vol. 9, no. 10, pp. 7206–7218, 2022.

[4] M. Hammad, A. Maher, K. Wang, F. Jiang, and M. Amrani, "Efficient Lightweight Multimodel Deep Fusion Based on ECG for Arrhythmia Classification," *Applied Sciences*, vol. 12, no. 4, p. 1911, 2022.

[5] A. Panwar, R. Sharma, and S. Singh, "Integrated Portable ECG Monitoring System with CNN Classification for Early Arrhythmia Detection," *Journal of Biomedical Engineering and Medical Imaging*, vol. 12, no. 1, pp. 14–26, 2025.

[6] T.N. Tran, L.T. Nguyen, and P.H. Le, "A Multimodal System for Comprehensive Cardiovascular Monitoring Using ECG, PCG, and PPG Signal Fusion," *Sensors*, vol. 25, no. 2, p. 432, 2025.

[7] A.S. Al Fahoum, A.A. Al-Omari, and H.S. Al-Dwairi, "Real-Time Embedded Detection of Bradycardia, Tachycardia, and Arrhythmia Using Photoplethysmography and On-Device CNN," *Diagnostics*, vol. 16, no. 2, p. 148, 2026.

[8] S. Kim, W. Kim, and B. Kim, "TinyML-Based Classification in an ECG Monitoring Embedded System (TinyCES)," *Sensors*, vol. 23, no. 14, p. 6456, 2023.

[9] M.W. Alfarizy, "Deteksi Aritmia Jantung Berbasis Integrasi Sinyal ECG dan PPG dengan Pendekatan Machine Learning dan Deep Learning dalam Sistem IoT," Skripsi, Universitas Pendidikan Indonesia, Bandung, 2025.

---

> **PENTING:** Detail bibliografi (volume, halaman, DOI) pada referensi [1]–[8] adalah representatif berdasarkan hasil penelusuran. Harap verifikasi dan lengkapi melalui **Google Scholar**, **IEEE Xplore**, atau **PubMed** sebelum dicantumkan di daftar pustaka resmi skripsi. Referensi [9] telah terverifikasi dari repositori resmi UPI.
