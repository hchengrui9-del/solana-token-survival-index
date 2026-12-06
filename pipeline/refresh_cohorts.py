"""Refresh the token registry and republish data/cohorts.json.

Universe: data/token_registry.jsonl (backfill sample + snapshot-forward
tokens). cohorts.json ships only summaries + 50 example rows, so every
statistic here is computed over the full registry — never over the
trimmed example rows (that was the Phase-3 bug: the liquidity cross-check
collapsed to a 287-token subset after cohorts.json was slimmed).

Per run:
  1. Load registry (bootstrap from a full cohorts.json if the registry
     file is missing; a slimmed cohorts.json cannot bootstrap it).
  2. Fold in snapshot-forward tokens from data/snapshots/pools.jsonl.
  3. Batch-refresh current liquidity for ALL registry tokens
     (tokens/multi, 50/call on CoinGecko).
  4. Compute alive_day7/alive_day30 for matured rows still missing flags
     (oldest first), resolving true first pools for snapshot rows first.
     Capped at ALIVE_CALL_CAP API calls per run.
  5. Recompute summary + liquidity cross-checks (full registry and the
     day-7-observable subset the zombie gap compares against), write
     cohorts.json (50 example rows) and the registry back.
"""
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from adapter import OnchainClient, ApiError, rel_id
from common import (activity_survival, attribute_launchpad, first_pool,
                    liquidity_survival, parse_ts, summarize_rows, survival_stat)
import registry as reg

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COHORTS = os.path.join(REPO, "data", "cohorts.json")
ALIVE_CALL_CAP = 800
EXAMPLE_ROWS = 50


def load_cohorts():
    if os.path.exists(COHORTS):
        with open(COHORTS) as f:
            return json.load(f)
    return {"tokens": [], "cohorts": [], "summary": None, "status": "empty"}


def load_universe(data):
    """Registry rows, bootstrapped from a full cohorts.json when needed."""
    rows = reg.load_registry()
    if rows:
        return rows, "registry"
    try:
        rows = reg.build_from_cohorts(data)
        print(f"bootstrapped registry from full cohorts.json: {len(rows)} tokens")
        return rows, "bootstrapped_from_cohorts"
    except ValueError as e:
        print(f"WARNING: no registry and cannot bootstrap ({e}); "
              "falling back to cohorts.json tokens — cross-check universe is degraded")
        rows = {}
        for t in data.get("tokens", []):
            rows[t["mint"]] = reg._row(
                mint=t["mint"], symbol=t.get("symbol"),
                first_pool=t.get("first_pool"), first_dex=t.get("first_dex"),
                launchpad=t.get("launchpad"), created_at=t.get("created_at"),
                alive_day7=t.get("alive_day7"), alive_day30=t.get("alive_day30"),
                source=t.get("source") or "backfill", first_pool_resolved=True)
        return rows, "degraded_cohorts_tokens"


def refresh_liquidity(client, rows, now_ts):
    """tokens/multi over every registry mint; resets liquidity fields first
    so tokens missing from the response count as pending, not stale."""
    for r in rows.values():
        r["liquid_today"] = None
        r["total_reserve_usd"] = None
        r["volume_h24_usd"] = None
    mints = list(rows)
    batch = 50 if client.mode == "coingecko" else 30
    refreshed = 0
    for i in range(0, len(mints), batch):
        chunk = mints[i:i + batch]
        try:
            payload = client.tokens_multi(chunk)
        except ApiError as e:
            print(f"tokens/multi failed at {i}: {e}")
            break
        for tok in payload.get("data") or []:
            attrs = tok.get("attributes") or {}
            mint = attrs.get("address")
            if mint in rows:
                rows[mint]["liquid_today"] = liquidity_survival(attrs, now_ts)
                rows[mint]["total_reserve_usd"] = attrs.get("total_reserve_in_usd")
                rows[mint]["volume_h24_usd"] = (attrs.get("volume_usd") or {}).get("h24")
                refreshed += 1
    return refreshed


def resolve_first_pool(client, row):
    """True first pool for a snapshot row (the first-seen pool may be a
    migration pool). Returns API calls used."""
    calls = 0
    try:
        pools = client.token_pools(row["mint"], page=1).get("data") or []
        calls += 1
        if len(pools) >= 20:
            pools += client.token_pools(row["mint"], page=2).get("data") or []
            calls += 1
        best, _ = first_pool(pools)
        if best is not None:
            attrs = best.get("attributes") or {}
            row["first_dex"] = rel_id(best, "dex")
            row["first_pool"] = attrs.get("address")
            row["created_at"] = attrs.get("pool_created_at") or row["created_at"]
            row["cohort_start"] = (row["created_at"] or "")[:10] or row["cohort_start"]
            row["launchpad"] = attribute_launchpad(row["first_dex"], row["mint"])
    except ApiError:
        pass
    row["first_pool_resolved"] = True
    return calls


