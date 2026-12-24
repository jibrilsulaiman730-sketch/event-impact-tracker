// Event Impact Tracker — dashboard
const $ = (s, el = document) => el.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const pct = (v, d = 2) => (v == null ? "—" : `${v >= 0 ? "+" : ""}${(v * 100).toFixed(d).replace(".", ",")}%`);
const num = (v, d = 2) => (v == null ? "—" : Number(v).toFixed(d).replace(".", ","));
const sign = (v) => (v == null ? "" : v < 0 ? "neg" : "pos");
const PLOT = { displaylogo: false, responsive: true };
// Tampilkan wadah dulu agar Plotly mengukur lebar yang benar.
function plot(id, traces, layout) {
  const el = document.getElementById(id); el.classList.add("on");
  return Plotly.newPlot(el, traces, { autosize: true, ...layout }, PLOT);
}
function unplot(id) { const el = document.getElementById(id); Plotly.purge(el); el.classList.remove("on"); }
const COLORS = { positif: "#1f7a3a", negatif: "#b42318", netral: "#667085", "": "#2557d6" };

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail || `HTTP ${r.status}`);
  return body;
}
function status(id, msg, err = false) { const el = $(id); el.textContent = msg; el.classList.toggle("err", err); }
async function busy(btn, fn) { btn.disabled = true; try { await fn(); } finally { btn.disabled = false; } }

/** Tabel generik. cols: [{k, t, f?(v,row), cls?(v,row)}] */
function table(rows, cols, { onClick, rowId } = {}) {
  if (!rows || !rows.length) return '<p class="muted" style="padding:10px 14px">Tidak ada data.</p>';
  const head = cols.map((c) => `<th>${esc(c.t)}</th>`).join("");
  const body = rows.map((r, i) => {
    const tds = cols.map((c) => {
      const v = r[c.k];
      const html = c.f ? c.f(v, r) : esc(v);
      return `<td class="${c.cls ? c.cls(v, r) : ""}">${html}</td>`;
    }).join("");
    return `<tr class="${onClick ? "click" : ""}" data-i="${rowId ? esc(rowId(r)) : i}">${tds}</tr>`;
  }).join("");
  return `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}
function bindRows(container, fn) {
  container.querySelectorAll("tr.click").forEach((tr) => tr.addEventListener("click", () => {
    container.querySelectorAll("tr.sel").forEach((x) => x.classList.remove("sel"));
    tr.classList.add("sel"); fn(tr.dataset.i);
  }));
}
const link = (u, t) => (u && /^https?:\/\//.test(u) ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(t || "buka")}</a>` : esc(t || ""));

// ---------- markdown sederhana (laporan) ----------
function md(src) {
  const inline = (s) => esc(s)
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\*(.+?)\*/g, "<i>$1</i>").replace(/_(.+?)_/g, "<i>$1</i>")
    .replace(/`(.+?)`/g, "<code>$1</code>")
    .replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  const out = []; const lines = src.split("\n"); let i = 0;
  while (i < lines.length) {
    const l = lines[i];
    if (/^\|/.test(l)) {
      const rows = []; while (i < lines.length && /^\|/.test(lines[i])) rows.push(lines[i++]);
      const cells = (r) => r.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const [h, , ...b] = rows;
      out.push(`<div class="tablewrap"><table><thead><tr>${cells(h).map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${b.map((r) => `<tr>${cells(r).map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
      continue;
    }
    const h = l.match(/^(#{1,4})\s+(.*)/);
    if (h) { out.push(`<h${h[1].length + 1}>${inline(h[2])}</h${h[1].length + 1}>`); i++; continue; }
    if (/^\s*([-*]|\d+\.)\s+/.test(l)) {
      const items = []; while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*]|\d+\.)\s+/, ""));
      out.push(`<ul>${items.map((x) => `<li>${inline(x)}</li>`).join("")}</ul>`); continue;
    }
    if (l.trim()) out.push(`<p>${inline(l)}</p>`);
    i++;
  }
  return out.join("\n");
}

// ---------- navigasi ----------
document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".tab, .panel").forEach((x) => x.classList.remove("active"));
  b.classList.add("active"); $("#" + b.dataset.tab).classList.add("active");
  if (b.dataset.tab === "isu" && !$("#isuTable").innerHTML) loadIsu();
  window.dispatchEvent(new Event("resize"));
}));

