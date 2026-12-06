"""Backfill cohorts: for each of the past 8 Mondays, enumerate pools created
that day (megafilter age window), dedupe to tokens by first pool, stratify by
origin DEX, sample <=600 tokens/cohort, compute day-7/day-30 activity
survival from daily OHLCV. Writes data/cohorts.json.

Megafilter is Analyst+ on CoinGecko; GeckoTerminal exposes the same route
publicly (prototyping). If megafilter is unavailable, the script marks the
cohorts as blocked_on_key and exits cleanly — the CoinGecko path is ready.

Usage:
  python3 backfill_cohorts.py                 # full 8 cohorts (needs key for CG)
  python3 backfill_cohorts.py --probe         # 1 cohort, sample 20 (pipeline proof)
"""
import json
import os
import random
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from adapter import OnchainClient, index_included, pool_record, rel_id, ApiError
from common import (attribute_launchpad, activity_survival, first_pool,
                    parse_ts, summarize_rows, survival_stat)
import registry as reg

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "data", "cohorts.json")
random.seed(20261206)  # reproducible sampling


def past_mondays(n=8, now=None):
    now = now or datetime.now(timezone.utc)
    monday = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return [monday - timedelta(weeks=i) for i in range(0, n)]


_local = threading.local()


def thread_client():
    """One client per worker thread (pacing state is per-client)."""
    if not hasattr(_local, "client"):
        c = OnchainClient()
        c.min_interval = 0.25  # 5 workers x ~1.05 calls/s stays under 500/min
        _local.client = c
    return _local.client


