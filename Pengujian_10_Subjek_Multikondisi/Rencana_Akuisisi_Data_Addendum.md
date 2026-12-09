# Addendum: Akuisisi Data Tanpa Serial (Baterai), Kondisi Fix, & Checklist PPG

Pelengkap `Rencana_Pengujian_10_Subjek_Multikondisi.md` — menjawab 4 hal yang diminta: akuisisi
data tanpa Serial/COM (rencana pasang baterai ke hardware), definisi kondisi yang final, langkah
konkret penyelesaian PPG sebelum pengujian, dan SOP akuisisi yang efisien.

---

## 0. Koreksi penting: Bagian 1 rencana asli (Prasyarat Kritis PPG) sudah usang

Rencana asli menyatakan deteksi puncak PPG real dari MAX30102 "BELUM dikerjakan" dan jadi
blocker mutlak. Setelah dicek langsung ke kode & `CHANGELOG_PPG_Real.md` (27 Sep 2026) di
`Integrasi_Gabungan_Sensor_AD8232_dan_MAX30102.ino`, ini **sudah tidak akurat**:

- `processPpgSample()` sudah menghitung interval P-P **asli** dari `checkForBeat()` (SparkFun,
  sensor fisik — bukan simulasi Python) dan sudah dikirim ke `arrDet.onPPGBeat()`.
- Model 8-fitur ECG+PPG (`cv_rr, r_amp_mean, qrs_width_mean, qrs_width_std, st_level_mean,
  st_level_std, bpm_ppg, rmssd_ppg`) sudah ter-deploy ke firmware ini, compile & upload ke
  ESP32 fisik berhasil, board jalan stabil.
- Sensor PPG sendiri sudah dikonfirmasi bekerja live (BPM & SpO2 valid) — lihat
  `Laporan_Uji_Awal_ESP32/Laporan_Uji_Awal_Integrasi_PPG_ESP32.md`.

Yang **benar-benar** belum selesai (lihat Bagian 3 di bawah) jauh lebih kecil dari yang
dituliskan rencana asli: satu sesi verifikasi dengan kedua sensor terpasang bersamaan, dan
validasi gate PPG saat ada gerakan. Ini harusnya bisa selesai dalam hitungan jam, bukan hari.

---

## 1. Akuisisi data tanpa Serial/COM (mode baterai)

Karena rencana pakai baterai (tidak ada kabel USB ke laptop sama sekali saat rekam), **SD card
bukan lagi "opsi yang direkomendasikan" tapi satu-satunya jalur data** — WiFi live-monitor di
rencana asli sebaiknya di-skip dulu (bukan dihapus permanen, tapi jangan dikerjakan di v1): satu
titik kegagalan lebih sedikit, dan tidak ada gunanya kalau operator toh berdiri di sebelah alat.

**Hardware tambahan:**
- Modul microSD SPI (murah, umum) — pakai bus SPI yang sama dengan `TFT_eSPI` (beda pin CS),
  library `SD.h` sudah built-in di ESP32 Arduino core.
- Baterai: **rekomendasi — power bank USB standar ke port USB ESP32 DevKitC**, BUKAN LiPo +
  modul charging (TP4056) yang disolder langsung. Alasan: DevKitC V4 tidak punya sirkuit
  charging bawaan, jadi LiPo langsung butuh kerja tambahan (solder, resiko polaritas terbalik
  yang bisa merusak board) untuk keuntungan yang tidak krusial di tahap ini (ukuran/berat bukan
  kendala utama untuk uji duduk/berbaring/lari di tempat). Power bank = tinggal colok, nol
  resiko tambahan, dan power bank 5000+ mAh jelas cukup untuk sesi ~40 menit/subjek berkali-kali.
- **Wajib:** test daya tahan real sebelum hari-H — nyalakan alat lengkap (ESP32 + TFT + kedua
  sensor + tulis SD tiap 5 detik) dari power bank yang akan dipakai, biarkan jalan ≥1 jam,
  pastikan tidak restart/brownout (TFT ILI9488 480x320 + backlight itu boros, jangan asumsi
  power bank kecil cukup tanpa dites).

**Strategi penulisan file (supaya tidak kehilangan data kalau baterai/alat bermasalah):**
- Satu file CSV **per kondisi per subjek** (`S01_A.csv`, `S01_B.csv`, `S01_C.csv`, dst.), bukan
  satu file per subjek — kalau satu kondisi korup/kepotong, dua kondisi lain tetap utuh.
