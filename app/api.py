from datetime import date, timedelta
from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from app.core.config import DATA
from app.core.parquet import cache_key, read_opsional

api_router = APIRouter(prefix="/api")
_FARMASI_ANALISA_CACHE: dict[str, object] = {"key": None, "data": None}


class LoginPayload(BaseModel):
    username: str = ""
    password: str = ""


class KeputusanCreatePayload(BaseModel):
    tanggal_rapat: str = ""
    dimensi: str = "Klinis × Keuangan"
    masalah: str
    data_rujukan: str = ""
    keputusan: str
    pic: str = ""
    target_tanggal: str = ""
    status: str = "Open"
    hasil_evaluasi: str = ""


class KeputusanStatusPayload(BaseModel):
    status: str
    hasil_evaluasi: str = ""
    target_tanggal: str = ""


class TindakLanjutCreatePayload(BaseModel):
    nik: str = ""
    nama: str = ""
    kategori: str = "tidak_tertib"
    temuan_awal: int = 0
    tindakan: str
    pic: str = ""
    tanggal_selesai: str = ""
    status: str = "Open"
    catatan: str = ""


class TindakLanjutStatusPayload(BaseModel):
    status: str
    tanggal_selesai: str = ""
    catatan: str = ""


@api_router.get("/me")
def api_me(request: Request):
    return {
        "user": getattr(request.state, "user", None),
        "modules": api_modules()["modules"],
    }


@api_router.post("/login")
def api_login(request: Request, payload: LoginPayload):
    from app.main import (
        _COOKIE_NAME,
        _COOKIE_SECURE,
        _SESSION_TTL,
        buat_token,
        catat_gagal_login,
        cek_terkunci,
        cek_user_khanza,
        reset_gagal_login,
    )

    user_clean = payload.username.strip()
    kunci = (request.client.host if request.client else "unknown", user_clean.lower())
    if cek_terkunci(kunci):
        return JSONResponse(
            {"detail": "Terlalu banyak percobaan gagal. Tunggu 1 menit lalu coba lagi."},
            status_code=429,
        )
    try:
        valid = cek_user_khanza(user_clean, payload.password)
    except Exception:
        return JSONResponse(
            {"detail": "Database Khanza sedang tidak terjangkau. Coba lagi sebentar."},
            status_code=503,
        )
    if not valid:
        catat_gagal_login(kunci)
        return JSONResponse(
            {"detail": "ID User atau password Khanza salah."},
            status_code=401,
        )
    reset_gagal_login(kunci)
    resp = JSONResponse({"user": user_clean})
    resp.set_cookie(
        _COOKIE_NAME,
        buat_token(user_clean),
        httponly=True,
        samesite="lax",
        secure=_COOKIE_SECURE,
        max_age=_SESSION_TTL,
    )
    return resp


@api_router.post("/logout")
def api_logout():
    from app.main import _COOKIE_NAME

    resp = JSONResponse({"ok": True})
    resp.delete_cookie(_COOKIE_NAME)
    return resp


@api_router.get("/modules")
def api_modules():
    from app.main import menu

    hasil = []
    for m in menu:
        folder = DATA / m["data_dir"]
        siap = folder.exists() and any(folder.glob("*.parquet"))
        hasil.append({
            **m,
            "siap": siap,
            "react_path": f"/{m['name']}",
        })
    return {"modules": hasil}


# --- 1. Diabetes ---
@api_router.get("/diabetes")
def api_diabetes(
    dari: date | None = None,
    sampai: date | None = None,
    tab: str = "triage",
    bangsal: str = "",
    flag: str = "",
    status: str = "semua",
):
    from app.modules.diabetes.router import FLAG_LABEL, _bangun_konteks

    ctx = _bangun_konteks(dari, sampai, tab, bangsal, flag, status)
    ctx.pop("semua_rows", None)
    ctx["flag_label"] = FLAG_LABEL
    return jsonable_encoder(ctx)


# --- 2. Integrasi (Lintas Unit) ---
@api_router.get("/integrasi")
def api_integrasi(
    dari: date | None = None,
    sampai: date | None = None,
    tab: str = "ringkasan",
):
    from app.modules.integrasi.router import _bangun_konteks

    return jsonable_encoder(_bangun_konteks(dari, sampai, tab))


