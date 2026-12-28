import re
from datetime import date, timedelta
from app.core.etl import safe_query, save, save_status

AKSI = re.compile(r"\b(insert\s+into|update|delete\s+from)\s+`?(\w+)", re.I)
NAMA = {"insert": "Simpan", "update": "Ganti", "delete": "Hapus"}

def aksi(sql):
    m = AKSI.search(sql or "")
    return (NAMA[m[1].split()[0].lower()], m[2]) if m else ("Lainnya", "")

def extract(conn, out, days):
    since = date.today() - timedelta(days=days)
    st = {}
    rows = [(r["nik"], r["waktu"], "Login", "") for r in safe_query(conn,
        "SELECT nip nik, TIMESTAMP(tgl_login,jam_login) waktu FROM tracker WHERE tgl_login>=%s", (since,),
        status=st, label="tracker")]
    # Hanya jenis aksi dan nama tabel yang disimpan, isi SQL dibuang.
    for r in safe_query(conn, "SELECT usere nik, tanggal waktu, LEFT(sqle,200) s "
                         "FROM trackersql WHERE tanggal>=%s", (since,),
                         status=st, label="trackersql"):
        rows.append((r["nik"], r["waktu"], *aksi(r["s"])))
    if st["tracker"]["ok"] and st["trackersql"]["ok"]:
        save(out, "aktivitas", rows, {"nik": str, "waktu": pl_datetime(), "aksi": str, "tabel": str})

    pegawai_rows = safe_query(conn, "SELECT id,nik,nama FROM pegawai", status=st, label="pegawai")
    if st["pegawai"]["ok"]:
        save(out, "pegawai", [(r["id"], r["nik"], r["nama"]) for r in pegawai_rows], {"id": int, "nik": str, "nama": str})

    cols = ",".join(f"h{i}" for i in range(1, 32))
    start = since - timedelta(days=1)
    jadwal = [(r["id"], int(r["tahun"]), int(r["bulan"]), [r[f"h{i}"] or "" for i in range(1, 32)])
              for r in safe_query(conn, f"SELECT id,tahun,bulan,{cols} FROM jadwal_pegawai "
                                   "WHERE tahun>=%s", (str(start.year),), status=st, label="jadwal_pegawai")]
    if st["jadwal_pegawai"]["ok"]:
        save(out, "jadwal", jadwal, {"id": int, "tahun": int, "bulan": int, "hari": pl_list()})

    shift = []
    for r in safe_query(conn, "SELECT shift,jam_masuk,jam_pulang FROM jam_masuk", status=st, label="jam_masuk"):
        if r["jam_masuk"] is None or r["jam_pulang"] is None:
            shift.append((r["shift"], 0, 0))
        else:
            shift.append((r["shift"], int(r["jam_masuk"].total_seconds()),
                          int(r["jam_pulang"].total_seconds())))
    if st["jam_masuk"]["ok"]:
        save(out, "shift", shift, {"shift": str, "masuk": int, "pulang": int})

    # Perlakuan khusus dokter: jadwal praktik diambil dari tabel dokter & jadwal
    dokter = [(r["kd_dokter"],) for r in safe_query(conn, "SELECT kd_dokter FROM dokter", status=st, label="dokter")]
    if st["dokter"]["ok"]:
        save(out, "dokter", dokter, {"nik": str})

    jadwal_dokter = []
    for r in safe_query(conn, "SELECT kd_dokter,hari_kerja,jam_mulai,jam_selesai FROM jadwal", status=st, label="jadwal_dokter"):
        if r["jam_mulai"] is None or r["jam_selesai"] is None:
            continue
        jadwal_dokter.append((
            r["kd_dokter"],
            (r["hari_kerja"] or "").upper(),
            int(r["jam_mulai"].total_seconds()),
            int(r["jam_selesai"].total_seconds()),
        ))
    if st["jadwal_dokter"]["ok"]:
        save(out, "jadwal_dokter", jadwal_dokter, {"nik": str, "hari": str, "mulai": int, "selesai": int})

    # Unit/departemen & jabatan pegawai untuk rekap kepatuhan per ruangan di modul SDM
    unit_rows = safe_query(
        conn,
        """SELECT p.nik, COALESCE(d.nama, p.departemen, '-') unit, COALESCE(p.jbtn, '-') jabatan
           FROM pegawai p
           LEFT JOIN departemen d ON d.dep_id = p.departemen""",
        status=st,
        label="pegawai_unit",
    )
    if st["pegawai_unit"]["ok"]:
        save(
            out,
            "pegawai_unit",
            [(str(r["nik"] or ""), str(r["unit"] or "-"), str(r["jabatan"] or "-")) for r in unit_rows],
            {"nik": str, "unit": str, "jabatan": str},
        )
    save_status(out, st)

def pl_datetime():
    import polars as pl
    return pl.Datetime

def pl_list():
    import polars as pl
    return pl.List(pl.String)
