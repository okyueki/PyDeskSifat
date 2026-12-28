import csv
import io
from datetime import date, timedelta
from fastapi import APIRouter, Request
from fastapi.responses import Response
from app.core.config import DATA
from app.core.etl import read_etl_errors
from app.core.parquet import cache_key, read_opsional
from app.core.web import templates
from app.modules.diabetes import config as cfg
from app.modules.diabetes.ml import analisa_ml_diabetes
from app.modules.diabetes.service import analisa_diabetes

TITLE = "Surveilans diabetes"
MODULE_META = {
    "kode": "DIABETES",
    "ringkasan": "Draf pemantauan pasien diabetes rawat inap: triase harian, flag risiko klinis, AvLOS, dan readmisi 28 hari.",
    "indikator": [
        "Daftar pasien diabetes ranap aktif per bangsal",
        "Flag hipoglikemia, hiperglikemia, dan belum HbA1c",
        "Peringatan metformin + kreatinin tinggi & terapi steroid",
        "AvLOS dan readmisi tak terencana 28 hari",
        "Konfigurasi kata kunci untuk diskusi tim medis",
    ],
}
router = APIRouter()

TAB_VALID = ("triage", "analitik", "ml", "config")
FLAG_LABEL = {
    "hipoglikemia": "Hipoglikemia",
    "hiperglikemia": "Hiperglikemia",
    "belum_hba1c": "Belum HbA1c",
    "metformin_ginjal": "Metformin + Cr",
    "steroid": "Steroid",
    "kehamilan": "Kehamilan (O24)",
}
_CACHE = {"key": None, "data": None}
_ML_CACHE = {"key": None, "result": None}


def _muat_data():
    base = DATA / "diabetes"
    names = ("ranap", "diagnosa", "lab", "obat", "hba1c", "billing")
    key = cache_key(base, names)
    if _CACHE["key"] == key and _CACHE["data"] is not None:
        return _CACHE["data"]

    ranap_path = base / "ranap.parquet"
    diperbarui = date.fromtimestamp(ranap_path.stat().st_mtime) if ranap_path.exists() else date.today()
    data = {
        "ranap": read_opsional(ranap_path),
        "diagnosa": read_opsional(base / "diagnosa.parquet"),
        "lab": read_opsional(base / "lab.parquet"),
        "obat": read_opsional(base / "obat.parquet"),
        "hba1c": read_opsional(base / "hba1c.parquet"),
        "billing": read_opsional(base / "billing.parquet"),
        "etl_errors": read_etl_errors(base),
        "diperbarui": diperbarui,
    }
    _CACHE["key"] = key
    _CACHE["data"] = data
    return data


def _bangun_konteks(
    dari: date | None = None,
    sampai: date | None = None,
    tab: str = "triage",
    bangsal: str = "",
    flag: str = "",
    status: str = "semua",
):
    sampai = sampai or date.today()
    dari = dari or (sampai - timedelta(days=90))
    if tab not in TAB_VALID:
        tab = "triage"
    if status not in ("aktif", "pulang", "semua"):
        status = "semua"
    siap = (DATA / "diabetes" / "ranap.parquet").exists()
    ctx = {
        "dari": dari,
        "sampai": sampai,
        "tab": tab,
        "bangsal": bangsal,
        "flag": flag,
        "status": status,
        "flag_label": FLAG_LABEL,
        "siap": siap,
        "cfg": cfg.ringkasan_konfigurasi(),
    }
    if not siap:
        return ctx

    d = _muat_data()
    hasil = analisa_diabetes(
        ranap_rows=d["ranap"],
        diagnosa_rows=d["diagnosa"],
        lab_rows=d["lab"],
        obat_rows=d["obat"],
        dari=dari,
        sampai=sampai,
        bangsal_filter=bangsal,
        flag_filter=flag,
        status_filter=status,
        hba1c_rows=d["hba1c"],
        billing_rows=d["billing"],
    )
    ctx.update(**hasil, etl_errors=d["etl_errors"], diperbarui=d["diperbarui"])
    if tab == "ml":
        ml_key = (
            cache_key(DATA / "diabetes", ("ranap", "diagnosa", "lab", "obat", "hba1c")),
            dari,
            sampai,
        )
        if _ML_CACHE["key"] != ml_key or _ML_CACHE["result"] is None:
            _ML_CACHE["result"] = analisa_ml_diabetes(hasil["semua_rows"])
            _ML_CACHE["key"] = ml_key
        ctx["ml"] = _ML_CACHE["result"]
    return ctx


@router.get("/")
def page(
    request: Request,
    dari: date | None = None,
    sampai: date | None = None,
    tab: str = "triage",
    bangsal: str = "",
    flag: str = "",
    status: str = "semua",
):
    ctx = _bangun_konteks(dari, sampai, tab, bangsal, flag, status)
    return templates.TemplateResponse(request, "modules/diabetes/page.html", ctx)


@router.get("/export/csv")
def export_csv(
    dari: date | None = None,
    sampai: date | None = None,
    bangsal: str = "",
    flag: str = "",
    status: str = "semua",
):
    ctx = _bangun_konteks(dari, sampai, "triage", bangsal, flag, status)
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow([
        "No Rawat", "No RM", "Pasien", "JK", "Umur", "Status", "Bangsal", "DPJP",
        "Tgl Masuk", "Tgl Keluar", "Lama (Hari)", "Total Billing", "Biaya/Hari",
        "Sumber Identifikasi", "ICD-10", "HbA1c (%)", "Gula Darah", "Kreatinin",
        "Obat Terkait", "Flag Risiko",
    ])
    for p in ctx.get("aktif_rows", []):
        w.writerow([
            p["no_rawat"],
            p["no_rkm_medis"],
            p["nm_tampil"],
            p["jk"],
            f"{p['umur']} {p['stts_umur']}",
            "Belum pulang" if p["aktif"] else "Sudah pulang",
            p["nm_bangsal"],
            p["nm_dokter"],
            p["tgl_masuk"] or "",
            p["tgl_keluar"] or "",
            p["lama"],
            p["billing"],
            p["biaya_per_hari"],
            p["sumber_dm"],
            p["icd_dm"],
            "" if p["hba1c"] is None else p["hba1c"],
            "" if p["gula"] is None else p["gula"],
            "" if p["kreatinin"] is None else p["kreatinin"],
            p["obat_ringkas"],
            ", ".join(FLAG_LABEL.get(f, f) for f in p["flags"]),
        ])
    nama = f"surveilans_diabetes_{ctx['status']}_{date.today().isoformat()}.csv"
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nama}"'},
    )
