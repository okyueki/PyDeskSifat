"""Aksi pengadaan lokal. Tidak membuka koneksi Khanza."""
import csv
import io
import json
import hashlib
import sqlite3
from contextlib import closing
from datetime import datetime
from decimal import Decimal as D
from uuid import uuid4

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from .defecta import daftar, metadata, index, masalah_sumber, tanggal
from .perencanaan import _conn, _rp

router = APIRouter()


def folder():
    from .router import DATA
    return DATA / 'farmasi' / 'perencanaan'


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_max_length=300, strict=True)


class Line(Input):
    id: str
    vendor: str
    acuan: str
    unit: str
    qty: int = Field(gt=0, le=100000000)


class Biaya(Input):
    pajak: int = Field(default=0, ge=0, le=10**12)
    meterai: int = Field(default=0, ge=0, le=10**12)
    konfirmasi: bool = False


class Basket(Input):
    biaya: dict[str, Biaya] = Field(default_factory=dict, max_length=500)
    version: str
    scope: list[str] = Field(min_length=1, max_length=300)
    channel: str
    lines: list[Line] = Field(min_length=1, max_length=500)
    key: str = Field(min_length=8)
    alasan: str = ''


class Action(Input):
    sumber: str = ''
    versi: int
    alasan: str = ''
    vendor: str = ''
    obat: str = ''
    sp: str = ''
    jumlah: int = Field(default=0, ge=0)
    basket: Basket | None = None


def check(request, role):
    user = getattr(request.state, 'user', '')
    if not user or request.headers.get('x-farmasi') != '1' or request.headers.get('sec-fetch-site', 'same-origin') != 'same-origin':
        raise HTTPException(403, 'Akses ditolak')
    cfg = metadata(folder())[1]
    if role and (not isinstance(cfg.get(role), list) or user not in cfg[role]):
        raise HTTPException(403, 'Hak ' + role + ' diperlukan')
    return user


def calculate(b):
    refs = {r.id: r.acuan for r in b.lines}
    if any(',' in code or not code for code in b.scope):
        raise HTTPException(422, 'Kode depo tidak sah')
    try:
        data = daftar(folder(), ','.join(b.scope), b.channel, refs, refs)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if data['version'] != b.version:
        raise HTTPException(409, 'Data telah berubah. Muat ulang dan periksa kembali.')
    if not data['rows']:
        raise HTTPException(409, 'Tidak ada data kebutuhan yang dapat dipakai')
    rows = {r['id']: r for r in data['rows']}
    errors = list(data['warnings'])
    holds, lines, totals, seen = [], [], {}, set()
    for l in b.lines:
        r = rows.get(l.id)
        if not r:
            raise HTTPException(422, 'Obat tidak ditemukan pada cakupan aktif')
        v = next((v for v in r['pemasok'] if v['id'] == l.vendor), None)
        unit = r['satuan'].get(l.unit)
        if (not v or not unit or not l.acuan or l.acuan != r['acuan']
                or (l.id, l.vendor) in seen):
            raise HTTPException(422, 'Periksa pemasok, satuan atau alokasi ganda')
        seen.add((l.id, l.vendor))
        h = r['hitung']
        if r['alasan'] or not h.get('usulan_dasar'):
            errors.append(r['nama'] + ' · ' + ', '.join(r['alasan'] or ['Tidak perlu pesan']))
        if h.get('tahan_finalisasi'):
            holds.extend(h['peringatan'])
        ref = next(a for a in r['pemasok'] if a['id'] == l.acuan)
        if v['lead'] is None or v['lead'] > ref['lead']:
            holds.append('Periksa waktu tiba pemasok kedua')
        qty = l.qty * unit['faktor']
        cost = _rp(qty * v['harga']) if v['harga'] else None
        if cost is None:
            holds.append('Harga perlu verifikasi')
        totals[l.vendor] = totals.get(l.vendor, 0) + (cost or 0)
        lines.append(dict(id=l.id, nama=r['nama'], vendor=l.vendor, pemasok=v['nama'],
                          qty=l.qty, unit=unit['label'], faktor=unit['faktor'], dasar=qty,
                          harga=v['harga'], nilai=cost, bukti=v, hitung=h, lead=ref['lead']))
    for k, r in rows.items():
        group = [x for x in lines if x['id'] == k]
        h = r['hitung']
        excess = sum(x['dasar'] for x in group) - h.get('usulan_dasar', 0)
        if h:
            events = list(h['jadwal'])
            for x in group:
                if x['bukti']['lead'] is not None:
                    events.append((max(1, x['bukti']['lead']), x['dasar']))
            for day in range(1, h['horizon'] + 1):
                balance = r['stok'] + sum(q for t, q in events if t <= day) - r['rata'] * day
                if balance < D('-0.00000001'):
                    holds.append(r['nama'] + ' · Proyeksi kurang pada hari ke-' + str(day))
                    break
        if excess and not b.alasan.strip():
            errors.append('Isi alasan selisih untuk ' + r['nama'])
        if excess >= max(x['faktor'] for x in group):
            errors.append('Jumlah melebihi kebutuhan dan batas pembulatan')
    for vendor, biaya in b.biaya.items():
        if vendor not in totals:
            raise HTTPException(422, 'Biaya untuk pemasok di luar pesanan')
        if (biaya.pajak or biaya.meterai) and not biaya.konfirmasi:
            errors.append('Pastikan biaya tambahan belum termasuk harga beli')
        totals[vendor] += biaya.pajak + biaya.meterai
    return dict(lines=lines, totals=totals, total=sum(totals.values()), errors=list(dict.fromkeys(errors)),
                holds=list(dict.fromkeys(holds)), scope=data['scope'], basket=b.model_dump())


