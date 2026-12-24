# Smart Money Swing Tool (web app lokal)

Alat bantu swing trading saham IDX yang menggabungkan **harga** dengan **jejak dana asing** (dari file
Ringkasan Saham BEI yang gratis) dan, bila ada, **broker summary** (diimpor manual). Fungsinya
menyaring kandidat, bukan memberi sinyal beli atau jual.

> Alat analisis pribadi, **bukan rekomendasi beli/jual**. Asing ≠ smart money. Semua ambang adalah
> tebakan awal sampai dibuktikan lewat backtest.

## Cara pakai (Windows)

1. Pasang Python 3.10+ dari python.org (centang **Add Python to PATH**).
2. Ekstrak zip ini, misalnya ke `Documents\smart-money-web`.
3. Klik dua kali **`jalankan_web.bat`**. Pertama kali akan memasang library (butuh internet ±1 menit).
   Browser terbuka di `http://127.0.0.1:5000`.
4. Mau coba dulu tanpa data asli? Klik **`buat_data_contoh.bat`** (data sintetis, kode fiktif berawalan Z),
   lalu jalankan `jalankan_web.bat` lagi.

Alur harian:
1. Unduh **Ringkasan Saham** dari idx.co.id setelah bursa tutup (jangan ganti nama file, karena tanggal dibaca dari nama).
2. Taruh di `data\inbox` (otomatis diimpor saat aplikasi dibuka) **atau** unggah dari halaman *Pengaturan & data*.
3. Buka **Alarm** → klik saham → **Chart** → cek **Berita** → **Rencana trading** → catat di **Jurnal**.
4. Konfirmasi 3–5 kandidat teratas lewat broker summary di aplikasi sekuritas. Kalau mau, ekspor ke CSV
   (format: `templates/broker_summary_template.csv`) dan impor supaya Top 3 broker muncul di chart.

macOS/Linux: `./jalankan_web.sh`.

Kalau muncul *"No module named venv"* atau *"Python belum terpasang"*: perintah `python` di komputer Anda menunjuk
ke Python lama (mis. bawaan MGLTools atau ArcGIS). `jalankan_web.bat` mencari Python 3.10+ lewat `py` launcher dan
folder instalasi standar; bila tidak ketemu, pasang Python 3.12 dari python.org lalu jalankan lagi.

## Online (deploy ke internet)

Aplikasi ini juga bisa dijalankan sebagai situs web sungguhan, misalnya di Render.

| Variabel | Fungsi |
|---|---|
| `DASHBOARD_PASSWORD` | **Wajib untuk publik.** Login (HTTP Basic). Tanpa ini siapa pun yang tahu URL bisa melihat & mengubah data |
| `DASHBOARD_USER` | Nama pengguna, bawaan `admin` |
| `SMW_DATA_DIR` | Folder database, pengaturan, dan inbox. Arahkan ke disk persisten (mis. `/var/data`) |
| `SMW_DEMO` | `1` = isi data contoh sintetis bila database kosong |
| `PORT` | Diisi otomatis oleh hosting |

- **Render**: `render.yaml` di akar repo sudah memuat layanan `smart-money-web` (Docker, region Singapura,
  health check `/healthz`). Render → New → Blueprint → pilih repo.
- **Docker di mana saja**: `docker build -t smw . && docker run -p 8000:8000 -e DASHBOARD_PASSWORD=... -v smw:/app/data smw`
- **Tanpa Docker**: `pip install -r requirements.txt && gunicorn wsgi:app --bind 0.0.0.0:8000 --workers 1 --threads 4`

Catatan: paket gratis Render tidak punya disk, jadi data yang diunggah dan jurnal hilang setiap kali layanan
restart atau di-deploy ulang. Untuk pemakaian harian pakai paket berbayar + disk (lihat komentar di `render.yaml`),
atau jalankan lokal. Pakai 1 worker saja (SQLite + cache di memori).

## Halaman

| Halaman | Isi |
|---|---|
| Alarm | Daftar saham skor ≥ ambang, status baru/tetap/keluar, hari beruntun, tanda (nego, serap panik, kapitulasi, lonjakan, averaging up, pasif). Panel detail: alasan sinyal **dan** bukti penyeimbang. |
| Chart saham | Candle + net asing kumulatif organik + avg beli asing 20H/60H + (opsional) avg beli & net kumulatif Top 3 broker. Penanda N (nego), Serap, Kapit, A (alarm), 5x (lonjakan). Heatmap konsistensi 4 minggu / 5 hari. Inventory per broker satu per satu, karakter broker, konsentrasi. |
| Berita sektor | Input berita manual, label dampak dan status (Fakta/Wacana/Analisis/Rumor). Sentimen sektor berbobot; Rumor tidak dihitung. |
| Rencana trading | Lot dari risiko % modal, stop dari struktur, 2 target, R:R, peringatan likuiditas, daftar periksa, pemicu keluar, simpan ke jurnal. |
| Watchlist & jurnal | Pantauan + titik batal, jurnal transaksi, win rate, rata-rata R, kepatuhan stop. |
| Backtest | Return 5/10/20 hari setelah sinyal vs pembanding, per skor, per kriteria, per grup kapitalisasi. |
| Pengaturan & data | Status data & hari bolong, impor file, semua ambang bisa diubah. |

