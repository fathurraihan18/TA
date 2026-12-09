"""Isi tabel Bab 4 (kalibrasi, subjek multikondisi) + lampiran ke draf TA Word."""
import copy, io, shutil, re, sys
import pandas as pd
import docx
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.table import Table

BASE = r"d:\ITERA 2026\TA"
DOCX = BASE + r"\FIX_Draf_TA_LAST_REVISI.docx"
SHEET = (r"C:\Users\ACER\.gemini\antigravity-ide\brain\7f5f6529-0f36-4089-8e76-6823f6874c8d"
         r"\.system_generated\steps\37\content.md")
YELLOW = "FFFF00"

shutil.copy(DOCX, BASE + r"\FIX_Draf_TA_LAST_REVISI_BACKUP_sebelum_tabel_bab4.docx")

# ---------------------------------------------------------------- data
t = open(SHEET, encoding="utf8").read()
sd = pd.read_csv(io.StringIO(t[t.find("subject_id"):]), on_bad_lines="skip")
KOND = ["istirahat", "tenang", "lari"]

# SpO2 alat (MAX30102) dari tangkapan layar (OCR), median per subjek-kondisi
ocr = pd.read_csv(BASE + r"\Pengujian_10_Subjek_Multikondisi\data_mentah\spo2_ocr_dari_png.csv")
ocr = ocr[ocr.spo2_alat.between(70, 100)]
ocr["kon"] = ocr.kondisi.map({"Duduk": "istirahat", "Berbaring": "tenang", "PascaAktivitas": "lari"})


def spo2_alat(sub, kon):
    g = ocr[(ocr.subjek == sub) & (ocr.kon == kon)].spo2_alat
    if len(g) < 5:  # terlalu sedikit frame untuk dilaporkan
        return None
    return dict(med=g.median(), sd=g.std(), n=len(g))


def stats(sub, kon):
    g = sd[(sd.subject_id == sub) & (sd.kondisi == kon)]
    if g.empty:
        return None
    p = g.dropna(subset=["bpm_ppg", "ref_hr_pulseox"])
    r = dict(n=len(g), npair=len(p), arit=100 * (g.verdict == 1).mean())
    if len(p):
        e = p.bpm_ppg - p.ref_hr_pulseox
        r.update(ref=p.ref_hr_pulseox.mean(), alat=p.bpm_ppg.mean(), bias=e.mean(),
                 mae=e.abs().mean(), rmse=(e ** 2).mean() ** .5,
                 w5=100 * (e.abs() <= 5).mean(), spo2=p.ref_spo2_pulseox.mean())
    return r


def f(x, nd=1):
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return ""
    return f"{x:.{nd}f}".replace(".", ",")


# ---------------------------------------------------------------- docx helpers
d = docx.Document(DOCX)
body = d.element.body
TNR = "Times New Roman"


def set_borders(cell, top=False, bottom=False):
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:tcBorders")):
        tcPr.remove(old)
    b = OxmlElement("w:tcBorders")
    for side, on in (("top", top), ("bottom", bottom)):
        if on:
            e = OxmlElement(f"w:{side}")
            e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4")
            e.set(qn("w:space"), "0"); e.set(qn("w:color"), "auto")
            b.append(e)
    tcPr.append(b)


def shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    s = OxmlElement("w:shd")
    s.set(qn("w:val"), "clear"); s.set(qn("w:color"), "auto"); s.set(qn("w:fill"), fill)
    tcPr.append(s)


def write(cell, text, size=8, bold=False, align="center", fill=None):
    p = cell.paragraphs[0]
    for r in list(p.runs):
        r._r.getparent().remove(r._r)
    pf = p.paragraph_format
    pf.space_before = Pt(1); pf.space_after = Pt(1)
    p.alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER, "left": WD_ALIGN_PARAGRAPH.LEFT}[align]
    r = p.add_run(text)
    r.font.name = TNR; r.font.size = Pt(size); r.bold = bold
    r._r.rPr.rFonts.set(qn("w:cs"), TNR); r._r.rPr.rFonts.set(qn("w:hAnsi"), TNR)
    if fill:
        shade(cell, fill)


