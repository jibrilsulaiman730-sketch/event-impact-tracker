# Dampak berita rencana kenaikan harga Pertalite 2027 ke saham terkait

*Disusun 15 Des 2026. Alat analisis, bukan rekomendasi beli/jual.*

**Berita:** Reuters melaporkan pemerintah mempertimbangkan kenaikan BBM subsidi pada Januari 2027: Pertalite sekitar +20%, solar sekitar +30%, dan bisa meluas ke Elpiji 3 kg. Statusnya masih **usulan**; keputusan ada di tangan Presiden. Stockbit mengunggahnya pukul 12:05 WIB, saat jeda siang bursa ([postingan](https://stockbit.com/post/37906257)).

## Kesimpulan singkat

1. **Pola historis lemah.** Pada tiga kenaikan BBM sebelumnya, hampir tidak ada kelompok saham yang bergerak abnormal secara signifikan begitu korelasi antar-saham diperhitungkan.
2. **Arahnya cukup konsisten** untuk tiga kelompok: **konsumer & ritel**, **otomotif**, dan **pembiayaan kendaraan** cenderung negatif di jendela [−10, +10] pada ketiga peristiwa. Besarnya kecil (sekitar −1% s.d. −6%).
3. **Distribusi BBM & energi** tidak konsisten: positif pada 2022, tetapi itu terdorong reli harga minyak saat itu (MEDC +36% sebelum pengumuman).
4. **Pagi ini (sebelum postingan Stockbit)** konsumer dan pembiayaan sudah melemah lebih dari pasar. Namun waktu terbit artikel Reuters tidak diketahui, jadi pelemahan ini belum bisa dikaitkan dengan berita.
5. **Sesi 2 (sesudah postingan)** reaksinya kecil dan tidak signifikan: konsumer −0,4%, pembiayaan −0,4%, otomotif +0,3%. Arahnya sebagian sesuai pola historis, tetapi pasar belum bereaksi kuat terhadap usulan yang belum final.

## Metode

Dapat dijalankan ulang: `python analisis/bbm_kenaikan.py --tanggal 2026-12-15 --jam 12:05`. Hasil CSV ditulis ke `output/bbm/`.

- Event study market model terhadap IHSG (mesin `eit/event_study.py`): estimasi t−130 s.d. t−11, CAR dan uji-t.
- Agar korelasi antar-saham pada tanggal yang sama tidak membesarkan t, tiap kelompok dihitung sebagai **portofolio bobot sama**. Uji per saham yang digabung tanpa koreksi ini memberi t yang jauh lebih besar dan menyesatkan.
- Peristiwa pembanding (t=0 = hari bursa pertama setelah pengumuman):

| Peristiwa | Pengumuman | t=0 | Kenaikan |
|---|---|---|---|
| 2013-06 | 21 Jun 2013, malam | 24 Jun 2013 | Premium Rp4.500→6.500, solar Rp4.500→5.500 |
| 2014-11 | 17 Nov 2014, malam | 18 Nov 2014 | Premium Rp6.500→8.500, solar Rp5.500→7.500 |
| 2022-09 | 3 Sep 2022 (Sabtu) | 5 Sep 2022 | Pertalite Rp7.650→10.000, solar Rp5.150→6.800 |

- Kelompok saham:
  - **Distribusi BBM & energi:** AKRA, ELSA, PGAS, ESSA, MEDC
  - **Otomotif & suku cadang:** ASII, AUTO, DRMA, MPMX, IMAS, SMSM, GJTL
  - **Pembiayaan kendaraan:** ADMF, BFIN, WOMF, CFIN
  - **Transportasi & logistik:** BIRD, ASSA, SMDR, TMAS, WEHA, TRJA
  - **Konsumer & ritel:** UNVR, ICBP, INDF, MYOR, AMRT, MIDI, ACES, RALS, LPPF, SIDO
  - **Bank:** BBRI, BMRI, BBCA
- Saham yang belum tercatat atau datanya kurang pada tahun itu otomatis dilewati.

## Hasil historis (portofolio per kelompok)

CAR [−10, +10]; tanda * berarti signifikan pada 5%.

| Kelompok | 2013-06 | 2014-11 | 2022-09 | Searah? |
|---|---|---|---|---|
| Konsumer & ritel | −6,1% (t=−0,7) | −1,7% (t=−0,7) | −1,6% (t=−0,4) | negatif 3/3 |
| Otomotif & suku cadang | −0,8% (t=−0,2) | −4,6% (t=−1,4) | −0,1% (t=−0,0) | negatif 3/3 |
| Pembiayaan kendaraan | −1,0% (t=−0,2) | −1,8% (t=−0,3) | −4,2% (t=−0,6) | negatif 3/3 |
| Transportasi & logistik | −5,8% (t=−1,1) | +5,2% (t=0,7) | −14,7% (t=−1,6) | campur |
| Distribusi BBM & energi | −3,6% (t=−0,8) | −1,2% (t=−0,3) | +10,6% (t=1,1) | campur |
| Bank | −0,1% (t=−0,0) | +0,2% (t=0,1) | +7,6% (t=1,8) | campur |

Hanya dua angka yang signifikan, dan keduanya untuk distribusi BBM & energi pada 2013: CAR [−10, −1] −6,6% (t=−2,2) dan CAR [0, +5] +5,3% (t=2,4). Turun sebelum pengumuman lalu pulih sesudahnya.

### Peristiwa 2022 per saham (paling mirip: Pertalite)

Reaksi [−1, +1] yang terbesar:

- **Negatif:** ACES −8,4%, BFIN −5,5%, WEHA −5,3%, MYOR −5,1%, SMDR −4,6%, CFIN −3,9%, DRMA −3,6%
- **Positif:** MEDC +10,6%, PGAS +7,3%, ESSA +6,9%, ELSA +4,9%

Tidak ada satu pun yang signifikan secara individual.

## Reaksi hari ini

Data Yahoo per 11:55 WIB, yaitu sesi 1, **sebelum** postingan Stockbit 12:05. IHSG −0,66%.

| Kelompok | Rata-rata AR pagi | Yang paling lemah |
|---|---|---|
| Pembiayaan kendaraan | −1,9% | CFIN −6,1%, WOMF −1,6% |
| Konsumer & ritel | −1,3% | AMRT −3,5%, UNVR −3,2%, MYOR −1,9% |
| Transportasi & logistik | −0,7% | TRJA −1,4% |
| Distribusi BBM & energi | −0,7% | ESSA −1,7% (LPG) |
| Otomotif & suku cadang | −0,0% | MPMX −0,7% |
| Bank | +1,0% | — |

AR = return − β × return IHSG, dengan β dari 130 hari bursa terakhir.

### Sesi 2: sesudah postingan Stockbit

Harga terakhir sesi 1 (11:55 WIB) dibandingkan dengan penutupan (bar 16:05 WIB). Inilah ukuran paling bersih untuk reaksi terhadap postingan, karena postingan terbit saat jeda siang. IHSG −0,19%.

| Kelompok | Rata-rata AR sesi 2 | t (perkiraan) | Saham yang turun | Yang paling lemah |
|---|---|---|---|---|
| Konsumer & ritel | −0,43% | −1,0 | 6 dari 10 | SIDO −1,6%, MIDI −1,6%, UNVR −1,2% |
| Pembiayaan kendaraan | −0,43% | −0,6 | 2 dari 4 | BFIN −1,8% |
| Transportasi & logistik | −0,29% | −0,4 | 2 dari 6 | TRJA −1,9% |
| Bank | −0,25% | −0,3 | 2 dari 3 | BBCA −1,1% |
| Distribusi BBM & energi | +0,07% | +0,1 | 2 dari 5 | AKRA +0,6%, PGAS +0,5% (naik) |
| Otomotif & suku cadang | +0,30% | +0,6 | 0 dari 7 | ASII +1,1% (naik) |

t dihitung dari simpangan baku residual harian portofolio kelompok × √0,45 (porsi sesi 2 dan penutupan dalam satu hari bursa). Ini perkiraan kasar.

**Bacaan:** tidak ada reaksi yang signifikan. Konsumer & ritel dan pembiayaan kendaraan sedikit melemah, searah dengan pola historis. Otomotif justru naik, dan distribusi BBM datar. Pasar tampaknya memperlakukan berita ini sebagai usulan yang belum final, atau sudah mengantisipasinya.

## Catatan dan keterbatasan

- **Peristiwa pembanding tercampur kejadian lain.**
  - Juni 2013: taper tantrum.
  - 18 Nov 2014: BI menaikkan suku bunga sehari setelah pengumuman.
  - Agustus 2022: BI menaikkan suku bunga di jendela sebelum pengumuman, ditambah reli komoditas.
- **Hanya tiga peristiwa.** Pola "searah 3/3" bisa kebetulan.
- **Tahap berita berbeda.** Ini baru usulan, sedangkan pembandingnya pengumuman final. Kenaikan BBM biasanya sudah ramai dibahas berminggu-minggu sebelumnya, jadi reaksi saat pengumuman cenderung kecil karena sudah diantisipasi.
- **Saluran dampak yang masuk akal:**
  - Inflasi dan daya beli menekan konsumer, ritel, dan motor.
  - Permintaan motor yang melemah menekan pembiayaan kendaraan.
  - Biaya solar menekan logistik.
  - Selisih harga BBM subsidi dan nonsubsidi yang menyempit bisa menguntungkan penjual BBM nonsubsidi (AKRA).

  Ini hipotesis yang perlu diuji, bukan hasil di atas.
