# Dashboard Analisa SIMRS Khanza

    Khanza (SELECT saja) -> etl -> data/*.parquet -> web (FastAPI + Tabler + ECharts)

## Instalasi & Menjalankan (Docker)

### Prasyarat
- Docker dan Docker Compose (v2) sudah terpasang
- Server dapat mengakses database MySQL/MariaDB SIMRS Khanza

### Langkah Instalasi
1. **Buat user database read-only** di MySQL/MariaDB Khanza:
   ```sql
   CREATE USER 'dashboard_ro'@'IP_SERVER' IDENTIFIED BY 'ganti_password_kuat';
   GRANT SELECT ON sik.* TO 'dashboard_ro'@'IP_SERVER';
   FLUSH PRIVILEGES;
   ```
   Ganti `IP_SERVER` dengan IP server tempat Docker dijalankan (atau `%` jika sesuai kebijakan jaringan RS).

2. **Siapkan file `.env`** dari template [`.env.example`](.env.example):
   - Linux/macOS:
     ```bash
     cp .env.example .env
     ```
   - Windows (PowerShell):
     ```powershell
     Copy-Item .env.example .env
     ```
   Lalu edit `.env` dan sesuaikan nilainya:
   - `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASS`: koneksi ke database Khanza
   - `DASH_USER`, `DASH_PASSWORD`: akun login dashboard
   - `ETL_DAYS`, `ETL_MINUTES`: rentang hari tarik data dan interval pembaruan (menit)

3. **Build dan jalankan container**:
   ```bash
   docker compose up -d --build
   ```
   Perintah ini menjalankan 2 layanan:
   - `web`: dashboard FastAPI di port `5200` (dipetakan ke port `8000` di dalam container)
   - `etl`: penarik data berkala dari Khanza ke folder `./data`

4. **Buka dashboard** di browser:
   ```text
   http://IP_SERVER:5200
   ```
   (atau `http://localhost:5200` jika dibuka langsung dari server yang sama).

### Perintah Operasional Docker
- Cek status container: `docker compose ps`
- Lihat log web / ETL: `docker compose logs -f web` atau `docker compose logs -f etl`
- Perbarui setelah ada perubahan kode: `docker compose up -d --build`
- Hentikan layanan: `docker compose down`

### Uji Logika (opsional)
`pip install -r requirements.txt pytest && python -m pytest`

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
