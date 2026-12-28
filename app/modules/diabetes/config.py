"""Konfigurasi kata kunci & ambang batas untuk modul Surveilans Diabetes Rawat Inap.

DRAF AWAL — silakan diskusikan dan sesuaikan bersama dokter/perawat/farmasi/lab RS.
Semua nilai default dapat diubah langsung di file ini atau di-override lewat variabel .env.
"""
import os


def _csv_env(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "ya", "yes", "on")


# --- 1. Rentang data & privasi ---
ETL_DIABETES_DAYS = _int_env("DIABETES_ETL_DAYS", 120)  # disarankan >= 90-180 hari untuk readmisi 28 hari
HBA1C_LOOKBACK_DAYS = _int_env("DIABETES_HBA1C_LOOKBACK_DAYS", 180)  # cari HbA-1c Ralan/Ranap per No. RM
READMISSION_DAYS = _int_env("DIABETES_READMISSION_DAYS", 28)
MASK_NAMA_PASIEN = _bool_env("DIABETES_MASK_NAMA", False)  # True untuk samarkan nama di layar

# --- 2. Kode Diagnosis ICD-10 (prefix match, huruf besar) ---
ICD10_DIABETES = _csv_env("DIABETES_ICD10", ("E10", "E11", "E12", "E13", "E14"))
ICD10_KEHAMILAN = _csv_env("DIABETES_ICD10_PREG", ("O24",))

# --- 3. Kata kunci nama pemeriksaan laboratorium (template_laboratorium.Pemeriksaan) ---
# Dicocokkan secara tidak peka huruf besar/kecil (substring).
LAB_HBA1C_KEYWORDS = _csv_env("DIABETES_LAB_HBA1C", ("hba-1c", "hba1c", "hb a1c", "a1c", "gliko"))
LAB_GULA_KEYWORDS = _csv_env(
    "DIABETES_LAB_GULA",
    ("gda", "bsn", "1 jpp", "2 jpp", "gula darah", "glukosa", "gds", "gdp", "gd2pp", "g2pp", "blood sugar"),
)
LAB_KREATININ_KEYWORDS = _csv_env(
    "DIABETES_LAB_KREATININ",
    ("kreatinin", "creatinin", "creatinine"),
)
LAB_EGFR_KEYWORDS = _csv_env("DIABETES_LAB_EGFR", ("egfr", "e gfr", "e-gfr"))
# Pengecualian agar glukosa cairan pleura / rasio ACR urin tidak tercampur dengan lab darah
LAB_EXCLUDE_GULA_PANEL = ("pleura", "ascites", "sendi", "cairan")
LAB_EXCLUDE_KREATININ = ("acr", "ratio")

# --- 4. Kata kunci nama obat di master databarang (nama_brng) ---
# Sesuaikan dengan nama dagang/generik yang dipakai RS.
OBAT_INSULIN_KEYWORDS = _csv_env(
    "DIABETES_OBAT_INSULIN",
    (
        "insulin",
        "novorapid",
        "novomix",
        "lantus",
        "levemir",
        "humalog",
        "humulin",
        "apidra",
        "sansulin",
        "ryzodeg",
        "tresiba",
        "glargine",
        "gralgin",
        "glulisin",
        "aspart",
        "lispro",
    ),
)
OBAT_METFORMIN_KEYWORDS = _csv_env("DIABETES_OBAT_METFORMIN", ("metformin", "glucophage"))
OBAT_OAD_LAIN_KEYWORDS = _csv_env(
    "DIABETES_OBAT_OAD",
    (
        "glimepirid",
        "glibenclamid",
        "gliclazid",
        "glipizid",
        "diamicron",
        "fonylin",
        "glidia",
        "glucodex",
        "pioglitazon",
        "sitagliptin",
        "vildagliptin",
        "linagliptin",
        "empagliflozin",
        "dapagliflozin",
        "acarbose",
        "diarvit",
        "repaglinid",
    ),
)
OBAT_STEROID_KEYWORDS = _csv_env(
    "DIABETES_OBAT_STEROID",
    (
        "dexamethason",
        "deksametason",
        "methylprednisolon",
        "metilprednisolon",
        "prednison",
        "prednisolon",
        "hydrocortison",
        "hidrokortison",
        "betamethason",
        "triamcinolon",
    ),
)
# Pengecualian agar alkes (spuit/pen insulin) & obat luar/tetes mata steroid tidak ikut terdeteksi
OBAT_EXCLUDE_KDJNS = _csv_env("DIABETES_OBAT_EXCLUDE_KDJNS", ("JB03", "J008"))
OBAT_EXCLUDE_NAMA = ("spuit", "syringe", "needle", "jarum", "sansulin pen", "tetes mata", "salep mata", "minidose")

# --- 5. Ambang batas klinis (DRAF — wajib dikonfirmasi tim medis RS) ---
GULA_HIPO_MGDL = _float_env("DIABETES_GULA_HIPO", 70.0)       # < 70 mg/dL -> curiga hipoglikemia
GULA_HIPER_MGDL = _float_env("DIABETES_GULA_HIPER", 250.0)    # >= 250 mg/dL -> curiga hiperglikemia
HBA1C_TERKONTROL = _float_env("DIABETES_HBA1C_TARGET", 7.0)   # < 7.0% -> terkontrol
HBA1C_DIAGNOSIS = _float_env("DIABETES_HBA1C_DX", 6.5)        # >= 6.5% -> kandidat diabetes
KREATININ_PERINGATAN = _float_env("DIABETES_KREATININ_WARN", 1.5)  # >= 1.5 mg/dL + metformin -> tinjau


def ringkasan_konfigurasi() -> dict:
    """Kembalikan konfigurasi aktif untuk ditampilkan di tab Panduan Diskusi Medis."""
    return {
        "etl_days": ETL_DIABETES_DAYS,
        "readmission_days": READMISSION_DAYS,
        "mask_nama": MASK_NAMA_PASIEN,
        "icd10_diabetes": ICD10_DIABETES,
        "icd10_kehamilan": ICD10_KEHAMILAN,
        "lab_hba1c": LAB_HBA1C_KEYWORDS,
        "lab_gula": LAB_GULA_KEYWORDS,
        "lab_kreatinin": LAB_KREATININ_KEYWORDS,
        "lab_egfr": LAB_EGFR_KEYWORDS,
        "obat_insulin": OBAT_INSULIN_KEYWORDS,
        "obat_metformin": OBAT_METFORMIN_KEYWORDS,
        "obat_oad_lain": OBAT_OAD_LAIN_KEYWORDS,
        "obat_steroid": OBAT_STEROID_KEYWORDS,
        "gula_hipo": GULA_HIPO_MGDL,
        "gula_hiper": GULA_HIPER_MGDL,
        "hba1c_target": HBA1C_TERKONTROL,
        "hba1c_dx": HBA1C_DIAGNOSIS,
        "kreatinin_warn": KREATININ_PERINGATAN,
    }
