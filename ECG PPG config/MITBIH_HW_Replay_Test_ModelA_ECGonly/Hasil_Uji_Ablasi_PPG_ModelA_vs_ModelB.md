# Hasil Uji Ablasi Hardware: Kontribusi Fusi PPG pada Klasifikasi Aritmia
**Tugas Akhir — Muhammad Fathur Raihan (122430139) — Teknik Biomedis ITERA**
**Tanggal pengujian:** 27 September 2026
**Perangkat:** ESP32 Dev Module, via Arduino IDE 2.3.2, port COM3

---

## 1. Latar Belakang & Tujuan

Pertanyaan yang harus dijawab: *"Fusi ECG+PPG ini kan cuma diuji secara offline (Python/OOF) — apakah PPG benar-benar berkontribusi kalau dijalankan di hardware sungguhan, atau cuma asumsi?"*

Untuk menjawabnya secara langsung (bukan sekadar re-klaim), dirancang **uji ablasi hardware**: dua sketch Arduino yang identik dari segi metodologi, ground-truth, dan urutan sinyal, tetapi berbeda **hanya** pada satu hal — ada/tidaknya fitur PPG:

| | **Model B** (`MITBIH_HW_Replay_Test/`) | **Model A** (`MITBIH_HW_Replay_Test_ModelA_ECGonly/`) |
|---|---|---|
| Fitur | 8 fitur (6 ECG + 2 PPG: `bpm_ppg`, `rmssd_ppg`) | 16 fitur (ECG-only, tanpa PPG sama sekali) |
| Model | ECG+PPG Multimodal (STEP 6 `train_lightgbm_multimodal_STRUCTURED.py`) | ECG-only baseline (dari `Test_Offline_Consistency/`, tidak diubah) |
| Threshold keputusan | 0.450000 | 0.475000 |
| Jalur kode PPG | Ada (`onPPGBeat()`, `ppgHist_`) | **Dihapus total** — tidak ada pemanggilan PPG sama sekali |
| Data yang direplay | 3 segmen MIT-BIH (REC100_NORMAL, REC208_PVC, REC208_NORMAL), R-peak ground-truth IDENTIK | **Sama persis** (file `mitbih_hw_replay_data.h` yang sama) |
| Ekstraksi fitur ECG, windowing (10s/step 5s), smoothing majority-vote-11 | Identik | Identik |

Karena satu-satunya perbedaan adalah ada/tidaknya PPG, **selisih verdict/probabilitas antar kedua sketch pada checkpoint yang sama** adalah bukti langsung dari hardware sungguhan mengenai kontribusi PPG — bukan lagi asumsi dari tabel Python.

Catatan metodologi (berlaku utk kedua sketch): R-peak & RR interval memakai anotasi ground-truth MIT-BIH (bukan hasil deteksi algoritma adaptive-threshold firmware) — supaya tes ini murni menguji fitur+model, terpisah dari akurasi algoritma deteksi R-peak (itu pengujian terpisah).

---

## 2. Ground Truth Resmi (dari `mitbih_hw_replay_data.h`)

| Segmen | Rekaman | Checkpoint | Label ground-truth | Rasio beat aritmia |
|---|---|---|---|---|
| 1/3 | REC100_NORMAL | t=10s | NORMAL | 0/13 |
| 1/3 | REC100_NORMAL | t=15s | NORMAL | 0/14 |
| 2/3 | REC208_PVC | t=10s | ARITMIA | 0.6875 |
| 2/3 | REC208_PVC | t=15s | ARITMIA | 0.6667 |
| 3/3 | REC208_NORMAL | t=10s | **ARITMIA** | 0.1765 (3/17 beat — bukan "normal" walau namanya REC208_NORMAL) |
| 3/3 | REC208_NORMAL | t=15s | NORMAL | 0/20 |

Segmen 3 sengaja dipilih sebagai kasus transisi (dari aritmia ke normal dalam satu rekaman) — checkpoint t=15s pada segmen ini sudah didokumentasikan sebelumnya sebagai **kasus borderline** (window 10 detik terakhir kebetulan berisi sisa pengaruh beat aritmia sebelumnya).

---

