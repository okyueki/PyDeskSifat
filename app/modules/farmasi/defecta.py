"""Normalisasi snapshot dan perhitungan satu sumber untuk layar dan transaksi."""
from collections import defaultdict, Counter
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from functools import lru_cache
from math import ceil
from statistics import median
import hashlib
import json
import time
import sqlite3
from contextlib import closing

import polars as pl

from .perencanaan import hitung_defecta


def number(x):
    return D(x or '0')


def tanggal(s):
    try:
        return date.fromisoformat(s)
    except (ValueError, TypeError):
        return None


def dasar(r, unit):
    if number(r['qty']) <= 0:
        return None
    if r['unit'] == unit:
        return number(r['qty'])
    if number(r['terkecil']) > 0 and number(r['dasar']) > 0:
        return number(r['dasar'])


@lru_cache(maxsize=2)
def index(path):
    def read(name):
        return pl.read_parquet(path / (name + '.parquet')).iter_rows(named=True)

    master = {r['obat']: r for r in read('master')}
    locations, stock, movements = {}, defaultdict(list), defaultdict(list)
    for r in read('stok_depo'):
        locations[r['depo']] = r['nama']
        stock[r['obat']].append(r)
    freq = Counter()
    for r in read('pemakaian_harian'):
        movements[r['obat']].append(r)
        if r['kanal'] == 'jual' and r['depo'] in locations:
            freq[r['depo']] += 1
    times = defaultdict(list)
    for r in read('lead_time'):
        times[r['obat'], r['vendor']].append(int(r['hari']))
        times[None, r['vendor']].append(int(r['hari']))
    bills, received, mismatch = {}, defaultdict(D), set()
    suppliers = {}
    orders = defaultdict(dict)
    owners = {}
    for r in read('po_item'):
        k, v, sp = r['obat'], r['vendor'], r['sp']
        if k not in master:
            continue
        owners[sp] = v
        order = orders[k].setdefault(sp, dict(sp=sp, vendor=v, tgl=r['tgl'],
                                                status=r['status_sp'], qty=D(0), invalid=False))
        qty = dasar(r, master[k]['unit'])
        order['invalid'] |= qty is None
        order['qty'] += qty or 0
    for r in read('harga_beli'):
        k, v, sp = r['obat'], r['vendor'], r['sp']
        if k not in master or not v:
            continue
        suppliers[v] = r['pemasok'] or v
        qty = dasar(r, master[k]['unit'])
        if sp in orders[k]:
            if owners[sp] != v or not qty or r['tgl'] < orders[k][sp]['tgl']:
                mismatch.add((k, sp))
            else:
                received[k, sp] += qty
        key = k, v, r['tgl'], r['asal'], r['faktur']
        bill = bills.setdefault(key, [D(0), D(0), True])
        bill[0] += qty or 0
        bill[1] += number(r['netto'])
        bill[2] &= bool(qty and number(r['netto']) > 0)
    vendors = defaultdict(dict)
    for (k, v, day, source, invoice), (qty, amount, valid) in sorted(bills.items()):
        price = amount / qty if valid else None
        old = vendors[k].get(v)
        if old and old['tgl'] == day and old['harga'] != price:
            price = None
        samples = times[k, v]
        estimated = len(samples) < 3
        if estimated:
            samples = times[None, v]
        vendors[k][v] = dict(id=v, nama=suppliers[v], harga=price, tgl=day,
                             asal=source, faktur=invoice, sampel=len(samples),
                             estimasi=estimated, lead=ceil(median(samples)) if samples else None)
    pending = defaultdict(list)
    for k, group in orders.items():
        for sp, o in group.items():
            o['sisa'] = max(D(0), o['qty'] - received[k, sp])
            o['invalid'] |= (k, sp) in mismatch or received[k, sp] > o['qty']
            if o['invalid'] or o['sisa']:
                pending[k].append(o)
    return master, locations, stock, movements, vendors, pending, freq, orders


