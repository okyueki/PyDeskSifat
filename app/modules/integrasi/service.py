from collections import Counter, defaultdict
from datetime import date


def analisa_integrasi(
    registrasi,
    billing_map,
    ranap,
    kapasitas_tt,
    diagnosa_map,
    farmasi_pakai,
    farmasi_stok,
    resep_harian,
    dari: date,
    sampai: date,
    aktivitas_sdm=None,
    bor_maks=85.0,
    hari_stok_kritis=7.0,
):
    """Gabungkan data klinis & non-klinis menjadi metrik lintas-unit dan sinyal keputusan."""
    jumlah_hari = max(1, (sampai - dari).days + 1)

    # --- 1. Klinis x Keuangan ---
    per_poli = defaultdict(lambda: {"kunjungan": 0, "batal": 0, "belum_billing": 0, "billing": 0.0})
    per_pj = defaultdict(lambda: {"kunjungan": 0, "billing": 0.0})
    per_dokter = defaultdict(lambda: {"nama": "", "kunjungan": 0, "batal": 0, "billing": 0.0, "poli": Counter()})
    per_diag = defaultdict(lambda: {"nama": "", "kasus": 0, "billing": 0.0})
    per_bulan = defaultdict(lambda: {"kunjungan": 0, "batal": 0, "billing": 0.0, "obat_nilai": 0.0, "resep": 0})

    total_kunjungan = 0
    total_batal = 0
    total_belum_billing = 0
    total_billing = 0.0

    for r in registrasi:
        tgl = r["tgl"]
        if tgl is None or not (dari <= tgl <= sampai):
            continue
        no_rawat = r["no_rawat"]
        nm_poli = r["nm_poli"] or r["kd_poli"] or "-"
        cara_bayar = r["cara_bayar"] or "-"
        kd_dr = r["kd_dokter"] or "-"
        nm_dr = r["nm_dokter"] or kd_dr
        is_batal = (r["stts"] or "").lower() == "batal"
        biaya = float(billing_map.get(no_rawat, 0.0))
        bln = f"{tgl.year:04d}-{tgl.month:02d}"

        total_kunjungan += 1
        per_bulan[bln]["kunjungan"] += 1
        per_poli[nm_poli]["kunjungan"] += 1
        per_pj[cara_bayar]["kunjungan"] += 1
        per_dokter[kd_dr]["nama"] = nm_dr
        per_dokter[kd_dr]["kunjungan"] += 1
        per_dokter[kd_dr]["poli"][nm_poli] += 1

        if is_batal:
            total_batal += 1
            per_bulan[bln]["batal"] += 1
            per_poli[nm_poli]["batal"] += 1
        elif biaya <= 0:
            total_belum_billing += 1
            per_poli[nm_poli]["belum_billing"] += 1

        total_billing += biaya
        per_bulan[bln]["billing"] += biaya
        per_poli[nm_poli]["billing"] += biaya
        per_pj[cara_bayar]["billing"] += biaya
        per_dokter[kd_dr]["billing"] += biaya

        diag = diagnosa_map.get(no_rawat)
        if diag:
            kd_p, nm_p = diag
            per_diag[kd_p]["nama"] = nm_p
            per_diag[kd_p]["kasus"] += 1
            per_diag[kd_p]["billing"] += biaya

    poli_rows = []
    for nm, v in per_poli.items():
        aktif = max(1, v["kunjungan"] - v["batal"])
        poli_rows.append({
            "nm_poli": nm,
            "kunjungan": v["kunjungan"],
            "batal": v["batal"],
            "belum_billing": v["belum_billing"],
            "billing": round(v["billing"]),
            "rata_biaya": round(v["billing"] / aktif),
            "batal_pct": round(v["batal"] / max(1, v["kunjungan"]) * 100, 1),
        })
    poli_rows.sort(key=lambda x: x["kunjungan"], reverse=True)

    pj_rows = []
    for nm, v in per_pj.items():
        pj_rows.append({
            "cara_bayar": nm,
            "kunjungan": v["kunjungan"],
            "billing": round(v["billing"]),
            "porsi_kunjungan": round(v["kunjungan"] / max(1, total_kunjungan) * 100, 1),
            "porsi_billing": round(v["billing"] / max(1.0, total_billing) * 100, 1) if total_billing > 0 else 0.0,
        })
    pj_rows.sort(key=lambda x: x["kunjungan"], reverse=True)

    diag_rows = []
    for kd, v in per_diag.items():
        diag_rows.append({
            "kd_penyakit": kd,
            "nm_penyakit": v["nama"],
            "kasus": v["kasus"],
            "billing": round(v["billing"]),
            "rata_biaya": round(v["billing"] / max(1, v["kasus"])),
        })
    diag_rows.sort(key=lambda x: x["kasus"], reverse=True)

    # --- 2. Rawat Inap & BOR ---
    tt_map = {r["nm_bangsal"]: r["jumlah_tt"] for r in kapasitas_tt}
    ranap_bangsal = defaultdict(lambda: {"pasien": 0, "hari_rawat": 0})
    total_pasien_ranap = 0
    total_hari_rawat = 0
    for r in ranap:
        tm = r["tgl_masuk"]
        if tm is None or not (dari <= tm <= sampai):
            continue
        bg = r["nm_bangsal"] or "-"
        lama = max(1, int(r["lama"] or 0))
        ranap_bangsal[bg]["pasien"] += 1
        ranap_bangsal[bg]["hari_rawat"] += lama
        total_pasien_ranap += 1
        total_hari_rawat += lama

    bangsal_rows = []
    total_tt = sum(tt_map.values())
    for bg in sorted(set(tt_map.keys()) | set(ranap_bangsal.keys())):
        tt = tt_map.get(bg, 0)
        hr = ranap_bangsal[bg]["hari_rawat"]
        ps = ranap_bangsal[bg]["pasien"]
        bor = round(hr / (tt * jumlah_hari) * 100, 1) if tt > 0 else 0.0
        alos = round(hr / ps, 1) if ps > 0 else 0.0
        if ps == 0 and tt == 0:
            continue
        bangsal_rows.append({
            "nm_bangsal": bg,
            "jumlah_tt": tt,
            "pasien": ps,
            "hari_rawat": hr,
            "bor": bor,
            "alos": alos,
        })
    bangsal_rows.sort(key=lambda x: (x["bor"], x["pasien"]), reverse=True)
    bor_rs = round(total_hari_rawat / (total_tt * jumlah_hari) * 100, 1) if total_tt > 0 else 0.0

    # --- 3. Klinis x SDM ---
    sdm_map = aktivitas_sdm or {}
    dokter_rows = []
    for kd, v in per_dokter.items():
        poli_utama = v["poli"].most_common(1)[0][0] if v["poli"] else "-"
        aktif_log = int(sdm_map.get(kd, 0))
        dokter_rows.append({
            "kd_dokter": kd,
            "nm_dokter": v["nama"],
            "poli_utama": poli_utama,
            "kunjungan": v["kunjungan"],
            "batal": v["batal"],
            "rata_harian": round(v["kunjungan"] / jumlah_hari, 1),
            "billing": round(v["billing"]),
            "aktivitas_simrs": aktif_log,
        })
    dokter_rows.sort(key=lambda x: x["kunjungan"], reverse=True)

    # --- 4. Klinis x Farmasi ---
    pakai_per_brng = defaultdict(lambda: {"nama": "", "jml": 0.0, "nilai": 0.0})
    total_obat_nilai = 0.0
    for r in farmasi_pakai:
        tgl = r["tgl"]
        if tgl is None or not (dari <= tgl <= sampai):
            continue
        kd = r["kode_brng"]
        jml = float(r["jml"] or 0.0)
        nilai = float(r["nilai"] or 0.0)
        pakai_per_brng[kd]["nama"] = r["nama_brng"]
        pakai_per_brng[kd]["jml"] += jml
        pakai_per_brng[kd]["nilai"] += nilai
        total_obat_nilai += nilai
        bln = f"{tgl.year:04d}-{tgl.month:02d}"
        per_bulan[bln]["obat_nilai"] += nilai

    total_resep = 0
    for r in resep_harian:
        tgl = r["tgl"]
        if tgl is None or not (dari <= tgl <= sampai):
            continue
        j = int(r["jml_resep"] or 0)
        total_resep += j
        bln = f"{tgl.year:04d}-{tgl.month:02d}"
        per_bulan[bln]["resep"] += j

    stok_kritis = []
    for r in farmasi_stok:
        kd = r["kode_brng"]
        stok = float(r["stok"] or 0.0)
        stok_min = float(r["stok_min"] or 0.0)
        pemakaian = pakai_per_brng.get(kd, {}).get("jml", 0.0)
        pakai_harian = pemakaian / jumlah_hari
        estimasi_hari = round(stok / pakai_harian, 1) if pakai_harian > 0 else None
        is_kritis = (
            (estimasi_hari is not None and estimasi_hari < hari_stok_kritis)
            or (stok_min > 0 and stok <= stok_min and pemakaian > 0)
        )
        if is_kritis:
            stok_kritis.append({
                "kode_brng": kd,
                "nama_brng": r["nama_brng"],
                "stok": round(stok, 1),
                "stok_min": round(stok_min, 1),
                "pakai_harian": round(pakai_harian, 2),
                "estimasi_hari": estimasi_hari,
            })
    stok_kritis.sort(key=lambda x: (x["estimasi_hari"] is None, x["estimasi_hari"] or 0.0, -x["pakai_harian"]))

    tren_rows = []
    for bln in sorted(per_bulan.keys()):
        v = per_bulan[bln]
        tren_rows.append({
            "bulan": bln,
            "kunjungan": v["kunjungan"],
            "batal": v["batal"],
            "billing": round(v["billing"]),
            "obat_nilai": round(v["obat_nilai"]),
            "resep": v["resep"],
        })

    # --- 5. Sinyal Keputusan Otomatis (Rule-based transparan) ---
    sinyal = []
    if total_belum_billing > 0:
        sinyal.append({
            "tingkat": "Tinggi" if total_belum_billing >= 20 else "Perhatian",
            "dimensi": "Klinis × Keuangan",
            "judul": f"{total_belum_billing} kunjungan non-batal belum memiliki billing",
            "rekomendasi": "Koordinasikan kasir dan casemix untuk menutup potensi unbilled.",
            "metrik": f"{total_belum_billing} kunjungan",
        })

    for b in bangsal_rows:
        if b["jumlah_tt"] > 0 and b["bor"] > bor_maks:
            sinyal.append({
                "tingkat": "Tinggi" if b["bor"] > 95 else "Perhatian",
                "dimensi": "Klinis × SDM",
                "judul": f"Bangsal {b['nm_bangsal']}: BOR {b['bor']}% (melebihi {bor_maks:.0f}%)",
                "rekomendasi": "Evaluasi alokasi tempat tidur dan kecukupan tenaga jaga.",
                "metrik": f"BOR {b['bor']}%",
            })
            if len([s for s in sinyal if s["dimensi"] == "Klinis × SDM"]) >= 3:
                break

    if dokter_rows:
        tertinggi = dokter_rows[0]
        if tertinggi["rata_harian"] >= 40:
            sinyal.append({
                "tingkat": "Perhatian",
                "dimensi": "Klinis × SDM",
                "judul": f"Beban tinggi: {tertinggi['nm_dokter']} ({tertinggi['rata_harian']} pasien/hari)",
                "rekomendasi": f"Pertimbangkan penambahan sesi praktik di {tertinggi['poli_utama']}.",
                "metrik": f"{tertinggi['kunjungan']} pasien",
            })

    if stok_kritis:
        sinyal.append({
            "tingkat": "Tinggi" if any(x["stok"] <= 0 for x in stok_kritis) else "Perhatian",
            "dimensi": "Klinis × Farmasi",
            "judul": f"{len(stok_kritis)} item obat aktif berisiko stok habis (< {hari_stok_kritis:.0f} hari)",
            "rekomendasi": f"Prioritaskan pengadaan, contoh: {stok_kritis[0]['nama_brng']}.",
            "metrik": f"{len(stok_kritis)} item",
        })

    for p in poli_rows[:5]:
        if p["kunjungan"] >= 20 and p["batal_pct"] >= 15.0:
            sinyal.append({
                "tingkat": "Perhatian",
                "dimensi": "Klinis × Keuangan",
                "judul": f"Poli {p['nm_poli']}: pembatalan tinggi ({p['batal_pct']}%)",
                "rekomendasi": "Evaluasi waktu tunggu, jadwal dokter, dan konfirmasi antrean.",
                "metrik": f"{p['batal']}/{p['kunjungan']} batal",
            })

    # Urutkan sinyal Tinggi di atas
    sinyal.sort(key=lambda x: 0 if x["tingkat"] == "Tinggi" else 1)

    obat_per_kunjungan = round(total_obat_nilai / max(1, total_kunjungan - total_batal))
    return {
        "kpi": {
            "total_kunjungan": total_kunjungan,
            "total_batal": total_batal,
            "batal_pct": round(total_batal / max(1, total_kunjungan) * 100, 1),
            "total_billing": round(total_billing),
            "total_belum_billing": total_belum_billing,
            "bor_rs": bor_rs,
            "total_tt": total_tt,
            "total_pasien_ranap": total_pasien_ranap,
            "total_resep": total_resep,
            "total_obat_nilai": round(total_obat_nilai),
            "obat_per_kunjungan": obat_per_kunjungan,
            "jml_stok_kritis": len(stok_kritis),
        },
        "poli_rows": poli_rows,
        "pj_rows": pj_rows,
        "diag_rows": diag_rows[:15],
        "bangsal_rows": bangsal_rows,
        "dokter_rows": dokter_rows,
        "stok_kritis": stok_kritis,
        "tren_rows": tren_rows,
        "sinyal": sinyal,
    }


