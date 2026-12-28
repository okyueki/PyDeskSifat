"""Pemetaan metrik pemantauan ke 3 pilar MRMIK 2.2: Kerahasiaan, Integritas, Keamanan."""


def _status_level(skor_kritis: int, skor_perhatian: int) -> str:
    if skor_kritis > 0:
        return "Risiko Tinggi"
    if skor_perhatian > 0:
        return "Perlu Perhatian"
    return "Terkendali"


def ringkas_pilar_mrmik(
    jml_tidak_tertib: int,
    jml_dokter_khusus: int,
    non_pegawai: list,
    tabel_audit: list,
    jml_data_kurang: int,
    ringkasan_ml: dict,
    tindak_lanjut: list,
) -> list:
    """Bangun ringkasan modular 3 pilar MRMIK 2.2 untuk dashboard dan laporan cetak."""
    jml_non_pegawai = len(non_pegawai)
    hapus_non_pegawai = sum(n.get("hapus", 0) for n in non_pegawai)

    tabel_kritis = [t for t in tabel_audit if t.get("kritis")]
    hapus_kritis = sum(t.get("hapus", 0) for t in tabel_kritis)
    ganti_kritis = sum(t.get("ganti", 0) for t in tabel_kritis)

    tl_open = sum(1 for x in tindak_lanjut if x.get("status") in ("Open", "Proses"))
    tl_closed = sum(1 for x in tindak_lanjut if x.get("status") == "Closed")
    tl_membaik = sum(1 for x in tindak_lanjut if x.get("efektivitas") in ("Membaik", "Nihil (Aman)"))
    risiko_tinggi = ringkasan_ml.get("risiko_tinggi", 0)
    jml_anomali = ringkasan_ml.get("jml_anomali", 0)

    return [
        {
            "kode": "kerahasiaan",
            "nama": "Kerahasiaan Data",
            "subjudul": "Confidentiality — Siapa yang mengakses?",
            "status": _status_level(hapus_non_pegawai + (1 if jml_non_pegawai > 0 else 0), jml_tidak_tertib),
            "target": "#daftar-petugas",
            "metrik": [
                ("Akses di luar shift / libur", jml_tidak_tertib),
                ("Akun non-pegawai aktif", jml_non_pegawai),
                ("Aktivitas dokter terpisah", jml_dokter_khusus),
            ],
        },
        {
            "kode": "integritas",
            "nama": "Integritas Data",
            "subjudul": "Integrity — Apakah data berubah/terhapus sah?",
            "status": _status_level(hapus_kritis, ganti_kritis + jml_data_kurang),
            "target": "#audit-keamanan",
            "metrik": [
                ("Aksi hapus tabel kritis", hapus_kritis),
                ("Aksi ganti tabel kritis", ganti_kritis),
                ("Jadwal / data belum lengkap", jml_data_kurang),
            ],
        },
        {
            "kode": "keamanan",
            "nama": "Keamanan & Perbaikan",
            "subjudul": "Security — Apakah kontrol & PDCA berjalan?",
            "status": _status_level(risiko_tinggi, tl_open + jml_anomali),
            "target": "#tindak-lanjut",
            "metrik": [
                ("Petugas risiko tinggi / anomali ML", f"{risiko_tinggi} / {jml_anomali}"),
                ("Tindak lanjut open / proses", tl_open),
                ("Perbaikan closed / membaik", f"{tl_closed} / {tl_membaik}"),
            ],
        },
    ]
