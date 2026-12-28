import csv
import io
import logging
from fastapi.encoders import jsonable_encoder
from datetime import date
from fastapi import APIRouter, Request
from fastapi.responses import Response
from app.core.config import DATA
from app.core.etl import read_etl_errors
from app.core.parquet import cache_key, read_opsional
from app.core.web import templates
from . import pengadaan, kartu
from .defecta import daftar
from .visual import ikhtisar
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


@router.get("/")
def page(
    request: Request,
    tab: str = "ringkasan",
    ed_hari: int = 90,
    dead_hari: int = 90,
    halaman: int = 1,
    mode: str = "ikhtisar",
    depo: str = "",
    kanal: str = "jual",
    letak: str = "",
    cari: str = "",
    obat: str = "",
    dari: str = "",
    sampai: str = "",
    periode: str = "",
    sumber_keluar: str = "gabungan",
):
    if tab not in TAB_VALID:
        tab = "ringkasan"
    ed_hari, dead_hari = _batas_hari(ed_hari, dead_hari)
    stok_path = DATA / "farmasi" / "stok.parquet"
    ctx = dict(tab=tab, ed_hari=ed_hari, dead_hari=dead_hari, siap=stok_path.exists(),
               pengadaan=tab in PENGADAAN)
    if tab in PENGADAAN:
        folder = DATA / "farmasi" / "perencanaan"
        groups, legacy = pengadaan.history()
        plan = None
        if tab == "perencanaan":
            try:
                plan = jsonable_encoder(daftar(folder, depo, kanal, user=getattr(request.state, 'user', None)))
            except Exception:
                logging.exception("Snapshot Defecta tidak dapat dibuka")
                plan = {"warnings": ["Sumber atau pilihan depo tidak valid. Periksa pembaruan farmasi."],
                        "rows": [], "scope": [], "locations": {}, "updated": ""}
        ctx.update(plan=plan, groups=groups, legacy=legacy)
    if stok_path.exists():
        d = _muat_data()
        hasil = _analisa(d, ed_hari, dead_hari)
        ctx.update(
            **hasil,
            depo_rows=ringkas_stok_depo(d["stok_depo"]),
            abc_rows=analisa_abc_moving(d["pakai_rows"]),
            narko_rows=filter_narkotika(d["golongan_obat"]),
            etl_errors=d["etl_errors"],
            diperbarui=d["diperbarui"],
        )
        if tab == "kartu":
            ctx["kartu"] = kartu.baca(stok_path.with_name("kartu_stok.parquet"), d, obat, depo, dari, sampai)
        if tab == "depo":
            ctx.update(inventori=lihat_depo(d, depo, letak, cari), depo=depo, letak=letak, cari=cari)
        if tab == "hpp":
            ctx["hpp"] = analisa_hpp(d["hpp_stok_bulan"], d["hpp_pembelian"], periode=periode, cari=cari)
            ctx["hpp_tersedia"] = d["hpp_tersedia"]
            ctx["cari"] = cari
            ctx["periode"] = ctx["hpp"]["periode"]
        if tab == "stagnant":
            ctx["stagnant"] = analisa_stagnant(
                d["stok_depo"], d["kartu_stok"], sumber_keluar=sumber_keluar, depo=depo, cari=cari
            )
            ctx["kartu_tersedia"] = d["kartu_tersedia"]
            ctx["depo"] = depo
            ctx["cari"] = cari
            ctx["sumber_keluar"] = ctx["stagnant"]["sumber_keluar"]
        if tab == "ringkasan" and halaman <= 1 and mode != "tabel":
            ctx["visual"] = ikhtisar(d["stok"], d["pakai_rows"])
        ctx["ekspor_terganggu"] = tab in PENGADAAN or _ekspor_terganggu(tab, d)
    else:
        ctx.update(
            kpi={"jml_darurat": 0, "jml_kosong": 0, "jml_anomali": 0, "jml_fefo": 0, "jml_lewat_ed": 0, "jml_ed_hari_ini": 0, "nilai_ed_kritis": 0, "ketepatan_rs": None, "total_hilang": 0, "total_lebih": 0, "jml_dead": 0, "nilai_dead": 0, "nilai_aset": 0},
            darurat=[], fefo=[], supplier_rows=[], opname_list=[], dead_stock=[],
            depo_rows=[], abc_rows=[], narko_rows=[], etl_errors=[], diperbarui=date.today(),
            ekspor_terganggu=False,
        )
    if ctx["siap"] and tab not in PENGADAAN:
        sumber = {
            "ringkasan": "darurat", "fefo": "fefo", "supplier": "supplier_rows",
            "opname": "opname_list", "deadstock": "dead_stock", "depo": "depo_rows",
            "abc": "abc_rows", "narkotika": "narko_rows",
        }
        if tab == "kartu":
            rows = ctx["kartu"]["rows"]
        elif tab == "depo":
            rows = ctx["inventori"]["obat"]
        elif tab == "hpp":
            rows = ctx["hpp"]["rows"]
        elif tab == "stagnant":
            rows = ctx["stagnant"]["rows"]
        else:
            rows = ctx[sumber[tab]]
        ukuran = 50 if tab in ("hpp", "stagnant") else 25
        jumlah = max(1, (len(rows) + ukuran - 1) // ukuran)
        halaman = max(1, min(halaman, jumlah))
        awal = (halaman - 1) * ukuran
        ctx.update(baris=rows[awal:awal + ukuran], total=len(rows), awal=awal,
                   halaman=halaman, jumlah_halaman=jumlah)
    return templates.TemplateResponse(request, "modules/farmasi/page.html", ctx)


@router.get("/export/laporan")
def export_laporan(request: Request, ed_hari: int = 90, dead_hari: int = 90):
    ed_hari, dead_hari = _batas_hari(ed_hari, dead_hari)
    stok_path = DATA / "farmasi" / "stok.parquet"
    ctx = {"ed_hari": ed_hari, "dead_hari": dead_hari, "siap": stok_path.exists(), "dicetak": date.today()}
    if ctx["siap"]:
        d = _muat_data()
        hasil = _analisa(d, ed_hari, dead_hari)
        ctx.update(
            **hasil,
            depo_rows=ringkas_stok_depo(d["stok_depo"]),
            abc_rows=analisa_abc_moving(d["pakai_rows"]),
            narko_rows=filter_narkotika(d["golongan_obat"]),
            etl_errors=d["etl_errors"],
            diperbarui=d["diperbarui"],
        )
    return templates.TemplateResponse(request, "modules/farmasi/laporan.html", ctx)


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
