"""Shared domain logic: launchpad attribution, survival metrics, health score.

Formulas follow docs/methodology.md exactly. Pure functions, no network.
"""
import math
from datetime import datetime, timezone

# --- thresholds (see methodology) -------------------------------------------
ACTIVITY_VOLUME_USD = 100.0     # day-N volume bar for "still trading"
LIQUIDITY_RESERVE_USD = 1000.0  # current-reserve bar for "still liquid"

# --- launchpad attribution ---------------------------------------------------
# First-pool DEX ID -> launchpad group label. Verified live 2026-12-06 via
# /onchain/networks/solana/dexes: raydium-launchlab and letsbonk-fun are
# separate DEX IDs, as are bags-fm and meteora-dbc — no merges needed.
DEX_TO_LAUNCHPAD = {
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
}


def attribute_launchpad(first_pool_dex, mint=None, launchpad_details=None):
    """Group label for a token given its first pool's DEX id.

    PumpSwap needs disambiguation: a pump.fun graduate (mint ends in 'pump'
    or launchpad_details.completed) vs a direct PumpSwap launch.
    """
    dex = (first_pool_dex or "").lower()
    if dex == "pumpswap":
        graduated = bool(mint and mint.endswith("pump")) or bool(
            (launchpad_details or {}).get("completed"))
        return "pump.fun (graduated)" if graduated else "PumpSwap direct"
    return DEX_TO_LAUNCHPAD.get(dex, "Other")


def parse_ts(iso):
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def first_pool(pools_payload_data):
    """Earliest pool by pool_created_at from a /tokens/{addr}/pools data list."""
    best, best_ts = None, None
    for pool in pools_payload_data or []:
        ts = parse_ts((pool.get("attributes") or {}).get("pool_created_at"))
        if ts is not None and (best_ts is None or ts < best_ts):
            best, best_ts = pool, ts
    return best, best_ts


# --- statistics ---------------------------------------------------------------
def wilson_ci(k, n, z=1.96):
    """Wilson score interval for a binomial proportion. Returns (lo, hi)."""
    if n == 0:
        return (None, None)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def survival_stat(flags):
    """flags: list of True/False/None (None = not yet observable)."""
    obs = [f for f in flags if f is not None]
    n = len(obs)
    k = sum(1 for f in obs if f)
    lo, hi = wilson_ci(k, n)
    return {
        "n": n,
        "alive": k,
        "rate": round(k / n, 4) if n else None,
        "ci95": [round(lo, 4) if lo is not None else None,
                 round(hi, 4) if hi is not None else None],
        "pending": len(flags) - n,
    }


