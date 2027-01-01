import csv
import io
from datetime import date
from fastapi import APIRouter
from fastapi.responses import Response
from app.core.config import DATA
from app.core.etl import read_etl_errors
from app.core.parquet import cache_key, read_opsional
from . import pengadaan, kartu
from app.modules.farmasi.service import (
    analisa_abc_moving,
    analisa_farmasi,
    analisa_hpp,
    analisa_stagnant,
    filter_narkotika,
    ringkas_stok_depo,
    lihat_depo,
)

TITLE = 'Farmasi'
MODULE_META = {
    "kode": "PKPO",
    "ringkasan": "Periksa stok per depo, kedaluwarsa, selisih opname, pemakaian obat, dan kinerja pemasok.",
    "indikator": [
        "Darurat stok & stok per depo/bangsal",
        "Kedaluwarsa batch (FEFO)",
        "Indeks ketepatan kirim & lead time supplier",
        "Selisih stok opname (hilang/lebih Rp) & dead stock",
        "ABC / fast-slow moving & narkotika/psikotropika",
    ],
}
router = APIRouter()
router.include_router(pengadaan.router)
PENGADAAN = ("perencanaan", "draft_po")

TAB_VALID = ("ringkasan", "fefo", "supplier", "opname", "deadstock", "depo", "kartu", "abc", "narkotika", "hpp", "stagnant") + PENGADAAN
SUMBER_CSV = {
    "ringkasan": {"stok"}, "fefo": {"batch"}, "supplier": {"verifikasi_sp"},
    "opname": {"opname"}, "deadstock": {"stok", "gerak_terakhir"},
    "kartu": {"kartu_stok", "stok", "stok_depo"}, "depo": {"stok_depo"}, "narkotika": {"golongan_obat"}, "abc": set(),
    "hpp": {"hpp_pembelian", "hpp_stok_bulan"},
    "stagnant": {"stok_depo", "kartu_stok"},
}


def _ekspor_terganggu(tab, data):
    return any(e["table"] in SUMBER_CSV[tab] for e in data.get("etl_errors", ()))


_CACHE = {"key": None, "data": None}


def _muat_data():
    base = DATA / "farmasi"
    pakai_path = DATA / "integrasi" / "farmasi_pakai.parquet"
    names = ("stok", "batch", "verifikasi_sp", "opname", "gerak_terakhir", "stok_depo", "golongan_obat", "penerimaan",
             "kartu_stok", "hpp_pembelian", "hpp_stok_bulan")
    key = cache_key(base, names, extra_paths=(pakai_path, base / "etl_status.json"))
    if _CACHE["key"] == key and _CACHE["data"] is not None:
        return _CACHE["data"]

    stok_path = base / "stok.parquet"
    diperbarui = date.fromtimestamp(stok_path.stat().st_mtime) if stok_path.exists() else date.today()
    data = {
        "stok": read_opsional(stok_path),
        "batch_tersedia": (base / "batch.parquet").exists(),
        "penerimaan": read_opsional(base / "penerimaan.parquet") if (base / "penerimaan.parquet").exists() else None,
        "batch": read_opsional(base / "batch.parquet"),
        "verifikasi_sp": read_opsional(base / "verifikasi_sp.parquet"),
        "opname": read_opsional(base / "opname.parquet"),
        "gerak_terakhir": read_opsional(base / "gerak_terakhir.parquet"),
        "stok_depo": read_opsional(base / "stok_depo.parquet"),
        "golongan_obat": read_opsional(base / "golongan_obat.parquet"),
        "kartu_stok": read_opsional(base / "kartu_stok.parquet"),
        "hpp_pembelian": read_opsional(base / "hpp_pembelian.parquet"),
        "hpp_stok_bulan": read_opsional(base / "hpp_stok_bulan.parquet"),
        "hpp_tersedia": (base / "hpp_pembelian.parquet").exists() and (base / "hpp_stok_bulan.parquet").exists(),
        "kartu_tersedia": (base / "kartu_stok.parquet").exists(),
        "pakai_rows": read_opsional(pakai_path),
        "etl_errors": read_etl_errors(base),
        "diperbarui": diperbarui,
    }
    if not (base / "gerak_terakhir.parquet").exists() and not any(
        e["table"] == "gerak_terakhir" for e in data["etl_errors"]
    ):
        data["etl_errors"].append({"table": "gerak_terakhir", "error": "Data belum tersedia"})
    _CACHE["key"] = key
    _CACHE["data"] = data
    return data


