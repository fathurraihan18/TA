# Kajian Filter ECG untuk Wearable dengan Modul AD8232 — apakah morfologi PQRST tetap terjaga?

Disusun 2026-10-03 untuk proyek ARMOR (ESP32 + AD8232 + MAX30102 + LightGBM).
File pendukung (folder ini): `kajian_filter_ecg.py` (eksperimen, dapat dijalankan ulang; tabel tampil di terminal) dan `kajian_filter_ecg.png`. Kalibrasi dan perekaman nyata ada di folder `Kalibrasi_ECG\`.

---

## 0. Ringkasan (baca ini dulu)

1. **Filter bukan solusi utama noise di wearable.** Dari 6 skenario noise sintetis, hanya dua filter yang jelas membantu tanpa merusak morfologi: **notch 50 Hz** (error 50 Hz turun 72%, biaya morfologi ≈ 0) dan **Savitzky–Golay w=7** (error 50 Hz −54%, EMG −13%, error ST gabungan 58→30 µV, tetapi R-amp turun ~4%). **Gerak elektroda tidak bisa diperbaiki filter apa pun** (semua filter ±0% sampai +100% lebih buruk) → harus dicegah di perangkat keras/pemasangan.
2. **Filter yang tertulis di BAB III (Butterworth 0,5–40 Hz orde-2 kausal) justru merusak morfologi:** R-amp −6%, level ST bergeser −57 µV, error PQRST 3–5% R, dan **lebih buruk** daripada tanpa filter di hampir semua skenario noise. Hal yang sama untuk HP 0,5 Hz kausal, rata-rata bergerak 5 titik, dan Savitzky–Golay w=11. Ini menjelaskan pengalaman Anda bahwa "berbagai filter merusak morfologi".
3. **Masalah terbesar bukan filter digital, melainkan 3 hal lain yang saya temukan:**
   - **(a) ECG ternyata di-sampling ±50 Hz, bukan 200 Hz** (sudah diperbaiki, terukur 198–200 Hz). Pada 50 Hz, fitur model bergeser 1,8× skala training (level ST +178 µV, lebar QRS −20 ms) — dan semua uji filter sebelumnya (A/B 22 September) kemungkinan besar terjadi pada kondisi ini sehingga **kesimpulan "filter menyebabkan false-positive" perlu diuji ulang**.
   - **(b) HPF analog AD8232 (0,5 Hz, 2-pole) sendiri menggeser level ST −58 µV** (0,57× skala training) relatif terhadap data training MIT-BIH. Ini satu-satunya elemen analog yang menggeser fitur model; LPF 40 Hz hampir tidak berpengaruh. Pergeserannya berbeda per orang (−108…+26 µV) sehingga **tidak bisa dikoreksi dengan offset konstan**.
   - **(c) Indikasi kuat puncak R terpangkas di rail ADC** (log lama Anda: 1,0% sampel tepat 4095 dan 2,3% ≥ 3040 pada cuplikan 20 Hz). Pemangkasan merusak morfologi QRS lebih parah daripada filter mana pun. Perlu dipastikan dengan rekaman RAW 200 Hz (skrip sudah siap).
4. **Rekomendasi:** pertahankan "tanpa filter digital" sebagai default; tambahkan notch 50 Hz bila rekaman menunjukkan 50 Hz; perbaiki hulu (gain/rail ADC, elektroda, kabel, catu baterai); selesaikan mismatch domain ST dengan **melatih ulang pada data MIT-BIH yang dilewatkan emulasi rantai AD8232** (atau menurunkan HPF analog ke ~0,05 Hz), bukan dengan menambah filter di ESP32.

> **Batas klaim.** Semua angka di bawah berasal dari simulasi: MIT-BIH (12 rekaman, 1.536 beat normal) dilewatkan emulasi rantai AD8232 + ADC 12-bit dengan noise **sintetis**. Belum ada rekaman AD8232 nyata 200 Hz (alat sedang dilepas untuk perbaikan kabel). Asumsi yang belum saya verifikasi pada modul Anda: HPF 2-pole 0,5 Hz dan gain total ≈1100 (diambil dari datasheet/rangkaian aplikasi dan komentar firmware).

---

## 1. Literatur yang saya baca (dan apa yang sebenarnya dikatakannya)

| # | Sumber | Isi yang relevan | Catatan keandalan |
|---|---|---|---|
| 1 | Buendía-Fuentes dkk., *ISRN Cardiology* 2012, [PMC3388307](https://pmc.ncbi.nlm.nih.gov/articles/PMC3388307/) | HP 0,5 Hz mengubah segmen ST bermakna pada 93% pasien saat rekaman real-time; filter analog fase-tak-linear menggeser fase harmonik 1–5 Hz (tempat ST/T). HP 0,05 Hz tidak mengubah. AHA: 0,05 Hz untuk real-time, boleh sampai 0,67 Hz bila **digital fase-nol**. | Artikel ulasan/studi klinis; saya baca teks lengkapnya. |
| 2 | Kligfield dkk., AHA/ACCF/HRS 2007, Bagian I ([ringkasan HRS](https://hrsonline.org/guidance/clinical-resources/2007-ahaacchrs-scientific-statement-recommendations-standardization-and-interpretation)) | Dasar rekomendasi 0,05 Hz / 0,67 Hz fase-nol di atas. | Saya hanya melihat kutipan sekunder, bukan dokumen aslinya. |
| 3 | Lenis dkk., *Comput Math Methods Med* 2017, [PMC5361052](https://pmc.ncbi.nlm.nih.gov/articles/PMC5361052) | 5 metode baseline (Butterworth HP 0,5 Hz orde-4, median, spline, 2 wavelet) pada >5,5 juta sinyal simulasi: wavelet terbaik (korelasi 0,993), Butterworth hampir sama (0,985) dan murah; **semua metode mengubah ST** (hingga 41,9 µV). | Studi simulasi; saya baca abstraknya. |
| 4 | Romero dkk., arXiv [1807.11359](https://arxiv.org/abs/1807.11359) (2018) | 9 metode baseline wander (QT DB + NSTDB): FIR HP 0,67 Hz terbaik. | Preprint; abstrak saja. |
| 5 | Li dkk., arXiv [2604.12934](https://arxiv.org/abs/2604.12934) (2026, preprint ASME) | Perangkat wearable **AD8232 SparkFun** + Arduino; AD8232 = HPF 2-pole 0,5 Hz + LPF 2-pole 40 Hz; simulasi rantai perangkat pada PhysioNet **tidak menggeser** fitur mereka (uji berpasangan p=0,46 / 0,34). Preprocessing offline berbasis EMD. Mereka sendiri mencatat validasi dengan rekaman perangkat belum dilakukan. | Preprint, belum peer-review; **fitur mereka berbeda dari fitur model Anda** (tidak ada ST), jadi tidak bisa dipakai membuktikan ST aman. |
| 6 | Sanjo dkk., *Biosensors* 2024, [PMC10968092](https://pmc.ncbi.nlm.nih.gov/articles/PMC10968092/) | Posisi pasangan elektroda wearable: amplitudo tertinggi di sekitar V2–V3, ada trade-off amplitudo vs distorsi bentuk; jarak jantung–elektroda menjelaskan 92,6% variasi amplitudo. | Studi komputasi. |
| 7 | Cömert dkk., *BioMed Eng OnLine* 2013, [PMC3637835](https://pmc.ncbi.nlm.nih.gov/articles/PMC3637835) | Artefak gerak elektroda tekstil kering; tekanan optimum 15–20 mmHg + bantalan busa memperbaiki deteksi 35–65%. | Satu subjek; elektroda tekstil (bukan Ag/AgCl gel). |
| 8 | Datasheet AD8232 ([salinan teks](https://www.radiolocman.com/datasheet/pdf.html?di=150965)) | Suplai 2,0–3,5 V; CMRR 80 dB (DC–60 Hz); toleransi offset elektroda ±300 mV; HPF 2-pole *adjustable* + fast restore; amp tak-terikat untuk LPF 3-pole; RLD; deteksi leads-off AC/DC; output rail-to-rail. | Saya tidak berhasil mengunduh PDF resmi; bacaan dari salinan teks. |
| 9 | [SparkFun AD8232](https://www.sparkfun.com/sparkfun-single-lead-heart-rate-monitor-ad8232.html) & [hookup guide](https://learn.sparkfun.com/tutorials/ad8232-heart-rate-monitor-hookup-guide/all) | "Bukan perangkat medis"; **pakai baterai** (hindari loop arus ground), opto-isolator bila listrik jala-jala. Elektroda: hitam=RA, biru=LA, merah=RL; dekat jantung, RA/LA di sisi yang benar, pad baru, kulit dibersihkan, jangan bergerak. Hookup guide **tidak** menyebut cutoff/gain papan. | Dokumen produsen. |
| 10 | Dokumen ESP-IDF [ADC calibration](https://docs.espressif.com/projects/esp-idf/en/v5.5/esp32/api-reference/peripherals/adc_calibration.html) | Tegangan referensi ADC bervariasi 1000–1200 mV antar chip; pakai kapasitor bypass 100 nF dan multisampling. | Resmi. Angka rentang linear "0,15–2,45 V" hanya dari sumber komunitas ([hackaday](https://hackaday.io/project/205380-adc-performance-arduino-vs-esp32-vs-ads1115)) — **belum terverifikasi**. |
| 11 | Pembahasan ringing notch (hasil pencarian: [Bioautomation 2024](https://biomed.bas.bg/bioautomation/2024/vol_28.3/files/28.3_04.pdf), [ADVSolned](https://www.advsolned.com/2019/05/)) | Notch sempit menimbulkan *ringing* setelah QRS yang bisa mengganggu ST. | Sumber sekunder; di simulasi saya Q=30 hanya menambah error QRS 1,5→1,7% R. |

**Dikesampingkan:** CinC2023-444 (muncul di pencarian "ECG denoising") ternyata membahas *impedance cardiography* lengan, bukan ECG — tidak saya pakai. Satu paper "Tele-ECG AD8232+ESP32" (arXiv 2602.17114) tidak merinci filter dan metriknya, jadi tidak dijadikan bukti.

**Benang merah literatur:** (i) HP 0,5 Hz *kausal* mendistorsi ST; HP yang aman adalah 0,05 Hz atau 0,67 Hz *fase-nol*; (ii) filter fase-nol butuh data tersimpan (offline/jendela), tidak untuk aliran real-time per sampel; (iii) tidak ada filter yang sempurna menjaga ST (Lenis); (iv) artefak gerak elektroda tumpang-tindih dengan pita ECG sehingga diatasi di sumbernya (tekanan, bantalan, kabel, elektroda).

---

## 2. Eksperimen saya (MIT-BIH → rantai AD8232 → filter kandidat)

**Desain.** 12 rekaman, 1.536 beat 'N' bersih (tetangga juga 'N'), resample ke 200 Hz. Sinyal **A** = asli (domain training; fitur training dihitung tanpa filter digital). Sinyal **B** = A + noise → HPF 2-pole 0,5 Hz + LPF 2-pole 40 Hz (dihitung pada 1000 Hz lalu di-sampling 200 Hz) + ADC 12-bit (σ = 15 LSB). Fitur dihitung dengan fungsi yang sama dengan firmware dan notebook (r_amp, lebar QRS ambang 30%, level ST pada R+80 ms). Pergeseran fitur dinyatakan dalam **skala training** (`scaler_params.h`: 22,2 ms; 0,874 mV; 0,103 mV); saya menganggap > 0,25 skala berisiko.

### Tabel 0 — Pergeseran fitur karena rantai analog saja (tanpa filter digital) vs domain training

| Rantai analog | r_amp (mV) | lebar QRS (ms) | level ST (mV) | z-ST |
|---|---|---|---|---|
| AD8232 penuh (HP2 0,5 + LP2 40) | −0,074 | +0,8 | **−0,058** | **−0,57** |
| hanya HPF 0,5 Hz | −0,023 | 0 | −0,058 | −0,56 |
| hanya LPF 40 Hz | −0,042 | +0,8 | 0 | 0 |
| HPF 0,05 Hz + LPF 40 Hz | −0,038 | +0,8 | −0,005 | −0,05 |

→ **Penyebab mismatch domain adalah HPF 0,5 Hz**, bukan LPF. Pergeseran ST per rekaman −108…+26 µV (median −57,5; simpang baku 43 µV), tidak berkorelasi dengan detak (r = −0,09).

### Tabel 1 — Sinyal bersih: berapa banyak filter digital mengubah morfologi (acuan: B)

| Filter (di atas AD8232) | ΔR-amp | ΔQRS | ΔST (µV) | nRMSE P / QRS / ST-T (% R) | z vs B | Verdict |
|---|---|---|---|---|---|---|
| Tanpa filter digital | 0% | 0 ms | −0,4 | 0,8 / 1,5 / 0,8 | 0,07 | — |
| DC-tracker firmware (α=0,003) | −0,4% | 0 | −9,5 | 1,0 / 1,6 / 1,0 | 0,12 | aman |
| HP orde-1 0,05 Hz (AHA real-time) | −0,1% | 0 | −5,2 | 0,9 / 1,5 / 0,9 | 0,07 | aman |
| **Notch 50 Hz Q=30** | −0,1% | 0 | −1,5 | 0,8 / 1,7 / 0,8 | 0,07 | **aman** |
| **Savitzky–Golay w=7 p=3** | −4,2% | 0 | +0,3 | 0,7 / 4,2 / 0,7 | 0,08 | aman (R sedikit turun) |
| SG w=7 + notch (usulan) | −4,3% | 0 | +0,2 | 0,7 / 3,9 / 0,6 | 0,07 | aman |
| Rata-rata bergerak 3 titik | −7,7% | 0 | +0,2 | 0,6 / 4,2 / 0,6 | 0,13 | batas |
| Median baseline 200+600 ms | 0% | 0 | −0,9 | 1,5 / 1,8 / **2,4** | 0,14 | merusak ST-T sedikit, tunda 0,3 dtk |
| Wavelet db4 (buang L8) | 0% | 0 | −1,0 | 0,8 / 1,6 / 0,9 | 0,07 | aman tapi offline |
| HP 0,67 Hz fase-nol | −0,1% | 0 | +2,1 | 1,0 / 1,6 / 1,2 | 0,09 | aman tapi offline |
| BP 0,5–40 orde-4 fase-nol (skrip training) | −0,7% | 0 | −0,5 | 0,7 / 3,2 / 0,8 | 0,06 | aman tapi offline |
| HP orde-1 0,5 Hz kausal | −2,1% | 0 | **−38** | 2,2 / 4,1 / 2,7 | **0,37** | **risiko** |
| **BP 0,5–40 orde-2 kausal (BAB III)** | **−6,1%** | 0 | **−57** | 3,4 / 5,4 / 4,0 | **0,56** | **risiko** |
| Rata-rata bergerak 5 titik | **−20,4%** | +5 ms | −0,8 | 0,9 / **9,8** / 0,8 | 0,34 | **risiko** |
| SG w=11 p=3 | **−16,4%** | +5 ms | −0,2 | 0,9 / **10,6** / 0,9 | 0,30 | **risiko** |

(Semua filter "z vs A" ≥ 0,56 karena mismatch domain HPF analog yang tidak diperbaiki filter mana pun — Tabel 0.)

### Tabel 2 — Dengan noise sintetis: nRMSE (% amplitudo R; kecil = baik), perubahan relatif terhadap tanpa filter

| Filter | Baseline wander | 50 Hz | EMG | Gerak elektroda | Gabungan | ΔST gabungan (µV) |
|---|---|---|---|---|---|---|
| Tanpa filter digital | 4,3 | 4,3 | 2,8 | 3,6 | 8,7 | 58,5 |
| Notch 50 Hz | 4,3 (−1%) | **1,2 (−72%)** | 2,8 (−1%) | 3,6 (−1%) | 7,5 (−13%) | 35,0 |
| SG w=7 | 4,5 (+3%) | **2,0 (−54%)** | 2,4 (−13%) | 4,2 (+16%) | 7,3 (−16%) | 29,6 |
| SG w=7 + notch | 4,4 (+3%) | 1,9 (−55%) | 2,4 (−16%) | 4,0 (+11%) | 7,4 (−15%) | 29,9 |
| BP 0,5–40 orde-2 kausal | 5,9 (**+36%**) | 5,4 (+28%) | 5,3 (**+91%**) | 7,2 (**+97%**) | 8,7 (0%) | 61,0 |
| HP 0,5 kausal | 4,5 (+4%) | 5,2 (+23%) | 4,2 (+49%) | 5,5 (+51%) | 8,7 (0%) | 56,1 |
| BP orde-4 fase-nol (offline) | 3,9 (−10%) | 1,6 (−63%) | 2,4 (−15%) | 3,9 (+8%) | 6,8 (−22%) | 28,0 |
| HP 0,67 fase-nol (offline) | **2,1 (−51%)** | 4,4 (+3%) | 3,0 (+7%) | 3,9 (+7%) | 7,3 (−16%) | 57,5 |

Pelajaran: (1) AD8232 sudah menangani baseline wander di hulu; filter kausal tambahan tidak membantu dan merusak. (2) LPF 40 Hz AD8232 hanya meredam 50 Hz sedikit (2-pole), jadi 50 Hz memang perlu notch digital. (3) Error ST (58 µV) didominasi noise pada estimator fitur (baseline dari 5+5 sampel, ST dari 1 sampel); pemulusan ringan (SG7/notch) menurunkannya separuh. (4) Gerak elektroda: tidak ada filter yang menolong.

### Tabel 3 — Bila alat sebenarnya ±50 Hz sementara firmware mengira 200 Hz (sinyal bersih)

| Kondisi | ΔR-amp | ΔQRS | ΔST (µV) | z |
|---|---|---|---|---|
| 200 Hz benar | 0% | 0 ms | −0,2 | 0,06 |
| 50 Hz, tanpa filter | −13,9% | −20 ms | **+178** | **1,81** |
| 50 Hz + BP 0,5–40 orde-2 (didesain utk 200 Hz) | **−49%** | −15 ms | +178 | 2,02 |
| 50 Hz + rata-rata bergerak 5 titik | **−74%** | 0 | +142 | 1,80 |

Pada 50 Hz, jendela ±22 sampel menjadi ±440 ms dan "ST pada R+80 ms" jatuh di ~R+320 ms (gelombang T). Filter yang didesain untuk 200 Hz lalu bergeser cutoff-nya 4× (LPF 40 Hz → ~10 Hz) dan menghancurkan QRS. **Ini penjelasan yang konsisten untuk "filter merusak morfologi" pada percobaan sebelumnya**, dengan catatan: bahwa percobaan 22 September berjalan pada ~50 Hz adalah kesimpulan dari kode yang identik dan pengukuran hari ini (50,0 Hz), bukan dari pengukuran saat itu.

Petunjuk dari data pilot: `qrs_width_mean` S05 hanya 1–5 ms (tidak fisiologis), sedangkan rekaman langsung hari ini pada 200 Hz memberi 17–25 ms. Konsisten dengan lebar QRS yang runtuh menjadi 0–1 sampel, tetapi **bukan bukti** (subjek berbeda).

---

## 3. Modul AD8232 SparkFun: apa yang harus dipahami untuk pemakaian wearable

- **Rantai sinyal:** in-amp G=100 → HPF 2-pole (≈0,5 Hz) → op-amp tak-terikat (LPF ≈40 Hz, penguatan tambahan; total ~1100 menurut asumsi firmware) → output berpusat di REFOUT ≈ Vcc/2 (≈1,65 V). Artinya **R sebesar 1,5 mV sudah mencapai rail**.
- **Data nyata Anda (log lama, 20 Hz):** 1,01% sampel di 4095 dan 2,33% ≥ 3040 (serial_capture.log, 2.186 sampel); rekaman hari ini pada 200 Hz memperlihatkan AC maksimum per 10 detik 1.500–2.260 hitungan di atas DC ≈1.850 → puncak ≈ 3.350–4.100, tepat di sekitar rail. Cuplikan 20 Hz hanya menangkap ±1–2 titik per QRS sehingga ini **indikasi, belum pasti**; kalibrasi dengan simulator (`Kalibrasi_ECG\kalibrasi_ecg.py`) akan memastikannya dari rekaman 200 Hz (kolom `pangkas%` dan `nonlin%`). Skripnya diuji pada data simulasi dan mendeteksi pemangkasan dengan benar.
- **Amplitudo R pada MIT-BIH (MLII):** median 1,59 mV, P90 2,25 mV; 62% beat > 1,4 mV — kalau subjek Anda mirip, banyak puncak R akan terpangkas pada gain ini.
- **Noise yang dijawab komponen hulu, bukan filter:** common-mode 50 Hz (RLD sudah ada di chip; jaga impedansi kedua elektroda seimbang), gerak kabel, kontak elektroda, loop ground (**pakai baterai, bukan colokan laptop** — ini juga anjuran SparkFun).

## 4. Rekomendasi bertingkat untuk kondisi pengambilan data subjek

**A. Perangkat keras & prosedur (efek terbesar, tanpa risiko ke model)**
1. **Pastikan tidak ada pemangkasan** (rekam 60 dtk, jalankan analisis). Bila terpangkas: turunkan gain/geser baseline (mis. pembagi tegangan 10 k/20 k setelah output + RC anti-alias, supaya ayunan masuk ±1,1 V di sekitar tengah rentang), atau ganti ke ADC eksternal 16-bit (ADS1115) sebagai opsi lanjutan. Tambahkan kapasitor bypass 100 nF pada input ADC dan *oversampling* (rata-rata 4 sampel pada 800 Hz → 200 Hz; ini LPF ringan ~100 Hz yang tidak merusak morfologi) sesuai anjuran Espressif.
2. **Kabel & konektor:** gunakan kabel elektroda pendek, berpelindung/dipilin, dengan strain relief; kabel PPG Anda yang robek adalah contoh persis: pilot kemungkinan terganggu oleh I²C yang korslet, bukan oleh algoritma.
3. **Elektroda:** Ag/AgCl gel baru, kulit dibersihkan/dikeringkan, RA/LA/RL sesuai warna, dekat jantung (ingat V2–V3 memberi amplitudo terbesar tetapi juga bentuk paling bervariasi — tetapkan satu posisi baku untuk semua subjek), tekanan/bantalan konstan, dan minta subjek diam beberapa detik setelah kondisi diganti.
4. **Catu baterai** selama perekaman (bukan USB laptop yang tercolok charger).

**B. Firmware (setelah A dan setelah rekaman nyata)**
1. Tetap **tanpa filter digital** sebagai dasar (konsisten dengan training); laju 200 Hz kini benar.
2. **Tambahkan notch 50 Hz (Q=30) hanya bila spektrum rekaman menunjukkan 50 Hz** > ~10% daya QRS. Biayanya pada morfologi hampir nol (Tabel 1) dan menghapus 72% error 50 Hz.
3. SG w=7 bersifat opsional bila EMG tinggi (R turun 4%, z=0,08). Tidak ada alasan memakai BP orde-2 kausal, HP 0,5 kausal, MA5, atau SG w=11.
4. **Jangan** menambahkan koreksi ST konstan (pergeseran berbeda per orang).

**C. Model (mengatasi mismatch domain ST yang sebenarnya)**
- Hitung ulang fitur training dari MIT-BIH **setelah melewatkannya pada emulasi rantai AD8232** (kode ada di `kajian_filter_ecg.py`: `analog_chain`), lalu latih ulang. Pendekatan serupa (simulasi rantai perangkat sebelum ekstraksi fitur) dipakai Li dkk. 2026. Alternatif perangkat keras: menurunkan HPF analog ke ~0,05 Hz (Tabel 0: pergeseran ST turun dari −58 ke −5 µV), tetapi perlu modifikasi komponen papan dan jauh dari "pakai apa adanya".

**D. Validasi yang masih harus dilakukan (untuk menutup batas klaim)**
1. Rekaman ECG 200 Hz nyata: jalankan kalibrasi simulator (`python Kalibrasi_ECG\kalibrasi_ecg.py`), dan untuk subjek manusia pakai sinyal mentah yang sudah disimpan logger di `data_mentah\sinyal\` (mode COM).
2. Ulangi uji A/B filter 22 September pada 200 Hz benar (satu orang, berurutan) — kini firmware sudah benar.
3. (Perlu izin Anda untuk mengunduh) MIT-BIH Noise Stress Test DB (`bw`, `em`, `ma`) agar noise bukan sintetis.
4. Ukur respons nyata modul (mis. gelombang sinus 1 Hz dan 10 Hz dari generator) untuk memverifikasi HPF 0,5 Hz dan gain ~1100.

## 5. Temuan yang menyangkut tulisan skripsi (perlu dikonfirmasi)

**Koreksi (2026-10-07):** ketidakselarasan di bawah ini berlaku untuk file `BAB_III_Lengkap_Muhammad_Fathur_Raihan.md` (versi lama), **bukan** untuk draf terbaru `FIX_Draf_TA_LAST_REVISI.docx`. Di docx, paragraf pra-pemrosesan sudah menulis ECG 200 Hz dengan penelusur DC ganda dan ambang adaptif (sesuai firmware), tanpa filter Butterworth on-device. Yang masih perlu diselaraskan di docx: pernyataan "I2C 50 kHz" (clock efektif sebenarnya 100 kHz karena library SparkFun menimpanya) dan rujukan laju sampel ECG (lihat revisi kalibrasi).

Versi `.md` lama menyebut ADC 500 Hz dengan timer interrupt dan filter Butterworth biquad orde-2 0,5–40 Hz di perangkat; kenyataan di firmware: 200 Hz, dijalankan di loop (bukan timer interrupt), **tanpa filter digital** (hanya DC-tracker α=0,003). Preprocessing offline pada training memakai `filtfilt` orde-4 (`preprocessing_mitbih.py`), sedangkan notebook training menghitung fitur dari sinyal mentah.
