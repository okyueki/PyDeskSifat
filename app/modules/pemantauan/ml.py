from collections import Counter, defaultdict
from datetime import datetime
from math import log1p, sqrt
from statistics import median

NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
FITUR_NAMA = (
    "temuan",
    "rasio_temuan",
    "hari_temuan",
    "rasio_malam",
    "rasio_hapus",
    "rasio_ubah",
    "tabel_unik",
    "lonjakan_harian",
)

try:
    import numpy as np
    from sklearn.ensemble import IsolationForest
    from sklearn.preprocessing import RobustScaler

    SKLEARN_TERSEDIA = True
except Exception:
    SKLEARN_TERSEDIA = False


def _is_malam(waktu):
    return waktu is not None and (waktu.hour >= 22 or waktu.hour < 5)


def _norm_0_100(nilai):
    if not nilai:
        return []
    lo, hi = min(nilai), max(nilai)
    if hi - lo < 1e-9:
        return [0.0 for _ in nilai]
    return [round((v - lo) / (hi - lo) * 100.0, 1) for v in nilai]


def _skor_anomali_mad(vektor_list):
    """Fallback statistik (Robust MAD Z-score) bila scikit-learn belum terpasang atau data < 5."""
    n = len(vektor_list)
    if n == 0:
        return [], []
    if n == 1:
        return [0.0], [False]

    d = len(vektor_list[0])
    med = []
    mad = []
    for j in range(d):
        kol = [v[j] for v in vektor_list]
        m = median(kol)
        dev = [abs(x - m) for x in kol]
        s = median(dev)
        if s < 1e-9:
            rata = sum(kol) / n
            s = sqrt(sum((x - rata) ** 2 for x in kol) / n)
        med.append(m)
        mad.append(s if s > 1e-9 else 1.0)

    raw = []
    for v in vektor_list:
        z_list = [max(0.0, (v[j] - med[j]) / (1.4826 * mad[j])) for j in range(d)]
        # Gabung rata-rata + puncak supaya lonjakan di satu dimensi tetap terlihat
        raw.append(0.5 * (sum(z_list) / d) + 0.5 * max(z_list))

    skor = _norm_0_100(raw)
    label = [s >= 65.0 and r >= 2.0 for s, r in zip(skor, raw)]
    return skor, label


def _skor_anomali_isolation_forest(vektor_list):
    X = np.asarray(vektor_list, dtype=float)
    X_scaled = RobustScaler().fit_transform(X)
    n = len(vektor_list)
    contamination = min(0.25, max(0.05, 2.0 / n))
    model = IsolationForest(
        n_estimators=200,
        contamination=contamination,
        random_state=42,
    )
    preds = model.fit_predict(X_scaled)
    # Semakin kecil decision_function -> semakin anomali
    raw = (-model.decision_function(X_scaled)).tolist()
    skor = _norm_0_100(raw)
    label = [bool(p == -1) for p in preds]
    return skor, label


def _alasan_deteksi(r, fitur, is_anomali):
    alasan = []
    if is_anomali:
        alasan.append("Pola menyimpang (ML)")
    if fitur["rasio_temuan"] >= 0.7 and r["temuan"] >= 2:
        alasan.append(f"Rasio tinggi ({r['persen']}%)")
    if r["aksi_hapus"] > 0:
        alasan.append(f"Aksi hapus ({r['aksi_hapus']}x)")
    if fitur["rasio_malam"] >= 0.4 and r["temuan"] >= 1:
        alasan.append(f"Dini hari/malam ({round(fitur['rasio_malam'] * 100)}%)")
    if fitur["lonjakan_harian"] >= 10:
        alasan.append(f"Lonjakan {int(fitur['lonjakan_harian'])}x/hari")
    if fitur["tabel_unik"] >= 4:
        alasan.append(f"Akses {int(fitur['tabel_unik'])} tabel")
    if r["hari"] >= 4:
        alasan.append(f"Berulang {r['hari']} hari")
    if not alasan:
        alasan.append("Pola wajar")
    return alasan


def _hitung_heatmap(temuan):
    sel = Counter()
    for t in temuan:
        w = t.get("waktu")
        if w is None:
            continue
        sel[(w.hour, w.weekday())] += 1
    data = []
    maks = 0
    for hari in range(7):
        for jam in range(24):
            val = sel.get((jam, hari), 0)
            if val > maks:
                maks = val
            data.append([jam, hari, val])
    return {"data": data, "max": maks, "hari": NAMA_HARI}


