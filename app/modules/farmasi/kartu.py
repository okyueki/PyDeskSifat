"""Kartu satu obat pada satu depo dari snapshot lokal."""
from collections import Counter
from datetime import date, datetime, timedelta
from math import isclose

import polars as pl


def hitung(rows):
    """Baris sudah diurutkan berdasarkan tanggal dan jam. Tidak mengarang urutan jika seri."""
    waktu = Counter((r['tanggal'], r['jam']) for r in rows)
    tanpa_jam = {r['tanggal'] for r in rows if not r['jam']}
    hari = {}
    awal = akhir = None
    koreksi = selisih = ambigu = 0
    for i, r in enumerate(rows):
        t = r['tanggal']
        d = hari.setdefault(t, dict(tgl=t, masuk=0, keluar=0))
        d['masuk'] += r['masuk']
        d['keluar'] += r['keluar']
        masalah = []
        if t in tanpa_jam or waktu[t, r['jam']] > 1:
            masalah.append('Urutan belum pasti')
            ambigu += 1
            akhir = None
        else:
            if i == 0:
                awal = r['awal']
            if akhir is not None and not isclose(akhir, r['awal'], rel_tol=0, abs_tol=0.00001):
                masalah.append('Saldo terputus')
            akhir = r['akhir']
        d['akhir'] = akhir
        delta = r['akhir'] - (r['awal'] + r['masuk'] - r['keluar'])
        opname = r['jenis'] == 'Opname' and abs(delta) > 0.00001
        if opname:
            koreksi += delta
        elif abs(delta) > 0.00001:
            masalah.append('Selisih hitung')
        if r['akhir'] < 0:
            masalah.append('Saldo negatif')
        r['periksa'] = any(m != 'Urutan belum pasti' for m in masalah)
        selisih += int(r['periksa'])
        if opname:
            masalah.append(f'Koreksi {delta:+g}')
        r['catatan'] = ' · '.join(masalah)
    return dict(awal=awal, akhir=akhir, masuk=sum(r['masuk'] for r in rows),
                keluar=sum(r['keluar'] for r in rows), selisih=selisih, koreksi=koreksi,
                ambigu=ambigu, tren=list(hari.values()))


def baca(path, data, obat='', depo='', dari='', sampai=''):
    nama = {r['kode_brng']: r['nama_brng'] for r in data['stok']}
    unit = {r['kode_brng']: r.get('satuan', '') for r in data['stok']}
    lokasi = {r['kd_bangsal']: r['nm_bangsal'] for r in data['stok_depo']}
    card = dict(rows=[], nama=nama, lokasi=lokasi, error='', obat=obat, depo=depo, dari=dari, sampai=sampai)
    if not path.is_file():
        card['error'] = 'Riwayat belum tersedia. Menunggu pembaruan Farmasi.'
        return card
    card['update'] = datetime.fromtimestamp(path.stat().st_mtime).strftime('%d/%m/%Y %H:%M')
    # Baca hanya kolom identitas untuk pilihan awal, kemudian saring sebelum konversi ke Python.
    source = pl.scan_parquet(path)
    pairs = source.group_by('kode_brng','kd_bangsal').agg(
        pl.col('tanggal').max().alias('terakhir'), pl.col('acuan').first(), pl.len()
    ).sort(['terakhir','len','kode_brng','kd_bangsal'], descending=[True,True,False,False]).collect()
    if pairs.is_empty():
        card['error'] = 'Tidak ada transaksi pada 90 hari terakhir.'
        return card
    for k, d in pairs.select('kode_brng','kd_bangsal').iter_rows():
        nama.setdefault(k, k)
        lokasi.setdefault(d, d)
    batas = date.fromisoformat(pairs['acuan'][0])
    awal = batas - timedelta(days=89)
    obat = obat.strip() or pairs['kode_brng'][0]
    if obat not in nama:
        cocok = [k for k,v in nama.items() if obat.casefold() in v.casefold() or obat.casefold()==k.casefold()]
        if len(cocok) == 1:
            obat = cocok[0]
    calon = pairs.filter(pl.col('kode_brng') == obat)
    if not depo and not calon.is_empty():
        depo = calon['kd_bangsal'][0]
    dari = dari or str(batas - timedelta(days=29))
    sampai = sampai or str(batas)
    card.update(obat=obat, depo=depo, dari=dari, sampai=sampai, minimum=str(awal), maksimum=str(batas),
                unit=unit.get(obat,''), otomatis=not bool(card['obat']))
    if obat not in nama:
        card['error'] = 'Pilih satu obat dari saran pencarian atau gunakan kode lengkap.'
        return card
    if not depo:
        card['error'] = 'Obat ini tidak memiliki riwayat dalam 90 hari terakhir.'
        return card
    if depo not in lokasi:
        card['error'] = 'Pilih depo yang tersedia.'
        return card
    try:
        valid = awal <= date.fromisoformat(dari) <= date.fromisoformat(sampai) <= batas
    except ValueError:
        valid = False
    if not valid:
        card['error'] = f'Periksa urutan tanggal. Riwayat tersedia dari {awal} sampai {batas}.'
        return card
    rows = source.filter((pl.col('kode_brng') == obat) & (pl.col('kd_bangsal') == depo)
                         & pl.col('tanggal').is_between(pl.lit(dari), pl.lit(sampai))
                         ).sort(['tanggal','jam']).collect().to_dicts()
    if any(r[k] is None for r in rows for k in ('awal','akhir','masuk','keluar')):
        card['error'] = 'Nilai transaksi tidak lengkap. Periksa sumber sebelum menghitung saldo.'
        return card
    card.update(rows=rows, **hitung(rows))
    return card
