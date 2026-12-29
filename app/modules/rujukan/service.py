"""Logika analisa SEP & Rujukan BPJS (murni Python, tanpa akses database)."""
from collections import Counter, defaultdict
from datetime import date, timedelta


def normalisasi_faskes(nama: str) -> str:
    """Satukan variasi penamaan faskes seperti 'KREMBUNG - KAB. SIDOARJO' dan 'KREMBUNG'."""
    s = " ".join((nama or "").strip().split())
    if not s:
        return "-"
    # Hapus akhiran wilayah "- KAB. ..." / "- KOTA ..." untuk deduplikasi tampilan
    for sep in (" - KAB.", " - KOTA", " - KAB ", " - KOTA "):
        idx = s.upper().find(sep)
        if idx > 0:
            s = s[:idx].strip()
    return s.upper()


def _kategori_faskes(nama_norm: str) -> str:
    u = nama_norm.upper()
    if any(k in u for k in ("RSUD", "RSU ", "RSI ", "RS ", "RUMAH SAKIT", "SOETOMO", "SOEKANDAR", "NOTOPURO", "MATA MASYARAKAT")):
        return "RS / Rujuk Lanjut"
    if any(k in u for k in ("KLINIK", "BP ", "PUSKESMAS", "PRATAMA", "DR ", "DR.")):
        return "FKTP / Rujuk Balik"
    return "Lainnya / FKTP"


def analisa_rujukan(sep_rows, rujukan_rows, dari: date, sampai: date, filter_kategori: str = ""):
    """Olahan SEP masuk + rujukan keluar BPJS (top faskes, top penyakit, matriks penyakit -> faskes)."""
    # --- 1. SEP Masuk ---
    sep_total = 0
    sep_ranap = 0
    sep_ralan = 0
    per_pengirim = Counter()
    per_diag_masuk = defaultdict(lambda: {"nama": "", "kasus": 0})
    per_poli_masuk = Counter()
    per_bulan = defaultdict(lambda: {"sep": 0, "rujukan": 0})

    for r in sep_rows:
        tgl = r.get("tgl")
        if tgl is None or not (dari <= tgl <= sampai):
            continue
        sep_total += 1
        jns = str(r.get("jns_pelayanan") or "").strip()
        if jns == "1":
            sep_ranap += 1
        else:
            sep_ralan += 1

        bln = f"{tgl.year:04d}-{tgl.month:02d}"
        per_bulan[bln]["sep"] += 1

        ppk = normalisasi_faskes(r.get("nm_ppk_rujukan") or "")
        if ppk != "-":
            per_pengirim[ppk] += 1

        kd = (r.get("diag_awal") or "").strip().upper()
        if kd:
            per_diag_masuk[kd]["kasus"] += 1
            if not per_diag_masuk[kd]["nama"]:
                per_diag_masuk[kd]["nama"] = r.get("nm_diag_awal") or kd

        poli = (r.get("nm_poli_tujuan") or "").strip()
        if poli:
            per_poli_masuk[poli] += 1

    pengirim_rows = [
        {
            "faskes": nm,
            "jumlah": jml,
            "porsi_pct": round(jml / max(1, sep_total) * 100.0, 1),
        }
        for nm, jml in per_pengirim.most_common(20)
    ]

    diag_masuk_rows = [
        {
            "kode": kd,
            "nama": v["nama"],
            "kasus": v["kasus"],
            "porsi_pct": round(v["kasus"] / max(1, sep_total) * 100.0, 1),
        }
        for kd, v in sorted(per_diag_masuk.items(), key=lambda item: -item[1]["kasus"])[:20]
    ]

    poli_masuk_rows = [
        {
            "poli": nm,
            "jumlah": jml,
            "porsi_pct": round(jml / max(1, sep_total) * 100.0, 1),
        }
        for nm, jml in per_poli_masuk.most_common(15)
    ]

    # --- 2. Rujukan Keluar BPJS ---
    ruj_total_all = 0
    ruj_rs = 0
    ruj_fktp = 0
    per_tujuan = defaultdict(lambda: {"jumlah": 0, "kategori": "", "diag": Counter(), "poli": Counter()})
    per_diag_keluar = defaultdict(lambda: {"nama": "", "jumlah": 0, "tujuan": Counter()})
    aliran_diag_faskes = Counter()  # (kode, nama, faskes, kategori) -> jumlah

    for r in rujukan_rows:
        tgl = r.get("tgl")
        if tgl is None or not (dari <= tgl <= sampai):
            continue
        faskes = normalisasi_faskes(r.get("nm_ppk_dirujuk") or "")
        kat = _kategori_faskes(faskes)

        ruj_total_all += 1
        if kat == "RS / Rujuk Lanjut":
            ruj_rs += 1
        else:
            ruj_fktp += 1

        bln = f"{tgl.year:04d}-{tgl.month:02d}"
        per_bulan[bln]["rujukan"] += 1

        if filter_kategori == "rs" and kat != "RS / Rujuk Lanjut":
            continue
        if filter_kategori == "fktp" and kat == "RS / Rujuk Lanjut":
            continue

        kd = (r.get("diag_rujukan") or "-").strip().upper()
        nm_d = (r.get("nama_diag_rujukan") or kd).strip()
        poli = (r.get("nama_poli_rujukan") or "-").strip()

        t = per_tujuan[faskes]
        t["jumlah"] += 1
        t["kategori"] = kat
        t["diag"][kd] += 1
        if poli and poli != "-":
            t["poli"][poli] += 1

        d = per_diag_keluar[kd]
        d["nama"] = nm_d
        d["jumlah"] += 1
        d["tujuan"][faskes] += 1

        aliran_diag_faskes[(kd, nm_d, faskes, kat)] += 1

    ruj_filtered = sum(v["jumlah"] for v in per_tujuan.values())

    tujuan_rows = []
    for nm, v in sorted(per_tujuan.items(), key=lambda item: -item[1]["jumlah"])[:20]:
        top_diag = ", ".join(f"{k} ({c})" for k, c in v["diag"].most_common(3))
        top_poli = v["poli"].most_common(1)[0][0] if v["poli"] else "-"
        tujuan_rows.append({
            "faskes": nm,
            "kategori": v["kategori"],
            "jumlah": v["jumlah"],
            "porsi_pct": round(v["jumlah"] / max(1, ruj_filtered) * 100.0, 1),
            "poli_utama": top_poli,
            "diag_utama": top_diag,
        })

    diag_keluar_rows = []
    for kd, v in sorted(per_diag_keluar.items(), key=lambda item: -item[1]["jumlah"])[:20]:
        tuj_utama, tuj_jml = v["tujuan"].most_common(1)[0]
        diag_keluar_rows.append({
            "kode": kd,
            "nama": v["nama"],
            "jumlah": v["jumlah"],
            "porsi_pct": round(v["jumlah"] / max(1, ruj_filtered) * 100.0, 1),
            "tujuan_utama": tuj_utama,
            "tujuan_jumlah": tuj_jml,
        })

    aliran_rows = [
        {
            "kode": kd,
            "nama": nm,
            "faskes": fk,
            "kategori": kat,
            "jumlah": jml,
        }
        for (kd, nm, fk, kat), jml in aliran_diag_faskes.most_common(40)
    ]

    tren_rows = [
        {"bulan": bln, "sep": v["sep"], "rujukan": v["rujukan"]}
        for bln, v in sorted(per_bulan.items())
    ]

    rasio_rujuk = round(ruj_total_all / max(1, sep_total) * 100.0, 1) if sep_total else 0.0

    return {
        "kpi": {
            "sep_total": sep_total,
            "sep_ralan": sep_ralan,
            "sep_ranap": sep_ranap,
            "ruj_total": ruj_total_all,
            "ruj_rs": ruj_rs,
            "ruj_fktp": ruj_fktp,
            "ruj_filtered": ruj_filtered,
            "rasio_rujuk_pct": rasio_rujuk,
        },
        "tujuan_rows": tujuan_rows,
        "diag_keluar_rows": diag_keluar_rows,
        "aliran_rows": aliran_rows,
        "pengirim_rows": pengirim_rows,
        "diag_masuk_rows": diag_masuk_rows,
        "poli_masuk_rows": poli_masuk_rows,
        "tren_rows": tren_rows,
    }