// ---------- ringkasan ----------
async function loadRingkasan() {
  try {
    const r = await api("/api/ringkasan");
    const kpi = [["Saham BEI", r.jumlah_saham_bei], ["Isu publik", r.jumlah_isu], ["Isu terbuka", r.isu_terbuka],
      ["Berita tambahan", r.jumlah_berita], ["Emiten dengan peristiwa", r.emiten_dengan_peristiwa.join(", ") || "—"]];
    $("#kpi").innerHTML = kpi.map(([k, v]) => `<div class="card"><div class="v">${esc(v)}</div><div class="k">${esc(k)}</div></div>`).join("");
    $("#laporanPilih").innerHTML = r.laporan.map((n) => `<option>${esc(n)}</option>`).join("");
    if (r.emiten_dengan_peristiwa.length && !new URLSearchParams(location.search).get("kode")) $("#evForm").ticker.value = r.emiten_dengan_peristiwa[0];
  } catch (e) { $("#kpi").innerHTML = `<p class="status err">${esc(e.message)}</p>`; }
}
$("#laporanBuka").addEventListener("click", async () => {
  const n = $("#laporanPilih").value; if (!n) return;
  const r = await api(`/api/laporan/${encodeURIComponent(n)}`);
  $("#laporanIsi").innerHTML = md(r.isi);
});

// ---------- event study ----------
let EV = null;
$("#evForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const f = e.target;
  busy($("button", f), async () => {
    status("#evStatus", "Mengambil harga dan menghitung…");
    try {
      EV = await api("/api/event-study", { method: "POST", body: JSON.stringify({
        ticker: f.ticker.value, est: [+f.est0.value, +f.est1.value], window: [+f.w0.value, +f.w1.value], alpha: +f.alpha.value,
        events_csv: f.csv.value || null, stockbit_urls: f.stockbit.value.split("\n").map((s) => s.trim()).filter(Boolean),
      }) });
      status("#evStatus", `${EV.peristiwa.length} peristiwa · ${EV.harga.length} hari bursa`);
      drawEvent();
    } catch (err) { status("#evStatus", err.message, true); }
  });
});
function drawEvent() {
  const h = EV.harga, p = EV.peristiwa.filter((x) => x.t0);
  const closeAt = Object.fromEntries(h.map((x) => [x.date.slice(0, 10), x.close]));
  plot("evChart", [
    { x: h.map((x) => x.date), y: h.map((x) => x.close), name: "Harga", type: "scatter", line: { width: 1.5, color: "#2557d6" } },
    { x: h.map((x) => x.date), y: h.map((x) => x.volume), name: "Volume", type: "bar", yaxis: "y2", marker: { color: "#c7cdd8" } },
    { x: p.map((x) => x.t0), y: p.map((x) => closeAt[x.t0]), name: "Berita", mode: "markers", type: "scatter",
      marker: { size: 11, color: p.map((x) => COLORS[x.sentimen] || COLORS[""]), line: { width: 1, color: "#fff" } },
      text: p.map((x) => `${x.id}: ${x.judul}`), hovertemplate: "%{text}<extra></extra>", customdata: p.map((x) => x.id) },
  ], {
    height: 420, margin: { l: 50, r: 50, t: 10, b: 30 }, legend: { orientation: "h" }, hovermode: "closest",
    yaxis: { title: "Harga", domain: [0.28, 1] }, yaxis2: { domain: [0, 0.22], title: "Volume" },
  }, PLOT);
  $("#evChart").on("plotly_click", (d) => { const id = d.points[0].customdata; if (id) showEvent(id); });
  const cols = [
    { k: "id", t: "ID" }, { k: "t0", t: "t=0" }, { k: "judul", t: "Judul", f: (v, r) => link(r.url, v) },
    { k: "sentimen", t: "Sentimen" },
    { k: "car_m1_1", t: "CAR[−1,+1]", f: (v) => pct(v), cls: (v) => "num " + sign(v) },
    { k: "sig_m1_1", t: "Sig.", f: (v) => (v ? '<span class="badge FLAG">ya</span>' : "") },
    { k: "car_m10_10", t: "CAR[−10,+10]", f: (v) => pct(v), cls: (v) => "num " + sign(v) },
    { k: "bacaan", t: "Bacaan" },
  ];
  $("#evTable").innerHTML = table(EV.peristiwa, cols, { onClick: true, rowId: (r) => r.id });
  bindRows($("#evTable"), showEvent);
  $("#evKat").innerHTML = table(EV.per_kategori, [
    { k: "grup", t: "Kategori" }, { k: "n", t: "N", cls: () => "num" },
    { k: "caar", t: "CAAR", f: (v) => pct(v), cls: (v) => "num " + sign(v) }, { k: "t", t: "t", f: (v) => num(v), cls: () => "num" },
    { k: "p", t: "p", f: (v) => num(v, 3), cls: () => "num" }, { k: "signifikan", t: "Sig.", f: (v) => (v ? "ya" : "") },
  ]);
  if (EV.peristiwa.length) showEvent(EV.peristiwa[0].id);
}
function showEvent(id) {
  const d = EV.detail[id], r = EV.peristiwa.find((x) => x.id === id);
  $("#evDetailTitle").textContent = `Detail ${id}`;
  if (!d || d.status !== "ok") { $("#evDetail").innerHTML = `<div class="box"><b>${esc(r?.judul)}</b><p class="status err">${esc(d?.status)}</p></div>`; unplot("evPath"); return; }
  $("#evDetail").innerHTML = `<div class="box"><h3>${link(r.url, r.judul)}</h3>
    <div class="muted">t=0 ${esc(r.t0)} · ${esc(r.kategori)} · ${esc(r.sumber_jenis)} · ${esc(r.sentimen)}</div>
    <p>α ${num(d.alpha, 5)} · β ${num(d.beta, 3)} · σ ${num(d.sigma, 4)} · n ${d.n_est}</p>
    <p><span class="badge">${esc(d.bacaan)}</span></p>
    ${d.flags.map((f) => `<div class="muted">⚠ ${esc(f)}</div>`).join("")}</div>
    <div class="tablewrap" style="margin-top:10px">${table(d.cars, [
      { k: "jendela", t: "Jendela" }, { k: "car", t: "CAR", f: (v) => pct(v), cls: (v) => "num " + sign(v) },
      { k: "t", t: "t", f: (v) => num(v), cls: () => "num" }, { k: "p", t: "p", f: (v) => num(v, 3), cls: () => "num" },
      { k: "signifikan", t: "Sig.", f: (v) => (v ? '<span class="badge FLAG">ya</span>' : "tidak") }])}</div>`;
  plot("evPath", [
    { x: d.path.map((x) => x.rel_day), y: d.path.map((x) => (x.ar == null ? null : x.ar * 100)), type: "bar", name: "AR (%)", marker: { color: "#9db5ef" } },
    { x: d.path.map((x) => x.rel_day), y: d.path.map((x) => (x.car == null ? null : x.car * 100)), type: "scatter", mode: "lines+markers", name: "CAR (%)", line: { color: "#2557d6" } },
  ], { height: 280, margin: { l: 45, r: 10, t: 10, b: 35 }, legend: { orientation: "h" }, xaxis: { title: "Hari bursa relatif" },
    shapes: [{ type: "line", x0: 0, x1: 0, yref: "paper", y0: 0, y1: 1, line: { dash: "dot", color: "#667085" } }] }, PLOT);
}