def metadata(folder):
    path = folder / 'manifest.json'
    state = json.loads(path.read_text()) if path.exists() else {}
    file = folder / 'kebijakan.json'
    cfg = json.loads(file.read_text(encoding='utf-8-sig')) if file.exists() else {}
    db = folder / 'draft.sqlite3'
    if db.exists():
        with closing(sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True)) as c:
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='riwayat_alokasi'").fetchone():
                for sp, obat, isi, versi in c.execute("""
                    SELECT sp,obat,isi,id FROM riwayat_alokasi WHERE id IN
                    (SELECT MAX(id) FROM riwayat_alokasi GROUP BY sp,obat) ORDER BY id"""):
                    cfg.setdefault('alokasi', {}).setdefault(sp, {})[obat] = json.loads(isi)
                    cfg['_versi_alokasi'] = versi
    token = hashlib.sha256(json.dumps([state, cfg], sort_keys=True).encode()).hexdigest()
    return state, cfg, token


def masalah_sumber(state, cfg):
    if not state.get('id'):
        return ['Belum ada snapshot']
    today = tanggal(state['tgl'])
    warnings = []
    if state.get('error'):
        warnings.append('Pembaruan gagal pada ' + state['error'] + '. Data sebelumnya ditampilkan.')
    if (state['start'] > time.time() or time.time() - state['start'] > cfg.get('umur_menit', 0) * 60 or
            state['end'] - state['start'] > cfg.get('selisih_detik', 0) or today != date.today()):
        warnings.append('Batas kesegaran belum ditetapkan atau data perlu diperbarui.')
    return warnings


