// Solana Token Survival Index — live lookup proxy (Cloudflare Worker).
//
// GET /lookup?mint=<address>  -> health-score JSON (same schema as
//                                data/samples/*.json, produced by
//                                pipeline/lookup.py)
// GET /                       -> service info
//
// The CoinGecko API key lives only in the Worker secret COINGECKO_API_KEY
// (`wrangler secret put COINGECKO_API_KEY`) — never in this repo.
// Responses are edge-cached 60s per mint. Scoring logic: ./score.js,
// ported 1:1 from pipeline/common.py.

import { attributeLaunchpad, firstPool, relId, f, healthScore } from "./score.js";

const CG_BASE = "https://pro-api.coingecko.com/api/v3/onchain/networks/solana";
const CACHE_TTL = 60;
const MINT_RE = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;

function corsHeaders(env) {
  return {
    "Access-Control-Allow-Origin": (env && env.ALLOWED_ORIGIN) || "*",
    "Access-Control-Allow-Methods": "GET, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
  };
}

function jsonResponse(body, status, env, extra = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...corsHeaders(env), ...extra },
  });
}

class UpstreamError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function cgGet(env, path) {
  const resp = await fetch(CG_BASE + path, {
    headers: {
      "accept": "application/json",
      "x-cg-pro-api-key": env.COINGECKO_API_KEY || "",
      "User-Agent": "solana-token-survival-index/0.2 (worker)",
    },
  });
  if (resp.status === 429) {
    throw new UpstreamError(429, "CoinGecko rate limit reached — try again in a minute.");
  }
  if (!resp.ok) {
    throw new UpstreamError(resp.status, `CoinGecko upstream HTTP ${resp.status} for ${path}`);
  }
  return resp.json();
}

async function cgGetOptional(env, path) {
  try { return await cgGet(env, path); }
  catch (e) { if (e.status === 429) throw e; return null; }
}

