from collections import defaultdict
from datetime import date


def ringkas_rvp(rvp_rows, dari: date, sampai: date):
    """Rekonsiliasi RVP Klaim BPJS: tarif RS vs INA-CBG vs nilai dibayar."""
    filtered = []
    tot_rs = tot_inacbg = tot_dibayar = 0.0
    jml_rugi = 0
    for r in rvp_rows:
        t = r.get("tgl")
        if t is None or not (dari <= t <= sampai):
            continue
        rs = float(r.get("tarif_rs") or 0.0)
        ina = float(r.get("tarif_inacbg") or 0.0)
        dib = float(r.get("dibayar") or 0.0)
        selisih = dib - rs
        if selisih < 0:
            jml_rugi += 1
        tot_rs += rs
        tot_inacbg += ina
        tot_dibayar += dib
        filtered.append({
            "no_rawat": r.get("no_rawat") or "",
            "tgl": t,
            "tarif_rs": round(rs),
            "tarif_inacbg": round(ina),
            "dibayar": round(dib),
            "selisih": round(selisih),
            "persen_bayar": round(float(r.get("persen_bayar") or 0.0), 1),
        })
    filtered.sort(key=lambda x: x["selisih"])
    return {
        "jml_klaim": len(filtered),
        "jml_rugi": jml_rugi,
        "total_rs": round(tot_rs),
        "total_inacbg": round(tot_inacbg),
        "total_dibayar": round(tot_dibayar),
        "total_selisih": round(tot_dibayar - tot_rs),
        "persen_bayar_rs": round(tot_dibayar / tot_rs * 100, 1) if tot_rs > 0 else 0.0,
        "rows": filtered,
    }


def ringkas_anggaran(ajuan_rows, keluar_rows, dari: date, sampai: date):
    """Perbandingan pengajuan biaya (per departemen) vs realisasi pengeluaran harian."""
    per_dept = defaultdict(lambda: {"diajukan": 0.0, "disetujui": 0.0})
    tot_ajuan = tot_setuju = 0.0
    for r in ajuan_rows:
        t = r.get("tgl")
        if t is None or not (dari <= t <= sampai):
            continue
        dept = r.get("departemen") or "-"
        val = float(r.get("total") or 0.0)
        st = (r.get("status") or "").lower()
        per_dept[dept]["diajukan"] += val
        tot_ajuan += val
        if "setuju" in st or "valid" in st or st == "disetujui":
            per_dept[dept]["disetujui"] += val
            tot_setuju += val

    dept_rows = [
        {"departemen": d, "diajukan": round(v["diajukan"]), "disetujui": round(v["disetujui"])}
        for d, v in per_dept.items()
    ]
    dept_rows.sort(key=lambda x: x["diajukan"], reverse=True)

    per_kat = defaultdict(float)
    tot_keluar = 0.0
    for r in keluar_rows:
        t = r.get("tgl")
        if t is None or not (dari <= t <= sampai):
            continue
        val = float(r.get("total") or 0.0)
        per_kat[r.get("kategori") or "-"] += val
        tot_keluar += val

    kat_rows = [
        {"kategori": k, "total": round(v)}
        for k, v in per_kat.items()
    ]
    kat_rows.sort(key=lambda x: x["total"], reverse=True)

    return {
        "total_ajuan": round(tot_ajuan),
        "total_setuju": round(tot_setuju),
        "total_keluar": round(tot_keluar),
        "dept_rows": dept_rows,
        "kat_rows": kat_rows,
    }


def ringkas_jurnal(jurnal_harian, jurnal_selisih, nota_harian, dari: date, sampai: date):
    """Ringkasan jurnal harian, deteksi jurnal tidak seimbang, dan volume nota kasir."""
    jml_jurnal = 0
    tot_debet = tot_kredit = 0.0
    for r in jurnal_harian:
        t = r.get("tgl")
        if t is None or not (dari <= t <= sampai):
            continue
        jml_jurnal += int(r.get("jml_jurnal") or 0)
        tot_debet += float(r.get("total_debet") or 0.0)
        tot_kredit += float(r.get("total_kredit") or 0.0)

    selisih_rows = []
    for r in jurnal_selisih:
        t = r.get("tgl")
        if t is None or not (dari <= t <= sampai):
            continue
        deb = float(r.get("debet") or 0.0)
        kre = float(r.get("kredit") or 0.0)
        selisih_rows.append({
            "no_jurnal": r.get("no_jurnal") or "",
            "tgl": t,
            "keterangan": r.get("keterangan") or "",
            "debet": round(deb),
            "kredit": round(kre),
            "selisih": round(deb - kre),
        })
    selisih_rows.sort(key=lambda x: abs(x["selisih"]), reverse=True)

    nota_rows = []
    tot_nj = tot_ni = 0
    for r in nota_harian:
        t = r.get("tgl")
        if t is None or not (dari <= t <= sampai):
            continue
        nj = int(r.get("nota_jalan") or 0)
        ni = int(r.get("nota_inap") or 0)
        tot_nj += nj
        tot_ni += ni
        nota_rows.append({"tgl": t, "nota_jalan": nj, "nota_inap": ni, "total": nj + ni})
    nota_rows.sort(key=lambda x: x["tgl"], reverse=True)

    return {
        "jml_jurnal": jml_jurnal,
        "total_debet": round(tot_debet),
        "total_kredit": round(tot_kredit),
        "jml_selisih": len(selisih_rows),
        "selisih_rows": selisih_rows,
        "total_nota_jalan": tot_nj,
        "total_nota_inap": tot_ni,
        "nota_rows": nota_rows,
    }
