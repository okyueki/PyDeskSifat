from datetime import date, timedelta
from app.core.etl import tanggal_khanza, safe_query, save, save_status


def extract(conn, out, days):
    """Tarik data klinis & non-klinis (read-only SELECT) untuk analisa integrasi lintas-unit."""
    # Minimal 90 hari agar tren bulanan bermakna, atau ikuti days bila lebih besar.
    rentang = max(int(days or 30), 90)
    since = date.today() - timedelta(days=rentang)
    st = {}

    # 1. Kunjungan / Registrasi (Klinis)
    reg_rows = safe_query(
        conn,
        """SELECT r.no_rawat, r.tgl_registrasi, r.kd_dokter, COALESCE(d.nm_dokter, r.kd_dokter) nm_dokter,
                  r.kd_poli, COALESCE(p.nm_poli, r.kd_poli) nm_poli,
                  r.kd_pj, COALESCE(pj.png_jawab, r.kd_pj) cara_bayar,
                  r.status_lanjut, r.stts
           FROM reg_periksa r
           LEFT JOIN poliklinik p ON p.kd_poli = r.kd_poli
           LEFT JOIN penjab pj ON pj.kd_pj = r.kd_pj
           LEFT JOIN dokter d ON d.kd_dokter = r.kd_dokter
           WHERE r.tgl_registrasi >= %s""",
        (since,),
        status=st,
        label="registrasi",
    )
    if st["registrasi"]["ok"]:
        save(
            out,
            "registrasi",
            [
                (
                    str(r["no_rawat"] or ""),
                    tanggal_khanza(r["tgl_registrasi"]),
                    str(r["kd_dokter"] or ""),
                    str(r["nm_dokter"] or ""),
                    str(r["kd_poli"] or ""),
                    str(r["nm_poli"] or ""),
                    str(r["cara_bayar"] or ""),
                    str(r["status_lanjut"] or ""),
                    str(r["stts"] or ""),
                )
                for r in reg_rows
            ],
            {
                "no_rawat": str,
                "tgl": pl_date(),
                "kd_dokter": str,
                "nm_dokter": str,
                "kd_poli": str,
                "nm_poli": str,
                "cara_bayar": str,
                "status_lanjut": str,
                "stts": str,
            },
        )

    # 2. Billing / Keuangan (Non-Klinis) — diagregasi per no_rawat agar hemat memori
    bill_rows = safe_query(
        conn,
        """SELECT b.no_rawat, SUM(COALESCE(b.totalbiaya, 0)) total_biaya
           FROM billing b
           INNER JOIN reg_periksa r ON r.no_rawat = b.no_rawat
           WHERE r.tgl_registrasi >= %s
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
            {"no_rawat": str, "total_biaya": float},
        )

    # 3. Rawat Inap & Kapasitas Tempat Tidur (Klinis + Aset)
    ranap_rows = safe_query(
        conn,
        """SELECT ki.no_rawat, COALESCE(bg.nm_bangsal, k.kd_bangsal, '-') nm_bangsal,
                  ki.tgl_masuk, ki.tgl_keluar, COALESCE(ki.lama, 0) lama,
                  COALESCE(ki.stts_pulang, '') stts_pulang
           FROM kamar_inap ki
           LEFT JOIN kamar k ON k.kd_kamar = ki.kd_kamar
           LEFT JOIN bangsal bg ON bg.kd_bangsal = k.kd_bangsal
           WHERE ki.tgl_masuk >= %s""",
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
                    str(r["nm_bangsal"] or "-"),
                    tanggal_khanza(r["tgl_masuk"]),
                    tanggal_khanza(r["tgl_keluar"]),
                    int(r["lama"] or 0),
                    str(r["stts_pulang"] or ""),
                )
                for r in ranap_rows
            ],
            {
                "no_rawat": str,
                "nm_bangsal": str,
                "tgl_masuk": pl_date(),
                "tgl_keluar": pl_date(),
                "lama": int,
                "stts_pulang": str,
            },
        )

    tt_rows = safe_query(
        conn,
        """SELECT COALESCE(bg.nm_bangsal, k.kd_bangsal, '-') nm_bangsal, COUNT(*) jumlah_tt
           FROM kamar k
           LEFT JOIN bangsal bg ON bg.kd_bangsal = k.kd_bangsal
           WHERE k.statusdata = '1'
           GROUP BY COALESCE(bg.nm_bangsal, k.kd_bangsal, '-')""",
        status=st,
        label="kapasitas_tt",
    )
    if st["kapasitas_tt"]["ok"]:
        save(
            out,
            "kapasitas_tt",
            [(str(r["nm_bangsal"] or "-"), int(r["jumlah_tt"] or 0)) for r in tt_rows],
            {"nm_bangsal": str, "jumlah_tt": int},
        )

    # 4. Diagnosa Utama (Klinis)
    diag_rows = safe_query(
        conn,
        """SELECT dp.no_rawat, dp.kd_penyakit, COALESCE(py.nm_penyakit, dp.kd_penyakit) nm_penyakit
           FROM diagnosa_pasien dp
           INNER JOIN reg_periksa r ON r.no_rawat = dp.no_rawat
           LEFT JOIN penyakit py ON py.kd_penyakit = dp.kd_penyakit
           WHERE r.tgl_registrasi >= %s AND dp.prioritas = 1""",
        (since,),
        status=st,
        label="diagnosa",
    )
    if st["diagnosa"]["ok"]:
        save(
            out,
            "diagnosa",
            [
                (str(r["no_rawat"] or ""), str(r["kd_penyakit"] or ""), str(r["nm_penyakit"] or ""))
                for r in diag_rows
            ],
            {"no_rawat": str, "kd_penyakit": str, "nm_penyakit": str},
        )

    # 5. Farmasi: Pemakaian Obat & Stok Minimum (Klinis + Logistik)
    pakai_rows = safe_query(
        conn,
        """SELECT dpo.tgl_perawatan tgl, dpo.kode_brng, COALESCE(db.nama_brng, dpo.kode_brng) nama_brng,
                  SUM(COALESCE(dpo.jml, 0)) jml, SUM(COALESCE(dpo.total, 0)) nilai
           FROM detail_pemberian_obat dpo
           LEFT JOIN databarang db ON db.kode_brng = dpo.kode_brng
           WHERE dpo.tgl_perawatan >= %s
           GROUP BY dpo.tgl_perawatan, dpo.kode_brng, COALESCE(db.nama_brng, dpo.kode_brng)""",
        (since,),
        status=st,
        label="farmasi_pakai",
    )
    if st["farmasi_pakai"]["ok"]:
        save(
            out,
            "farmasi_pakai",
            [
                (
                    tanggal_khanza(r["tgl"]),
                    str(r["kode_brng"] or ""),
                    str(r["nama_brng"] or ""),
                    float(r["jml"] or 0.0),
                    float(r["nilai"] or 0.0),
                )
                for r in pakai_rows
            ],
            {"tgl": pl_date(), "kode_brng": str, "nama_brng": str, "jml": float, "nilai": float},
        )

    stok_rows = safe_query(
        conn,
        """SELECT db.kode_brng, db.nama_brng, COALESCE(db.stokminimal, 0) stok_min,
                  COALESCE(SUM(gb.stok), 0) stok
           FROM databarang db
           LEFT JOIN gudangbarang gb ON gb.kode_brng = db.kode_brng
           WHERE db.status = '1'
           GROUP BY db.kode_brng, db.nama_brng, db.stokminimal""",
        status=st,
        label="farmasi_stok",
    )
    if st["farmasi_stok"]["ok"]:
        save(
            out,
            "farmasi_stok",
            [
                (
                    str(r["kode_brng"] or ""),
                    str(r["nama_brng"] or ""),
                    float(r["stok_min"] or 0.0),
                    float(r["stok"] or 0.0),
                )
                for r in stok_rows
            ],
            {"kode_brng": str, "nama_brng": str, "stok_min": float, "stok": float},
        )

    resep_rows = safe_query(
        conn,
        """SELECT tgl_perawatan tgl, COUNT(DISTINCT no_resep) jml_resep
           FROM resep_obat
           WHERE tgl_perawatan >= %s
           GROUP BY tgl_perawatan""",
        (since,),
        status=st,
        label="resep_harian",
    )
    if st["resep_harian"]["ok"]:
        save(
            out,
            "resep_harian",
            [(tanggal_khanza(r["tgl"]), int(r["jml_resep"] or 0)) for r in resep_rows],
            {"tgl": pl_date(), "jml_resep": int},
        )
    save_status(out, st)


def pl_date():
    import polars as pl
    return pl.Date