// ---------- Stockbit ----------
$("#sbForm").addEventListener("submit", (e) => {
  e.preventDefault();
  busy($("button", e.target), async () => {
    status("#sbStatus", "Mengambil postingan…"); $("#sbHasil").innerHTML = "";
    try {
      const p = await api(`/api/stockbit?url=${encodeURIComponent(e.target.url.value)}`);
      status("#sbStatus", "");
      $("#sbHasil").innerHTML = `<div class="box"><h3>${link(p.url, p.judul)}</h3>
        <div class="muted">${esc(p.nama)} (@${esc(p.username)}${p.resmi ? ", resmi" : ""}) · ${esc(p.tanggal)} ${esc(p.jam)} WIB · ${p.likes} likes · ${p.balasan} balasan</div>
        <p>Kode: <b>${esc(p.kode.join(", ") || "—")}</b> · sentimen <span class="badge ${p.sentimen === "negatif" ? "neg" : p.sentimen === "positif" ? "pos" : ""}">${esc(p.sentimen)}</span>
        ${p.sumber_asli ? ` · sumber asli: ${esc(p.sumber_asli)}` : ""}${p.klaim_samar.length ? ` · <span class="badge ISI">klaim samar: ${esc(p.klaim_samar.join(", "))}</span>` : ""}</p>
        <pre class="post">${esc(p.isi)}</pre></div>
        <h2>Baris untuk berkas peristiwa</h2>
        <div class="tablewrap">${table(p.baris_peristiwa, Object.keys(p.baris_peristiwa[0]).map((k) => ({ k, t: k })))}</div>
        <p class="muted">Tempel tautan ini di tab Event study untuk ikut menghitungnya, atau simpan lewat CLI:
        <code>python -m eit.stockbit URL --events data/events_KODE.csv</code></p>`;
    } catch (err) { status("#sbStatus", err.message, true); }
  });
});

