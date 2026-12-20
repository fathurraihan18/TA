# Video edukasi LinkedIn ARMOR (3 bab, 1080x1920, 30 fps)

Video vertikal 47,4 detik (tiga bab 16 detik dengan crossfade 0,3 detik) dan tiga klip bab terpisah. Gaya mengikuti referensi pengguna (poster dan animasi edukatif satu adegan per pertanyaan). Merek "Tech in 5" tidak ditiru; tempatnya diisi logo ARMOR sendiri.

## Isi
- `ARMOR_Einthoven_PPG_ML_full.mp4`: gabungan tiga bab, audio -17,2 LUFS, puncak -2,9 dBFS.
- `ARMOR_ch1.mp4`: Einthoven, apakah sadapan membaca jantung atau selisih dua stiker.
- `ARMOR_ch2.mp4`: klip jari, apakah sensor mengukur darah atau cahaya yang kembali (SpO2).
- `ARMOR_ch3.mp4`: ESP32, apakah melihat seluruh gelombang atau hanya delapan angka per jendela.
- `CAPTION_LINKEDIN_EN.txt`: caption siap tempel (2.740 karakter, batas LinkedIn 3.000).
- `onscreen_text.txt`: seluruh teks di layar (Inggris, sudah bebas tanda pisah panjang dan kutip lengkung).
- `src/`: sumber pembuat video (HTML/SVG/JS, Playwright, ffmpeg, sintesis audio numpy).

## Spesifikasi gaya yang diukur dari referensi
- Kanvas 1080x1920, latar gradasi abu sangat muda ke putih, margin 58 px.
- Judul dua baris huruf Computer Modern (KaTeX_Main) 50 px, subjudul abu 24 px berpola "Typical: ...; assumed ...", baris merek (logo bulat + nama) dan catatan miring di kanan.
- Ilustrasi di tengah, lingkaran zoom (r 145 sampai 190) dengan garis putus-putus abu, grafik berkurva penuh dengan titik dan garis vertikal yang bergerak, persamaan 36 px di bawah dengan angka tebal yang berubah tiap frame (hasil biru atau merah), catatan kaki miring 22 px dengan kata kunci berwarna.
- Palet: biru #185cd5, merah #d82d30, kulit #f4cca4, otot #f4ac9c, lemak #fce4bc, tulang #f1e5cb, tinta #0b090a. Garis tipis 2 px, arsiran diagonal untuk tulang dan logam, penunjuk lurus tipis dengan titik di benda.
- Setiap bab satu adegan kontinu 16 detik berbasis fisika sederhana, mulai dan berakhir dekat keadaan awal.
- Audio bukan musik: efek suara sinkron dengan kejadian (ping dan debam kecil tiap R-peak, bunyi oksimeter yang nadanya turun saat SpO2 turun, klik jendela dan nada alarm saat voting berbalik), -17 LUFS, stereo 44,1 kHz, AAC 192 kbps.

## Sumber angka
- Fisiologi: Einthoven I = LA - RA, II = LL - RA, III = LL - LA, I + III = II; model vektor jantung bidang frontal (gelombang P, Q, R, S, T sebagai pulsa Gauss), 75 BPM, ditampilkan 3 kali lebih lambat.
- Perangkat: README dan firmware (`.ino`, `ArrhythmiaDetector.cpp`): jendela 10 detik, langkah 5 detik, 8 fitur, 60 pohon kedalaman 3, ambang 0,45, voting 11 jendela dengan aturan `sum > smoothCount/2` (vonis pertama keluar sebelum 11 jendela terkumpul), SpO2 Maxim sebagai utama dan rumus linear sebagai cadangan lalu offset -2.
- Metrik di caption: OOF presisi 72,46%, F1 0,8055, sensitivitas 90,66% (dibulatkan 72,5%, 0,81, 90,7%); 12 subjek sehat MAE laju 1,31 BPM dan SpO2 1,89%; ESP32 dan Python identik 100/100; inferensi 0,226 ms.

## Hal yang perlu diketahui sebelum posting
1. Semua bentuk gelombang, angka fitur, probabilitas, dan penurunan SpO2 (98 ke 93 persen) di video adalah skenario ilustrasi, bukan rekaman sensor. Tertulis di catatan kanan atas tiap bab.
2. Rumus SpO2 di layar (100 - 23,3 x (R - 0,4)) adalah jalur cadangan di firmware; jalur utama adalah algoritma Maxim. Offset -2 tidak digambar di layar, hanya disebut di caption.
3. Perangkat hanya merekam Lead I (LA - RA); Lead II dan III di animasi untuk menjelaskan geometri. RL adalah elektroda referensi, LL tidak dipakai.
4. Target presisi 80% dan F1 0,82 belum tercapai; caption menyebutkannya.
5. Teks status di layar perangkat bahasa Indonesia (NORMAL, ARITMIA); label video bahasa Inggris.
6. Nama fitur di kartu disingkat (r_amp = r_amp_mean, qrs_w = qrs_width_mean, qrs_w sd = qrs_width_std, st = st_level_mean, st sd = st_level_std). Fitur amplitudo bergantung pada asumsi gain AD8232 1100 yang belum dikalibrasi.
7. Baterai tidak ditampilkan di video karena belum dipastikan mana yang terpasang (18650 + TP4056 atau PALO 103450).

## Membuat ulang
```
cd src && npm install
node render.js ch1 && node render.js ch2 && node render.js ch3      # frames/chN/0000..0479.png dan events_chN.json
for c in ch1 ch2 ch3; do python3 audio.py $c audio_${c}_raw.wav 0.1; done; python3 finalize.py ch1 ch2 ch3
ffmpeg ... (lihat build_video.sh)
```
Font KaTeX_Main ada di `src/fonts/` (lisensi MIT/OFL milik KaTeX).