def analisa_ml(rekap, temuan, min_samples_iforest=5):
    """Perkaya rekap petugas dengan deteksi anomali ML, skor risiko, alasan, heatmap & scatter."""
    heatmap = _hitung_heatmap(temuan)
    if not rekap:
        return [], {
            "model": "Tidak ada data",
            "jml_anomali": 0,
            "risiko_tinggi": 0,
            "risiko_sedang": 0,
            "risiko_rendah": 0,
            "skor_rata": 0.0,
        }, heatmap, []

    detail_nik = defaultdict(lambda: {
        "malam": 0,
        "ubah": 0,
        "hapus": 0,
        "tabel": set(),
        "per_hari": Counter(),
    })
    for t in temuan:
        nik = t.get("nik") or ""
        d = detail_nik[nik]
        w = t.get("waktu")
        if _is_malam(w):
            d["malam"] += 1
        aksi = t.get("aksi") or ""
        if aksi == "Ganti":
            d["ubah"] += 1
        elif aksi == "Hapus":
            d["hapus"] += 1
        tabel = t.get("tabel") or ""
        if tabel:
            d["tabel"].add(tabel)
        if w is not None:
            d["per_hari"][w.date()] += 1

    fitur_dicts = []
    vektor_list = []
    for r in rekap:
        d = detail_nik[r["nik"]]
        jml = max(1, r["temuan"])
        fd = {
            "temuan": float(r["temuan"]),
            "rasio_temuan": r["temuan"] / max(1, r["total"]),
            "hari_temuan": float(r["hari"]),
            "rasio_malam": d["malam"] / jml,
            "rasio_hapus": d["hapus"] / jml,
            "rasio_ubah": d["ubah"] / jml,
            "tabel_unik": float(len(d["tabel"])),
            "lonjakan_harian": float(max(d["per_hari"].values())) if d["per_hari"] else 0.0,
        }
        fitur_dicts.append(fd)
        vektor_list.append([
            log1p(fd["temuan"]),
            fd["rasio_temuan"],
            log1p(fd["hari_temuan"]),
            fd["rasio_malam"],
            fd["rasio_hapus"],
            fd["rasio_ubah"],
            log1p(fd["tabel_unik"]),
            log1p(fd["lonjakan_harian"]),
        ])

    pakai_iforest = SKLEARN_TERSEDIA and len(rekap) >= min_samples_iforest
    if pakai_iforest:
        skor_anomali, label_anomali = _skor_anomali_isolation_forest(vektor_list)
        nama_model = "Isolation Forest (scikit-learn)"
    else:
        skor_anomali, label_anomali = _skor_anomali_mad(vektor_list)
        nama_model = (
            "Robust MAD Z-Score (sampel < 5)"
            if SKLEARN_TERSEDIA
            else "Robust MAD Z-Score (scikit-learn belum terpasang)"
        )

    maks_temuan_log = max(log1p(fd["temuan"]) for fd in fitur_dicts) or 1.0
    hasil = []
    scatter = []
    cnt_tinggi = cnt_sedang = cnt_rendah = 0

    for r, fd, sa, is_an in zip(rekap, fitur_dicts, skor_anomali, label_anomali):
        vol_score = (log1p(fd["temuan"]) / maks_temuan_log) * 100.0
        rasio_score = fd["rasio_temuan"] * 100.0
        sens_score = min(
            100.0,
            fd["rasio_hapus"] * 60.0
            + fd["rasio_malam"] * 30.0
            + fd["rasio_ubah"] * 15.0
            + min(15.0, fd["tabel_unik"] * 3.0),
        )
        skor_risiko = round(
            min(100.0, 0.40 * sa + 0.20 * vol_score + 0.15 * rasio_score + 0.25 * sens_score),
            1,
        )
        if skor_risiko >= 70.0 or (is_an and r["aksi_hapus"] > 0):
            level = "Tinggi"
            cnt_tinggi += 1
        elif skor_risiko >= 40.0 or is_an:
            level = "Sedang"
            cnt_sedang += 1
        else:
            level = "Rendah"
            cnt_rendah += 1

        alasan = _alasan_deteksi(r, fd, is_an)
        item = {
            **r,
            "skor_anomali": sa,
            "is_anomali": is_an,
            "skor_risiko": skor_risiko,
            "level_risiko": level,
            "malam_pct": round(fd["rasio_malam"] * 100),
            "tabel_unik": int(fd["tabel_unik"]),
            "lonjakan_harian": int(fd["lonjakan_harian"]),
            "alasan_ml": alasan,
        }
        hasil.append(item)
        scatter.append({
            "nik": r["nik"],
            "nama": r["nama"] or "(Non-pegawai)",
            "value": [r["persen"], sa, r["temuan"], skor_risiko],
            "level": level,
            "alasan": ", ".join(alasan[:3]),
        })

    hasil.sort(
        key=lambda x: (x["skor_risiko"], x["temuan"], x["hari"], x["terakhir"] or datetime.min),
        reverse=True,
    )
    ringkasan = {
        "model": nama_model,
        "jml_anomali": sum(1 for x in hasil if x["is_anomali"]),
        "risiko_tinggi": cnt_tinggi,
        "risiko_sedang": cnt_sedang,
        "risiko_rendah": cnt_rendah,
        "skor_rata": round(sum(x["skor_risiko"] for x in hasil) / len(hasil), 1),
    }
    return hasil, ringkasan, heatmap, scatter