// ---------- WhatsApp ----------
let WA_SAL = [];
async function loadWa() {
  WA_SAL = await api("/api/whatsapp/saluran");
  $("#waSaluran").innerHTML = WA_SAL.map((x) => `<option value="${esc(x.kunci)}">${esc(x.nama)} (${esc(x.jenis)})</option>`).join("");
  waInfo();
}
function waInfo() {
  const s = WA_SAL.find((x) => x.kunci === $("#waSaluran").value);
  if (s) $("#waInfo").innerHTML = `<b>${esc(s.nama)}</b> · ${link(s.url, "buka saluran")}<div class="muted">${esc(s.catatan)}</div>`;
}
$("#waSaluran").addEventListener("change", waInfo);
function waBody() {
  const f = $("#waForm");
  return JSON.stringify({ saluran: f.saluran.value, teks: f.teks.value, waktu: f.waktu.value || null });
}
$("#waForm").addEventListener("submit", (e) => {
  e.preventDefault();
  busy($("button[type=submit]", e.target), async () => {
    try {
      const r = await api("/api/whatsapp/urai", { method: "POST", body: waBody() });
      status("#waStatus", `${r.pesan.length} pesan · ${r.berita.length} baris berita`);
      $("#waHasil").innerHTML = table(r.pesan, [
        { k: "tanggal", t: "Tanggal" }, { k: "jam", t: "Jam" }, { k: "kode", t: "Kode", f: (v) => `<b>${esc(v.replaceAll(";", ", ")) || "—"}</b>` },
        { k: "sentimen", t: "Sentimen", f: (v) => `<span class="badge ${v === "negatif" ? "neg" : v === "positif" ? "pos" : ""}">${esc(v)}</span>` },
        { k: "tanda", t: "Tanda", f: (v) => (v ? v.split("; ").map((x) => `<span class="badge FLAG">${esc(x)}</span>`).join(" ") : '<span class="badge AMAN">tidak ada</span>') },
        { k: "rekomendasi", t: "Kata rekomendasi" }, { k: "sumber_asli", t: "Sumber asli" },
        { k: "judul", t: "Pesan", f: (v, r) => `<details><summary>${esc(v)}</summary><pre class="post">${esc(r.teks)}</pre></details>` }]);
    } catch (err) { status("#waStatus", err.message, true); }
  });
});
$("#waSimpan").addEventListener("click", (e) => busy(e.target, async () => {
  try {
    const r = await api("/api/whatsapp/simpan", { method: "POST", body: waBody() });
    status("#waStatus", `${r.ditambahkan} baris baru disimpan ke ${r.berkas} (ikut dinilai filter berita di run_all.py)`);
  } catch (err) { status("#waStatus", err.message, true); }
}));

