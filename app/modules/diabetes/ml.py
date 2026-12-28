"""Analisa Machine Learning (scikit-learn) untuk Surveilans Diabetes Rawat Inap.

Menggunakan paket yang sudah terpasang (scikit-learn, numpy) tanpa dependensi tambahan:
1. Benchmark otomatis 3 model (Logistic Regression, Random Forest, HistGradientBoosting)
   dengan 5-fold Stratified Cross-Validation untuk memprediksi risiko rawat panjang
   (lama >= median episode DM). Model dengan ROC-AUC CV terbaik dipilih otomatis.
2. KMeans clustering (3 profil pasien DM) untuk segmentasi klinis tanpa label.
3. Isolation Forest untuk mendeteksi anomali nilai lab/lama rawat ekstrem.

Catatan: Skor ML hanya untuk riset/stratifikasi prioritas awal, bukan alat diagnosis medis.
"""
from collections import defaultdict
from statistics import median

FITUR_LABELS = [
    ("umur", "Umur"),
    ("jk_l", "Laki-laki"),
    ("dm_primer", "DM Diagnosis Utama"),
    ("pakai_insulin", "Terapi Insulin"),
    ("pakai_metformin", "Terapi Metformin"),
    ("pakai_oad", "Terapi OAD Lain"),
    ("pakai_steroid", "Terapi Steroid"),
    ("is_kehamilan", "Kehamilan (O24)"),
    ("punya_hba1c", "Ada HbA-1c"),
    ("gula_val", "Gula Darah Terakhir"),
    ("kreat_val", "Kreatinin Terakhir"),
]

try:
    import numpy as np
    from sklearn.cluster import KMeans
    from sklearn.ensemble import (
        HistGradientBoostingClassifier,
        IsolationForest,
        RandomForestClassifier,
    )
    from sklearn.inspection import permutation_importance
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import StratifiedKFold, cross_val_predict, cross_validate
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import RobustScaler, StandardScaler

    SKLEARN_TERSEDIA = True
except Exception:
    SKLEARN_TERSEDIA = False


def _siapkan_fitur(rows):
    gula_valid = [float(r["gula"]) for r in rows if r.get("gula") is not None]
    kreat_valid = [float(r["kreatinin"]) for r in rows if r.get("kreatinin") is not None]
    med_gula = median(gula_valid) if gula_valid else 150.0
    med_kreat = median(kreat_valid) if kreat_valid else 1.0

    X = []
    for r in rows:
        X.append([
            float(r.get("umur") or 0.0),
            1.0 if (r.get("jk") or "").upper() == "L" else 0.0,
            1.0 if r.get("dm_primer") else 0.0,
            1.0 if r.get("pakai_insulin") else 0.0,
            1.0 if r.get("pakai_metformin") else 0.0,
            1.0 if r.get("pakai_oad") else 0.0,
            1.0 if r.get("pakai_steroid") else 0.0,
            1.0 if "kehamilan" in (r.get("flags") or ()) else 0.0,
            1.0 if r.get("hba1c") is not None else 0.0,
            float(r["gula"]) if r.get("gula") is not None else float(med_gula),
            float(r["kreatinin"]) if r.get("kreatinin") is not None else float(med_kreat),
        ])
    return np.asarray(X, dtype=float), med_gula, med_kreat


def _label_klaster(idx, rata_lama, rata_gula, rata_kreat, pct_steroid, urutan_lama):
    if idx == urutan_lama[-1]:
        return "Kompleks / Rawat Panjang"
    if idx == urutan_lama[0]:
        return "Ringan / Rawat Singkat"
    if pct_steroid >= 30 or rata_gula >= 220:
        return "Hiperglikemia / Steroid"
    if rata_kreat >= 1.5:
        return "Risiko Fungsi Ginjal"
    return "Menengah / Pemantauan Rutin"