@router.post('/perencanaan/pratinjau')
def preview(request: Request, b: Basket):
    check(request, None)
    return calculate(b)


def db():
    c = _conn(folder() / 'draft.sqlite3')
    c.executescript("""
        CREATE TABLE IF NOT EXISTS riwayat_alokasi(
          id INTEGER PRIMARY KEY, sp TEXT NOT NULL, obat TEXT NOT NULL, isi TEXT NOT NULL,
          pemeriksa TEXT NOT NULL, waktu TEXT NOT NULL, bukti TEXT NOT NULL, snapshot TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS grup_draft(
          id TEXT PRIMARY KEY, aksi TEXT NOT NULL UNIQUE, sidik TEXT NOT NULL,
          versi INTEGER NOT NULL, status TEXT NOT NULL, isi TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS draft_pemasok(
          grup TEXT REFERENCES grup_draft(id), vendor TEXT, versi INTEGER,
          subtotal INTEGER, rincian TEXT, PRIMARY KEY(grup,vendor,versi));
        CREATE TABLE IF NOT EXISTS riwayat_draft(
          grup TEXT REFERENCES grup_draft(id), versi INTEGER, pelaku TEXT,
          waktu TEXT, aksi TEXT, alasan TEXT, isi TEXT, PRIMARY KEY(grup,versi));
    """)
    return c


def history():
    path = folder() / 'draft.sqlite3'
    if not path.exists():
        return [], []
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as c:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        groups = [json.loads(r[0]) for r in c.execute('SELECT isi FROM grup_draft ORDER BY rowid DESC')] if 'grup_draft' in tables else []
        old = list(c.execute("""SELECT d.id,d.kode_suplier,i.kode_brng,i.qty_dasar,d.status
            FROM draft d JOIN draft_item i ON d.id=i.draft_id""")) if 'draft' in tables else []
    return groups, old


