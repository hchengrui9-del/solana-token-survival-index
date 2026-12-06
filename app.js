// Solana Token Survival Index — static front end.
// Reads precomputed snapshots (data/cohorts.json, data/samples/*.json).
// Token lookup uses the Cloudflare Worker proxy when LOOKUP_API is set,
// and falls back to precomputed samples otherwise. No build step,
// no external dependencies.

// Base URL of the deployed lookup Worker (see worker/), e.g.
// "https://solana-token-survival-lookup.<account>.workers.dev".
// Leave "" to serve precomputed samples only.
const LOOKUP_API = "https://stsi-lookup.hchengrui9.workers.dev";

const SAMPLE_FALLBACK = {
  generated_at: null, source: "sample", status: "sample",
  summary: {
    overall: { day7: { n: 0, rate: null, ci95: [null, null] }, day30: { n: 0, rate: null, ci95: [null, null] } },
    by_launchpad: {}
  },
  liquidity_crosscheck: null
};

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function pct(x) { return x == null ? "—" : (x * 100).toFixed(1) + "%"; }
function fmtUsd(x) {
  if (x == null) return "—";
  x = Number(x);
  if (x >= 1e9) return "$" + (x / 1e9).toFixed(2) + "B";
  if (x >= 1e6) return "$" + (x / 1e6).toFixed(2) + "M";
  if (x >= 1e3) return "$" + (x / 1e3).toFixed(1) + "k";
  return "$" + x.toFixed(2);
}

async function loadJson(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(url + " " + r.status);
  return r.json();
}

function renderHero(data) {
  const s = data.summary || SAMPLE_FALLBACK.summary;
  document.getElementById("stat-day7").textContent = pct(s.overall.day7.rate);
  document.getElementById("stat-day30").textContent = pct(s.overall.day30.rate);
  document.getElementById("stat-n").textContent = (s.overall.day7.n || 0).toLocaleString();
  // Zombie gap compares like with like: day-7 trading vs liquid today on
  // the SAME tokens (those old enough for day-7 to be observable). The
  // full-registry cross-check is the fallback for older data files.
  const liq = data.liquidity_crosscheck_day7_universe || data.liquidity_crosscheck;
  const zombie = (liq && liq.rate != null && s.overall.day7.rate != null)
    ? s.overall.day7.rate - liq.rate : null;
  document.getElementById("stat-zombie").textContent = zombie == null ? "—" : (zombie * 100).toFixed(1) + " pts";
  const note = document.getElementById("data-note");
  if (data.status === "sample") {
    note.textContent = "Sample layout — cohort data pipeline has not published yet.";
  } else {
    note.textContent = "Cohorts: " + (data.cohorts || []).map(c => c.cohort_start).join(", ") +
      " · Source: " + (data.source === "coingecko" ? "CoinGecko API" : data.source) +
      " · Generated " + (data.generated_at || "").slice(0, 10) +
      ". Day-7 survival 95% CI: " + pct(s.overall.day7.ci95[0]) + "–" + pct(s.overall.day7.ci95[1]) + ".";
  }
  document.getElementById("foot-updated").textContent =
    data.generated_at ? "Data generated " + data.generated_at.slice(0, 16).replace("T", " ") + " UTC" : "";
}