def new_table(nrows, widths, hdr_rows):
    tb = d.add_table(rows=nrows, cols=len(widths))
    tbl = tb._tbl
    pr = tbl.tblPr
    for ch in list(pr):
        if ch.tag in (qn("w:tblStyle"), qn("w:tblW"), qn("w:jc"), qn("w:tblLayout"), qn("w:tblBorders")):
            pr.remove(ch)
    w = OxmlElement("w:tblW"); w.set(qn("w:w"), str(sum(widths))); w.set(qn("w:type"), "dxa"); pr.append(w)
    jc = OxmlElement("w:jc"); jc.set(qn("w:val"), "center"); pr.append(jc)
    lay = OxmlElement("w:tblLayout"); lay.set(qn("w:type"), "fixed"); pr.append(lay)
    grid = tbl.tblGrid
    for gc, wd in zip(grid.findall(qn("w:gridCol")), widths):
        gc.set(qn("w:w"), str(wd))
    for row in tb.rows:
        for c, wd in zip(row.cells, widths):
            tcPr = c._tc.get_or_add_tcPr()
            for old in tcPr.findall(qn("w:tcW")):
                tcPr.remove(old)
            tw = OxmlElement("w:tcW"); tw.set(qn("w:w"), str(wd)); tw.set(qn("w:type"), "dxa")
            tcPr.insert(0, tw)
    for i, row in enumerate(tb.rows):
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))
        if i < hdr_rows:
            trPr.append(OxmlElement("w:tblHeader"))
    return tb


def borders_3line(tb, hdr_rows):
    n = len(tb.rows)
    for i, row in enumerate(tb.rows):
        for c in row.cells:
            set_borders(c, top=(i == 0), bottom=(i == hdr_rows - 1 or i == n - 1))


def simple_table(header, rows, widths, size=8, left_cols=(0,), fills=None):
    tb = new_table(len(rows) + 1, widths, 1)
    for j, h in enumerate(header):
        write(tb.rows[0].cells[j], h, size, True)
    for i, r in enumerate(rows, 1):
        for j, v in enumerate(r):
            write(tb.rows[i].cells[j], v, size, False, "left" if j in left_cols else "center",
                  fills[i - 1][j] if fills else None)
    borders_3line(tb, 1)
    return tb


def make_par(text, style="Normal", bold=False, size=None, italic=False):
    p = OxmlElement("w:p")
    P = Paragraph(p, d.paragraphs[0]._parent)
    P.style = d.styles[style]
    r = P.add_run(text); r.bold = bold; r.italic = italic
    if size:
        r.font.size = Pt(size)
    return P


def find_gov_sectpr(el):
    cur = el
    while cur is not None:
        if cur.tag == qn("w:p"):
            sp = cur.find(qn("w:pPr") + "/" + qn("w:sectPr"))
            if sp is not None:
                return sp, cur
        elif cur.tag == qn("w:sectPr"):
            return cur, None
        cur = cur.getnext()


def sect_par(sectpr):
    p = OxmlElement("w:p"); pPr = OxmlElement("w:pPr"); pPr.append(sectpr); p.append(pPr)
    return p


def landscape(sp):
    sp = copy.deepcopy(sp)
    for ty in sp.findall(qn("w:type")):
        sp.remove(ty)
    ty = OxmlElement("w:type"); ty.set(qn("w:val"), "nextPage"); sp.insert(0, ty)
    pg = sp.find(qn("w:pgSz"))
    w, h = pg.get(qn("w:w")), pg.get(qn("w:h"))
    pg.set(qn("w:w"), h); pg.set(qn("w:h"), w); pg.set(qn("w:orient"), "landscape")
    m = sp.find(qn("w:pgMar"))
    m.set(qn("w:left"), "1134"); m.set(qn("w:right"), "1134")
    for tp in sp.findall(qn("w:titlePg")):
        sp.remove(tp)
    return sp


def find_table(first_cell):
    for tb in d.tables:
        if tb.rows[0].cells[0].text.strip() == first_cell:
            return tb
    raise KeyError(first_cell)


