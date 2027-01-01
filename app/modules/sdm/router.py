import csv
import io
from datetime import date, timedelta
from fastapi import APIRouter
from fastapi.responses import Response
from app.core.config import DATA
from app.core.parquet import read_opsional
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
