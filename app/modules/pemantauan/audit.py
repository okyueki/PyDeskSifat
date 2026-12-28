import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from app.modules.pemantauan.service import STATUS_DATA_BELUM_LENGKAP, STATUS_DOKTER_KHUSUS, STATUS_TIDAK_TERTIB

TABEL_KRITIS_KEYS = (
    "billing",
    "nota",
    "pembayaran",
    "bayar",
    "reg_periksa",
    "resep",
    "obat",
    "pemeriksaan",
    "resume",
    "pasien",
    "user",
    "pegawai",
    "jadwal",
    "diagnosa",
    "tindakan",
    "kamar_inap",
    "lab",
    "radiologi",
    "rm",
)


def is_tabel_kritis(nama_tabel: str) -> bool:
    t = (nama_tabel or "").lower()
    if not t:
        return False
    return any(k in t for k in TABEL_KRITIS_KEYS)


def tren_bulanan(aktivitas):
    """Rekap tren bulanan untuk bukti evaluasi berkelanjutan MRMIK 2.2 EP 2."""
    set_tidak_tertib = set(STATUS_TIDAK_TERTIB)
    set_data_kurang = set(STATUS_DATA_BELUM_LENGKAP)
    grup = defaultdict(lambda: {
        "total": 0,
        "tidak_tertib": 0,
        "data_kurang": 0,
        "hapus": 0,
        "ganti": 0,
        "_aktif": set(),
        "_melanggar": set(),
    })

    for a in aktivitas:
        w = a.get("waktu")
        if w is None:
            continue
        bln = f"{w.year:04d}-{w.month:02d}"
        g = grup[bln]
        g["total"] += 1
        nik = a.get("nik") or ""
        if nik:
            g["_aktif"].add(nik)
        st = a.get("status")
        if st in set_tidak_tertib:
            g["tidak_tertib"] += 1
            if nik:
                g["_melanggar"].add(nik)
        elif st in set_data_kurang:
            g["data_kurang"] += 1
        aksi = a.get("aksi")
        if aksi == "Hapus":
            g["hapus"] += 1
        elif aksi == "Ganti":
            g["ganti"] += 1

    hasil = []
    for bln in sorted(grup.keys()):
        g = grup[bln]
        tot = max(1, g["total"])
        hasil.append({
            "bulan": bln,
            "total": g["total"],
            "tidak_tertib": g["tidak_tertib"],
            "persen_tidak_tertib": round(g["tidak_tertib"] / tot * 100, 1),
            "data_kurang": g["data_kurang"],
            "persen_data_kurang": round(g["data_kurang"] / tot * 100, 1),
            "hapus": g["hapus"],
            "ganti": g["ganti"],
            "petugas_aktif": len(g["_aktif"]),
            "petugas_tidak_tertib": len(g["_melanggar"]),
        })
    return hasil


def audit_tabel(aktivitas):
    """Rekap aksi Hapus/Ganti/Simpan per tabel untuk audit tabel kritis EP 2."""
    grup = defaultdict(lambda: {
        "total": 0,
        "simpan": 0,
        "ganti": 0,
        "hapus": 0,
        "_user": set(),
    })
    for a in aktivitas:
        tabel = a.get("tabel") or ""
        if not tabel:
            continue
        g = grup[tabel]
        g["total"] += 1
        aksi = a.get("aksi")
        if aksi == "Simpan":
            g["simpan"] += 1
        elif aksi == "Ganti":
            g["ganti"] += 1
        elif aksi == "Hapus":
            g["hapus"] += 1
        nik = a.get("nik") or ""
        if nik:
            g["_user"].add(nik)

    hasil = []
    for tabel, g in grup.items():
        if g["hapus"] == 0 and g["ganti"] == 0:
            continue
        hasil.append({
            "tabel": tabel,
            "kritis": is_tabel_kritis(tabel),
            "total": g["total"],
            "simpan": g["simpan"],
            "ganti": g["ganti"],
            "hapus": g["hapus"],
            "jumlah_user": len(g["_user"]),
        })

    hasil.sort(key=lambda x: (x["kritis"], x["hapus"], x["ganti"], x["total"]), reverse=True)
    return hasil


