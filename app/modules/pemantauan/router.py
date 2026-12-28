import csv
import io
from collections import Counter, defaultdict
from datetime import date, timedelta
from urllib.parse import urlencode
import polars as pl
from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse, Response
from app.core.config import DATA
from app.core.etl import read_etl_errors
from app.core.parquet import cache_key, read_opsional
from app.core.web import templates
from app.modules.pemantauan.audit import (
    audit_non_pegawai,
    audit_sod,
    audit_tabel,
    daftar_tindak_lanjut,
    hapus_tindak_lanjut,
    tambah_tindak_lanjut,
    tren_bulanan,
    ubah_tindak_lanjut,
    verifikasi_tindak_lanjut,
)
from app.modules.pemantauan.ml import analisa_ml
from app.modules.pemantauan.pilar import ringkas_pilar_mrmik
from app.modules.pemantauan.service import (
    KATEGORI_STATUS,
    STATUS_DATA_BELUM_LENGKAP,
    STATUS_DOKTER_KHUSUS,
    STATUS_TIDAK_TERTIB,
    analisa_petugas,
    is_dokter,
    status,
)

TITLE = 'Audit pengguna'
MODULE_META = {
    "kode": "MRMIK 2.2",
    "ringkasan": "Periksa aktivitas akun, temuan audit, dan tindak lanjut atas risiko keamanan data.",
    "indikator": [
        "Ranking petugas tidak tertib & skor risiko ML",
        "Pemisahan khusus dokter (jam praktik / on-call)",
        "Audit tabel kritis (hapus & ganti) & akun non-pegawai",
        "Tren evaluasi bulanan (EP 2)",
        "Register perbaikan & verifikasi before/after (EP 3)",
    ],
}
router = APIRouter()

KATEGORI_LABEL = {
    "tidak_tertib": "Tidak tertib (di luar shift / libur)",
    "dokter": "Dokter (luar jam praktik / on-call)",
    "data": "Data belum lengkap (jadwal / non-pegawai)",
    "semua": "Semua temuan",
}

TAB_VALID = ("ringkasan", "petugas", "integritas", "perbaikan", "log")
LOG_PER_HALAMAN = 50

# Cache in-memory berdasarkan (mtime_ns, size) agar perpindahan tab/filter instan.
_DATA_CACHE = {"key": None, "data": None}


def _read_parquet(name):
    return pl.read_parquet(DATA / "pemantauan" / f"{name}.parquet").to_dicts()


def _muat_data_simrs():
    base = DATA / "pemantauan"
    files = ("shift", "pegawai", "jadwal", "aktivitas", "dokter", "jadwal_dokter")
    key = cache_key(base, files)
    if _DATA_CACHE["key"] == key and _DATA_CACHE["data"] is not None:
        return _DATA_CACHE["data"]

    pegawai = {r["nik"]: r for r in _read_parquet("pegawai")}
    jadwal = {(r["id"], r["tahun"], r["bulan"]): r["hari"] for r in _read_parquet("jadwal")}
    shift = {r["shift"]: (r["masuk"], r["pulang"]) for r in _read_parquet("shift")}
    dokter_set = {r["nik"] for r in read_opsional(base / "dokter.parquet") if r.get("nik")}
    jadwal_dokter = defaultdict(list)
    for r in read_opsional(base / "jadwal_dokter.parquet"):
        jadwal_dokter[(r["nik"], (r["hari"] or "").upper())].append((r["mulai"], r["selesai"]))

    # Evaluasi status sekali saat data parquet berubah (bukan tiap request).
    semua_riwayat = []
    for a in _read_parquet("aktivitas"):
        w = a["waktu"]
        if w is None:
            continue
        nik = a["nik"] or ""
        p = pegawai.get(nik, {})
        nama = p.get("nama") or ""
        dr = is_dokter(nik, nama, dokter_set)
        s = status(p.get("id"), w, jadwal, shift, dokter=dr, nik=nik, jadwal_dokter=jadwal_dokter)
        semua_riwayat.append({**a, "nik": nik, "nama": nama, "status": s, "is_dokter": dr})

    data = {
        "pegawai": pegawai,
        "semua_riwayat": semua_riwayat,
        "tren": tren_bulanan(semua_riwayat),
        "etl_errors": read_etl_errors(base),
        "diperbarui": date.fromtimestamp((base / "shift.parquet").stat().st_mtime),
    }
    _DATA_CACHE["key"] = key
    _DATA_CACHE["data"] = data
    return data


def _db_tindak_lanjut():
    return DATA / "pemantauan" / "tindak_lanjut.db"