function renderChart(data) {
  const box = document.getElementById("chart-box");
  const byLp = (data.summary && data.summary.by_launchpad) || {};
  const rows = Object.entries(byLp)
    .filter(([, v]) => v.day7.n > 0)
    .sort((a, b) => (b[1].day7.rate || 0) - (a[1].day7.rate || 0));
  if (!rows.length) {
    box.innerHTML = "<p class='fineprint'>No cohort data yet — run pipeline/backfill_cohorts.py.</p>";
    return;
  }
  const W = 920, rowH = 64, padL = 210, padR = 90, top = 34;
  const H = top + rows.length * rowH + 30;
  const x = v => padL + v * (W - padL - padR);
  let svg = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Survival by launchpad">`;
  // gridlines
  for (const g of [0, 0.25, 0.5, 0.75, 1]) {
    svg += `<line x1="${x(g)}" y1="${top - 8}" x2="${x(g)}" y2="${H - 24}" stroke="#232a3a"/>` +
      `<text x="${x(g)}" y="${H - 8}" fill="#98a2b8" font-size="11" text-anchor="middle">${g * 100}%</text>`;
  }
  svg += `<rect x="${padL}" y="8" width="12" height="12" fill="#9945ff"/><text x="${padL + 18}" y="18" fill="#e8ecf3" font-size="12">Day 7</text>` +
    `<rect x="${padL + 80}" y="8" width="12" height="12" fill="#14f195"/><text x="${padL + 98}" y="18" fill="#e8ecf3" font-size="12">Day 30</text>`;
  rows.forEach(([lp, v], i) => {
    const y = top + i * rowH;
    svg += `<text x="${padL - 10}" y="${y + 22}" fill="#e8ecf3" font-size="13" text-anchor="end">${esc(lp)}</text>` +
      `<text x="${padL - 10}" y="${y + 38}" fill="#98a2b8" font-size="11" text-anchor="end">n=${v.day7.n}</text>`;
    const bar = (stat, yy, color) => {
      if (stat.rate == null) return `<text x="${padL + 4}" y="${yy + 12}" fill="#98a2b8" font-size="11">pending</text>`;
      const w = Math.max(2, x(stat.rate) - padL);
      let s = `<rect x="${padL}" y="${yy}" width="${w}" height="13" rx="3" fill="${color}"/>`;
      if (stat.ci95[0] != null) {
        s += `<line x1="${x(stat.ci95[0])}" y1="${yy + 6.5}" x2="${x(stat.ci95[1])}" y2="${yy + 6.5}" stroke="#e8ecf3" stroke-width="1.4"/>` +
          `<line x1="${x(stat.ci95[0])}" y1="${yy + 2}" x2="${x(stat.ci95[0])}" y2="${yy + 11}" stroke="#e8ecf3"/>` +
          `<line x1="${x(stat.ci95[1])}" y1="${yy + 2}" x2="${x(stat.ci95[1])}" y2="${yy + 11}" stroke="#e8ecf3"/>`;
      }
      const labelX = Math.min((stat.ci95[1] != null ? x(stat.ci95[1]) : x(stat.rate)) + 8, W - 52);
      s += `<text x="${labelX}" y="${yy + 11}" fill="#e8ecf3" font-size="12">${pct(stat.rate)}</text>`;
      return s;
    };
    svg += bar(v.day7, y + 4, "#9945ff") + bar(v.day30, y + 24, "#14f195");
  });
  svg += "</svg>";
  box.innerHTML = svg;

  let t = "<table><thead><tr><th>Launchpad</th><th>n</th><th>Day 7</th><th>95% CI</th><th>Day 30</th><th>95% CI</th></tr></thead><tbody>";
  for (const [lp, v] of rows) {
    t += `<tr><td>${esc(lp)}</td><td>${v.day7.n}</td><td>${pct(v.day7.rate)}</td>` +
      `<td>${pct(v.day7.ci95[0])}–${pct(v.day7.ci95[1])}</td><td>${pct(v.day30.rate)}</td>` +
      `<td>${pct(v.day30.ci95[0])}–${pct(v.day30.ci95[1])}</td></tr>`;
  }
  document.getElementById("chart-table").innerHTML = t + "</tbody></table>";
}

const COMP_LABELS = { liquidity: "Liquidity", activity: "Activity", holders: "Holders", momentum: "Momentum", safety_age: "Safety & age" };

function inputsText(inputs) {
  return Object.entries(inputs || {})
    .filter(([, v]) => v !== null && v !== undefined)
    .map(([k, v]) => {
      let val = v;
      if (typeof v === "number" && k.endsWith("_usd")) val = fmtUsd(v);
      else if (typeof v === "number" && v !== 0 && Math.abs(v) < 0.01) val = v.toPrecision(3);
      else if (typeof v === "number") val = Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 });
      return k.replaceAll("_", " ") + ": " + val;
    }).join(" · ");
}