def audit_non_pegawai(aktivitas):
    """Daftar akun yang aktif di SIMRS tetapi tidak ada di master pegawai."""
    grup = defaultdict(lambda: {
        "total": 0,
        "hapus": 0,
        "ganti": 0,
        "login": 0,
        "terakhir": None,
        "_hari": set(),
        "_aksi": Counter(),
    })
    for a in aktivitas:
        if a.get("status") != "Akun non-pegawai":
            continue
        nik = a.get("nik") or "(kosong)"
        g = grup[nik]
        g["total"] += 1
        aksi = a.get("aksi") or "Lainnya"
        g["_aksi"][aksi] += 1
        if aksi == "Hapus":
            g["hapus"] += 1
        elif aksi == "Ganti":
            g["ganti"] += 1
        elif aksi == "Login":
            g["login"] += 1
        w = a.get("waktu")
        if w is not None:
            g["_hari"].add(w.date())
            if g["terakhir"] is None or w > g["terakhir"]:
                g["terakhir"] = w

    hasil = []
    for nik, g in grup.items():
        hasil.append({
            "nik": nik,
            "total": g["total"],
            "hapus": g["hapus"],
            "ganti": g["ganti"],
            "login": g["login"],
            "hari": len(g["_hari"]),
            "aksi_utama": g["_aksi"].most_common(1)[0][0] if g["_aksi"] else "-",
            "terakhir": g["terakhir"],
        })

    hasil.sort(key=lambda x: (x["hapus"], x["total"], x["hari"]), reverse=True)
    return hasil


# --- Deteksi Pemisahan Tugas / Segregation of Duties (Panduan Khanza hal. 7 & Lampiran A) ---

PERAN_SENSITIF_TABEL = {
    "Pemesanan SP": ("surat_pemesanan_medis", "detail_surat_pemesanan_medis", "surat_pemesanan_non_medis"),
    "Penerimaan Faktur": ("pemesanan", "detailpesan", "ipsrspemesanan"),
    "Pembayaran Hutang": ("bayar_pemesanan", "bayar_pemesanan_non_medis", "bayar_beban_hutang_lain"),
    "Ubah Tarif": ("jns_perawatan", "jns_perawatan_inap", "jns_perawatan_lab", "jns_perawatan_radiologi"),
    "Batal / Edit Nota": ("nota_jalan", "nota_inap", "billing"),
}

PASANGAN_KONFLIK_SOD = (
    ("Pemesanan SP", "Penerimaan Faktur", "Pengadaan: pesan & terima oleh akun yang sama"),
    ("Penerimaan Faktur", "Pembayaran Hutang", "Pengadaan: terima & bayar oleh akun yang sama"),
    ("Pemesanan SP", "Pembayaran Hutang", "Pengadaan: pesan & bayar oleh akun yang sama"),
    ("Ubah Tarif", "Batal / Edit Nota", "Keuangan: ubah tarif & sentuh nota/billing"),
)


def audit_sod(aktivitas):
    """Deteksi konflik pemisahan tugas (SoD) dari jejak tabel di trackersql."""
    tabel_ke_peran = {}
    for peran, daftar in PERAN_SENSITIF_TABEL.items():
        for tbl in daftar:
            tabel_ke_peran[tbl.lower()] = peran

    per_user = defaultdict(lambda: {"nama": "", "peran": Counter(), "terakhir": None})
    for a in aktivitas:
        tabel = (a.get("tabel") or "").lower()
        peran = tabel_ke_peran.get(tabel)
        if not peran:
            continue
        # Untuk billing/nota hanya hitung aksi Ganti/Hapus (bukan Simpan transaksi kasir biasa)
        if peran == "Batal / Edit Nota" and a.get("aksi") not in ("Ganti", "Hapus"):
            continue
        nik = a.get("nik") or "(kosong)"
        g = per_user[nik]
        if not g["nama"] and a.get("nama"):
            g["nama"] = a["nama"]
        g["peran"][peran] += 1
        w = a.get("waktu")
        if w is not None and (g["terakhir"] is None or w > g["terakhir"]):
            g["terakhir"] = w

    hasil = []
    for nik, g in per_user.items():
        peran_set = set(g["peran"].keys())
        konflik = [ket for p1, p2, ket in PASANGAN_KONFLIK_SOD if p1 in peran_set and p2 in peran_set]
        if not konflik:
            continue
        hasil.append({
            "nik": nik,
            "nama": g["nama"] or "(Non-pegawai)",
            "peran": sorted(peran_set),
            "rincian": dict(g["peran"]),
            "konflik": konflik,
            "jumlah_konflik": len(konflik),
            "terakhir": g["terakhir"],
        })

    hasil.sort(key=lambda x: (x["jumlah_konflik"], sum(x["rincian"].values())), reverse=True)
    return hasil


# --- Register Tindak Lanjut (MRMIK 2.2 EP 3) ---