@api_router.post("/integrasi/keputusan")
def api_integrasi_keputusan_create(payload: KeputusanCreatePayload):
    from app.modules.integrasi.keputusan import tambah_keputusan
    from app.modules.integrasi.router import _db_keputusan

    if payload.masalah.strip() and payload.keputusan.strip():
        tambah_keputusan(
            _db_keputusan(),
            tanggal_rapat=payload.tanggal_rapat,
            dimensi=payload.dimensi,
            masalah=payload.masalah,
            data_rujukan=payload.data_rujukan,
            keputusan=payload.keputusan,
            pic=payload.pic,
            target_tanggal=payload.target_tanggal,
            status=payload.status,
            hasil_evaluasi=payload.hasil_evaluasi,
        )
    return {"ok": True}


@api_router.post("/integrasi/keputusan/{item_id}/status")
def api_integrasi_keputusan_status(item_id: int, payload: KeputusanStatusPayload):
    from app.modules.integrasi.keputusan import ubah_keputusan
    from app.modules.integrasi.router import _db_keputusan

    ubah_keputusan(_db_keputusan(), item_id, payload.status, payload.hasil_evaluasi, payload.target_tanggal)
    return {"ok": True}


@api_router.delete("/integrasi/keputusan/{item_id}")
def api_integrasi_keputusan_delete(item_id: int):
    from app.modules.integrasi.keputusan import hapus_keputusan
    from app.modules.integrasi.router import _db_keputusan

    hapus_keputusan(_db_keputusan(), item_id)
    return {"ok": True}


# --- 3. Keuangan ---
@api_router.get("/keuangan")
def api_keuangan(
    dari: date | None = None,
    sampai: date | None = None,
    tab: str = "poli",
):
    from app.modules.keuangan.router import _bangun_konteks

    return jsonable_encoder(_bangun_konteks(dari, sampai, tab))


# --- 4. SDM & Kapasitas ---
@api_router.get("/sdm")
def api_sdm(
    dari: date | None = None,
    sampai: date | None = None,
    tab: str = "dokter",
):
    from app.modules.integrasi.router import muat_analisa_integrasi
    from app.modules.pemantauan.router import _muat_data_simrs as _muat_pemantauan
    from app.modules.pemantauan.service import (
        STATUS_DATA_BELUM_LENGKAP,
        STATUS_DOKTER_KHUSUS,
        STATUS_TIDAK_TERTIB,
        analisa_petugas,
    )
    from app.modules.sdm.router import TAB_VALID
    from app.modules.sdm.service import rekap_kepatuhan_unit

    sampai = sampai or date.today()
    dari = dari or sampai - timedelta(days=30)
    if tab not in TAB_VALID:
        tab = "dokter"

    ada_pemantauan = (DATA / "pemantauan" / "shift.parquet").exists()
    ada_integrasi = (DATA / "integrasi" / "registrasi.parquet").exists()
    siap = ada_pemantauan or ada_integrasi
    ctx = {
        "dari": dari,
        "sampai": sampai,
        "tab": tab,
        "siap": siap,
        "ada_integrasi": ada_integrasi,
        "ada_pemantauan": ada_pemantauan,
    }

    dokter_rows, bangsal_rows, pegawai_rekap, dokter_khusus, unit_rows = [], [], [], [], []
    bor_rs, total_tt = 0.0, 0
    jml_peg_tidak_tertib, jml_dr_khusus, jml_jadwal_kosong = 0, 0, 0
    diperbarui = None

    if ada_integrasi:
        hasil_int, di = muat_analisa_integrasi(dari, sampai)
        dokter_rows = hasil_int["dokter_rows"]
        bangsal_rows = hasil_int["bangsal_rows"]
        bor_rs = hasil_int["kpi"]["bor_rs"]
        total_tt = hasil_int["kpi"]["total_tt"]
        diperbarui = di["diperbarui"]

    if ada_pemantauan:
        dp = _muat_pemantauan()
        periode = [b for b in dp["semua_riwayat"] if dari <= b["waktu"].date() <= sampai]
        pegawai_rekap = analisa_petugas(periode, STATUS_TIDAK_TERTIB)
        dokter_khusus = analisa_petugas(periode, STATUS_DOKTER_KHUSUS)
        unit_map = {
            r["nik"]: {"unit": r["unit"], "jabatan": r["jabatan"]}
            for r in read_opsional(DATA / "pemantauan" / "pegawai_unit.parquet")
            if r.get("nik")
        }
        unit_rows = rekap_kepatuhan_unit(periode, unit_map)
        jml_peg_tidak_tertib = sum(1 for b in periode if b["status"] in STATUS_TIDAK_TERTIB)
        jml_dr_khusus = sum(1 for b in periode if b["status"] in STATUS_DOKTER_KHUSUS)
        jml_jadwal_kosong = sum(1 for b in periode if b["status"] in STATUS_DATA_BELUM_LENGKAP)
        diperbarui = diperbarui or dp["diperbarui"]

    ctx.update(
        dokter_rows=dokter_rows,
        bangsal_rows=bangsal_rows,
        pegawai_rekap=pegawai_rekap,
        dokter_khusus=dokter_khusus,
        unit_rows=unit_rows,
        bor_rs=bor_rs,
        total_tt=total_tt,
        jml_peg_tidak_tertib=jml_peg_tidak_tertib,
        jml_dr_khusus=jml_dr_khusus,
        jml_jadwal_kosong=jml_jadwal_kosong,
        diperbarui=diperbarui,
    )
    return jsonable_encoder(ctx)


