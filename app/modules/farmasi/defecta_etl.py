"""Snapshot Defecta. Semua kueri sumber hanya membaca data logistik."""
import json
import logging
import os
import time
from uuid import uuid4

import polars as pl
from app.core.etl import query


def sumber():
    yield "master", """SELECT b.kode_brng obat,b.nama_brng nama,b.kode_sat unit,
        s.satuan label,b.kode_satbesar besar,t.satuan kemasan,b.isi faktor,b.stokminimal minimum
        FROM databarang b LEFT JOIN kodesatuan s ON s.kode_sat=b.kode_sat
        LEFT JOIN kodesatuan t ON t.kode_sat=b.kode_satbesar WHERE b.status='1'"""
    yield "stok_depo", """SELECT g.kode_brng obat,g.kd_bangsal depo,b.nm_bangsal nama,
        CASE WHEN COALESCE(g.no_batch,'')='' AND COALESCE(g.no_faktur,'')='' THEN 'lepas'
        WHEN COALESCE(g.no_batch,'')<>'' AND COALESCE(g.no_faktur,'')<>'' THEN 'batch'
        ELSE 'periksa' END jenis, SUM(g.stok) qty, MIN(g.stok) terkecil
        FROM gudangbarang g JOIN bangsal b ON b.kd_bangsal=g.kd_bangsal
        WHERE b.status='1' GROUP BY 1,2,3,4"""
    yield "pemakaian_harian", """SELECT p.tgl_jual tgl,p.kd_bangsal depo,j.kode_brng obat,
        'jual' kanal, SUM(j.jumlah) qty,j.kode_sat unit
        FROM penjualan p JOIN detailjual j ON j.nota_jual=p.nota_jual
        WHERE p.tgl_jual BETWEEN CURRENT_DATE - INTERVAL 14 DAY AND CURRENT_DATE GROUP BY 1,2,3,6
        UNION ALL SELECT tgl_perawatan,kd_bangsal,kode_brng,'klinis',SUM(jml),NULL
        FROM detail_pemberian_obat WHERE tgl_perawatan BETWEEN CURRENT_DATE - INTERVAL 14 DAY AND CURRENT_DATE
        AND (tgl_perawatan<CURRENT_DATE OR jam<=CURRENT_TIME) GROUP BY 1,2,3
        UNION ALL SELECT r.tgl_retur,r.kd_bangsal,j.kode_brng,'retur',SUM(j.jml_retur),j.kode_sat
        FROM returjual r JOIN detreturjual j ON j.no_retur_jual=r.no_retur_jual
        WHERE r.tgl_retur BETWEEN CURRENT_DATE - INTERVAL 14 DAY AND CURRENT_DATE GROUP BY 1,2,3,6"""
    yield "po_item", """SELECT p.no_pemesanan sp,p.kode_suplier vendor,p.tanggal tgl,
        p.status status_sp,d.kode_brng obat,d.kode_sat unit,SUM(d.jumlah) qty,
        SUM(d.jumlah2) dasar,MIN(d.jumlah2) terkecil
        FROM surat_pemesanan_medis p JOIN detail_surat_pemesanan_medis d ON d.no_pemesanan=p.no_pemesanan
        WHERE p.tanggal<=CURRENT_DATE AND (p.status='Proses Pesan' OR p.tanggal>=CURRENT_DATE - INTERVAL 365 DAY)
        GROUP BY 1,2,3,4,5,6"""
    yield "harga_beli", """SELECT 'Penerimaan' asal,p.no_faktur faktur,p.no_order sp,p.kode_suplier vendor,
        s.nama_suplier pemasok,p.tgl_pesan tgl,d.kode_brng obat,d.kode_sat unit,SUM(d.jumlah) qty,
        SUM(d.jumlah2) dasar,MIN(d.jumlah2) terkecil,SUM(d.total) netto
        FROM pemesanan p JOIN detailpesan d ON d.no_faktur=p.no_faktur
        LEFT JOIN datasuplier s ON p.kode_suplier=s.kode_suplier
        WHERE p.tgl_pesan<=CURRENT_DATE AND p.tgl_pesan>'1000-01-01'
        GROUP BY 1,2,3,4,5,6,7,8
        UNION ALL SELECT 'Pembelian',p.no_faktur,NULL,p.kode_suplier,s.nama_suplier,p.tgl_beli,
        d.kode_brng,d.kode_sat,SUM(d.jumlah),SUM(d.jumlah2),MIN(d.jumlah2),SUM(d.total)
        FROM pembelian p JOIN detailbeli d ON d.no_faktur=p.no_faktur
        LEFT JOIN datasuplier s ON p.kode_suplier=s.kode_suplier
        WHERE p.tgl_beli<=CURRENT_DATE AND p.tgl_beli>'1000-01-01'
        GROUP BY 1,2,3,4,5,6,7,8"""
    yield "lead_time", """SELECT p.no_pemesanan sp,p.kode_suplier vendor,d.kode_brng obat,
        DATEDIFF(MIN(r.tgl_pesan),p.tanggal) hari
        FROM surat_pemesanan_medis p JOIN pemesanan r ON r.no_order=p.no_pemesanan
        AND r.kode_suplier=p.kode_suplier JOIN detailpesan d ON d.no_faktur=r.no_faktur
        JOIN (SELECT DISTINCT no_pemesanan,kode_brng FROM detail_surat_pemesanan_medis) a
        ON a.no_pemesanan=p.no_pemesanan AND a.kode_brng=d.kode_brng
        WHERE p.tanggal>=CURRENT_DATE - INTERVAL 365 DAY AND r.tgl_pesan<=CURRENT_DATE AND d.jumlah>0
        GROUP BY 1,2,3,p.tanggal HAVING hari>=0"""


def extract(conn, folder):
    folder.mkdir(exist_ok=True, parents=True)
    pointer = folder / "manifest.json"
    version = uuid4().hex
    tmp = folder / (version + ".tmp")
    target = folder / version
    target.mkdir()
    start = time.time()
    state = dict(id=version, start=start, rows={})
    name = "tanggal"
    try:
        state["tgl"] = str(query(conn, "SELECT CURRENT_DATE tgl")[0]["tgl"])
        for name, sql in sumber():
            rows = query(conn, sql)
            state["rows"][name] = len(rows)
            if not rows and name in ("master", "stok_depo"):
                raise ValueError("Sumber kosong")
            # Pertahankan presisi angka sumber sebelum normalisasi Decimal.
            frame = pl.DataFrame([{k: str(v) if v is not None else None for k, v in row.items()}
                                  for row in rows], infer_schema_length=None)
            frame.write_parquet(target / (name + ".parquet"))
        state["end"] = time.time()
        tmp.write_text(json.dumps(state))
        os.replace(tmp, pointer)
    except Exception:
        logging.exception("Defecta gagal pada %s", name)
        old = json.loads(pointer.read_text()) if pointer.exists() else {}
        tmp.write_text(json.dumps(dict(old, error=name)))
        os.replace(tmp, pointer)
        raise
    # Versi lama diberi tenggang untuk pembaca yang masih berjalan.
    for path in folder.iterdir():
        if (path.is_dir() and len(path.name) == 32 and path.name != version
                and all(c in "0123456789abcdef" for c in path.name)
                and path.stat().st_mtime < start - 86400):
            for key, _ in sumber():
                (path / (key + ".parquet")).unlink(missing_ok=True)
            if not any(path.iterdir()):
                path.rmdir()
    return state
