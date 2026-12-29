"use strict";
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const isUrdu = s => /[\u0600-\u06FF]/.test(s || "");
const state = { status: null, last: null };

async function api(path, body, form) {
  const opts = body === undefined ? {} : form ? { method: "POST", body } :
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const res = await fetch(path, opts);
  let data = {};
  try { data = await res.json(); } catch (e) { /* not json */ }
  if (!res.ok) throw new Error(data.error || `request failed (${res.status})`);
  return data;
}

document.querySelectorAll(".tabs button").forEach(b => b.addEventListener("click", () => {
  document.querySelectorAll(".tabs button").forEach(x => x.setAttribute("aria-selected", x === b));
  document.querySelectorAll(".tab").forEach(t => t.hidden = t.id !== `tab-${b.dataset.tab}`);
  if (b.dataset.tab === "data") loadData();
}));

/* ---------------------------------------------------------------- formatting */
function kindOf(col) {
  const c = col.toLowerCase();
  if (/percent|pct|rate|share|ratio/.test(c)) return "percent";
  if (/revenue|margin|cost|value|price|sales|profit|amount|change|spend/.test(c)) return "money";
  return "count";
}
function fmt(v, kind, ur) {
  if (v === null || v === undefined || v === "") return "-";
  if (typeof v !== "number") return String(v);
  if (kind === "percent") return `${v.toFixed(1)}%`;
  if (kind === "money") {
    const a = Math.abs(v), s = v < 0 ? "-" : "";
    if (ur) return a >= 1e7 ? `${s}${(a / 1e7).toFixed(2)} کروڑ` : a >= 1e5 ? `${s}${(a / 1e5).toFixed(1)} لاکھ` : `${s}${Math.round(a).toLocaleString()}`;
    return a >= 1e9 ? `${s}${(a / 1e9).toFixed(2)}B` : a >= 1e6 ? `${s}${(a / 1e6).toFixed(1)}M` : a >= 1e4 ? `${s}${(a / 1e3).toFixed(0)}K` : `${s}${Math.round(a).toLocaleString()}`;
  }
  return Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: 2 });
}
const pretty = c => c.replace(/_/g, " ").replace(/^q(\d) (\d{4})/, "Q$1 $2");

/* ---------------------------------------------------------------- status, examples, history */
async function loadStatus() {
  const s = await api("/api/status");
  state.status = s;
  const db = s.databases.find(d => d.active);
  $("#dbchip").textContent = `Data: ${db ? db.title : s.database}`;
  const ai = Object.entries(s.ai).filter(([, on]) => on).map(([k]) => k === "groq" ? "Groq" : "Gemini");
  $("#aichip").textContent = ai.length ? `AI writer: ${ai.join(" + ")}` : "Built in planner (offline)";
  $("#aichip").classList.toggle("on", ai.length > 0);
  const ex = s.sample ? [...s.examples.en.slice(0, 6), ...s.examples.ur.slice(0, 2)] : [];
  $("#examples").innerHTML = ex.map(q => `<button type="button" dir="auto">${esc(q)}</button>`).join("");
  document.querySelectorAll("#examples button").forEach(b => b.addEventListener("click", () => { $("#q").value = b.textContent; ask(); }));
  $("#history").innerHTML = s.history.slice(0, 15).map(h => `<li><button type="button" dir="auto">${esc(h.question)}</button></li>`).join("") || `<li class="hint">Nothing yet.</li>`;
  document.querySelectorAll("#history button").forEach(b => b.addEventListener("click", () => { $("#q").value = b.textContent; ask(); }));
  $("#groqstate").textContent = s.ai.groq ? "(saved)" : "(none)";
  $("#geministate").textContent = s.ai.gemini ? "(saved)" : "(none)";
}

/* ---------------------------------------------------------------- asking */
$("#askform").addEventListener("submit", ev => { ev.preventDefault(); ask(); });

async function ask() {
  const q = $("#q").value.trim();
  if (!q) return;
  $("#askbtn").disabled = true;
  $("#answer").innerHTML = `<div class="thinking"><p dir="auto">${esc(q)}</p><div class="bar"></div><p>Reading the question, writing and checking the SQL…</p></div>`;
  try {
    const r = await api("/api/ask", { question: q });
    state.last = r;
    render(r);
    loadStatus();
  } catch (e) {
    $("#answer").innerHTML = `<p class="qline" dir="auto">${esc(q)}</p><p class="err">${esc(e.message)}</p>`;
  } finally { $("#askbtn").disabled = false; }
}