def analisa_ml_diabetes(semua_rows, min_samples=20):
    """Jalankan benchmark klasifikasi risiko rawat panjang, clustering, dan deteksi anomali."""
    kosong = {
        "tersedia": False,
        "alasan": "",
        "n_sampel": len(semua_rows),
        "target_los": 0,
        "model_terbaik": "-",
        "benchmark": [],
        "fitur_penting": [],
        "klaster": [],
        "anomali": [],
        "prediksi_pasien": [],
        "scatter": [],
    }
    if not SKLEARN_TERSEDIA:
        kosong["alasan"] = "Library scikit-learn belum terpasang di environment ini."
        return kosong
    if len(semua_rows) < min_samples:
        kosong["alasan"] = f"Minimal {min_samples} episode diabetes untuk pelatihan ML (saat ini {len(semua_rows)})."
        return kosong

    X, med_gula, med_kreat = _siapkan_fitur(semua_rows)
    lama_list = [max(1, int(r.get("lama") or 1)) for r in semua_rows]
    # Ambang target rawat panjang: median lama rawat (minimal 4 hari agar bermakna klinis)
    ambang_los = max(4, int(round(median(lama_list))))
    y = np.asarray([1 if lm >= ambang_los else 0 for lm in lama_list], dtype=int)
    pos = int(y.sum())
    neg = int(len(y) - pos)

    if pos < 5 or neg < 5:
        kosong["alasan"] = (
            f"Distribusi kelas target terlalu timpang (lama >= {ambang_los} hr: {pos}, < {ambang_los} hr: {neg})."
        )
        return kosong

    n_splits = min(5, pos, neg)
    cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)

    kandidat_model = [
        (
            "Logistic Regression",
            make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, class_weight="balanced", random_state=42)),
        ),
        (
            "Random Forest",
            RandomForestClassifier(
                n_estimators=120, max_depth=6, min_samples_leaf=3,
                class_weight="balanced", random_state=42, n_jobs=1,
            ),
        ),
        (
            "HistGradientBoosting",
            HistGradientBoostingClassifier(
                max_iter=80, max_depth=4, learning_rate=0.08,
                min_samples_leaf=8, random_state=42,
            ),
        ),
    ]

    benchmark = []
    terbaik_nama = ""
    terbaik_pipe = None
    terbaik_auc = -1.0

    for nama, pipe in kandidat_model:
        # Satu kali cross_validate untuk dua metrik (pangkas 50% beban CPU)
        skor_cv = cross_validate(
            pipe, X, y, cv=cv, scoring=("roc_auc", "accuracy"), n_jobs=1
        )
        aucs = skor_cv["test_roc_auc"]
        accs = skor_cv["test_accuracy"]
        auc_mean = float(aucs.mean())
        acc_mean = float(accs.mean())
        benchmark.append({
            "model": nama,
            "roc_auc": round(auc_mean, 3),
            "roc_auc_std": round(float(aucs.std()), 3),
            "accuracy_pct": round(acc_mean * 100.0, 1),
            "terpilih": False,
        })
        if auc_mean > terbaik_auc:
            terbaik_auc = auc_mean
            terbaik_nama = nama
            terbaik_pipe = pipe

    for b in benchmark:
        if b["model"] == terbaik_nama:
            b["terpilih"] = True
    benchmark.sort(key=lambda x: x["roc_auc"], reverse=True)

    # Prediksi out-of-fold jujur (agar tidak overfit pada pasien itu sendiri)
    proba_oof = cross_val_predict(terbaik_pipe, X, y, cv=cv, method="predict_proba", n_jobs=1)[:, 1]

    # Fit model terbaik pada seluruh data untuk permutation importance
    terbaik_pipe.fit(X, y)
    imp = permutation_importance(
        terbaik_pipe, X, y, scoring="roc_auc", n_repeats=5, random_state=42, n_jobs=1
    )
    fitur_penting = []
    for (_, label), val in zip(FITUR_LABELS, imp.importances_mean):
        fitur_penting.append({"fitur": label, "skor": round(max(0.0, float(val)), 4)})
    fitur_penting.sort(key=lambda x: x["skor"], reverse=True)
    # Normalisasi ke 0..100 relatif agar mudah dibaca di grafik batang
    maks_imp = max((f["skor"] for f in fitur_penting), default=0.0) or 1.0
    for f in fitur_penting:
        f["pct"] = round(f["skor"] / maks_imp * 100.0, 1)

    # --- 2. Clustering KMeans (k=3) untuk profil pasien DM ---
    # Gunakan log1p pada variabel miring + clipping agar 1-2 outlier ekstrem tidak mengisolasi klaster
    Xc = np.column_stack([
        X[:, 0],                                    # umur
        np.log1p(np.asarray(lama_list, dtype=float)),  # log lama rawat
        np.log1p(np.maximum(0.0, X[:, 9])),         # log gula
        np.log1p(np.maximum(0.0, X[:, 10])),        # log kreatinin
        X[:, 3],                                    # insulin
        X[:, 6],                                    # steroid
    ])
    Xc_scaled = np.clip(RobustScaler().fit_transform(Xc), -3.0, 3.0)
    k = 3 if len(semua_rows) >= 30 else 2
    km = KMeans(n_clusters=k, n_init=5, random_state=42)
    labels_km = km.fit_predict(Xc_scaled)

    grup_km = defaultdict(list)
    for r, cid, lm in zip(semua_rows, labels_km, lama_list):
        grup_km[int(cid)].append((r, lm))

    urutan_lama = sorted(
        grup_km.keys(),
        key=lambda cid: sum(lm for _, lm in grup_km[cid]) / len(grup_km[cid]),
    )
    nama_klaster_map = {}
    klaster = []
    for cid in urutan_lama:
        anggota = grup_km[cid]
        n_a = len(anggota)
        r_lama = sum(lm for _, lm in anggota) / n_a
        r_umur = sum(float(r.get("umur") or 0) for r, _ in anggota) / n_a
        gula_a = [float(r["gula"]) for r, _ in anggota if r.get("gula") is not None]
        kreat_a = [float(r["kreatinin"]) for r, _ in anggota if r.get("kreatinin") is not None]
        r_gula = sum(gula_a) / len(gula_a) if gula_a else 0.0
        r_kreat = sum(kreat_a) / len(kreat_a) if kreat_a else 0.0
        p_ins = round(sum(1 for r, _ in anggota if r.get("pakai_insulin")) / n_a * 100.0, 1)
        p_str = round(sum(1 for r, _ in anggota if r.get("pakai_steroid")) / n_a * 100.0, 1)
        lbl = _label_klaster(cid, r_lama, r_gula, r_kreat, p_str, urutan_lama)
        nama_klaster_map[cid] = lbl
        klaster.append({
            "id": cid,
            "nama": lbl,
            "jumlah": n_a,
            "porsi_pct": round(n_a / len(semua_rows) * 100.0, 1),
            "rata_umur": round(r_umur, 1),
            "rata_lama": round(r_lama, 1),
            "rata_gula": round(r_gula, 1) if gula_a else None,
            "rata_kreatinin": round(r_kreat, 2) if kreat_a else None,
            "pct_insulin": p_ins,
            "pct_steroid": p_str,
        })

    # --- 3. Deteksi Anomali (Isolation Forest) ---
    X_anom = np.column_stack([
        X[:, 9],                                    # gula
        X[:, 10],                                   # kreatinin
        np.asarray(lama_list, dtype=float),         # lama rawat
        X[:, 0],                                    # umur
    ])
    X_anom_scaled = RobustScaler().fit_transform(X_anom)
    iforest = IsolationForest(n_estimators=100, contamination=0.05, random_state=42, n_jobs=1)
    pred_anom = iforest.fit_predict(X_anom_scaled)
    raw_anom = (-iforest.decision_function(X_anom_scaled)).tolist()
    lo_a, hi_a = min(raw_anom), max(raw_anom)
    skor_anom = [
        round((v - lo_a) / (hi_a - lo_a) * 100.0, 1) if hi_a - lo_a > 1e-9 else 0.0
        for v in raw_anom
    ]

    prediksi_pasien = []
    anomali = []
    scatter = []
    for r, p_oof, cid, is_an, s_an, lm in zip(
        semua_rows, proba_oof, labels_km, pred_anom == -1, skor_anom, lama_list
    ):
        risiko_pct = round(float(p_oof) * 100.0, 1)
        level = "Tinggi" if risiko_pct >= 65.0 else ("Sedang" if risiko_pct >= 40.0 else "Rendah")
        nama_k = nama_klaster_map[int(cid)]
        rec = {
            "no_rkm_medis": r.get("no_rkm_medis"),
            "nm_tampil": r.get("nm_tampil"),
            "nm_bangsal": r.get("nm_bangsal"),
            "aktif": r.get("aktif"),
            "umur": r.get("umur"),
            "lama": lm,
            "gula": r.get("gula"),
            "kreatinin": r.get("kreatinin"),
            "hba1c": r.get("hba1c"),
            "risiko_pct": risiko_pct,
            "level": level,
            "klaster": nama_k,
            "is_anomali": bool(is_an),
            "skor_anomali": s_an,
        }
        prediksi_pasien.append(rec)
        if is_an:
            anomali.append(rec)
        scatter.append({
            "nama": r.get("nm_tampil"),
            "value": [
                float(r["gula"]) if r.get("gula") is not None else round(med_gula, 1),
                lm,
                float(r["kreatinin"]) if r.get("kreatinin") is not None else round(med_kreat, 2),
                risiko_pct,
            ],
            "klaster": nama_k,
            "anomali": bool(is_an),
        })

    prediksi_pasien.sort(key=lambda x: (-x["risiko_pct"], -x["skor_anomali"]))
    anomali.sort(key=lambda x: -x["skor_anomali"])

    return {
        "tersedia": True,
        "alasan": "",
        "n_sampel": len(semua_rows),
        "n_splits": n_splits,
        "target_los": ambang_los,
        "target_pos": pos,
        "model_terbaik": terbaik_nama,
        "roc_auc_terbaik": round(terbaik_auc, 3),
        "benchmark": benchmark,
        "fitur_penting": fitur_penting[:8],
        "klaster": klaster,
        "anomali": anomali[:15],
        "prediksi_pasien": prediksi_pasien[:25],
        "scatter": scatter,
    }
