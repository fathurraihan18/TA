#ifndef RAW_STREAM_FORMAT_H
#define RAW_STREAM_FORMAT_H

// Format SATU baris sampel mentah untuk stream sinyal ke GUI lewat Serial (mode COM).
// Dipisah ke header sendiri supaya format ini bisa diuji di PC (host) dengan kode yang
// SAMA PERSIS dgn yang jalan di ESP32 (lihat uji di scratchpad: host_rawformat_test).
//
//   RAW,<ms>,<ecg_raw>,<ecg_ac>,<leads_off>,<ir>,<red>,<ppg_fresh>,<r_peak>,<ppg_beat>
//
//   ms         millis() ESP32 (jam yg SAMA dgn ts_ms di baris WINDOW -> bisa dicocokkan)
//   ecg_raw    ADC AD8232 mentah 0..4095
//   ecg_ac     ecg_raw dikurangi baseline lambat (yg diproses detektor aritmia)
//   leads_off  1 = elektroda ECG lepas
//   ir, red    nilai FIFO MAX30102 terakhir
//   ppg_fresh  1 = ir/red adalah sampel PPG BARU di tick ini (PPG 100 Hz, ECG 200 Hz,
//              jadi tiap sampel PPG muncul 2x; flag ini membuang duplikatnya)
//   r_peak     1 = R-peak yg DIPAKAI detektor terdeteksi di sampel ini
//   ppg_beat   1 = denyut PPG yg DIPAKAI detektor terdeteksi di tick ini
#include <stdio.h>
#include <stddef.h>

static inline int formatRawLine(char *buf, size_t cap, unsigned long ms, int ecgRaw, int ecgAC,
                                bool leadsOff, long ir, long red,
                                bool ppgFresh, bool rPeak, bool ppgBeat) {
  return snprintf(buf, cap, "RAW,%lu,%d,%d,%d,%ld,%ld,%d,%d,%d\n", ms, ecgRaw, ecgAC,
                  leadsOff ? 1 : 0, ir, red, ppgFresh ? 1 : 0, rPeak ? 1 : 0, ppgBeat ? 1 : 0);
}

#endif // RAW_STREAM_FORMAT_H
