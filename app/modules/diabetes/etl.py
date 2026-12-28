"""ETL read-only SIMRS Khanza untuk modul Surveilans Diabetes Rawat Inap.

Seluruh kata kunci & filter ditarik dari app/modules/diabetes/config.py agar
mudah disesuaikan setelah diskusi dengan tim medis/lab/farmasi.
"""
from datetime import date, timedelta
import polars as pl
from app.core.etl import safe_query, save, save_status, tanggal_khanza
from app.modules.diabetes import config as cfg


def _like_clause(column: str, keywords: tuple[str, ...]) -> tuple[str, list[str]]:
    if not keywords:
        return "1=0", []
    parts = [f"LOWER({column}) LIKE %s" for _ in keywords]
    params = [f"%{kw.lower()}%" for kw in keywords]
    return "(" + " OR ".join(parts) + ")", params


def _prefix_clause(column: str, prefixes: tuple[str, ...]) -> tuple[str, list[str]]:
    if not prefixes:
        return "1=0", []
    parts = [f"UPPER({column}) LIKE %s" for _ in prefixes]
    params = [f"{p.upper()}%" for p in prefixes]
    return "(" + " OR ".join(parts) + ")", params


def _parse_nilai_angka(val):
    if val is None:
        return None
    s = str(val).strip().replace(",", ".")
    if not s:
        return None
    # Ambil angka pertama bila format seperti "180 mg/dL" atau "> 600"
    buf = []
    titik = False
    for ch in s:
        if ch.isdigit():
            buf.append(ch)
        elif ch == "." and not titik and buf:
            buf.append(ch)
            titik = True
        elif buf:
            break
    if not buf:
        return None
    try:
        return float("".join(buf))
    except ValueError:
        return None


def _klasifikasi_lab(nama_pemeriksaan: str, nama_panel: str = "") -> str:
    nama = (nama_pemeriksaan or "").lower()
    panel = (nama_panel or "").lower()
    if any(k.lower() in nama for k in cfg.LAB_HBA1C_KEYWORDS):
        return "hba1c"
    if any(k.lower() in nama for k in cfg.LAB_GULA_KEYWORDS):
        # Hindari glukosa dari analisa cairan pleura/ascites/sendi
        if "glukosa" in nama and any(ex in panel for ex in cfg.LAB_EXCLUDE_GULA_PANEL):
            return ""
        return "gula"
    if any(k.lower() in nama for k in cfg.LAB_KREATININ_KEYWORDS):
        # Hindari Albumin Creatinin Ratio (ACR)
        if any(ex in nama for ex in cfg.LAB_EXCLUDE_KREATININ):
            return ""
        return "kreatinin"
    if any(k.lower() in nama for k in cfg.LAB_EGFR_KEYWORDS):
        return "egfr"
    return ""


def _klasifikasi_obat(nama_brng: str, komposisi: str = "", kdjns: str = "") -> str:
    nama = (nama_brng or "").lower()
    kd = (kdjns or "").strip().upper()
    if kd in {k.upper() for k in cfg.OBAT_EXCLUDE_KDJNS}:
        return ""
    if any(ex in nama for ex in cfg.OBAT_EXCLUDE_NAMA):
        return ""
    # Cek gabungan nama dagang + letak_barang (komposisi zat aktif di Khanza)
    teks = f"{nama} {(komposisi or '').lower()}"
    if any(k.lower() in teks for k in cfg.OBAT_INSULIN_KEYWORDS):
        return "insulin"
    if any(k.lower() in teks for k in cfg.OBAT_METFORMIN_KEYWORDS):
        return "metformin"
    if any(k.lower() in teks for k in cfg.OBAT_OAD_LAIN_KEYWORDS):
        return "oad_lain"
    if any(k.lower() in teks for k in cfg.OBAT_STEROID_KEYWORDS):
        return "steroid"
    return ""


