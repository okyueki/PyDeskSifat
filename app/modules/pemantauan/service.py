from collections import Counter
from datetime import datetime, time, timedelta

STATUS_TIDAK_TERTIB = ("Di luar jam shift", "Tidak dijadwalkan")
STATUS_DATA_BELUM_LENGKAP = ("Jadwal belum diisi", "Jam shift belum diatur", "Akun non-pegawai")
STATUS_DOKTER_KHUSUS = ("Dokter (luar jam praktik)", "Dokter (fleksibel/on-call)")
STATUS_TEMUAN = STATUS_TIDAK_TERTIB + STATUS_DATA_BELUM_LENGKAP + STATUS_DOKTER_KHUSUS

HARI_KHANZA = ("SENIN", "SELASA", "RABU", "KAMIS", "JUMAT", "SABTU", "AKHAD")

KATEGORI_STATUS = {
    "tidak_tertib": STATUS_TIDAK_TERTIB,
    "dokter": STATUS_DOKTER_KHUSUS,
    "data": STATUS_DATA_BELUM_LENGKAP,
    "semua": STATUS_TEMUAN,
}


def is_dokter(nik, nama="", dokter_set=None):
    """Deteksi apakah akun adalah dokter (prioritas tabel dokter, fallback awalan nama)."""
    if dokter_set is not None and nik in dokter_set:
        return True
    n = (nama or "").strip().lower()
    return n.startswith(("dr.", "dr ", "drg.", "drg "))


def status(
    pid,
    waktu,
    jadwal,
    shift,
    toleransi=timedelta(hours=1),
    dokter=False,
    nik="",
    jadwal_dokter=None,
    toleransi_dokter=timedelta(hours=2),
):
    """jadwal: {(id,tahun,bulan): [31 kode]}; shift: {kode: (detik_masuk, detik_pulang)}
    jadwal_dokter: {(nik, HARI_KHANZA): [(detik_mulai, detik_selesai), ...]}
    """
    if dokter:
        if jadwal_dokter:
            d = waktu.date()
            sesi = jadwal_dokter.get((nik, HARI_KHANZA[d.weekday()]), ())
            for mulai, selesai in sesi:
                if mulai == 0 and selesai == 0:
                    continue
                awal = datetime.combine(d, time()) + timedelta(seconds=mulai)
                akhir = datetime.combine(d, time()) + timedelta(seconds=selesai)
                if akhir <= awal:
                    akhir += timedelta(days=1)
                if awal - toleransi_dokter <= waktu <= akhir + toleransi_dokter:
                    return "Sesuai jadwal"
            # Ada jadwal praktik dokter pada hari lain di minggu ini
            punya_jadwal = any(jadwal_dokter.get((nik, h)) for h in HARI_KHANZA)
            if punya_jadwal:
                return "Dokter (luar jam praktik)"
        return "Dokter (fleksibel/on-call)"

    if pid is None:
        return "Akun non-pegawai"

    def kode(d):
        baris = jadwal.get((pid, d.year, d.month))
        return None if baris is None else baris[d.day - 1]

    # kemarin (shift malam), hari ini, besok (datang awal untuk shift 00:00)
    for geser in (-1, 0, 1):
        d = waktu.date() + timedelta(days=geser)
        jam = shift.get(kode(d))
        if not jam or jam == (0, 0):
            continue
        awal = datetime.combine(d, time()) + timedelta(seconds=jam[0])
        akhir = datetime.combine(d, time()) + timedelta(seconds=jam[1])
        if akhir <= awal:
            akhir += timedelta(days=1)
        if awal - toleransi <= waktu <= akhir + toleransi:
            return "Sesuai jadwal"

    k = kode(waktu.date())
    if k is None:
        return "Jadwal belum diisi"
    if k == "":
        return "Tidak dijadwalkan"
    if shift.get(k, (0, 0)) == (0, 0):
        return "Jam shift belum diatur"
    return "Di luar jam shift"


def analisa_petugas(aktivitas, status_fokus=STATUS_TIDAK_TERTIB):
    """Rekap ketidakpatuhan per petugas, diurutkan otomatis dari yang paling sering."""
    fokus = set(status_fokus)
    grup = {}
    for a in aktivitas:
        nik = a.get("nik") or ""
        nama = a.get("nama") or ""
        st = a["status"]
        g = grup.get(nik)
        if g is None:
            g = {
                "nik": nik,
                "nama": nama,
                "total": 0,
                "temuan": 0,
                "di_luar_shift": 0,
                "tidak_dijadwalkan": 0,
                "jadwal_kosong": 0,
                "non_pegawai": 0,
                "aksi_hapus": 0,
                "terakhir": None,
                "_hari": set(),
                "_status": Counter(),
                "_aksi": Counter(),
            }
            grup[nik] = g
        elif not g["nama"] and nama:
            g["nama"] = nama

        g["total"] += 1
        if st not in fokus:
            continue

        g["temuan"] += 1
        if st == "Di luar jam shift":
            g["di_luar_shift"] += 1
        elif st == "Tidak dijadwalkan":
            g["tidak_dijadwalkan"] += 1
        elif st in ("Jadwal belum diisi", "Jam shift belum diatur"):
            g["jadwal_kosong"] += 1
        elif st == "Akun non-pegawai":
            g["non_pegawai"] += 1

        aksi = a.get("aksi") or "Lainnya"
        if aksi == "Hapus":
            g["aksi_hapus"] += 1
        g["_status"][st] += 1
        g["_aksi"][aksi] += 1

        w = a.get("waktu")
        if w is not None:
            g["_hari"].add(w.date())
            if g["terakhir"] is None or w > g["terakhir"]:
                g["terakhir"] = w

    hasil = []
    for g in grup.values():
        if g["temuan"] == 0:
            continue
        status_cnt = g.pop("_status")
        aksi_cnt = g.pop("_aksi")
        hari_set = g.pop("_hari")
        g["hari"] = len(hari_set)
        g["persen"] = round(g["temuan"] / g["total"] * 100, 1) if g["total"] else 0.0
        g["status_utama"] = status_cnt.most_common(1)[0][0]
        g["aksi_utama"] = aksi_cnt.most_common(1)[0][0]
        hasil.append(g)

    hasil.sort(
        key=lambda x: (x["temuan"], x["hari"], x["persen"], x["terakhir"] or datetime.min),
        reverse=True,
    )
    return hasil