// ---------- penelusuran rumor ----------
$("#rmForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const f = e.target;
  busy($("button", f), async () => {
    status("#rmStatus", "Menelusuri Google News, artikel, dan harga… (bisa 30–60 detik)"); $("#rmHasil").innerHTML = "";
    try {
      const h = await api("/api/rumor", { method: "POST", body: JSON.stringify({
        kode: f.kode.value, nama: f.nama.value, kata: f.kata.value, tanggal: f.tanggal.value || null,
        urls: f.urls.value.split("\n").map((s) => s.trim()).filter(Boolean) }) });
      status("#rmStatus", `${h.berita.length} pemberitaan · ${h.artikel.length} artikel dianalisis`);
      drawRumor(h);
    } catch (err) { status("#rmStatus", err.message, true); }
  });
});
function drawRumor(h) {
  const p = h.linimasa.pertama;
  const first = p ? `<b>${esc(p.media)}</b>, ${esc(p.presisi === "jam" ? p.terbit.replace("T", " ").slice(0, 16) + " WIB" : p.terbit.slice(0, 10) + " (jam tidak tercatat)")}: ${esc(p.judul)}
      ${p.pasti ? "" : `<div class="muted">Hari yang sama juga: ${esc(h.linimasa.hari_pertama.filter((m) => m !== p.media).join(", "))}; urutan jam tidak pasti.</div>`}` : "Tidak ada pemberitaan.";
  const v = h.volume || {};
  $("#rmHasil").innerHTML = `
    <div class="box"><h3>1. Siapa yang pertama memberitakan</h3>${first}<p>${esc(h.linimasa.pola)}</p></div>
    <div id="rmTimeline" class="chart"></div>
    <div class="box"><h3>2. Narasumber atau saling kutip</h3>
      <div class="tablewrap">${table(h.artikel, [
        { k: "media", t: "Media" }, { k: "terbit", t: "Terbit", f: (x) => esc((x || "").replace("T", " ").slice(0, 16)) },
        { k: "dasar", t: "Dasar", f: (x) => `<span class="badge ${x === "narasumber bernama" || x === "dokumen resmi" ? "AMAN" : x === "tidak jelas" ? "" : "FLAG"}">${esc(x)}</span>` },
        { k: "narasumber", t: "Narasumber", f: (x, r) => esc((x.length ? x : r.jabatan).slice(0, 3).join(", ")) },
        { k: "anonim", t: "Anonim", f: (x) => esc(x.slice(0, 2).join(", ")) }, { k: "mengutip", t: "Mengutip", f: (x) => esc(x.slice(0, 3).join(", ")) },
        { k: "judul", t: "Artikel", f: (x, r) => link(r.url, x) }])}</div></div>
    <div class="box"><h3>3. Bantahan</h3><span class="badge ${h.bantahan.status.startsWith("TERBUKA") ? "ISI" : h.bantahan.status.startsWith("DIBANTAH") ? "FLAG" : ""}">${esc(h.bantahan.status)}</span> ${esc(h.bantahan.teks)}</div>
    <div class="box"><h3>4. Perubahan kepemilikan (petunjuk dari judul)</h3><div class="tablewrap">${table(h.kepemilikan_judul, [
        { k: "tanggal", t: "Tanggal" }, { k: "media", t: "Media" }, { k: "arah", t: "Arah", f: (x) => `<span class="badge ${x === "turun" ? "neg" : x === "naik" ? "pos" : ""}">${esc(x)}</span>` },
        { k: "persen", t: "%", cls: () => "num" }, { k: "judul", t: "Judul" }])}</div>
      ${h.keterbukaan.length ? `<h3 style="margin-top:12px">Keterbukaan (input manual)</h3><div class="tablewrap">${table(h.keterbukaan, Object.keys(h.keterbukaan[0]).map((k) => ({ k, t: k })))}</div>`
        : `<p class="muted">Keterbukaan BEI/UMA/SIPP belum diisi: simpan <code>data/keterbukaan_${esc(h.kode)}.csv</code> (lihat templat).</p>`}</div>
    <div class="box"><h3>5. Volume dan harga di sekitar berita pertama</h3>
      ${v.status === "ok" ? `<ul>${v.temuan.map((t) => `<li>${esc(t)}</li>`).join("")}</ul><div id="rmVol" class="chart"></div>` : `<p class="muted">${esc(v.status || "harga tidak diambil")}</p>`}</div>
    <div class="box"><h3>6. Siapa yang diuntungkan bila rumor menyebar</h3>
      ${h.siapa_untung.map((u) => `<div style="margin:8px 0"><span class="badge ${esc(u.status)}">${esc(u.status)}</span> <b>${esc(u.pertanyaan)}</b><ul>${u.bukti.map((b) => `<li>${esc(b)}</li>`).join("")}</ul></div>`).join("")}</div>
    <h2>Semua pemberitaan</h2><div class="tablewrap">${table(h.berita, [
      { k: "terbit", t: "Terbit", f: (x, r) => esc(r.presisi === "jam" ? x.replace("T", " ").slice(0, 16) : x.slice(0, 10)) },
      { k: "media", t: "Media" }, { k: "judul", t: "Judul" }, { k: "akses", t: "Akses", f: (x) => `<span class="badge">${esc(x)}</span>` }])}</div>
    <p><button class="ghost" id="rmUnduh">Unduh laporan Markdown</button></p>`;
  $("#rmUnduh").onclick = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([h.markdown], { type: "text/markdown" }));
    a.download = `rumor_${h.kode}.md`; a.click();
  };
  if (h.per_hari.length) plot("rmTimeline", [{ x: h.per_hari.map((x) => x.tanggal), y: h.per_hari.map((x) => x.jumlah), type: "bar",
    text: h.per_hari.map((x) => x.media), textposition: "none", hovertemplate: "%{x|%d %b %Y}: %{y} berita<br>%{text}<extra></extra>", marker: { color: "#2557d6" } }],
    { height: 220, margin: { l: 40, r: 10, t: 10, b: 30 }, yaxis: { title: "Berita/hari" } }, PLOT);
  if (v.status === "ok" && v.tabel.length) plot("rmVol", [
    { x: v.tabel.map((x) => x.hari), y: v.tabel.map((x) => x.rasio_volume), type: "bar", name: "Volume ÷ median", marker: { color: v.tabel.map((x) => (x.rasio_volume >= 3 ? "#b42318" : "#c7cdd8")) } },
    { x: v.tabel.map((x) => x.hari), y: v.tabel.map((x) => (x.ar == null ? null : x.ar * 100)), type: "scatter", mode: "lines+markers", name: "AR (%)", yaxis: "y2", line: { color: "#2557d6" } },
  ], { height: 260, margin: { l: 45, r: 45, t: 10, b: 35 }, legend: { orientation: "h" }, xaxis: { title: "Hari bursa relatif terhadap berita pertama" },
    yaxis: { title: "× median" }, yaxis2: { overlaying: "y", side: "right", title: "AR %" },
    shapes: [{ type: "line", x0: -0.5, x1: -0.5, yref: "paper", y0: 0, y1: 1, line: { dash: "dot", color: "#667085" } }] }, PLOT);
}