def _batas_hari(ed_hari, dead_hari):
    ed_hari = max(7, min(365, int(ed_hari or 90)))
    dead_hari = max(30, min(365, int(dead_hari or 90)))
    return ed_hari, dead_hari


def _analisa(d, ed_hari, dead_hari):
    hasil = analisa_farmasi(
        d["stok"], d["batch"], d["verifikasi_sp"], d["opname"], d["gerak_terakhir"],
        batas_ed_hari=ed_hari, batas_dead_hari=dead_hari,
    )
    # Tanpa riwayat, seluruh stok positif bisa keliru dianggap tidak bergerak.
    if _ekspor_terganggu("deadstock", d):
        hasil["dead_stock"] = []
        hasil["kpi"].update(jml_dead=None, nilai_dead=None)
    return hasil


def _csv_safe(val):
    """F19: cegah CSV formula injection pada sel teks."""
    if isinstance(val, str) and val.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + val
    return val


CSV_KOLOM = {
    "kartu": {"kode_brng": "Kode", "nama_brng": "Nama obat", "kd_bangsal": "Kode depo",
              "depo": "Depo", "unit": "Satuan", "tanggal": "Tanggal", "jam": "Jam",
              "jenis": "Transaksi", "status": "Status", "awal": "Saldo awal", "masuk": "Masuk",
              "keluar": "Keluar", "akhir": "Saldo akhir", "batch": "Batch", "faktur": "Faktur",
              "catatan": "Catatan"},
    "ringkasan": {
        "kode_brng": "Kode", "nama_brng": "Nama Obat", "status_stok": "Status",
        "stok": "Stok", "stok_min": "Stok Minimal", "kekurangan": "Kekurangan",
        "nilai_kurang": "Estimasi Nilai Kurang (Rp)",
    },
    "fefo": {
        "kode_brng": "Kode", "nama_brng": "Nama Obat", "no_batch": "No Batch",
        "no_faktur": "No Faktur", "tgl_kadaluarsa": "Tgl ED", "status_ed": "Status ED",
        "sisa_hari": "Sisa Hari", "sisa": "Sisa Qty", "nilai": "Nilai (Rp)",
    },
    "supplier": {
        "kode_suplier": "Kode", "nama_suplier": "Supplier", "jml_sp": "Jml SP",
        "jml_item": "Jml Item", "tepat": "Tepat", "kurang": "Kurang", "lebih": "Lebih",
        "kosong": "Kosong", "ketepatan_pct": "Ketepatan (%)", "lead_rata": "Lead Time (hari)",
    },
    "opname": {
        "tanggal": "Tanggal", "kode_brng": "Kode", "nama_brng": "Nama Obat",
        "kd_bangsal": "Kode Depo", "selisih": "Selisih", "nomihilang": "Hilang (Rp)",
        "nomilebih": "Lebih (Rp)",
    },
    "deadstock": {
        "kode_brng": "Kode", "nama_brng": "Nama Obat", "stok": "Stok",
        "tgl_terakhir": "Gerak Terakhir", "hari_diam": "Hari Tanpa Pergerakan", "nilai": "Nilai (Rp)",
    },
    "depo": {
        "kd_bangsal": "Kode Depo", "nm_bangsal": "Depo", "jml_item": "Jumlah Item",
        "item_kosong": "Item Kosong", "nilai_stok": "Nilai Stok (Rp)",
    },
    "abc": {
        "kode_brng": "Kode", "nama_brng": "Nama Obat", "jml": "Jumlah Pemakaian",
        "nilai": "Nilai (Rp)", "porsi_pct": "Porsi (%)", "kumulatif_pct": "Kumulatif (%)",
        "kelas_abc": "Kelas ABC", "kecepatan": "Kecepatan",
    },
    "narkotika": {
        "kode_brng": "Kode", "nama_brng": "Nama Obat", "golongan": "Golongan",
        "stok": "Stok", "stok_min": "Stok Minimal", "nilai": "Nilai (Rp)", "status_stok": "Status",
    },
    "hpp": {
        "kode_brng": "Kode", "nama_brng": "Nama Obat",
        "stok_awal_qty": "Qty Awal", "stok_awal_rp": "Persediaan Awal (Rp)",
        "qty_beli": "Qty Beli", "nilai_beli_rp": "Pembelian (Rp)",
        "stok_akhir_qty": "Qty Akhir", "stok_akhir_rp": "Persediaan Akhir (Rp)",
        "hpp_rp": "HPP (Rp)", "porsi_pct": "Kontribusi (%)",
    },
    "stagnant": {
        "kode_brng": "Kode", "nama_brng": "Nama Obat",
        "sisa_stok": "Sisa Stok", "keluar_90": "Keluar 90 Hari",
        "rasio": "Rasio Stok/Keluar", "h_beli_rp": "Harga Beli (Rp)",
        "nilai_mandek_rp": "Modal Mandek (Rp)", "sebaran_teks": "Sebaran Depo",
    },
}