def analisa_kepatuhan_kontrol(sk_rows, sep_rows, dari: date, sampai: date, grace_hari: int = 7):
    """Hitung berapa surat kontrol yang balik vs tidak balik menggunakan pencocokan O(1) no_surat -> noskdp."""
    noskdp_set = {
        str(r.get("noskdp") or "").strip()
        for r in sep_rows
        if str(r.get("noskdp") or "").strip()
    }
    batas_jatuh_tempo = min(sampai, date.today() - timedelta(days=grace_hari))

    total_jatuh_tempo = 0
    balik = 0
    mendatang = 0
    per_poli = defaultdict(lambda: {"total": 0, "balik": 0})
    per_dokter = defaultdict(lambda: {"total": 0, "balik": 0, "poli": Counter()})

    for r in sk_rows:
        no_surat = str(r.get("no_surat") or "").strip()
        tgl_r = r.get("tgl_rencana")
        if not no_surat or tgl_r is None:
            continue
        if not (dari <= tgl_r <= sampai):
            continue
        if tgl_r > batas_jatuh_tempo:
            mendatang += 1
            continue

        sudah_balik = no_surat in noskdp_set
        total_jatuh_tempo += 1
        if sudah_balik:
            balik += 1

        poli = (r.get("nm_poli_bpjs") or "-").strip() or "-"
        dokter = (r.get("nm_dokter_bpjs") or "-").strip() or "-"

        per_poli[poli]["total"] += 1
        per_dokter[dokter]["total"] += 1
        per_dokter[dokter]["poli"][poli] += 1
        if sudah_balik:
            per_poli[poli]["balik"] += 1
            per_dokter[dokter]["balik"] += 1

    tidak_balik = total_jatuh_tempo - balik
    persen_balik = round(balik / total_jatuh_tempo * 100.0, 1) if total_jatuh_tempo else 0.0

    poli_rows = []
    for nm, v in per_poli.items():
        tb = v["total"] - v["balik"]
        poli_rows.append({
            "poli": nm,
            "total": v["total"],
            "balik": v["balik"],
            "tidak_balik": tb,
            "persen_balik": round(v["balik"] / max(1, v["total"]) * 100.0, 1),
        })
    poli_rows.sort(key=lambda x: (-x["tidak_balik"], -x["total"]))

    dokter_rows = []
    for nm, v in per_dokter.items():
        tb = v["total"] - v["balik"]
        poli_utama = v["poli"].most_common(1)[0][0] if v["poli"] else "-"
        dokter_rows.append({
            "dokter": nm,
            "poli": poli_utama,
            "total": v["total"],
            "balik": v["balik"],
            "tidak_balik": tb,
            "persen_balik": round(v["balik"] / max(1, v["total"]) * 100.0, 1),
        })
    dokter_rows.sort(key=lambda x: (-x["tidak_balik"], -x["total"]))

    return {
        "kontrol_kpi": {
            "batas_jatuh_tempo": batas_jatuh_tempo,
            "grace_hari": grace_hari,
            "total": total_jatuh_tempo,
            "balik": balik,
            "tidak_balik": tidak_balik,
            "persen_balik": persen_balik,
            "mendatang": mendatang,
        },
        "kontrol_poli_rows": poli_rows[:20],
        "kontrol_dokter_rows": dokter_rows[:20],
    }