def find_par(prefix, style=None):
    for p in d.paragraphs:
        if p.text.startswith(prefix) and (style is None or p.style.name == style):
            return p
    raise KeyError(prefix)


def set_cell_text(cell, text):
    p = cell.paragraphs[0]
    rs = p.runs
    rs[0].text = text
    for r in rs[1:]:
        r._r.getparent().remove(r._r)


# ---------------------------------------------------------------- Tabel 4.15 (kalibrasi ECG)
cal = pd.read_csv(BASE + r"\Kalibrasi_ECG\hasil\ringkasan_kalibrasi.csv", encoding="utf-8")
cal.columns = ["sesi", "waktu", "uji", "kondisi", "set_bpm", "set_mv", "bpm_rr", "galat_rr", "iec_rr", "ta_rr",
               "bpm_fw", "galat_fw", "qrs", "galat_qrs", "iec_qrs", "deteksi", "catatan"]
cal["sesi"] = cal["sesi"].astype(str)
fin = cal[(cal.sesi == "20261021_1319") & (cal.uji == "Akurasi laju jantung")]
t415 = find_table("BPM simulator")


def status(b):
    return "Bradikardia" if b < 60 else ("Takikardia" if b > 100 else "Normal")


rows = list(t415.rows)
rows[-1]._tr.getparent().remove(rows[-1]._tr)  # 6 baris data -> 5 baris (40-120)
for row, (_, r) in zip(t415.rows[1:], fin.iterrows()):
    vals = [f(r.set_bpm, 0), f(r.bpm_fw, 0), f(r.bpm_fw - r.set_bpm, 1), status(r.set_bpm), status(r.bpm_fw)]
    for c, v in zip(row.cells, vals):
        set_cell_text(c, v)

cap415 = find_par("Tabel 4.", "Caption")
for p in d.paragraphs:
    if p.style.name == "Caption" and "kalibrasi AD8232" in p.text:
        for r in p.runs:
            if "30 sampai 120" in r.text:
                r.text = r.text.replace("30 sampai 120", "40 sampai 120")
p689 = find_par("Kalibrasi ECG memakai simulator")
rr = p689.runs
rr[0].text = rr[0].text.replace("pada enam laju", "pada lima laju (40, 60, 80, 100, dan 120 BPM)").replace(
    "Hasil pengukuran belum ", "Hasil sesi kalibrasi terakhir (21 Oktober 2026) ")
rr[1].text = "ditampilkan pada "
rr[13].text = (". Status sistem ditentukan dari BPM tampilan firmware (di bawah 60 BPM bradikardia, di atas 100 BPM "
               "takikardia). Data mentah seluruh sesi kalibrasi ECG disajikan pada Lampiran 2. Kriteria ±3 BPM pada ")
rr[19].text = " berlaku untuk laju 40 sampai 120 BPM."
rr[7].text = " dan "

# ---------------------------------------------------------------- Tabel 4.16 (PPG vs oximeter, S01-S05)
pp = pd.read_csv(BASE + r"\Kalibrasi_PPG\kalibrasi_ppg.csv", sep=";", skiprows=1, header=0)
pp.columns = ["subjek", "ke", "ref", "proto", "cat", "x"]
pp["subjek"] = pp["subjek"].ffill()
pp[["ref_spo2", "ref_bpm"]] = pp.ref.str.split("/", expand=True).astype(float)
pp[["pr_spo2", "pr_bpm"]] = pp.proto.str.split("/", expand=True).astype(float)
t416 = find_table("Subjek")
for row in t416.rows[1:]:
    s = row.cells[0].text.strip()
    g = pp[pp.subjek == s]
    a, b = g.ref_bpm.mean(), g.pr_bpm.mean()
    for c, v in zip(row.cells[1:], [f(a), f(b), f(b - a, 2)]):
        set_cell_text(c, v)

# ---------------------------------------------------------------- Tabel 4.17 (10 subjek)
SUBJ = [f"S{i:02d}" for i in range(1, 11)]
HDR_W = [820] + [820] * 12
ncol = 13
t417 = find_table("Kondisi")
old_tbl = t417._tbl
cap417 = None
for p in d.paragraphs:
    if p.style.name == "Caption" and p.text.startswith("Tabel 4.17"):
        cap417 = p