def reserve(c, data, gid):
    keys = {l['id'] for l in data['lines']}
    for row in c.execute("SELECT isi FROM grup_draft WHERE id<>? AND status NOT IN ('Batal','Terhubung penuh')", (gid,)):
        other = json.loads(row[0])
        if not set(other['scope']).intersection(data['scope']):
            continue
        for l in other['lines']:
            if l['id'] in keys and D(str(l['dasar'])) > D(str(l.get('linked', 0))):
                raise HTTPException(409, 'Obat sudah dipesan pada cakupan yang beririsan')
    for row in c.execute("SELECT kode_brng FROM draft_item i JOIN draft d ON d.id=i.draft_id WHERE d.status='Draft'"):
        if row[0] in keys:
            raise HTTPException(409, 'Rekonsiliasi draft lama dahulu')


def persist(c, data, user, action, reason=''):
    data['versi'] += 1
    data['waktu'] = datetime.now().isoformat(timespec='seconds')
    data.setdefault('dibuat', data['waktu'])
    body = json.dumps(data, default=str)
    c.execute("UPDATE grup_draft SET versi=?,status=?,isi=? WHERE id=?",
              (data['versi'], data['status'], body, data['id']))
    for vendor, subtotal in data['totals'].items():
        lines = [l for l in data['lines'] if l['vendor'] == vendor]
        c.execute("INSERT INTO draft_pemasok VALUES(?,?,?,?,?)",
                  (data['id'], vendor, data['versi'], subtotal, json.dumps(lines, default=str)))
    c.execute("INSERT INTO riwayat_draft VALUES(?,?,?,?,?,?,?)",
              (data['id'], data['versi'], user, data['waktu'], action, reason, body))
    return data


def validated(b):
    d = calculate(b)
    if d['errors']:
        raise HTTPException(422, ' · '.join(d['errors']))
    return d


@router.post('/draft')
def create(request: Request, b: Basket):
    user = check(request, 'editor')
    signature = hashlib.sha256((user + b.model_dump_json()).encode()).hexdigest()
    with closing(db()) as c, c:
        c.execute('BEGIN IMMEDIATE')
        old = c.execute('SELECT sidik,isi FROM grup_draft WHERE aksi=?', (b.key,)).fetchone()
        if old:
            if old[0] != signature:
                raise HTTPException(409, 'Kunci sudah dipakai untuk pilihan lain')
            return json.loads(old[1])
        data = validated(b)
        gid = uuid4().hex
        reserve(c, data, gid)
        data.update(id=gid, versi=0, status='Draft', pembuat=user, links=[])
        c.execute("INSERT INTO grup_draft VALUES(?,?,?,0,'Draft','{}')", (gid, b.key, signature))
        return persist(c, data, user, 'buat', b.alasan)


def csv_draft(d, vendor, copy):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['Dokumen', 'Grup', 'Pemasok', 'Kode', 'Obat', 'Kemasan', 'Satuan', 'Faktor', 'Harga dasar', 'Nilai'])
    def safe(s):
        return "'" + s if isinstance(s, str) and s.lstrip().startswith(('=', '+', '-', '@')) else s
    for v, total in d['totals'].items():
        if vendor and vendor != v:
            continue
        for l in d['lines']:
            if l['vendor'] == v:
                writer.writerow(list(map(safe, ['DRAFT SALINAN' if copy else 'DRAFT', d['id'], l['pemasok'],
                    l['id'], l['nama'], l['qty'], l['unit'], l['faktor'], l['harga'], l['nilai']])))
        biaya = d['basket'].get('biaya', {}).get(v, {})
        for label in ('pajak', 'meterai'):
            if biaya.get(label):
                writer.writerow([label.capitalize(), '', safe(v)] + [''] * 6 + [biaya[label]])
        writer.writerow(['Subtotal', '', safe(v)] + [''] * 6 + [total])
    if not vendor:
        writer.writerow(['Total'] + [''] * 8 + [d['total']])
    return Response('\ufeff' + out.getvalue(), media_type='text/csv',
                    headers={'Content-Disposition': 'attachment; filename="draft.csv"'})