## Metodologi v2 (perubahan dari screener v1)

- **Nego tidak menambah skor.** Porsi nego ≥ 10% = tanda "cek broker"; ≥ 30% = dikeluarkan dari alarm.
- **Serap saat panik** jadi kriteria sendiri (turun ≥ 2% tapi asing net beli ≥ 8% volume). Pada hari itu
  `tutup_kuat` dan `belum_lari` dinetralkan, jadi pola seperti BBCA 11 Des tidak dihukum. Kebalikannya ditandai **kapitulasi**.
- **z-score net asing** vs 20 hari saham itu sendiri menggantikan ambang absolut Rp1 M (fallback ke aturan v1 bila riwayat < 20 hari).
  Peringkat juga dipisah per grup: Big cap / Mid cap / Lapis dua.
- **Asing tidak lagi wajib** (`wajib_asing = tidak`) supaya saham yang diakumulasi lokal tidak otomatis terbuang. Bisa dinyalakan lagi.
- **Horizon 20 & 60 hari**: konsistensi net beli ≥ 60% hari, rasio akumulator (net/total asing ≥ 30%), kotak akumulasi
  (rentang ≤ 7%, ≥ 20 hari, perubahan ≤ 3%, net asing positif) dengan status di dalam box / breakout / breakdown.
- **Averaging up**: avg beli asing 20H ≥ 5% di atas avg 60H dan harga mendekati avg 20H → tanda fase partisipasi lanjut.
- **Lonjakan volume** (> 5× median 20H) dikeluarkan dari flow organik dan dari backtest.
- **Aliran pasif**: ditandai bila ≥ 80% dari 30 big cap dibeli asing pada hari yang sama, atau dalam ±3 hari dari tanggal
  rebalancing indeks yang Anda isi di Pengaturan (`tanggal_rebalancing`).
- **Data bolong**: hari bursa tanpa file ditampilkan; isi `hari_libur` agar libur bursa tidak dianggap bolong.

Skor maks 10 = 5 harian (asing_beli, tutup_kuat, belum_lari, trx_besar, serap_panik) + 5 multi-horizon
(asing_konsisten, akumulator, volume_naik, trx_membesar, kotak_akumulasi). Alarm default: skor ≥ 5.

### Aturan backtest

- Masuk di **open hari bursa berikutnya**, keluar di close setelah H hari.
- Pembanding = rata-rata return semua saham likuid yang masuk di hari yang sama (file BEI tidak memuat IHSG).
- Saham yang hilang dari data sebelum H hari (delisting/suspensi) tetap dihitung di close terakhir dan dilaporkan.
- Hari lonjakan volume dikeluarkan. Kolom *kena stop* = low menyentuh harga masuk × (1 − 5%).
- Butuh minimal ±60 hari data agar bermakna; idealnya 6–12 bulan. File lama juga bisa diimpor sekaligus.

## Keterbatasan yang perlu diingat

- Ringkasan Saham hanya memuat total asing, **tidak per broker**. Foreign buy/sell juga ikut memuat transaksi nego.
- Akumulasi institusi lokal tidak terlihat tanpa broker summary. Satu institusi juga bisa memecah order ke banyak kode broker.
- Data harian (EOD), bukan intraday. Flow itu lagging; makro, MSCI, UMA/suspensi, dan tekanan IHSG bisa mengalahkan flow.
- Rasio akumulator 30% berasal dari aturan broker; untuk total asing ambang ini bisa terlalu ketat. Cek di Backtest.

## Struktur

```
app.py                 server Flask + API (login, /healthz)
wsgi.py                titik masuk produksi (gunicorn)
Dockerfile             image untuk hosting
core/ingest.py         impor Ringkasan Saham & broker CSV, cek hari bolong
core/sinyal.py         metrik, skor harian & multi-horizon, tanda, alarm
core/backtest.py       backtest anti-bias
core/broker.py         Top 3, avg beli, karakter broker, konsentrasi
core/settings.py       ambang default (disimpan ke data/pengaturan.json)
static/                antarmuka (HTML/CSS/JS, chart: TradingView Lightweight Charts, lisensi Apache 2.0)
tools/buat_data_contoh.py  generator data sintetis
tests/test_inti.py     uji logika inti
data/                  database SQLite & inbox (dibuat otomatis)
```