- `file.flush()` setelah **setiap baris** (tiap `STEP_MS`=5 detik) — jangan tunggu file ditutup
  di akhir kondisi. Baris/kondisi cuma ~24 (2 menit / 5 detik), flush tiap baris hampir tanpa
  biaya dan menghilangkan resiko "file 0 byte" kalau daya putus mendadak.
- **Indikator di TFT wajib ada**: status SD (`SD OK` / `SD GAGAL — DATA TIDAK TERSIMPAN`) dan
  penghitung baris tertulis, tampil terus selama rekam. Tanpa Serial Monitor, layar adalah
  satu-satunya cara operator tahu SD card gagal mount — kalau ini tidak ditampilkan, resiko
  paling nyata dari skenario "sekali pengujian tanpa pengulangan" gagal justru di sini: seluruh
  sesi selesai tanpa ada yang sadar SD tidak pernah menulis apa-apa.
- Sinkronisasi waktu: karena ESP32 tidak punya RTC, tulis `millis()` sejak boot di setiap baris
  (sudah ada di skema CSV asli) — operator mencatat waktu HP/jam tangan saat menekan tombol
  mulai tiap kondisi di lembar observasi, dipakai untuk align manual saat analisis. Tidak perlu
  modul RTC tambahan untuk skala pengujian ini.

---

## 2. Definisi kondisi — versi final (mengganti Bagian 4 rencana asli)

Nama diganti supaya tidak ambigu ("istirahat" vs "tenang" dulu sering disalahpahami) — variabel
pembedanya eksplisit di nama kondisinya sendiri:

| Kondisi | Nama final | Prosedur | Persiapan | Rekam |
|---|---|---|---|---|
| A | **Baseline Duduk** | Duduk tegak di kursi, kaki menapak lantai, tangan di pangkuan, napas normal | 5 menit duduk diam | 2 menit |
| B | **Baseline Berbaring** | Berbaring terlentang (supine), mata boleh tertutup, napas normal (tidak dipandu khusus — menghindari variabel tambahan "napas terpandu" yang tidak ada di draf TA) | 10 menit berbaring diam | 2 menit |
| C | **Pasca-Aktivitas** | **Naik-turun tangga** (bukan lari di tempat — lebih terstandardisasi antar subjek & tidak butuh ruang khusus, mirip prinsip step-test yang lazim di literatur fisiologi olahraga). Berhenti begitu HR (dibaca operator dari pulse oximeter selama aktivitas) naik **≥20 bpm dari baseline kondisi A**, atau maksimal 5 menit aktivitas — mana yang tercapai lebih dulu | 1–5 menit aktivitas (endpoint HR, bukan waktu tetap) | 2 menit, mulai ≤1 menit setelah berhenti |

**Kenapa endpoint HR, bukan durasi tetap, untuk kondisi C:** target waktu tetap (3–5 menit)
menghasilkan elevasi HR yang sangat berbeda antar subjek tergantung kebugaran masing-masing —
subjek bugar mungkin HR-nya naik sedikit, subjek kurang bugar naik banyak, padahal tujuan
kondisi C adalah menguji spesifisitas model saat HR tinggi + kemungkinan artefak gerak. Endpoint
berbasis kenaikan HR relatif membuat "tingkat stres fisiologis" lebih sebanding antar subjek.

Urutan tetap **A → B → C, tidak dirandomisasi** (alasan sudah benar di rencana asli — efek
pemulihan C butuh waktu, tidak praktis untuk sesi satu kali).

---

## 3. PPG — checklist konkret sebelum hari pengujian (revisi Bagian 1 rencana asli)

Karena deteksi PPG real sudah ada (lihat Bagian 0), checklist ini jauh lebih sempit dari draf
awal — fokus ke *verifikasi*, bukan *membangun dari nol*:

1. **Sesi verifikasi gabungan (paling penting, kerjakan duluan)** — pasang elektrode AD8232 +
   klip jari MAX30102 bersamaan di satu orang (boleh diri sendiri), duduk diam 2 menit, amati:
   - Footer LCD `BPM(ECG) | BPM(PPG) | CV-RR | Kondisi` terisi dan ter-update tiap ~5 detik
     (bukan diam di 0.00 terus).
   - Verdict aritmia berubah/berjalan, bukan "stuck" karena window PPG tidak pernah terisi
     ≥4 beat (baca catatan desain di `CHANGELOG_PPG_Real.md` — ini bukan bug kalau terjadi
     sesaat, tapi HARUS sembuh sendiri begitu jari & elektrode stabil terpasang).
   - Kalau langkah ini gagal, semua langkah lain di bawah ditunda sampai ini beres — tapi
     kemungkinan besar cuma butuh <30 menit karena komponennya sudah lengkap.