def _bangun_konteks(
    dari: date | None,
    sampai: date | None,
    kategori: str,
    cari: str,
    petugas: str = "",
    tab: str = "ringkasan",
    hal: int = 1,
):
    sampai = sampai or date.today()
    dari = dari or sampai - timedelta(days=7)
    if kategori not in KATEGORI_STATUS:
        kategori = "tidak_tertib"
    if tab not in TAB_VALID:
        tab = "ringkasan"
    hal = max(1, int(hal or 1))

    status_fokus = set(KATEGORI_STATUS[kategori])
    cari_bersih = cari.strip().lower()
    file = DATA / "pemantauan" / "shift.parquet"
    ctx = {
        "dari": dari,
        "sampai": sampai,
        "kategori": kategori,
        "kategori_label": KATEGORI_LABEL[kategori],
        "cari": cari,
        "petugas": petugas,
        "tab": tab,
        "hal": hal,
        "siap": file.exists(),
    }
    if not ctx["siap"]:
        return ctx

    cache = _muat_data_simrs()
    pegawai = cache["pegawai"]
    semua_riwayat = cache["semua_riwayat"]
    tren = cache["tren"]

    set_data_kurang = set(STATUS_DATA_BELUM_LENGKAP)
    set_tidak_tertib = set(STATUS_TIDAK_TERTIB)
    set_dokter = set(STATUS_DOKTER_KHUSUS)

    semua_periode = []
    temuan = []
    jml_tidak_tertib = 0
    jml_data_kurang = 0
    jml_dokter_khusus = 0

    for baris in semua_riwayat:
        d = baris["waktu"].date()
        if not dari <= d <= sampai:
            continue
        if cari_bersih and cari_bersih not in f"{baris['nik']} {baris['nama']}".lower():
            continue
        semua_periode.append(baris)
        s = baris["status"]
        if s in set_tidak_tertib:
            jml_tidak_tertib += 1
        elif s in set_data_kurang:
            jml_data_kurang += 1
        elif s in set_dokter:
            jml_dokter_khusus += 1
        if s in status_fokus:
            temuan.append(baris)

    rekap_dasar = analisa_petugas(semua_periode, status_fokus)
    rekap, ringkasan_ml, heatmap, scatter = analisa_ml(rekap_dasar, temuan)
    top_petugas = [
        {
            "label": f"{r['nama'] or '(Non-pegawai)'} ({r['nik'] or '-'})",
            "temuan": r["temuan"],
            "skor_risiko": r["skor_risiko"],
            "level": r["level_risiko"],
            "nik": r["nik"],
        }
        for r in rekap[:10]
    ]
    top_petugas.reverse()

    detail = temuan
    petugas_nama = ""
    if petugas:
        detail = [t for t in temuan if t["nik"] == petugas]
        petugas_nama = pegawai.get(petugas, {}).get("nama") or "(Non-pegawai)"
    detail.sort(key=lambda x: x["waktu"], reverse=True)

    detail_total = len(detail)
    total_hal = max(1, (detail_total + LOG_PER_HALAMAN - 1) // LOG_PER_HALAMAN)
    if hal > total_hal:
        hal = total_hal
    mulai_idx = (hal - 1) * LOG_PER_HALAMAN
    rows = detail[mulai_idx: mulai_idx + LOG_PER_HALAMAN]

    tabel_audit = audit_tabel(semua_periode)
    non_pegawai = audit_non_pegawai(semua_periode)
    sod_konflik = audit_sod(semua_periode)
    tl_raw = daftar_tindak_lanjut(_db_tindak_lanjut())
    tindak_lanjut = verifikasi_tindak_lanjut(tl_raw, semua_riwayat)
    pilar_mrmik = ringkas_pilar_mrmik(
        jml_tidak_tertib=jml_tidak_tertib,
        jml_dokter_khusus=jml_dokter_khusus,
        non_pegawai=non_pegawai,
        tabel_audit=tabel_audit,
        jml_data_kurang=jml_data_kurang,
        ringkasan_ml=ringkasan_ml,
        tindak_lanjut=tindak_lanjut,
    )

    total = len(semua_periode)
    jumlah = len(temuan)
    persen_temuan = round(jumlah / total * 100, 1) if total else 0.0
    ctx.update(
        total=total,
        jumlah=jumlah,
        persen_temuan=persen_temuan,
        jml_tidak_tertib=jml_tidak_tertib,
        jml_data_kurang=jml_data_kurang,
        jml_dokter_khusus=jml_dokter_khusus,
        rekap=rekap,
        ringkasan_ml=ringkasan_ml,
        heatmap=heatmap,
        scatter=scatter,
        top_petugas=top_petugas,
        tren=tren,
        tabel_audit=tabel_audit,
        non_pegawai=non_pegawai,
        sod_konflik=sod_konflik,
        tindak_lanjut=tindak_lanjut,
        pilar_mrmik=pilar_mrmik,
        user=len(rekap),
        detail_total=detail_total,
        total_hal=total_hal,
        hal=hal,
        rows=rows,
        petugas_nama=petugas_nama,
        grafik=Counter(t["status"] for t in temuan).most_common(),
        diperbarui=cache["diperbarui"],
        etl_errors=cache["etl_errors"],
        dicetak=date.today(),
    )
    return ctx


@router.get("/")
def page(
    request: Request,
    dari: date | None = None,
    sampai: date | None = None,
    kategori: str = "tidak_tertib",
    cari: str = "",
    petugas: str = "",
    tab: str = "ringkasan",
    hal: int = 1,
):
    ctx = _bangun_konteks(dari, sampai, kategori, cari, petugas, tab, hal)
    return templates.TemplateResponse(request, "modules/pemantauan/page.html", ctx)


@router.get("/export/csv")
def export_csv(
    dari: date | None = None,
    sampai: date | None = None,
    kategori: str = "tidak_tertib",
    cari: str = "",
):
    ctx = _bangun_konteks(dari, sampai, kategori, cari)
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow([
        "Peringkat", "Nama", "NIP", "Skor Risiko", "Level Risiko",
        "Skor Anomali ML", "Status Anomali", "Temuan", "Total Aktivitas",
        "Rasio (%)", "Hari Kejadian", "Aksi Hapus", "Tabel Unik",
        "Lonjakan Harian", "Alasan Deteksi", "Terakhir",
    ])
    for idx, r in enumerate(ctx.get("rekap", []), start=1):
        w.writerow([
            idx, r["nama"] or "(Non-pegawai)", r["nik"], r["skor_risiko"],
            r["level_risiko"], r["skor_anomali"],
            "Anomali" if r["is_anomali"] else "Normal",
            r["temuan"], r["total"], r["persen"], r["hari"],
            r["aksi_hapus"], r["tabel_unik"], r["lonjakan_harian"],
            "; ".join(r["alasan_ml"]), r["terakhir"] or "",
        ])
    nama_file = f"pemantauan_{ctx['dari']}_{ctx['sampai']}.csv"
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nama_file}"'},
    )


