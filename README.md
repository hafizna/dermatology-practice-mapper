# Dermatology Practice Opportunity Mapper (Jabodetabek)

Alat lokal untuk memetakan **peluang bergabung praktik dermatologi** di rumah
sakit swasta area Jabodetabek. Aplikasi ini **tidak** memprediksi demand pasien
maupun probabilitas diterima bekerja — ia hanya menyusun ranking RS berdasarkan
indikasi ruang praktik (supply dokter kulit dan coverage jadwal) yang dapat
diaudit ke sumber aslinya.

Baca [`PROJECT_SPEC.md`](PROJECT_SPEC.md) untuk konteks, prinsip, dan rencana
fase kerja lengkap sebelum mengubah apa pun di repo ini.

## Prinsip inti

- **Jangan pernah mengarang data.** Field yang tidak ditemukan diisi `None`
  dan dicatat statusnya, bukan ditebak.
- **Setiap angka harus punya provenance** (`source_url`, `source_tier`,
  `scraped_at`) sehingga dapat diverifikasi manual.
- **Skor bukan probabilitas.** `opportunity_score` mengurutkan ruang praktik
  internal RS, bukan peluang diterima kerja.
- **Unknown ≠ zero.** RS tanpa data dokter/jadwal berstatus `unknown`, bukan
  otomatis dianggap kosong atau ramai.
- Detail lengkap ada di §3 `PROJECT_SPEC.md` ("Prinsip yang Tidak Boleh
  Dilanggar") dan Appendix B ("Guiding Decision Rules").

## Setup

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Windows Git Bash:
source .venv/Scripts/activate

pip install -r requirements.txt

# Hanya diperlukan bila adapter dinamis (mis. Siloam) membutuhkan Playwright:
playwright install chromium
```

## CLI

```bash
python -m src.cli --help
python -m src.cli init-db
python -m src.cli fetch-registry
python -m src.cli scrape --group eka
python -m src.cli scrape --group mandaya
python -m src.cli scrape --all
python -m src.cli compute-core
python -m src.cli serve
```

Adapter Mandaya mengambil dokter kulit dan jadwal dari pencarian resmi
Mandaya Hospital Group. Cakupan Jabodetabek mencakup Mandaya Royal Hospital
Puri; Karawang dikecualikan. Hasil pencarian yang tidak lengkap ditolak
agar perubahan pagination tidak diam-diam mengurangi jumlah dokter.

Untuk memperbarui dokter dan jadwal pada mapping RS yang sudah ada tanpa
menghapus data dari sumber yang sedang gagal:

```bash
python scripts/refresh_existing_doctors.py
```

Perintah ini mengambil data live, membuat backup dan laporan di
`data/processed/refresh_reports/`, memperbarui RS yang berhasil dicocokkan,
serta menghitung ulang coverage dan skor. Cabang tanpa hasil terbaru dan
snapshot manual Eka tetap dipertahankan dengan tanggal data sebelumnya.
Upload database dan reboot dashboard online mengikuti `DEPLOY.md`.

## Struktur repo

Lihat §7 `PROJECT_SPEC.md` untuk struktur folder yang diharapkan. Ringkasnya:

- `config/` — semua threshold, bobot skor, prime-time window, preferred
  hospital list, alias/koreksi di `manual_overrides.csv`, dan fasilitas
  terverifikasi yang belum ada di OSM pada `manual_hospitals.csv`.
- `data/raw/`, `data/processed/` — **di-gitignore**; berisi data dokter yang
  tidak boleh masuk repo publik (spec §3.8).
- `data/reference/` — data publik non-sensitif yang boleh di-commit (mis.
  boundary kecamatan).
- `src/registry/` — pengumpulan & dedup master hospital registry (Overpass,
  Kemkes).
- `src/scrapers/` — satu adapter per grup RS + base class umum.
- `src/parsing/` — deteksi kredensial dermatologi, parser jadwal, normalisasi
  nama dokter.
- `src/enrich/` — geocoding dan (fase lanjut) competitive/market enrichment.
- `src/metrics/`, `src/scoring/` — coverage matrix, doctor-hours,
  `opportunity_score`.
- `src/app.py` — dashboard Streamlit.

## Status pengembangan

Proyek berjalan fase-demi-fase sesuai `PROJECT_SPEC.md` §9. Target rilis
saat ini: **V1 — Practice Vacancy Mapper** (Fase 0–8), lihat §17 untuk
definition of done. Layer Competitive Context (V1.5) dan Market
Attractiveness (V2) sengaja belum dikerjakan.

## Data & etika scraping

- `robots.txt` dicek sebelum scraping domain baru.
- Rate limit default: 1 request / 2 detik per domain.
- `User-Agent` mencantumkan kontak, bukan menyamar sebagai browser biasa.
- Tidak ada proxy rotation, CAPTCHA bypass, atau fingerprint evasion.
- Prioritas sumber: **Tier 1** situs resmi RS → **Tier 2** aggregator
  (Alodokter/Halodoc) → **Tier 3** input/override manual.

## Testing

```bash
pytest
```

Parser diuji offline dengan fixture yang dianonimkan — tidak ada network
call di test suite.

## Rencana Mingguan (pengganti Competitive Pilot)

Planner memakai Streamlit >=1.49,<2. Pilih rumah di peta/koordinat atau cari
alamat; pilih RS, prioritas, kandidat sesi, dan slot terkunci. Optimizer
membandingkan kombinasi sesi menurut batas perjalanan, hari/jam praktik,
buffer, dan bobot pilihan pengguna. Celah jadwal RS hanyalah usulan untuk
dikonfirmasi, bukan bukti lowongan praktik.

Kandidat sekolah bersifat skenario masa depan. Lokasi dapat dicari di
OpenStreetMap atau diisi manual; kurikulum, jenjang, jam, tahun ajaran,
dan sumber biaya diisi dari informasi sekolah. Biaya kosong bukan nol.
Tahun pertama dan biaya rutin tahun berikutnya dihitung terpisah; biaya
belum lengkap tidak boleh lolos batas anggaran atau mendapat peringkat
berbasis biaya. Kalender dan perjalanan alternatif dapat ditinjau, dan
input skenario dapat diekspor sebagai JSON tanpa API key.

Set `TOMTOM_API_KEY` di environment atau Streamlit Secrets (atau isi key
sementara dalam sesi) untuk geocoding dan waktu tempuh mobil berbasis
historis menurut hari/jam. Tidak ada fallback waktu tempuh buatan jika
API tidak tersedia. Rumah/sekolah pribadi tidak ditulis ke database RS.
Pencarian dan optimasi hanya berjalan saat tombolnya ditekan. Pengujian
rute memakai respons API terkontrol; uji rute nyata memerlukan key aktif.