for r in cap417.runs:
    if "Rancangan tabel hasil pengujian" in r.text:
        r.text = (" Hasil pengujian 10 subjek pada tiga kondisi: BPM dan SpO2 pulse oximeter (Ref) terhadap alat "
                  "(rerata per pasangan window)")

tb = new_table(2 + len(SUBJ), [900] + [820] * 12, 2)
tb.rows[0].cells[0].merge(tb.rows[1].cells[0])
write(tb.rows[0].cells[0], "Subjek", 8, True)
for k, name in enumerate(["Istirahat (duduk)", "Tenang (berbaring)", "Setelah aktivitas (lari)"]):
    a = tb.rows[0].cells[1 + 4 * k]
    a.merge(tb.rows[0].cells[4 + 4 * k])
    write(a, name, 8, True)
    for j, h in enumerate(["BPM Ref", "BPM Alat", "SpO2 Ref (%)", "SpO2 Alat (%)"]):
        write(tb.rows[1].cells[1 + 4 * k + j], h, 7, True)
for i, s in enumerate(SUBJ):
    row = tb.rows[2 + i]
    write(row.cells[0], s, 8, False, "left")
    for k, kon in enumerate(KOND):
        st = stats(s, kon)
        pending = int(s[1:]) <= 5
        have = st is not None and st["npair"] > 0
        vals = ["", "", "", ""]
        if have:
            sa = spo2_alat(s, kon)
            vals = [f(st["ref"]), f(st["alat"]), f(st["spo2"]), f(sa["med"], 0) if sa else "–"]
        for j, v in enumerate(vals):
            write(row.cells[1 + 4 * k + j], v, 8, fill=YELLOW if (pending and v) else None)
for row in tb.rows[:2]:
    for c in row.cells:
        pass
# garis bawah grup kondisi
borders_3line(tb, 2)
for k in range(3):
    for j in range(4):
        c = tb.rows[0].cells[1 + 4 * k + j]
        set_borders(c, top=True, bottom=True)

# sisip: break portrait sebelum caption, tabel baru, catatan, break landscape
gov, gov_par = find_gov_sectpr(old_tbl)
portrait_break = sect_par(copy.deepcopy(gov))
cap417._p.addprevious(portrait_break)
old_tbl.addprevious(tb._tbl)
note = make_par("Keterangan: Ref = pulse oximeter komersial; Alat = prototipe (MAX30102). SpO2 Alat = median "
                "nilai pada tangkapan layar tiap 5 detik (dibaca dengan OCR, nilai di luar 70–100% dibuang); "
                "“–” = tidak ada tangkapan layar atau kurang dari 5 frame; sel kosong = belum ada data. "
                "Sel berlatar kuning (S01–S05) bersifat sementara dan perlu dicek manual.", size=9)
old_tbl.addprevious(note._p)
old_tbl.getparent().remove(old_tbl)
# paragraf kosong setelah tabel membawa landscape sectPr
after = note._p.getnext()
if after is not None and after.tag == qn("w:p") and not "".join(after.itertext()).strip():
    pPr = after.find(qn("w:pPr"))
    if pPr is None:
        pPr = OxmlElement("w:pPr"); after.insert(0, pPr)
    pPr.append(landscape(gov))
else:
    note._p.addnext(sect_par(landscape(gov)))
# bagian setelahnya harus mulai halaman baru
if gov_par is not None:
    sp = gov_par.find(qn("w:pPr") + "/" + qn("w:sectPr"))
else:
    sp = gov
for ty in sp.findall(qn("w:type")):
    sp.remove(ty)
ty = OxmlElement("w:type"); ty.set(qn("w:val"), "nextPage"); sp.insert(0, ty)

# ---------------------------------------------------------------- Lampiran
last_sect = body.find(qn("w:sectPr"))
final_gov = copy.deepcopy(last_sect)
body.insert(list(body).index(last_sect), sect_par(copy.deepcopy(final_gov)))
for ch in list(body):
    pass
