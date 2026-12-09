/**
 * AppsScript_TerimaData.gs  (v3)
 * ------------------------------
 * Tempel kode ini ke Apps Script yang terhubung ke spreadsheet "ECG PPG"
 * (Extensions > Apps Script), lalu deploy sebagai Web App (lihat langkah di
 * bawah). Dua pengirim memakai URL Web App yang sama:
 *
 *  1. logger_pengujian_subjek.py: satu baris JSON per window, ditambahkan
 *     sebagai baris baru di Sheet1 (perilaku v2, TIDAK berubah).
 *  2. Kalibrasi_ECG\kalibrasi_ecg.py: payload {"action":"kalibrasi", ...}
 *     berisi baris per kondisi untuk tab Kal_1_Normal, Kal_2_Segitiga,
 *     Kal_3_Amplitudo, Kal_4_Respons. Tab dibuat otomatis (header, bekukan
 *     baris dan kolom, warna LULUS/GAGAL, pita baris). Baris dengan sesi +
 *     kondisi yang sama DIGANTI, bukan ditambah, jadi kirim ulang aman.
 *     Kolom terakhir tiap tab (catatan_operator) tidak pernah ditimpa.
 *     Tab Kal_Ringkasan (rumus) dan Kal_Info dibuat/diperbarui otomatis.
 *
 * PERUBAHAN v3:
 *  - doGet mengembalikan {"kalibrasi":3}: kalibrasi_ecg.py memeriksa ini
 *    sebelum mengirim, karena v2 akan menambah baris kosong ke Sheet1 bila
 *    menerima payload kalibrasi.
 *  - doPost cabang "kalibrasi" (di atas). Cabang logger tetap sama.
 *
 * PERUBAHAN v2:
 *  - Kolom "received_wall_clock" ikut tersimpan; header yang kurang ditambah
 *    otomatis; LockService mengantre kiriman yang bertumpuk.
 */
var HEADERS = [
  "subject_id", "kondisi", "timestamp_unix_ms", "t_rel_s",
  "verdict", "prob", "beat_count_window",
  "bpm_ecg", "bpm_ppg", "rmssd_ppg",
  "cv_rr", "r_amp_mean", "qrs_width_mean", "qrs_width_std",
  "st_level_mean", "st_level_std",
  "ref_hr_pulseox", "ref_spo2_pulseox", "catatan_operator",
  "received_wall_clock"
];

function doGet() {
  return json_({ kalibrasi: 3 });
}

function doPost(e) {
  var lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    var data = JSON.parse(e.postData.contents);
    if (data.action === 'kalibrasi') {
      return json_(kalibrasi_(data));
    }
    var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Sheet1');
    ensureHeaders_(sheet);
    var row = HEADERS.map(function (h) {
      return (data[h] !== undefined && data[h] !== null) ? data[h] : "";
    });
    sheet.appendRow(row);
  } finally {
    lock.releaseLock();
  }
  return json_({ status: "ok" });
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function ensureHeaders_(sheet) {
  if (sheet.getLastRow() === 0) {
    sheet.appendRow(HEADERS);
    return;
  }
  var have = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
  for (var i = have.length; i < HEADERS.length; i++) {
    sheet.getRange(1, i + 1).setValue(HEADERS[i]);
  }
}

// ───────────────────────── kalibrasi ─────────────────────────
var KEY_COLS = [0, 2];   // kolom sesi dan kondisi: kunci baris

function kalibrasi_(data) {
  var ss = SpreadsheetApp.getActiveSpreadsheet(), n = 0;
  Object.keys(data.tabs).forEach(function (name) {
    var t = data.tabs[name];
    var sh = ss.getSheetByName(name) || newTab_(ss, name, t.headers);
    n += upsert_(sh, t.rows);
  });
  if (data.info) info_(ss, data.info);
  ringkasan_(ss, data.sesi);
  return { status: "ok", rows: n };
}

function newTab_(ss, name, headers) {
  var sh = ss.insertSheet(name), w = headers.length;
  sh.getRange(1, 1, sh.getMaxRows(), w).applyRowBanding(SpreadsheetApp.BandingTheme.LIGHT_GREY, true, false);
  sh.getRange(1, 1, 1, w).setValues([headers]).setFontWeight("bold").setBackground("#1F3864").setFontColor("#FFFFFF");
  sh.setFrozenRows(1);
  sh.setFrozenColumns(3);
  headers.forEach(function (h, i) { sh.setColumnWidth(i + 1, Math.max(80, 9 * h.length + 24)); });
  var rules = [];
  headers.forEach(function (h, i) {
    if (h.indexOf("hasil_") !== 0) return;
    var rg = sh.getRange(2, i + 1, sh.getMaxRows() - 1, 1);
    [["LULUS", "#C6EFCE"], ["GAGAL", "#FFC7CE"]].forEach(function (p) {
      rules.push(SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo(p[0]).setBackground(p[1]).setRanges([rg]).build());
    });
  });
  sh.setConditionalFormatRules(rules);
  return sh;
}

