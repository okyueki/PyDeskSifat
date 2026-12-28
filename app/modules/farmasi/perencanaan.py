"""Mesin simulasi Defecta, anggaran multi-pemasok, dan Draft PO lokal (read-only terhadap Khanza)."""
import sqlite3
from contextlib import closing
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from math import ceil
from pathlib import Path


def _dec(val) -> Decimal:
    return Decimal(str(val))


def _rp(val: Decimal) -> int:
    return int(val.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def normalisasi_harga_historis(total_baris, qty_transaksi, faktor_historis):
    """P0 #4: hitung harga per satuan dasar memakai faktor saat transaksi, bukan isi master terbaru."""
    f = _dec(faktor_historis)
    q = _dec(qty_transaksi)
    if f <= 0 or q <= 0:
        raise ValueError("qty_transaksi dan faktor_historis wajib > 0")
    return _dec(total_baris) / (q * f)


def estimasi_harga_kemasan(harga_dasar, faktor_baru) -> int:
    f = _dec(faktor_baru)
    if f <= 0:
        raise ValueError("faktor_baru wajib > 0")
    return _rp(_dec(harga_dasar) * f)


def hitung_defecta(
    pemakaian_14h: float,
    stok: float,
    lead_time: int,
    hari_cadangan: int,
    hari_cakupan: int,
    faktor_beli: float = 1.0,
    po_jadwal=None,
):
    """Hitung Defecta + proyeksi tanggal tiba PO (P0 #1)."""
    peringatan = []
    tahan = False
    d = max(Decimal(0), _dec(pemakaian_14h)) / 14
    l = max(0, ceil(_dec(lead_time)))
    b = max(0, int(hari_cadangan))
    c = max(0, int(hari_cakupan))
    f = _dec(faktor_beli)

    if stok < 0:
        peringatan.append("Stok negatif, wajib verifikasi fisik")
        tahan = True
    if pemakaian_14h < 0 or c <= 0 or hari_cadangan < 0 or lead_time < 0:
        raise ValueError("Parameter hari tidak sah")
    if d == 0:
        tahan = True
        peringatan.append("Pemakaian 14 hari nol, perlu tinjauan")
    if f <= 0:
        peringatan.append("Faktor satuan beli tidak valid")
        tahan = True

    min_usulan = ceil(_dec(pemakaian_14h) * b / 14)
    rop = min_usulan + ceil(_dec(pemakaian_14h) * l / 14)
    threshold = rop + ceil(_dec(pemakaian_14h) * c / 14)

    # P0 #1: pisahkan PO dengan ETA valid vs tanpa ETA, lalu proyeksikan saldo harian
    horizon = b + l + c
    po_terjadwal = []
    po_total = Decimal(0)
    ada_eta_kosong = False
    for eta, qty in (po_jadwal or ()):
        q = _dec(qty)
        if q <= 0:
            continue
        if eta is None or eta < 1:
            ada_eta_kosong = True
        elif eta <= horizon:
            po_total += q
            po_terjadwal.append((int(eta), q))

    if ada_eta_kosong:
        peringatan.append("Ada PO tanpa ETA, perlu konfirmasi kedatangan")
        tahan = True

    posisi = _dec(stok) + po_total
    usulan_dasar = max(0, threshold - posisi) if posisi <= rop else 0
    if usulan_dasar > 0 and f > 0:
        jumlah_kemasan = ceil(usulan_dasar / f)
        jumlah_aktual = jumlah_kemasan * f
    else:
        jumlah_kemasan = 0
        jumlah_aktual = 0.0

    # Periksa kekurangan sebelum pasokan, terpisah dari penurunan setelah kiriman terakhir.
    batas_proyeksi = max(0, l - 1) if usulan_dasar > 0 else max((t for t, _ in po_terjadwal), default=0)
    hari_habis = None
    if d > 0 and batas_proyeksi > 0:
        saldo = _dec(stok)
        datang_per_hari = {}
        for eta, q in po_terjadwal:
            datang_per_hari[eta] = datang_per_hari.get(eta, 0) + q
        for hari in range(1, batas_proyeksi + 1):
            saldo += datang_per_hari.get(hari, 0)
            saldo -= d
            if saldo < 0:
                hari_habis = hari
                break
        if hari_habis is not None:
            peringatan.append(f"Potensi stok habis pada hari ke-{hari_habis} sebelum PO mencukupi")
            tahan = True

    return {
        "horizon": horizon,
        "jadwal": po_terjadwal,
        "d_harian": round(d, 4),
        "min_usulan": min_usulan,
        "rop": rop,
        "threshold": threshold,
        "po_aktif": po_total,
        "posisi_stok": posisi,
        "usulan_dasar": usulan_dasar,
        "jumlah_kemasan": jumlah_kemasan,
        "jumlah_aktual": jumlah_aktual,
        "hari_habis": hari_habis,
        "tahan_finalisasi": tahan,
        "peringatan": peringatan,
    }


def hitung_anggaran(alokasi_rows, biaya_tambahan=0):
    """Hitung total tablet dan anggaran multi-pemasok memakai Decimal (ROUND_HALF_UP)."""
    total_qty_dasar = Decimal("0")
    total_item = Decimal("0")
    rincian = []
    harga_lengkap = True
    for r in alokasi_rows:
        qty_dasar = _dec(r["kemasan"]) * _dec(r["faktor"])
        total_qty_dasar += qty_dasar
        if r.get("harga_dasar") is None:
            harga_lengkap = False
            subtotal = None
        else:
            subtotal = _rp(qty_dasar * _dec(r["harga_dasar"]))
            total_item += Decimal(subtotal)
        rincian.append({**r, "qty_dasar": float(qty_dasar), "subtotal": subtotal})
    tambahan = _rp(_dec(biaya_tambahan))
    total_akhir = _rp(total_item) + tambahan if harga_lengkap else None
    return {
        "total_qty_dasar": float(total_qty_dasar),
        "subtotal_item": _rp(total_item),
        "biaya_tambahan": tambahan,
        "total_anggaran": total_akhir,
        "harga_lengkap": harga_lengkap,
        "rincian": rincian,
    }


# --- Penyimpanan SQLite Lokal (milik dashboard, bukan Khanza) ---

def _conn(db_path: Path, immediate: bool = False):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10, isolation_level=None if immediate else "")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS draft (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            grup_id TEXT NOT NULL,
            kunci_permintaan TEXT NOT NULL,
            kelompok_depo TEXT NOT NULL,
            kode_suplier TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Draft',
            pembuat TEXT NOT NULL DEFAULT '',
            dibuat_pada TEXT NOT NULL,
            UNIQUE(kunci_permintaan, kode_suplier),
            UNIQUE(grup_id, kode_suplier)
        );
        CREATE TABLE IF NOT EXISTS draft_item (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            draft_id INTEGER NOT NULL REFERENCES draft(id),
            kode_brng TEXT NOT NULL,
            kelompok_depo TEXT NOT NULL,
            qty_dasar REAL NOT NULL,
            harga_dasar REAL,
            faktor REAL NOT NULL DEFAULT 1,
            UNIQUE(draft_id, kode_brng)
        );
        CREATE TABLE IF NOT EXISTS alokasi_sp (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            no_pemesanan TEXT NOT NULL,
            kode_suplier TEXT NOT NULL,
            kode_brng TEXT NOT NULL,
            kd_bangsal TEXT NOT NULL,
            qty_dasar REAL NOT NULL,
            eta_tgl TEXT NOT NULL DEFAULT '',
            status_konfirmasi TEXT NOT NULL DEFAULT 'Terkonfirmasi',
            pemeriksa TEXT NOT NULL DEFAULT '',
            dibuat_pada TEXT NOT NULL,
            UNIQUE(no_pemesanan, kode_brng, kd_bangsal)
        );
    """)
    return conn


def buat_grup_draft(
    db_path: Path,
    kunci_permintaan: str,
    kelompok_depo: str,
    pembuat: str,
    items,
    kebutuhan_maks: dict,
):
    """P0 #2: buat satu draft per pemasok secara atomik, idempoten, dan tahan alokasi ganda.

    items: [{"kode_suplier", "kode_brng", "qty_dasar", "harga_dasar", "faktor"}, ...]
    """
    now = datetime.now().isoformat(timespec="seconds")
    grup_id = f"GRP-{kunci_permintaan}"
    with closing(_conn(db_path, immediate=True)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            # Idempotensi: klik ganda dengan kunci_permintaan sama mengembalikan grup yang sudah ada
            existing = conn.execute(
                "SELECT id FROM draft WHERE kunci_permintaan=? ORDER BY id", (kunci_permintaan,)
            ).fetchall()
            if existing:
                conn.execute("COMMIT")
                return {"grup_id": grup_id, "draft_ids": [r["id"] for r in existing], "duplikat": True}

            # Cek total alokasi aktif (status != 'Batal') + permintaan baru per barang dalam kelompok
            tambahan = {}
            for it in items:
                kd = it["kode_brng"]
                tambahan[kd] = tambahan.get(kd, 0.0) + float(it["qty_dasar"])
            for kd, qty_baru in tambahan.items():
                row = conn.execute(
                    """SELECT COALESCE(SUM(di.qty_dasar), 0) total
                       FROM draft_item di
                       JOIN draft d ON d.id = di.draft_id
                       WHERE di.kode_brng=? AND di.kelompok_depo=? AND d.status <> 'Batal'""",
                    (kd, kelompok_depo),
                ).fetchone()
                batas = float(kebutuhan_maks.get(kd, 0.0))
                if float(row["total"]) + qty_baru > batas + 1e-6:
                    raise ValueError(
                        f"Alokasi {kd} ({float(row['total']) + qty_baru:g}) melebihi kebutuhan ({batas:g})"
                    )

            by_sup = {}
            for it in items:
                by_sup.setdefault(it["kode_suplier"], []).append(it)

            draft_ids = []
            for sup, sup_items in by_sup.items():
                cur = conn.execute(
                    """INSERT INTO draft (grup_id, kunci_permintaan, kelompok_depo, kode_suplier, status, pembuat, dibuat_pada)
                       VALUES (?, ?, ?, ?, 'Draft', ?, ?)""",
                    (grup_id, kunci_permintaan, kelompok_depo, sup, pembuat, now),
                )
                did = cur.lastrowid
                draft_ids.append(did)
                for it in sup_items:
                    conn.execute(
                        """INSERT INTO draft_item (draft_id, kode_brng, kelompok_depo, qty_dasar, harga_dasar, faktor)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (did, it["kode_brng"], kelompok_depo, float(it["qty_dasar"]), it.get("harga_dasar"), float(it.get("faktor", 1))),
                    )
            conn.execute("COMMIT")
            return {"grup_id": grup_id, "draft_ids": draft_ids, "duplikat": False}
        except Exception:
            conn.execute("ROLLBACK")
            raise