def compute_alive_flags(client, rows, now_ts):
    """Fill alive_day7/alive_day30 for matured rows missing them, oldest
    first, within ALIVE_CALL_CAP API calls. Returns (computed, calls)."""
    candidates = []
    for r in rows.values():
        created_ts = parse_ts(r.get("created_at"))
        if created_ts is None:
            continue
        need7 = r.get("alive_day7") is None and now_ts >= created_ts + 7 * 86400
        need30 = r.get("alive_day30") is None and now_ts >= created_ts + 30 * 86400
        if need7 or need30:
            candidates.append((created_ts, r, need7, need30))
    candidates.sort(key=lambda x: x[0])
    computed = calls = errors = 0
    for created_ts, row, need7, need30 in candidates:
        # worst case per row: 2 pool pages + 1 OHLCV
        if calls + 3 > ALIVE_CALL_CAP:
            break
        if row.get("source") == "snapshot" and not row.get("first_pool_resolved"):
            calls += resolve_first_pool(client, row)
            created_ts = parse_ts(row.get("created_at")) or created_ts
            need7 = row.get("alive_day7") is None and now_ts >= created_ts + 7 * 86400
            need30 = row.get("alive_day30") is None and now_ts >= created_ts + 30 * 86400
            if not (need7 or need30):
                continue
        try:
            ohlcv = client.token_ohlcv_day(row["mint"], limit=1000)
            candles = ((ohlcv.get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
        except ApiError:
            candles = []  # 404 = never traded / delisted -> not alive (backfill semantics)
            errors += 1
        calls += 1
        if need7:
            row["alive_day7"] = activity_survival(candles, created_ts, 7, now_ts)
        if need30:
            row["alive_day30"] = activity_survival(candles, created_ts, 30, now_ts)
        computed += 1
    remaining = len(candidates) - computed
    print(f"alive flags: computed={computed} calls={calls} ohlcv_errors={errors} "
          f"deferred={remaining} (cap {ALIVE_CALL_CAP})")
    return computed, calls


def example_rows(rows):
    ordered = sorted(rows.values(),
                       key=lambda r: (r.get("created_at") or "", r["mint"]),
                       reverse=True)
    fields = ("mint", "symbol", "first_pool", "first_dex", "launchpad",
              "created_at", "alive_day7", "alive_day30", "liquid_today",
              "total_reserve_usd", "volume_h24_usd")
    return [{k: r.get(k) for k in fields} for r in ordered[:EXAMPLE_ROWS]]


def main():
    client = OnchainClient()
    data = load_cohorts()
    old_crosscheck = data.get("liquidity_crosscheck")
    rows, universe_source = load_universe(data)
    added = reg.fold_snapshot_pools(rows)
    now_ts = datetime.now(timezone.utc).timestamp()

    refreshed = refresh_liquidity(client, rows, now_ts)
    computed, alive_calls = compute_alive_flags(client, rows, now_ts)

    all_rows = list(rows.values())
    day7_rows = [r for r in all_rows if r.get("alive_day7") is not None]
    liquid = survival_stat([r.get("liquid_today") for r in all_rows])
    liquid_day7 = survival_stat([r.get("liquid_today") for r in day7_rows])

    data["summary"] = summarize_rows(all_rows)
    data["liquidity_crosscheck"] = liquid
    data["liquidity_crosscheck_day7_universe"] = liquid_day7
    data["tokens"] = example_rows(rows)
    data["tokens_note"] = (
        f"Example rows only ({EXAMPLE_ROWS} most recent). Full tracked universe "
        f"({len(all_rows)} tokens) lives in data/token_registry.jsonl; summary "
        "statistics are computed over the full registry.")
    data["registry"] = {
        "size": len(all_rows),
        "backfill": sum(1 for r in all_rows if r.get("source") == "backfill"),
        "snapshot": sum(1 for r in all_rows if r.get("source") == "snapshot"),
        "universe_source": universe_source,
        "snapshot_tokens_added_this_run": added,
        "alive_computed_this_run": computed,
        "alive_calls_this_run": alive_calls,
    }
    data["refreshed_at"] = datetime.now(timezone.utc).isoformat()
    data["refresh_source"] = client.mode
    if data.get("status") in (None, "empty") and all_rows:
        data["status"] = "ok"
    with open(COHORTS, "w") as f:
        json.dump(data, f, indent=1)
    reg.save_registry(rows)

    print(f"mode={client.mode} calls={client.calls} registry={len(all_rows)} "
          f"(+{added} snapshot) refreshed={refreshed}")
    print(f"liquidity cross-check (full registry): {json.dumps(liquid)}")
    print(f"liquidity cross-check (day7 universe): {json.dumps(liquid_day7)}")
    if old_crosscheck:
        print(f"previous cross-check in cohorts.json: {json.dumps(old_crosscheck)}")
    overall = data["summary"]["overall"]
    print(f"day7={json.dumps(overall['day7'])} day30={json.dumps(overall['day30'])}")
    if liquid_day7.get("rate") is not None and overall["day7"].get("rate") is not None:
        gap = (overall["day7"]["rate"] - liquid_day7["rate"]) * 100
        print(f"zombie gap (day7 trading - liquid today, same universe): {gap:.1f} pts")


if __name__ == "__main__":
    main()