const KEYWORDS = new Set("SELECT FROM WHERE GROUP BY ORDER LIMIT WITH AS AND OR LEFT JOIN ON BETWEEN SUM COUNT AVG ROUND COALESCE NULLIF ABS DISTINCT DESC ASC CASE WHEN THEN ELSE END IN NOT NULL HAVING USING INNER OUTER UNION ALL MIN MAX CAST STRFTIME SUBSTR LIKE IS".split(" "));
function highlight(sql) {
  let out = "";
  const re = /('(?:[^']|'')*')|(\b\d+(?:\.\d+)?\b)|([A-Za-z_][A-Za-z_0-9]*)|([\s\S])/g;
  let m;
  while ((m = re.exec(sql))) {
    if (m[1]) out += `<span class="s">${esc(m[1])}</span>`;
    else if (m[2]) out += `<span class="n">${m[2]}</span>`;
    else if (m[3]) out += KEYWORDS.has(m[3].toUpperCase()) ? `<span class="k">${m[3]}</span>` : esc(m[3]);
    else out += esc(m[4]);
  }
  return out;
}

function render(r) {
  const ur = r.language === "ur";
  const numCols = r.columns.map((c, i) => r.rows.length && r.rows.every(row => row[i] === null || typeof row[i] === "number"));
  const table = `<div class="tablewrap"><table><thead><tr>${r.columns.map((c, i) => `<th class="${numCols[i] ? "num" : ""}">${esc(pretty(c))}</th>`).join("")}</tr></thead>
    <tbody>${r.rows.slice(0, 200).map(row => `<tr>${row.map((v, i) => `<td class="${numCols[i] ? "num" : ""}">${esc(numCols[i] ? fmt(v, kindOf(r.columns[i]), false) : v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  const steps = [`Question understood by ${r.engine}`, ...r.checks, r.answer_by === "fixed sentence" ? "Answer built from the result" : `Answer worded by ${r.answer_by}`];
  $("#answer").innerHTML = `
    <p class="qline" dir="auto">${esc(r.question)}</p>
    <p class="reply" dir="${ur ? "rtl" : "ltr"}">${esc(r.answer)}</p>
    <div class="grid">
      <div class="card chart" id="chart"></div>
      <div class="card">
        <h3>How the agent got this</h3>
        <ul class="steps">${steps.map(s => `<li class="${/Fixed after/.test(s) ? "warn" : ""}">${esc(s)}</li>`).join("")}</ul>
        <h3>SQL</h3><pre class="sql" id="sqlview">${highlight(r.sql)}</pre>
        <div class="row"><button class="ghost" id="copysql" type="button">Copy SQL</button><button class="ghost" id="editsql" type="button">Edit and run</button>
          <button class="ghost" id="csv" type="button">Download CSV</button></div>
        <p class="meta">${r.row_count}${r.truncated ? "+" : ""} rows · ${r.seconds}s${r.data_range && r.data_range[0] ? ` · data ${r.data_range[0]} to ${r.data_range[1]}` : ""}</p>
      </div>
    </div>
    <details style="margin-top:1rem"><summary>Result table</summary>${table}</details>`;
  drawChart($("#chart"), r);
  $("#copysql").addEventListener("click", async () => { try { await navigator.clipboard.writeText(r.sql); $("#copysql").textContent = "Copied"; } catch (e) { /* ignore */ } });
  $("#csv").addEventListener("click", () => downloadCsv(r));
  $("#editsql").addEventListener("click", () => editSql(r));
}

function editSql(r) {
  const box = $("#sqlview");
  box.outerHTML = `<textarea class="sql" id="sqledit" spellcheck="false">${esc(r.sql)}</textarea>`;
  $("#editsql").textContent = "Run edited SQL";
  $("#editsql").onclick = async () => {
    try {
      const out = await api("/api/run_sql", { sql: $("#sqledit").value, question: r.question });
      render({ ...r, ...out, sql: out.sql, engine: "your edited SQL", answer_by: "fixed sentence", seconds: (out.ms / 1000).toFixed(2), truncated: out.truncated });
    } catch (e) { alert(e.message); }
  };
}

function downloadCsv(r) {
  const q = v => /[",\n]/.test(String(v ?? "")) ? `"${String(v).replace(/"/g, '""')}"` : String(v ?? "");
  const text = [r.columns.map(q).join(","), ...r.rows.map(row => row.map(q).join(","))].join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["\ufeff" + text], { type: "text/csv" }));
  a.download = "answer.csv";
  a.click();
}