# --- survival metrics ----------------------------------------------------------
def activity_survival(candles, created_ts, day_n, now_ts=None):
    """Alive at day N if daily volume >= $100 on day N (max over N-1..N+1)
    with a non-zero close. candles: [[ts, o, h, l, c, v], ...] (ts seconds).
    Returns True/False, or None if day N has not elapsed yet."""
    if created_ts is None:
        return None
    now_ts = now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    if now_ts < created_ts + day_n * 86400:
        return None
    for c in candles or []:
        if not c or len(c) < 6:
            continue
        day_idx = int((c[0] - created_ts) // 86400)
        if day_idx in (day_n - 1, day_n, day_n + 1):
            if (c[5] or 0) >= ACTIVITY_VOLUME_USD and (c[4] or 0) > 0:
                return True
    return False


def summarize_rows(rows):
    """Aggregate day-7/day-30 survival over registry rows: overall + by
    launchpad, plus the merged pump.fun (all launches) group. Single source
    of truth for backfill and refresh summaries."""
    def agg(rs):
        return {
            "day7": survival_stat([r.get("alive_day7") for r in rs]),
            "day30": survival_stat([r.get("alive_day30") for r in rs]),
        }
    by_lp = {}
    for r in rows:
        by_lp.setdefault(r.get("launchpad"), []).append(r)
    by_lp_out = {lp: agg(rs) for lp, rs in sorted(by_lp.items(), key=lambda kv: str(kv[0]))}
    pump_all = [r for r in rows if r.get("launchpad") in ("pump.fun", "pump.fun (graduated)")]
    if pump_all:
        by_lp_out["pump.fun (all launches)"] = agg(pump_all)
    return {"overall": agg(rows), "by_launchpad": by_lp_out}


def liquidity_survival(token_attrs, now_ts=None):
    """Current-state cross-check: reserve >= $1k AND h24 volume > 0 AND
    traded within 24h (last_trade_timestamp when available)."""
    if not token_attrs:
        return None
    reserve = token_attrs.get("total_reserve_in_usd")
    vol24 = (token_attrs.get("volume_usd") or {}).get("h24")
    try:
        reserve = float(reserve) if reserve is not None else None
        vol24 = float(vol24) if vol24 is not None else None
    except (TypeError, ValueError):
        return None
    if reserve is None or vol24 is None:
        return None
    recent = True
    last_trade = parse_ts(token_attrs.get("last_trade_timestamp"))
    if last_trade is not None:
        now_ts = now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
        recent = (now_ts - last_trade) <= 86400
    return reserve >= LIQUIDITY_RESERVE_USD and vol24 > 0 and recent


# --- health score ---------------------------------------------------------------
def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def _f(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def health_score(token_attrs, info_attrs, candles, age_days, unique_traders_h24=None):
    """0-100 explainable score. Returns dict with total, band, components
    (each: points, max, raw inputs, note). Missing inputs -> component n/a
    and remaining weights renormalized to 100 (never silently zero-filled)."""
    token_attrs = token_attrs or {}
    info_attrs = info_attrs or {}
    comps = {}

    # Liquidity (25): log-scale reserve, $100 -> 0, $100k -> 25
    reserve = _f(token_attrs.get("total_reserve_in_usd"))
    if reserve is not None and reserve > 0:
        pts = 25 * _clamp(math.log10(reserve / 100) / math.log10(100000 / 100))
        comps["liquidity"] = {"points": round(pts, 1), "max": 25,
                              "inputs": {"total_reserve_usd": reserve}}
    else:
        comps["liquidity"] = {"points": None, "max": 25, "inputs": {"total_reserve_usd": reserve},
                              "note": "no reserve data"}

    # Activity (25): vol/reserve (15, wash-guarded) + trader breadth (10)
    vol24 = _f((token_attrs.get("volume_usd") or {}).get("h24"))
    if reserve and vol24 is not None:
        ratio = vol24 / reserve if reserve > 0 else 0.0
        vol_pts = 15 * _clamp(math.log10(1 + ratio) / math.log10(11))
        wash = ratio > 20
        if wash:
            vol_pts /= 2
        if unique_traders_h24:
            breadth = 10 * _clamp(math.log10(unique_traders_h24) / 3)
            pts = vol_pts + breadth
            inputs = {"volume_h24_usd": vol24, "vol_reserve_ratio": round(ratio, 2),
                      "unique_traders_h24": unique_traders_h24, "wash_guard_applied": wash}
            comps["activity"] = {"points": round(pts, 1), "max": 25, "inputs": inputs}
        else:
            # breadth unknown: score volume part on its own 15-pt scale, renormalized later
            comps["activity"] = {"points": round(vol_pts, 1), "max": 15,
                                 "inputs": {"volume_h24_usd": vol24,
                                            "vol_reserve_ratio": round(ratio, 2),
                                            "unique_traders_h24": None,
                                            "wash_guard_applied": wash},
                                 "note": "trader breadth unavailable; scored on volume part only"}
    else:
        comps["activity"] = {"points": None, "max": 25, "inputs": {"volume_h24_usd": vol24},
                             "note": "no volume/reserve data"}

    # Holders (20): count (12) + top-10 concentration (8)
    holders = info_attrs.get("holders") or {}
    hcount = holders.get("count")
    dist = holders.get("distribution_percentage") or {}
    top10 = _f(dist.get("top_10"))
    if hcount:
        count_pts = 12 * _clamp(math.log10(hcount / 10) / 3)
        if top10 is not None:
            conc_pts = 8 * _clamp((60 - top10) / 40)
            comps["holders"] = {"points": round(count_pts + conc_pts, 1), "max": 20,
                                "inputs": {"holders": hcount, "top_10_pct": top10}}
        else:
            comps["holders"] = {"points": round(count_pts, 1), "max": 12,
                                "inputs": {"holders": hcount, "top_10_pct": None},
                                "note": "concentration unavailable; scored on count only"}
    else:
        comps["holders"] = {"points": None, "max": 20, "inputs": {"holders": hcount},
                           "note": "holder data unavailable (Beta coverage)"}

    # Momentum (15): drawdown from ATH daily high
    highs = [c[2] for c in (candles or []) if c and len(c) >= 6 and c[2]]
    closes = [c[4] for c in (candles or []) if c and len(c) >= 6 and c[4]]
    if highs and closes:
        ath = max(highs)
        last = closes[-1]
        drawdown = 1 - (last / ath) if ath > 0 else 1.0
        pts = 15 * _clamp(1 - drawdown / 0.95)
        comps["momentum"] = {"points": round(pts, 1), "max": 15,
                             "inputs": {"ath": ath, "last_close": last,
                                        "drawdown_pct": round(drawdown * 100, 1)}}
    else:
        comps["momentum"] = {"points": None, "max": 15, "inputs": {},
                             "note": "no OHLCV history"}

    # Safety & age (15): mint 3 + freeze 3 + age 5 + gt_score 4 - dev penalty
    mint = info_attrs.get("mint_authority")
    freeze = info_attrs.get("freeze_authority")
    gt = _f(info_attrs.get("gt_score"))
    dev_pct = _f(info_attrs.get("developer_holding_percentage"))
    if mint is None and freeze is None and gt is None and age_days is None:
        comps["safety_age"] = {"points": None, "max": 15, "inputs": {},
                               "note": "no safety data"}
    else:
        pts = 0.0
        if mint == "no":
            pts += 3
        if freeze == "no":
            pts += 3
        if age_days is not None:
            pts += 5 if age_days >= 30 else 3 if age_days >= 7 else 1 if age_days >= 1 else 0
        if gt is not None:
            pts += gt / 100 * 4
        penalty = 3 if (dev_pct is not None and dev_pct > 20) else 0
        pts = max(0.0, pts - penalty)
        comps["safety_age"] = {"points": round(pts, 1), "max": 15,
                               "inputs": {"mint_authority": mint, "freeze_authority": freeze,
                                          "age_days": round(age_days, 2) if age_days is not None else None,
                                          "gt_score": gt, "developer_holding_pct": dev_pct,
                                          "dev_penalty": penalty}}

    # Renormalize over available components
    avail = {k: v for k, v in comps.items() if v["points"] is not None}
    max_sum = sum(v["max"] for v in avail.values())
    pts_sum = sum(v["points"] for v in avail.values())
    total = round(100 * pts_sum / max_sum, 1) if max_sum else None
    if total is None:
        band = "Unknown"
    elif total >= 80:
        band = "Robust"
    elif total >= 60:
        band = "Healthy"
    elif total >= 40:
        band = "Fragile"
    elif total >= 20:
        band = "Critical"
    else:
        band = "Dead / near-dead"
    return {
        "score": total,
        "band": band,
        "components": comps,
        "renormalized": max_sum != 100,
        "available_max": max_sum,
    }
