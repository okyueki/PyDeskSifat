from datetime import date, timedelta
from app.core.etl import tanggal_khanza, safe_query, save, save_status


def extract(conn, out, days):
    """Tarik data logistik farmasi (read-only SELECT) berdasarkan tabel resmi SIMRS Khanza."""
    rentang = max(int(days or 30), 90)
    since = date.today() - timedelta(days=rentang)
    st = {}

    def simpan(name, rows, schema):
        # Kueri sukses tanpa baris tetap harus mengganti snapshot lama.
        if st[name]["ok"]:
            save(out, name, rows, schema)

    # 1. Master obat & total stok aktif (hanya lokasi aktif & identitas batch lengkap/kosong konsisten)
    stok_rows = safe_query(
        conn,
        """SELECT db.kode_brng, db.nama_brng, db.stokminimal AS stok_min, db.letak_barang, db.kode_sat,
                  COALESCE(db.h_beli, 0) h_beli, COALESCE(SUM(gb.stok), 0) stok
           FROM databarang db
           LEFT JOIN (
               SELECT g.kode_brng, g.stok
               FROM gudangbarang g
               INNER JOIN bangsal bg ON bg.kd_bangsal = g.kd_bangsal AND bg.status = '1'
               WHERE (COALESCE(g.no_batch, '') = '' AND COALESCE(g.no_faktur, '') = '')
                  OR (COALESCE(g.no_batch, '') <> '' AND COALESCE(g.no_faktur, '') <> '')
           ) gb ON gb.kode_brng = db.kode_brng
           WHERE db.status = '1'
           GROUP BY db.kode_brng, db.nama_brng, db.stokminimal, db.h_beli, db.letak_barang, db.kode_sat""",
        status=st,
        label="stok",
    )
    simpan(
        "stok",
        [
            (
                str(r["kode_brng"] or ""),
                str(r["nama_brng"] or ""),
                None if r["stok_min"] is None else float(r["stok_min"]),
                float(r["h_beli"] or 0.0),
                float(r["stok"] or 0.0),
                str(r.get("letak_barang") or "").strip(),
                str(r.get("kode_sat") or ""),
            )
            for r in stok_rows
        ],
        {"kode_brng": str, "nama_brng": str, "stok_min": float, "h_beli": float, "stok": float,
         "letak_barang": str, "satuan": str},
    )

    # 2. Data Batch & Kedaluwarsa (FEFO)
    batch_rows = safe_query(
        conn,
        """SELECT b.kode_brng, COALESCE(db.nama_brng, b.kode_brng) nama_brng,
                  b.no_batch, b.tgl_kadaluarsa, COALESCE(b.sisa, 0) sisa,
                  COALESCE(b.h_beli, 0) h_beli, COALESCE(b.no_faktur, '') no_faktur
           FROM data_batch b
           LEFT JOIN databarang db ON db.kode_brng = b.kode_brng
           WHERE COALESCE(b.sisa, 0) > 0""",
        status=st,
        label="batch",
    )
    simpan(
        "batch",
        [
            (
                str(r["kode_brng"] or ""),
                str(r["nama_brng"] or ""),
                str(r["no_batch"] or ""),
                tanggal_khanza(r["tgl_kadaluarsa"]),
                float(r["sisa"] or 0.0),
                float(r["h_beli"] or 0.0),
                str(r["no_faktur"] or ""),
            )
            for r in batch_rows
        ],
        {
            "kode_brng": str,
            "nama_brng": str,
            "no_batch": str,
            "tgl_kadaluarsa": pl_date(),
            "sisa": float,
            "h_beli": float,
            "no_faktur": str,
        },
    )

    # 3. Verifikasi Penerimaan: agregasi SP dan penerimaan terpisah sebelum join; sertakan semua SP Proses Pesan
    verif_rows = safe_query(
        conn,
        """SELECT sp.no_pemesanan, sp.tanggal tgl_sp, sp.kode_suplier,
                  COALESCE(s.nama_suplier, sp.kode_suplier) nama_suplier,
                  sp_item.kode_brng, sp_item.jml_pesan,
                  terima.tgl_terima, COALESCE(terima.jml_terima, 0) jml_terima
           FROM surat_pemesanan_medis sp
           INNER JOIN (
               SELECT no_pemesanan, kode_brng, SUM(COALESCE(jumlah, 0)) jml_pesan
               FROM detail_surat_pemesanan_medis
               GROUP BY no_pemesanan, kode_brng
           ) sp_item ON sp_item.no_pemesanan = sp.no_pemesanan
           LEFT JOIN datasuplier s ON s.kode_suplier = sp.kode_suplier
           LEFT JOIN (
               SELECT p.no_order, dp.kode_brng,
                      MIN(p.tgl_pesan) tgl_terima,
                      SUM(COALESCE(dp.jumlah, 0)) jml_terima
               FROM pemesanan p
               INNER JOIN detailpesan dp ON dp.no_faktur = p.no_faktur
               GROUP BY p.no_order, dp.kode_brng
           ) terima ON terima.no_order = sp.no_pemesanan AND terima.kode_brng = sp_item.kode_brng
           WHERE sp.tanggal >= %s OR sp.status = 'Proses Pesan'""",
        (since,),
        status=st,
        label="verifikasi_sp",
    )
    simpan(
        "verifikasi_sp",
        [
            (
                str(r["no_pemesanan"] or ""),
                tanggal_khanza(r["tgl_sp"]),
                str(r["kode_suplier"] or ""),
                str(r["nama_suplier"] or ""),
                str(r["kode_brng"] or ""),
                float(r["jml_pesan"] or 0.0),
                tanggal_khanza(r["tgl_terima"]),
                float(r["jml_terima"] or 0.0),
            )
            for r in verif_rows
        ],
        {
            "no_pemesanan": str,
            "tgl_sp": pl_date(),
            "kode_suplier": str,
            "nama_suplier": str,
            "kode_brng": str,
            "jml_pesan": float,
            "tgl_terima": pl_date(),
            "jml_terima": float,
        },
    )

    # 4. Stok Opname (Selisih Hilang & Lebih)
    opname_rows = safe_query(
        conn,
        """SELECT o.tanggal, o.kode_brng, COALESCE(db.nama_brng, o.kode_brng) nama_brng,
                  COALESCE(o.kd_bangsal, '-') kd_bangsal,
                  COALESCE(o.selisih, 0) selisih,
                  COALESCE(o.nomihilang, 0) nomihilang,
                  COALESCE(o.nomilebih, 0) nomilebih
           FROM opname o
           LEFT JOIN databarang db ON db.kode_brng = o.kode_brng
           WHERE o.tanggal >= %s AND (COALESCE(o.nomihilang, 0) > 0 OR COALESCE(o.nomilebih, 0) > 0)""",
        (since,),
        status=st,
        label="opname",
    )
    simpan(
        "opname",
        [
            (
                tanggal_khanza(r["tanggal"]),
                str(r["kode_brng"] or ""),
                str(r["nama_brng"] or ""),
                str(r["kd_bangsal"] or "-"),
                float(r["selisih"] or 0.0),
                float(r["nomihilang"] or 0.0),
                float(r["nomilebih"] or 0.0),
            )
            for r in opname_rows
        ],
        {
            "tanggal": pl_date(),
            "kode_brng": str,
            "nama_brng": str,
            "kd_bangsal": str,
            "selisih": float,
            "nomihilang": float,
            "nomilebih": float,
        },
    )

    # 5. Transaksi Terakhir non-Opname per Barang (Dead Stock / Tidak Bergerak)
    gerak_rows = safe_query(
        conn,
        """SELECT kode_brng, MAX(tanggal) tgl_terakhir
           FROM riwayat_barang_medis
           WHERE posisi <> 'Opname'
           GROUP BY kode_brng""",
        status=st,
        label="gerak_terakhir",
    )
    simpan(
        "gerak_terakhir",
        [(str(r["kode_brng"] or ""), tanggal_khanza(r["tgl_terakhir"])) for r in gerak_rows],
        {"kode_brng": str, "tgl_terakhir": pl_date()},
    )

    # 6. Stok per Depo / Bangsal aktif (identitas batch lengkap/kosong konsisten)
    depo_rows = safe_query(
        conn,
        """SELECT gb.kd_bangsal, COALESCE(bg.nm_bangsal, gb.kd_bangsal) nm_bangsal,
                  gb.kode_brng, COALESCE(db.nama_brng, gb.kode_brng) nama_brng,
                  COALESCE(SUM(gb.stok), 0) stok, COALESCE(db.h_beli, 0) h_beli
           FROM gudangbarang gb
           INNER JOIN bangsal bg ON bg.kd_bangsal = gb.kd_bangsal AND bg.status = '1'
           INNER JOIN databarang db ON db.kode_brng = gb.kode_brng
           WHERE db.status = '1'
             AND ((COALESCE(gb.no_batch, '') = '' AND COALESCE(gb.no_faktur, '') = '')
                  OR (COALESCE(gb.no_batch, '') <> '' AND COALESCE(gb.no_faktur, '') <> ''))
           GROUP BY gb.kd_bangsal, COALESCE(bg.nm_bangsal, gb.kd_bangsal), gb.kode_brng, COALESCE(db.nama_brng, gb.kode_brng), COALESCE(db.h_beli, 0)""",
        status=st,
        label="stok_depo",
    )
    simpan(
        "stok_depo",
        [
            (
                str(r["kd_bangsal"] or "-"),
                str(r["nm_bangsal"] or "-"),
                str(r["kode_brng"] or ""),
                str(r["nama_brng"] or ""),
                float(r["stok"] or 0.0),
                float(r["h_beli"] or 0.0),
            )
            for r in depo_rows
        ],
        {"kd_bangsal": str, "nm_bangsal": str, "kode_brng": str, "nama_brng": str, "stok": float, "h_beli": float},
    )

    # Agregasi terpisah agar jumlah baris faktur tidak mengalikan saldo stok.
    penerimaan = safe_query(conn, """
        SELECT kode_brng, kd_bangsal, COUNT(*) total,
               SUM(batch_ok AND ed_ok) lengkap, SUM(NOT batch_ok) tanpa_batch, SUM(NOT ed_ok) tanpa_ed
        FROM (
            SELECT d.kode_brng, p.kd_bangsal,
                   TRIM(COALESCE(d.no_batch,'')) NOT IN ('','-','0','.') batch_ok,
                   COALESCE(d.kadaluarsa >= '1000-01-01',0) ed_ok
            FROM detailpesan d JOIN pemesanan p ON d.no_faktur=p.no_faktur
            WHERE p.tgl_pesan BETWEEN CURRENT_DATE - INTERVAL 89 DAY AND CURRENT_DATE
            UNION ALL
            SELECT d.kode_brng, p.kd_bangsal,
                   TRIM(COALESCE(d.no_batch,'')) NOT IN ('','-','0','.'),
                   COALESCE(d.kadaluarsa >= '1000-01-01',0)
            FROM detailbeli d JOIN pembelian p ON d.no_faktur=p.no_faktur
            WHERE p.tgl_beli BETWEEN CURRENT_DATE - INTERVAL 89 DAY AND CURRENT_DATE
        ) masuk GROUP BY kode_brng, kd_bangsal
        """, status=st, label="penerimaan")
    simpan("penerimaan", [
        (str(r["kode_brng"]), str(r["kd_bangsal"]), int(r["total"]), int(r["lengkap"]),
         int(r["tanpa_batch"]), int(r["tanpa_ed"])) for r in penerimaan
    ], {"kode_brng": str, "kd_bangsal": str, "total": int, "lengkap": int,
        "tanpa_batch": int, "tanpa_ed": int})

    # 7. Golongan Obat (Narkotika / Psikotropika / Prekursor)
    narko_rows = safe_query(
        conn,
        """SELECT db.kode_brng, db.nama_brng, COALESCE(g.nama, '') golongan,
                  db.stokminimal AS stok_min, COALESCE(db.h_beli, 0) h_beli,
                  COALESCE(SUM(gb.stok), 0) stok
           FROM databarang db
           LEFT JOIN golongan_barang g ON g.kode = db.kode_golongan
           LEFT JOIN gudangbarang gb ON gb.kode_brng = db.kode_brng
           WHERE db.status = '1'
           GROUP BY db.kode_brng, db.nama_brng, COALESCE(g.nama, ''), db.stokminimal, db.h_beli""",
        status=st,
        label="golongan_obat",
    )
    simpan(
        "golongan_obat",
        [
            (
                str(r["kode_brng"] or ""),
                str(r["nama_brng"] or ""),
                str(r["golongan"] or ""),
                None if r["stok_min"] is None else float(r["stok_min"]),
                float(r["h_beli"] or 0.0),
                float(r["stok"] or 0.0),
            )
            for r in narko_rows
        ],
        {"kode_brng": str, "nama_brng": str, "golongan": str, "stok_min": float, "h_beli": float, "stok": float},
    )
    # Kartu stok menyimpan transaksi asli termasuk pembatalan. Hindari teks bebas dan identitas pasien.
    kartu = safe_query(conn, """
        SELECT kode_brng, kd_bangsal, CAST(tanggal AS CHAR) tanggal, CAST(jam AS CHAR) jam,
               posisi jenis, status, stok_awal awal, masuk, keluar, stok_akhir akhir,
               no_batch batch, no_faktur faktur, CAST(CURRENT_DATE AS CHAR) acuan
        FROM riwayat_barang_medis
        WHERE tanggal BETWEEN CURRENT_DATE - INTERVAL 89 DAY AND CURRENT_DATE
          AND (tanggal < CURRENT_DATE OR jam <= CURRENT_TIME OR jam IS NULL)
        """, status=st, label="kartu_stok")
    schema = dict(kode_brng=str, kd_bangsal=str, tanggal=str, jam=str, jenis=str, status=str,
                  awal=float, masuk=float, keluar=float, akhir=float, batch=str, faktur=str, acuan=str)
    simpan("kartu_stok", [tuple(r[k] for k in schema) for r in kartu], schema)
    del kartu

    # 8. HPP Farmasi: Pembelian bulanan (kredit + tunai) dari faktur asli
    hpp_beli_rows = safe_query(
        conn,
        """SELECT periode, kode_brng, MAX(nama_brng) nama_brng,
                  SUM(qty_beli) qty_beli, SUM(nilai_beli) nilai_beli
           FROM (
               SELECT DATE_FORMAT(p.tgl_pesan, '%%Y-%%m') periode, d.kode_brng,
                      COALESCE(db.nama_brng, d.kode_brng) nama_brng,
                      COALESCE(d.jumlah, 0) qty_beli,
                      COALESCE(NULLIF(d.total, 0), COALESCE(d.jumlah, 0) * COALESCE(d.h_pesan, 0)) nilai_beli
               FROM detailpesan d
               INNER JOIN pemesanan p ON p.no_faktur = d.no_faktur
               LEFT JOIN databarang db ON db.kode_brng = d.kode_brng
               WHERE p.tgl_pesan >= %s
               UNION ALL
               SELECT DATE_FORMAT(p.tgl_beli, '%%Y-%%m') periode, d.kode_brng,
                      COALESCE(db.nama_brng, d.kode_brng) nama_brng,
                      COALESCE(d.jumlah, 0) qty_beli,
                      COALESCE(NULLIF(d.total, 0), COALESCE(d.jumlah, 0) * COALESCE(d.h_beli, 0)) nilai_beli
               FROM detailbeli d
               INNER JOIN pembelian p ON p.no_faktur = d.no_faktur
               LEFT JOIN databarang db ON db.kode_brng = d.kode_brng
               WHERE p.tgl_beli >= %s
           ) beli
           GROUP BY periode, kode_brng""",
        (since, since),
        status=st,
        label="hpp_pembelian",
    )
    simpan(
        "hpp_pembelian",
        [
            (
                str(r["periode"] or ""),
                str(r["kode_brng"] or ""),
                str(r["nama_brng"] or ""),
                float(r["qty_beli"] or 0.0),
                float(r["nilai_beli"] or 0.0),
            )
            for r in hpp_beli_rows
        ],
        {"periode": str, "kode_brng": str, "nama_brng": str, "qty_beli": float, "nilai_beli": float},
    )

    # 9. HPP Farmasi: Saldo awal & akhir per bulan per depo (kompatibel MySQL 5.7+/MariaDB)
    hpp_stok_rows = safe_query(
        conn,
        """SELECT r.periode, r.kode_brng, COALESCE(db.nama_brng, r.kode_brng) nama_brng,
                  r.kd_bangsal, COALESCE(db.h_beli, 0) h_beli,
                  COALESCE(r_awal.stok_awal, 0) stok_awal,
                  COALESCE(r_akhir.stok_akhir, 0) stok_akhir
           FROM (
               SELECT DATE_FORMAT(tanggal, '%%Y-%%m') periode, kode_brng, kd_bangsal,
                      MIN(CONCAT(tanggal, ' ', COALESCE(jam, '00:00:00'))) ts_awal,
                      MAX(CONCAT(tanggal, ' ', COALESCE(jam, '00:00:00'))) ts_akhir
               FROM riwayat_barang_medis
               WHERE tanggal >= %s
               GROUP BY DATE_FORMAT(tanggal, '%%Y-%%m'), kode_brng, kd_bangsal
           ) r
           LEFT JOIN databarang db ON db.kode_brng = r.kode_brng
           LEFT JOIN (
               SELECT DATE_FORMAT(tanggal, '%%Y-%%m') periode, kode_brng, kd_bangsal,
                      CONCAT(tanggal, ' ', COALESCE(jam, '00:00:00')) ts,
                      MIN(stok_awal) stok_awal
               FROM riwayat_barang_medis
               WHERE tanggal >= %s
               GROUP BY DATE_FORMAT(tanggal, '%%Y-%%m'), kode_brng, kd_bangsal,
                        CONCAT(tanggal, ' ', COALESCE(jam, '00:00:00'))
           ) r_awal ON r_awal.periode = r.periode AND r_awal.kode_brng = r.kode_brng
                   AND r_awal.kd_bangsal = r.kd_bangsal AND r_awal.ts = r.ts_awal
           LEFT JOIN (
               SELECT DATE_FORMAT(tanggal, '%%Y-%%m') periode, kode_brng, kd_bangsal,
                      CONCAT(tanggal, ' ', COALESCE(jam, '00:00:00')) ts,
                      MAX(stok_akhir) stok_akhir
               FROM riwayat_barang_medis
               WHERE tanggal >= %s
               GROUP BY DATE_FORMAT(tanggal, '%%Y-%%m'), kode_brng, kd_bangsal,
                        CONCAT(tanggal, ' ', COALESCE(jam, '00:00:00'))
           ) r_akhir ON r_akhir.periode = r.periode AND r_akhir.kode_brng = r.kode_brng
                    AND r_akhir.kd_bangsal = r.kd_bangsal AND r_akhir.ts = r.ts_akhir""",
        (since, since, since),
        status=st,
        label="hpp_stok_bulan",
    )
    simpan(
        "hpp_stok_bulan",
        [
            (
                str(r["periode"] or ""),
                str(r["kode_brng"] or ""),
                str(r["nama_brng"] or ""),
                str(r["kd_bangsal"] or "-"),
                float(r["h_beli"] or 0.0),
                float(r["stok_awal"] or 0.0),
                float(r["stok_akhir"] or 0.0),
            )
            for r in hpp_stok_rows
        ],
        {
            "periode": str,
            "kode_brng": str,
            "nama_brng": str,
            "kd_bangsal": str,
            "h_beli": float,
            "stok_awal": float,
            "stok_akhir": float,
        },
    )

    save_status(out, st)
    if conn is not None:
        from .defecta_etl import extract as extract_defecta
        extract_defecta(conn, out / "perencanaan")


def pl_date():
    import polars as pl
    return pl.Date