2. **Uji gerak/motion artifact** — sambil kedua sensor terpasang, gerakkan tangan/jari ringan
   (simulasi kondisi Pasca-Aktivitas) sambil rekam, amati apakah gate `350–1500ms` di
   `onPPGBeat()` cukup menyaring derau, atau malah banyak beat palsu masuk / beat asli tertolak.
   Gate ini diwarisi dari kode tampilan lama dan **belum pernah divalidasi ulang** untuk kondisi
   gerak (dicatat eksplisit sebagai item terbuka di `CHANGELOG_PPG_Real.md`) — kalau hasil uji
   ini jelek, sesuaikan angka gate-nya sebelum lanjut ke SD logging.
3. **Uji sinyal-hilang** — lepas jari dari klip MAX30102 sebentar di tengah rekaman, pastikan
   firmware berhenti memberi verdict baru (sesuai desain) TANPA crash/hang, lalu pulih normal
   begitu jari dipasang lagi.
4. **Integrasi ke SD logging** (Bagian 1) — ulangi langkah 1 sambil merekam ke SD card, buka
   file CSV-nya, pastikan kolom `bpm_ppg`/`rmssd_ppg` terisi angka wajar (bukan 0 atau kosong
   terus-menerus).
5. **Dry-run penuh satu subjek pilot** — jalankan protokol LENGKAP A→B→C persis seperti prosedur
   asli, termasuk baterai/power bank dan TANPA laptop tersambung sama sekali, pakai diri sendiri
   atau rekan lab sebagai subjek. Setelah selesai, salin SD card ke laptop dan cek: jumlah baris
   sesuai ekspektasi (~24 baris/kondisi), tidak ada gap waktu aneh, semua kolom terisi wajar.
   **Ini satu-satunya langkah yang benar-benar membuktikan "sekali pengujian tanpa
   pengulangan" bisa tercapai** — kalau pilot run ini bersih, protokol siap dipakai ke 10
   subjek asli. Kalau tidak, jauh lebih murah memperbaikinya sekarang (1 pilot run) daripada
   setelah 10 subjek selesai direkam.

---

## 4. SOP akuisisi — ringkas & efisien

**H-1 / sebelum hari pengujian (sekali saja):**
- Charge power bank penuh + siapkan 1 cadangan.
- Format SD card kosong, tes tulis/baca sekali secara manual.
- Selesaikan checklist Bagian 3 di atas (langkah 1–5), termasuk dry-run pilot.

**Per subjek (mengikuti timing di rencana asli, ~35–40 menit):**
1. Briefing + informed consent.
2. Pasang AD8232 + MAX30102 + pulse oximeter referensi.
3. Kondisi A → B → C sesuai tabel Bagian 2, operator mencatat HR/SpO2 referensi tiap 15 detik.
4. Lepas sensor, debrief singkat.
5. **Segera (sebelum subjek pulang)**: salin 3 file CSV subjek ini dari SD ke laptop, cek cepat
   (jumlah baris tiap kondisi ~24, tidak ada kolom PPG kosong total, tidak ada gap waktu besar).
   Kalau ada masalah di satu kondisi, ulangi **kondisi itu saja** selagi subjek masih di tempat —
   jauh lebih murah daripada baru sadar datanya rusak saat analisis, setelah subjek pulang.

**Setelah semua subjek:** pindahkan seluruh file ke
`D:\ITERA 2026\TA\Pengujian_10_Subjek_Multikondisi\data_mentah\` sesuai rencana asli.

---

## 5. Masih terbuka (di luar cakupan addendum ini, tetap perlu dari rencana asli)

- Alat pulse oximeter referensi yang dipakai (merek/model, akurasi AAMI EC13/ISO 80601-2-61).
- Perlu izin etik penelitian atau tidak (cek ke pembimbing/institusi).
- Kriteria inklusi/eksklusi final (cross-check ke draf TA Bab 3).
- Firmware penulisan SD card itu sendiri belum ditulis — bisa dikerjakan begitu poin di atas
  (terutama pin SPI SD vs TFT) dikonfirmasi tidak bentrok.
