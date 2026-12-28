from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP


def _dec(val) -> Decimal:
    try:
        if val is None or val == "":
            return Decimal("0")
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def _rp(val: Decimal) -> int:
    return int(val.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def status_stok_master(stok: float, stok_min):
    """BR01: bedakan negatif (anomali), nol (kosong), menipis, normal, dan minimum unknown."""
    if stok < 0:
        return "Anomali"
    if stok == 0:
        return "Kosong"
    if stok_min is None:
        return "Unknown"
    sm = float(stok_min)
    if sm > 0 and stok < sm:
        return "Menipis"
    return "Normal"


def _indeks_ketepatan(jml_pesan: float, jml_terima: float, ada_terima: bool):
    """Rumus resmi verifikasi penerimaan SIMRS Khanza (panduan hal. 28)."""
    if not ada_terima or jml_terima <= 0:
        return ("Tidak ada", 0)
    if abs(jml_terima - jml_pesan) < 1e-6:
        return ("Tepat", 2)
    if jml_terima > jml_pesan:
        return ("Lebih", 1)
    return ("Kurang", 1)


def analisa_farmasi(
    stok_rows,
    batch_rows,
    verif_rows,
    opname_rows,
    gerak_rows,
    hari_ini: date | None = None,
    batas_ed_hari: int = 90,
    batas_dead_hari: int = 90,
):
    """Analisa pengendalian stok, FEFO, ketepatan supplier, opname, dan dead stock."""
    hari_ini = hari_ini or date.today()

    # 1. Darurat Stok (BR01) & Nilai Persediaan Decimal (BR05)
    darurat = []
    jml_min_kosong = 0
    jml_anomali = 0
    jml_kosong = 0
    nilai_aset = Decimal("0")
    for r in stok_rows:
        stok_raw = r.get("stok")
        stok = float(stok_raw or 0.0)
        stok_min_raw = r.get("stok_min")
        stok_min = None if stok_min_raw is None else float(stok_min_raw)
        h_beli = _dec(r.get("h_beli"))
        if stok_min is None:
            jml_min_kosong += 1
        st_label = status_stok_master(stok, stok_min)

        if stok > 0:
            nilai_aset += _dec(stok) * h_beli
        if st_label == "Anomali":
            jml_anomali += 1
        elif st_label == "Kosong":
            jml_kosong += 1

        if st_label in ("Anomali", "Kosong", "Menipis"):
            # Shortage hanya dihitung jika minimum valid (bukan None)
            if stok_min is not None and stok_min > 0:
                kekurangan = max(0.0, stok_min - max(0.0, stok))
            else:
                kekurangan = None if stok_min is None else 0.0
            nilai_kurang = None if kekurangan is None else _rp(_dec(kekurangan) * h_beli)
            darurat.append({
                "kode_brng": r["kode_brng"],
                "nama_brng": r["nama_brng"],
                "stok": round(stok, 1),
                "stok_min": None if stok_min is None else round(stok_min, 1),
                "kekurangan": None if kekurangan is None else round(kekurangan, 1),
                "nilai_kurang": nilai_kurang,
                "status_stok": st_label,
            })
    urutan_st = {"Anomali": 0, "Kosong": 1, "Menipis": 2}
    darurat.sort(key=lambda x: (urutan_st.get(x["status_stok"], 9), -(x["kekurangan"] or 0), x["nama_brng"]))

    # 2. Kedaluwarsa Batch / FEFO (BR02: pisahkan Lewat ED, ED Hari Ini, Akan ED; abaikan sisa <= 0)
    fefo = []
    jml_tanpa_ed = 0
    jml_lewat_ed = 0
    jml_ed_hari_ini = 0
    nilai_ed_kritis = Decimal("0")
    for r in batch_rows:
        tgl_ed = r.get("tgl_kadaluarsa")
        sisa = float(r.get("sisa") or 0.0)
        h_beli = _dec(r.get("h_beli"))
        if sisa <= 0:
            continue
        if not isinstance(tgl_ed, date):
            jml_tanpa_ed += 1
            continue
        sisa_hari = (tgl_ed - hari_ini).days
        if sisa_hari <= batas_ed_hari:
            if sisa_hari < 0:
                status_ed = "Lewat ED"
                jml_lewat_ed += 1
            elif sisa_hari == 0:
                status_ed = "ED Hari Ini"
                jml_ed_hari_ini += 1
            else:
                status_ed = "Akan ED"
            nilai = _dec(sisa) * h_beli
            nilai_ed_kritis += nilai
            fefo.append({
                "kode_brng": r["kode_brng"],
                "nama_brng": r["nama_brng"],
                "no_batch": r.get("no_batch") or "-",
                "no_faktur": r.get("no_faktur") or "-",
                "tgl_kadaluarsa": tgl_ed,
                "sisa_hari": sisa_hari,
                "sisa": round(sisa, 1),
                "nilai": _rp(nilai),
                "status_ed": status_ed,
            })
    fefo.sort(key=lambda x: (x["sisa_hari"], -x["nilai"]))

    # 3. Verifikasi Ketepatan Kirim & Lead Time Supplier
    sup = defaultdict(lambda: {
        "nama": "",
        "item": 0,
        "skor": 0,
        "tepat": 0,
        "kurang": 0,
        "lebih": 0,
        "kosong": 0,
        "sp_set": set(),
        "lead_list": [],
    })
    for r in verif_rows:
        kd = r.get("kode_suplier") or "-"
        g = sup[kd]
        g["nama"] = r.get("nama_suplier") or kd
        g["sp_set"].add(r.get("no_pemesanan") or "")
        ada_terima = r.get("tgl_terima") is not None
        status_item, idx = _indeks_ketepatan(
            float(r.get("jml_pesan") or 0.0),
            float(r.get("jml_terima") or 0.0),
            ada_terima,
        )
        g["item"] += 1
        g["skor"] += idx
        if status_item == "Tepat":
            g["tepat"] += 1
        elif status_item == "Kurang":
            g["kurang"] += 1
        elif status_item == "Lebih":
            g["lebih"] += 1
        else:
            g["kosong"] += 1
        if ada_terima and r.get("tgl_sp") is not None:
            lead = (r["tgl_terima"] - r["tgl_sp"]).days
            if lead >= 0:
                g["lead_list"].append(lead)

    supplier_rows = []
    total_item_sp = 0
    total_skor_sp = 0
    for kd, g in sup.items():
        if g["item"] == 0:
            continue
        ketepatan = round(g["skor"] / (g["item"] * 2) * 100.0, 1)
        lead_rata = round(sum(g["lead_list"]) / len(g["lead_list"]), 1) if g["lead_list"] else None
        total_item_sp += g["item"]
        total_skor_sp += g["skor"]
        supplier_rows.append({
            "kode_suplier": kd,
            "nama_suplier": g["nama"],
            "jml_sp": len(g["sp_set"]),
            "jml_item": g["item"],
            "tepat": g["tepat"],
            "kurang": g["kurang"],
            "lebih": g["lebih"],
            "kosong": g["kosong"],
            "ketepatan_pct": ketepatan,
            "lead_rata": lead_rata,
        })
    supplier_rows.sort(key=lambda x: (x["ketepatan_pct"], -x["jml_item"]))
    ketepatan_rs = round(total_skor_sp / (total_item_sp * 2) * 100.0, 1) if total_item_sp > 0 else None

    # 4. Selisih Stok Opname (Hilang & Lebih Rp)
    total_hilang = 0.0
    total_lebih = 0.0
    opname_list = []
    for r in opname_rows:
        nh = float(r.get("nomihilang") or 0.0)
        nl = float(r.get("nomilebih") or 0.0)
        total_hilang += nh
        total_lebih += nl
        opname_list.append({
            "tanggal": r.get("tanggal"),
            "kode_brng": r["kode_brng"],
            "nama_brng": r["nama_brng"],
            "kd_bangsal": r.get("kd_bangsal") or "-",
            "selisih": round(float(r.get("selisih") or 0.0), 1),
            "nomihilang": round(nh),
            "nomilebih": round(nl),
        })
    opname_list.sort(key=lambda x: (x["nomihilang"], x["nomilebih"]), reverse=True)

    # 5. Dead Stock / Tidak Bergerak (> batas_dead_hari tanpa transaksi selain Opname)
    gerak_map = {r["kode_brng"]: r.get("tgl_terakhir") for r in gerak_rows}
    dead_stock = []
    nilai_dead = 0.0
    for r in stok_rows:
        stok = float(r["stok"] or 0.0)
        if stok <= 0:
            continue
        kd = r["kode_brng"]
        tgl_akhir = gerak_map.get(kd)
        hari_diam = (hari_ini - tgl_akhir).days if tgl_akhir is not None else None
        if tgl_akhir is None or (hari_diam is not None and hari_diam >= batas_dead_hari):
            nilai = stok * float(r["h_beli"] or 0.0)
            nilai_dead += nilai
            dead_stock.append({
                "kode_brng": kd,
                "nama_brng": r["nama_brng"],
                "stok": round(stok, 1),
                "tgl_terakhir": tgl_akhir,
                "hari_diam": hari_diam,
                "nilai": round(nilai),
            })
    dead_stock.sort(key=lambda x: (x["nilai"], x["hari_diam"] or 9999), reverse=True)

    return {
        "kpi": {
            "jml_darurat": len(darurat),
            "jml_min_kosong": jml_min_kosong,
            "jml_anomali": jml_anomali,
            "jml_kosong": jml_kosong,
            "jml_fefo": len(fefo),
            "jml_tanpa_ed": jml_tanpa_ed,
            "jml_lewat_ed": jml_lewat_ed,
            "jml_ed_hari_ini": jml_ed_hari_ini,
            "nilai_ed_kritis": _rp(nilai_ed_kritis),
            "ketepatan_rs": ketepatan_rs,
            "total_hilang": round(total_hilang),
            "total_lebih": round(total_lebih),
            "jml_dead": len(dead_stock),
            "nilai_dead": round(nilai_dead),
            "nilai_aset": _rp(nilai_aset),
        },
        "darurat": darurat,
        "fefo": fefo,
        "supplier_rows": supplier_rows,
        "opname_list": opname_list,
        "dead_stock": dead_stock,
    }


def ringkas_stok_depo(depo_rows):
    """Rekap stok, jumlah item kosong, dan nilai persediaan per depo/bangsal."""
    grup = defaultdict(lambda: {"nm_bangsal": "", "item": 0, "kosong": 0, "nilai": 0.0})
    for r in depo_rows:
        kd = r.get("kd_bangsal") or "-"
        g = grup[kd]
        g["nm_bangsal"] = r.get("nm_bangsal") or kd
        stok = float(r.get("stok") or 0.0)
        h_beli = float(r.get("h_beli") or 0.0)
        g["item"] += 1
        if stok <= 0:
            g["kosong"] += 1
        else:
            g["nilai"] += stok * h_beli
    hasil = [
        {
            "kd_bangsal": kd,
            "nm_bangsal": g["nm_bangsal"],
            "jml_item": g["item"],
            "item_kosong": g["kosong"],
            "nilai_stok": round(g["nilai"]),
        }
        for kd, g in grup.items()
    ]
    hasil.sort(key=lambda x: (x["item_kosong"], x["nilai_stok"]), reverse=True)
    return hasil


def analisa_abc_moving(pakai_rows, batas_fast_qty: float = 100.0):
    """Klasifikasi ABC (nilai kumulatif A <= 80%, B <= 95%, C > 95%) dan Fast/Slow moving."""
    grup = defaultdict(lambda: {"nama": "", "jml": 0.0, "nilai": 0.0})
    for r in pakai_rows:
        kd = r.get("kode_brng") or ""
        if not kd:
            continue
        g = grup[kd]
        g["nama"] = r.get("nama_brng") or kd
        g["jml"] += float(r.get("jml") or 0.0)
        g["nilai"] += float(r.get("nilai") or 0.0)

    urut = sorted(grup.items(), key=lambda kv: kv[1]["nilai"], reverse=True)
    total_nilai = sum(g["nilai"] for _, g in urut)
    if total_nilai <= 0:
        return []

    kumulatif = 0.0
    hasil = []
    for idx, (kd, g) in enumerate(urut):
        porsi = g["nilai"] / total_nilai * 100.0
        kumulatif += porsi
        if idx == 0 or kumulatif <= 80.0:
            kelas = "A"
        elif kumulatif <= 95.0:
            kelas = "B"
        else:
            kelas = "C"
        kecepatan = "Fast" if g["jml"] >= batas_fast_qty else "Slow"
        hasil.append({
            "kode_brng": kd,
            "nama_brng": g["nama"],
            "jml": round(g["jml"], 1),
            "nilai": round(g["nilai"]),
            "porsi_pct": round(porsi, 1),
            "kumulatif_pct": round(kumulatif, 1),
            "kelas_abc": kelas,
            "kecepatan": kecepatan,
        })
    return hasil


NARKO_KEYS = ("narkotika", "psikotropika", "prekursor")


def filter_narkotika(stok_rows):
    """Filter obat golongan Narkotika / Psikotropika / Prekursor untuk pemantauan ketat."""
    hasil = []
    label = {
        "Anomali": "Anomali", "Kosong": "Kosong", "Menipis": "Di bawah minimal",
        "Unknown": "Minimum belum diatur", "Normal": "Aman",
    }
    for r in stok_rows:
        gol = (r.get("golongan") or "").strip()
        if not any(k in gol.lower() for k in NARKO_KEYS):
            continue
        stok = float(r.get("stok") or 0.0)
        stok_min = None if r.get("stok_min") is None else float(r["stok_min"])
        h_beli = float(r.get("h_beli") or 0.0)
        status = status_stok_master(stok, stok_min)
        st = label[status]
        hasil.append({
            "kode_brng": r["kode_brng"],
            "nama_brng": r["nama_brng"],
            "golongan": gol,
            "stok": round(stok, 1),
            "stok_min": None if stok_min is None else round(stok_min, 1),
            "nilai": round(stok * h_beli),
            "status_stok": st,
        })
    urutan = {nama: i for i, nama in enumerate(label.values())}
    hasil.sort(key=lambda x: (urutan[x["status_stok"]], x["nama_brng"]))
    return hasil


def lihat_depo(data, depo="", letak="", cari=""):
    """Saldo terfilter per obat. Batch hanya tersedia pada tingkat barang."""
    from collections import Counter

    lokasi = defaultdict(list)
    batch = defaultdict(list)
    masuk = defaultdict(Counter)
    for r in data["stok_depo"]:
        lokasi[r["kode_brng"]].append(r)
    for r in data["batch"]:
        batch[r["kode_brng"]].append(r)
    for r in data.get("penerimaan") or []:
        if not depo or r["kd_bangsal"] == depo:
            masuk[r["kode_brng"]].update({k: r[k] for k in ("total", "lengkap", "tanpa_batch", "tanpa_ed")})

    obat, pilihan = [], set()
    penulisan = Counter((m.get("letak_barang") or "").strip() for m in data["stok"])
    label = {}
    for nama, _ in penulisan.most_common():
        label.setdefault(nama.casefold(), nama)
    distribusi, mutu = Counter(), Counter()
    q = cari.strip().casefold()
    for m in data["stok"]:
        kode = m["kode_brng"]
        tempat = (m.get("letak_barang") or "").strip()
        if tempat in ("", "-", ".", "0"):
            tempat = "-"
        tempat = label.get(tempat.casefold(), tempat)
        pilihan.add(tempat)
        if letak and tempat.casefold() != letak.casefold():
            continue
        if q and q not in (kode + " " + m["nama_brng"]).casefold():
            continue
        detail = lokasi[kode]
        cocok = [r for r in detail if not depo or r["kd_bangsal"] == depo]
        if depo and not cocok:
            continue
        saldo = sum(r["stok"] for r in cocok) if cocok else None
        distribusi[tempat] += 1
        mutu.update(masuk[kode])
        obat.append(dict(kode_brng=kode, nama_brng=m["nama_brng"], satuan=m.get("satuan", ""),
                         tempat=tempat, saldo=saldo, lokasi=detail, sesuai=cocok,
                         batch=sorted(batch[kode], key=lambda b: b["tgl_kadaluarsa"] or date.max),
                         masuk=masuk[kode]))
    obat.sort(key=lambda r: (r["nama_brng"].casefold(), r["kode_brng"]))
    gagal = {e["table"] for e in data.get("etl_errors", [])}
    return dict(obat=obat, pilihan=sorted(pilihan, key=str.casefold), distribusi=distribusi.most_common(5),
                tanpa=distribusi["-"], kosong=sum(r["saldo"] == 0 for r in obat),
                total_masuk=mutu["total"], lengkap=mutu["lengkap"], mutu=mutu,
                ada_mutu=data.get("penerimaan") is not None and "penerimaan" not in gagal,
                ada_batch="batch" not in gagal and data.get("batch_tersedia", True),
                ada_letak=all("letak_barang" in m for m in data["stok"]))


def analisa_hpp(hpp_stok_rows, hpp_beli_rows, periode: str = "", cari: str = ""):
    """Hitung HPP Farmasi dengan rumus baku: Persediaan Awal + Pembelian - Persediaan Akhir."""
    periodes = sorted(
        {str(r.get("periode") or "").strip() for r in (hpp_stok_rows or []) if r.get("periode")}
        | {str(r.get("periode") or "").strip() for r in (hpp_beli_rows or []) if r.get("periode")},
        reverse=True,
    )
    if not periodes:
        return {
            "periode": "",
            "periode_list": [],
            "ringkas": {
                "stok_awal_rp": 0,
                "pembelian_rp": 0,
                "stok_akhir_rp": 0,
                "total_hpp_rp": 0,
                "jml_item": 0,
            },
            "rows": [],
        }

    aktif = periode if periode in periodes else periodes[0]

    # Simpan saldo awal & akhir per (kode_brng, kd_bangsal) dulu agar antar depo tidak saling menimpa.
    per_item = defaultdict(lambda: {
        "nama_brng": "",
        "stok_awal_qty": Decimal("0"),
        "stok_awal_rp": Decimal("0"),
        "stok_akhir_qty": Decimal("0"),
        "stok_akhir_rp": Decimal("0"),
        "qty_beli": Decimal("0"),
        "nilai_beli_rp": Decimal("0"),
        "depo_set": set(),
    })

    for r in hpp_stok_rows or []:
        if str(r.get("periode") or "").strip() != aktif:
            continue
        kd = str(r.get("kode_brng") or "").strip()
        if not kd:
            continue
        g = per_item[kd]
        if not g["nama_brng"]:
            g["nama_brng"] = str(r.get("nama_brng") or kd)
        h_beli = _dec(r.get("h_beli"))
        s_awal = _dec(r.get("stok_awal"))
        s_akhir = _dec(r.get("stok_akhir"))
        g["stok_awal_qty"] += s_awal
        g["stok_awal_rp"] += s_awal * h_beli
        g["stok_akhir_qty"] += s_akhir
        g["stok_akhir_rp"] += s_akhir * h_beli
        g["depo_set"].add(str(r.get("kd_bangsal") or "-"))

    for r in hpp_beli_rows or []:
        if str(r.get("periode") or "").strip() != aktif:
            continue
        kd = str(r.get("kode_brng") or "").strip()
        if not kd:
            continue
        g = per_item[kd]
        if not g["nama_brng"]:
            g["nama_brng"] = str(r.get("nama_brng") or kd)
        g["qty_beli"] += _dec(r.get("qty_beli"))
        g["nilai_beli_rp"] += _dec(r.get("nilai_beli"))

    tot_awal = sum((g["stok_awal_rp"] for g in per_item.values()), Decimal("0"))
    tot_beli = sum((g["nilai_beli_rp"] for g in per_item.values()), Decimal("0"))
    tot_akhir = sum((g["stok_akhir_rp"] for g in per_item.values()), Decimal("0"))
    tot_hpp = tot_awal + tot_beli - tot_akhir

    q = (cari or "").strip().casefold()
    rows = []
    for kd, g in per_item.items():
        if q and q not in (kd + " " + g["nama_brng"]).casefold():
            continue
        hpp_item = g["stok_awal_rp"] + g["nilai_beli_rp"] - g["stok_akhir_rp"]
        porsi = float((hpp_item / tot_hpp) * Decimal("100")) if tot_hpp != 0 else 0.0
        rows.append({
            "kode_brng": kd,
            "nama_brng": g["nama_brng"],
            "stok_awal_qty": round(float(g["stok_awal_qty"]), 1),
            "stok_awal_rp": _rp(g["stok_awal_rp"]),
            "qty_beli": round(float(g["qty_beli"]), 1),
            "nilai_beli_rp": _rp(g["nilai_beli_rp"]),
            "stok_akhir_qty": round(float(g["stok_akhir_qty"]), 1),
            "stok_akhir_rp": _rp(g["stok_akhir_rp"]),
            "hpp_rp": _rp(hpp_item),
            "porsi_pct": round(porsi, 2),
            "jml_depo": len(g["depo_set"]),
        })

    rows.sort(key=lambda x: (x["hpp_rp"], x["nilai_beli_rp"]), reverse=True)
    return {
        "periode": aktif,
        "periode_list": periodes,
        "ringkas": {
            "stok_awal_rp": _rp(tot_awal),
            "pembelian_rp": _rp(tot_beli),
            "stok_akhir_rp": _rp(tot_akhir),
            "total_hpp_rp": _rp(tot_hpp),
            "jml_item": len(per_item),
        },
        "rows": rows,
    }


SUMBER_KELUAR_MAP = {
    "jual": ("penjualan",),
    "klinis": ("pemberian obat", "resep pulang"),
    "gabungan": ("penjualan", "pemberian obat", "resep pulang"),
}


def analisa_stagnant(
    depo_rows,
    kartu_rows,
    sumber_keluar: str = "gabungan",
    depo: str = "",
    cari: str = "",
):
    """Deteksi Stagnant Stock: sisa persediaan > total mutasi keluar 90 hari."""
    sumber = sumber_keluar if sumber_keluar in SUMBER_KELUAR_MAP else "gabungan"
    jenis_valid = set(SUMBER_KELUAR_MAP[sumber])

    depo_map = {}
    stok_item = defaultdict(lambda: {
        "nama_brng": "",
        "stok": Decimal("0"),
        "h_beli": Decimal("0"),
        "sebaran": defaultdict(Decimal),
    })

    for r in depo_rows or []:
        kd_bg = str(r.get("kd_bangsal") or "-").strip()
        nm_bg = str(r.get("nm_bangsal") or kd_bg).strip()
        depo_map[kd_bg] = nm_bg
        if depo and kd_bg != depo:
            continue
        kd = str(r.get("kode_brng") or "").strip()
        if not kd:
            continue
        stok = _dec(r.get("stok"))
        h_beli = _dec(r.get("h_beli"))
        g = stok_item[kd]
        if not g["nama_brng"]:
            g["nama_brng"] = str(r.get("nama_brng") or kd)
        if h_beli > 0:
            g["h_beli"] = h_beli
        g["stok"] += stok
        if stok > 0:
            g["sebaran"][nm_bg] += stok

    keluar_item = defaultdict(Decimal)
    for r in kartu_rows or []:
        kd_bg = str(r.get("kd_bangsal") or "-").strip()
        if depo and kd_bg != depo:
            continue
        jenis = str(r.get("jenis") or "").strip().casefold()
        if jenis not in jenis_valid:
            continue
        kd = str(r.get("kode_brng") or "").strip()
        if not kd:
            continue
        keluar_item[kd] += _dec(r.get("keluar"))

    q = (cari or "").strip().casefold()
    rows = []
    total_mandek = Decimal("0")
    jml_tanpa_keluar = 0
    total_qty_stagnan = Decimal("0")

    for kd, g in stok_item.items():
        sisa = g["stok"]
        if sisa <= 0:
            continue
        keluar = keluar_item.get(kd, Decimal("0"))
        if sisa <= keluar:
            continue
        if q and q not in (kd + " " + g["nama_brng"]).casefold():
            continue
        nilai = sisa * g["h_beli"]
        total_mandek += nilai
        total_qty_stagnan += sisa
        if keluar <= 0:
            jml_tanpa_keluar += 1
            rasio = None
        else:
            rasio = round(float(sisa / keluar), 2)
        sebaran_list = sorted(
            ((nm, round(float(qty), 1)) for nm, qty in g["sebaran"].items()),
            key=lambda x: x[1],
            reverse=True,
        )
        rows.append({
            "kode_brng": kd,
            "nama_brng": g["nama_brng"],
            "sisa_stok": round(float(sisa), 1),
            "keluar_90": round(float(keluar), 1),
            "rasio": rasio,
            "h_beli_rp": _rp(g["h_beli"]),
            "nilai_mandek_rp": _rp(nilai),
            "sebaran": sebaran_list,
            "sebaran_teks": "; ".join(f"{nm}: {qty:g}" for nm, qty in sebaran_list),
        })

    rows.sort(key=lambda x: (x["nilai_mandek_rp"], x["sisa_stok"]), reverse=True)
    depo_list = sorted(depo_map.items(), key=lambda x: x[1].casefold())
    return {
        "sumber_keluar": sumber,
        "depo": depo,
        "depo_list": depo_list,
        "ringkas": {
            "jml_stagnan": len(rows),
            "jml_tanpa_keluar": jml_tanpa_keluar,
            "total_mandek_rp": _rp(total_mandek),
            "total_stok_stagnan": round(float(total_qty_stagnan), 1),
        },
        "rows": rows,
    }