def _conn(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tindak_lanjut (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nik TEXT NOT NULL DEFAULT '',
            nama TEXT NOT NULL DEFAULT '',
            kategori TEXT NOT NULL DEFAULT 'tidak_tertib',
            temuan_awal INTEGER NOT NULL DEFAULT 0,
            tindakan TEXT NOT NULL,
            pic TEXT NOT NULL DEFAULT '',
            tanggal_selesai TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Open',
            catatan TEXT NOT NULL DEFAULT '',
            dibuat_pada TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn


def tambah_tindak_lanjut(
    db_path: Path,
    nik: str,
    nama: str,
    kategori: str,
    temuan_awal: int,
    tindakan: str,
    pic: str = "",
    tanggal_selesai: str = "",
    status: str = "Open",
    catatan: str = "",
):
    if status not in ("Open", "Proses", "Closed"):
        status = "Open"
    now = datetime.now().strftime("%Y-%m-%d")
    with closing(_conn(db_path)) as conn, conn:
        cur = conn.execute(
            """INSERT INTO tindak_lanjut
               (nik, nama, kategori, temuan_awal, tindakan, pic, tanggal_selesai, status, catatan, dibuat_pada)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                nik.strip(),
                nama.strip(),
                kategori.strip() or "tidak_tertib",
                max(0, int(temuan_awal or 0)),
                tindakan.strip(),
                pic.strip(),
                tanggal_selesai.strip(),
                status,
                catatan.strip(),
                now,
            ),
        )
        return cur.lastrowid


def ubah_tindak_lanjut(db_path: Path, item_id: int, status: str, tanggal_selesai: str = "", catatan: str = ""):
    if status not in ("Open", "Proses", "Closed"):
        return False
    tgl = tanggal_selesai.strip()
    if status == "Closed" and not tgl:
        tgl = date.today().isoformat()
    with closing(_conn(db_path)) as conn, conn:
        cur = conn.execute(
            "UPDATE tindak_lanjut SET status=?, tanggal_selesai=?, catatan=? WHERE id=?",
            (status, tgl, catatan.strip(), int(item_id)),
        )
        return cur.rowcount > 0


def hapus_tindak_lanjut(db_path: Path, item_id: int):
    with closing(_conn(db_path)) as conn, conn:
        cur = conn.execute("DELETE FROM tindak_lanjut WHERE id=?", (int(item_id),))
        return cur.rowcount > 0


def daftar_tindak_lanjut(db_path: Path):
    if not db_path.exists():
        return []
    with closing(_conn(db_path)) as conn:
        rows = conn.execute("SELECT * FROM tindak_lanjut ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


def _cocok_kategori(status_val: str, kategori: str) -> bool:
    if kategori == "data":
        return status_val in STATUS_DATA_BELUM_LENGKAP
    if kategori == "dokter":
        return status_val in STATUS_DOKTER_KHUSUS
    if kategori == "semua":
        return status_val != "Sesuai jadwal"
    return status_val in STATUS_TIDAK_TERTIB


def verifikasi_tindak_lanjut(items, semua_aktivitas, jendela_hari: int = 14):
    """Hitung perbandingan Before -> After dari log SIMRS setelah tanggal perbaikan (EP 3)."""
    if not items:
        return []

    maks_tgl = None
    for a in semua_aktivitas:
        w = a.get("waktu")
        if w is not None:
            d = w.date()
            if maks_tgl is None or d > maks_tgl:
                maks_tgl = d

    hasil = []
    for it in items:
        tgl_str = it.get("tanggal_selesai") or ""
        try:
            tgl_ref = date.fromisoformat(tgl_str) if tgl_str else None
        except ValueError:
            tgl_ref = None

        sebelum = None
        sesudah = None
        delta_pct = None
        efektivitas = "Menunggu tanggal selesai"

        if tgl_ref is not None and maks_tgl is not None:
            awal_sblm = tgl_ref - timedelta(days=jendela_hari)
            akhir_sblm = tgl_ref - timedelta(days=1)
            awal_ssdh = tgl_ref
            akhir_ssdh = tgl_ref + timedelta(days=jendela_hari - 1)

            nik_target = (it.get("nik") or "").strip()
            kat = it.get("kategori") or "tidak_tertib"
            cnt_sblm = 0
            cnt_ssdh = 0
            for a in semua_aktivitas:
                w = a.get("waktu")
                if w is None:
                    continue
                if nik_target and (a.get("nik") or "") != nik_target:
                    continue
                if not _cocok_kategori(a.get("status", ""), kat):
                    continue
                d = w.date()
                if awal_sblm <= d <= akhir_sblm:
                    cnt_sblm += 1
                elif awal_ssdh <= d <= akhir_ssdh:
                    cnt_ssdh += 1

            sebelum = cnt_sblm
            if maks_tgl < awal_ssdh:
                efektivitas = "Menunggu data baru"
            else:
                sesudah = cnt_ssdh
                if sebelum == 0 and sesudah == 0:
                    delta_pct = 0.0
                    efektivitas = "Nihil (Aman)"
                elif sebelum == 0 and sesudah > 0:
                    delta_pct = 100.0
                    efektivitas = "Meningkat"
                else:
                    delta_pct = round((sesudah - sebelum) / sebelum * 100.0, 1)
                    if sesudah < sebelum:
                        efektivitas = "Membaik"
                    elif sesudah == sebelum:
                        efektivitas = "Tetap"
                    else:
                        efektivitas = "Meningkat"

        hasil.append({
            **it,
            "sebelum": sebelum,
            "sesudah": sesudah,
            "delta_pct": delta_pct,
            "efektivitas": efektivitas,
        })
    return hasil