# --- 5. Rujukan & SEP ---
@api_router.get("/rujukan")
def api_rujukan(
    dari: date | None = None,
    sampai: date | None = None,
    tab: str = "keluar",
    kat: str = "",
):
    from app.modules.rujukan.router import _bangun_konteks

    return jsonable_encoder(_bangun_konteks(dari, sampai, tab, kat))


# --- 6. Pemantauan (Audit Pengguna) ---
@api_router.get("/pemantauan")
def api_pemantauan(
    dari: date | None = None,
    sampai: date | None = None,
    kategori: str = "tidak_tertib",
    cari: str = "",
    petugas: str = "",
    tab: str = "ringkasan",
    hal: int = 1,
):
    from app.modules.pemantauan.router import KATEGORI_LABEL, _bangun_konteks

    ctx = _bangun_konteks(dari, sampai, kategori, cari, petugas, tab, hal)
    ctx["kategori_opsi"] = KATEGORI_LABEL
    return jsonable_encoder(ctx)


@api_router.post("/pemantauan/tindak-lanjut")
def api_pemantauan_tl_create(payload: TindakLanjutCreatePayload):
    from app.modules.pemantauan.audit import tambah_tindak_lanjut
    from app.modules.pemantauan.router import _db_tindak_lanjut

    if payload.tindakan.strip():
        tambah_tindak_lanjut(
            _db_tindak_lanjut(),
            nik=payload.nik,
            nama=payload.nama,
            kategori=payload.kategori,
            temuan_awal=payload.temuan_awal,
            tindakan=payload.tindakan,
            pic=payload.pic,
            tanggal_selesai=payload.tanggal_selesai,
            status=payload.status,
            catatan=payload.catatan,
        )
    return {"ok": True}


@api_router.post("/pemantauan/tindak-lanjut/{item_id}/status")
def api_pemantauan_tl_status(item_id: int, payload: TindakLanjutStatusPayload):
    from app.modules.pemantauan.audit import ubah_tindak_lanjut
    from app.modules.pemantauan.router import _db_tindak_lanjut

    ubah_tindak_lanjut(_db_tindak_lanjut(), item_id, payload.status, payload.tanggal_selesai, payload.catatan)
    return {"ok": True}


@api_router.delete("/pemantauan/tindak-lanjut/{item_id}")
def api_pemantauan_tl_delete(item_id: int):
    from app.modules.pemantauan.audit import hapus_tindak_lanjut
    from app.modules.pemantauan.router import _db_tindak_lanjut

    hapus_tindak_lanjut(_db_tindak_lanjut(), item_id)
    return {"ok": True}