def daftar(folder, scope='', channel='jual', picks=None, only=None, user=None):
    state, cfg, token = metadata(folder)
    warnings = []
    result = dict(rows=[], warnings=warnings, version=token, locations={}, scope=[], channel=channel,
                  updated='', dates=[], groups=cfg.get('kelompok', {}))
    if not state.get('id'):
        warnings.append('Data perencanaan belum tersedia. Periksa pembaruan sumber farmasi.')
        return result
    if channel not in ('jual', 'klinis') and not (channel == 'gabungan' and cfg.get('gabungan')):
        raise ValueError('Kanal belum disahkan')
    result['gabungan'] = bool(cfg.get('gabungan'))
    result['updated'] = datetime.fromtimestamp(state['start']).strftime('%d %b %Y · %H:%M')
    today = tanggal(state['tgl'])
    warnings.extend(masalah_sumber(state, cfg))
    master, locations, stock, movements, vendors, pending, freq, _ = index(folder / state['id'])
    approved = set(sum(cfg.get('kelompok', {}).values(), []))
    selected = set(scope.split(',')) if scope else set(cfg.get('awal', []))
    if not selected:
        selected = set(list(dict(freq.most_common(1))) or sorted(locations)[:1])
        warnings.append('Pratinjau satu lokasi. Kelompok awal belum ditetapkan.')
    if not selected or not selected <= locations.keys():
        raise ValueError('Pilih lokasi aktif yang tersedia')
    if not selected <= approved or cfg.get('mode') not in ('lepas', 'batch') or not cfg.get('disahkan'):
        warnings.append('Pemetaan depo, satuan dan aturan farmasi perlu pengesahan. Penyimpanan ditahan.')
    if not all(k in cfg for k in ('cadangan', 'cakupan', 'umur_po')):
        warnings.append('Perhitungan sementara memakai contoh cadangan 5 dan cakupan 27 hari.')
    days = [(today - timedelta(days=i)).isoformat() for i in range(14, 0, -1)]
    if not any((r['kanal'] == channel or (channel == 'gabungan' and r['kanal'] in ('jual','klinis')))
               and r['depo'] in selected and r['tgl'] in days
               for moves in movements.values() for r in moves):
        warnings.append('Tidak ada riwayat untuk kanal dan lokasi ini. Periksa cakupan sumber.')
    reviewers = cfg.get('peninjau', [])
    result['can_allocate'] = bool(user and cfg.get('disahkan') and isinstance(reviewers, list) and user in reviewers)
    result['tujuan'] = sorted(approved.intersection(locations))
    result.update(scope=sorted(selected), locations=locations, dates=days)
    mode = cfg.get('mode', 'lepas')
    for k in (only if only is not None else master):
        if k not in master:
            raise ValueError('Obat tidak aktif')
        m = master[k]
        reasons = []
        balances = defaultdict(D)
        for r in stock[k]:
            if r['depo'] in selected:
                if r['jenis'] == mode:
                    balances[r['depo']] += number(r['qty'])
                    if number(r['terkecil']) < 0:
                        reasons.append('Saldo negatif')
                elif r['jenis'] == 'periksa' or number(r['qty']):
                    reasons.append('Periksa identitas batch')
        if mode == 'batch':
            reasons.append('Kelayakan batch perlu diverifikasi')
        if not cfg.get('kosong_nol') and any(d not in balances for d in selected) and balances:
            reasons.append('Sebagian saldo lokasi belum tercatat')
        if not balances and not cfg.get('kosong_nol'):
            reasons.append('Saldo lokasi belum tercatat')
        usage = defaultdict(D)
        sales = D(0)
        for r in movements[k]:
            if r['depo'] not in selected or r['depo'] in cfg.get('penyangga', []):
                continue
            if r['kanal'] == 'retur':
                if channel != 'klinis':
                    reasons.append('Retur perlu dicocokkan')
                continue
            if r['kanal'] == 'jual' and r['tgl'] == state['tgl']:
                sales = sales + number(r['qty']) if r['unit'] == m['unit'] and sales is not None else None
            if channel in ('gabungan', r['kanal']) and r['tgl'] in days:
                if r['kanal'] == 'jual' and r['unit'] != m['unit']:
                    reasons.append('Konversi penjualan belum sah')
                else:
                    usage[r['tgl']] += number(r['qty'])
        trend = [usage[t] for t in days]
        total = sum(trend)
        if any(q < 0 for q in trend):
            reasons.append('Pemakaian negatif perlu verifikasi')
        if total <= 0:
            reasons.append('Tidak ada pemakaian terverifikasi')
        options = sorted(vendors[k].values(), key=lambda x: x['tgl'], reverse=True)
        choice = (picks or {}).get(k) or cfg.get('acuan', {}).get(k)
        ref = vendors[k].get(choice) if choice else next((v for v in options if v['lead'] is not None), None)
        units = {m['unit']: dict(label=m['label'] or m['unit'], faktor=1)}
        if m['besar'] and m['besar'] != m['unit'] and number(m['faktor']) > 1:
            units[m['besar']] = dict(label=m['kemasan'] or m['besar'], faktor=number(m['faktor']))
        for code, f in cfg.get('satuan', {}).get(k, {}).items():
            if code != m['unit'] and number(f) > 0:
                units[code] = dict(label=code, faktor=number(f))
        if not m['unit']:
            reasons.append('Satuan dasar tidak diketahui')
        if not ref or ref['lead'] is None:
            reasons.append('Waktu tunggu belum tersedia')
        po, schedule = [], []
        for o in pending[k]:
            rows = cfg.get('alokasi', {}).get(o['sp'], {}).get(k, [])
            issue = (o['invalid'] or o['status'] != 'Proses Pesan' or not tanggal(o['tgl'])
                     or (today - tanggal(o['tgl'])).days > cfg.get('umur_po', 0)
                     or sum(number(a['qty']) for a in rows) != o['sisa'])
            for a in rows:
                eta = tanggal(a.get('eta'))
                if (not eta or eta <= today or number(a['qty']) <= 0 or a['depo'] not in approved
                        or a.get('vendor') != o['vendor'] or not a.get('pemeriksa')):
                    issue = True
            if issue:
                reasons.append('Periksa sisa PO, tujuan dan tanggal tiba')
            else:
                schedule.extend(((tanggal(a['eta'])-today).days, number(a['qty']))
                                for a in rows if a['depo'] in selected)
            po.append(dict(o, alokasi=rows, periksa=issue))
        s = sum(balances.values(), D(0))
        unit = max(units, key=lambda u: units[u]['faktor'])
        calculation = {}
        if ref and ref['lead'] is not None and total > 0:
            calculation = hitung_defecta(total, s, ref['lead'], cfg.get('cadangan', 5),
                                          cfg.get('cakupan', 27), units[unit]['faktor'], schedule)
        risk = bool(calculation.get('hari_habis'))
        need = bool(calculation.get('usulan_dasar'))
        result['rows'].append(dict(id=k, nama=m['nama'], unit=m['unit'], minimum=m['minimum'],
            stok=s, saldo=balances, tren=trend, jual=sales, rata=total/D(14), pemasok=options,
            acuan=ref['id'] if ref else '', satuan=units, beli=unit, po=po, hitung=calculation,
            alasan=sorted(set(reasons)), prioritas=0 if risk else 4 if total <= 0 else 1 if reasons else 2 if need else 3))
    result['rows'].sort(key=lambda r: (r['prioritas'], -r['rata'], r['nama']))
    return result