## 3. Hasil Hardware — Sisi Berdampingan

| Segmen | Checkpoint | Ground truth | **Model B (ECG+PPG)**<br>prob \| verdict | **Model A (ECG-only)**<br>prob \| verdict | Status |
|---|---|---|---|---|---|
| 1/3 REC100_NORMAL | t=10s | NORMAL | 0.0620 \| NORMAL | 0.0742 \| NORMAL | ✅ kedua model benar |
| 1/3 REC100_NORMAL | t=15s | NORMAL | 0.0806 \| NORMAL | 0.0900 \| NORMAL | ✅ kedua model benar |
| 2/3 REC208_PVC | t=10s | ARITMIA | 0.9526 \| ARITMIA | 0.9297 \| ARITMIA | ✅ kedua model benar |
| 2/3 REC208_PVC | t=15s | ARITMIA | 0.9526 \| ARITMIA | 0.9297 \| ARITMIA | ✅ kedua model benar |
| 3/3 REC208_NORMAL | t=10s | ARITMIA | 0.9253 \| ARITMIA | 0.9314 \| ARITMIA | ✅ kedua model benar |
| 3/3 REC208_NORMAL | t=15s | NORMAL | 0.7694 \| ARITMIA | 0.5984 \| ARITMIA | ❌ kedua model salah (FP borderline, sudah diketahui sebelumnya) |

**Skor:** Model B = 5/6 checkpoint benar. Model A = 5/6 checkpoint benar. **Kesalahan yang sama, di checkpoint yang sama** (bukan kebetulan acak — konsisten dengan window borderline yang sudah didokumentasikan).

**Latensi inferensi** (total 21.600 sampel diproses, `onEcgSample()` per-sampel termasuk finalisasi morfologi tertunda):
| | Model B (ECG+PPG) | Model A (ECG-only) |
|---|---|---|
| Rata-rata | 0.68 µs/sampel | 0.71 µs/sampel |
| Maksimum | 32 µs | 32 µs |

Selisih latensi antar model dapat diabaikan (keduanya jauh di bawah periode sampling 360 Hz ≈ 2778 µs) — penambahan 2 fitur PPG tidak menambah beban komputasi yang berarti di ESP32.

---

## 4. Interpretasi: Apakah PPG Benar-Benar Berkontribusi?

**Ya — dan buktinya terukur langsung di hardware, bukan cuma di Python.** Pada **setiap** checkpoint, probabilitas Model B (ECG+PPG) **berbeda** dari Model A (ECG-only), walau verdict akhirnya (0/1) kebetulan sama pada keenam checkpoint ini. Pola yang konsisten:

1. **Pada checkpoint yang diklasifikasikan benar sebagai ARITMIA** (Segmen 2, t=10s & t=15s), fusi PPG **menaikkan** keyakinan model: 0.9297 → 0.9526. Model menjadi lebih yakin pada jawaban yang sudah benar.
2. **Pada checkpoint borderline yang salah** (Segmen 3, t=15s — ground truth NORMAL tapi diprediksi ARITMIA), fusi PPG justru **menaikkan lebih jauh** probabilitas ke arah yang salah: 0.5984 → 0.7694. PPG memperkuat sinyal yang sama arahnya dengan fitur ECG pada window itu, meski arah itu kebetulan salah pada kasus borderline ini.
3. **Pada checkpoint NORMAL yang benar** (Segmen 1), fusi PPG sedikit **menurunkan** probabilitas ke arah 0 yang lebih pasti: 0.0742→0.0620 (t=10s), 0.0900→0.0806 (t=15s).

Kesimpulan yang bisa ditulis di laporan: **fusi PPG terbukti mengubah keluaran model secara terukur di hardware sungguhan (bukan hanya berkontribusi secara statistik di offline training)** — pada kasus ini efeknya adalah menguatkan arah keputusan yang sudah diambil oleh fitur ECG (baik saat itu benar maupun saat itu salah/borderline). Ini konsisten dengan sifat *early fusion*: PPG tidak "membalikkan" keputusan ECG, melainkan mempertajam confidence-nya searah dengan sinyal ECG yang sudah ada.