def gabung_sinyal_lintas_modul(sinyal_dasar, lintas):
    """Gabungkan sinyal keputusan dari pemantauan, farmasi, dan keuangan."""
    hasil = list(sinyal_dasar)
    info = lintas or {}

    jml_sod = int(info.get("jml_sod") or 0)
    if jml_sod > 0:
        hasil.append({
            "tingkat": "Tinggi",
            "dimensi": "Keamanan & Mutu",
            "judul": f"{jml_sod} akun terindikasi konflik pemisahan tugas (SoD)",
            "rekomendasi": "Tinjau ulang hak akses di modul Pemantauan user (tab Audit integritas).",
            "metrik": f"{jml_sod} akun",
        })

    jml_np = int(info.get("jml_non_pegawai") or 0)
    if jml_np > 0:
        hasil.append({
            "tingkat": "Tinggi",
            "dimensi": "Keamanan & Mutu",
            "judul": f"{jml_np} akun non-pegawai masih aktif di SIMRS",
            "rekomendasi": "Verifikasi dan nonaktifkan akun yang tidak terdaftar di master pegawai.",
            "metrik": f"{jml_np} akun",
        })

    jml_fefo = int(info.get("jml_fefo") or 0)
    if jml_fefo > 0:
        hasil.append({
            "tingkat": "Perhatian",
            "dimensi": "Klinis × Farmasi",
            "judul": f"{jml_fefo} batch obat mendekati kedaluwarsa (FEFO)",
            "rekomendasi": "Prioritaskan distribusi FEFO atau retur sebelum kedaluwarsa.",
            "metrik": f"{jml_fefo} batch",
        })

    ketepatan = info.get("ketepatan_supplier")
    if ketepatan is not None and float(ketepatan) < 85.0:
        hasil.append({
            "tingkat": "Perhatian",
            "dimensi": "Klinis × Farmasi",
            "judul": f"Ketepatan kirim supplier rendah ({float(ketepatan):.1f}%)",
            "rekomendasi": "Evaluasi PBF/supplier berkinerja rendah di modul Logistik farmasi.",
            "metrik": f"{float(ketepatan):.1f}%",
        })

    jml_jurnal = int(info.get("jml_jurnal_selisih") or 0)
    if jml_jurnal > 0:
        hasil.append({
            "tingkat": "Tinggi",
            "dimensi": "Klinis × Keuangan",
            "judul": f"{jml_jurnal} jurnal akuntansi tidak seimbang (debet ≠ kredit)",
            "rekomendasi": "Segera rekonsiliasi nomor jurnal terkait di modul Analisa keuangan.",
            "metrik": f"{jml_jurnal} jurnal",
        })

    jml_rvp = int(info.get("jml_rvp_rugi") or 0)
    if jml_rvp > 0:
        hasil.append({
            "tingkat": "Perhatian",
            "dimensi": "Klinis × Keuangan",
            "judul": f"{jml_rvp} klaim RVP BPJS dibayar di bawah tarif RS",
            "rekomendasi": "Tinjau kendali biaya & kelengkapan koding kasus di tab RVP BPJS.",
            "metrik": f"{jml_rvp} klaim",
        })

    hasil.sort(key=lambda x: 0 if x["tingkat"] == "Tinggi" else 1)
    return hasil