// Ganti baris dengan sesi + kondisi yang sama, selain itu tambahkan di bawah.
// Hanya row.length kolom pertama yang ditulis: catatan_operator (terakhir) aman.
function upsert_(sh, rows) {
  var last = sh.getLastRow(), index = {};
  if (last >= 2) {
    sh.getRange(2, 1, last - 1, 3).getValues().forEach(function (r, i) {
      index[r[KEY_COLS[0]] + "|" + r[KEY_COLS[1]]] = i + 2;
    });
  }
  rows.forEach(function (row) {
    var key = row[KEY_COLS[0]] + "|" + row[KEY_COLS[1]];
    var r = index[key];
    if (!r) { r = ++last; index[key] = r; }
    sh.getRange(r, 1, 1, row.length).setValues([row.map(function (v) { return v === null ? "" : v; })]);
  });
  return rows.length;
}

function info_(ss, rows) {
  var sh = ss.getSheetByName("Kal_Info") || ss.insertSheet("Kal_Info");
  sh.clear();
  sh.getRange(1, 1, rows.length, 3).setValues(rows);
  sh.getRange(1, 1, 1, 3).setFontWeight("bold").setBackground("#1F3864").setFontColor("#FFFFFF");
  sh.setColumnWidth(1, 190); sh.setColumnWidth(2, 260); sh.setColumnWidth(3, 520);
}

function col_(n) {   // 1 -> A
  var s = "";
  for (; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + (n - 1) % 26) + s;
  return s;
}

// Ringkasan semua dengan rumus atas tab Kal_<angka>_*; sesi di B1 dapat diganti.
function ringkasan_(ss, sesi) {
  var sh = ss.getSheetByName("Kal_Ringkasan") || ss.insertSheet("Kal_Ringkasan");
  sh.clear();
  var rows = [
    ["Sesi yang diringkas", sesi, "Terisi otomatis dengan sesi terakhir yang dikirim; boleh diganti dengan sesi lain (kolom sesi pada tiap tab).", "", "", ""],
    ["", "", "", "", "", ""],
    ["Uji", "Jumlah kondisi", "Lulus IEC", "Lulus IEC (%)", "Lulus TA", "Lulus TA (%)"]
  ];
  var tabs = ss.getSheets().map(function (s) { return s.getName(); })
    .filter(function (n) { return /^Kal_\d/.test(n); }).sort();
  tabs.forEach(function (name) {
    var hdr = ss.getSheetByName(name).getRange(1, 1, 1, ss.getSheetByName(name).getLastColumn()).getValues()[0];
    var q = "'" + name + "'!", r = rows.length + 1;
    var lulus = function (h) {
      var i = hdr.indexOf(h) + 1;
      return i ? '=COUNTIFS(' + q + '$A$2:$A,$B$1,' + q + '$' + col_(i) + '$2:$' + col_(i) + ',"LULUS")' : "";
    };
    var pct = function (c, h) { return hdr.indexOf(h) >= 0 ? '=IF(B' + r + '=0,"",' + c + r + '/B' + r + ')' : ""; };
    rows.push([name, '=COUNTIFS(' + q + '$A$2:$A,$B$1)', lulus("hasil_iec"), pct("C", "hasil_iec"), lulus("hasil_ta"), pct("E", "hasil_ta")]);
  });
  sh.getRange(1, 1, rows.length, 6).setValues(rows);
  sh.getRange(1, 1, 1, 1).setFontWeight("bold");
  sh.getRange(3, 1, 1, 6).setFontWeight("bold").setBackground("#1F3864").setFontColor("#FFFFFF");
  if (rows.length > 3) {
    sh.getRange(4, 4, rows.length - 3, 1).setNumberFormat("0.0%");
    sh.getRange(4, 6, rows.length - 3, 1).setNumberFormat("0.0%");
  }
  sh.setColumnWidth(1, 190);
  for (var c = 2; c <= 6; c++) sh.setColumnWidth(c, 120);
}

/**
 * LANGKAH DEPLOY
 *
 * Pertama kali:
 *  1. Buka spreadsheet "ECG PPG" > Extensions > Apps Script.
 *  2. Hapus kode lama, tempel SELURUH isi file ini, klik Save.
 *  3. Deploy > New deployment > ikon gerigi > "Web app".
 *     Execute as: Me | Who has access: Anyone > Deploy > Authorize access.
 *  4. Salin "Web app URL" ke kolom Apps Script di GUI.
 *
 * UPDATE dari v1/v2 (URL TIDAK berubah, logger_config.json tidak perlu diubah):
 *  1. Tempel isi file ini menggantikan kode lama, klik Save.
 *  2. Deploy > Manage deployments > ikon pensil di deployment yang ada.
 *  3. Version: "New version" > Deploy.
 *  (Hanya Save TIDAK cukup -- URL tetap menjalankan versi lama sampai
 *   dibuat versi baru.)
 *  Pengecekan: buka URL Web App di browser; harus tampil {"kalibrasi":3}.
 */