def analisa_petugas_sep(sep_rows, audit_rows, dari: date, sampai: date):
    """Rekap petugas yang paling banyak cetak, edit, dan hapus SEP (tampilkan Nama + NIK bila tersedia)."""
    per_user = defaultdict(lambda: {"nama": "", "cetak_sep": 0, "cetak_log": 0, "edit": 0, "hapus": 0})
    kolom_user_lama = bool(sep_rows) and ("user" not in sep_rows[0])

    # Cetak SEP dari tabel bridging_sep.user
    for r in sep_rows:
        tgl = r.get("tgl")
        if tgl is None or not (dari <= tgl <= sampai):
            continue
        u = str(r.get("user") or "").strip() or "-"
        nm = str(r.get("nama_petugas") or "").strip()
        per_user[u]["cetak_sep"] += 1
        if nm and not per_user[u]["nama"]:
            per_user[u]["nama"] = nm

    # Edit / hapus / cetak dari trackersql (tanpa menyimpan SQL mentah)
    for r in (audit_rows or ()):
        tgl = r.get("tgl")
        if tgl is None or not (dari <= tgl <= sampai):
            continue
        u = str(r.get("usere") or "").strip() or "-"
        nm = str(r.get("nama_petugas") or "").strip()
        aksi = str(r.get("aksi") or "").strip()
        if nm and not per_user[u]["nama"]:
            per_user[u]["nama"] = nm
        if aksi == "cetak":
            per_user[u]["cetak_log"] += 1
        elif aksi == "edit":
            per_user[u]["edit"] += 1
        elif aksi == "hapus":
            per_user[u]["hapus"] += 1

    rows = []
    total_cetak = total_edit = total_hapus = 0
    for u, v in per_user.items():
        cetak = v["cetak_sep"] if v["cetak_sep"] > 0 else v["cetak_log"]
        edit = v["edit"]
        hapus = v["hapus"]
        total_cetak += cetak
        total_edit += edit
        total_hapus += hapus
        rasio_ubah = round((edit + hapus) / max(1, cetak) * 100.0, 1) if cetak > 0 else (100.0 if (edit + hapus) > 0 else 0.0)
        nama_tampil = v["nama"] or u
        rows.append({
            "user": u,
            "nama": nama_tampil,
            "cetak": cetak,
            "edit": edit,
            "hapus": hapus,
            "total_aksi": cetak + edit + hapus,
            "rasio_ubah_pct": rasio_ubah,
        })
    rows.sort(key=lambda x: (-(x["hapus"] + x["edit"]), -x["cetak"], x["nama"]))

    top_cetak = sorted(rows, key=lambda x: (-x["cetak"], x["nama"]))[:10]
    top_edit = sorted([r for r in rows if r["edit"] > 0], key=lambda x: (-x["edit"], x["nama"]))[:10]
    top_hapus = sorted([r for r in rows if r["hapus"] > 0], key=lambda x: (-x["hapus"], x["nama"]))[:10]

    return {
        "petugas_kpi": {
            "total_cetak": total_cetak,
            "total_edit": total_edit,
            "total_hapus": total_hapus,
            "jml_petugas": len(rows),
            "perlu_refresh_etl": kolom_user_lama,
        },
        "petugas_rows": rows,
        "petugas_top_cetak": top_cetak,
        "petugas_top_edit": top_edit,
        "petugas_top_hapus": top_hapus,
    }
