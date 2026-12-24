/* Smart Money Swing Tool – frontend (vanilla JS, tanpa build step) */
const $ = (s, el = document) => el.querySelector(s);
const main = $("#main");
const state = { kode: null, tanggal: null, alarmMode: "alarm" };

// ------------------------------------------------------------ util
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (v, d = 0) => (v == null || isNaN(v) ? "–" : Number(v).toLocaleString("id-ID", { minimumFractionDigits: d, maximumFractionDigits: d }));
const pct = (v, d = 1) => (v == null || isNaN(v) ? "–" : (v * 100).toFixed(d).replace(".", ",") + "%");
const spct = (v, d = 1) => (v == null || isNaN(v) ? "–" : (v > 0 ? "+" : "") + pct(v, d));
const rpM = (v) => (v == null || isNaN(v) ? "–" : (v >= 0 ? "+" : "") + num(v / 1e9, 1) + " M");
const cls = (v) => (v > 0 ? "pos" : v < 0 ? "neg" : "mut");
// path relatif ("api/..."), supaya jalan di "/" maupun saat dipasang di "/smart-money/" dalam dashboard
async function api(url, opt = {}) {
  const r = await fetch(url.replace(/^\//, ""), opt);
  const j = await r.json();
  if (!r.ok && j.error) throw new Error(j.error);
  return j;
}
const post = (url, body) => api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
function toast(msg) { const t = $("#toast"); t.innerHTML = msg; t.style.display = "block"; clearTimeout(t._h); t._h = setTimeout(() => (t.style.display = "none"), 4500); }

// ------------------------------------------------------------ router
const pages = { alarm, chart, berita, rencana, jurnal, backtest, pengaturan };
async function route() {
  const [p, arg] = (location.hash.slice(1) || "alarm").split("/");
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("on", a.dataset.p === p));
  if (arg) state.kode = decodeURIComponent(arg).toUpperCase();
  main.innerHTML = '<p class="mut">Memuat…</p>';
  try { await (pages[p] || alarm)(); } catch (e) { main.innerHTML = `<div class="note err">Error: ${esc(e.message)}</div>`; }
}
window.addEventListener("hashchange", route);

async function sideStatus() {
  const s = await api("/api/status");
  if (s.dashboard) $("#dash-link").style.display = "block";
  $("#side-status").innerHTML = s.jumlah_hari
    ? `Data: <b>${s.jumlah_hari}</b> hari<br>${s.dari} → ${s.sampai}${s.bolong.length ? `<br><span class="warn">⚠ ${s.bolong.length} hari bursa bolong</span>` : ""}`
    : '<span class="warn">Belum ada data. Buka Pengaturan & data.</span>';
  return s;
}

// ------------------------------------------------------------ 1. ALARM
async function alarm() {
  const st = await sideStatus();
  if (!st.jumlah_hari) return noData();
  const tgl = state.tanggal || st.sampai;
  const d = await api(`/api/alarm?mode=${state.alarmMode}&tanggal=${tgl}`);
  const r = d.ringkas;
  main.innerHTML = `
  <h1>Alarm</h1>
  <p class="sub">Saham likuid yang skornya ≥ ${d.ambang}/10 (5 harian + 5 multi-horizon), tanpa nego dominan & tanpa lonjakan volume. Tanggal
    <select id="tgl">${st.tanggal.slice().reverse().map((t) => `<option ${t === d.tanggal ? "selected" : ""}>${t}</option>`).join("")}</select></p>
  ${st.bolong.length ? `<div class="note">⚠ Ada ${st.bolong.length} hari bursa tanpa file (mis. ${st.bolong.slice(-3).join(", ")}). Hitungan multi-hari bisa bolong. Isi di Pengaturan, atau tandai sebagai hari libur.</div>` : ""}
  ${r.pasif ? `<div class="note">⚠ Kemungkinan aliran pasif hari ini (big cap dibeli asing ${pct(r.breadth_bigcap, 0)} atau dekat tanggal rebalancing). Turunkan bobot sinyal asing.</div>` : ""}
  <div class="row">
    <div class="card kpi"><b>${r.alarm}</b><span>masuk alarm</span></div>
    <div class="card kpi"><b class="pos">${r.baru}</b><span>baru masuk</span></div>
    <div class="card kpi"><b class="neg">${r.keluar}</b><span>keluar daftar</span></div>
    <div class="card kpi"><b>${r.likuid}</b><span>saham likuid</span></div>
    <div class="card kpi"><b>${r.likuid_asing_beli}</b><span>likuid & asing net beli</span></div>
  </div>
  <div class="grid2" style="margin-top:16px">
    <div class="card">
      <div class="tabs">${[["alarm", "Alarm"], ["likuid", "Semua likuid"], ["semua", "Semua saham"]].map(([k, l]) => `<button data-m="${k}" class="${state.alarmMode === k ? "on" : ""}">${l}</button>`).join("")}
        <input id="cari" placeholder="cari kode…" style="margin-left:auto;width:140px"></div>
      <div class="scroll"><table id="tbl"><thead><tr>
        <th class="l">Status</th><th class="l">Kode</th><th class="l">Grup</th><th>Close</th><th>Ubah</th><th>Net asing</th><th>z</th>
        <th>Skor H</th><th>Skor M</th><th>Total</th><th>Konsisten 20H</th><th>vs avg asing 60H</th><th class="l">Box</th><th class="l">Tanda</th><th class="l">Berita</th></tr></thead>
        <tbody>${d.baris.map(rowAlarm).join("") || `<tr><td colspan="15" class="mut">Tidak ada saham.</td></tr>`}</tbody></table></div>
    </div>
    <div class="card" id="detail"><p class="mut">Klik baris untuk melihat alasan sinyal dan bukti penyeimbangnya.</p></div>
  </div>`;
  $("#tgl").onchange = (e) => { state.tanggal = e.target.value; alarm(); };
  main.querySelectorAll("[data-m]").forEach((b) => (b.onclick = () => { state.alarmMode = b.dataset.m; alarm(); }));
  $("#cari").oninput = (e) => { const q = e.target.value.toUpperCase(); main.querySelectorAll("#tbl tbody tr").forEach((tr) => (tr.style.display = tr.dataset.k?.includes(q) ? "" : "none")); };
  main.querySelectorAll("#tbl tbody tr[data-k]").forEach((tr) => (tr.onclick = () => {
    main.querySelectorAll("tr.sel").forEach((x) => x.classList.remove("sel")); tr.classList.add("sel"); detailAlarm(tr.dataset.k, d.tanggal);
  }));
}
function tanda(r) {
  const b = [];
  if (r.serap_panik) b.push('<span class="badge b-pos">serap panik</span>');
  if (r.kapitulasi) b.push('<span class="badge b-neg">kapitulasi</span>');
  if (r.nego_dominan) b.push(`<span class="badge b-neg">nego ${pct(r.nego_pct, 0)}</span>`);
  else if (r.nego_cek) b.push(`<span class="badge b-warn">cek broker: nego ${pct(r.nego_pct, 0)}</span>`);
  if (r.lonjakan) b.push('<span class="badge b-pur">lonjakan 5x</span>');
  if (r.averaging_up) b.push('<span class="badge b-warn">averaging up</span>');
  if (r.pasif) b.push('<span class="badge">pasif?</span>');
  if (r.n_hist < 20) b.push('<span class="badge">riwayat &lt;20H</span>');
  return b.join("");
}
function rowAlarm(r) {
  const st = r.status === "baru" ? '<span class="badge b-pos">baru</span>' : r.status === "tetap" ? `<span class="badge b-acc">${r.beruntun} hari</span>` : r.status === "keluar" ? '<span class="badge b-neg">keluar</span>' : "";
  const b = r.berita || {};
  return `<tr data-k="${esc(r.kode)}" class="${r.status === "keluar" ? "muted-sec" : ""}">
    <td class="l">${st}</td><td class="l"><b>${esc(r.kode)}</b></td><td class="l mut">${esc(r.grup)}</td>
    <td>${num(r.close)}</td><td class="${cls(r.chg)}">${spct(r.chg)}</td><td class="${cls(r.net_rp)}">${rpM(r.net_rp)}</td>
    <td>${num(r.z_asing, 1)}</td><td>${r.skor_harian}</td><td>${r.skor_multi}</td><td><b>${r.skor}</b></td>
    <td>${pct(r.konsisten_p, 0)}</td><td class="${cls(-r.vs_avg_asing)}">${spct(r.vs_avg_asing)}</td>
    <td class="l">${esc(r.box_status || "")}</td><td class="l">${tanda(r)}</td>
    <td class="l">${b.positif ? `<span class="pos">+${b.positif}</span> ` : ""}${b.negatif ? `<span class="neg">−${b.negatif}</span>` : ""}</td></tr>`;
}
async function detailAlarm(kode, tgl) {
  const el = $("#detail");
  el.innerHTML = '<p class="mut">Memuat…</p>';
  const d = await api(`/api/saham/${kode}?tanggal=${tgl}`);
  el.innerHTML = detailHtml(d) + `<div class="row" style="margin-top:12px">
    <button class="pri" onclick="location.hash='chart/${kode}'">Buka chart</button>
    <button onclick="addWatch('${kode}')">+ Watchlist</button>
    <button onclick="location.hash='rencana/${kode}'">Buat rencana</button></div>`;
}
function detailHtml(d) {
  const x = d.detail;
  return `<h2 style="margin-top:0">${esc(d.kode)} <span class="mut" style="font-weight:400">${esc(d.nama || "")}</span></h2>
  <div class="mut">Close ${num(x.close)} (${spct(x.chg)}) · ${esc(x.grup)} · skor <b>${x.skor}</b>/10</div>
  <h3>Kriteria</h3>${Object.entries(x.kriteria).map(([k, v]) => `<div class="crit"><span>${esc(x.label[k])}</span><span class="${v ? "pos" : "mut"}">${v ? "✔" : "–"}</span></div>`).join("")}
  <h3>Angka kunci</h3>
  <div class="crit"><span>Net asing hari ini</span><span class="${cls(x.net_rp)}">${rpM(x.net_rp)} (${pct(x.net_pct_vol)} vol)</span></div>
  <div class="crit"><span>Net asing 20H / 60H (organik)</span><span>${rpM(x.cum_net_p)} / ${rpM(x.cum_net_m)}</span></div>
  <div class="crit"><span>Rasio akumulator 60H (net/total asing)</span><span>${pct(x.akum_ratio)}</span></div>
  <div class="crit"><span>Avg beli asing 20H / 60H</span><span>${num(x.avg_asing_p)} / ${num(x.avg_asing_m)}</span></div>
  <div class="crit"><span>Rp/transaksi vs median 20H</span><span>${num(x.trx_rel, 2)}×</span></div>
  <div class="crit"><span>Porsi nego</span><span>${pct(x.nego_pct)}</span></div>
  <div class="crit"><span>Kotak akumulasi</span><span>${d.detail.box.status ? `${esc(d.detail.box.status)} (${num(d.detail.box.lo)}–${num(d.detail.box.hi)})` : "tidak ada"}</span></div>
  <h3 class="pos">Alasan sinyal</h3><ul class="clean">${x.alasan.map((a) => `<li>${esc(a)}</li>`).join("") || "<li class='mut'>tidak ada</li>"}</ul>
  <h3 class="neg">Bukti penyeimbang</h3><ul class="clean">${x.penyeimbang.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>`;
}
async function addWatch(kode) {
  const alasan = prompt(`Alasan memantau ${kode}?`, "");
  if (alasan === null) return;
  await post("/api/watchlist", { kode, alasan });
  toast(`${kode} masuk watchlist`);
}
window.addWatch = addWatch;
function noData() {
  main.innerHTML = `<h1>Belum ada data</h1><p class="sub">Unduh <b>Ringkasan Saham</b> dari idx.co.id lalu impor di halaman
  <a href="#pengaturan">Pengaturan & data</a>. Untuk mencoba, jalankan <code>python tools/buat_data_contoh.py</code> (data sintetis).</p>`;
}

// ------------------------------------------------------------ 2. CHART
let charts = [];
async function chart() {
  const st = await sideStatus();
  if (!st.jumlah_hari) return noData();
  const kodeList = await api("/api/kode");
  if (!state.kode) state.kode = kodeList[0];
  main.innerHTML = `<h1>Chart saham</h1>
  <p class="sub">Harga + net asing kumulatif + avg beli asing (+ Top 3 broker bila broker summary diimpor). Baca <b>arah dan divergensi</b>, bukan perpotongan garis.</p>
  <div class="row" style="margin-bottom:10px"><input id="kode" list="kodes" value="${esc(state.kode)}" style="width:120px">
    <datalist id="kodes">${kodeList.map((k) => `<option>${esc(k)}</option>`).join("")}</datalist>
    <button class="pri" id="go">Tampilkan</button><button id="wl">+ Watchlist</button><button id="rc">Buat rencana</button></div>
  <div id="cbody"><p class="mut">Memuat…</p></div>`;
  const go = () => { state.kode = $("#kode").value.trim().toUpperCase(); history.replaceState(null, "", `#chart/${state.kode}`); drawChart(); };
  $("#go").onclick = go; $("#kode").onkeydown = (e) => e.key === "Enter" && go();
  $("#wl").onclick = () => addWatch(state.kode);
  $("#rc").onclick = () => (location.hash = `rencana/${state.kode}`);
  drawChart();
}
async function drawChart() {
  charts.forEach((c) => c.remove()); charts = [];
  const body = $("#cbody");
  let d;
  try { d = await api(`/api/saham/${state.kode}`); } catch (e) { body.innerHTML = `<div class="note err">${esc(e.message)}</div>`; return; }
  const br = d.broker;
  body.innerHTML = `<div class="grid2"><div>
    <div class="legend"><i style="background:#26a69a"></i>Harga <i style="background:#56ccf2"></i>Net asing kumulatif (Rp M, skala kiri)
      <i style="background:#F2994A"></i>Avg beli asing 60H <i style="background:#bb6bd9"></i>Avg beli asing 20H
      ${br ? '<i style="background:#f2c94c"></i>Avg beli Top 3 broker <i style="background:#6fcf97"></i>Net kumulatif Top 3 (lot)' : ""}</div>
    <div class="chart" id="c1"></div>
    <div class="legend">Net asing harian (Rp M) · Penanda: N = nego (cek broker), Serap = serap panik, Kapit = kapitulasi, A = alarm, 5x = lonjakan volume</div>
    <div class="chart small" id="c2"></div>
    <h2>Konsistensi net asing organik (dinormalisasi thd rata-rata nilai harian 20H)</h2>
    <div class="row"><div style="flex:1"><h3>4 minggu</h3><div class="heat">${d.heatmap.mingguan.map(heatCell("minggu")).join("")}</div></div>
    <div style="flex:1"><h3>5 hari</h3><div class="heat">${d.heatmap.harian.map(heatCell("tanggal")).join("")}</div></div></div>
    ${brokerHtml(d)}
  </div><div class="card">${detailHtml(d)}${beritaMini(d.berita)}${beritaLuar(d)}</div></div>`;

  const opt = (h) => ({ autoSize: true, layout: { background: { color: "#11161c" }, textColor: "#c9d1d9", fontFamily: "Inter,system-ui" },
    grid: { vertLines: { color: "#1c232b" }, horzLines: { color: "#1c232b" } }, rightPriceScale: { borderColor: "#2a323d" },
    leftPriceScale: { visible: true, borderColor: "#2a323d" }, timeScale: { borderColor: "#2a323d" }, crosshair: { mode: 0 } });
  const c1 = LightweightCharts.createChart($("#c1"), opt(430));
  const candle = c1.addCandlestickSeries({ upColor: "#26a69a", downColor: "#ef5350", borderVisible: false, wickUpColor: "#26a69a", wickDownColor: "#ef5350" });
  candle.setData(d.candles);
  candle.setMarkers(d.markers);
  c1.addLineSeries({ color: "#F2994A", lineWidth: 2, priceLineVisible: false }).setData(d.avg_m);
  c1.addLineSeries({ color: "#bb6bd9", lineWidth: 1, lineStyle: 2, priceLineVisible: false }).setData(d.avg_p);
  c1.addLineSeries({ color: "#56ccf2", lineWidth: 2, priceScaleId: "left", priceLineVisible: false }).setData(d.cum);
  if (br) {
    c1.addLineSeries({ color: "#f2c94c", lineWidth: 2, lineStyle: 1, priceLineVisible: false }).setData(br.top3_avg);
    c1.addLineSeries({ color: "#6fcf97", lineWidth: 1, priceScaleId: "broker", priceLineVisible: false, lastValueVisible: false }).setData(br.top3_cum);
    c1.priceScale("broker").applyOptions({ visible: false, scaleMargins: { top: 0.65, bottom: 0.02 } });
  }
  const c2 = LightweightCharts.createChart($("#c2"), { ...opt(170), leftPriceScale: { visible: false } });
  c2.addHistogramSeries({ priceLineVisible: false }).setData(d.net);
  charts = [c1, c2];
  // sinkronkan zoom/geser
  c1.timeScale().subscribeVisibleLogicalRangeChange((r) => r && c2.timeScale().setVisibleLogicalRange(r));
  c2.timeScale().subscribeVisibleLogicalRangeChange((r) => r && c1.timeScale().setVisibleLogicalRange(r));
  c1.timeScale().fitContent();
  if (br) drawBrokerCurves(br);
}
const heatCell = (key) => (h) => {
  const v = h.nilai, a = Math.min(1, Math.abs(v || 0) * 2);
  const bg = v >= 0 ? `rgba(76,175,80,${0.15 + a * 0.6})` : `rgba(235,87,87,${0.15 + a * 0.6})`;
  return `<div style="background:${bg}"><div class="mut">${esc(h[key])}</div><b>${num(v, 2)}</b></div>`;
};
function brokerHtml(d) {
  const br = d.broker;
  if (!br) return `<div class="note">Belum ada broker summary untuk ${esc(d.kode)}. Impor CSV broker di <a href="#pengaturan">Pengaturan & data</a> untuk melihat Top 3, avg beli per broker, karakter broker, dan konsentrasi. Tanpa ini, sinyal hanya berbasis asing.</div>`;
  const k = br.konsentrasi;
  return `<h2>Inventory per broker (sejak ${esc(d.broker_dari)}, ${br.hari} hari)</h2>
  <div class="legend">Kurva net kumulatif (lot) Top 3 pembeli & Top 3 penjual, dilihat satu per satu.</div>
  <div class="chart small" id="c3" style="height:220px"></div>
  <div class="row" style="margin:10px 0"><div class="card kpi"><b>${pct(k.top3_beli_pct, 0)}</b><span>porsi Top 3 pembeli dari total net beli</span></div>
  <div class="card kpi"><b>${pct(k.top3_jual_pct, 0)}</b><span>porsi Top 3 penjual dari total net jual</span></div>
  <div class="card kpi"><b>${k.jumlah_pembeli_net} vs ${k.jumlah_penjual_net}</b><span>broker net beli vs net jual</span></div></div>
  <div class="note">Pembeli terpusat + penjual tersebar = indikasi akumulasi. Ingat kamuflase: satu institusi bisa memecah order ke banyak kode broker.</div>
  <div class="scroll" style="max-height:340px"><table><thead><tr><th class="l">Broker</th><th>Net lot</th><th>Net Rp</th><th>Avg beli</th><th>Avg jual</th><th>Net/total</th><th>Konsisten</th><th>Lot/frek ×pasar</th><th class="l">Karakter</th></tr></thead><tbody>
  ${br.tabel.map((r) => `<tr><td class="l"><b>${esc(r.broker)}</b>${br.top.includes(r.broker) ? ' <span class="badge b-acc">Top</span>' : ""}</td>
    <td class="${cls(r.net_lot)}">${num(r.net_lot)}</td><td class="${cls(r.net_nilai)}">${rpM(r.net_nilai)}</td><td>${num(r.avg_beli)}</td><td>${num(r.avg_jual)}</td>
    <td>${pct(r.net_per_total, 0)}</td><td>${pct(r.konsisten, 0)}</td><td>${r.x_pasar == null ? "–" : num(r.x_pasar, 2) + "×"}${r.big_fund ? ' <span class="badge b-acc">big fund</span>' : ""}</td>
    <td class="l">${esc(r.karakter)}</td></tr>`).join("")}</tbody></table></div>`;
}
function drawBrokerCurves(br) {
  const el = $("#c3"); if (!el) return;
  const c = LightweightCharts.createChart(el, { autoSize: true, layout: { background: { color: "#11161c" }, textColor: "#c9d1d9" },
    grid: { vertLines: { color: "#1c232b" }, horzLines: { color: "#1c232b" } } });
  const warna = ["#6fcf97", "#27ae60", "#a8e6a1", "#eb5757", "#f2994a", "#f5b7b1"];
  Object.entries(br.kurva).forEach(([b, data], i) => c.addLineSeries({ color: warna[i % 6], lineWidth: 2, title: b, priceLineVisible: false }).setData(data));
  c.timeScale().fitContent(); charts.push(c);
}
function beritaMini(list) {
  if (!list.length) return '<h3>Berita</h3><p class="mut">Belum ada berita untuk saham ini.</p>';
  return `<h3>Berita</h3>${list.map((b) => `<div class="crit"><span>${esc(b.tanggal)} · ${esc(b.judul)}</span><span class="badge ${b.dampak === "positif" ? "b-pos" : b.dampak === "negatif" ? "b-neg" : ""}">${esc(b.dampak)} · ${esc(b.status)}</span></div>`).join("")}`;
}

// berita, isu publik, Stockbit & WhatsApp dari dashboard Event Impact Tracker (bila dipasang di dalamnya)
function beritaLuar(d) {
  if (!d.dashboard) return "";
  const lk = (b) => (b.url && /^https?:\/\//.test(b.url) ? `<a href="${esc(b.url)}" target="_blank" rel="noopener">${esc(b.judul)}</a>` : esc(b.judul));
  const list = d.berita_luar || [];
  const isi = list.length
    ? list.map((b) => `<div class="crit"><span>${esc(b.tanggal)} · ${lk(b)}</span><span class="badge ${b.sentimen === "positif" ? "b-pos" : b.sentimen === "negatif" ? "b-neg" : ""}">${esc(b.sumber)}${b.label ? " · " + esc(b.label) : ""}</span></div>`).join("")
    : '<p class="mut">Tidak ada isu/berita untuk saham ini di dashboard.</p>';
  return `<h3>Dari dashboard (isu, Stockbit, WhatsApp)</h3>${isi}
    <p style="margin-top:8px"><a href="../?tab=event&kode=${encodeURIComponent(d.kode)}" target="_top">Event study ${esc(d.kode)}</a> ·
    <a href="../?tab=rumor&kode=${encodeURIComponent(d.kode)}" target="_top">Penelusuran rumor</a></p>`;
}

// ------------------------------------------------------------ 3. BERITA
async function berita() {
  sideStatus();
  const [list, sent] = await Promise.all([api("/api/berita"), api("/api/sentimen")]);
  const resmi = list.filter((b) => b.status !== "Rumor"), rumor = list.filter((b) => b.status === "Rumor");
  main.innerHTML = `<h1>Berita sektor</h1>
  <p class="sub">Catat berita dari media terpercaya. Sentimen sektor: Fakta bobot 1, Analisis 0,75, Wacana 0,5. <b>Rumor / kabar grup tidak dihitung.</b></p>
  <div class="row">${sent.map((s) => `<div class="card kpi"><span>${esc(s.sektor)}</span><b class="${cls(s.indeks)}">${num(s.indeks, 2)}</b><span>${s.pos} positif · ${s.neg} negatif · ${s.n} berita</span></div>`).join("") || '<p class="mut">Belum ada berita.</p>'}</div>
  <h2>Tambah berita</h2>
  <div class="card"><div class="form" id="fb">
    <div><label>Tanggal</label><input name="tanggal" type="date" value="${new Date().toISOString().slice(0, 10)}"></div>
    <div><label>Sektor</label><input name="sektor" list="sektor" placeholder="mis. Perbankan"><datalist id="sektor">${["Perbankan", "Energi", "Barang Baku", "Infrastruktur", "Konsumen Primer", "Konsumen Non-Primer", "Kesehatan", "Properti", "Teknologi", "Transportasi", "Industri", "Keuangan Non-Bank"].map((x) => `<option>${x}</option>`).join("")}</datalist></div>
    <div><label>Kode saham (opsional)</label><input name="kode"></div>
    <div style="grid-column:span 2"><label>Judul</label><input name="judul"></div>
    <div><label>Sumber</label><input name="sumber" placeholder="mis. Kontan, IDX, Bisnis"></div>
    <div style="grid-column:span 2"><label>URL</label><input name="url"></div>
    <div><label>Dampak ke harga</label><select name="dampak"><option>positif</option><option>negatif</option><option>netral</option></select></div>
    <div><label>Status</label><select name="status"><option>Fakta</option><option>Wacana</option><option>Analisis</option><option>Rumor</option></select></div>
    <div style="grid-column:1/-1"><label>Catatan</label><input name="catatan"></div>
  </div><button class="pri" id="sb" style="margin-top:10px">Simpan</button></div>
  <h2>Berita (${resmi.length})</h2><div class="card">${tabelBerita(resmi)}</div>
  <h2 class="mut">Rumor / kabar grup (${rumor.length}) – tidak dihitung dalam sentimen</h2><div class="card muted-sec">${tabelBerita(rumor)}</div>`;
  $("#sb").onclick = async () => {
    const b = Object.fromEntries([...$("#fb").querySelectorAll("[name]")].map((i) => [i.name, i.value.trim()]));
    if (!b.judul) return toast("Judul wajib diisi");
    b.kode = b.kode.toUpperCase();
    await post("/api/berita", b); toast("Berita tersimpan"); berita();
  };
  main.querySelectorAll("[data-del]").forEach((x) => (x.onclick = async (e) => { e.stopPropagation(); await api(`/api/berita/${x.dataset.del}`, { method: "DELETE" }); berita(); }));
}
function tabelBerita(list) {
  if (!list.length) return '<p class="mut">Kosong.</p>';
  return `<table><thead><tr><th class="l">Tanggal</th><th class="l">Sektor</th><th class="l">Kode</th><th class="l">Judul</th><th class="l">Sumber</th><th class="l">Dampak</th><th class="l">Status</th><th></th></tr></thead><tbody>
  ${list.map((b) => `<tr><td class="l">${esc(b.tanggal)}</td><td class="l">${esc(b.sektor)}</td><td class="l">${esc(b.kode)}</td>
  <td class="l" style="white-space:normal">${b.url && /^https?:\/\//.test(b.url) ? `<a href="${esc(b.url)}" target="_blank" rel="noopener">${esc(b.judul)}</a>` : esc(b.judul)}</td>
  <td class="l">${esc(b.sumber)}</td><td class="l ${b.dampak === "positif" ? "pos" : b.dampak === "negatif" ? "neg" : "mut"}">${esc(b.dampak)}</td><td class="l">${esc(b.status)}</td>
  <td><button class="danger" data-del="${b.id}">hapus</button></td></tr>`).join("")}</tbody></table>`;
}

// ------------------------------------------------------------ 4. RENCANA
async function rencana() {
  await sideStatus();
  const s = (await api("/api/pengaturan")).nilai;
  let info = null;
  if (state.kode) { try { info = await api(`/api/saham/${state.kode}`); } catch (e) { /* kosong */ } }
  const x = info?.detail || {};
  const entry = x.close || "";
  const stopSaran = x.box?.lo && x.box.status ? Math.min(x.box.lo, x.close) : x.avg_asing_m && x.avg_asing_m < x.close ? x.avg_asing_m * 0.98 : x.close ? x.close * 0.95 : "";
  main.innerHTML = `<h1>Rencana trading</h1>
  <p class="sub">Jumlah lot dihitung dari batas risiko (default ${pct(s.risiko_pct, 0)} modal), bukan dari keyakinan. Stop ditaruh di bawah struktur (box low / avg asing), bukan "modal bandar".</p>
  <div class="grid2"><div class="card">
    <div class="form" id="fr">
      <div><label>Kode</label><input name="kode" value="${esc(state.kode || "")}"></div>
      <div><label>Modal (Rp)</label><input name="modal" type="number" value="${s.modal}"></div>
      <div><label>Risiko per trade (%)</label><input name="risiko" type="number" step="0.1" value="${s.risiko_pct * 100}"></div>
      <div><label>Harga masuk</label><input name="entry" type="number" value="${entry}"></div>
      <div><label>Stop loss</label><input name="stop" type="number" value="${stopSaran ? Math.round(stopSaran) : ""}"></div>
      <div><label>Target 1</label><input name="t1" type="number" value="${entry ? Math.round(entry * 1.06) : ""}"></div>
      <div><label>Target 2</label><input name="t2" type="number" value="${entry ? Math.round(entry * 1.12) : ""}"></div>
    </div>
    <div id="hasil" style="margin-top:14px"></div>
    <h3>Daftar periksa sebelum masuk</h3>
    <div id="cek">${["Broker summary dikonfirmasi di aplikasi (bukan hanya asing)", "Bukan hari nego dominan / lonjakan volume", "Harga tidak jauh di atas avg big fund (bukan fase averaging up)", "Likuiditas cukup untuk keluar (nilai harian ≫ ukuran posisi)", "Cek berita & kalender korporasi (cum dividen, RUPS, rights issue)", "IHSG / sektor tidak sedang tertekan, tidak ada UMA/suspensi", "Titik batal (stop) sudah ditulis sebelum order"].map((t, i) => `<label style="color:var(--text);font-size:13px"><input type="checkbox" data-i="${i}"> ${t}</label>`).join("")}</div>
    <h3>Pemicu keluar</h3>
    <ul class="clean"><li>Close di bawah stop → keluar, tanpa tawar.</li><li>Top 3 pembeli berbalik net jual 2–3 hari berturut-turut, atau pemain lama keluar ke ritel (distribusi).</li>
    <li>Target 1 tercapai → amankan sebagian, geser stop ke harga masuk.</li><li>Breakdown dari kotak akumulasi.</li><li>Berita fundamental negatif berstatus Fakta.</li></ul>
    <div class="row" style="margin-top:10px"><button class="pri" id="sj">Simpan ke jurnal</button></div>
  </div><div class="card">${info ? detailHtml(info) : '<p class="mut">Isi kode saham untuk melihat konteks sinyal.</p>'}</div></div>`;
  const f = $("#fr");
  const val = (n) => parseFloat(f.querySelector(`[name=${n}]`).value);
  const hitung = () => {
    const modal = val("modal"), r = val("risiko") / 100, e = val("entry"), sl = val("stop"), t1 = val("t1"), t2 = val("t2");
    const el = $("#hasil");
    if (!(e > 0 && sl > 0 && e > sl)) { el.innerHTML = '<div class="note">Isi harga masuk dan stop (stop harus di bawah harga masuk).</div>'; return null; }
    const risikoRp = modal * r, perLot = (e - sl) * 100, lot = Math.floor(risikoRp / perLot), nilai = lot * 100 * e;
    const rr1 = (t1 - e) / (e - sl), rr2 = (t2 - e) / (e - sl);
    el.innerHTML = `<div class="row">
      <div class="card kpi"><b>${num(lot)}</b><span>lot</span></div><div class="card kpi"><b>Rp ${num(nilai / 1e6, 1)} jt</b><span>nilai posisi (${pct(nilai / modal, 0)} modal)</span></div>
      <div class="card kpi"><b class="neg">−Rp ${num((lot * perLot) / 1e6, 2)} jt</b><span>rugi bila kena stop (${spct(sl / e - 1)})</span></div>
      <div class="card kpi"><b>${num(rr1, 1)} / ${num(rr2, 1)}</b><span>R:R target 1 / 2</span></div></div>
      ${rr1 < 1.5 ? '<div class="note">R:R target 1 di bawah 1,5. Pertimbangkan ulang titik masuk atau target.</div>' : ""}
      ${nilai > modal ? '<div class="note err">Nilai posisi melebihi modal. Stop terlalu dekat atau risiko terlalu besar.</div>' : ""}
      ${x.nilai && nilai > x.nilai * 0.02 ? '<div class="note">Posisi > 2% nilai transaksi harian saham ini: risiko sulit keluar.</div>' : ""}`;
    return { lot, e, sl, t1, t2 };
  };
  f.oninput = hitung; hitung();
  $("#sj").onclick = async () => {
    const h = hitung(); if (!h) return;
    const cek = [...$("#cek").querySelectorAll("input")].filter((i) => !i.checked).length;
    if (cek && !confirm(`${cek} poin daftar periksa belum dicentang. Tetap simpan?`)) return;
    await post("/api/jurnal", { kode: f.querySelector("[name=kode]").value.toUpperCase(), tgl_masuk: new Date().toISOString().slice(0, 10),
      harga_masuk: h.e, lot: h.lot, stop: h.sl, target1: h.t1, target2: h.t2, dari_alarm: x.alarm ? 1 : 0, catatan: `skor ${x.skor ?? "-"}` });
    toast("Tersimpan di jurnal"); location.hash = "jurnal";
  };
}

// ------------------------------------------------------------ 5. WATCHLIST & JURNAL
async function jurnal() {
  sideStatus();
  const [wl, jr] = await Promise.all([api("/api/watchlist"), api("/api/jurnal")]);
  const tutup = jr.filter((j) => j.harga_keluar);
  const ret = tutup.map((j) => j.harga_keluar / j.harga_masuk - 1);
  const rMult = tutup.filter((j) => j.stop && j.harga_masuk > j.stop).map((j) => (j.harga_keluar - j.harga_masuk) / (j.harga_masuk - j.stop));
  const patuh = tutup.filter((j) => j.patuh_stop != null);
  const avg = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);
  main.innerHTML = `<h1>Watchlist & jurnal</h1><p class="sub">Pantau kandidat, catat setiap transaksi, lalu nilai ulang kriteria dari hasilnya.</p>
  <div class="row">
    <div class="card kpi"><b>${tutup.length}</b><span>transaksi selesai</span></div>
    <div class="card kpi"><b>${pct(ret.length ? ret.filter((r) => r > 0).length / ret.length : null, 0)}</b><span>win rate</span></div>
    <div class="card kpi"><b class="${cls(avg(ret))}">${spct(avg(ret))}</b><span>rata-rata return</span></div>
    <div class="card kpi"><b>${num(avg(rMult), 2)} R</b><span>rata-rata R</span></div>
    <div class="card kpi"><b>${pct(patuh.length ? patuh.filter((j) => +j.patuh_stop === 1).length / patuh.length : null, 0)}</b><span>kepatuhan stop loss</span></div>
    <div class="card kpi"><b>${pct(tutup.filter((j) => +j.dari_alarm === 1).length / (tutup.length || 1), 0)}</b><span>berasal dari alarm</span></div>
  </div>
  <h2>Watchlist</h2><div class="card">
    <div class="row"><input id="wk" placeholder="kode" style="width:100px"><input id="wa" placeholder="alasan" style="flex:1"><input id="wb" type="number" placeholder="titik batal" style="width:120px"><button class="pri" id="wadd">Tambah</button></div>
    <table style="margin-top:10px"><thead><tr><th class="l">Kode</th><th class="l">Ditambah</th><th class="l">Alasan</th><th>Close</th><th>Ubah</th><th>Skor</th><th>vs avg asing</th><th>Titik batal</th><th></th></tr></thead><tbody>
    ${wl.map((w) => `<tr onclick="location.hash='chart/${esc(w.kode)}'"><td class="l"><b>${esc(w.kode)}</b> ${w.alarm ? '<span class="badge b-acc">alarm</span>' : ""}</td><td class="l">${esc(w.ditambah)}</td><td class="l">${esc(w.alasan)}</td>
    <td>${num(w.close)}</td><td class="${cls(w.chg)}">${spct(w.chg)}</td><td>${w.skor ?? "–"}</td><td>${spct(w.vs_avg_asing)}</td>
    <td class="${w.titik_batal && w.close && w.close < w.titik_batal ? "neg" : ""}">${num(w.titik_batal)}${w.titik_batal && w.close && w.close < w.titik_batal ? " ⚠ tembus" : ""}</td>
    <td><button class="danger" data-wd="${esc(w.kode)}">hapus</button></td></tr>`).join("") || '<tr><td colspan="9" class="mut">Kosong.</td></tr>'}</tbody></table></div>
  <h2>Jurnal transaksi</h2><div class="card scroll"><table><thead><tr><th class="l">Kode</th><th class="l">Masuk</th><th>Harga</th><th>Lot</th><th>Stop</th><th>T1</th><th>T2</th><th class="l">Keluar</th><th>Harga</th><th>Return</th><th class="l">Patuh stop</th><th class="l">Catatan</th><th></th></tr></thead><tbody>
  ${jr.map((j) => `<tr><td class="l"><b>${esc(j.kode)}</b>${+j.dari_alarm ? ' <span class="badge b-acc">alarm</span>' : ""}</td><td class="l">${esc(j.tgl_masuk)}</td><td>${num(j.harga_masuk)}</td><td>${num(j.lot)}</td><td>${num(j.stop)}</td><td>${num(j.target1)}</td><td>${num(j.target2)}</td>
  <td class="l">${esc(j.tgl_keluar || "")}</td><td>${num(j.harga_keluar)}</td><td class="${cls(j.harga_keluar / j.harga_masuk - 1)}">${j.harga_keluar ? spct(j.harga_keluar / j.harga_masuk - 1) : "terbuka"}</td>
  <td class="l">${j.patuh_stop == null ? "–" : +j.patuh_stop ? "ya" : '<span class="neg">tidak</span>'}</td><td class="l" style="white-space:normal">${esc(j.catatan || "")}</td>
  <td>${j.harga_keluar ? "" : `<button data-close="${j.id}">tutup</button>`} <button class="danger" data-jd="${j.id}">hapus</button></td></tr>`).join("") || '<tr><td colspan="13" class="mut">Belum ada transaksi. Buat dari halaman Rencana trading.</td></tr>'}</tbody></table></div>
  <h2>Akurasi alarm</h2><div class="card"><p class="mut">Akurasi alarm diambil dari backtest, bukan dari klaim. Buka halaman <a href="#backtest">Backtest</a>.</p></div>`;
  $("#wadd").onclick = async () => { const k = $("#wk").value.trim(); if (!k) return; await post("/api/watchlist", { kode: k, alasan: $("#wa").value, titik_batal: $("#wb").value }); jurnal(); };
  main.querySelectorAll("[data-wd]").forEach((b) => (b.onclick = async (e) => { e.stopPropagation(); await api(`/api/watchlist/${b.dataset.wd}`, { method: "DELETE" }); jurnal(); }));
  main.querySelectorAll("[data-jd]").forEach((b) => (b.onclick = async () => { if (!confirm("Hapus transaksi ini?")) return; await api(`/api/jurnal/${b.dataset.jd}`, { method: "DELETE" }); jurnal(); }));
  main.querySelectorAll("[data-close]").forEach((b) => (b.onclick = async () => {
    const j = jr.find((x) => x.id == b.dataset.close);
    const h = prompt(`Harga keluar ${j.kode}?`); if (!h) return;
    const p = confirm("Apakah stop loss dipatuhi (keluar sesuai rencana)? OK = ya, Batal = tidak");
    const cat = prompt("Catatan / pelajaran:", j.catatan || "") ?? j.catatan;
    await post("/api/jurnal", { ...j, tgl_keluar: new Date().toISOString().slice(0, 10), harga_keluar: +h, patuh_stop: p ? 1 : 0, catatan: cat });
    jurnal();
  }));
}

// ------------------------------------------------------------ 6. BACKTEST
async function backtest() {
  const st = await sideStatus();
  if (!st.jumlah_hari) return noData();
  main.innerHTML = '<h1>Backtest</h1><p class="mut">Menghitung…</p>';
  const d = await api("/api/backtest");
  if (d.error) { main.innerHTML = `<div class="note err">${esc(d.error)}</div>`; return; }
  main.innerHTML = `<h1>Backtest</h1>
  <p class="sub">Periode ${d.periode[0]} → ${d.periode[1]} (${d.jumlah_hari} hari bursa). Masuk di <b>open besok</b>, keluar di close H hari. Pembanding: rata-rata semua saham likuid (proxy IHSG, karena file Ringkasan Saham tidak memuat indeks). Hari lonjakan volume dikeluarkan.</p>
  ${d.catatan.map((c) => `<div class="note">${esc(c)}</div>`).join("")}
  ${d.horizon.map((h) => `<h2>Horizon ${h.h} hari</h2><div class="card scroll"><table><thead><tr><th class="l">Kelompok</th><th>Sinyal</th><th>Hari sinyal</th><th>Win rate</th><th>Kalahkan pembanding</th><th>Avg return</th><th>Median</th><th>Avg excess</th><th>Kena stop</th><th>Gagal</th><th>Hilang (delist/suspensi)</th></tr></thead><tbody>
  ${h.baris.map((b) => b.n ? `<tr class="${b.nama.startsWith("ALARM (") ? "sel" : ""}"><td class="l">${esc(b.nama)}</td><td>${num(b.n)}</td><td>${num(b.hari_sinyal)}</td><td>${pct(b.win_rate, 0)}</td><td>${pct(b.beat_rate, 0)}</td>
  <td class="${cls(b.avg_ret)}">${spct(b.avg_ret, 2)}</td><td class="${cls(b.median_ret)}">${spct(b.median_ret, 2)}</td><td class="${cls(b.avg_excess)}"><b>${spct(b.avg_excess, 2)}</b></td><td>${pct(b.hit_stop, 0)}</td><td>${num(b.gagal)}</td><td>${num(b.hilang)}</td></tr>`
  : `<tr><td class="l mut">${esc(b.nama)}</td><td colspan="10" class="mut">tidak ada sinyal</td></tr>`).join("")}</tbody></table></div>
  <p class="mut">${h.dikeluarkan_lonjakan} sinyal di hari lonjakan volume dikeluarkan.</p>`).join("")}`;
}

// ------------------------------------------------------------ 7. PENGATURAN & DATA
const GRUP_SET = [
  ["Filter likuiditas", ["min_nilai_rp", "min_frekuensi", "min_harga"]],
  ["Kriteria harian", ["wajib_asing", "asing_z_min", "asing_min_rp", "asing_min_pct_vol", "tutup_kuat_min", "belum_lari_min", "belum_lari_max", "trx_besar_pctl", "trx_big_fund_x"]],
  ["Serap panik / kapitulasi", ["panik_turun", "panik_net_pct_vol"]],
  ["Nego & lonjakan", ["nego_cek_broker", "nego_dominan", "lonjakan_x_median"]],
  ["Multi-horizon", ["horizon_pendek", "horizon_menengah", "konsisten_min_hari", "akumulator_net_total", "volume_naik_x", "trx_membesar_x", "box_hari", "box_range_max", "box_ubah_max", "averaging_up_pct"]],
  ["Aliran pasif", ["pasif_bigcap_n", "pasif_bigcap_pct", "pasif_jendela_hari", "tanggal_rebalancing"]],
  ["Alarm & grup", ["alarm_skor_min", "bigcap_min", "midcap_min"]],
  ["Backtest", ["bt_horizon", "bt_stop_pct"]],
  ["Rencana trading", ["modal", "risiko_pct"]],
  ["Kalender", ["hari_libur"]],
];
async function pengaturan() {
  const st = await sideStatus();
  const { nilai: s, default: def } = await api("/api/pengaturan");
  const field = (k) => {
    const v = s[k];
    if (typeof def[k] === "boolean") return `<div><label>${k}</label><select name="${k}"><option value="1" ${v ? "selected" : ""}>ya</option><option value="0" ${!v ? "selected" : ""}>tidak</option></select></div>`;
    if (Array.isArray(def[k])) return `<div style="grid-column:span 2"><label>${k} (pisahkan dengan koma)</label><input name="${k}" data-arr="1" value="${esc(v.join(", "))}"></div>`;
    return `<div><label>${k}${v !== def[k] ? ' <span class="warn">•</span>' : ""}</label><input name="${k}" type="number" step="any" value="${v}"></div>`;
  };
  main.innerHTML = `<h1>Pengaturan & data</h1>
  <h2>Status data</h2><div class="row">
    <div class="card kpi"><b>${st.jumlah_hari}</b><span>hari Ringkasan Saham</span></div>
    <div class="card kpi"><b>${st.dari || "–"}</b><span>s/d ${st.sampai || "–"}</span></div>
    <div class="card kpi"><b class="${st.bolong.length ? "warn" : "pos"}">${st.bolong.length}</b><span>hari bursa bolong</span></div>
    <div class="card kpi"><b>${st.broker_saham}</b><span>saham dengan broker summary</span></div></div>
  ${st.bolong.length ? `<div class="note">Hari tanpa file: ${st.bolong.join(", ")}.<br>Jika itu hari libur bursa, masukkan ke <b>hari_libur</b> di bawah.</div>` : ""}
  <div class="note">Sumber data: file Ringkasan Saham harian dari idx.co.id (gratis). Tidak memuat data per broker, KSEI, atau IHSG. Broker summary diimpor manual (CSV).</div>
  <h2>Impor data</h2><div class="row">
    <div class="card" style="flex:1"><h3>Ringkasan Saham (.xlsx)</h3><div class="drop">Pilih satu atau banyak file. Nama file harus memuat tanggal (YYYYMMDD), seperti aslinya dari IDX.<br><br>
      <input type="file" id="fr" multiple accept=".xlsx,.xls,.csv"></div><button class="pri" id="ur" style="margin-top:8px">Impor</button></div>
    <div class="card" style="flex:1"><h3>Broker summary (.csv)</h3><div class="drop">Kolom: tanggal, kode, broker, beli_lot, beli_nilai, beli_frek, jual_lot, jual_nilai, jual_frek.
      <a href="static/broker_summary_template.csv" download>Unduh template</a><br><br><input type="file" id="fbk" multiple accept=".csv,.xlsx"></div><button class="pri" id="ub" style="margin-top:8px">Impor</button></div>
    <div class="card" style="flex:1"><h3>Folder inbox</h3><p class="mut">Taruh file di <code>data/inbox</code> lalu klik. File diawali "broker" dibaca sebagai broker summary. Isi sekarang: ${st.inbox.length} file.</p><button id="ui">Impor dari inbox</button></div>
  </div><div id="hasilImpor"></div>
  <h2>Kriteria & ambang</h2>
  <div class="note">Semua angka adalah tebakan awal, belum teruji. Ubah setelah melihat hasil Backtest. Tanda <span class="warn">•</span> = berbeda dari default.</div>
  <div id="fs">${GRUP_SET.map(([g, ks]) => `<div class="card" style="margin-bottom:10px"><h3>${g}</h3><div class="form">${ks.map(field).join("")}</div></div>`).join("")}</div>
  <div class="row"><button class="pri" id="ss">Simpan pengaturan</button><button id="rs">Kembalikan default</button></div>`;
  const imp = async (inputId, jenis) => {
    const files = $(inputId).files; if (!files.length) return toast("Pilih file dulu");
    const fd = new FormData(); fd.append("jenis", jenis); [...files].forEach((f) => fd.append("file", f));
    $("#hasilImpor").innerHTML = '<p class="mut">Mengimpor…</p>';
    showImpor(await api("/api/impor", { method: "POST", body: fd }));
  };
  const showImpor = (h) => { $("#hasilImpor").innerHTML = `<div class="card" style="margin-top:10px">${h.map((x) => `<div class="${x.ok ? "pos" : "neg"}">${x.ok ? "✔" : "✖"} ${esc(x.file)} ${x.ok ? `(${x.tanggal || ""} ${x.baris} baris)` : esc(x.error)}</div>`).join("") || "Tidak ada file."}</div>`; sideStatus(); };
  $("#ur").onclick = () => imp("#fr", "ringkasan");
  $("#ub").onclick = () => imp("#fbk", "broker");
  $("#ui").onclick = async () => showImpor(await post("/api/impor-inbox", {}));
  $("#ss").onclick = async () => {
    const body = {};
    $("#fs").querySelectorAll("[name]").forEach((i) => {
      if (i.dataset.arr) body[i.name] = i.value.split(",").map((x) => x.trim()).filter(Boolean).map((x) => (i.name === "bt_horizon" ? +x : x));
      else if (i.tagName === "SELECT") body[i.name] = i.value === "1";
      else body[i.name] = +i.value;
    });
    await post("/api/pengaturan", body); toast("Pengaturan tersimpan. Sinyal dihitung ulang."); pengaturan();
  };
  $("#rs").onclick = async () => { if (!confirm("Kembalikan semua ambang ke default?")) return; await post("/api/pengaturan", { reset: true }); pengaturan(); };
}

route();
