# Event Impact Tracker Saham IDX

Mengukur apakah berita dan keterbukaan informasi emiten Tbk menggerakkan harga sahamnya,
dengan event study (market model terhadap IHSG, abnormal return, CAR, uji-t).

> Alat analisis, bukan rekomendasi beli/jual. Hasil event study menunjukkan asosiasi
> statistik pada jendela waktu tertentu, bukan bukti sebab-akibat.

## Isi

| Berkas | Fungsi |
|---|---|
| `eit/data.py` | Muat harga (yfinance `.JK` / CSV) dan peristiwa; susun di atas kalender hari bursa IHSG |
| `eit/event_study.py` | Market model, AR, CAR, uji-t, bacaan pola, AAR/CAAR per kategori |
| `eit/idx_rules.py` | Penanda khusus IDX: ARA/ARB, hari tanpa transaksi, suspensi |
| `eit/export.py` | Spreadsheet validasi (rumus Excel), JSON untuk dashboard |
| `eit/universe.py` | Daftar saham BEI (screener Yahoo) dan unduhan harga massal |
| `eit/screener.py` | Screener abnormal return seluruh saham; event study isu ke emiten sumber dan terdampak |
| `eit/stockbit.py` | Ambil postingan Stockbit dari tautan; jadikan baris berita atau peristiwa |
| `analisis/bbm_kenaikan.py` | Event study kenaikan BBM 2013/2014/2022 per kelompok saham + reaksi intraday ([laporan](laporan/bbm_pertalite_2027.md)) |
| `eit/penelusuran.py` | Penelusuran rumor: siapa yang pertama memberitakan, narasumber atau saling kutip, bantahan, kepemilikan, volume, siapa yang diuntungkan |
| `eit/whatsapp.py` | Impor pesan Saluran WhatsApp (salin-tempel): kode saham, sentimen, tanda rekomendasi/promosi, baris berita |
| `run_all.py` | Jalankan screener dan uji efek berganda, tulis CSV dan JSON dashboard |
| `run.py` | CLI: hitung semua peristiwa dan tulis hasil ke `output/` |
| `web/` | Dashboard web (FastAPI + HTML/JS): event study, Stockbit, penelusuran rumor, dampak BBM, isu & berita |
| `app.py` | Aplikasi Streamlit: grafik harga + penanda berita, panel event study |
| `data/events_ADHI.csv` | Contoh peristiwa ADHI 2026 dari pemberitaan (dengan tautan sumber) |
| `smart-money-web/` | Smart Money Swing Tool: screener jejak dana asing + broker summary (Flask). Lihat [README-nya](smart-money-web/README.md) |
| `tests/` | Uji otomatis, termasuk pencocokan dengan perhitungan manual |

## Memulai

```bash
pip install -r requirements.txt
python -m pytest -q                       # 38 uji
python run.py --ticker ADHI --events data/events_ADHI.csv            # harga dari Yahoo Finance
python run.py --ticker ADHI --events data/events_ADHI.csv --source csv \
    --stock-csv data/prices_ADHI.csv --market-csv data/prices_IHSG.csv
streamlit run app.py
python run_all.py --refresh   # seluruh saham IHSG: screener + uji efek berganda isu
```

### Dashboard web

```bash
pip install -r requirements.txt
uvicorn web.server:app --reload          # buka http://127.0.0.1:8000
```

Tab yang tersedia:

| Tab | Isi |
|---|---|
| **Ringkasan** | Angka utama dan pembaca laporan di `laporan/` |
| **Event study** | Grafik harga, volume, dan penanda berita; panel AR/CAR per peristiwa; CAAR per kategori. Peristiwa dari `data/events_<KODE>.csv`, CSV yang ditempel, atau tautan Stockbit |
| **Stockbit** | Ambil postingan dari tautan; tampilkan isi, kode saham, sentimen, dan baris peristiwa |
| **Penelusuran rumor** | Siapa yang pertama, narasumber atau saling kutip, bantahan, kepemilikan, volume, siapa yang diuntungkan; laporan bisa diunduh |
| **Dampak BBM** | CAR portofolio per kelompok untuk kenaikan BBM 2013/2014/2022, plus reaksi intraday terakhir (`output/bbm`). Klik *Unduh data* pada pemakaian pertama |
| **Isu & berita** | Tabel `data/isu_publik.csv` dengan pencarian, dan berita tambahan |

Dokumentasi API otomatis ada di http://127.0.0.1:8000/docs. Grafik memakai plotly.js dari paket Python
`plotly`, jadi tidak butuh CDN. Harga dari Yahoo Finance dan pencarian berita butuh internet.

### Deploy dashboard ke cloud

Repo ini menyertakan berkas-berkas berikut:

| Berkas | Fungsi |
|---|---|
| `Dockerfile` | Image dashboard (Python 3.12, pengguna non-root, health check `/healthz`, port dari `$PORT`) |
| `requirements-web.txt` | Dependensi minimum untuk image |
| `render.yaml` | Blueprint Render |
| `.github/workflows/ci.yml` | Uji dan build image di setiap PR; push image ke `ghcr.io/<pemilik>/event-impact-tracker` saat ada push ke `main` |

**Wajib untuk deploy publik:** set `DASHBOARD_PASSWORD` (dan opsional `DASHBOARD_USER`, bawaan `admin`).
Tanpa password, siapa pun yang tahu URL bisa memakai dashboard dan memicu pengambilan data dari Yahoo,
Google News, dan Stockbit atas nama server Anda.

Pilih salah satu layanan:

- **Render** (paling mudah)
  1. Render, lalu *New*, lalu *Blueprint*, lalu pilih repo ini. `render.yaml` dibaca otomatis.
  2. Isi `DASHBOARD_PASSWORD` saat diminta, lalu *Apply*.
  3. Setiap push ke `main` di-deploy ulang otomatis.
  4. Paket gratis tidur saat tidak dipakai; permintaan pertama sesudahnya lambat.
- **Railway:** *New Project*, lalu *Deploy from GitHub repo*. Dockerfile terdeteksi otomatis. Tambahkan variabel
  `DASHBOARD_PASSWORD`, lalu *Settings*, lalu *Networking*, lalu *Generate Domain*.
- **Fly.io**
  ```bash
  fly launch --no-deploy          # pakai Dockerfile; pilih region sin (Singapura)
  fly secrets set DASHBOARD_PASSWORD=...
  fly deploy
  ```
- **Google Cloud Run**
  ```bash
  gcloud run deploy event-impact-tracker --source . --region asia-southeast2 \
      --allow-unauthenticated --set-env-vars DASHBOARD_PASSWORD=...
  ```
  Untuk password, lebih aman memakai Secret Manager: `--set-secrets DASHBOARD_PASSWORD=nama-secret:latest`.
- **Server sendiri / VPS**
  ```bash
  docker build -t eit-dashboard .
  docker run -d -p 80:8000 -e DASHBOARD_PASSWORD=... --restart unless-stopped eit-dashboard
  ```
  Bisa juga memakai image dari GHCR setelah CI berjalan: `docker run ... ghcr.io/<pemilik>/event-impact-tracker:latest`.
  Image GHCR bersifat privat secara bawaan; ubah visibilitasnya di halaman *Packages* GitHub bila perlu.

Catatan:

- Folder `output/` (cache harga BBM dan screener) tidak ikut image dan hilang setiap kali kontainer diganti.
  Pada pemakaian pertama di tab *Dampak BBM*, klik *Unduh data*.
- Data `data/` dan `laporan/` ikut di-image saat build. Perubahan data perlu di-push agar ter-deploy ulang.

### Smart Money (akumulasi asing)

Penyaring dari file **Ringkasan Saham** harian BEI (idx.co.id → Data Pasar → Ringkasan Perdagangan →
Ringkasan Saham, .xlsx). Unggah lewat tab *Smart Money* di dashboard, atau:

```bash
python -m eit.smart_money Ringkasan_Saham-20261211.xlsx [file lain ...]
```

File yang diunggah lewat dashboard masuk ke database **Smart Money Swing Tool** (`smart-money-web/`), yang ikut
dipasang di `/smart-money` dan disematkan di bawah tab *Smart Money*. Jadi penyaring cepat, alarm skor 10, chart,
broker summary, jurnal, dan backtest memakai data yang sama. Klik kode saham di tabel untuk membuka chart-nya;
chart menampilkan juga isu publik, berita, dan pesan WhatsApp dari `data/` untuk saham itu, dengan tautan ke
*Event study* dan *Penelusuran rumor*. Lokasi database: `SMW_DATA_DIR` (bawaan `smart-money-web/data/`).

Tautan langsung: `/?tab=smartmoney&kode=BBCA`, `/?tab=event&kode=ADHI`, `/?tab=rumor&kode=DGIK`.

Lewat CLI, tiap file ditambahkan ke `data/riwayat_ringkasan_saham.csv` (tidak di-commit; hari yang sama diganti).

- **Harian**: wajib asing net beli ≥ Rp1 M dan ≥ 10% volume, ditambah skor tutup kuat, harga belum lari,
  nilai per transaksi besar, dan porsi nego.
- **Multi-hari** (aktif setelah ≥ 5 hari riwayat): asing beli konsisten, harga tenang, volume naik,
  transaksi membesar, rentang menyempit. Tampil bila skor ≥ 3.