// ---------- BBM ----------
let BBM = null;
async function loadBbm(unduh) {
  status("#bbmStatus", unduh ? "Mengunduh harga 35 saham sejak 2012… (sekitar 1 menit)" : "Menghitung…");
  try {
    BBM = await api(`/api/bbm${unduh ? "?unduh=true" : ""}`);
    status("#bbmStatus", BBM.peristiwa.map((p) => `${p.id}: ${p.keterangan}`).join(" · "));
    drawBbm();
  } catch (err) { status("#bbmStatus", err.message, true); }
}
function drawBbm() {
  const w = $("#bbmJendela").value, tcol = "t" + w.slice(3), scol = "sig" + w.slice(3);
  const groups = Object.keys(BBM.kelompok), evs = BBM.peristiwa.map((p) => p.id);
  const get = (g, e) => BBM.portofolio.find((r) => r.grup === g && r.peristiwa === e) || {};
  plot("bbmChart", evs.map((e, i) => ({
    name: e, type: "bar", orientation: "h", y: groups, x: groups.map((g) => (get(g, e)[w] ?? null) * 100),
    text: groups.map((g) => { const r = get(g, e); return r[w] == null ? "" : `t=${num(r[tcol], 1)}${r[scol] ? "*" : ""}`; }),
    textposition: "none", hovertemplate: "%{y} · " + e + ": %{x:.1f}% (%{text})<extra></extra>", marker: { color: ["#9db5ef", "#5b82e0", "#1d3f9e"][i] },
  })), { barmode: "group", height: 380, margin: { l: 170, r: 20, t: 10, b: 35 }, xaxis: { title: "CAR (%)", zeroline: true }, legend: { orientation: "h" } }, PLOT);
  const rows = groups.map((g) => Object.fromEntries([["grup", g], ...evs.map((e) => [e, get(g, e)])]));
  $("#bbmTable").innerHTML = table(rows, [{ k: "grup", t: "Kelompok", f: (v) => `<span title="${esc(BBM.kelompok[v])}">${esc(v)}</span>` },
    ...evs.map((e) => ({ k: e, t: e, f: (r) => (r[w] == null ? "—" : `${pct(r[w], 1)} <span class="muted">(t=${num(r[tcol], 1)}${r[scol] ? "*" : ""})</span>`), cls: (r) => "num " + sign(r[w]) }))]);
  if (BBM.intraday) {
    $("#bbmIntraTitle").textContent = `Reaksi intraday ${BBM.intraday.tanggal} (AR sebelum dan sesudah jam berita)`;
    $("#bbmIntra").innerHTML = table(BBM.intraday.data, [{ k: "kode", t: "Kode" }, { k: "grup", t: "Kelompok" },
      { k: "beta", t: "β", f: (v) => num(v), cls: () => "num" },
      { k: "ar_pagi", t: "AR pagi", f: (v) => pct(v), cls: (v) => "num " + sign(v) },
      { k: "ar_sesudah", t: "AR sesudah berita", f: (v) => pct(v), cls: (v) => "num " + sign(v) }]);
  }
}
$("#bbmMuat").addEventListener("click", (e) => busy(e.target, () => loadBbm(false)));
$("#bbmUnduh").addEventListener("click", (e) => busy(e.target, () => loadBbm(true)));
$("#bbmJendela").addEventListener("change", () => BBM && drawBbm());