function renderLookup(d) {
  const box = document.getElementById("lookup-result");
  const h = d.health;
  const bandCls = "band-" + (h.band || "").split(" ")[0].replace("/", "");
  let html = `<div class="health-head">
    <div class="health-score">${h.score == null ? "—" : h.score}</div>
    <div><span class="band ${bandCls}">${esc(h.band)}</span>
    <div class="token-meta" style="margin-top:6px"><strong>${esc(d.symbol || "")}</strong> ${esc(d.name || "")} · ${esc(d.mint.slice(0, 6))}…${esc(d.mint.slice(-4))}</div>
    <div class="token-meta">Launchpad: ${esc(d.launchpad)} · Age: ${d.age_days == null ? "—" : d.age_days + "d"} · Reserve: ${fmtUsd(d.total_reserve_usd)} · 24h vol: ${fmtUsd(d.volume_h24_usd)} · Holders: ${d.holders == null ? "n/a" : Number(d.holders).toLocaleString()}${h.confidence === "low" ? " · low-confidence (partial data)" : ""}</div></div></div>`;
  for (const [key, c] of Object.entries(h.components)) {
    const na = c.points == null;
    const w = na ? 100 : Math.round(100 * c.points / c.max);
    html += `<div class="comp"><div class="comp-top"><span class="comp-name">${COMP_LABELS[key] || key}</span>` +
      `<span class="comp-pts">${na ? "n/a" : c.points + " / " + c.max}</span></div>` +
      `<div class="bar"><div class="bar-fill${na ? " na" : ""}" style="width:${w}%"></div></div>` +
      `<div class="comp-inputs">${esc(inputsText(c.inputs))}${c.note ? " · " + esc(c.note) : ""}</div></div>`;
  }
  if (h.renormalized) html += `<p class="fineprint">Score renormalized over available components (${h.available_max}/100 points observable).</p>`;
  box.innerHTML = html;
}

let SAMPLES = {};
async function initLookup() {
  try {
    SAMPLES = await loadJson("data/samples/index.json");
  } catch (e) { SAMPLES = {}; }
  const row = document.getElementById("sample-row");
  for (const [mint, meta] of Object.entries(SAMPLES)) {
    const b = document.createElement("button");
    b.className = "sample-chip";
    b.textContent = meta.label;
    b.onclick = () => { document.getElementById("mint-input").value = mint; doLookup(); };
    row.appendChild(b);
  }
  document.getElementById("mint-btn").onclick = doLookup;
  document.getElementById("mint-input").addEventListener("keydown", e => { if (e.key === "Enter") doLookup(); });
  const first = Object.keys(SAMPLES)[0];
  if (first) { document.getElementById("mint-input").value = first; doLookup(); }
}

function setLookupMode(text) {
  const el = document.getElementById("lookup-mode");
  if (el) el.textContent = text;
}

async function doLookup() {
  const mint = document.getElementById("mint-input").value.trim();
  const box = document.getElementById("lookup-result");
  const btn = document.getElementById("mint-btn");
  if (!mint) { box.innerHTML = "<p class='fineprint'>Enter a mint address.</p>"; return; }

  if (LOOKUP_API) {
    btn.disabled = true;
    box.innerHTML = "<p class='fineprint'>Checking token…</p>";
    try {
      const r = await fetch(LOOKUP_API.replace(/\/$/, "") + "/lookup?mint=" + encodeURIComponent(mint));
      const body = await r.json().catch(() => ({}));
      if (r.ok && body.health) {
        renderLookup(body);
        setLookupMode("Live lookup via CoinGecko API (edge-cached 60s per token).");
        return;
      }
      if (r.status === 404) {
        box.innerHTML = "<p class='fineprint'>No Solana token found for that mint address.</p>";
        return;
      }
      if (r.status === 429) {
        box.innerHTML = "<p class='fineprint'>CoinGecko rate limit reached — wait a minute and retry.</p>";
        return;
      }
      throw new Error(body.error || ("lookup proxy HTTP " + r.status));
    } catch (e) {
      // Proxy unreachable/failed: fall through to samples below.
      if (!SAMPLES[mint]) {
        box.innerHTML = "<p class='fineprint'>Live lookup unavailable (" + esc(e.message) + "). " +
          "Try one of the sample tokens above.</p>";
        return;
      }
    } finally {
      btn.disabled = false;
    }
  }

  const meta = SAMPLES[mint];
  if (!meta) {
    box.innerHTML = "<p class='fineprint'>Demo mode serves precomputed samples only — try one of the sample tokens above. " +
      "Live lookup runs through the serverless proxy in production (see README).</p>";
    return;
  }
  try {
    renderLookup(await loadJson(meta.file));
    setLookupMode(LOOKUP_API
      ? "Live proxy unreachable — showing a precomputed sample for this token."
      : "Demo mode: lookups are served from precomputed samples. Live lookup runs through the serverless proxy in production (see README).");
  } catch (e) {
    box.innerHTML = "<p class='fineprint'>Could not load sample data (" + esc(e.message) + ").</p>";
  }
}

(async function main() {
  let data = SAMPLE_FALLBACK;
  try { data = await loadJson("data/cohorts.json"); } catch (e) { /* sample layout */ }
  renderHero(data);
  renderChart(data);
  initLookup();
})();