File BEI hanya memuat beli/jual asing, bukan broker summary; skor tinggi berarti jejak akumulasi,
bukan rekomendasi. Di Render paket free, riwayat hilang saat layanan restart (pakai disk berbayar
atau unggah ulang).

### Penelusuran rumor

```bash
python -m eit.penelusuran --kode DGIK --nama "Nusa Konstruksi" --kata Tokyu --tanggal 2026-11-04 \
    --keterbukaan data/keterbukaan_DGIK.csv --out laporan/rumor_DGIK.md
```

Laporan berisi enam bagian:

1. **Siapa yang pertama memberitakan** (Google News), dan apakah pemberitaannya *serentak* (biasanya dari
   keterbukaan informasi atau rilis) atau *berantai* (menyebar dari satu media).
2. **Narasumber atau saling kutip**: tiap artikel yang terbaca digolongkan *narasumber bernama*,
   *dokumen resmi*, *sumber anonim*, atau *hanya mengutip media lain*.
3. **Bantahan**: "tidak ada informasi material", "belum ada kesepakatan", atau "masih dalam tahap" dibaca
   sebagai *bantahan lunak*, jadi isu tetap **terbuka**, bukan selesai.
4. **Perubahan kepemilikan**: dari judul berita dan dari CSV keterbukaan yang diisi manual.
5. **Volume dan harga** di sekitar berita pertama: lonjakan *sebelum* berita adalah tanda kebocoran.
6. **Siapa yang diuntungkan** bila rumor menyebar, termasuk perbandingan harga transaksi dengan harga pasar.

Akses sumber:

| Akses | Sumber |
|---|---|
| Teks dianalisis | EmitenNews, IQPlus, Kontan, Kontan Insight, Bloomberg Technoz |
| Hanya judul dan waktu (Google News) | Bisnis.com, Stockwatch, Bloomberg, Reuters, DealStreetAsia, Pefindo, Fitch, media lain |
| Isi manual (`data/keterbukaan_<KODE>.csv`, lihat `data/keterbukaan_TEMPLAT.csv`) | Keterbukaan informasi BEI, UMA, SIPP pengadilan niaga |

BEI, Bisnis.com, dan Stockwatch memblokir akses otomatis (Cloudflare), sedangkan Bloomberg, Reuters,
DealStreetAsia, dan Kontan Insight sebagian berbayar. Jam terbit dari Google News kadang hanya tanggal;
laporan menandai bila urutan jam tidak bisa dipastikan.

### Impor pesan Saluran WhatsApp

WhatsApp tidak menyediakan API untuk membaca Saluran. Library tidak resmi yang login memakai nomor HP
melanggar Ketentuan WhatsApp dan berisiko membuat nomor diblokir. Karena itu pesan disalin dari aplikasi
(tekan lama, lalu *Salin*; bisa beberapa pesan sekaligus), lalu ditempel di tab **WhatsApp** pada dashboard
atau lewat CLI:

```bash
python -m eit.whatsapp --saluran stockbit --file pesan.txt --append data/berita_whatsapp.csv
```

Saluran yang terdaftar (`SALURAN` di `eit/whatsapp.py`):

| Kunci | Saluran | Jenis |
|---|---|---|
| `bri-danareksa` | BRI Danareksa Sekuritas | sekuritas |
| `stockbit` | Stockbit | platform |
| `sindonews` | SINDOnews | media |
| `saham-impian` | Saham Impian | komunitas, belum terverifikasi |

Setiap pesan diurai menjadi kode saham, sentimen, dan sumber asli. Pesan juga ditandai bila berisi
**rekomendasi/ajakan transaksi**, **bahasa promosi**, **klaim samar**, atau **rekomendasi dari akun tak
terverifikasi**.

Kode saham dikenali dari `$KODE`, `#KODE`, `(KODE)`, "saham KODE", dan kode kapital polos. Kata umum
yang juga kode saham (CUAN, BELI, BEST, dan lainnya) hanya dikenali dalam bentuk bertanda.

`data/berita_whatsapp.csv` ikut dinilai filter berita di `run_all.py`, dengan sumber dicatat sebagai
`media sosial`.

### Ambil postingan Stockbit

```bash
python -m eit.stockbit https://stockbit.com/post/37906257                 # tampilkan isi, kode, sentimen
python -m eit.stockbit URL --append data/berita_positif.csv                # masuk ke filter berita
python -m eit.stockbit URL --events data/events_ADHI.csv --kategori regulasi
python -m eit.stockbit URL --kode PTBA,DEWA --append data/berita_positif.csv  # kode diisi manual
```

Di aplikasi Streamlit, buka **Ambil dari Stockbit** di sidebar, tempel tautan, lalu klik
*Ambil postingan*: postingan langsung ikut dihitung sebagai peristiwa dan bisa disimpan ke
`data/events_<KODE>.csv`.