async function lookupToken(env, mint) {
  let tokenPayload;
  try {
    tokenPayload = await cgGet(env, `/tokens/${mint}?include=top_pools`);
  } catch (e) {
    if (e.status === 404) throw new UpstreamError(404, `Unknown mint: ${mint}`);
    throw e;
  }
  const token = tokenPayload.data || {};
  let tattrs = token.attributes || {};

  const infoPayload = await cgGetOptional(env, `/tokens/${mint}/info`);
  const infoAttrs = (infoPayload && infoPayload.data && infoPayload.data.attributes) || {};

  let poolsData = [];
  const poolsPayload = await cgGetOptional(env, `/tokens/${mint}/pools?page=1`);
  if (poolsPayload) {
    poolsData = poolsPayload.data || [];
    let page = 2;
    while (poolsData.length >= 20 * (page - 1) && page <= 4) {
      const morePayload = await cgGetOptional(env, `/tokens/${mint}/pools?page=${page}`);
      const more = (morePayload && morePayload.data) || [];
      if (!more.length) break;
      poolsData = poolsData.concat(more);
      page += 1;
    }
  }

  // Token-level aggregates lag for brand-new tokens (null); derive from pools.
  const derived = {};
  if ((tattrs.total_reserve_in_usd === null || tattrs.total_reserve_in_usd === undefined) && poolsData.length) {
    let totalReserve = 0, totalVol = 0;
    for (const p of poolsData) {
      const a = p.attributes || {};
      totalReserve += f(a.reserve_in_usd) || 0;
      totalVol += f((a.volume_usd || {}).h24) || 0;
    }
    tattrs = { ...tattrs, total_reserve_in_usd: totalReserve, volume_usd: { h24: totalVol } };
    derived.reserve_volume_from_pools = true;
    derived.pools_counted = poolsData.length;
  }

  let candles = [];
  const ohlcvPayload = await cgGetOptional(env, `/tokens/${mint}/ohlcv/day?aggregate=1&limit=1000`);
  candles = (ohlcvPayload && ohlcvPayload.data && ohlcvPayload.data.attributes &&
    ohlcvPayload.data.attributes.ohlcv_list) || [];
  if (!candles.length && poolsData.length) {
    // Pre-graduation pump.fun pools: token OHLCV can be empty; use main pool.
    let main = poolsData[0];
    for (const p of poolsData) {
      if ((f((p.attributes || {}).reserve_in_usd) || 0) > (f((main.attributes || {}).reserve_in_usd) || 0)) main = p;
    }
    const mainAddr = (main.attributes || {}).address;
    if (mainAddr) {
      const poolOhlcv = await cgGetOptional(env, `/pools/${mainAddr}/ohlcv/day?aggregate=1&limit=1000`);
      candles = (poolOhlcv && poolOhlcv.data && poolOhlcv.data.attributes &&
        poolOhlcv.data.attributes.ohlcv_list) || [];
      if (candles.length) derived.ohlcv_from_pool = true;
    }
  }

  const [first, firstTs] = firstPool(poolsData);
  const firstAttrs = (first && first.attributes) || {};
  const firstDex = first ? relId(first, "dex") : null;
  const now = Date.now() / 1000;
  const ageDays = firstTs !== null ? (now - firstTs) / 86400 : null;

  // Trader breadth: max unique traders across pools (summing double-counts).
  let uniqueTraders = null;
  for (const p of poolsData) {
    const txns = (p.attributes || {}).transactions || {};
    const ut = (txns.h24 || {}).unique_traders;
    if (ut !== null && ut !== undefined) {
      uniqueTraders = uniqueTraders === null ? ut : Math.max(uniqueTraders, ut);
    }
  }

  const launchpadDetails = tattrs.launchpad_details || infoAttrs.launchpad_details || null;
  const score = healthScore(tattrs, infoAttrs, candles, ageDays, uniqueTraders);
  score.confidence = score.available_max < 50 ? "low" : "ok";

  return {
    mint,
    name: tattrs.name !== undefined ? tattrs.name : null,
    symbol: tattrs.symbol !== undefined ? tattrs.symbol : null,
    price_usd: tattrs.price_usd !== undefined ? tattrs.price_usd : null,
    fdv_usd: tattrs.fdv_usd !== undefined ? tattrs.fdv_usd : null,
    total_reserve_usd: tattrs.total_reserve_in_usd !== undefined ? tattrs.total_reserve_in_usd : null,
    volume_h24_usd: (tattrs.volume_usd || {}).h24 !== undefined ? (tattrs.volume_usd || {}).h24 : null,
    launchpad: attributeLaunchpad(firstDex, mint, launchpadDetails),
    first_pool_dex: firstDex,
    first_pool_created_at: firstAttrs.pool_created_at !== undefined ? firstAttrs.pool_created_at : null,
    age_days: ageDays !== null ? Math.round(ageDays * 100) / 100 : null,
    launchpad_details: launchpadDetails,
    holders: (infoAttrs.holders || {}).count !== undefined ? (infoAttrs.holders || {}).count : null,
    gt_score: infoAttrs.gt_score !== undefined ? infoAttrs.gt_score : null,
    health: score,
    derived,
    source: "coingecko",
    fetched_at: new Date().toISOString(),
  };
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders(env) });
    }
    if (request.method !== "GET") {
      return jsonResponse({ error: "Method not allowed" }, 405, env);
    }
    if (url.pathname === "/" || url.pathname === "/health") {
      return jsonResponse({
        ok: true,
        service: "solana-token-survival-index lookup proxy",
        usage: "GET /lookup?mint=<solana mint address>",
        data: "CoinGecko API (onchain, network solana)",
      }, 200, env);
    }
    if (url.pathname !== "/lookup") {
      return jsonResponse({ error: "Not found. Use /lookup?mint=<address>" }, 404, env);
    }
    const mint = (url.searchParams.get("mint") || "").trim();
    if (!MINT_RE.test(mint)) {
      return jsonResponse({ error: "Invalid mint address (expected base58, 32–44 chars)." }, 400, env);
    }
    if (!env.COINGECKO_API_KEY) {
      return jsonResponse({ error: "Server misconfigured: COINGECKO_API_KEY secret is not set." }, 500, env);
    }

    const cache = typeof caches !== "undefined" ? caches.default : null;
    const cacheKey = new Request(`https://lookup-cache.invalid/lookup?mint=${mint}`);
    if (cache) {
      const hit = await cache.match(cacheKey);
      if (hit) return hit;
    }

    try {
      const result = await lookupToken(env, mint);
      const resp = jsonResponse(result, 200, env, { "Cache-Control": `public, max-age=${CACHE_TTL}` });
      if (cache) ctx.waitUntil(cache.put(cacheKey, resp.clone()));
      return resp;
    } catch (e) {
      if (e instanceof UpstreamError) {
        return jsonResponse({ error: e.message }, e.status, env);
      }
      return jsonResponse({ error: "Lookup failed: " + (e.message || String(e)) }, 502, env);
    }
  },
};