def batal_draft(db_path: Path, draft_id: int) -> bool:
    """Pembatalan logis: melepaskan alokasi aktif tanpa menghapus jejak."""
    with closing(_conn(db_path)) as conn, conn:
        cur = conn.execute("UPDATE draft SET status='Batal' WHERE id=? AND status <> 'Batal'", (int(draft_id),))
        return cur.rowcount > 0


def simpan_alokasi_sp(
    db_path: Path,
    no_pemesanan: str,
    kode_suplier: str,
    kode_brng: str,
    kd_bangsal: str,
    qty_dasar: float,
    sisa_sp: float,
    eta_tgl: str = "",
    pemeriksa: str = "",
):
    """P0 #3: simpan alokasi SP lama (tanpa draft lokal) dan cegah melebihi sisa_sp."""
    now = datetime.now().isoformat(timespec="seconds")
    with closing(_conn(db_path)) as conn, conn:
        row = conn.execute(
            """SELECT COALESCE(SUM(qty_dasar), 0) total
               FROM alokasi_sp
               WHERE no_pemesanan=? AND kode_brng=? AND kd_bangsal <> ?""",
            (no_pemesanan, kode_brng, kd_bangsal),
        ).fetchone()
        if float(row["total"]) + float(qty_dasar) > float(sisa_sp) + 1e-6:
            raise ValueError(
                f"Total alokasi SP {no_pemesanan}/{kode_brng} melebihi sisa SP ({sisa_sp:g})"
            )
        conn.execute(
            """INSERT INTO alokasi_sp (no_pemesanan, kode_suplier, kode_brng, kd_bangsal, qty_dasar, eta_tgl, pemeriksa, dibuat_pada)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(no_pemesanan, kode_brng, kd_bangsal)
               DO UPDATE SET qty_dasar=excluded.qty_dasar, eta_tgl=excluded.eta_tgl, pemeriksa=excluded.pemeriksa""",
            (no_pemesanan, kode_suplier, kode_brng, kd_bangsal, float(qty_dasar), eta_tgl, pemeriksa, now),
        )


def cek_rekonsiliasi_sp(db_path: Path, no_pemesanan: str, kode_brng: str, sisa_sp_terbaru: float):
    """Tandai perlu_rekonsiliasi bila penerimaan baru membuat total alokasi > sisa SP terbaru."""
    with closing(_conn(db_path)) as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(qty_dasar), 0) total FROM alokasi_sp WHERE no_pemesanan=? AND kode_brng=?",
            (no_pemesanan, kode_brng),
        ).fetchone()
    total_alokasi = float(row["total"])
    return {
        "total_alokasi": total_alokasi,
        "sisa_sp": float(sisa_sp_terbaru),
        "perlu_rekonsiliasi": total_alokasi > float(sisa_sp_terbaru) + 1e-6,
    }
