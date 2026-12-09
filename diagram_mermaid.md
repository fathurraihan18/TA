# Diagram Mermaid — Skripsi Muhammad Fathur Raihan
# "Implementasi Model LightGBM pada ESP32 untuk Pemantauan Aritmia"
#
# CARA IMPORT KE DRAW.IO:
# 1. Buka draw.io (app.diagrams.net)
# 2. Extras → Edit Diagram
# 3. Klik tombol "Close" lalu pilih format "Mermaid"
# 4. Paste kode Mermaid di bawah → OK
# -- ATAU --
# 1. File → Import From → URL / Text
# 2. Paste kode Mermaid langsung

---

## DIAGRAM ALIR PENELITIAN (Mermaid Flowchart)

```mermaid
flowchart TD
    A([MULAI]) --> B[Studi Literatur\nECG, PPG, LightGBM, TinyML, m2cgen, HRV]
    B --> C[Perancangan Sistem\nBlok Diagram & Spesifikasi Komponen]
    C --> D[Perancangan Perangkat Keras\nSkematik Rangkaian & Konfigurasi Pin ESP32]
    D --> E[Pengembangan Firmware Akuisisi\nArduino IDE - ADC 500Hz - I2C 100Hz]
    E --> F[Kalibrasi & Verifikasi Sensor\nAD8232: RR Interval  |  MAX30102: BPM vs Referensi]
    F --> G{Sensor Valid?\nCV < 5%\nDeviasi BPM <= 5}
    G -- Tidak --> H[Perbaiki / Ganti Komponen\nCek koneksi & firmware]
    H --> F
    G -- Ya --> I[Pra-Pemrosesan Data MIT-BIH\nBandpass Filter Butterworth 0.5-40Hz\nNormalisasi Z-Score - Segmentasi Window 10s]
    I --> J[Ekstraksi Fitur ECG & PPG\nBPM - Mean RR - SDNN - RMSSD\nPulse Interval - PPG Amplitude]
    J --> K[Penanganan Class Imbalance\nSMOTE pada Data Latih]
    K --> L[Pelatihan Model LightGBM\nStratified 5-Fold CV - Split 80:20]
    L --> M[Optimasi Hyperparameter\nBayesian Optimization\nnum_leaves, max_depth, n_estimators\nlearning_rate, reg_alpha, reg_lambda]
    M --> N[Evaluasi Model\nConfusion Matrix\nAccuracy - Sensitivity - Specificity\nF1-Score - AUC-ROC]
    N --> O{Akurasi >= 85%?\nF1-Score >= 0,82?}
    O -- Tidak --> M
    O -- Ya --> P[Konversi Model ke Kode C\nm2cgen: export_to_c\nHasil: file .c murni]
    P --> Q[Deployment ke ESP32\nIntegrasi kode C ke Firmware Arduino]
    Q --> R[Verifikasi Numerik\nPython Model vs C Model\npada 100 Sampel Identik]
    R --> S{Prediksi Model Python\n= Prediksi Model C?}
    S -- Tidak --> T[Periksa & Perbaiki Konversi\nCek numerik & floating point]
    T --> P
    S -- Ya --> U[Pengujian Offline\nValidasi Model C di ESP32\nvs Python - Test Set MIT-BIH]
    U --> V[Pengujian Efisiensi ESP32\nRAM Usage - Ukuran Model Flash\nWaktu Inferensi 100x Pengukuran]
    V --> W[Pengujian Online\n10 Subjek Sehat\nPurposive Sampling]
    W --> X[Evaluasi Performa Sistem\nAkurasi on-device - Stabilitas >= 4 jam\nReal-time Classification]
    X --> Y{Semua Kriteria\nKeberhasilan\nTerpenuhi?\nTabel 3.13}
    Y -- Tidak --> Z[Analisis Penyebab Kegagalan\n& Perbaiki Parameter Sistem]
    Z --> W
    Y -- Ya --> AA[Interpretasi Hasil & Pengujian Hipotesis\nWilson Score CI - One-sample t-test]
    AA --> AB[Kesimpulan & Saran]
    AB --> AC([SELESAI])
```

---

## BLOK DIAGRAM ARSITEKTUR SISTEM (Mermaid Block Diagram)

> Catatan: Untuk blok diagram yang lebih detail dengan swimlane/container,
> gunakan file `diagram_blok_sistem.drawio` yang dapat di-import langsung ke draw.io.

