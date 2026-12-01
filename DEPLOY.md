# Deploy ke Streamlit Community Cloud

Repo ini **privat** (data dokter tidak boleh publik). Database
(`data/processed/derm_mapper.sqlite`) sengaja TIDAK masuk git history —
itu aturan `.gitignore` dari awal proyek (spec §3.8) yang tidak diubah
untuk keperluan deploy ini. Sebagai gantinya, database disimpan sebagai
**GitHub Release asset** terpisah dari commit history, dan diunduh
otomatis oleh dashboard saat start di server (lihat `src/deploy_data.py`).

## Setup sekali di awal

1. **Buat Personal Access Token (fine-grained)** khusus untuk ini:
   - https://github.com/settings/tokens → "Generate new token (fine-grained)"
   - Repository access: pilih repo ini saja (`hafizna/dermatology-practice-mapper`)
   - Permissions → Contents: **Read-only** (cukup, jangan kasih Write)
   - Simpan token yang muncul — cuma ditampilkan sekali

2. **Deploy app di share.streamlit.io**:
   - Login pakai akun GitHub yang sama
   - "New app" → pilih repo `dermatology-practice-mapper`, branch `main`,
     file utama `src/app.py`
   - Sebelum/sesudah deploy, buka Settings → Secrets, isi:
     ```toml
     GITHUB_REPO = "hafizna/dermatology-practice-mapper"
     GITHUB_TOKEN = "github_pat_..."  # token dari langkah 1
     ```
     (lihat `.streamlit/secrets.toml.example` untuk field opsional lain)

3. Tunggu build selesai (~1-2 menit) — dashboard otomatis download
   database dari GitHub Release saat pertama kali start.

## Refresh data (rutin, kapan pun kamu mau)

Dua cara — keduanya berakhir di GitHub Release yang sama
(`scripts/publish_database_release.py`), dan keduanya masih butuh
**reboot manual app di Streamlit Cloud** sesudahnya (lihat catatan di
bawah untuk alasannya).

### Cara A — dari GitHub.com, tanpa terminal (Recommended)

Tab **Actions** di repo ini → workflow **"Refresh dermatologist data"**
→ tombol **"Run workflow"**. Ini menjalankan seluruh pipeline
(`fetch-registry` → scrape semua sumber + persist → `compute-core` →
publish ke GitHub Release) di server GitHub, tidak butuh mesin lokal
atau Claude Code sama sekali. Juga jalan otomatis terjadwal setiap hari
jam 03:00 WIB.

**Publish hanya terjadi kalau SEMUA langkah sukses** — kalau satu
sumber (situs RS) sedang down/berubah struktur saat run terjadwal,
seluruh job gagal (lihat tab merah di Actions) dan database production
TIDAK berubah, tetap pakai snapshot terakhir yang sukses. Ini sengaja:
lebih baik data lama daripada satu grup RS mendadak terlihat 0 dokter
karena situsnya kebetulan down saat itu.

### Cara B — lokal (kalau perlu debug/investigasi manual dulu)

```bash
# 1. Refresh data seperti biasa (lokal)
python -m src.cli fetch-registry
python -m src.cli scrape --all
python -m src.cli compute-core

# 2. Upload database yang sudah diperbarui ke GitHub Release
python scripts/publish_database_release.py
```

### Setelah keduanya: reboot app

Buka share.streamlit.io → app ini → menu "⋮" → **Reboot app**. Ini
masih manual — publish ke GitHub Release (baik dari workflow atau
lokal) TIDAK memicu auto-reboot Streamlit Cloud (itu cuma terjadi
untuk push ke branch `main`, bukan Release baru). Reboot diperlukan
karena database cuma di-download SEKALI saat app start, bukan dicek
ulang tiap kali halaman dibuka — konsisten dengan cara kerja yang kamu
mau ("dashboard emang cuma display", bukan live-sync).

## Kalau app tidak menampilkan data setelah deploy

Cek di log app (share.streamlit.io → app ini → "Manage app" → lihat log):
- `deploy_data_missing_config` → secrets `GITHUB_REPO`/`GITHUB_TOKEN` belum
  diisi atau salah nama field
- `deploy_data_asset_not_found` → belum pernah jalankan
  `scripts/publish_database_release.py`, atau nama asset berubah
- `deploy_data_download_failed` → token salah/kadaluarsa, atau permission
  token bukan "Contents: Read-only" ke repo yang benar

## Kode yang terlibat

- `src/deploy_data.py` — logika download, dipanggil di awal `src/app.py`
- `scripts/publish_database_release.py` — upload database ke Release
  (pakai `gh` CLI, harus sudah `gh auth login`)
- `.streamlit/secrets.toml.example` — daftar field secrets yang dibutuhkan

### Perlindungan data Eka manual

Refresh registry memperbarui RS manual tanpa menghapus ID, dokter, atau jadwalnya.
Pipeline penuh menolak berjalan jika snapshot Eka lokal tidak ada atau kosong,
sebelum menghapus data lama. Snapshot manual tetap tidak dimasukkan ke Git.
Untuk memulihkan Eka saja dari snapshot terbaru, dengan backup database dan
penghitungan ulang skor, jalankan `python scripts/restore_eka_snapshot.py`.
Sesudah validasi, unggah database rilis dan reboot app seperti alur di atas.

### Planner mingguan di Streamlit

Competitive Pilot diganti tab Rencana Mingguan. Tambahkan `TOMTOM_API_KEY`
ke Secrets jika estimasi historis dan pencarian alamat ingin diaktifkan.
Provider memerlukan akses Routing + Geocoding; kuota/billing mengikuti
akun TomTom. Tanpa key, input skenario dan pembobotan tetap tersedia,
namun app tidak mengarang waktu perjalanan. Pencarian lokasi sekolah
menggunakan sumber Overpass yang sudah dikonfigurasi di sources.yaml.

Setiap optimasi dibatasi 16 kandidat sesi, 5 kandidat sekolah, 25.000
kombinasi dan 180 panggilan provider. Jika batas rute tercapai, hasil
parsial tidak ditampilkan sebagai solusi final; pengguna diminta
mengurangi kandidat atau mengunci slot. Lokasi rumah dan hasil rute
hanya bertahan pada sesi Streamlit; ekspor JSON/CSV dilakukan oleh
pengguna dan tidak memuat key. Perubahan fitur membutuhkan deployment
kode aplikasi, bukan unggahan database Release saja.