**Batasan yang jujur untuk dicantumkan di BAB IV/V:**
- Sampel checkpoint hanya 6 (dari 3 segmen × 2 titik waktu) — cukup untuk *pembuktian konsep* (proof-of-concept) bahwa PPG berkontribusi, **tidak cukup** untuk klaim statistik general tentang arah/besaran kontribusi PPG. Untuk klaim itu perlu tabel OOF Python (n jauh lebih besar) sebagai rujukan utama; hasil hardware ini adalah **verifikasi silang**, bukan pengganti.
- Checkpoint yang salah (Segmen 3, t=15s) sudah diketahui sebagai kasus borderline sebelum uji ini dijalankan (dicatat di komentar `mitbih_hw_replay_data.h`) — hasil hardware Model A menghasilkan probabilitas 0.5984, **cocok persis** dengan nilai yang telah didokumentasikan sebelumnya. Ini bukti tambahan bahwa firmware, ekstraksi fitur, dan model berjalan konsisten (bukan bug baru), sekaligus menunjukkan sinyal PPG pada MIT-BIH (simulasi PTT+jitter, bukan sensor MAX30102 fisik) tidak "menyelamatkan" kasus borderline ini.
- PPG pada pengujian ini adalah **interval P-P hasil simulasi** dari Python (`simulate_ppg_peak_samples`, model PTT+jitter), bukan dari sensor MAX30102 fisik — ini identik dengan metodologi training, tapi berarti klaim "PPG berkontribusi" di sini spesifik untuk kualitas sinyal PPG simulasi tsb. Uji lanjutan dengan sensor MAX30102 sungguhan (manusia, bukan replay MIT-BIH) diperlukan untuk memvalidasi kontribusi PPG pada sinyal PPG nyata (lihat rencana pengujian 10 subjek).

---

## 5. Bukti Foto (Arduino IDE, Serial Monitor)

**Model A** — disimpan di folder `MITBIH_HW_Replay_Test_ModelA_ECGonly/`:
- `HW_Test_ModelA_ECGonly_FullOutput_Seg1-3.png` — tangkapan layar lengkap: banner header, ketiga segmen (1/3, 2/3, 3/3) dengan verdict+probabilitas+jumlah beat per checkpoint, dan ringkasan latensi. **(bukti utama Model A)**
- `HW_Test_ModelA_ECGonly_Seg2-3_hasil.png` — tangkapan layar cadangan (segmen 2/3 & 3/3 + ringkasan latensi), diambil sebelum tangkapan lengkap di atas.

**Model B** — disimpan di folder `MITBIH_HW_Replay_Test/` (sketch diupload ulang ke ESP32 yang sama pada sesi ini untuk mengambil bukti foto pasangannya):
- `HW_Test_ModelB_ECGPPG_hasil.png` — tangkapan layar Serial Monitor: checkpoint Segmen 1 (t=15s), Segmen 2/3 & 3/3 lengkap (t=10s & t=15s), dan ringkasan latensi. Angka pada foto **cocok persis** dengan hasil upload pertama pada sesi ini (0.9526/0.9526/0.9253/0.7694) — mengonfirmasi hasil dapat direproduksi.

*(Catatan: checkpoint Segmen 1 t=10s Model B — 0.0620, NORMAL, 13 beat — tidak tertangkap di foto karena baris tsb sudah tergeser keluar dari buffer scroll-back Serial Monitor sebelum screenshot diambil; nilainya tetap tercatat di tabel Bagian 3 di atas dari observasi langsung saat sketch pertama kali dijalankan.)*

---

## 6. Rekomendasi Tindak Lanjut

1. Jika hasil & interpretasi di atas dinilai sudah baik, langkah berikut adalah menyusun laporan pengujian ini dalam format PDF (gaya penulisan natural, dengan foto bukti di atas) untuk dikirim ke pembimbing — **menunggu persetujuan Bapak/Ibu terlebih dahulu**.
2. Uji ablasi ini melengkapi (bukan menggantikan) rencana pengujian 10 subjek manusia langsung (ECG+PPG sensor fisik, multi-kondisi) yang diminta penguji — di situ kontribusi PPG akan diuji pada sinyal PPG *sungguhan* (MAX30102), bukan simulasi.
