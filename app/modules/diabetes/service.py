"""Logika analisa Surveilans Diabetes Rawat Inap (tanpa ketergantungan database).

Terinspirasi dari Hng et al. (MEDINFO 2023 / IOS Press 2024):
- Identifikasi pasien diabetes dari ICD-10 (E10-E14 / O24), obat diabetes, atau HbA1c.
- Daftar triase harian per bangsal dengan flag klinis.
- KPI evaluasi: AvLOS, readmisi <= 28 hari, sebaran HbA1c.
"""
from collections import defaultdict
from datetime import date
from app.modules.diabetes import config as cfg


def samarkan_nama(nama: str, aktif: bool = False) -> str:
    if not aktif or not nama:
        return nama or "-"
    bagian = [b for b in str(nama).strip().split() if b]
    if not bagian:
        return "-"
    return " ".join(b[0] + "***" for b in bagian)


def _is_diabetes_icd(kd_penyakit: str) -> bool:
    kd = (kd_penyakit or "").strip().upper()
    return any(kd.startswith(p.upper()) for p in cfg.ICD10_DIABETES)


def _is_kehamilan_icd(kd_penyakit: str) -> bool:
    kd = (kd_penyakit or "").strip().upper()
    return any(kd.startswith(p.upper()) for p in cfg.ICD10_KEHAMILAN)


def _konsolidasi_episode(ranap_rows):
    """Gabungkan perpindahan kamar menjadi 1 episode per no_rawat."""
    grouped = defaultdict(list)
    for r in ranap_rows:
        no_rawat = r.get("no_rawat") or ""
        if no_rawat:
            grouped[no_rawat].append(r)

    episodes = []
    for no_rawat, rows in grouped.items():
        # Prioritaskan baris aktif ('-') di urutan akhir bila pindah kamar di tanggal yang sama
        rows_sorted = sorted(
            rows,
            key=lambda x: (
                x.get("tgl_masuk") or date.min,
                1 if (x.get("stts_pulang") or "-").strip() in ("", "-") else 0,
            ),
        )
        awal = min(rows, key=lambda x: (x.get("tgl_masuk") or date.max))
        akhir = rows_sorted[-1]
        aktif = any((r.get("stts_pulang") or "-").strip() in ("", "-") for r in rows_sorted)
        tgl_masuk = awal.get("tgl_masuk")
        tgl_keluar = None if aktif else akhir.get("tgl_keluar")
        lama_sum = sum(max(0, int(r.get("lama") or 0)) for r in rows_sorted)
        if aktif and tgl_masuk:
            lama = max(lama_sum, (date.today() - tgl_masuk).days + 1)
        elif tgl_masuk and tgl_keluar:
            lama = max(lama_sum, (tgl_keluar - tgl_masuk).days + 1)
        else:
            lama = max(1, lama_sum)

        episodes.append({
            "no_rawat": no_rawat,
            "no_rkm_medis": akhir.get("no_rkm_medis") or "-",
            "nm_pasien": akhir.get("nm_pasien") or "-",
            "jk": akhir.get("jk") or "-",
            "umur": int(akhir.get("umur") or 0),
            "stts_umur": akhir.get("stts_umur") or "Th",
            "nm_bangsal": akhir.get("nm_bangsal") or "-",
            "nm_dokter": akhir.get("nm_dokter") or "-",
            "tgl_masuk": tgl_masuk,
            "tgl_keluar": tgl_keluar,
            "lama": lama,
            "aktif": aktif,
            "stts_pulang": akhir.get("stts_pulang") or "-",
        })
    return episodes


