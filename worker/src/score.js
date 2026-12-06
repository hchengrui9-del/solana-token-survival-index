// Health-score + launchpad attribution logic, ported 1:1 from
// pipeline/common.py (same weights, wash guard, renormalization).
// Pure functions, no network — unit-testable under plain Node.

export const DEX_TO_LAUNCHPAD = {
  "pump-fun": "pump.fun",
  "pumpswap": "pump.fun (graduated)",
  "raydium-launchlab": "Raydium LaunchLab",
  "letsbonk-fun": "LetsBonk",
  "moonit": "Moonit",
  "stonkfun": "StonkFun",
  "manifest": "Direct DEX launch",
  "meteora-dbc": "Meteora DBC",
  "bags-fm": "Bags",
  "meteora-damm-v2": "Direct DEX launch",
  "moonshot": "Moonshot",
  "raydium": "Direct DEX launch",
  "raydium-clmm": "Direct DEX launch",
  "raydium-cpmm": "Direct DEX launch",
  "orca": "Direct DEX launch",
  "meteora": "Direct DEX launch",
  "meteora-dlmm": "Direct DEX launch",
  "pancakeswap-v3-solana": "Direct DEX launch",
  "byreal": "Direct DEX launch",
};

export function attributeLaunchpad(firstPoolDex, mint = null, launchpadDetails = null) {
  const dex = (firstPoolDex || "").toLowerCase();
  if (dex === "pumpswap") {
    const graduated = Boolean(mint && mint.endsWith("pump")) ||
      Boolean(launchpadDetails && launchpadDetails.completed);
    return graduated ? "pump.fun (graduated)" : "PumpSwap direct";
  }
  return DEX_TO_LAUNCHPAD[dex] || "Other";
}

export function parseTs(iso) {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isNaN(t) ? null : t / 1000;
}

export function firstPool(poolsData) {
  let best = null, bestTs = null;
  for (const pool of poolsData || []) {
    const ts = parseTs((pool.attributes || {}).pool_created_at);
    if (ts !== null && (bestTs === null || ts < bestTs)) {
      best = pool; bestTs = ts;
    }
  }
  return [best, bestTs];
}

export function relId(obj, relName) {
  const rel = ((obj || {}).relationships || {})[relName] || {};
  const data = rel.data || {};
  return data.id !== undefined ? data.id : null;
}

function clamp(x, lo = 0, hi = 1) { return Math.max(lo, Math.min(hi, x)); }

export function f(v) {
  if (v === null || v === undefined) return null;
  const n = Number(v);
  return Number.isNaN(n) ? null : n;
}

function round1(x) { return Math.round(x * 10) / 10; }
function round2(x) { return Math.round(x * 100) / 100; }