```mermaid
flowchart LR
    subgraph INPUT["SUBSISTEM AKUISISI SINYAL"]
        direction TB
        EL[Elektroda ECG\n3 Sadapan Ag/AgCl]
        AD[Sensor ECG AD8232\nSingle-lead - Gain 100x\n0.5-40 Hz - ADC 12-bit - 500 Hz]
        PP[Sensor PPG MAX30102\nLED 660nm & 880nm\nI2C - 18-bit ADC - 100 Hz]
        EL --> AD
    end

    subgraph ESP32["SUBSISTEM PEMROSESAN & INFERENSI\n— ESP32 DevKitC V4 @ 240MHz | RAM 520KB | Flash 4MB —"]
        direction TB
        F1[Bandpass Filter Butterworth\nOrde 4 - Cutoff 0.5 - 40 Hz\nBiquad IIR On-device]
        F2[Deteksi R-peak ECG & Puncak PPG\nPan-Tompkins + Adaptive Threshold]
        F3[Segmentasi Window 10s - Overlap 50%\n+ Normalisasi Z-Score]
        F4[Ekstraksi Fitur HRV\nBPM - Mean RR - SDNN - RMSSD\nPulse Interval - PPG Amplitude]
        F5[Inferensi LightGBM\nKode C via m2cgen\nNormal / Aritmia]
        F6[Rule-Based Thresholding\nBPM > 100 = Takikardia\nBPM < 60 = Bradikardia]
        F1 --> F2 --> F3 --> F4 --> F5 --> F6
    end

    subgraph OUTPUT["SUBSISTEM OUTPUT & VISUALISASI"]
        direction TB
        O1[LCD TFT ILI9341\n2.8 inci - 240x320 px - SPI]
        O2[Hasil: Normal / Aritmia\nTakikardia / Bradikardia]
        O3[Nilai BPM Real-Time]
        O4[Grafik Sinyal ECG & PPG]
        O5[Indikator Visual Peringatan]
        O1 --> O2 --> O3 --> O4 --> O5
    end

    subgraph DAYA["SUBSISTEM CATU DAYA"]
        direction LR
        B1[Baterai Li-Ion 18650\n3.7V - 3000 mAh] --> B2[Modul TP4056\nCharger + Proteksi] --> B3[Step-up MT3608\nBoost Converter 5V] --> B4[ESP32 VIN 5V\n-> 3.3V Internal]
    end

    DB[(MIT-BIH Arrhythmia DB\nPhysioNet - 47 Rekaman\nOffline Training)]

    AD -- ADC GPIO39\n12-bit - 500 Hz --> ESP32
    PP -- I2C GPIO21/22\n100 Hz --> ESP32
    ESP32 -- SPI GPIO18/19/23\nKlasifikasi + BPM --> OUTPUT
    DB -. Training Offline .-> ESP32
    DAYA -- Suplai Daya --> ESP32
    DAYA -- Suplai Daya --> INPUT
```

---

## CATATAN PENGGUNAAN

### File yang tersedia:
| File | Format | Kegunaan |
|------|--------|----------|
| `diagram_blok_sistem.drawio` | draw.io XML | Import langsung ke draw.io — lebih detail & rapi |
| `diagram_alir_penelitian.drawio` | draw.io XML | Import langsung ke draw.io — flowchart lengkap |
| `diagram_mermaid.md` (file ini) | Mermaid | Paste ke draw.io via Extras → Edit Diagram |

### Cara Import File .drawio ke draw.io:
1. Buka **draw.io** → [app.diagrams.net](https://app.diagrams.net)
2. **File** → **Import From** → **Device**
3. Pilih file `.drawio`
4. Edit sesuai kebutuhan (tambahkan gambar, ubah ukuran)

### Cara Paste Mermaid ke draw.io:
1. Buka draw.io → buat diagram baru
2. **Extras** → **Edit Diagram**
3. Hapus konten, pilih format **"Mermaid"** di dropdown
4. Paste kode Mermaid → **OK**

### Elemen yang Perlu Ditambahkan Manual di draw.io:
- Nomor halaman (Gambar 3.1, Gambar 3.2)
- Keterangan/legenda simbol flowchart
- Penyesuaian ukuran teks sesuai template ITERA
- Ekspor ke format PNG/SVG untuk dimasukkan ke dokumen Word