// ---------- isu ----------
let ISU = [];
async function loadIsu() {
  const [r, b] = await Promise.all([api("/api/isu"), api("/api/berita")]);
  ISU = r.isu; renderIsu();
  $("#beritaTable").innerHTML = table(b, [{ k: "tanggal", t: "Tanggal" }, { k: "kode", t: "Kode" }, { k: "judul", t: "Judul", f: (v, x) => link(x.url, v) },
    { k: "sentimen", t: "Sentimen" }, { k: "sumber_jenis", t: "Sumber" }]);
}
function renderIsu() {
  const q = $("#isuCari").value.toLowerCase();
  const rows = ISU.filter((r) => !q || Object.values(r).join(" ").toLowerCase().includes(q));
  $("#isuTable").innerHTML = table(rows, [{ k: "tanggal", t: "Tanggal" }, { k: "kode", t: "Kode" }, { k: "kategori", t: "Kategori" },
    { k: "judul", t: "Judul", f: (v, r) => link(r.sumber, v) },
    { k: "tingkat", t: "Tingkat", f: (v) => `<span class="badge ${v === "Kritis" || v === "Tinggi" ? "FLAG" : v === "Rendah" ? "AMAN" : "ISI"}">${esc(v)}</span>` },
    { k: "status", t: "Status" }, { k: "terdampak", t: "Terdampak" }, { k: "skor_efek", t: "Efek", cls: () => "num" }]);
}
$("#isuCari").addEventListener("input", renderIsu);

loadRingkasan();
loadWa();

