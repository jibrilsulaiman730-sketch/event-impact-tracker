"""Event Impact Tracker Saham IDX — aplikasi Streamlit (MVP).

Jalankan: streamlit run app.py
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from eit import data, stockbit
from eit.event_study import Config, aggregate_by, results_table, run_study

ROOT = Path(__file__).parent
WARNA = {"positif": "#2e7d32", "negatif": "#c62828", "netral": "#757575", "": "#1565c0"}

st.set_page_config(page_title="Event Impact Tracker Saham IDX", layout="wide")
st.title("Event Impact Tracker Saham IDX")
st.caption("Alat analisis, bukan rekomendasi beli/jual. Hasil event study menunjukkan asosiasi statistik "
           "pada jendela waktu tertentu, bukan bukti sebab-akibat.")


@st.cache_data(show_spinner="Mengambil postingan Stockbit…", ttl=3600)
def ambil_stockbit(url: str) -> dict:
    return stockbit.fetch_post(url)


with st.sidebar:
    st.header("Data")
    ticker = st.text_input("Kode emiten", "ADHI").strip().upper()
    sumber = st.radio("Sumber harga", ["Yahoo Finance (yfinance)", "CSV di folder data/", "Unggah CSV"])
    if sumber == "Unggah CSV":
        f_stock = st.file_uploader("Harga saham (date, close, volume)", type="csv")
        f_mkt = st.file_uploader("Harga IHSG (date, close)", type="csv")
    f_ev = st.file_uploader("Peristiwa (id, tanggal, jam, judul, kategori, sumber_jenis, sentimen, url)", type="csv")
    default_ev = ROOT / "data" / f"events_{ticker}.csv"
    sb_posts = st.session_state.setdefault("sb_posts", {})
    with st.expander("Ambil dari Stockbit", expanded=bool(sb_posts)):
        sb_url = st.text_input("Tautan postingan", placeholder="https://stockbit.com/post/37906257")
        sb_kat = st.text_input("Kategori peristiwa", "stockbit")
        if st.button("Ambil postingan") and sb_url:
            try:
                post = ambil_stockbit(sb_url)
                sb_posts[post["postid"]] = (post, sb_kat)
            except Exception as e:  # noqa: BLE001
                st.error(f"Gagal mengambil postingan: {e}")
        for pid, (post, kat) in list(sb_posts.items()):
            st.markdown(f"**{post['judul']}**  \n{post['nama']} · {post['tanggal']} {post['jam']} WIB · "
                        f"kode: {', '.join(post['kode']) or '—'} · sentimen {post['sentimen']}")
            if post["kode"] and ticker not in post["kode"]:
                st.caption(f"⚠ Postingan ini tidak menyebut {ticker}.")
            if post["klaim_samar"]:
                st.caption("⚠ Klaim samar: " + ", ".join(post["klaim_samar"]))
            with st.popover("Isi postingan"):
                st.text(post["isi"])
            if st.button("Hapus", key=f"sb_del_{pid}"):
                sb_posts.pop(pid)
                st.rerun()
        if sb_posts and st.button(f"Simpan ke data/events_{ticker}.csv"):
            rows = pd.concat([stockbit.to_event_row(p, k) for p, k in sb_posts.values()], ignore_index=True)
            st.success(f"{stockbit.append_csv(rows, default_ev)} peristiwa baru disimpan.")
    st.header("Metode")
    est = st.slider("Periode estimasi (hari bursa relatif)", -250, -11, (-130, -11))
    win = st.slider("Jendela peristiwa", -20, 20, (-10, 10))
    alpha = st.selectbox("Taraf signifikansi", [0.01, 0.05, 0.10], index=1)


@st.cache_data(show_spinner="Mengambil harga…", ttl=6 * 3600)
def ambil_yf(sym: str, start: str) -> pd.DataFrame:
    return data.load_yfinance(sym, start)


ev_src = f_ev if f_ev is not None else (default_ev if default_ev.exists() else None)
parts = [pd.read_csv(ev_src, dtype=str).fillna("")] if ev_src is not None else []
parts += [stockbit.to_event_row(p, k) for p, k in st.session_state["sb_posts"].values()]
if not parts:
    st.info(f"Unggah CSV peristiwa, simpan sebagai data/events_{ticker}.csv, atau ambil postingan Stockbit.")
    st.stop()
gab = pd.concat(parts, ignore_index=True).drop_duplicates("id", keep="first")
events = data.load_events(io.StringIO(gab.to_csv(index=False)))
start = (events["tanggal"].min() - pd.Timedelta(days=400)).date().isoformat()

try:
    if sumber == "Unggah CSV":
        if not (f_stock and f_mkt):
            st.info("Unggah CSV harga saham dan IHSG.")
            st.stop()
        stock, market = data.load_csv(f_stock), data.load_csv(f_mkt)
    elif sumber == "CSV di folder data/":
        fs, fm = ROOT / "data" / f"prices_{ticker}.csv", ROOT / "data" / "prices_IHSG.csv"
        if not (fs.exists() and fm.exists()):
            st.info(f"Simpan harga di {fs.relative_to(ROOT)} dan {fm.relative_to(ROOT)}.")
            st.stop()
        stock, market = data.load_csv(fs), data.load_csv(fm)
    else:
        stock, market = ambil_yf(ticker, start), ambil_yf(data.BENCHMARK, start)
except Exception as e:  # noqa: BLE001
    st.error(f"Harga tidak bisa dimuat: {e}")
    st.stop()

prices = data.merge_prices(stock, market)
cfg = Config(est_start=est[0], est_end=est[1], window=win, alpha=alpha)
results = run_study(prices, events, cfg)
tbl = results_table(results, events)
by_id = {r.id: r for r in results}

# ---------- Grafik harga + penanda berita ----------
st.subheader(f"{ticker}: harga, volume, dan berita")
fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.75, 0.25], vertical_spacing=0.03)
fig.add_trace(go.Scatter(x=prices.index, y=prices["close"], name="Harga", line=dict(width=1.5)), row=1, col=1)
fig.add_trace(go.Bar(x=prices.index, y=prices["volume"], name="Volume", marker_color="#90a4ae"), row=2, col=1)
mk = tbl.dropna(subset=["t0"]).query("t0 != ''").copy()
mk["harga"] = [prices["close"].ffill().get(pd.Timestamp(d)) for d in mk["t0"]]
fig.add_trace(go.Scatter(
    x=pd.to_datetime(mk["t0"]), y=mk["harga"], mode="markers", name="Berita",
    marker=dict(size=11, color=[WARNA.get(s, WARNA[""]) for s in mk["sentimen"]], line=dict(width=1, color="white")),
    customdata=mk[["id", "judul", "kategori", "sumber_jenis", "sentimen"]].to_numpy(),
    hovertemplate="<b>%{customdata[1]}</b><br>%{x|%d %b %Y}<br>%{customdata[2]} · %{customdata[3]} · %{customdata[4]}<extra>%{customdata[0]}</extra>",
), row=1, col=1)
fig.update_layout(height=520, margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h"), hovermode="closest")
sel = st.plotly_chart(fig, width="stretch", on_select="rerun", selection_mode="points", key="chart")

picked = None
try:
    pts = sel.selection.points if sel else []
    for p in pts:
        if p.get("customdata"):
            picked = p["customdata"][0]
except AttributeError:
    pass
ids = list(tbl["id"])
pilih = st.selectbox("Peristiwa (atau klik titik di grafik)", ids,
                     index=ids.index(picked) if picked in ids else 0,
                     format_func=lambda i: f"{i} · {tbl.set_index('id').loc[i, 't0']} · {tbl.set_index('id').loc[i, 'judul']}")

# ---------- Panel event study ----------
r = by_id[pilih]
row = tbl.set_index("id").loc[pilih]
st.subheader("Panel event study")
c1, c2 = st.columns([2, 1])
with c2:
    st.markdown(f"**{row['judul']}**")
    st.write(f"t=0: {row['t0'] or '—'} · {row['kategori']} · sumber {row['sumber_jenis'] or '—'} · sentimen {row['sentimen'] or '—'}")
    if isinstance(row["url"], str) and row["url"].startswith(("http://", "https://")):
        st.markdown(f"[Buka sumber]({row['url']})")
    if r.status != "ok":
        st.warning(r.status)
    else:
        st.write(f"α = {r.alpha:.5f} · β = {r.beta:.3f} · σ = {r.sigma:.4f} · n = {r.n_est}")
        st.info(r.bacaan)
        for f in r.flags:
            st.caption(f"⚠ {f}")
with c1:
    if r.path is not None:
        p = r.path
        f2 = make_subplots(specs=[[{"secondary_y": True}]])
        f2.add_trace(go.Bar(x=p["rel_day"], y=p["ar"] * 100, name="AR (%)", marker_color="#90caf9"))
        f2.add_trace(go.Scatter(x=p["rel_day"], y=p["car"] * 100, name="CAR (%)", mode="lines+markers"), secondary_y=False)
        f2.add_vline(x=0, line_dash="dot")
        f2.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10), xaxis_title="Hari bursa relatif terhadap t=0",
                         yaxis_title="%", legend=dict(orientation="h"))
        st.plotly_chart(f2, width="stretch")
if r.cars:
    st.dataframe(pd.DataFrame([{"Jendela": k[4:].replace("m", "-").replace("_", " s.d. "), "CAR (%)": v["car"] * 100,
                                "t": v["t"], "p": v["p"], "Signifikan": "ya" if v["signifikan"] else "tidak",
                                "Hari": v["L"], "Lengkap": "ya" if v["lengkap"] else "tidak"} for k, v in r.cars.items()]),
                 hide_index=True, width="stretch")

# ---------- Semua peristiwa ----------
st.subheader("Semua peristiwa")
cols = [c for c in ["id", "t0", "judul", "kategori", "sentimen", "car_m1_1", "t_m1_1", "sig_m1_1", "car_m10_10",
                    "sig_m10_10", "bacaan", "flags", "status"] if c in tbl.columns]
st.dataframe(tbl[cols], hide_index=True, width="stretch")

st.subheader("Rata-rata reaksi per kategori (CAAR [-1, +1])")
st.dataframe(aggregate_by(results, events, "kategori", (-1, 1), cfg), hide_index=True, width="stretch")
st.download_button("Unduh hasil (CSV)", tbl.to_csv(index=False), f"{ticker}_hasil.csv", "text/csv")
