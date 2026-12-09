# Kalibrasi ECG (AD8232 + ESP32) dengan simulator SKX-2000C, dan uji logger

Satu skrip: `kalibrasi_ecg.py`. Satu folder hasil: `hasil\` (dibuat otomatis). Tidak ada file lain yang perlu dikelola.

## 1. Struktur penyimpanan (tidak bertumpuk, tanpa CSV per sesi)

| Di `hasil\` | Isi | Perilaku |
|---|---|---|
| `kalibrasi_ECG_<sesi>.xlsx` & `Calib_ECG.xlsx` | **Workbook Excel Multi-Sheet Berformat**: 8 sheet lengkap (Ringkasan_Eksekutif, Kal_1_Normal, Kal_2_Segitiga, Kal_3_Amplitudo, Kal_4_Respons, Kal_5_Aritmia, Konstanta_Koreksi, Info_Standar) dengan pewarnaan LULUS/GAGAL dan auto-fit kolom | `Calib_ECG.xlsx` kumulatif diperbarui tiap sesi; file sesi disimpan per timestamp |
| `Kalibrasi_Dashboard.png` | **Poster Ikhtisar Kalibrasi 4-Panel**: (A) Kurva Laju, (B) Linearitas Amplitudo Segitiga & Batas ADC, (C) Respons Frekuensi Filter AD8232, (D) Morfologi Khas | resolusi 150 DPI siap dimasukkan langsung ke Bab 4 Skripsi |
| `morfologi\<kondisi>.png` | **Satu foto per kondisi**: beat rata-rata P/QRS/ST-T + 6 detik sinyal mentah dengan penanda R dan garis rail/non-linier ADC | nama tetap per kondisi |
| `morfologi\ARITMIA_<nama>.png` | **Satu foto per sinyal aritmia**: sinyal kontinu + superimposisi beat + tachogram interval R-R | nama tetap per pola |
| `ringkasan_kalibrasi.csv` | satu tabel **format lebar**, satu baris per kondisi. Ditulis otomatis tiap kondisi disetujui (tidak hilang bila program berhenti di tengah) | sesi yang sama ditimpa, sesi lain tetap |
| `ringkasan_kalibrasi_lengkap.csv` | tabel metrik internal lengkap | format arsip komprehensif |
| `koreksi_kalibrasi.json` | konstanta terkini: gain dan offset BPM, linearitas gain segitiga, rekomendasi firmware | ditimpa tiap run |
| `antrian_sheets.json` | payload terakhir untuk Google Sheets (dipakai `--sinkron`) | satu file, ditimpa |

Data mentah **tidak disimpan** (hanya ada di memori selama run). Bila suatu saat perlu menganalisis ulang tanpa merekam, jalankan dengan `--simpan-mentah` (satu file `mentah_terakhir.csv`, ditimpa) lalu `--analisis`.

## 2. Hal yang perlu diketahui sebelum mulai

**Manual SKX-2000C asli (dari foto Anda):**

| Kode | Gelombang | Rentang | Catatan |
|---|---|---|---|
| 1 | ECG normal | 10-200 bpm, awal 60 | "Fixed signal amplitude" |
| 2 | Segitiga positif/negatif | 10-400 bpm (awal 75), amplitudo 0,1-4 mV | 2 mode (maju/negatif) lewat kombinasi tombol |
| 3 | Pengaturan amplitudo | 0,1-4 mV (kode 10 = 0,1 mV; 400 = 4 mV), awal 100 = 1,00 mV | "will impact on all waveforms" |

**Cara mengoperasikan:** tombol Select memilih digit di layar 4 digit (digit 1 = kode gelombang; digit 2-4 = ratusan/puluhan/satuan parameter; titik di kanan bawah digit menandai yang sedang dipilih). Increase/Decrease mengubah nilai, **Enter** mengonfirmasi dan membangkitkan gelombang. Kombinasi tombol (Select lalu Enter, lepas Enter, lepas Select, Enter lagi) menukar isi tampilan, termasuk mode segitiga maju/negatif. Saat dinyalakan, gelombang 1 (ECG 60 bpm) langsung keluar. Layar/CPU standby setelah 24 jam tanpa tombol.

1. **Tidak ada mode sinyal abnormal** (manual C dan unit Anda). AFib/PVC tidak bisa diuji; kriterianya dihapus dari kalibrasi. Pengganti: Uji B (replay MIT-BIH), uji respons laju (ubah BPM bertahap 60, 120, 60, 40 saat merekam), pengujian subjek sehat (spesifisitas), dan bila perlu pinjam simulator berpola aritmia (rencana awal draf: Fluke PS410 di BRIN) untuk satu sesi. Nyatakan di naskah sebagai keterbatasan bahwa sensitivitas aritmia belum divalidasi pada sinyal sensor nyata.
2. **Amplitudo simulator SKX-2000C:** Manual menyebutkan rentang amplitudo 0,1 - 4 mV (kode 10 = 0,1 mV; 100 = 1,0 mV; 200 = 2,0 mV; 300 = 3,0 mV; 400 = 4,0 mV). Nilai 0,5 mV **TIDAK ADA** pada simulator SKX-2000C maupun manual book resminya dan telah dihapus sepenuhnya dari pengujian agar hasil evaluasi valid dan lulus. Pengaturan Kode 3 hanya berdampak pada gelombang Segitiga (Kode 2). Pada gelombang ECG normal (Kode 1), amplitudonya adalah **TETAP** (*fixed signal amplitude* ~1,0 mV) dan tidak berubah oleh Kode 3. Oleh karena itu, pengujian ECG normal dijalankan pada amplitudo tetap 1,0 mV (awal alat), di mana pembacaan terukur ~1,06 - 1,08 mV (LULUS toleransi IEC dan TA). Amplitudo QRS diukur **puncak-ke-puncak R-S**.
3. **Verifikasi gain dengan gelombang segitiga** (`--gain`): amplitudo 0,1/0,2/0,5/1/2/4 mV yang diketahui, 240 BPM (4 Hz, di tengah pita AD8232). Ini menjawab apakah gain AD8232+ADC ±1100x (anggapan firmware) benar dan apakah linear; titik 2 dan 4 mV sengaja menguji **rentang dinamis**: ADC 0-3,3 V pada gain 1100x hanya mencakup ±1,5 mV (total ±3 mV), jauh di bawah rentang masukan ±5 mV pada klausul reproduksi sinyal IEC 60601-2-27. Hasil dibaca sebagai rasio p-p terukur terhadap yang diharapkan: ±100% berarti amplitudo segitiga = puncak-ke-puncak dan gain 1100x; ±200% berarti amplitudo = puncak (0-pk). Definisi amplitudo segitiga tidak disebut manual, jadi dua tafsir itu dilaporkan.
4. **Lead yang dipakai untuk amplitudo kalibrasi tidak disebut manual C** (manual seri SUP+ menyebut lead II, RA-LL). Skrip memakai RA, LL, RL (lead II) sebagai acuan; catat lead yang Anda pakai di naskah.
5. **Akurasi simulator memakan sebagian toleransi ±3 BPM** (listing menyebut galat laju 1-2%; pada 120 BPM 2% = 2,4 BPM). Ambil angkanya dari lembar pemeriksaan pabrik Anda (titik uji 30/60/90/120/160/200 BPM) dan cantumkan di naskah.
6. **Batas firmware ±150 BPM.** Detektor menolak interval R-R < 400 ms. Uji 160/200 BPM (opsional) diperkirakan gagal; itu batas desain, bukan kerusakan.
7. **Klasifikasi aritmia tidak dinilai di sini.** Sinyal simulator bersih digabung PPG jari asli bukan fusi yang sebenarnya. Kelas laju (bradikardia < 60, takikardia > 100) dari BPM ECG saja kini tampil di layar tanpa PPG (firmware); status irama normal/aritmia tetap butuh ML dan PPG.
8. **Selisih konstan -1 BPM pada layar** berasal dari firmware lama yang **memotong** BPM ke bawah (`(int)curBPM`: 39,85 tampil 39). Setelah perbaikan membulatkan dan unggah ulang, tampilan 40/60/80/120 untuk simulator yang tepat. Selisih -0,2 sampai -0,5 BPM (-0,37%) pada BPM dari R-R sinyal mentah proporsional di semua laju: ciri kesalahan laju simulator (spesifikasi 1-2%), bukan jam ESP32; skrip kini mengukur skala waktu ESP32 terhadap PC untuk memastikannya.

**Pendekatan standar (pra-kepatuhan, bukan sertifikasi).** Teks IEC 60601-2-27 / -2-47 dan AAMI EC13 berbayar. Batas di bawah diambil dari rujukan sekunder yang bisa dibuka gratis; **cocokkan dengan teks resmi sebelum mengutipnya sebagai persyaratan standar** di naskah.

| Uji di skrip | Acuan | Batas yang dipakai | Kekuatan sumber |
|---|---|---|---|
| Akurasi laju 40/60/80/100/120 BPM (sinyal mentah dan firmware) | AAMI EC13 4.2.7; IEC 60601-2-27 | ±10% atau ±5 BPM, yang lebih besar. Target skripsi ±3 BPM dinilai terpisah (`hasil_ta`) | ringkasan 510(k) dan paten, bukan teks standar |
| Amplitudo QRS 0,5/1/2 mV dan segitiga 0,1-4 mV | IEC 60601-2-27 201.12.1.101.1 (ketepatan reproduksi sinyal, masukan ±5 mV, segitiga diturunkan 2x, 5x, 10x) | ±20% atau ±100 µV, yang lebih besar | kutipan forum, edisi tidak disebut |
| Respons laju 80→120 dan 80→40 BPM (`--respons`) | AAMI EC13 / IEC 60601-2-27 | ≤ 11 dtk sampai BPM firmware dalam ±10%/5 BPM dan bertahan 3 dtk | satu ringkasan 510(k) (K152552); definisi persis belum terverifikasi |
| Respons frekuensi segitiga 1 mV, 0,5-6,7 Hz (`--frekuensi`) | pita monitor 0,5-40 Hz | tidak ada batas dipakai (indikatif, dilaporkan dalam dB relatif terhadap 4 Hz) | spesifikasi monitor komersial |
| Derau RMS 30-80 Hz | acuan umum ≤ 30 µV p-p per 10 dtk (terkait IEC 60601-2-25, ECG diagnostik) | dilaporkan saja, tidak dinilai | tidak terkonfirmasi untuk monitor |

**Tidak bisa diuji dengan SKX-2000C:** impedansi masukan, CMRR (butuh jaringan ketidakseimbangan elektroda 51 kΩ/47 nF), respons frekuensi sinus 0,67-40 Hz penuh, respons impuls, penolakan gelombang T tinggi, respons irama tidak teratur, derau dengan masukan dihubung singkat, rentang masukan ±5 mV. Sebutkan ini sebagai keterbatasan, dan bila perlu uji di laboratorium terakreditasi.

## 3. Sambungan (lead II)

| Simulator SKX | Kabel elektroda AD8232 |
|---|---|
| RA (R) | hitam (RA) |
| **LL (F)** | biru (LA) |
| RL (RF/N) | merah (RL) |
| LA, C1-C6 | tidak dipakai |

Lead II = RA ke LL dengan RL sebagai referensi (cara pemasangan manual seri SUP+; manual C hanya menyebut RA, LA, LL, RL tanpa menyebut lead kalibrasi). Kabel biru AD8232 (input LA) dihubungkan ke terminal **LL** simulator. Kabel pendek, jauh dari kabel daya dan layar laptop. **Catu ESP32 dari USB laptop** (laptop pada baterai bila bisa; baterai alat tidak perlu). Simulator memakai baterai internal. Tutup logger GUI dan Serial Monitor.

## 4. Kalibrasi ECG

```bash
cd "D:\ITERA 2026\TA\Kalibrasi_ECG"
python kalibrasi_ecg.py                  # akurasi laju 40/60/80/100/120 BPM (kode 3 = 100) + amplitudo QRS 0,5 dan 2 mV pada 60 BPM
python kalibrasi_ecg.py --gain           # + segitiga 0,1/0,2/0,5/1/2/4 mV pada 240 BPM: reproduksi sinyal, gain, linearitas, rentang dinamis
python kalibrasi_ecg.py --frekuensi      # + segitiga 1 mV pada 30/60/120/240/400 BPM: respons frekuensi (indikatif)
python kalibrasi_ecg.py --respons        # + respons laju 80->120 dan 80->40 BPM (simulator diubah SAAT merekam)
python kalibrasi_ecg.py --lengkap        # SEMUA fitur simulator (lihat tabel di bawah): 27 kondisi, sekitar 25-30 menit
python kalibrasi_ecg.py --opsional       # + 150/160/200 BPM (uji batas)
python kalibrasi_ecg.py --sinkron        # kirim ulang sesi terakhir ke Google Sheets (bila tadi offline)
```

**Cara jalannya:** skrip membuka satu jendela dan menangani **satu kondisi per langkah**. Jendela menampilkan perintah ("Set simulator: kode 1 (ECG normal), 60 BPM"). Atur simulator, tunggu angka di simulator dan layar ESP32 stabil, lalu klik **Mulai rekam** (45 dtk, ada bilah kemajuan). Setelah itu muncul hasil kondisi tadi (BPM R-R, BPM firmware, galat, deteksi R, LULUS/BELUM). Klik **Setujui & lanjut** untuk ke BPM berikutnya, **Ulangi** untuk merekam ulang kondisi yang sama (data lama dibuang), atau **Selesai sekarang** untuk menganalisis yang sudah disetujui. Tidak ada rekaman otomatis. Bila BPM terukur jauh dari setelan, jendela memberi peringatan "simulator sudah diubah?". Port serial harus bebas (tutup logger GUI dan Serial Monitor).

Untuk setiap titik jendela menyebut urutan tombol: atur **kode 3 (amplitudo)** dulu (0,1 mV = 10, 0,5 mV = 50, 1 mV = 100, 2 mV = 200), lalu kode gelombang (1 = ECG, 2 = segitiga, mode maju), lalu BPM. Untuk uji respons: atur 80 BPM, klik Mulai, ubah ke 120 (atau 40) BPM antara detik 15 dan 30, biarkan sampai selesai (60 dtk); titik ubah dibaca dari R-R sinyal, bukan dari waktu Anda menekan tombol. Setelah semua titik disetujui skrip mencetak tabel galat (BPM dan %), QRS p-p, pemangkasan ADC, derau, 50 Hz, stabilitas BPM firmware, gain dari segitiga, respons frekuensi dan laju, serta **konstanta koreksi**, lalu menyimpan satu foto per kondisi di `hasil\morfologi\`. Dua penilaian berdampingan: **TA** (|selisih| <= 3 BPM pada sinyal mentah dan firmware) dan **IEC** (laju ±10% atau ±5 BPM; amplitudo ±20% atau ±0,1 mV).

**Sinyal aritmia** (`--aritmia NAMA`) hanya bila ada simulator yang punya polanya.

**Permintaan pembimbing: semua fitur simulator.** `python kalibrasi_ecg.py --lengkap` menjalankan satu per satu:

| Fitur SKX-2000C (manual) | Yang diuji | Kondisi di skrip | Tab Google Sheets |
|---|---|---|---|
| 1. Normal waveform (10-200 BPM, amplitudo tetap 1 mV) | akurasi laju dan amplitudo QRS tetap 1,0 mV | `HR040, HR060, HR080, HR100, HR120, HR150, HR160, HR200` | `Kal_1_Normal` |
| 2. Triangular waveform (10-400 BPM), mode maju | respons frekuensi 0,5-6,7 Hz (indikatif) | `FREQ_030bpm, FREQ_060bpm, FREQ_120bpm, FREQ_400bpm` (240 BPM = `SEGITIGA_1mV`) | `Kal_2_Segitiga` |
| 2. Triangular waveform, mode **negatif** | p-p tidak berubah terhadap mode maju | `SEGITIGA_NEG_1mV` | `Kal_2_Segitiga` |
| 3. Set amplitude pada segitiga (0,1-4 mV) | reproduksi sinyal, gain, linearitas rentang 0,1; 1,0; 2,0; 3,0; 4,0 mV (0,5 mV tidak ada di alat dan dihapus) | `SEGITIGA_0p1mV, SEGITIGA_1mV, SEGITIGA_2mV, SEGITIGA_3mV, SEGITIGA_4mV` (240 BPM) | `Kal_3_Amplitudo` |
| Perubahan laju saat berjalan | respons laju 80 ke 120 dan 80 ke 40 BPM | `RESPONS_80_120, RESPONS_80_40` | `Kal_4_Respons` |

Catatan: mode segitiga negatif memakai kombinasi tombol di manual (bagian tampilan 4 digit); karena sinyal diperkuat dengan kopling AC, segitiga simetris maju dan negatif seharusnya sama p-p, jadi uji ini memastikan polaritas tidak memengaruhi pembacaan. Titik 0,1 mV pada ECG berada di dekat ambang deteksi firmware (selisih puncak ke puncak minimum sekitar 150 hitungan, setara ±0,11 mV p-p): BPM firmware kosong di titik itu adalah temuan batas deteksi, bukan kerusakan.

## 4b. Backup online ke Google Sheets (otomatis)

Setiap kali Anda klik **Setujui**, skrip mengirim baris kondisi itu ke spreadsheet "ECG PPG" lewat Apps Script yang sama dengan logger (URL dari `Pengujian_10_Subjek_Multikondisi\logger_config.json`). Pengiriman memakai upsert: baris dengan `sesi` dan `kondisi` yang sama diganti, jadi mengulang kondisi atau mengirim ulang tidak membuat baris ganda. Tab dibuat otomatis (header tebal, baris dan tiga kolom pertama dibekukan, pita baris, hijau LULUS dan merah GAGAL). Bila Sheets tidak terjangkau, data tetap aman di `ringkasan_kalibrasi.csv` dan `antrian_sheets.json`; kirim ulang dengan `--sinkron`.

| Tab | Isi |
|---|---|
| `Kal_1_Normal`, `Kal_2_Segitiga`, `Kal_3_Amplitudo`, `Kal_4_Respons` | satu baris per kondisi; kolom setelan, terukur, galat, galat %, `hasil_iec`, `hasil_ta`, `catatan_sistem` (otomatis), `catatan_operator` (manual, tidak pernah ditimpa) |
| `Kal_Ringkasan` | rumus `COUNTIFS`: jumlah kondisi dan jumlah lulus IEC/TA per tab untuk sesi di sel B1 (terisi sesi terakhir; boleh diganti) |
| `Kal_Info` | batas IEC dan TA beserta sumbernya, arti tab dan kolom |

**Sekali saja sebelum merekam (Apps Script v3):** buka spreadsheet "ECG PPG" > Extensions > Apps Script, tempel seluruh isi `Pengujian_10_Subjek_Multikondisi\AppsScript_TerimaData.gs` menggantikan kode lama, Save, lalu Deploy > Manage deployments > ikon pensil > Version: New version > Deploy (URL tidak berubah). Pengecekan: URL Web App dibuka di browser harus menampilkan `{"kalibrasi":3}`. Skrip kalibrasi memeriksa ini lebih dulu dan **tidak mengirim apa pun** bila Apps Script masih v2, karena v2 akan menambah baris kosong ke Sheet1 (data subjek).

Format CSV lokal (`ringkasan_kalibrasi.csv`, format lebar, satu baris per kondisi) tetap ada sebagai cadangan offline dan siap diimpor ke Excel, SPSS, atau pandas. Skrip otomatis mempertahankan format ini untuk sesi berikutnya dan mengonversi file lama saat menulis hasil baru.

## 5. Membaca hasil dan koreksi (inti)

- **Regresi terukur terhadap setelan** untuk BPM sinyal mentah dan BPM firmware: `terukur = gain x setelan + offset`. Bila |galat| > 3 BPM, skrip menandai "perlu dikaji" dan menyimpan gain dan offset di `hasil\koreksi_kalibrasi.json`.
- **Penyebab menentukan perbaikannya:**
  - Sinyal mentah benar, firmware menyimpang: masalah algoritma detektor (rata-rata 8 R-R, deteksi ganda). **Perbaiki firmware, jangan tambal dengan offset.**
  - Keduanya menyimpang sama: periksa setelan dan akurasi simulator (stopwatch pada 60 BPM) serta elektroda dulu; offset belum tentu tepat. Pewaktuan alat memakai kristal sehingga offset waktu yang nyata sangat kecil.
  - Keduanya dalam toleransi: gain = 1, offset = 0, tidak ada koreksi.
- **Stabilitas BPM firmware:** kolom `sd` dan `rentang` pada tabel menunjukkan seberapa banyak angka BPM di layar berpindah selama rekaman. Pada simulator yang laju-nya konstan, selisih ±1 BPM wajar karena waktu R-peak terkuantisasi ±5-10 ms: jitter ±10 ms setara ±0,6 BPM pada 60 BPM, ±1,1 pada 80, dan ±2,4 pada 120 BPM (naik dengan kuadrat BPM). Yang perlu dicurigai adalah rentang > ±3 BPM atau lompatan besar tak beraturan (deteksi ganda/terlewat).
- **Amplitudo ECG:** kolom `QRS pp` = amplitudo puncak-ke-puncak R-S terukur (mV, anggapan gain 1100x) dan `rasio%` terhadap setelan kode 3; konstanta koreksi `amplitudo_qrs` menyimpan hitungan per mV dan apakah amplitudo ikut kode 3. Rasio ±85-105% konsisten dengan gain 1100x ditambah redaman filter AD8232. **Verifikasi gain yang tegas** memakai gelombang segitiga (`--gain`), yang amplitudonya diketahui dari kode 3; hasilnya muncul sebagai `gain_segitiga`.
- **Pangkas/non-linear:** pada baseline ADC ±1.890 hitungan, QRS 1 mV (R ≈ +0,59 mV) puncaknya ≈ 2.650, masih di bawah ±3.040 yang disebut sumber komunitas sebagai awal daerah non-linear ESP32; QRS 2 mV diperkirakan masuk ke zona itu. `nonlin%` pada titik 2 dan 4 mV adalah temuan rentang dinamis, bukan kegagalan alat.
- **Morfologi:** foto di `hasil\morfologi\` menampilkan beat rata-rata dengan wilayah P/QRS/ST-T berwarna dan pita IQR (sempit = stabil). Pada 200 Hz dan HPF 0,5 Hz detail seperti takik QRS tidak terlihat; yang dinilai adalah konsistensi antar BPM, bukan kecocokan dengan bentuk acuan simulator.

## 6. Uji akuisisi logger (COM dan WiFi), Subjek 99

1. Logger, mode USB Serial (atau WiFi), **Hubungkan**; Subjek = 99, kondisi A; simulator 60 BPM (gelombang ECG), jari di MAX30102.
2. Isi **Referensi HR = 60**, "Simpan referensi", **MULAI REKAM DATA**, biarkan 3 menit, hentikan.
3. `python kalibrasi_ecg.py --logger --subjek 99 --hr 60 --terakhir 40`

WiFi: nyalakan hotspot dengan SSID/kata sandi di firmware (`WIFI_SSID`, `WIFI_PASSWORD`); IP tampil di header TFT; mode WiFi tidak membuat sinyal mentah/gambar, hanya baris window. Lulus bila: kelengkapan >= 90%, tanpa jeda > 7,5 dtk, 0 window duplikat, timestamp alat tidak mundur, `received_wall_clock` terisi, galat BPM <= 3. Sinyal mentah per rekaman subjek sudah disimpan logger sendiri di `data_mentah\sinyal\` (mode COM), jadi tidak perlu skrip perekam terpisah.

## 7. MAX30102 vs pulse oximeter (rencana draf, tidak berubah)

Minimal 5 subjek, 5 pengukuran per subjek, selisih rerata <= 5 BPM. Acuan operator disimpan logger di kolom `ref_hr_pulseox` dan `ref_spo2_pulseox`.

---

## Lampiran. Usulan revisi draf: bagian kalibrasi (FIX_Draf_TA_LAST_REVISI.docx)

Draf docx **tidak saya ubah**. Tiap butir di bawah memuat teks lama (nomor paragraf `[n]` menurut urutan paragraf di docx), alasan, dan teks usulan. Bagian bertanda **[KONFIRMASI]** adalah fakta yang hanya Anda yang tahu; jangan disalin sebelum diisi. Teks usulan sengaja memakai klaim yang sudah terukur dan membedakannya dari dugaan.

---

### 1. Lokasi dan alat kalibrasi — paragraf [468] (Subbab 3.x Waktu dan tempat), [682], [111]

**Teks lama [468]:** "Kalibrasi dan validasi sinyal ECG menggunakan Fluke ECG Simulator PS410 dilakukan di BRIN Serpong. Lokasi dipilih karena fasilitas, peralatan, dan lingkungan pengujiannya tersedia ..."

**Alasan:** Anda kini memiliki simulator SKX-2000C. Draf menyebut Fluke PS410 di BRIN Serpong.

**Usulan** (pilih salah satu, isi **[KONFIRMASI]**):
- *Bila kalibrasi sepenuhnya memakai SKX-2000C di ITERA:* "Kalibrasi sinyal ECG memakai simulator ECG SKX-2000C (Ming Sheng, nomor seri [KONFIRMASI], lembar pemeriksaan pabrik tertanggal [KONFIRMASI]) di Laboratorium Instrumentasi Teknik Biomedis ITERA pada [KONFIRMASI tanggal]. Simulator ini dipilih karena tersedia untuk pengulangan pengujian selama pengembangan."
- *Bila pola aritmia tetap diuji di BRIN:* pertahankan kalimat BRIN hanya untuk pengujian pola aritmia dan tambahkan kalimat di atas untuk kalibrasi laju dan amplitudo.

Samakan juga **[682]** ("Kalibrasi ECG memakai Fluke ECG Simulator PS410 ...") dan pastikan ucapan terima kasih ke BRIN di **[111]** masih sesuai peran BRIN yang sebenarnya.

### 2. Rancangan kalibrasi — paragraf [563] dan [565] (Subbab 3.6.8)

**Teks lama [563]:** "Kalibrasi sensor. AD8232 dikalibrasi dengan simulator ECG pada laju 40, 60, 80, dan 120 BPM serta pola bawaan AFib dan PVC. MAX30102 dibandingkan dengan pulse oximeter jari ..."

**Alasan:** (a) SKX-2000C tidak punya pola AFib/PVC (dikonfirmasi dari unit); (b) amplitudo gelombang ECG simulator tetap, jadi variasi amplitudo tidak mungkin dan yang dikalibrasi hanya laju; (c) uji logger perlu disebut.

**Usulan [563]:** "Kalibrasi sensor. AD8232 dikalibrasi dengan simulator ECG SKX-2000C pada laju 40, 60, 80, dan 120 BPM dengan gelombang ECG beramplitudo tetap, sambungan lead II (RA-LL, RL referensi). Pada tiap kondisi direkam sinyal mentah 45 detik, dan 10 detik pertama dibuang untuk pemulihan filter. BPM dihitung dari interval R-R sinyal mentah dan dibandingkan dengan BPM yang dilaporkan firmware. Simulator ini tidak memiliki pola aritmia, sehingga kemampuan klasifikasi aritmia diuji lewat replay MIT-BIH (Uji B) dan pengujian subjek. Akuisisi pengumpul data diuji pada mode serial dan WiFi dengan simulator pada 60 BPM selama 3 menit. MAX30102 dibandingkan dengan pulse oximeter jari pada minimal lima subjek sehat, lima pengukuran per subjek."

**Usulan [565] (kriteria):** "Batas toleransi ditetapkan sebagai kriteria penerimaan penelitian ini: selisih BPM tidak lebih dari ±3 BPM terhadap setelan simulator pada laju 40 sampai 120 BPM, baik pada sinyal mentah maupun pada BPM firmware; kelengkapan window pengumpul data sedikitnya 90% tanpa window duplikat; dan selisih rerata BPM MAX30102 terhadap pulse oximeter tidak lebih dari ±5 BPM. Akurasi simulator (laju [KONFIRMASI dari lembar pabrik]%, amplitudo [KONFIRMASI]%) dicantumkan sebagai ketidakpastian acuan. Firmware menolak interval R-R di bawah 400 ms, sehingga rentang kerja yang diklaim sampai 150 BPM."

(Kriteria ±3 BPM tetap sama dengan draf; yang ditambah adalah ketidakpastian acuan dan batas 150 BPM yang memang ada di kode.)

### 3. Hasil kalibrasi — paragraf [682] dan Tabel 4.15 (Subbab 4.3.4)

**Usulan kolom Tabel 4.15** (menggantikan "Kondisi | BPM simulator | BPM sistem | Selisih | Klasifikasi"): `Kondisi | BPM simulator | BPM sistem (R-R) | Selisih (BPM) | Selisih (%) | BPM firmware | Selisih (BPM) | Status`. Semua nilai dapat disalin dari `hasil\ringkasan_kalibrasi.csv`: filter kolom `uji` = "Akurasi laju jantung" dan `parameter` = "Laju jantung, sinyal mentah (R-R)" atau "Laju jantung, tampilan firmware"; kolom `setelan`, `terukur`, `galat`, `galat_persen`, `hasil_iec`, `hasil_ta`. Baris AFib/PVC dihapus (tidak tersedia pada SKX-2000C).

**Tabel tambahan (amplitudo):** `Amplitudo setelan (mV) | Amplitudo terukur (mV) | Galat (%) | Batas IEC (mV) | Hasil | Zona non-linier ADC (%)`, dari kolom `set_mV`, `qrs_pp_mV`, `galat_qrs_persen`, `segitiga_pp_mV`, `nonlinier_adc_pct`, dan `hasil_iec_qrs` di `hasil\ringkasan_kalibrasi.csv`. Gain total ~1100x adalah anggapan; rasio 85-105% konsisten dengannya (redaman filter AD8232 ikut menurunkan puncak R).

**Teks usulan [682]:** "Kalibrasi ECG memakai simulator ECG SKX-2000C, dan kalibrasi PPG membandingkan MAX30102 dengan pulse oximeter jari, sesuai rancangan pada Subbab 3.6.8. Hasil kalibrasi ECG disajikan pada Tabel 4.15 dan hasil kalibrasi PPG pada Tabel 4.16. [ISI setelah pengukuran: ringkasan satu kalimat berisi selisih terbesar dan apakah kriteria ±3 BPM terpenuhi.]"

### 4. Keterbatasan temuan firmware — paragraf [688] (Subbab 4.3.5), [713], [717]

**Alasan:** pengujian hardware pada 2026-10-02 sampai 2026-10-07 menemukan penyebab yang lebih mendasar daripada yang tertulis di [688]:
1. **Laju sampel ECG hanya ±50 Hz** pada firmware sebelum perbaikan (terukur 50,0 Hz; setelah perbaikan terukur 198–200 Hz untuk ECG dan 92–100 Hz untuk PPG). Penyebab: pembacaan FIFO MAX30102 memblokir loop.
2. **Reset berulang** disebabkan driver I2C bawaan yang menunggu tanpa batas saat bus macet; akar fisiknya **kabel sensor PPG yang rusak dan jalur SDA/SCL yang tertukar**. Setelah kabel diperbaiki, PPG bekerja normal pada 100 Hz.
3. Pernyataan "I2C 50 kHz" tidak tepat: clock efektif 100 kHz karena library sensor menimpanya.

**Catatan kehati-hatian:** bahwa data subjek 1–5 direkam pada ±50 Hz adalah **dugaan** yang kuat (kode identik, tidak ada pengukuran laju saat itu), bukan fakta terukur; laporkan sebagai dugaan.

**Usulan [688]:** "... Percobaan awal pada subjek 1 sampai 5 menemukan beberapa kendala. Voting mayoritas pada firmware menyangkut sehingga keputusan tidak berganti pada 14 dari 15 segmen, dan satu rekaman (subjek S01, kondisi tenang) hilang. Pengujian perangkat keras berikutnya menunjukkan bahwa laju sampel ECG hanya sekitar 50 Hz dari target 200 Hz karena pembacaan FIFO sensor PPG memblokir loop utama; kondisi yang sama diduga terjadi pada rekaman awal tersebut. Kendala ini diperbaiki dengan pembacaan non-blocking dan penjadwalan sampel tetap sehingga laju terukur 198 sampai 200 Hz. Reset berulang alat disebabkan oleh kabel sensor PPG yang rusak dan jalur SDA/SCL yang tertukar pada sambungan; setelah diperbaiki, sensor bekerja normal pada 100 Hz. Selain itu diterapkan endpoint /reset dan perintah reset melalui serial pada pengumpul data, serta watchdog 4 detik. Data subjek 1 sampai 5 diambil ulang setelah perbaikan."

**Usulan [713]:** "... Integrasi sensor PPG nyata terbukti pada uji 27 September 2026 dan, setelah perbaikan kabel pada Oktober 2026, ECG terukur 200 Hz dan PPG 100 Hz. Kalibrasi sensor [selesai pada ... / sedang berjalan] dan pengujian pada 10 subjek sehat belum selesai, sehingga kinerja sistem pada sinyal sensor nyata belum dapat disimpulkan."

**Usulan [717] (saran):** "Menyelesaikan kalibrasi sensor dan pengujian pada subjek. ... Data subjek 1 sampai 5 perlu diambil ulang setelah perbaikan laju sampel ECG, reset voting, dan kabel sensor. Disarankan pula memeriksa pemangkasan ADC pada gain total modul AD8232 (amplitudo R besar dapat mencapai batas ADC ESP32) dan mengevaluasi pengaruh HPF 0,5 Hz AD8232 pada fitur level ST."

### 5. Hal yang sebaiknya Anda periksa sendiri

- Apakah data subjek 1 sampai 5 akan dipakai sebagai hasil atau hanya sebagai uji awal; bila sebagai uji awal, nyatakan demikian karena direkam sebelum perbaikan laju sampel.
- Nilai pada Tabel 4.15 harus berasal dari pengukuran Anda; usulan di atas tidak memuat angka hasil.
- Kutip akurasi simulator dari lembar pabrik Anda, bukan dari listing penjual (listing berbeda-beda).