/* ---------------------------------------------------------------- charts */
function drawChart(el, r) {
  const c = r.chart, ur = r.language === "ur";
  if (!c || c.type === "none" || c.type === "table") { el.innerHTML = `<p class="hint">This result is best read as a table below.</p>`; return; }
  if (c.type === "number") { el.innerHTML = `<p class="hint">${esc(pretty(c.y))}</p><p class="bignum">${esc(fmt(r.rows[0][0], c.format, ur))}</p>`; return; }
  const xi = r.columns.indexOf(c.x), yi = r.columns.indexOf(c.y);
  const data = r.rows.map(row => [String(row[xi]), row[yi]]).filter(d => d[1] !== null);
  if (c.type === "line") return line(el, data, c, ur);
  return bars(el, data.slice(0, 15), c, ur);
}
function tipOn(el, sel, text) {
  const tip = $("#tip");
  el.querySelectorAll(sel).forEach((n, i) => {
    n.addEventListener("mousemove", e => { tip.hidden = false; tip.textContent = text(i); tip.style.left = e.clientX + 12 + "px"; tip.style.top = e.clientY - 28 + "px"; });
    n.addEventListener("mouseleave", () => tip.hidden = true);
  });
}
function bars(el, data, c, ur) {
  const W = 640, row = 32, top = 28, H = top + data.length * row + 10, labelW = 190;
  const vals = data.map(d => d[1]);
  const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
  const plotW = W - labelW - 90;
  const x = v => labelW + (v - lo) / ((hi - lo) || 1) * plotW;
  const zero = x(0);
  let g = `<text class="ax" x="${labelW}" y="16">${esc(pretty(c.y))}</text><line x1="${zero}" x2="${zero}" y1="${top - 6}" y2="${H - 6}" stroke="#c5ced6"/>`;
  data.forEach(([name, v], i) => {
    const y = top + i * row, x0 = Math.min(zero, x(v)), w = Math.max(2, Math.abs(x(v) - zero));
    const color = c.diverging ? (v < 0 ? "var(--neg)" : "var(--pos)") : (i === 0 ? "var(--teal)" : "#7fb3b0");
    const label = name.length > 26 ? name.slice(0, 25) + "…" : name;
    const text = fmt(v, c.format, ur), inside = w > 90;
    const tx = v < 0 ? (inside ? x0 + 8 : x0 - 6) : (inside ? x0 + w - 8 : x0 + w + 6);
    const anchor = v < 0 ? (inside ? "start" : "end") : (inside ? "end" : "start");
    g += `<text class="lbl" x="${labelW - 10}" y="${y + 19}" text-anchor="end">${esc(label)}</text>
      <rect class="hit" x="${x0}" y="${y + 5}" width="${w}" height="${row - 10}" rx="4" fill="${color}"/>
      <text class="val" x="${tx}" y="${y + 20}" text-anchor="${anchor}" ${inside ? 'fill="#fff" style="fill:#fff"' : ""}>${esc(text)}</text>`;
  });
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="bar chart of ${esc(c.y)} by ${esc(c.x)}">${g}</svg>`;
  tipOn(el, "rect.hit", i => `${data[i][0]}: ${fmt(data[i][1], c.format, ur)}`);
}
function line(el, data, c, ur) {
  const W = 640, H = 300, L = 62, R = 16, T = 24, B = 34;
  const vals = data.map(d => d[1]);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.1 || Math.abs(hi) * 0.1 || 1; lo -= pad; hi += pad;
  if (lo > 0 && c.format !== "percent") lo = Math.max(0, lo);
  const x = i => L + i * (W - L - R) / Math.max(1, data.length - 1);
  const y = v => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  let g = `<text class="ax" x="${L}" y="14">${esc(pretty(c.y))}</text>`;
  for (let k = 0; k <= 3; k++) { const v = lo + (hi - lo) * k / 3; g += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#e6eaee"/><text class="ax" x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${esc(fmt(v, c.format, ur))}</text>`; }
  const step = Math.max(1, Math.ceil(data.length / 7));
  data.forEach((d, i) => { if (i % step === 0 || i === data.length - 1) g += `<text class="ax" x="${x(i)}" y="${H - 10}" text-anchor="${i === data.length - 1 ? "end" : i === 0 ? "start" : "middle"}">${esc(d[0])}</text>`; });
  const path = data.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d[1]).toFixed(1)}`).join("");
  g += `<path d="${path}" fill="none" stroke="var(--teal)" stroke-width="2.5" stroke-linejoin="round"/>`;
  g += data.map((d, i) => `<circle class="hit" cx="${x(i)}" cy="${y(d[1])}" r="5" fill="var(--teal)" stroke="#fff" stroke-width="2"/>`).join("");
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="line chart of ${esc(c.y)} over ${esc(c.x)}">${g}</svg>`;
  tipOn(el, "circle.hit", i => `${data[i][0]}: ${fmt(data[i][1], c.format, ur)}`);
}

