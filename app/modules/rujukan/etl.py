"""ETL read-only SIMRS Khanza untuk modul Analisa SEP & Rujukan BPJS.

Hanya menarik data agregasi operasional tanpa identitas pasien (tanpa nama/no_kartu/no_rm/telepon).
"""
from datetime import date, timedelta
import polars as pl
from app.core.etl import safe_query, save, save_status, tanggal_khanza

DEFAULT_RENTANG_HARI = 180


def extract(conn, out, days):
    rentang = max(int(days or 35), DEFAULT_RENTANG_HARI)
    since = date.today() - timedelta(days=rentang)
    st = {}

    # 1. SEP Masuk (Ralan & Ranap) — tanpa PII pasien; sertakan nama petugas dari master pegawai
    sep_rows = safe_query(
        conn,
        """SELECT bs.tglsep,
                  COALESCE(bs.jnspelayanan, '') jnspelayanan,
                  COALESCE(bs.nmppkrujukan, '') nmppkrujukan,
                  COALESCE(bs.diagawal, '') diagawal,
                  COALESCE(bs.nmdiagnosaawal, '') nmdiagnosaawal,
                  COALESCE(bs.nmpolitujuan, '') nmpolitujuan,
                  COALESCE(bs.asal_rujukan, '') asal_rujukan,
                  COALESCE(bs.klsrawat, '') klsrawat,
                  COALESCE(bs.noskdp, '') noskdp,
                  COALESCE(bs.user, '') user_petugas,
                  COALESCE(pg.nama, '') nama_petugas
           FROM bridging_sep bs
           LEFT JOIN pegawai pg ON pg.nik = bs.user
           WHERE bs.tglsep >= %s""",
        (since,),
        status=st,
        label="sep",
    )
    if st["sep"]["ok"]:
        save(
            out,
            "sep",
            [
                (
                    tanggal_khanza(r["tglsep"]),
                    str(r["jnspelayanan"] or "").strip(),
                    str(r["nmppkrujukan"] or "").strip(),
                    str(r["diagawal"] or "").strip().upper(),
                    str(r["nmdiagnosaawal"] or "").strip(),
                    str(r["nmpolitujuan"] or "").strip(),
                    str(r["asal_rujukan"] or "").strip(),
                    str(r["klsrawat"] or "").strip(),
                    str(r["noskdp"] or "").strip(),
                    str(r["user_petugas"] or "").strip(),
                    str(r["nama_petugas"] or "").strip(),
                )
                for r in sep_rows
            ],
            {
                "tgl": pl.Date,
                "jns_pelayanan": pl.Utf8,
                "nm_ppk_rujukan": pl.Utf8,
                "diag_awal": pl.Utf8,
                "nm_diag_awal": pl.Utf8,
                "nm_poli_tujuan": pl.Utf8,
                "asal_rujukan": pl.Utf8,
                "kls_rawat": pl.Utf8,
                "noskdp": pl.Utf8,
                "user": pl.Utf8,
                "nama_petugas": pl.Utf8,
            },
        )

    # 2. Rujukan Keluar BPJS — tanpa PII
    ruj_rows = safe_query(
        conn,
        """SELECT tglRujukan,
                  COALESCE(nm_ppkDirujuk, '') nm_ppk_dirujuk,
                  COALESCE(jnsPelayanan, '') jns_pelayanan,
                  COALESCE(diagRujukan, '') diag_rujukan,
                  COALESCE(nama_diagRujukan, '') nama_diag_rujukan,
                  COALESCE(tipeRujukan, '') tipe_rujukan,
                  COALESCE(nama_poliRujukan, '') nama_poli_rujukan
           FROM bridging_rujukan_bpjs
           WHERE tglRujukan >= %s""",
        (since,),
        status=st,
        label="rujukan_keluar",
    )
    if st["rujukan_keluar"]["ok"]:
        save(
            out,
            "rujukan_keluar",
            [
                (
                    tanggal_khanza(r["tglRujukan"]),
                    str(r["nm_ppk_dirujuk"] or "").strip(),
                    str(r["jns_pelayanan"] or "").strip(),
                    str(r["diag_rujukan"] or "").strip().upper(),
                    str(r["nama_diag_rujukan"] or "").strip(),
                    str(r["tipe_rujukan"] or "").strip(),
                    str(r["nama_poli_rujukan"] or "").strip(),
                )
                for r in ruj_rows
            ],
            {
                "tgl": pl.Date,
                "nm_ppk_dirujuk": pl.Utf8,
                "jns_pelayanan": pl.Utf8,
                "diag_rujukan": pl.Utf8,
                "nama_diag_rujukan": pl.Utf8,
                "tipe_rujukan": pl.Utf8,
                "nama_poli_rujukan": pl.Utf8,
            },
        )

    # 3. Surat Kontrol BPJS (untuk kepatuhan balik kontrol — dicocokkan di Python dengan noskdp)
    sk_rows = safe_query(
        conn,
        """SELECT COALESCE(no_surat, '') no_surat,
                  tgl_surat,
                  tgl_rencana,
                  COALESCE(nm_poli_bpjs, '') nm_poli_bpjs,
                  COALESCE(nm_dokter_bpjs, '') nm_dokter_bpjs,
                  COALESCE(status_prb, '') status_prb
           FROM bridging_surat_kontrol_bpjs
           WHERE tgl_rencana >= %s""",
        (since,),
        status=st,
        label="surat_kontrol",
    )
    if st["surat_kontrol"]["ok"]:
        save(
            out,
            "surat_kontrol",
            [
                (
                    str(r["no_surat"] or "").strip(),
                    tanggal_khanza(r["tgl_surat"]),
                    tanggal_khanza(r["tgl_rencana"]),
                    str(r["nm_poli_bpjs"] or "").strip(),
                    str(r["nm_dokter_bpjs"] or "").strip(),
                    str(r["status_prb"] or "").strip(),
                )
                for r in sk_rows
            ],
            {
                "no_surat": pl.Utf8,
                "tgl_surat": pl.Date,
                "tgl_rencana": pl.Date,
                "nm_poli_bpjs": pl.Utf8,
                "nm_dokter_bpjs": pl.Utf8,
                "status_prb": pl.Utf8,
            },
        )

    # 4. Audit aktivitas cetak/edit/hapus SEP dari trackersql (SELECT saja, tanpa simpan isi sqle/PII)
    audit_rows = safe_query(
        conn,
        """SELECT t.tanggal,
                  COALESCE(t.usere, '') usere,
                  COALESCE(pg.nama, '') nama_petugas,
                  CASE
                    WHEN LOWER(TRIM(t.sqle)) LIKE 'delete%%' THEN 'hapus'
                    WHEN LOWER(TRIM(t.sqle)) LIKE 'update%%' THEN 'edit'
                    WHEN LOWER(TRIM(t.sqle)) LIKE 'insert%%' THEN 'cetak'
                    ELSE 'lain'
                  END aksi
           FROM trackersql t
           LEFT JOIN pegawai pg ON pg.nik = t.usere
           WHERE t.tanggal >= %s
             AND LOWER(t.sqle) LIKE '%%bridging_sep%%'""",
        (since,),
        status=st,
        label="sep_audit",
    )
    if st["sep_audit"]["ok"]:
        save(
            out,
            "sep_audit",
            [
                (
                    tanggal_khanza(r["tanggal"]),
                    str(r["usere"] or "").strip() or "-",
                    str(r["nama_petugas"] or "").strip(),
                    str(r["aksi"] or "lain"),
                )
                for r in audit_rows
                if r.get("aksi") in ("cetak", "edit", "hapus")
            ],
            {
                "tgl": pl.Date,
                "usere": pl.Utf8,
                "nama_petugas": pl.Utf8,
                "aksi": pl.Utf8,
            },
        )

    save_status(out, st)
