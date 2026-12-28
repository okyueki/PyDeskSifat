import csv
import io
from datetime import date, timedelta
from fastapi import APIRouter, Request
from fastapi.responses import Response
from app.core.config import DATA
from app.core.parquet import read_opsional
from app.core.web import templates
from app.modules.integrasi.router import muat_analisa_integrasi
from app.modules.pemantauan.router import _muat_data_simrs as _muat_pemantauan
from app.modules.pemantauan.service import (
    STATUS_DATA_BELUM_LENGKAP,
    STATUS_DOKTER_KHUSUS,
    STATUS_TIDAK_TERTIB,
    analisa_petugas,
)
from app.modules.sdm.service import rekap_kepatuhan_unit

TITLE = 'SDM dan kapasitas'
MODULE_META = {
    "kode": "SDM",
    "data_dir": "pemantauan",
    "ringkasan": "Bandingkan beban dokter, kepatuhan jadwal kerja, dan penggunaan tempat tidur.",
    "indikator": [
        "Kepatuhan jadwal shift pegawai non-dokter",
        "Rekap kepatuhan per unit / departemen",
        "Aktivitas khusus dokter (luar praktik / on-call)",
        "Beban pasien per dokter vs log aktivitas SIMRS",
        "BOR & ALOS per bangsal rawat inap",
    ],
}
router = APIRouter()
TAB_VALID = ("dokter", "pegawai", "bangsal", "unit")


@router.get("/")
def page(request: Request, dari: date | None = None, sampai: date | None = None, tab: str = "dokter"):
    sampai = sampai or date.today()
    dari = dari or sampai - timedelta(days=30)
    if tab not in TAB_VALID:
        tab = "dokter"

    ada_pemantauan = (DATA / "pemantauan" / "shift.parquet").exists()
    ada_integrasi = (DATA / "integrasi" / "registrasi.parquet").exists()
    siap = ada_pemantauan or ada_integrasi
    ctx = {"dari": dari, "sampai": sampai, "tab": tab, "siap": siap, "ada_integrasi": ada_integrasi, "ada_pemantauan": ada_pemantauan}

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
    return templates.TemplateResponse(request, "modules/sdm/page.html", ctx)


@router.get("/export/laporan")
def export_laporan(request: Request, dari: date | None = None, sampai: date | None = None):
    sampai = sampai or date.today()
    dari = dari or sampai - timedelta(days=30)
    ada_pemantauan = (DATA / "pemantauan" / "shift.parquet").exists()
    ada_integrasi = (DATA / "integrasi" / "registrasi.parquet").exists()
    siap = ada_pemantauan or ada_integrasi
    ctx = {"dari": dari, "sampai": sampai, "siap": siap, "dicetak": date.today()}
    dokter_rows, bangsal_rows, pegawai_rekap = [], [], []
    bor_rs, total_tt, jml_peg_tidak_tertib, jml_jadwal_kosong = 0.0, 0, 0, 0
    diperbarui = None
    if ada_integrasi:
        hasil_int, di = muat_analisa_integrasi(dari, sampai)
        dokter_rows, bangsal_rows = hasil_int["dokter_rows"], hasil_int["bangsal_rows"]
        bor_rs, total_tt = hasil_int["kpi"]["bor_rs"], hasil_int["kpi"]["total_tt"]
        diperbarui = di["diperbarui"]
    if ada_pemantauan:
        dp = _muat_pemantauan()
        periode = [b for b in dp["semua_riwayat"] if dari <= b["waktu"].date() <= sampai]
        pegawai_rekap = analisa_petugas(periode, STATUS_TIDAK_TERTIB)
        jml_peg_tidak_tertib = sum(1 for b in periode if b["status"] in STATUS_TIDAK_TERTIB)
        jml_jadwal_kosong = sum(1 for b in periode if b["status"] in STATUS_DATA_BELUM_LENGKAP)
        diperbarui = diperbarui or dp["diperbarui"]
    ctx.update(
        dokter_rows=dokter_rows, bangsal_rows=bangsal_rows, pegawai_rekap=pegawai_rekap,
        bor_rs=bor_rs, total_tt=total_tt, jml_peg_tidak_tertib=jml_peg_tidak_tertib,
        jml_jadwal_kosong=jml_jadwal_kosong, diperbarui=diperbarui,
    )
    return templates.TemplateResponse(request, "modules/sdm/laporan.html", ctx)


@router.get("/export/csv")
def export_csv(dari: date | None = None, sampai: date | None = None, tab: str = "pegawai"):
    sampai = sampai or date.today()
    dari = dari or sampai - timedelta(days=30)
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    if tab == "dokter" and (DATA / "integrasi" / "registrasi.parquet").exists():
        hasil_int, _ = muat_analisa_integrasi(dari, sampai)
        w.writerow(["Kode Dokter", "Nama Dokter", "Poli Utama", "Pasien", "Rata/Hari", "Aktivitas SIMRS", "Billing"])
        for dr in hasil_int["dokter_rows"]:
            w.writerow([dr["kd_dokter"], dr["nm_dokter"], dr["poli_utama"], dr["kunjungan"], dr["rata_harian"], dr["aktivitas_simrs"], dr["billing"]])
    elif (DATA / "pemantauan" / "shift.parquet").exists():
        dp = _muat_pemantauan()
        periode = [b for b in dp["semua_riwayat"] if dari <= b["waktu"].date() <= sampai]
        rekap = analisa_petugas(periode, STATUS_TIDAK_TERTIB)
        w.writerow(["Nama", "NIP", "Temuan", "Total", "Rasio (%)", "Hari Kejadian", "Status Dominan"])
        for r in rekap:
            w.writerow([r["nama"], r["nik"], r["temuan"], r["total"], r["persen"], r["hari"], r["status_utama"]])
    else:
        return Response("Data belum tersedia", media_type="text/plain", status_code=404)
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="sdm_{tab}_{dari}_{sampai}.csv"'},
    )