class Tujuan(Input):
    depo: str
    qty: int = Field(gt=0, le=10**10)
    eta: str


class Alokasi(Input):
    version: str
    sp: str
    obat: str
    bukti: str = Field(min_length=1)
    lokasi: list[Tujuan] = Field(min_length=1, max_length=300)


@router.post('/perencanaan/alokasi')
def allocate(request: Request, a: Alokasi):
    user = check(request, 'peninjau')
    with closing(db()) as c, c:
        c.execute('BEGIN IMMEDIATE')
        state, cfg, token = metadata(folder())
        if a.version != token or masalah_sumber(state, cfg) or not cfg.get('disahkan'):
            raise HTTPException(409, 'Data belum sah atau telah berubah. Periksa kembali.')
        source = index(folder()/state['id'])
        order = source[-1].get(a.obat, {}).get(a.sp)
        today = tanggal(state['tgl'])
        if (not order or order['invalid'] or order['status'] != 'Proses Pesan'
                or not tanggal(order['tgl']) or not a.bukti.strip()
                or not 0 <= (today-tanggal(order['tgl'])).days <= cfg.get('umur_po', 0)):
            raise HTTPException(422, 'Periksa status, umur SP dan bukti konfirmasi')
        if sum(l.qty for l in a.lokasi) != order['sisa']:
            raise HTTPException(422, 'Total alokasi harus sama dengan sisa SP')
        approved = set(sum(cfg.get('kelompok', {}).values(), [])).intersection(source[1])
        seen, rows = set(), []
        for l in a.lokasi:
            eta = tanggal(l.eta)
            if l.depo not in approved or l.depo in seen or not eta or eta <= today:
                raise HTTPException(422, 'Pilih depo berbeda dan tanggal tiba setelah hari ini')
            seen.add(l.depo)
            rows.append(dict(**l.model_dump(), pemeriksa=user, vendor=order['vendor']))
        c.execute("""INSERT INTO riwayat_alokasi(sp,obat,isi,pemeriksa,waktu,bukti,snapshot)
                     VALUES (?,?,?,?,?,?,?)""", (a.sp, a.obat, json.dumps(rows), user,
                     datetime.now().isoformat(timespec='seconds'), a.bukti.strip(), state['id']))
    return {'ok': True}


def cadangkan(base, tujuan):
    """Cadangan SQLite konsisten. Jangan timpa salinan yang sudah ada."""
    path = base / 'draft.sqlite3'
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as src:
        tujuan.touch(mode=0o600, exist_ok=False)
        try:
            with closing(sqlite3.connect(tujuan)) as dst:
                src.backup(dst)
                if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('Cadangan tidak lolos pemeriksaan integritas')
        except Exception:
            tujuan.unlink(missing_ok=True)
            raise


def pilihan_sp(c, d):
    state, cfg, token = metadata(folder())
    if not cfg.get('disahkan') or masalah_sumber(state, cfg):
        raise HTTPException(409, 'Data SP perlu diperbarui atau kebijakan belum disahkan.')
    orders = index(folder()/state['id'])[-1]
    used = {}
    for rec in c.execute('SELECT isi FROM grup_draft'):
        for t in json.loads(rec[0])['links']:
            key = t['sp'], t['id']
            used[key] = used.get(key, 0) + t['qty']
    options = []
    for l in d['lines']:
        remain = D(str(l['dasar'])) - l.get('linked', 0)
        for sp, order in orders.get(l['id'], {}).items():
            if (order['invalid'] or order['vendor'] != l['vendor']
                    or order['status'] not in ('Proses Pesan', 'Sudah Datang')
                    or not tanggal(order['tgl']) or order['tgl'] < d.get('dibuat', d['waktu'])[:10]
                    or order['tgl'] > state['tgl']):
                continue
            available = order['qty'] - used.get((sp, l['id']), 0)
            limit = int(min(remain, available))
            if limit > 0:
                options.append(dict(sp=sp, obat=l['id'], vendor=l['vendor'], nama=l['nama'],
                                    pemasok=l['pemasok'], tanggal=order['tgl'], maksimal=limit,
                                    sisa_draft=remain, sisa_sp=available))
    return dict(options=options, version=token)


