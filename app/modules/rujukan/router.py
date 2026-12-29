import csv
import io
from datetime import date, timedelta
from fastapi import APIRouter, Request
from fastapi.responses import Response
from app.core.config import DATA
from app.core.etl import read_etl_errors
from app.core.parquet import cache_key, read_opsional
from app.core.web import templates
from app.modules.rujukan.service import (
    analisa_kepatuhan_kontrol,
    analisa_petugas_sep,
    analisa_rujukan,
)

TITLE = "SEP & rujukan"
MODULE_META = {
    "kode": "RUJUKAN",
    "ringkasan": "Analisa rujukan keluar BPJS (penyakit & faskes tujuan), asal rujukan masuk, dan komposisi SEP.",
    "indikator": [
        "Top faskes tujuan rujukan keluar",
        "Penyakit (ICD-10) paling sering dirujuk keluar",
        "Matriks penyakit lari ke faskes mana",
        "Top FKTP asal rujukan masuk & SEP Ralan/Ranap",
    ],
}
router = APIRouter()

TAB_VALID = ("keluar", "masuk", "kontrol", "petugas")
_CACHE = {"key": None, "data": None}


def _muat_data():
    base = DATA / "rujukan"
    names = ("sep", "rujukan_keluar", "surat_kontrol", "sep_audit")
    key = cache_key(base, names)
    if _CACHE["key"] == key and _CACHE["data"] is not None:
        return _CACHE["data"]

    sep_path = base / "sep.parquet"
    diperbarui = date.fromtimestamp(sep_path.stat().st_mtime) if sep_path.exists() else date.today()
    data = {
        "sep": read_opsional(sep_path),
        "rujukan_keluar": read_opsional(base / "rujukan_keluar.parquet"),
        "surat_kontrol": read_opsional(base / "surat_kontrol.parquet"),
        "sep_audit": read_opsional(base / "sep_audit.parquet"),
        "etl_errors": read_etl_errors(base),
        "diperbarui": diperbarui,
    }
    _CACHE["key"] = key
    _CACHE["data"] = data
    return data


def _bangun_konteks(
    dari: date | None = None,
    sampai: date | None = None,
    tab: str = "keluar",
    kat: str = "",
):
    sampai = sampai or date.today()
    dari = dari or (sampai - timedelta(days=90))
    if tab not in TAB_VALID:
        tab = "keluar"
    if kat not in ("", "rs", "fktp"):
        kat = ""
    siap = (DATA / "rujukan" / "sep.parquet").exists() or (DATA / "rujukan" / "rujukan_keluar.parquet").exists()
    ctx = {
        "dari": dari,
        "sampai": sampai,
        "tab": tab,
        "kat": kat,
        "siap": siap,
    }
    if not siap:
        return ctx

    d = _muat_data()
    hasil = analisa_rujukan(d["sep"], d["rujukan_keluar"], dari, sampai, filter_kategori=kat)
    kontrol = analisa_kepatuhan_kontrol(d["surat_kontrol"], d["sep"], dari, sampai)
    petugas = analisa_petugas_sep(d["sep"], d["sep_audit"], dari, sampai)
    ctx.update(**hasil, **kontrol, **petugas, etl_errors=d["etl_errors"], diperbarui=d["diperbarui"])
    return ctx


@router.get("/")
def page(
    request: Request,
    dari: date | None = None,
    sampai: date | None = None,
    tab: str = "keluar",
    kat: str = "",
):
    ctx = _bangun_konteks(dari, sampai, tab, kat)
    return templates.TemplateResponse(request, "modules/rujukan/page.html", ctx)


@router.get("/export/csv")
def export_csv(
    dari: date | None = None,
    sampai: date | None = None,
    tab: str = "keluar",
    kat: str = "",
):
    ctx = _bangun_konteks(dari, sampai, tab, kat)
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    if tab == "masuk":
        w.writerow(["FKTP Asal Rujukan", "Jumlah SEP", "Porsi (%)"])
        for row in ctx.get("pengirim_rows", []):
            w.writerow([row["faskes"], row["jumlah"], row["porsi_pct"]])
        nama = f"sep_pengirim_{ctx['dari']}_{ctx['sampai']}.csv"
    elif tab == "kontrol":
        w.writerow(["Poli BPJS", "Jatuh Tempo", "Balik Kontrol", "Tidak Balik", "% Kepatuhan"])
        for row in ctx.get("kontrol_poli_rows", []):
            w.writerow([row["poli"], row["total"], row["balik"], row["tidak_balik"], row["persen_balik"]])
        nama = f"kepatuhan_kontrol_{ctx['dari']}_{ctx['sampai']}.csv"
    elif tab == "petugas":
        w.writerow(["NIK / User ID", "Nama Petugas", "Cetak SEP", "Edit SEP", "Hapus SEP", "Total Aksi", "% Edit+Hapus"])
        for row in ctx.get("petugas_rows", []):
            w.writerow([row["user"], row["nama"], row["cetak"], row["edit"], row["hapus"], row["total_aksi"], row["rasio_ubah_pct"]])
        nama = f"audit_petugas_sep_{ctx['dari']}_{ctx['sampai']}.csv"
    else:
        w.writerow(["Kode ICD-10", "Diagnosis Rujukan", "Faskes Tujuan", "Kategori", "Jumlah"])
        for row in ctx.get("aliran_rows", []):
            w.writerow([row["kode"], row["nama"], row["faskes"], row["kategori"], row["jumlah"]])
        nama = f"rujukan_keluar_bpjs_{ctx['dari']}_{ctx['sampai']}.csv"
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nama}"'},
    )