export function healthScore(tokenAttrs, infoAttrs, candles, ageDays, uniqueTradersH24 = null) {
  tokenAttrs = tokenAttrs || {};
  infoAttrs = infoAttrs || {};
  const comps = {};

  // Liquidity (25): log-scale reserve, $100 -> 0, $100k -> 25
  const reserve = f(tokenAttrs.total_reserve_in_usd);
  if (reserve !== null && reserve > 0) {
    const pts = 25 * clamp(Math.log10(reserve / 100) / Math.log10(100000 / 100));
    comps.liquidity = { points: round1(pts), max: 25, inputs: { total_reserve_usd: reserve } };
  } else {
    comps.liquidity = { points: null, max: 25, inputs: { total_reserve_usd: reserve }, note: "no reserve data" };
  }

  // Activity (25): vol/reserve (15, wash-guarded) + trader breadth (10)
  const vol24 = f((tokenAttrs.volume_usd || {}).h24);
  if (reserve && vol24 !== null) {
    const ratio = reserve > 0 ? vol24 / reserve : 0;
    let volPts = 15 * clamp(Math.log10(1 + ratio) / Math.log10(11));
    const wash = ratio > 20;
    if (wash) volPts /= 2;
    if (uniqueTradersH24) {
      const breadth = 10 * clamp(Math.log10(uniqueTradersH24) / 3);
      comps.activity = {
        points: round1(volPts + breadth), max: 25,
        inputs: { volume_h24_usd: vol24, vol_reserve_ratio: round2(ratio), unique_traders_h24: uniqueTradersH24, wash_guard_applied: wash },
      };
    } else {
      comps.activity = {
        points: round1(volPts), max: 15,
        inputs: { volume_h24_usd: vol24, vol_reserve_ratio: round2(ratio), unique_traders_h24: null, wash_guard_applied: wash },
        note: "trader breadth unavailable; scored on volume part only",
      };
    }
  } else {
    comps.activity = { points: null, max: 25, inputs: { volume_h24_usd: vol24 }, note: "no volume/reserve data" };
  }

  // Holders (20): count (12) + top-10 concentration (8)
  const holders = infoAttrs.holders || {};
  const hcount = holders.count !== undefined ? holders.count : null;
  const dist = holders.distribution_percentage || {};
  const top10 = f(dist.top_10);
  if (hcount) {
    const countPts = 12 * clamp(Math.log10(hcount / 10) / 3);
    if (top10 !== null) {
      const concPts = 8 * clamp((60 - top10) / 40);
      comps.holders = { points: round1(countPts + concPts), max: 20, inputs: { holders: hcount, top_10_pct: top10 } };
    } else {
      comps.holders = {
        points: round1(countPts), max: 12,
        inputs: { holders: hcount, top_10_pct: null },
        note: "concentration unavailable; scored on count only",
      };
    }
  } else {
    comps.holders = { points: null, max: 20, inputs: { holders: hcount }, note: "holder data unavailable (Beta coverage)" };
  }

  // Momentum (15): drawdown from ATH daily high
  const highs = (candles || []).filter(c => c && c.length >= 6 && c[2]).map(c => c[2]);
  const closes = (candles || []).filter(c => c && c.length >= 6 && c[4]).map(c => c[4]);
  if (highs.length && closes.length) {
    const ath = Math.max(...highs);
    const last = closes[closes.length - 1];
    const drawdown = ath > 0 ? 1 - last / ath : 1;
    const pts = 15 * clamp(1 - drawdown / 0.95);
    comps.momentum = {
      points: round1(pts), max: 15,
      inputs: { ath, last_close: last, drawdown_pct: round1(drawdown * 100) },
    };
  } else {
    comps.momentum = { points: null, max: 15, inputs: {}, note: "no OHLCV history" };
  }

  // Safety & age (15): mint 3 + freeze 3 + age 5 + gt_score 4 - dev penalty
  const mint = infoAttrs.mint_authority !== undefined ? infoAttrs.mint_authority : null;
  const freeze = infoAttrs.freeze_authority !== undefined ? infoAttrs.freeze_authority : null;
  const gt = f(infoAttrs.gt_score);
  const devPct = f(infoAttrs.developer_holding_percentage);
  if (mint === null && freeze === null && gt === null && ageDays === null) {
    comps.safety_age = { points: null, max: 15, inputs: {}, note: "no safety data" };
  } else {
    let pts = 0;
    if (mint === "no") pts += 3;
    if (freeze === "no") pts += 3;
    if (ageDays !== null && ageDays !== undefined) {
      pts += ageDays >= 30 ? 5 : ageDays >= 7 ? 3 : ageDays >= 1 ? 1 : 0;
    }
    if (gt !== null) pts += gt / 100 * 4;
    const penalty = devPct !== null && devPct > 20 ? 3 : 0;
    pts = Math.max(0, pts - penalty);
    comps.safety_age = {
      points: round1(pts), max: 15,
      inputs: {
        mint_authority: mint, freeze_authority: freeze,
        age_days: ageDays !== null && ageDays !== undefined ? round2(ageDays) : null,
        gt_score: gt, developer_holding_pct: devPct, dev_penalty: penalty,
      },
    };
  }

  // Renormalize over available components
  const avail = Object.values(comps).filter(v => v.points !== null);
  const maxSum = avail.reduce((s, v) => s + v.max, 0);
  const ptsSum = avail.reduce((s, v) => s + v.points, 0);
  const total = maxSum ? round1(100 * ptsSum / maxSum) : null;
  let band;
  if (total === null) band = "Unknown";
  else if (total >= 80) band = "Robust";
  else if (total >= 60) band = "Healthy";
  else if (total >= 40) band = "Fragile";
  else if (total >= 20) band = "Critical";
  else band = "Dead / near-dead";
  return { score: total, band, components: comps, renormalized: maxSum !== 100, available_max: maxSum };
}
