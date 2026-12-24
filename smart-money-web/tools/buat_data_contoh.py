"""Buat data CONTOH (sintetis, kode saham fiktif berawalan Z) untuk mencoba aplikasi.

    python tools/buat_data_contoh.py            -> 120 hari bursa, 150 saham ke data/inbox
    python tools/buat_data_contoh.py --hari 60

Format kolom meniru file Ringkasan Saham BEI (28 kolom). JANGAN dipakai untuk analisis nyata.
"""
import argparse
import datetime as dt
import os
import random

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KOLOM = ["No", "Kode Saham", "Nama Perusahaan", "Remarks", "Sebelumnya", "Open Price",
         "Tanggal Perdagangan Terakhir", "First Trade", "Tertinggi", "Terendah", "Penutupan", "Selisih",
         "Volume", "Nilai", "Frekuensi", "Index Individual", "Offer", "Offer Volume", "Bid", "Bid Volume",
         "Listed Shares", "Tradeble Shares", "Weight For Index", "Foreign Sell", "Foreign Buy",
         "Non Regular Volume", "Non Regular Value", "Non Regular Frequency"]


def fraksi(p):
    return 1 if p < 200 else 2 if p < 500 else 5 if p < 2000 else 10 if p < 5000 else 25


def bulat(p):
    f = fraksi(p)
    return max(50, round(p / f) * f)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--hari", type=int, default=120)
    ap.add_argument("--saham", type=int, default=150)
    ap.add_argument("--out", default=os.path.join(BASE, "data", "inbox"))
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    rng = np.random.default_rng(a.seed)
    random.seed(a.seed)
    os.makedirs(a.out, exist_ok=True)

    huruf = "ABCDEFGHIJKLMNOPRSTUVWY"
    kode = sorted({"Z" + "".join(random.choices(huruf, k=3)) for _ in range(a.saham * 2)})[:a.saham]
    n = len(kode)
    harga = rng.choice([80, 150, 300, 700, 1500, 3000, 6000, 9000], n) * rng.uniform(.8, 1.2, n)
    listed = rng.choice([1e9, 5e9, 2e10, 5e10, 1e11], n)
    likuid = rng.uniform(.2, 3, n)  # skala aktivitas
    # pola: 0 acak, 1 akumulasi senyap (box + asing beli), 2 distribusi, 3 serap panik sesekali
    pola = np.zeros(n, int)
    idx = rng.permutation(n)
    pola[idx[:12]] = 1
    pola[idx[12:20]] = 2
    pola[idx[20:26]] = 3
    mulai_akum = rng.integers(a.hari // 3, a.hari - 25, n)

    tgl = []
    d = dt.date(2026, 12, 18)
    while len(tgl) < a.hari:
        if d.weekday() < 5:
            tgl.append(d)
        d -= dt.timedelta(days=1)
    tgl.reverse()

    broker_rows = []
    brokers = ["AK", "BK", "CC", "DX", "KZ", "MG", "PD", "RX", "YP", "ZP", "XL", "NI"]
    for t_i, t in enumerate(tgl):
        prev = harga.copy()
        drift = rng.normal(0, .018, n)
        akum = (pola == 1) & (t_i >= mulai_akum)
        drift[akum] = rng.normal(0, .006, akum.sum())  # harga tenang saat akumulasi
        markup = (pola == 1) & (t_i >= mulai_akum + 22)
        drift[markup] += .012
        drift[pola == 2] -= .003
        harga = np.array([bulat(p * (1 + x)) for p, x in zip(prev, drift)], float)
        hi = np.array([bulat(max(p, c) * (1 + abs(rng.normal(0, .008)))) for p, c in zip(prev, harga)])
        lo = np.array([bulat(min(p, c) * (1 - abs(rng.normal(0, .008)))) for p, c in zip(prev, harga)])
        op = np.array([bulat(p * (1 + rng.normal(0, .004))) for p in prev])
        vol = (likuid * rng.lognormal(16, .45, n) / np.sqrt(harga / 100)).round(-2)
        vol[akum] *= 1.25
        spike = rng.random(n) < .006
        vol[spike] *= 7
        nilai = vol * (hi + lo + harga) / 3
        frek = np.maximum(10, nilai / rng.uniform(4e6, 12e6, n)).round()
        frek[akum] *= .75  # order lebih besar
        fb = vol * rng.uniform(.05, .35, n)
        fs = vol * rng.uniform(.05, .35, n)
        fb[akum] += vol[akum] * .12
        fs[pola == 2] += vol[pola == 2] * .08
        panik = (pola == 3) & (rng.random(n) < .05)
        harga[panik] = np.array([bulat(p * .965) for p in prev[panik]])
        lo[panik] = np.minimum(lo[panik], harga[panik])
        fb[panik] += vol[panik] * .2
        nego = rng.random(n) < .04
        nr_vol = np.where(nego, vol * rng.uniform(.1, .6, n), 0).round(-2)
        nr_val = nr_vol * harga
        nr_frek = np.where(nego, rng.integers(1, 6, n), 0)
        vol_tot, nilai_tot, frek_tot = vol + nr_vol, nilai + nr_val, frek + nr_frek

        df = pd.DataFrame({
            "No": range(1, n + 1), "Kode Saham": kode, "Nama Perusahaan": [f"PT Contoh {k} Tbk" for k in kode],
            "Remarks": "", "Sebelumnya": prev.round(), "Open Price": op, "Tanggal Perdagangan Terakhir": t.strftime("%d %b %Y"),
            "First Trade": op, "Tertinggi": hi, "Terendah": lo, "Penutupan": harga, "Selisih": harga - prev.round(),
            "Volume": vol_tot, "Nilai": nilai_tot.round(), "Frekuensi": frek_tot, "Index Individual": 0,
            "Offer": harga + 1, "Offer Volume": 0, "Bid": harga, "Bid Volume": 0, "Listed Shares": listed,
            "Tradeble Shares": listed * .4, "Weight For Index": 0, "Foreign Sell": fs.round(-2), "Foreign Buy": fb.round(-2),
            "Non Regular Volume": nr_vol, "Non Regular Value": nr_val.round(), "Non Regular Frequency": nr_frek,
        })[KOLOM]
        df.to_excel(os.path.join(a.out, f"Ringkasan Saham-{t:%Y%m%d}.xlsx"), index=False)

        # broker summary contoh untuk 3 saham akumulasi pertama
        for k_i in idx[:3]:
            lot_tot = vol[k_i] / 100
            akumulasi = akum[k_i]
            for b in brokers:
                w = rng.uniform(.02, .15)
                bl = lot_tot * w * (1.8 if (akumulasi and b in ("AK", "BK", "KZ")) else 1)
                jl = lot_tot * rng.uniform(.02, .15)
                bf = max(1, bl / (rng.uniform(40, 80) if b in ("AK", "BK", "KZ") else rng.uniform(5, 20)))
                jf = max(1, jl / rng.uniform(5, 20))
                broker_rows.append([t.isoformat(), kode[k_i], b, round(bl), round(bl * 100 * harga[k_i]), round(bf),
                                    round(jl), round(jl * 100 * harga[k_i]), round(jf)])
    pd.DataFrame(broker_rows, columns=["tanggal", "kode", "broker", "beli_lot", "beli_nilai", "beli_frek",
                                       "jual_lot", "jual_nilai", "jual_frek"]).to_csv(
        os.path.join(a.out, "broker_contoh.csv"), index=False)
    print(f"Selesai: {len(tgl)} file Ringkasan Saham + broker_contoh.csv di {a.out}")
    print("Saham pola akumulasi (fiktif):", ", ".join(kode[i] for i in idx[:12]))


if __name__ == "__main__":
    main()