new_last = landscape(final_gov)
body.remove(last_sect)
body.append(new_last)


def add_before_last(el):
    new_last.addprevious(el)


h = make_par("LAMPIRAN", "Heading 1")
add_before_last(h._p)

add_before_last(make_par("Lampiran 1. Rekap data mentah pengujian subjek multikondisi per subjek dan kondisi",
                         bold=True)._p)
add_before_last(make_par("Sumber: backup spreadsheet pengumpulan data (armor_data_gabungan). Pasangan = window yang "
                         "memiliki BPM PPG alat dan BPM pulse oximeter. Selisih = BPM alat dikurangi BPM Ref. "
                         "Window aritmia = proporsi keputusan firmware ARITMIA (bukan ground truth). Data S01–S05 "
                         "masih sementara. Data per window lengkap tersedia pada berkas CSV.", size=9)._p)
hdr = ["Subjek", "Kondisi", "Window", "Pasangan", "BPM Ref", "BPM Alat", "Selisih (BPM)", "MAE (BPM)",
       "RMSE (BPM)", "≤5 BPM (%)", "SpO2 Ref (%)", "SpO2 Alat median (%)", "SpO2 Alat SD", "Frame SpO2",
       "Window aritmia (%)"]
rowsA, fillsA = [], []
for s in SUBJ:
    for kon in KOND:
        st = stats(s, kon)
        pend = int(s[1:]) <= 5
        sa = spo2_alat(s, kon)
        sa_c = [f(sa["med"], 0), f(sa["sd"], 1), str(sa["n"])] if sa else ["", "", ""]
        if st is None:
            r = [s, kon] + [""] * 9 + sa_c + [""]
        else:
            r = [s, kon, str(st["n"]), str(st["npair"]),
                 f(st.get("ref")), f(st.get("alat")), f(st.get("bias"), 2), f(st.get("mae"), 2),
                 f(st.get("rmse"), 2), f(st.get("w5")), f(st.get("spo2"))] + sa_c + [f(st["arit"])]
        rowsA.append(r)
        fillsA.append([YELLOW if (pend and v) else None for v in r])
tabA = simple_table(hdr, rowsA, [650, 850, 600, 700, 700, 700, 750, 700, 700, 700, 750, 800, 650, 650, 800], 7,
                    left_cols=(0, 1), fills=fillsA)
add_before_last(tabA._tbl)
add_before_last(make_par("")._p)

pb = make_par("Lampiran 2. Data mentah kalibrasi ECG AD8232 terhadap simulator SKX-2000C (seluruh sesi)", bold=True)
pb.paragraph_format.page_break_before = True
add_before_last(pb._p)
add_before_last(make_par("Galat = nilai terukur dikurangi setelan. BPM R-R dihitung dari interval R-R sinyal mentah; BPM "
                         "firmware adalah nilai tampilan. Sesi 20261009_1607 memakai firmware lama (BPM dipotong ke "
                         "bawah). Kolom kosong = tidak diukur pada sesi tersebut.", size=9)._p)
hdrB = ["Sesi", "Kondisi", "Setelan BPM", "Setelan (mV)", "BPM R-R", "Galat R-R", "BPM firmware", "Galat firmware",
        "QRS p-p (mV)", "Galat QRS (mV)", "Deteksi R (%)", "Status laju (IEC)"]
rowsB = []
for _, r in cal.iterrows():
    rowsB.append([r.sesi, r.kondisi, f(r.set_bpm, 0), f(r.set_mv, 1), f(r.bpm_rr, 2), f(r.galat_rr, 2),
                  f(r.bpm_fw, 1), f(r.galat_fw, 1), f(r.qrs, 3), f(r.galat_qrs, 3), f(r.deteksi, 1),
                  str(r.iec_rr)])
tabB = simple_table(hdrB, rowsB, [1250, 1100, 800, 800, 850, 850, 900, 900, 900, 900, 850, 900], 8,
                    left_cols=(0, 1))
add_before_last(tabB._tbl)
add_before_last(make_par("")._p)

d.save(DOCX)
print("OK", len(rowsA), len(rowsB))
