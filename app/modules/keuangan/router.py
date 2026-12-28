import csv
import io
from datetime import date, timedelta
from fastapi import APIRouter, Request
from fastapi.responses import Response
from app.core.config import DATA
from app.core.etl import read_etl_errors
from app.core.parquet import cache_key, read_opsional
from app.core.web import templates
from app.modules.integrasi.router import muat_analisa_integrasi
from app.modules.keuangan.service import ringkas_anggaran, ringkas_jurnal, ringkas_rvp

TITLE = 'Keuangan'
MODULE_META = {
    "kode": "KEUANGAN",
    "data_dir": "keuangan",
    "ringkasan": "Telusuri tagihan layanan, pembayaran, klaim BPJS, anggaran, dan jurnal kasir.",
    "indikator": [
        "Billing per poliklinik, unbilled & cara bayar",
        "15 diagnosa utama vs nilai transaksi",
        "RVP klaim BPJS (tarif RS vs INA-CBG vs dibayar)",
        "Pengajuan biaya vs realisasi pengeluaran harian",
        "Audit jurnal tidak seimbang & nota harian kasir",
    ],
}
router = APIRouter()
TAB_VALID = ("poli", "carabayar", "diagnosa", "rvp", "anggaran", "jurnal")
_KEU_CACHE = {"key": None, "data": None}


def _muat_keuangan():
    base = DATA / "keuangan"
    names = ("rvp", "pengajuan_biaya", "pengeluaran_harian", "jurnal_harian", "jurnal_selisih", "nota_harian")
    key = cache_key(base, names, extra_paths=(base / "etl_status.json",))
    if _KEU_CACHE["key"] == key and _KEU_CACHE["data"] is not None:
        return _KEU_CACHE["data"]

    data = {
        "ada": any((base / f"{n}.parquet").exists() for n in names),
        "rvp": read_opsional(base / "rvp.parquet"),
        "pengajuan_biaya": read_opsional(base / "pengajuan_biaya.parquet"),
        "pengeluaran_harian": read_opsional(base / "pengeluaran_harian.parquet"),
        "jurnal_harian": read_opsional(base / "jurnal_harian.parquet"),
        "jurnal_selisih": read_opsional(base / "jurnal_selisih.parquet"),
        "nota_harian": read_opsional(base / "nota_harian.parquet"),
        "etl_errors": read_etl_errors(base),
    }
    _KEU_CACHE["key"] = key
    _KEU_CACHE["data"] = data
    return data


def _bangun_konteks(dari: date | None, sampai: date | None, tab: str = "poli"):
    sampai = sampai or date.today()
    dari = dari or sampai - timedelta(days=30)
    if tab not in TAB_VALID:
        tab = "poli"
    ada_integrasi = (DATA / "integrasi" / "registrasi.parquet").exists()
    keu = _muat_keuangan()
    siap = ada_integrasi or keu["ada"]
    ctx = {
        "dari": dari,
        "sampai": sampai,
        "tab": tab,
        "siap": siap,
        "ada_keu": keu["ada"],
        "etl_errors": keu["etl_errors"],
        "dicetak": date.today(),
    }
    if not siap:
        return ctx

    kpi = {
        "total_billing": 0, "total_belum_billing": 0, "total_kunjungan": 0,
        "total_batal": 0, "batal_pct": 0.0, "obat_per_kunjungan": 0, "total_obat_nilai": 0,
    }
    poli_rows, pj_rows, diag_rows = [], [], []
    diperbarui = date.today()

    etl_errors = list(keu["etl_errors"])
    if ada_integrasi:
        hasil, d = muat_analisa_integrasi(dari, sampai)
        kpi = hasil["kpi"]
        poli_rows = hasil["poli_rows"]
        pj_rows = hasil["pj_rows"]
        diag_rows = hasil["diag_rows"]
        diperbarui = d["diperbarui"]
        etl_errors.extend(d["etl_errors"])

    rvp = ringkas_rvp(keu["rvp"], dari, sampai)
    anggaran = ringkas_anggaran(keu["pengajuan_biaya"], keu["pengeluaran_harian"], dari, sampai)
    jurnal = ringkas_jurnal(keu["jurnal_harian"], keu["jurnal_selisih"], keu["nota_harian"], dari, sampai)

    ctx.update(
        kpi=kpi,
        poli_rows=poli_rows,
        pj_rows=pj_rows,
        diag_rows=diag_rows,
        rvp=rvp,
        anggaran=anggaran,
        jurnal=jurnal,
        etl_errors=etl_errors,
        diperbarui=diperbarui,
    )
    return ctx


@router.get("/")
def page(request: Request, dari: date | None = None, sampai: date | None = None, tab: str = "poli"):
    ctx = _bangun_konteks(dari, sampai, tab)
    return templates.TemplateResponse(request, "modules/keuangan/page.html", ctx)


@router.get("/export/laporan")
def export_laporan(request: Request, dari: date | None = None, sampai: date | None = None):
    ctx = _bangun_konteks(dari, sampai, "poli")
    return templates.TemplateResponse(request, "modules/keuangan/laporan.html", ctx)


@router.get("/export/csv")
def export_csv(dari: date | None = None, sampai: date | None = None, tab: str = "poli"):
    ctx = _bangun_konteks(dari, sampai, tab)
    if not ctx["siap"]:
        return Response("Data belum tersedia", media_type="text/plain", status_code=404)
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    if tab == "rvp":
        w.writerow(["No Rawat", "Tanggal", "Tarif RS", "Tarif INA-CBG", "Dibayar", "Selisih (Dibayar - RS)", "% Bayar"])
        for r in ctx["rvp"]["rows"]:
            w.writerow([r["no_rawat"], r["tgl"], r["tarif_rs"], r["tarif_inacbg"], r["dibayar"], r["selisih"], r["persen_bayar"]])
    elif tab == "jurnal":
        w.writerow(["No Jurnal", "Tanggal", "Keterangan", "Debet", "Kredit", "Selisih"])
        for r in ctx["jurnal"]["selisih_rows"]:
            w.writerow([r["no_jurnal"], r["tgl"], r["keterangan"], r["debet"], r["kredit"], r["selisih"]])
    else:
        w.writerow(["Poliklinik", "Kunjungan", "Batal", "% Batal", "Belum Billing", "Total Billing", "Rata/Pasien"])
        for p in ctx["poli_rows"]:
            w.writerow([p["nm_poli"], p["kunjungan"], p["batal"], p["batal_pct"], p["belum_billing"], p["billing"], p["rata_biaya"]])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="keuangan_{tab}_{ctx["dari"]}_{ctx["sampai"]}.csv"'},
    )
