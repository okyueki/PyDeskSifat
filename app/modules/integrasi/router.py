import csv
import io
from collections import Counter
from datetime import date, timedelta
from urllib.parse import urlencode
import polars as pl
from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse, Response
from app.core.config import DATA
from app.core.etl import read_etl_errors
from app.core.parquet import cache_key, read_opsional
from app.core.web import templates
from app.modules.integrasi.keputusan import (
    DIMENSI_VALID,
    daftar_keputusan,
    hapus_keputusan,
    tambah_keputusan,
    ubah_keputusan,
)
from app.modules.integrasi.service import analisa_integrasi, gabung_sinyal_lintas_modul

TITLE = 'Lintas unit'
MODULE_META = {
    "kode": "INTEGRASI",
    "ringkasan": "Tinjau tren kunjungan, tagihan, dan obat. Pantau risiko stok habis dan catat keputusan rapat.",
    "indikator": [
        "Kunjungan dan pembatalan",
        "Tren tagihan dan nilai pemakaian obat",
        "Tingkat hunian tempat tidur",
        "Perkiraan risiko stok habis",
        "Temuan dan catatan keputusan",
    ],
}
router = APIRouter()

TAB_VALID = ("ringkasan", "farmasi", "keputusan")
_CACHE = {"key": None, "data": None}


def _muat_data():
    base = DATA / "integrasi"
    pemantauan_akt = DATA / "pemantauan" / "aktivitas.parquet"
    names = ("registrasi", "billing", "ranap", "kapasitas_tt", "diagnosa", "farmasi_pakai", "farmasi_stok", "resep_harian")
    key = cache_key(base, names, extra_paths=(pemantauan_akt,))
    if _CACHE["key"] == key and _CACHE["data"] is not None:
        return _CACHE["data"]

    billing_map = {r["no_rawat"]: r["total_biaya"] for r in read_opsional(base / "billing.parquet")}
    diag_map = {r["no_rawat"]: (r["kd_penyakit"], r["nm_penyakit"]) for r in read_opsional(base / "diagnosa.parquet")}
    akt_raw = [
        (r["nik"], r["waktu"].date())
        for r in read_opsional(pemantauan_akt)
        if r.get("nik") and r.get("waktu") is not None
    ]

    reg_path = base / "registrasi.parquet"
    diperbarui = date.fromtimestamp(reg_path.stat().st_mtime) if reg_path.exists() else date.today()
    data = {
        "registrasi": read_opsional(reg_path),
        "billing_map": billing_map,
        "ranap": read_opsional(base / "ranap.parquet"),
        "kapasitas_tt": read_opsional(base / "kapasitas_tt.parquet"),
        "diag_map": diag_map,
        "farmasi_pakai": read_opsional(base / "farmasi_pakai.parquet"),
        "farmasi_stok": read_opsional(base / "farmasi_stok.parquet"),
        "resep_harian": read_opsional(base / "resep_harian.parquet"),
        "akt_raw": akt_raw,
        "etl_errors": read_etl_errors(base),
        "diperbarui": diperbarui,
    }
    _CACHE["key"] = key
    _CACHE["data"] = data
    return data


def muat_analisa_integrasi(dari: date, sampai: date):
    """Satu pintu hitung integrasi + filter tanggal aktivitas SDM (dipakai bersama oleh integrasi, keuangan, dan sdm)."""
    d = _muat_data()
    akt_sdm_periode = Counter(nik for nik, tgl in d["akt_raw"] if dari <= tgl <= sampai)
    hasil = analisa_integrasi(
        registrasi=d["registrasi"],
        billing_map=d["billing_map"],
        ranap=d["ranap"],
        kapasitas_tt=d["kapasitas_tt"],
        diagnosa_map=d["diag_map"],
        farmasi_pakai=d["farmasi_pakai"],
        farmasi_stok=d["farmasi_stok"],
        resep_harian=d["resep_harian"],
        dari=dari,
        sampai=sampai,
        aktivitas_sdm=akt_sdm_periode,
    )
    return hasil, d


def _db_keputusan():
    return DATA / "integrasi" / "keputusan.db"


def _sinyal_lintas_modul(dari: date, sampai: date):
    """Ambil ringkasan indikator kritis dari pemantauan, farmasi, dan keuangan bila tersedia."""
    info = {}
    if (DATA / "pemantauan" / "shift.parquet").exists():
        try:
            from app.modules.pemantauan.audit import audit_non_pegawai, audit_sod
            from app.modules.pemantauan.router import _muat_data_simrs
            dp = _muat_data_simrs()
            periode = [b for b in dp["semua_riwayat"] if dari <= b["waktu"].date() <= sampai]
            info["jml_sod"] = len(audit_sod(periode))
            info["jml_non_pegawai"] = len(audit_non_pegawai(periode))
        except Exception:
            pass

    if (DATA / "farmasi" / "stok.parquet").exists():
        try:
            from app.modules.farmasi.router import _muat_data as _muat_farmasi
            from app.modules.farmasi.service import analisa_farmasi
            df = _muat_farmasi()
            hf = analisa_farmasi(df["stok"], df["batch"], df["verifikasi_sp"], df["opname"], df["gerak_terakhir"])
            info["jml_fefo"] = hf["kpi"]["jml_fefo"]
            info["ketepatan_supplier"] = hf["kpi"]["ketepatan_rs"]
        except Exception:
            pass

    if (DATA / "keuangan" / "rvp.parquet").exists() or (DATA / "keuangan" / "jurnal_selisih.parquet").exists():
        try:
            from app.modules.keuangan.service import ringkas_jurnal, ringkas_rvp
            keu_dir = DATA / "keuangan"
            rvp = ringkas_rvp(read_opsional(keu_dir / "rvp.parquet"), dari, sampai)
            jur = ringkas_jurnal(
                read_opsional(keu_dir / "jurnal_harian.parquet"),
                read_opsional(keu_dir / "jurnal_selisih.parquet"),
                read_opsional(keu_dir / "nota_harian.parquet"),
                dari,
                sampai,
            )
            info["jml_rvp_rugi"] = rvp["jml_rugi"]
            info["jml_jurnal_selisih"] = jur["jml_selisih"]
        except Exception:
            pass
    return info