def analisa_diabetes(
    ranap_rows,
    diagnosa_rows,
    lab_rows,
    obat_rows,
    dari: date | None = None,
    sampai: date | None = None,
    bangsal_filter: str = "",
    flag_filter: str = "",
    status_filter: str = "semua",
    mask_nama: bool | None = None,
    hba1c_rows=None,
    billing_rows=None,
):
    """Hitung daftar pasien diabetes (aktif/pulang/semua), ringkasan bangsal, dan KPI evaluasi."""
    gunakan_mask = cfg.MASK_NAMA_PASIEN if mask_nama is None else mask_nama
    if status_filter not in ("aktif", "pulang", "semua"):
        status_filter = "semua"
    episodes = _konsolidasi_episode(ranap_rows)

    # Index diagnosis per no_rawat
    diag_map = defaultdict(list)
    for d in diagnosa_rows:
        diag_map[d.get("no_rawat") or ""].append(d)

    # Index lab terakhir per kategori & no_rawat (urutkan berdasarkan tanggal + jam)
    lab_terakhir = defaultdict(dict)  # no_rawat -> kategori -> row terbaru
    for row in lab_rows:
        nr = row.get("no_rawat") or ""
        kat = row.get("kategori") or ""
        if not nr or not kat:
            continue
        kunci_waktu = (row.get("tgl_periksa") or date.min, str(row.get("jam_periksa") or ""))
        prev = lab_terakhir[nr].get(kat)
        if prev is None:
            lab_terakhir[nr][kat] = row
        else:
            prev_waktu = (prev.get("tgl_periksa") or date.min, str(prev.get("jam_periksa") or ""))
            if kunci_waktu >= prev_waktu:
                lab_terakhir[nr][kat] = row

    # Index riwayat HbA-1c per no_rkm_medis (Ralan + Ranap)
    hba1c_rm_map = defaultdict(list)
    for row in (hba1c_rows or ()):
        rm = row.get("no_rkm_medis") or ""
        tgl = row.get("tgl_periksa")
        val = row.get("nilai_angka")
        if not rm or tgl is None or val is None:
            continue
        hba1c_rm_map[rm].append(row)
    for rm in hba1c_rm_map:
        hba1c_rm_map[rm].sort(
            key=lambda x: (x.get("tgl_periksa") or date.min, str(x.get("jam_periksa") or ""))
        )

    # Index billing per no_rawat
    billing_map = {}
    for row in (billing_rows or ()):
        nr = row.get("no_rawat") or ""
        if nr:
            billing_map[nr] = float(row.get("total_biaya") or 0.0)

    # Index obat per no_rawat
    obat_kat = defaultdict(set)
    obat_nama = defaultdict(list)
    for row in obat_rows:
        nr = row.get("no_rawat") or ""
        kat = row.get("kategori") or ""
        if not nr or not kat:
            continue
        obat_kat[nr].add(kat)
        nm = (row.get("nama_brng") or "").strip()
        if nm and nm not in obat_nama[nr]:
            obat_nama[nr].append(nm)

    # Evaluasi setiap episode
    semua_dm = []
    for ep in episodes:
        nr = ep["no_rawat"]
        diags = diag_map.get(nr, [])
        icd_dm = [d.get("kd_penyakit", "") for d in diags if _is_diabetes_icd(d.get("kd_penyakit", ""))]
        icd_preg = [d.get("kd_penyakit", "") for d in diags if _is_kehamilan_icd(d.get("kd_penyakit", ""))]
        dm_primer = any(int(d.get("prioritas") or 0) == 1 and _is_diabetes_icd(d.get("kd_penyakit", "")) for d in diags)

        labs = lab_terakhir.get(nr, {})
        hba1c_row = labs.get("hba1c")
        hba1c_val = hba1c_row.get("nilai_angka") if hba1c_row else None
        hba1c_tgl = hba1c_row.get("tgl_periksa") if hba1c_row else None
        hba1c_sumber = "Ranap" if hba1c_val is not None else ""

        # Jika belum ada HbA-1c pada episode ranap ini, cari HbA-1c terakhir per No. RM (Ralan/Ranap)
        if hba1c_val is None:
            batas_atas = ep["tgl_keluar"] or date.today()
            kandidat = [
                h for h in hba1c_rm_map.get(ep["no_rkm_medis"], [])
                if (h.get("tgl_periksa") or date.min) <= batas_atas
                and (batas_atas - (h.get("tgl_periksa") or date.min)).days <= cfg.HBA1C_LOOKBACK_DAYS
            ]
            if kandidat:
                terbaru = kandidat[-1]
                hba1c_val = terbaru.get("nilai_angka")
                hba1c_tgl = terbaru.get("tgl_periksa")
                hba1c_sumber = terbaru.get("status_lanjut") or "RM"

        gula_row = labs.get("gula")
        kreat_row = labs.get("kreatinin")

        gula_val = gula_row.get("nilai_angka") if gula_row else None
        kreat_val = kreat_row.get("nilai_angka") if kreat_row else None

        obats = obat_kat.get(nr, set())
        pakai_insulin = "insulin" in obats
        pakai_metformin = "metformin" in obats
        pakai_oad = "oad_lain" in obats
        pakai_steroid = "steroid" in obats

        sumber = []
        if icd_dm:
            sumber.append("ICD-10")
        if icd_preg:
            sumber.append("O24")
        if pakai_insulin or pakai_metformin or pakai_oad:
            sumber.append("Obat DM")
        if hba1c_val is not None and hba1c_val >= cfg.HBA1C_DIAGNOSIS:
            sumber.append("HbA1c")

        if not sumber:
            continue

        # Flag klinis (bisa >1)
        flags = []
        if gula_val is not None and gula_val < cfg.GULA_HIPO_MGDL:
            flags.append("hipoglikemia")
        if gula_val is not None and gula_val >= cfg.GULA_HIPER_MGDL:
            flags.append("hiperglikemia")
        if hba1c_val is None:
            flags.append("belum_hba1c")
        if pakai_metformin and kreat_val is not None and kreat_val >= cfg.KREATININ_PERINGATAN:
            flags.append("metformin_ginjal")
        if pakai_steroid:
            flags.append("steroid")
        if icd_preg:
            flags.append("kehamilan")

        icd_utama_dm = icd_dm[0] if icd_dm else (icd_preg[0] if icd_preg else "-")
        billing_val = float(billing_map.get(nr, 0.0))
        biaya_per_hari = round(billing_val / max(1, ep["lama"])) if billing_val > 0 else 0

        semua_dm.append({
            **ep,
            "nm_tampil": samarkan_nama(ep["nm_pasien"], gunakan_mask),
            "sumber_dm": ", ".join(sumber),
            "icd_dm": ", ".join(dict.fromkeys(icd_dm + icd_preg)) or "-",
            "icd_utama_dm": icd_utama_dm,
            "dm_primer": dm_primer,
            "billing": round(billing_val),
            "biaya_per_hari": biaya_per_hari,
            "hba1c": round(hba1c_val, 1) if hba1c_val is not None else None,
            "hba1c_tgl": hba1c_tgl,
            "hba1c_sumber": hba1c_sumber,
            "gula": round(gula_val, 1) if gula_val is not None else None,
            "gula_tgl": gula_row.get("tgl_periksa") if gula_row else None,
            "kreatinin": round(kreat_val, 2) if kreat_val is not None else None,
            "pakai_insulin": pakai_insulin,
            "pakai_metformin": pakai_metformin,
            "pakai_oad": pakai_oad,
            "pakai_steroid": pakai_steroid,
            "obat_ringkas": ", ".join(obat_nama.get(nr, [])[:3]) or "-",
            "flags": flags,
            "skor_prioritas": (
                (4 if "hipoglikemia" in flags else 0)
                + (3 if "hiperglikemia" in flags else 0)
                + (3 if "metformin_ginjal" in flags else 0)
                + (2 if "kehamilan" in flags else 0)
                + (1 if "steroid" in flags else 0)
                + (1 if "belum_hba1c" in flags else 0)
            ),
        })

    # Filter histori episode untuk KPI analitik
    periode_dm = []
    for p in semua_dm:
        tm = p["tgl_masuk"]
        if tm is None:
            continue
        if dari and tm < dari:
            continue
        if sampai and tm > sampai:
            continue
        periode_dm.append(p)

    # Sumber daftar pasien sesuai filter status: aktif / pulang / semua (dalam periode)
    aktif_all = [p for p in semua_dm if p["aktif"]]
    pulang_all = [p for p in periode_dm if not p["aktif"]]
    semua_all = [p for p in periode_dm]
    # Pastikan pasien aktif yang masuk sebelum tanggal "dari" tetap tampil pada mode aktif/semua
    nr_periode = {p["no_rawat"] for p in semua_all}
    for p in aktif_all:
        if p["no_rawat"] not in nr_periode:
            semua_all.append(p)

    if status_filter == "aktif":
        sumber_daftar = aktif_all
    elif status_filter == "pulang":
        sumber_daftar = pulang_all
    else:
        sumber_daftar = semua_all

    # Daftar bangsal untuk dropdown filter
    bangsal_opsi = sorted({p["nm_bangsal"] for p in sumber_daftar})

    aktif_rows = list(sumber_daftar)
    if bangsal_filter:
        aktif_rows = [p for p in aktif_rows if p["nm_bangsal"] == bangsal_filter]
    if flag_filter:
        aktif_rows = [p for p in aktif_rows if flag_filter in p["flags"]]
    aktif_rows.sort(
        key=lambda x: (
            0 if x["aktif"] else 1,
            -x["skor_prioritas"],
            -(x["lama"] or 0),
            x["nm_bangsal"],
        )
    )

    # Readmisi <= 28 hari (berdasarkan riwayat semua episode pasien diabetes)
    riwayat_rm = defaultdict(list)
    for ep in episodes:
        if ep["tgl_masuk"]:
            riwayat_rm[ep["no_rkm_medis"]].append(ep)
    for rm in riwayat_rm:
        riwayat_rm[rm].sort(key=lambda x: x["tgl_masuk"])

    episode_pulang = [p for p in periode_dm if not p["aktif"] and p["tgl_keluar"]]
    jml_readmisi = 0
    for p in episode_pulang:
        pulang = p["tgl_keluar"]
        ada_ulang = any(
            ep["no_rawat"] != p["no_rawat"]
            and ep["tgl_masuk"] is not None
            and 0 <= (ep["tgl_masuk"] - pulang).days <= cfg.READMISSION_DAYS
            for ep in riwayat_rm.get(p["no_rkm_medis"], [])
        )
        if ada_ulang:
            jml_readmisi += 1

    readmisi_pct = round(jml_readmisi / len(episode_pulang) * 100, 1) if episode_pulang else 0.0
    alos_dm = round(sum(p["lama"] for p in periode_dm) / len(periode_dm), 1) if periode_dm else 0.0

    # Sebaran HbA1c (pasien periode)
    hba1c_terkontrol = 0
    hba1c_tinggi = 0
    hba1c_kosong = 0
    for p in periode_dm:
        if p["hba1c"] is None:
            hba1c_kosong += 1
        elif p["hba1c"] < cfg.HBA1C_TERKONTROL:
            hba1c_terkontrol += 1
        else:
            hba1c_tinggi += 1

    # Ringkasan per bangsal (episode periode + aktif)
    per_bangsal = defaultdict(lambda: {"aktif": 0, "episode": 0, "total_lama": 0, "belum_hba1c": 0, "risiko_tinggi": 0})
    for p in periode_dm:
        b = per_bangsal[p["nm_bangsal"]]
        b["episode"] += 1
        b["total_lama"] += p["lama"]
    for p in aktif_all:
        b = per_bangsal[p["nm_bangsal"]]
        b["aktif"] += 1
        if "belum_hba1c" in p["flags"]:
            b["belum_hba1c"] += 1
        if any(f in p["flags"] for f in ("hipoglikemia", "hiperglikemia", "metformin_ginjal")):
            b["risiko_tinggi"] += 1

    bangsal_rows = []
    for nm, v in per_bangsal.items():
        bangsal_rows.append({
            "nm_bangsal": nm,
            "aktif": v["aktif"],
            "episode": v["episode"],
            "alos": round(v["total_lama"] / v["episode"], 1) if v["episode"] else 0.0,
            "belum_hba1c": v["belum_hba1c"],
            "risiko_tinggi": v["risiko_tinggi"],
        })
    bangsal_rows.sort(key=lambda x: (-x["aktif"], -x["episode"], x["nm_bangsal"]))

    # Variasi biaya & lama rawat untuk kode ICD-10 DM yang sama (hanya episode sudah billing)
    per_icd = defaultdict(list)
    for p in periode_dm:
        if p["icd_utama_dm"] == "-" or p["billing"] <= 0:
            continue
        per_icd[p["icd_utama_dm"]].append(p)

    icd_variasi_rows = []
    for icd, grp in per_icd.items():
        los_l = [x["lama"] for x in grp]
        biaya_l = [x["billing"] for x in grp]
        bph_l = [x["biaya_per_hari"] for x in grp]
        b_min, b_max = min(biaya_l), max(biaya_l)
        icd_variasi_rows.append({
            "icd": icd,
            "kasus": len(grp),
            "los_min": min(los_l),
            "los_rata": round(sum(los_l) / len(los_l), 1),
            "los_max": max(los_l),
            "biaya_min": round(b_min),
            "biaya_rata": round(sum(biaya_l) / len(biaya_l)),
            "biaya_max": round(b_max),
            "biaya_per_hari_rata": round(sum(bph_l) / len(bph_l)),
            "selisih_biaya": round(b_max - b_min),
            "rasio_max_min": round(b_max / b_min, 1) if b_min > 0 else 0.0,
        })
    icd_variasi_rows.sort(key=lambda x: (-x["kasus"], -x["selisih_biaya"]))

    total_billing_dm = sum(p["billing"] for p in periode_dm if p["billing"] > 0)
    kasus_billed = sum(1 for p in periode_dm if p["billing"] > 0)
    rata_billing_dm = round(total_billing_dm / kasus_billed) if kasus_billed else 0

    return {
        "kpi": {
            "total_billing": round(total_billing_dm),
            "rata_billing": rata_billing_dm,
            "kasus_billed": kasus_billed,
            "aktif_total": len(aktif_all),
            "pulang_total": len(pulang_all),
            "semua_total": len(semua_all),
            "aktif_hipo": sum(1 for p in sumber_daftar if "hipoglikemia" in p["flags"]),
            "aktif_hiper": sum(1 for p in sumber_daftar if "hiperglikemia" in p["flags"]),
            "aktif_belum_hba1c": sum(1 for p in sumber_daftar if "belum_hba1c" in p["flags"]),
            "aktif_metformin_ginjal": sum(1 for p in sumber_daftar if "metformin_ginjal" in p["flags"]),
            "aktif_steroid": sum(1 for p in sumber_daftar if "steroid" in p["flags"]),
            "aktif_kehamilan": sum(1 for p in sumber_daftar if "kehamilan" in p["flags"]),
            "status_total": len(sumber_daftar),
            "episode_periode": len(periode_dm),
            "episode_pulang": len(episode_pulang),
            "jml_readmisi": jml_readmisi,
            "readmisi_pct": readmisi_pct,
            "alos_dm": alos_dm,
            "hba1c_terkontrol": hba1c_terkontrol,
            "hba1c_tinggi": hba1c_tinggi,
            "hba1c_kosong": hba1c_kosong,
        },
        "aktif_rows": aktif_rows,
        "semua_rows": semua_all,
        "bangsal_rows": bangsal_rows,
        "icd_variasi_rows": icd_variasi_rows,
        "bangsal_opsi": bangsal_opsi,
    }