def _baris_csv(tab, d, ed_hari, dead_hari):
    if tab == "depo":
        return ringkas_stok_depo(d["stok_depo"])
    if tab == "abc":
        return analisa_abc_moving(d["pakai_rows"])
    if tab == "narkotika":
        return filter_narkotika(d["golongan_obat"])
    hasil = _analisa(d, ed_hari, dead_hari)
    sumber = {
        "ringkasan": "darurat", "fefo": "fefo", "supplier": "supplier_rows",
        "opname": "opname_list", "deadstock": "dead_stock",
    }
    return hasil[sumber[tab]]


@router.get("/export/csv")
def export_csv(tab: str = "ringkasan", ed_hari: int = 90, dead_hari: int = 90,
               obat: str = "", depo: str = "", dari: str = "", sampai: str = "",
               periode: str = "", sumber_keluar: str = "gabungan", cari: str = ""):
    if tab not in CSV_KOLOM:
        return Response("Tab tidak dikenal", media_type="text/plain", status_code=400)
    if not (DATA / "farmasi" / "stok.parquet").exists():
        return Response("Data belum tersedia", media_type="text/plain", status_code=404)
    ed_hari, dead_hari = _batas_hari(ed_hari, dead_hari)
    data = _muat_data()
    if _ekspor_terganggu(tab, data):
        return Response("Pembaruan data gagal. Coba lagi setelah data diperbarui.",
                        media_type="text/plain", status_code=503)
    kolom = CSV_KOLOM[tab]
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow(kolom.values())
    if tab == "kartu":
        card = kartu.baca(DATA / "farmasi" / "kartu_stok.parquet", data, obat, depo, dari, sampai)
        if card["error"] or not card["rows"]:
            return Response(card["error"] or "Tidak ada transaksi", status_code=422, media_type="text/plain")
        rows = (dict(r, kode_brng=card["obat"], nama_brng=card["nama"][card["obat"]],
                     kd_bangsal=card["depo"], depo=card["lokasi"][card["depo"]], unit=card["unit"])
                for r in card["rows"])
    elif tab == "hpp":
        if not data["hpp_tersedia"]:
            return Response("Data HPP belum tersedia. Jalankan ETL farmasi terlebih dahulu.", status_code=422, media_type="text/plain")
        rows = analisa_hpp(data["hpp_stok_bulan"], data["hpp_pembelian"], periode=periode, cari=cari)["rows"]
    elif tab == "stagnant":
        if not data["kartu_tersedia"]:
            return Response("Data riwayat kartu stok belum tersedia. Jalankan ETL farmasi terlebih dahulu.", status_code=422, media_type="text/plain")
        rows = analisa_stagnant(data["stok_depo"], data["kartu_stok"], sumber_keluar=sumber_keluar, depo=depo, cari=cari)["rows"]
    else:
        rows = _baris_csv(tab, data, ed_hari, dead_hari)
    for row in rows:
        w.writerow(_csv_safe(row[k]) for k in kolom)
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="logistik_farmasi_{tab}.csv"'},
    )