def _bangun_konteks(dari: date | None, sampai: date | None, tab: str = "ringkasan"):
    sampai = sampai or date.today()
    dari = dari or sampai - timedelta(days=30)
    if tab not in TAB_VALID:
        tab = "ringkasan"
    reg_path = DATA / "integrasi" / "registrasi.parquet"
    ctx = {
        "dari": dari,
        "sampai": sampai,
        "tab": tab,
        "siap": reg_path.exists(),
        "dimensi_list": DIMENSI_VALID,
        "today_iso": date.today().isoformat(),
    }
    if not ctx["siap"]:
        return ctx

    hasil, d = muat_analisa_integrasi(dari, sampai)
    sinyal_penuh = gabung_sinyal_lintas_modul(hasil["sinyal"], _sinyal_lintas_modul(dari, sampai))
    keputusan = daftar_keputusan(_db_keputusan())
    ctx.update(
        **{**hasil, "sinyal": sinyal_penuh},
        keputusan_list=keputusan,
        etl_errors=d["etl_errors"],
        diperbarui=d["diperbarui"],
        dicetak=date.today(),
    )
    return ctx


@router.get("/")
def page(request: Request, dari: date | None = None, sampai: date | None = None, tab: str = "ringkasan"):
    # Pertahankan tautan lama saat rincian dipusatkan di modul pemilik.
    if tab in ("keuangan", "sdm"):
        params = {"tab": "poli" if tab == "keuangan" else "dokter"}
        if dari:
            params["dari"] = dari
        if sampai:
            params["sampai"] = sampai
        return RedirectResponse(f"/{tab}/?{urlencode(params)}", status_code=302)
    ctx = _bangun_konteks(dari, sampai, tab)
    return templates.TemplateResponse(request, "modules/integrasi/page.html", ctx)


@router.get("/export/csv")
def export_csv(dari: date | None = None, sampai: date | None = None):
    ctx = _bangun_konteks(dari, sampai, "ringkasan")
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow(["Poli", "Kunjungan", "Batal", "% Batal", "Belum Billing", "Total Billing", "Rata-rata/Pasien"])
    for p in ctx.get("poli_rows", []):
        w.writerow([
            p["nm_poli"], p["kunjungan"], p["batal"], p["batal_pct"],
            p["belum_billing"], p["billing"], p["rata_biaya"],
        ])
    nama = f"integrasi_klinis_{ctx['dari']}_{ctx['sampai']}.csv"
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nama}"'},
    )


@router.get("/export/laporan")
def export_laporan(request: Request, dari: date | None = None, sampai: date | None = None):
    ctx = _bangun_konteks(dari, sampai, "ringkasan")
    return templates.TemplateResponse(request, "modules/integrasi/laporan.html", ctx)


def _redirect(dari: str, sampai: str):
    qs = urlencode({"tab": "keputusan", "dari": dari, "sampai": sampai})
    return RedirectResponse(f"/integrasi/?{qs}", status_code=303)


@router.post("/keputusan")
def post_keputusan(
    tanggal_rapat: str = Form(""),
    dimensi: str = Form("Klinis × Keuangan"),
    masalah: str = Form(...),
    data_rujukan: str = Form(""),
    keputusan: str = Form(...),
    pic: str = Form(""),
    target_tanggal: str = Form(""),
    status: str = Form("Open"),
    hasil_evaluasi: str = Form(""),
    dari: str = Form(""),
    sampai: str = Form(""),
):
    if masalah.strip() and keputusan.strip():
        tambah_keputusan(
            _db_keputusan(),
            tanggal_rapat=tanggal_rapat,
            dimensi=dimensi,
            masalah=masalah,
            data_rujukan=data_rujukan,
            keputusan=keputusan,
            pic=pic,
            target_tanggal=target_tanggal,
            status=status,
            hasil_evaluasi=hasil_evaluasi,
        )
    return _redirect(dari, sampai)


@router.post("/keputusan/{item_id}/status")
def post_ubah_keputusan(
    item_id: int,
    status: str = Form(...),
    hasil_evaluasi: str = Form(""),
    target_tanggal: str = Form(""),
    dari: str = Form(""),
    sampai: str = Form(""),
):
    ubah_keputusan(_db_keputusan(), item_id, status, hasil_evaluasi, target_tanggal)
    return _redirect(dari, sampai)


@router.post("/keputusan/{item_id}/hapus")
def post_hapus_keputusan(item_id: int, dari: str = Form(""), sampai: str = Form("")):
    hapus_keputusan(_db_keputusan(), item_id)
    return _redirect(dari, sampai)
