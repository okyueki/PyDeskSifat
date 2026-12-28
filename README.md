# Dashboard Analisa SIMRS Khanza

    Khanza (SELECT saja) -> etl -> data/*.parquet -> web (FastAPI + Tabler + ECharts)

## Menjalankan
1. Buat user database: `GRANT SELECT ON sik.* TO 'dashboard_ro'@'IP_SERVER';`
2. `cp .env.example .env`, lalu isi.
3. `docker compose up -d --build`
4. Buka http://SERVER:8000

Uji logika: `pip install -r requirements.txt pytest && python -m pytest`

## Menambah dashboard baru
Buat folder `app/modules/<nama>/` berisi:
- `__init__.py`
- `router.py`: variabel `router` dan `TITLE`
- `etl.py`: fungsi `extract(conn, folder_data, jumlah_hari)`
- `service.py` dan `page.html`
Menu dan jadwal tarik data terdaftar otomatis.

## Belum termasuk
Hak akses per peran, password ter-hash, HTTPS, presensi, tukar dinas, DuckDB.
CSS dan grafik diambil dari CDN; unduh ke server bila jaringan RS tanpa internet.

## Pemeriksaan sebelum rilis farmasi

1. Jalankan seluruh tes dari direktori proyek dengan `python -m pytest -q`. Tes ETL menggunakan data simulasi dan Parquet sementara.
2. Perbarui layanan web dan ETL bersamaan. Tunggu satu siklus ETL sukses. File lama menyamakan minimum kosong dengan nol sehingga harus dibuat ulang dari Khanza.
3. Cocokkan sampel stok dengan Khanza sesuai [panduan rekonsiliasi](docs/reconciliation.md). Sertakan stok negatif, nol, tepat di batas, minimum nol dan minimum NULL. Stok positif yang sama dengan minimum termasuk normal. Minimum NULL berarti belum diatur. Kekurangan yang belum bisa dihitung tampil sebagai tanda pisah dan kosong di CSV.
4. Bandingkan jumlah item pada layar dan CSV dengan batas hari yang sama. Laporan cetak hanya memuat sebagian item sesuai judul tiap bagian.
5. Periksa `data/farmasi/etl_status.json` dan waktu pembaruan file. Jika kueri gagal, file terakhir dipertahankan dan ekspor CSV terkait ditunda. Hasil kueri sukses tanpa baris tetap mengganti file lama. Analisis stok tidak bergerak memerlukan stok dan riwayat pergerakan yang tersedia.
6. Jika jadwal pembaruan terlewat, periksa log layanan ETL. Status kueri terakhir tidak mendeteksi layanan yang berhenti atau gagal tersambung sebelum kueri dimulai.