// ---------- Smart Money ----------
const rp = (v) => {
  if (v == null) return "—";
  const a = Math.abs(v), s = v < 0 ? "−" : "";
  if (a >= 1e12) return `${s}Rp${(a / 1e12).toFixed(2).replace(".", ",")} T`;
  if (a >= 1e9) return `${s}Rp${(a / 1e9).toFixed(1).replace(".", ",")} M`;
  if (a >= 1e6) return `${s}Rp${(a / 1e6).toFixed(0)} jt`;
  return `${s}Rp${Math.round(a).toLocaleString("id-ID")}`;
};
const skorBadge = (v) => `<span class="badge ${v >= 4 ? "FLAG" : ""}">${esc(v)}</span>`;
// Smart Money Swing Tool lengkap (/smart-money/) disematkan di bawah tab ini
const kodeSmw = (v) => `<a class="kode" data-smw="${esc(v)}">${esc(v)}</a>`;
function bukaSmw(hash) {
  const f = $("#smwFrame");
  const url = "/smart-money/" + (hash ? "#" + hash : "");
  if (f.getAttribute("src") !== url) f.setAttribute("src", url);
}
document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-smw]");
  if (!a) return;
  bukaSmw("chart/" + encodeURIComponent(a.dataset.smw));
  $("#smwJudul").scrollIntoView({ behavior: "smooth" });
});
async function loadSmartMoney(tanggal) {
  try {
    const r = await api("/api/smart-money" + (tanggal ? `?tanggal=${encodeURIComponent(tanggal)}` : ""));
    const tgl = r.tanggal ? r.tanggal.slice(0, 10) : "";
    $("#smTanggal").innerHTML = r.hari.slice().reverse().map((d) => `<option ${d === tgl ? "selected" : ""}>${esc(d)}</option>`).join("");
    if (!r.tanggal) {
      $("#smKpi").innerHTML = ""; $("#smHarian").innerHTML = ""; $("#smMulti").innerHTML = ""; unplot("smChart");
      status("#smStatus", "Belum ada riwayat. Unggah file Ringkasan Saham BEI untuk mulai.");
      return;
    }
    const kpi = [["Hari disaring", tgl], ["Riwayat", `${r.n_hari} hari`], ["Kandidat harian", r.harian.length],
      ["Kandidat multi-hari", r.multi ? r.multi.length : `aktif di ${r.min_hari_multi} hari`]];
    $("#smKpi").innerHTML = kpi.map(([k, v]) => `<div class="card"><div class="v">${esc(v)}</div><div class="k">${esc(k)}</div></div>`).join("");
    const krit = (o) => Object.entries(o).map(([k, v]) => `<b>${esc(k)}</b>: ${esc(v)}`).join(" · ");
    $("#smKritH").innerHTML = `Wajib asing_beli. Likuid: nilai ≥ ${rp(r.parameter.min_nilai)}, frekuensi ≥ ${r.parameter.min_frek}, harga ≥ ${r.parameter.min_harga}. ` + krit(r.kriteria_harian);
    $("#smKritM").innerHTML = "Tampil bila skor ≥ 3. " + krit(r.kriteria_multi);
    const top = r.harian.slice(0, 20);
    if (top.length) {
      plot("smChart", [{ type: "bar", x: top.map((x) => x.kode), y: top.map((x) => x.net_asing_rp),
        marker: { color: top.map((x) => (x.skor >= 4 ? "#1f7a3a" : "#2557d6")) },
        text: top.map((x) => `skor ${x.skor}`), hovertemplate: "%{x}: %{y:,.0f}<br>%{text}<extra></extra>" }],
        { height: 300, margin: { l: 70, r: 10, t: 10, b: 40 }, yaxis: { title: "Net asing (Rp)" } });
    } else unplot("smChart");
    $("#smHarian").innerHTML = table(r.harian, [
      { k: "kode", t: "Kode", f: kodeSmw }, { k: "nama", t: "Nama" }, { k: "close", t: "Tutup", cls: () => "num" },
      { k: "chg_pct", t: "Chg %", f: (v) => num(v), cls: (v) => "num " + sign(v) },
      { k: "net_asing_rp", t: "Net asing", f: rp, cls: (v) => "num " + sign(v) },
      { k: "net_asing_pct", t: "% volume", f: (v) => pct(v, 1), cls: () => "num" },
      { k: "posisi_close", t: "Posisi tutup", f: (v) => num(v), cls: () => "num" },
      { k: "rp_per_trx", t: "Rp/transaksi", f: rp, cls: () => "num" },
      { k: "nonreg_pct", t: "Nego %", f: (v) => num(v, 1), cls: () => "num" },
      { k: "skor", t: "Skor", f: skorBadge }, { k: "kriteria", t: "Kriteria" },
    ]);
    $("#smMulti").innerHTML = r.multi ? table(r.multi, [
      { k: "kode", t: "Kode", f: kodeSmw }, { k: "nama", t: "Nama" }, { k: "close", t: "Tutup", cls: () => "num" },
      { k: "net5_rp", t: "Net asing 5h", f: rp, cls: (v) => "num " + sign(v) },
      { k: "hari_beli5", t: "Hari beli", f: (v) => num(v, 0), cls: () => "num" },
      { k: "harga5_pct", t: "Harga 5h %", f: (v) => num(v), cls: (v) => "num " + sign(v) },
      { k: "vol_vs_avg", t: "Vol/rata²", f: (v) => num(v), cls: () => "num" },
      { k: "trx_vs_avg", t: "Trx/median", f: (v) => num(v), cls: () => "num" },
      { k: "range_vs_avg", t: "Range/rata²", f: (v) => num(v), cls: () => "num" },
      { k: "skor", t: "Skor", f: skorBadge }, { k: "kriteria", t: "Kriteria" },
    ]) : `<p class="muted" style="padding:10px 14px">Butuh ${r.min_hari_multi} hari riwayat (sekarang ${r.n_hari}).</p>`;
    status("#smStatus", "");
  } catch (e) { status("#smStatus", e.message, true); }
}
$("#smUnggah").addEventListener("click", (e) => busy(e.target, async () => {
  const files = [...$("#smFile").files];
  if (!files.length) return status("#smStatus", "Pilih file .xlsx dulu", true);
  const hasil = [];
  for (const f of files) {
    status("#smStatus", `Mengunggah ${f.name}…`);
    const r = await fetch(`/api/smart-money/unggah?nama=${encodeURIComponent(f.name)}`, {
      method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: f });
    const b = await r.json().catch(() => ({}));
    if (!r.ok) { status("#smStatus", b.detail || `HTTP ${r.status}`, true); return; }
    hasil.push(`${b.tanggal.slice(0, 10)} (${b.saham} saham)`);
  }
  await loadSmartMoney();
  $("#smwFrame").contentWindow?.location.reload();
  status("#smStatus", `Ditambahkan: ${hasil.join(", ")}`);
}));
$("#smTanggal").addEventListener("change", (e) => loadSmartMoney(e.target.value));
$("#smUnduh").addEventListener("click", () => {
  const t = $("#smTanggal").value;
  window.location = "/api/smart-money/unduh" + (t ? `?tanggal=${encodeURIComponent(t)}` : "");
});
document.querySelector('.tab[data-tab="smartmoney"]').addEventListener("click", () => {
  if (!$("#smKpi").innerHTML) loadSmartMoney();
  if (!$("#smwFrame").getAttribute("src")) bukaSmw("");
});

// ---------- tautan langsung: /?tab=event&kode=ADHI, /?tab=rumor&kode=DGIK, /?tab=smartmoney&kode=BBCA ----------
(() => {
  const q = new URLSearchParams(location.search);
  const tab = q.get("tab"), kode = (q.get("kode") || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  if (!tab) return;
  const btn = document.querySelector(`.tab[data-tab="${CSS.escape(tab)}"]`);
  if (!btn) return;
  if (kode && tab === "event") $("#evForm").ticker.value = kode;
  if (kode && tab === "rumor") { const f = $("#rmForm"); f.kode.value = kode; f.nama.value = ""; f.kata.value = ""; }
  btn.click();
  if (kode && tab === "smartmoney") bukaSmw("chart/" + kode);
  if (kode && tab === "event") setTimeout(() => $("#evForm").requestSubmit(), 300);
})();
