# Rekap pengujian ECG–PPG S01–S09

Sumber: `data_mentah/armor_data_gabungan.csv` dan file sinyal mentah yang tersimpan. Rekap ini tidak mengubah atau menimpa data sumber.

## Ringkasan pembacaan PPG terhadap PR pulse oximeter

Jumlah rekaman S01-S09: 702 window; pasangan bpm_ppg-PR yang tersedia: 667. bpm_ecg tidak dipakai sebagai referensi PR.

Bias rata-rata: **0.56 BPM**; MAE: **7.31 BPM**; RMSD: **11.26 BPM**; selisih absolut ≤5 BPM: **53.8%**.

| Kondisi | Pasangan | Bias PPG−PR (BPM) | MAE (BPM) | RMSD (BPM) | ≤5 BPM |
|---|---:|---:|---:|---:|---:|
| istirahat | 245 | 4.2 | 7.07 | 12.03 | 55.5% |
| lari | 225 | -2.45 | 9.9 | 13.6 | 40.4% |
| tenang | 197 | -0.53 | 4.66 | 6.2 | 67% |

## Temuan S06–S09

- **S06:** pengujian istirahat dan tenang terekam cukup panjang. Pasca-aktivitas hanya 14 window (sekitar 70 detik), lebih pendek dari target 120 detik. Ada 3 nilai `t_rel_s` negatif pada kondisi ini. Catatan operator menyebut subjek tertidur pada sesi tenang.
- **S07:** istirahat dan pasca-aktivitas memenuhi kira-kira 120 detik. Sesi tenang hanya 9 window (sekitar 45 detik), sehingga belum memenuhi target durasi. Catatan pasca-aktivitas menyebut denyut menurun setelah aktivitas.
- **S08:** ketiga kondisi memiliki jumlah window, tetapi pasca-aktivitas tersimpan dalam beberapa potongan dan muncul sebelum serta sesudah sesi lain. File mentah juga mencakup beberapa rekaman singkat saat mulai ulang. Pertahankan seluruh data, tetapi jangan gabungkan potongan itu seolah-olah satu sesi berurutan.
- **S09:** istirahat tercatat sekitar 160 detik dan tenang sekitar 80 detik; tidak ditemukan kondisi pasca-aktivitas. Sesi tenang lebih pendek dari target 120 detik.
- File mentah S06–S09 tersedia untuk semua subjek; pemeriksaan kolom `leads_off` menunjukkan 0% sampel berstatus elektroda lepas pada file yang ada. Ini hanya menunjukkan koneksi elektroda terdeteksi, bukan menjamin seluruh sinyal bebas noise.

## Interpretasi

S06–S09 menghasilkan 448 window berpasangan. Secara gabungan, bias PPG terhadap PR adalah **+2,41 BPM**, MAE **6,26 BPM**, RMSD **10,57 BPM**, dan 61,6% pasangan berada dalam ±5 BPM. Angka gabungan dipengaruhi penyimpangan besar pada S06 pasca-aktivitas dan S08 istirahat; tabel per kondisi pada CSV ringkasan memperlihatkan perbedaannya.

Jangan mengubah offset dari nilai gabungan ini. Selesaikan/ulang segmen yang kurang durasi atau terpotong, lalu analisis ulang semua pasangan tanpa memilih nilai yang dekat saja. Kolom `ref_spo2_pulseox` hanya berisi SpO₂ referensi; CSV ini tidak memiliki keluaran SpO₂ MAX30102, jadi akurasi SpO₂ alat belum dapat dihitung.

Nilai `verdict` dan `prob` adalah keluaran klasifikasi firmware. Label ARITMIA tidak dapat ditafsirkan sebagai diagnosis atau false positive tanpa ground truth EKG yang dinilai ahli.