Hanya postingan publik yang bisa dibaca (tanpa login). Kode saham diambil dari cashtag (`$BBRI`) dan
kode dalam kurung (`(BBRI)`) yang tercatat di `data/universe_idx.csv`; postingan makro tanpa kode
disimpan dengan kode kosong, jadi isi `--kode` bila ingin mengaitkannya ke emiten. Jam postingan
dianggap WIB. Sumber dicatat sebagai `media sosial`, sehingga filter berita memberi skor sumber
sesuai, dan sumber asli yang disebut di postingan (mis. `[Sumber: Reuters]`) ditampilkan terpisah.
Butuh akses jaringan ke `stockbit.com`.

CSV harga: kolom `date`, `close` (atau `adj close`), `volume` (opsional).
CSV peristiwa: `id, tanggal, jam, judul, kategori, sumber_jenis, sentimen, url`
(`jam` dalam WIB, boleh kosong).

## Metodologi

1. **t=0**: hari bursa pertama pada/sesudah tanggal berita; bila `jam` ≥ 16:00 WIB, hari bursa berikutnya.
2. **Periode estimasi** t−130 s.d. t−11 (minimal 60 hari valid). Hari suspensi, hari tanpa transaksi
   dan hari pertama setelah jeda dibuang dari estimasi.
3. **Market model** `E(R_it) = α_i + β_i R_mt` dengan OLS terhadap return IHSG.
4. **AR** `R_it − E(R_it)`; **CAR** jumlah AR pada [−10,+10], [−1,+1], [0,+5], [−10,−1], [+2,+10].
5. **Uji-t** `t = CAR / (σ_AR √L)`, df = n_estimasi − 2; L = jumlah hari ber-AR di jendela.
   Lintas peristiwa: `t = CAAR / (sd(CAR_i)/√N)`, df = N − 1.
6. **Bacaan pola** (heuristik, |t| ≥ nilai kritis):
   CAR[−10,−1] signifikan → bergerak sebelum berita; CAR[−1,+1] signifikan dan CAR[+2,+10]
   searah → underreaction, berlawanan → overreaction; hanya CAR[−1,+1] → diserap cepat.

**Penyesuaian IDX.** Kalender memakai hari bursa IHSG. Hari ketika saham tidak punya data
(biasanya suspensi) diberi AR kosong; return hari pembukaan kembali adalah akumulasi dan ditandai.
Peristiwa yang t=0-nya jatuh saat suspensi tidak dinilai. Hari yang menyentuh batas ARA/ARB ditandai.
Batas ARA/ARB di `idx_rules.py` adalah nilai bawaan; cocokkan dengan ketentuan BEI yang berlaku.
Peristiwa lain dalam ±1 hari bursa ditandai *bertumpuk*.

## Gate 1: validasi terhadap spreadsheet

`run.py` menulis `output/<KODE>_validasi.xlsx`: satu sheet per peristiwa, berisi data periode
estimasi dan jendela, dengan α, β, σ, AR, CAR dan t yang dihitung ulang oleh rumus Excel
(`INTERCEPT`, `SLOPE`, `STEYX`, `SUMIFS`) di samping angka dari Python. Pada data uji,
selisih terbesar keduanya sekitar 10⁻¹³.

## Status terhadap brief

- [x] Mesin AR/CAR/uji-t otomatis, cocok dengan perhitungan manual
- [x] Grafik harga + penanda berita, panel event study (Streamlit)
- [x] CAAR per kategori (fitur V3, sudah tersedia di mesin)
- [ ] Grafik 1 emiten dengan minimal 20 berita bertanda: contoh ADHI baru memuat 9 peristiwa,
      dan saham ADHI disuspensi sejak akhir Agustus 2026, jadi kurang cocok sebagai emiten MVP
- [x] Data harga asli dari Yahoo Finance (`.JK` dan `^JKSE`, harga disesuaikan)
- [ ] V2: keterbukaan IDX otomatis, klasifikasi berita, PostgreSQL
- [x] V3: screener gerakan abnormal untuk seluruh saham IHSG yang likuid (`run_all.py`);
      pencocokan "tanpa berita" baru terhadap isu di dashboard, belum terhadap keterbukaan BEI
- [ ] V3: notifikasi

## Catatan cakupan

Screener Yahoo untuk bursa JKT memuat 839 saham dan melewatkan sebagian saham yang disuspensi.
`run_all.py` mengunduh terpisah emiten yang disebut di berkas isu. Screener hanya memindai saham
dengan median nilai transaksi ≥ Rp1 miliar per hari dan minimal 60 hari valid di periode estimasi.
