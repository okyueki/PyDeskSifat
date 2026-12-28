import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

STATUS_VALID = ("Open", "Berjalan", "Selesai")
DIMENSI_VALID = (
    "Klinis × Keuangan",
    "Klinis × SDM",
    "Klinis × Farmasi",
    "Keamanan & Mutu",
)


def _conn(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS keputusan (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tanggal_rapat TEXT NOT NULL,
            dimensi TEXT NOT NULL DEFAULT 'Klinis × Keuangan',
            masalah TEXT NOT NULL,
            data_rujukan TEXT NOT NULL DEFAULT '',
            keputusan TEXT NOT NULL,
            pic TEXT NOT NULL DEFAULT '',
            target_tanggal TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Open',
            hasil_evaluasi TEXT NOT NULL DEFAULT '',
            dibuat_pada TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn


def tambah_keputusan(
    db_path: Path,
    tanggal_rapat: str,
    dimensi: str,
    masalah: str,
    data_rujukan: str,
    keputusan: str,
    pic: str = "",
    target_tanggal: str = "",
    status: str = "Open",
    hasil_evaluasi: str = "",
):
    if status not in STATUS_VALID:
        status = "Open"
    if not tanggal_rapat.strip():
        tanggal_rapat = date.today().isoformat()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with closing(_conn(db_path)) as conn, conn:
        cur = conn.execute(
            """INSERT INTO keputusan
               (tanggal_rapat, dimensi, masalah, data_rujukan, keputusan, pic, target_tanggal, status, hasil_evaluasi, dibuat_pada)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                tanggal_rapat.strip(),
                dimensi.strip() or DIMENSI_VALID[0],
                masalah.strip(),
                data_rujukan.strip(),
                keputusan.strip(),
                pic.strip(),
                target_tanggal.strip(),
                status,
                hasil_evaluasi.strip(),
                now,
            ),
        )
        return cur.lastrowid


def ubah_keputusan(
    db_path: Path,
    item_id: int,
    status: str,
    hasil_evaluasi: str = "",
    target_tanggal: str = "",
):
    if status not in STATUS_VALID:
        return False
    with closing(_conn(db_path)) as conn, conn:
        cur = conn.execute(
            "UPDATE keputusan SET status=?, hasil_evaluasi=?, target_tanggal=? WHERE id=?",
            (status, hasil_evaluasi.strip(), target_tanggal.strip(), int(item_id)),
        )
        return cur.rowcount > 0


def hapus_keputusan(db_path: Path, item_id: int):
    with closing(_conn(db_path)) as conn, conn:
        cur = conn.execute("DELETE FROM keputusan WHERE id=?", (int(item_id),))
        return cur.rowcount > 0


def daftar_keputusan(db_path: Path):
    if not db_path.exists():
        return []
    with closing(_conn(db_path)) as conn:
        rows = conn.execute("SELECT * FROM keputusan ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]