# --- 7. Farmasi ---
@api_router.get("/farmasi")
def api_farmasi(
    request: Request,
    tab: str = "ringkasan",
    ed_hari: int = 90,
    dead_hari: int = 90,
    halaman: int = 1,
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
    from app.modules.farmasi import kartu, pengadaan
    from app.modules.farmasi.defecta import daftar
    from app.modules.farmasi.router import PENGADAAN, TAB_VALID, _analisa, _batas_hari, _ekspor_terganggu, _muat_data
    from app.modules.farmasi.service import (
        analisa_abc_moving,
        analisa_hpp,
        analisa_stagnant,
        filter_narkotika,
        lihat_depo,
        ringkas_stok_depo,
    )

    if tab not in TAB_VALID:
        tab = "ringkasan"
    ed_hari, dead_hari = _batas_hari(ed_hari, dead_hari)
    stok_path = DATA / "farmasi" / "stok.parquet"
    ctx = {
        "tab": tab,
        "ed_hari": ed_hari,
        "dead_hari": dead_hari,
        "siap": stok_path.exists(),
        "pengadaan": tab in PENGADAAN,
    }
    if tab in PENGADAAN:
        folder = DATA / "farmasi" / "perencanaan"
        groups, legacy = pengadaan.history()
        plan = None
        if tab == "perencanaan":
            try:
                plan = jsonable_encoder(daftar(folder, depo, kanal, user=getattr(request.state, "user", None)))
            except Exception:
                plan = {
                    "warnings": ["Sumber atau pilihan depo tidak valid. Periksa pembaruan farmasi."],
                    "rows": [],
                    "scope": [],
                    "locations": {},
                    "updated": "",
                }
        ctx.update(plan=plan, groups=groups, legacy=legacy)

    if stok_path.exists():
        d = _muat_data()
        base_key = (
            cache_key(
                DATA / "farmasi",
                ("stok", "batch", "verifikasi_sp", "opname", "gerak_terakhir", "stok_depo", "golongan_obat"),
                extra_paths=(DATA / "integrasi" / "farmasi_pakai.parquet", DATA / "farmasi" / "etl_status.json"),
            ),
            ed_hari,
            dead_hari,
        )
        if _FARMASI_ANALISA_CACHE["key"] != base_key or _FARMASI_ANALISA_CACHE["data"] is None:
            hasil = _analisa(d, ed_hari, dead_hari)
            _FARMASI_ANALISA_CACHE["data"] = {
                **hasil,
                "depo_rows": ringkas_stok_depo(d["stok_depo"]),
                "abc_rows": analisa_abc_moving(d["pakai_rows"]),
                "narko_rows": filter_narkotika(d["golongan_obat"]),
            }
            _FARMASI_ANALISA_CACHE["key"] = base_key
        cached_base = _FARMASI_ANALISA_CACHE["data"]
        assert isinstance(cached_base, dict)
        ctx.update(
            **cached_base,
            etl_errors=d["etl_errors"],
            diperbarui=d["diperbarui"],
            ekspor_terganggu=tab in PENGADAAN or _ekspor_terganggu(tab, d),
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

        if tab not in PENGADAAN:
            sumber = {
                "ringkasan": "darurat",
                "fefo": "fefo",
                "supplier": "supplier_rows",
                "opname": "opname_list",
                "deadstock": "dead_stock",
                "depo": "depo_rows",
                "abc": "abc_rows",
                "narkotika": "narko_rows",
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
            ctx.update(
                baris=rows[awal:awal + ukuran],
                total=len(rows),
                awal=awal,
                halaman=halaman,
                jumlah_halaman=jumlah,
            )
            # Hindari mengirim duplikat array raksasa yang sudah dipaginasi ke `baris`
            for k in ("darurat", "fefo", "supplier_rows", "opname_list", "dead_stock", "abc_rows", "narko_rows"):
                ctx.pop(k, None)
            if "kartu" in ctx and isinstance(ctx["kartu"], dict):
                ctx["kartu"].pop("rows", None)
            if "inventori" in ctx and isinstance(ctx["inventori"], dict):
                ctx["inventori"].pop("obat", None)
            if "hpp" in ctx and isinstance(ctx["hpp"], dict):
                ctx["hpp"].pop("rows", None)
            if "stagnant" in ctx and isinstance(ctx["stagnant"], dict):
                ctx["stagnant"].pop("rows", None)
    else:
        ctx.update(
            kpi={
                "jml_darurat": 0, "jml_kosong": 0, "jml_anomali": 0, "jml_fefo": 0,
                "jml_lewat_ed": 0, "jml_ed_hari_ini": 0, "nilai_ed_kritis": 0,
                "ketepatan_rs": None, "total_hilang": 0, "total_lebih": 0,
                "jml_dead": 0, "nilai_dead": 0, "nilai_aset": 0,
            },
            baris=[],
            total=0,
            halaman=1,
            jumlah_halaman=1,
            depo_rows=[],
            etl_errors=[],
            diperbarui=date.today(),
            ekspor_terganggu=False,
        )
    return jsonable_encoder(ctx)
