from collections import defaultdict
from app.modules.pemantauan.service import STATUS_DATA_BELUM_LENGKAP, STATUS_TIDAK_TERTIB


def rekap_kepatuhan_unit(periode, unit_map):
    """Rekap kepatuhan jadwal shift per unit/departemen pegawai."""
    set_tt = set(STATUS_TIDAK_TERTIB)
    set_dk = set(STATUS_DATA_BELUM_LENGKAP)
    grup = defaultdict(lambda: {
        "total": 0,
        "tidak_tertib": 0,
        "data_kurang": 0,
        "_aktif": set(),
        "_melanggar": set(),
    })

    for b in periode:
        nik = b.get("nik") or ""
        info = (unit_map or {}).get(nik) or {}
        unit = info.get("unit") or "Tidak terdata"
        g = grup[unit]
        g["total"] += 1
        if nik:
            g["_aktif"].add(nik)
        st = b.get("status")
        if st in set_tt:
            g["tidak_tertib"] += 1
            if nik:
                g["_melanggar"].add(nik)
        elif st in set_dk:
            g["data_kurang"] += 1

    hasil = []
    for unit, g in grup.items():
        tot = max(1, g["total"])
        hasil.append({
            "unit": unit,
            "total": g["total"],
            "tidak_tertib": g["tidak_tertib"],
            "persen_tidak_tertib": round(g["tidak_tertib"] / tot * 100.0, 1),
            "data_kurang": g["data_kurang"],
            "pegawai_aktif": len(g["_aktif"]),
            "pegawai_melanggar": len(g["_melanggar"]),
        })

    hasil.sort(key=lambda x: (x["tidak_tertib"], x["persen_tidak_tertib"], x["data_kurang"]), reverse=True)
    return hasil