/* ---------------------------------------------------------------- data tab */
async function loadData() {
  const s = await api("/api/status");
  $("#dblist").innerHTML = s.databases.map(d => `<div class="db ${d.active ? "active" : ""}"><span><b>${esc(d.title)}</b><br><span class="hint">${d.kind === "sample" ? "Invented company, safe to share in demos" : d.size_mb + " MB, uploaded"}</span></span>
    <span class="row">${d.active ? '<span class="hint">In use</span>' : `<button class="ghost" data-use="${esc(d.name)}">Use</button>`}${d.kind === "uploaded" ? `<button class="ghost" data-remove="${esc(d.name)}">Remove</button>` : ""}</span></div>`).join("");
  document.querySelectorAll("[data-use]").forEach(b => b.addEventListener("click", async () => { await api("/api/use", { name: b.dataset.use }); loadData(); loadStatus(); }));
  document.querySelectorAll("[data-remove]").forEach(b => b.addEventListener("click", async () => {
    if (!confirm("Remove this database from the agent?")) return;
    await api("/api/remove_db", { name: b.dataset.remove }); loadData(); loadStatus();
  }));
  const sc = await api("/api/schema");
  $("#schema").innerHTML = sc.tables.map(t => `<div class="tbl"><code>${esc(t.name)}</code> <span class="hint">${t.kind}, ${t.rows ?? "?"} rows</span>
    <div class="cols2">${t.columns.map(c => `<span><code>${esc(c.name)}</code> ${esc(c.type)}</span>`).join("")}</div></div>`).join("");
}
$("#uploadform").addEventListener("submit", async ev => {
  ev.preventDefault();
  const m = $(".msg", ev.target); m.className = "msg"; m.textContent = "Uploading…";
  try { const r = await api("/api/upload", new FormData(ev.target), true); m.className = "msg ok"; m.textContent = `Now using ${r.database}.`; loadData(); loadStatus(); }
  catch (e) { m.className = "msg err"; m.textContent = e.message; }
});

/* ---------------------------------------------------------------- settings */
$("#settingsform").addEventListener("submit", async ev => {
  ev.preventDefault();
  const f = ev.target, m = $(".msg", f);
  try { await api("/api/settings", { groq_key: f.groq_key.value, gemini_key: f.gemini_key.value }); f.groq_key.value = ""; f.gemini_key.value = ""; m.className = "msg ok"; m.textContent = "Saved."; loadStatus(); }
  catch (e) { m.className = "msg err"; m.textContent = e.message; }
});
$("#removekeys").addEventListener("click", async () => { await api("/api/settings", { remove_keys: true }); loadStatus(); });
document.querySelectorAll("[data-test]").forEach(b => b.addEventListener("click", async () => {
  const m = $("#settingsform .msg"); m.className = "msg"; m.textContent = "Testing…";
  try { const r = await api("/api/test_key", { service: b.dataset.test }); m.className = "msg " + (r.ok ? "ok" : "err"); m.textContent = r.message; }
  catch (e) { m.className = "msg err"; m.textContent = e.message; }
}));

loadStatus();