def extract(conn, out, days):
    """Tarik episode ranap, diagnosis diabetes, lab terkait, dan obat terkait (SELECT saja)."""
    rentang = max(int(days or 35), cfg.ETL_DIABETES_DAYS)
    since = date.today() - timedelta(days=rentang)
    st = {}

    # 1. Episode rawat inap (termasuk pasien aktif yang masuk sebelum rentang)
    ranap_rows = safe_query(
        conn,
        """SELECT ki.no_rawat,
                  r.no_rkm_medis,
                  COALESCE(p.nm_pasien, '-') nm_pasien,
                  COALESCE(p.jk, '-') jk,
                  COALESCE(r.umurdaftar, 0) umur,
                  COALESCE(r.sttsumur, 'Th') stts_umur,
                  COALESCE(bg.nm_bangsal, k.kd_bangsal, '-') nm_bangsal,
                  COALESCE(d.nm_dokter, r.kd_dokter, '-') nm_dokter,
                  ki.tgl_masuk,
                  ki.tgl_keluar,
                  COALESCE(ki.lama, 0) lama,
                  COALESCE(ki.stts_pulang, '-') stts_pulang
           FROM kamar_inap ki
           INNER JOIN reg_periksa r ON r.no_rawat = ki.no_rawat
           LEFT JOIN pasien p ON p.no_rkm_medis = r.no_rkm_medis
           LEFT JOIN kamar k ON k.kd_kamar = ki.kd_kamar
           LEFT JOIN bangsal bg ON bg.kd_bangsal = k.kd_bangsal
           LEFT JOIN dokter d ON d.kd_dokter = r.kd_dokter
           WHERE ki.tgl_masuk >= %s OR ki.stts_pulang = '-'""",
        (since,),
        status=st,
        label="ranap",
    )
    if st["ranap"]["ok"]:
        save(
            out,
            "ranap",
            [
                (
                    str(r["no_rawat"] or ""),
                    str(r["no_rkm_medis"] or ""),
                    str(r["nm_pasien"] or "-"),
                    str(r["jk"] or "-"),
                    int(r["umur"] or 0),
                    str(r["stts_umur"] or "Th"),
                    str(r["nm_bangsal"] or "-"),
                    str(r["nm_dokter"] or "-"),
                    tanggal_khanza(r["tgl_masuk"]),
                    tanggal_khanza(r["tgl_keluar"]),
                    int(r["lama"] or 0),
                    str(r["stts_pulang"] or "-"),
                )
                for r in ranap_rows
            ],
            {
                "no_rawat": pl.Utf8,
                "no_rkm_medis": pl.Utf8,
                "nm_pasien": pl.Utf8,
                "jk": pl.Utf8,
                "umur": pl.Int64,
                "stts_umur": pl.Utf8,
                "nm_bangsal": pl.Utf8,
                "nm_dokter": pl.Utf8,
                "tgl_masuk": pl.Date,
                "tgl_keluar": pl.Date,
                "lama": pl.Int64,
                "stts_pulang": pl.Utf8,
            },
        )

    # 2. Diagnosis ICD-10 diabetes & kehamilan (utama maupun sekunder)
    all_icd = tuple(dict.fromkeys(cfg.ICD10_DIABETES + cfg.ICD10_KEHAMILAN))
    diag_where, diag_params = _prefix_clause("dp.kd_penyakit", all_icd)
    diag_rows = safe_query(
        conn,
        f"""SELECT dp.no_rawat,
                   dp.kd_penyakit,
                   COALESCE(py.nm_penyakit, dp.kd_penyakit) nm_penyakit,
                   COALESCE(dp.prioritas, 0) prioritas
            FROM diagnosa_pasien dp
            LEFT JOIN penyakit py ON py.kd_penyakit = dp.kd_penyakit
            WHERE EXISTS (
                SELECT 1 FROM kamar_inap ki
                WHERE ki.no_rawat = dp.no_rawat
                  AND (ki.tgl_masuk >= %s OR ki.stts_pulang = '-')
            )
              AND {diag_where}""",
        (since, *diag_params),
        status=st,
        label="diagnosa",
    )
    if st["diagnosa"]["ok"]:
        save(
            out,
            "diagnosa",
            [
                (
                    str(r["no_rawat"] or ""),
                    str(r["kd_penyakit"] or ""),
                    str(r["nm_penyakit"] or ""),
                    int(r["prioritas"] or 0),
                )
                for r in diag_rows
            ],
            {
                "no_rawat": pl.Utf8,
                "kd_penyakit": pl.Utf8,
                "nm_penyakit": pl.Utf8,
                "prioritas": pl.Int64,
            },
        )

    # 3. Hasil laboratorium terkait (HbA-1c/HbA1c, gula darah, kreatinin, eGFR)
    all_lab_kw = tuple(
        dict.fromkeys(
            cfg.LAB_HBA1C_KEYWORDS
            + cfg.LAB_GULA_KEYWORDS
            + cfg.LAB_KREATININ_KEYWORDS
            + cfg.LAB_EGFR_KEYWORDS
        )
    )
    lab_where, lab_params = _like_clause("tl.Pemeriksaan", all_lab_kw)
    lab_rows = safe_query(
        conn,
        f"""SELECT dpl.no_rawat,
                   dpl.tgl_periksa,
                   COALESCE(CAST(dpl.jam AS CHAR), '00:00:00') jam_periksa,
                   COALESCE(jpl.nm_perawatan, '') nm_panel,
                   COALESCE(tl.Pemeriksaan, '') pemeriksaan,
                   COALESCE(dpl.nilai, '') nilai,
                   COALESCE(tl.satuan, '') satuan
            FROM detail_periksa_lab dpl
            INNER JOIN template_laboratorium tl ON tl.id_template = dpl.id_template
            LEFT JOIN jns_perawatan_lab jpl ON jpl.kd_jenis_prw = dpl.kd_jenis_prw
            WHERE EXISTS (
                SELECT 1 FROM kamar_inap ki
                WHERE ki.no_rawat = dpl.no_rawat
                  AND (ki.tgl_masuk >= %s OR ki.stts_pulang = '-')
            )
              AND {lab_where}""",
        (since, *lab_params),
        status=st,
        label="lab",
    )
    if st["lab"]["ok"]:
        parsed_lab = []
        for r in lab_rows:
            kat = _klasifikasi_lab(r["pemeriksaan"], r.get("nm_panel", ""))
            if not kat:
                continue
            parsed_lab.append(
                (
                    str(r["no_rawat"] or ""),
                    tanggal_khanza(r["tgl_periksa"]),
                    str(r.get("jam_periksa") or "00:00:00"),
                    kat,
                    str(r["pemeriksaan"] or ""),
                    _parse_nilai_angka(r["nilai"]),
                    str(r["nilai"] or ""),
                    str(r["satuan"] or ""),
                )
            )
        save(
            out,
            "lab",
            parsed_lab,
            {
                "no_rawat": pl.Utf8,
                "tgl_periksa": pl.Date,
                "jam_periksa": pl.Utf8,
                "kategori": pl.Utf8,
                "pemeriksaan": pl.Utf8,
                "nilai_angka": pl.Float64,
                "nilai_teks": pl.Utf8,
                "satuan": pl.Utf8,
            },
        )

    # 4. Pemberian obat terkait (insulin, metformin, OAD lain, steroid sistemik)
    all_obat_kw = tuple(
        dict.fromkeys(
            cfg.OBAT_INSULIN_KEYWORDS
            + cfg.OBAT_METFORMIN_KEYWORDS
            + cfg.OBAT_OAD_LAIN_KEYWORDS
            + cfg.OBAT_STEROID_KEYWORDS
        )
    )
    obat_where_nama, obat_params_nama = _like_clause("db.nama_brng", all_obat_kw)
    obat_where_komp, obat_params_komp = _like_clause("db.letak_barang", all_obat_kw)
    obat_rows = safe_query(
        conn,
        f"""SELECT dpo.no_rawat,
                   dpo.tgl_perawatan,
                   COALESCE(db.nama_brng, dpo.kode_brng) nama_brng,
                   COALESCE(db.letak_barang, '') komposisi,
                   COALESCE(db.kdjns, '') kdjns,
                   COALESCE(dpo.jml, 0) jml
            FROM detail_pemberian_obat dpo
            INNER JOIN databarang db ON db.kode_brng = dpo.kode_brng
            WHERE EXISTS (
                SELECT 1 FROM kamar_inap ki
                WHERE ki.no_rawat = dpo.no_rawat
                  AND (ki.tgl_masuk >= %s OR ki.stts_pulang = '-')
            )
              AND ({obat_where_nama} OR {obat_where_komp})""",
        (since, *obat_params_nama, *obat_params_komp),
        status=st,
        label="obat",
    )
    if st["obat"]["ok"]:
        parsed_obat = []
        for r in obat_rows:
            kat = _klasifikasi_obat(r["nama_brng"], r.get("komposisi", ""), r.get("kdjns", ""))
            if not kat:
                continue
            parsed_obat.append(
                (
                    str(r["no_rawat"] or ""),
                    tanggal_khanza(r["tgl_perawatan"]),
                    kat,
                    str(r["nama_brng"] or ""),
                    float(r["jml"] or 0.0),
                )
            )
        save(
            out,
            "obat",
            parsed_obat,
            {
                "no_rawat": pl.Utf8,
                "tgl_perawatan": pl.Date,
                "kategori": pl.Utf8,
                "nama_brng": pl.Utf8,
                "jml": pl.Float64,
            },
        )

    # 5. Riwayat HbA-1c per No. RM (Ralan + Ranap, default 180 hari terakhir)
    hba1c_since = date.today() - timedelta(days=max(rentang, cfg.HBA1C_LOOKBACK_DAYS))
    hba1c_where, hba1c_params = _like_clause("tl.Pemeriksaan", cfg.LAB_HBA1C_KEYWORDS)
    hba1c_rows = safe_query(
        conn,
        f"""SELECT r.no_rkm_medis,
                   dpl.tgl_periksa,
                   COALESCE(CAST(dpl.jam AS CHAR), '00:00:00') jam_periksa,
                   COALESCE(r.status_lanjut, '') status_lanjut,
                   COALESCE(dpl.nilai, '') nilai
            FROM detail_periksa_lab dpl
            INNER JOIN template_laboratorium tl ON tl.id_template = dpl.id_template
            INNER JOIN reg_periksa r ON r.no_rawat = dpl.no_rawat
            WHERE dpl.tgl_periksa >= %s
              AND {hba1c_where}
              AND EXISTS (
                  SELECT 1 FROM kamar_inap ki
                  INNER JOIN reg_periksa r2 ON r2.no_rawat = ki.no_rawat
                  WHERE r2.no_rkm_medis = r.no_rkm_medis
                    AND (ki.tgl_masuk >= %s OR ki.stts_pulang = '-')
              )""",
        (hba1c_since, *hba1c_params, since),
        status=st,
        label="hba1c",
    )
    if st["hba1c"]["ok"]:
        save(
            out,
            "hba1c",
            [
                (
                    str(r["no_rkm_medis"] or ""),
                    tanggal_khanza(r["tgl_periksa"]),
                    str(r.get("jam_periksa") or "00:00:00"),
                    str(r.get("status_lanjut") or ""),
                    _parse_nilai_angka(r["nilai"]),
                    str(r["nilai"] or ""),
                )
                for r in hba1c_rows
            ],
            {
                "no_rkm_medis": pl.Utf8,
                "tgl_periksa": pl.Date,
                "jam_periksa": pl.Utf8,
                "status_lanjut": pl.Utf8,
                "nilai_angka": pl.Float64,
                "nilai_teks": pl.Utf8,
            },
        )

    # 6. Total billing per no_rawat (untuk analisa variasi biaya & lama rawat per ICD-10)
    bill_rows = safe_query(
        conn,
        """SELECT b.no_rawat, SUM(COALESCE(b.totalbiaya, 0)) total_biaya
           FROM billing b
           WHERE EXISTS (
               SELECT 1 FROM kamar_inap ki
               WHERE ki.no_rawat = b.no_rawat
                 AND (ki.tgl_masuk >= %s OR ki.stts_pulang = '-')
           )
           GROUP BY b.no_rawat""",
        (since,),
        status=st,
        label="billing",
    )
    if st["billing"]["ok"]:
        save(
            out,
            "billing",
            [(str(r["no_rawat"] or ""), float(r["total_biaya"] or 0.0)) for r in bill_rows],
            {"no_rawat": pl.Utf8, "total_biaya": pl.Float64},
        )

    save_status(out, st)