@router.get("/export/laporan")
def export_laporan(
    request: Request,
    dari: date | None = None,
    sampai: date | None = None,
    kategori: str = "tidak_tertib",
    cari: str = "",
):
    ctx = _bangun_konteks(dari, sampai, kategori, cari)
    return templates.TemplateResponse(request, "modules/pemantauan/laporan.html", ctx)


def _redirect_kembali(dari: str, sampai: str, kategori: str, cari: str, tab: str = "perbaikan"):
    qs = urlencode({"tab": tab, "dari": dari, "sampai": sampai, "kategori": kategori, "cari": cari})
    return RedirectResponse(f"/pemantauan/?{qs}", status_code=303)


@router.post("/tindak-lanjut")
def post_tindak_lanjut(
    nik: str = Form(""),
    nama: str = Form(""),
    kategori: str = Form("tidak_tertib"),
    temuan_awal: int = Form(0),
    tindakan: str = Form(...),
    pic: str = Form(""),
    tanggal_selesai: str = Form(""),
    status: str = Form("Open"),
    catatan: str = Form(""),
    dari: str = Form(""),
    sampai: str = Form(""),
    cari: str = Form(""),
):
    if tindakan.strip():
        tambah_tindak_lanjut(
            _db_tindak_lanjut(),
            nik=nik,
            nama=nama,
            kategori=kategori,
            temuan_awal=temuan_awal,
            tindakan=tindakan,
            pic=pic,
            tanggal_selesai=tanggal_selesai,
            status=status,
            catatan=catatan,
        )
    return _redirect_kembali(dari, sampai, kategori, cari, tab="perbaikan")


@router.post("/tindak-lanjut/{item_id}/status")
def post_ubah_tindak_lanjut(
    item_id: int,
    status: str = Form(...),
    tanggal_selesai: str = Form(""),
    catatan: str = Form(""),
    dari: str = Form(""),
    sampai: str = Form(""),
    kategori: str = Form("tidak_tertib"),
    cari: str = Form(""),
):
    ubah_tindak_lanjut(_db_tindak_lanjut(), item_id, status, tanggal_selesai, catatan)
    return _redirect_kembali(dari, sampai, kategori, cari, tab="perbaikan")


@router.post("/tindak-lanjut/{item_id}/hapus")
def post_hapus_tindak_lanjut(
    item_id: int,
    dari: str = Form(""),
    sampai: str = Form(""),
    kategori: str = Form("tidak_tertib"),
    cari: str = Form(""),
):
    hapus_tindak_lanjut(_db_tindak_lanjut(), item_id)
    return _redirect_kembali(dari, sampai, kategori, cari, tab="perbaikan")