def enumerate_day(client, day_start, pages_per_window=50, windows=4):
    """Pools created on [day_start, day_start+24h) via megafilter age windows.

    Megafilter sorts newest-first and a full Solana day is ~15-25k pools
    (750+ pages), so a single window's first pages would bias toward the
    day's last hours. Split the day into `windows` equal age sub-windows and
    page each, spreading coverage across the whole day. include_inactive_source
    is set to reduce dead-pool omission bias (accepted by the API, verified
    2026-12-06)."""
    now = datetime.now(timezone.utc)
    age_max_h = int((now - day_start).total_seconds() // 3600)
    span = 24 // windows
    jobs = []
    for w in range(windows):
        hi = age_max_h - w * span
        lo = max(0, hi - span)
        for page in range(1, pages_per_window + 1):
            jobs.append((lo, hi, page))

    def fetch(job):
        lo, hi, page = job
        payload = thread_client().megafilter(
            pool_created_hour_min=lo, pool_created_hour_max=hi,
            page=page, include_inactive_source="true")
        included = index_included(payload)
        return [pool_record(p, included, now.isoformat())
                for p in (payload.get("data") or [])]

    pools, seen_pools = [], set()
    with ThreadPoolExecutor(max_workers=5) as ex:
        for recs in ex.map(fetch, jobs):
            for rec in recs:
                if rec["pool"] and rec["pool"] not in seen_pools:
                    seen_pools.add(rec["pool"])
                    pools.append(rec)
    return pools


def dedupe_tokens(pools):
    """One record per base token: its earliest pool in the window."""
    by_token = {}
    for rec in pools:
        tok = rec.get("base_token")
        if not tok:
            continue
        cur = by_token.get(tok)
        if cur is None or (rec.get("pool_created_at") or "") < (cur.get("pool_created_at") or ""):
            by_token[tok] = rec
    return list(by_token.values())


def stratified_sample(tokens, cap):
    """Sample proportionally by origin DEX, cap total at `cap`."""
    if len(tokens) <= cap:
        return tokens
    by_dex = {}
    for t in tokens:
        by_dex.setdefault(t.get("dex"), []).append(t)
    sample = []
    for dex, group in by_dex.items():
        k = max(1, round(cap * len(group) / len(tokens)))
        sample.extend(random.sample(group, min(k, len(group))))
    random.shuffle(sample)
    return sample[:cap]


def build_cohort(client, monday, sample_cap):
    pools = enumerate_day(client, monday)
    tokens = dedupe_tokens(pools)
    sample = stratified_sample(tokens, sample_cap)
    print(f"cohort {monday.date()}: pools={len(pools)} tokens={len(tokens)} sampled={len(sample)}")
    def check(rec):
        mint = rec["base_token"]
        client = thread_client()
        # Resolve the TRUE first pool: the enumerated pool may be a migration
        # pool (e.g. PumpSwap after graduation), which would mislabel the
        # launchpad and measure survival from migration instead of launch.
        first_dex, created_at = rec.get("dex"), rec.get("pool_created_at")
        first_pool_addr = rec.get("pool")
        try:
            pools = client.token_pools(mint, page=1).get("data") or []
            if len(pools) >= 20:
                pools += client.token_pools(mint, page=2).get("data") or []
            best, best_ts = first_pool(pools)
            if best is not None:
                first_dex = rel_id(best, "dex")
                first_pool_addr = (best.get("attributes") or {}).get("address")
                created_at = (best.get("attributes") or {}).get("pool_created_at")
        except ApiError:
            pass
        created_ts = parse_ts(created_at)
        try:
            ohlcv = client.token_ohlcv_day(mint, limit=1000)
            candles = ((ohlcv.get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
        except ApiError as e:
            # 404 = token has no OHLCV (never traded / delisted) -> not alive
            candles = []
        return {
            "mint": mint,
            "symbol": rec.get("base_symbol"),
            "first_pool": first_pool_addr,
            "first_dex": first_dex,
            "launchpad": attribute_launchpad(first_dex, mint),
            "created_at": created_at,
            "alive_day7": activity_survival(candles, created_ts, 7),
            "alive_day30": activity_survival(candles, created_ts, 30),
        }

    with ThreadPoolExecutor(max_workers=5) as ex:
        rows = list(ex.map(check, sample))
    return {
        "cohort_start": monday.date().isoformat(),
        "pools_enumerated": len(pools),
        "tokens_enumerated": len(tokens),
        "tokens": rows,
    }


def summarize(cohorts):
    """Aggregate survival by launchpad across cohorts + overall."""
    return summarize_rows([r for c in cohorts for r in c["tokens"]])


def write_registry(cohorts):
    """Persist backfill tokens to the registry, preserving snapshot rows
    and any liquidity values a previous refresh already measured."""
    rows = {m: r for m, r in reg.load_registry().items() if r.get("source") != "backfill"}
    existing = reg.load_registry()
    for c in cohorts:
        for t in c["tokens"]:
            prev = existing.get(t["mint"]) or {}
            rows[t["mint"]] = reg._row(
                mint=t["mint"], symbol=t.get("symbol"),
                cohort_start=c["cohort_start"], first_pool=t.get("first_pool"),
                first_dex=t.get("first_dex"), launchpad=t.get("launchpad"),
                created_at=t.get("created_at"), alive_day7=t.get("alive_day7"),
                alive_day30=t.get("alive_day30"), source="backfill",
                first_pool_resolved=True,
                liquid_today=prev.get("liquid_today"),
                total_reserve_usd=prev.get("total_reserve_usd"),
                volume_h24_usd=prev.get("volume_h24_usd"))
    reg.save_registry(rows)
    print(f"registry: {len(rows)} tokens after backfill write")
    return rows


def main():
    probe = "--probe" in sys.argv
    client = OnchainClient()
    mondays = past_mondays(1 if probe else 8)
    cap = 20 if probe else 600
    cohorts = []
    status = "ok"
    for monday in mondays:
        try:
            cohorts.append(build_cohort(client, monday, cap))
        except ApiError as e:
            print(f"megafilter unavailable ({e}); cohort enumeration blocked until CoinGecko key lands")
            status = "blocked_on_key" if client.mode == "coingecko" else "megafilter_unavailable_gt"
            break
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": client.mode,
        "status": status,
        "probe": probe,
        "cohorts": [{k: v for k, v in c.items() if k != "tokens"} | {"sampled": len(c["tokens"])}
                    for c in cohorts],
        "tokens": [r for c in cohorts for r in c["tokens"]],
        "summary": summarize(cohorts) if cohorts else None,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1)
    if cohorts and not probe:
        write_registry(cohorts)
    print(f"wrote {OUT} status={status} calls={client.calls}")
    if out["summary"]:
        print(json.dumps(out["summary"]["overall"], indent=1))


if __name__ == "__main__":
    main()