@router.get('/draft/{gid}/sp')
def candidates(request: Request, gid: str):
    check(request, 'peninjau')
    path = folder() / 'draft.sqlite3'
    if not path.exists():
        raise HTTPException(404, 'Belum ada draft')
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as c:
        row = c.execute('SELECT isi FROM grup_draft WHERE id=?', (gid,)).fetchone()
        if not row or json.loads(row[0])['status'] not in ('Diekspor', 'Terhubung sebagian'):
            raise HTTPException(409, 'Status draft belum sesuai')
        return pilihan_sp(c, json.loads(row[0]))


@router.post('/draft/{gid}/{action}')
def change(request: Request, gid: str, action: str, a: Action):
    user = check(request, 'editor' if action in ('batal', 'ubah', 'revisi') else 'peninjau')
    with closing(db()) as c, c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT isi FROM grup_draft WHERE id=?', (gid,)).fetchone()
        if not row:
            raise HTTPException(404, 'Grup tidak ditemukan')
        d = json.loads(row[0])
        status = d['status']
        if d['versi'] != a.versi:
            raise HTTPException(409, 'Versi berubah. Muat ulang.')
        if action == 'batal' and status not in ('Batal', 'Terhubung penuh') and a.alasan.strip():
            d['status'] = 'Batal'
        elif ((action == 'ubah' and status == 'Draft') or
              (action == 'revisi' and status in ('Ditinjau', 'Diekspor'))) and a.basket and a.alasan.strip():
            updated = validated(a.basket)
            reserve(c, updated, gid)
            d.update(updated, status='Draft')
        elif (action == 'tinjau' and status == 'Draft') or (action == 'ekspor' and status in ('Ditinjau', 'Diekspor')):
            current = validated(Basket(**d['basket']))
            if current['totals'] != d['totals'] or json.loads(json.dumps(current['lines'], default=str)) != d['lines']:
                raise HTTPException(409, 'Perhitungan berubah. Buat revisi untuk ditinjau.')
            if current['holds'] or (a.vendor and a.vendor not in d['totals']):
                raise HTTPException(422, 'Periksa harga, risiko stok dan pemasok')
            if action == 'ekspor':
                d['status'] = 'Diekspor'
                persist(c, d, user, action, a.vendor)
                return csv_draft(d, a.vendor, status == 'Diekspor')
            d['status'] = 'Ditinjau'
        elif action == 'cocokkan' and status in ('Diekspor', 'Terhubung sebagian') and a.jumlah:
            valid = pilihan_sp(c, d)
            if valid['version'] != a.sumber:
                raise HTTPException(409, 'Data SP telah berubah. Periksa ulang.')
            if not any(o['sp'] == a.sp and o['vendor'] == a.vendor and o['obat'] == a.obat
                       and a.jumlah <= o['maksimal'] for o in valid['options']):
                raise HTTPException(422, 'SP tidak cocok atau jumlah melebihi sisa yang tersedia')
            line = next(l for l in d['lines'] if l['id'] == a.obat and l['vendor'] == a.vendor)
            line['linked'] = line.get('linked', 0) + a.jumlah
            d['links'].append(dict(sp=a.sp, id=a.obat, vendor=a.vendor, qty=a.jumlah, sumber=a.sumber))
            d['status'] = 'Terhubung penuh' if all(l.get('linked', 0)==D(str(l['dasar'])) for l in d['lines']) else 'Terhubung sebagian'
        else:
            raise HTTPException(422, 'Periksa status, alasan dan pilihan')
        return persist(c, d, user, action, a.alasan)
