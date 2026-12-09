# ESP32 + ILI9341 3.5" TFT + XPT2046 Touch — Panduan Pengujian

## Library yang Dibutuhkan

Install melalui **Arduino IDE → Tools → Manage Libraries**:

| Library               | Dibuat oleh      | Versi (min) |
|-----------------------|------------------|-------------|
| Adafruit ILI9341      | Adafruit         | 1.5.x       |
| Adafruit GFX Library  | Adafruit         | 1.11.x      |
| XPT2046_Touchscreen   | Paul Stoffregen  | 1.4.x       |

---

## Peta Pin — TANPA KONFLIK

### 🔵 SPI Bus Bersama (dipakai LCD dan Touch)

| Fungsi SPI | GPIO ESP32 | Keterangan                         |
|-----------|------------|------------------------------------|
| MOSI      | **GPIO 23** | Data dari ESP32 ke LCD/Touch       |
| MISO      | **GPIO 19** | Data dari LCD/Touch ke ESP32       |
| SCK       | **GPIO 18** | Clock SPI                          |

### 🟢 Pin Eksklusif LCD ILI9341

| Pin LCD | GPIO ESP32 | Keterangan               |
|---------|------------|--------------------------|
| VCC     | 3V3        | Suplai daya 3.3V         |
| GND     | GND        | Ground                   |
| CS      | **GPIO 27** | Chip Select LCD         |
| D/C     | **GPIO 14** | Register Data/Command   |
| RESET   | **GPIO 13** | Hard Reset LCD          |

### 🟡 Pin Eksklusif XPT2046 Touch

| Pin Touch | GPIO ESP32 | Keterangan                        |
|-----------|------------|-----------------------------------|
| T_CS      | **GPIO 25** | Chip Select Touch (≠ LCD CS)    |
| T_IRQ     | **GPIO 26** | Interrupt sinyal sentuhan         |

> **Kunci:** LCD dan Touch berbagi `MOSI/MISO/SCK` yang sama,
> tetapi **CS berbeda** (`GPIO 27` vs `GPIO 25`) sehingga tidak ada konflik.

---

## Konfigurasi Arduino IDE

1. **Board:** `ESP32 Dev Module` (atau sesuai devkit Anda)  
2. **Upload Speed:** `115200`  
3. **Partition Scheme:** Default  
4. **Flash Size:** `4MB`

---

## Fitur Kode

| Layar        | Fungsi                                                    |
|--------------|-----------------------------------------------------------|
| Splash Screen| Tampil 3 detik, info hardware, status inisialisasi        |
| Peta Pin     | Menampilkan tabel pin LCD & Touch di layar TFT            |
| Color Bar    | Uji 8 warna + gradien abu-abu untuk cek kualitas piksel   |
| Touch Test   | Gambar titik di koordinat yang disentuh + log Serial      |

---

## Kalibrasi Layar Sentuh

Jika titik sentuh meleset dari posisi sesungguhnya, sesuaikan konstanta
berikut di awal sketch:

```cpp
#define TOUCH_X_MIN   200   // ← nilai raw saat sentuh tepi kiri
#define TOUCH_X_MAX   3700  // ← nilai raw saat sentuh tepi kanan
#define TOUCH_Y_MIN   200   // ← nilai raw saat sentuh tepi atas
#define TOUCH_Y_MAX   3700  // ← nilai raw saat sentuh tepi bawah
```

Baca nilai mentah dari **Serial Monitor** (baud 115200) saat menyentuh
keempat sudut layar.

---

## Sumber Daya

- [Adafruit ILI9341 Library](https://github.com/adafruit/Adafruit_ILI9341)
- [XPT2046_Touchscreen Library](https://github.com/PaulStoffregen/XPT2046_Touchscreen)
- [Adafruit GFX Library](https://github.com/adafruit/Adafruit-GFX-Library)
