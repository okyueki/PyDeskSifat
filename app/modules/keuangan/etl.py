from datetime import date, timedelta
from app.core.etl import safe_query, save, save_status, tanggal_khanza


def extract(conn, out, days):
    """Tarik data keuangan & akuntansi resmi SIMRS Khanza (Lampiran C), diagregasi di SQL."""
    rentang = max(int(days or 30), 90)
    since = date.today() - timedelta(days=rentang)
    st = {}

    # 1. RVP Klaim BPJS (tarif RS vs INA-CBG vs dibayar)
    rvp_rows = safe_query(
        conn,
        """SELECT r.no_rawat, r.tanggal_rvp tgl,
                  COALESCE(r.totalpiutang, 0) tarif_rs,
                  COALESCE(r.tarifinacbg, 0) tarif_inacbg,
                  COALESCE(r.dibayarbpjs, 0) dibayar,
                  COALESCE(r.persenbayar, 0) persen_bayar
           FROM rvp_klaim_bpjs r
           WHERE r.tanggal_rvp >= %s""",
        (since,),
        status=st,
        label="rvp_klaim_bpjs",
    )
    if st["rvp_klaim_bpjs"]["ok"]:
        save(
            out,
            "rvp",
            [
                (
                    str(r["no_rawat"] or ""),
                    tanggal_khanza(r["tgl"]),
                    float(r["tarif_rs"] or 0.0),
                    float(r["tarif_inacbg"] or 0.0),
                    float(r["dibayar"] or 0.0),
                    float(r["persen_bayar"] or 0.0),
                )
                for r in rvp_rows
            ],
            {
                "no_rawat": str,
                "tgl": pl_date(),
                "tarif_rs": float,
                "tarif_inacbg": float,
                "dibayar": float,
                "persen_bayar": float,
            },
        )

    # 2. Pengajuan Biaya vs Realisasi Pengeluaran Harian
    ajuan_rows = safe_query(
        conn,
        """SELECT pb.tanggal tgl,
                  COALESCE(d.nama, p.departemen, '-') departemen,
                  COALESCE(pb.status, '') status, SUM(COALESCE(pb.total, 0)) total
           FROM pengajuan_biaya pb
           LEFT JOIN pegawai p ON p.nik = pb.nik
           LEFT JOIN departemen d ON d.dep_id = p.departemen
           WHERE pb.tanggal >= %s
           GROUP BY pb.tanggal, COALESCE(d.nama, p.departemen, '-'), COALESCE(pb.status, '')""",
        (since,),
        status=st,
        label="pengajuan_biaya",
    )
    if st["pengajuan_biaya"]["ok"]:
        save(
            out,
            "pengajuan_biaya",
            [
                (tanggal_khanza(r["tgl"]), str(r["departemen"] or "-"), str(r["status"] or ""), float(r["total"] or 0.0))
                for r in ajuan_rows
            ],
            {"tgl": pl_date(), "departemen": str, "status": str, "total": float},
        )

    keluar_rows = safe_query(
        conn,
        """SELECT DATE(ph.tanggal) tgl,
                  COALESCE(k.nama_kategori, ph.kode_kategori, '-') kategori,
                  SUM(COALESCE(ph.biaya, 0)) total
           FROM pengeluaran_harian ph
           LEFT JOIN kategori_pengeluaran_harian k ON k.kode_kategori = ph.kode_kategori
           WHERE ph.tanggal >= %s
           GROUP BY DATE(ph.tanggal), COALESCE(k.nama_kategori, ph.kode_kategori, '-')""",
        (since,),
        status=st,
        label="pengeluaran_harian",
    )
    if st["pengeluaran_harian"]["ok"]:
        save(
            out,
            "pengeluaran_harian",
            [(tanggal_khanza(r["tgl"]), str(r["kategori"] or "-"), float(r["total"] or 0.0)) for r in keluar_rows],
            {"tgl": pl_date(), "kategori": str, "total": float},
        )

    # 3. Ringkasan Jurnal Harian & Deteksi Jurnal Tidak Seimbang (agregasi langsung di SQL)
    jurnal_harian = safe_query(
        conn,
        """SELECT j.tgl_jurnal tgl, COUNT(DISTINCT j.no_jurnal) jml_jurnal,
                  SUM(COALESCE(d.debet, 0)) total_debet,
                  SUM(COALESCE(d.kredit, 0)) total_kredit
           FROM jurnal j
           LEFT JOIN detailjurnal d ON d.no_jurnal = j.no_jurnal
           WHERE j.tgl_jurnal >= %s
           GROUP BY j.tgl_jurnal""",
        (since,),
        status=st,
        label="jurnal_harian",
    )
    if st["jurnal_harian"]["ok"]:
        save(
            out,
            "jurnal_harian",
            [
                (
                    tanggal_khanza(r["tgl"]),
                    int(r["jml_jurnal"] or 0),
                    float(r["total_debet"] or 0.0),
                    float(r["total_kredit"] or 0.0),
                )
                for r in jurnal_harian
            ],
            {"tgl": pl_date(), "jml_jurnal": int, "total_debet": float, "total_kredit": float},
        )

    jurnal_selisih = safe_query(
        conn,
        """SELECT j.no_jurnal, j.tgl_jurnal tgl, COALESCE(j.keterangan, '') keterangan,
                  SUM(COALESCE(d.debet, 0)) debet,
                  SUM(COALESCE(d.kredit, 0)) kredit
           FROM jurnal j
           LEFT JOIN detailjurnal d ON d.no_jurnal = j.no_jurnal
           WHERE j.tgl_jurnal >= %s
           GROUP BY j.no_jurnal, j.tgl_jurnal, COALESCE(j.keterangan, '')
           HAVING ABS(SUM(COALESCE(d.debet, 0)) - SUM(COALESCE(d.kredit, 0))) > 0.01""",
        (since,),
        status=st,
        label="jurnal_selisih",
    )
    if st["jurnal_selisih"]["ok"]:
        save(
            out,
            "jurnal_selisih",
            [
                (
                    str(r["no_jurnal"] or ""),
                    tanggal_khanza(r["tgl"]),
                    str(r["keterangan"] or ""),
                    float(r["debet"] or 0.0),
                    float(r["kredit"] or 0.0),
                )
                for r in jurnal_selisih
            ],
            {"no_jurnal": str, "tgl": pl_date(), "keterangan": str, "debet": float, "kredit": float},
        )

    # 4. Nota Harian (Rawat Jalan & Rawat Inap) untuk kontrol closing kasir
    nota_jalan = safe_query(
        conn,
        """SELECT tanggal tgl, COUNT(*) jml
           FROM nota_jalan
           WHERE tanggal >= %s
           GROUP BY tanggal""",
        (since,),
        status=st,
        label="nota_jalan",
    )
    nota_inap = safe_query(
        conn,
        """SELECT tanggal tgl, COUNT(*) jml
           FROM nota_inap
           WHERE tanggal >= %s
           GROUP BY tanggal""",
        (since,),
        status=st,
        label="nota_inap",
    )
    if st["nota_jalan"]["ok"] and st["nota_inap"]["ok"]:
        gabung = {}
        for r in nota_jalan:
            t = tanggal_khanza(r["tgl"])
            gabung.setdefault(t, [0, 0])[0] = int(r["jml"] or 0)
        for r in nota_inap:
            t = tanggal_khanza(r["tgl"])
            gabung.setdefault(t, [0, 0])[1] = int(r["jml"] or 0)
        save(
            out,
            "nota_harian",
            [(t, v[0], v[1]) for t, v in sorted(gabung.items()) if t is not None],
            {"tgl": pl_date(), "nota_jalan": int, "nota_inap": int},
        )

    save_status(out, st)


def pl_date():
    import polars as pl
    return pl.Date
