from collections import Counter, defaultdict
from datetime import date, timedelta

from .service import status_stok_master


def ikhtisar(stok, pemakaian, hari_ini=None):
    """Satu nilai per tanggal. Hari tanpa catatan tidak dihitung sebagai nol."""
    status = Counter(status_stok_master(float(r["stok"] or 0), r.get("stok_min")) for r in stok)
    warna = [
        ("Normal", "Normal", "#064E3B"), ("Kosong", "Kosong", "#DC2626"),
        ("Anomali", "Negatif", "#B91C1C"), ("Menipis", "Menipis", "#FACC15"),
        ("Unknown", "Tanpa minimum", "#94A3B8"),
    ]
    bagian = []
    awal = 0
    for key, nama, color in warna:
        persen = 100 * status[key] / len(stok) if stok else 0
        if status[key]:
            bagian.append(dict(nama=nama, warna=color, jumlah=status[key], awal=awal, persen=persen))
        awal += persen

    hari_ini = hari_ini or date.today()
    nilai = defaultdict(float)
    for row in pemakaian:
        tgl = row.get("tgl")
        if isinstance(tgl, date) and tgl < hari_ini:
            nilai[tgl] += float(row.get("nilai") or 0)
    akhir = hari_ini - timedelta(days=1)
    mulai = akhir - timedelta(days=77 + akhir.weekday())
    hari = []
    for i in range(84):
        tgl = mulai + timedelta(days=i)
        hari.append(dict(tgl=tgl.isoformat(), nilai=round(nilai[tgl]) if tgl in nilai else None))
    return dict(bagian=bagian, total=len(stok), hari=hari, akhir=akhir.isoformat())
