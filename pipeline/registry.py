"""Persistent token registry: data/token_registry.jsonl.

One row per tracked token (backfill sample + snapshot-forward captures).
cohorts.json only ships summary statistics plus 50 example rows, so the
registry is the durable universe that refresh_cohorts.py measures the
liquidity cross-check and survival summaries against. It is committed by
the same Actions workflow that commits the rest of data/.

Row schema:
  mint, symbol, cohort_start (YYYY-MM-DD), first_pool, first_dex,
  launchpad, created_at (ISO), alive_day7, alive_day30 (True/False/None),
  source ("backfill" | "snapshot"), first_pool_resolved (bool),
  liquid_today, total_reserve_usd, volume_h24_usd (last refresh values)
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import attribute_launchpad

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRY = os.path.join(REPO, "data", "token_registry.jsonl")
SNAPSHOT_JSONL = os.path.join(REPO, "data", "snapshots", "pools.jsonl")

ROW_FIELDS = (
    "mint", "symbol", "cohort_start", "first_pool", "first_dex", "launchpad",
    "created_at", "alive_day7", "alive_day30", "source",
    "first_pool_resolved", "liquid_today", "total_reserve_usd",
    "volume_h24_usd",
)


def _row(**kw):
    row = {f: None for f in ROW_FIELDS}
    row.update(kw)
    return row


def load_registry(path=REGISTRY):
    """Return {mint: row}; {} when the registry file does not exist yet."""
    rows = {}
    if not os.path.exists(path):
        return rows
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if rec.get("mint"):
                rows[rec["mint"]] = _row(**{k: rec.get(k) for k in ROW_FIELDS})
    return rows


def save_registry(rows, path=REGISTRY):
    """Write rows sorted by (created_at, mint) for stable diffs."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ordered = sorted(rows.values(), key=lambda r: (r.get("created_at") or "", r["mint"]))
    with open(path, "w") as f:
        for r in ordered:
            f.write(json.dumps({k: r.get(k) for k in ROW_FIELDS}) + "\n")
    return len(ordered)


def row_from_snapshot_rec(rec):
    """Registry row for a token first seen by snapshot-forward polling.
    cohort_start is the pool creation date; first-pool resolution (the
    seen pool may be a migration pool) happens in refresh_cohorts.py
    before alive flags are computed."""
    created = rec.get("pool_created_at") or rec.get("snapshot_ts")
    return _row(
        mint=rec.get("base_token"),
        symbol=rec.get("base_symbol"),
        cohort_start=(created or "")[:10] or None,
        first_pool=rec.get("pool"),
        first_dex=rec.get("dex"),
        launchpad=attribute_launchpad(rec.get("dex"), rec.get("base_token")),
        created_at=created,
        source="snapshot",
        first_pool_resolved=False,
    )


def fold_snapshot_pools(rows, path=SNAPSHOT_JSONL):
    """Add tokens from data/snapshots/pools.jsonl that are not yet in the
    registry (earliest pool per token wins). Returns count added."""
    if not os.path.exists(path):
        return 0
    earliest = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            tok = rec.get("base_token")
            if not tok or tok in rows:
                continue
            cur = earliest.get(tok)
            if cur is None or (rec.get("pool_created_at") or "") < (cur.get("pool_created_at") or ""):
                earliest[tok] = rec
    for tok, rec in earliest.items():
        rows[tok] = row_from_snapshot_rec(rec)
    return len(earliest)


def _monday_of(iso):
    """Monday (UTC, YYYY-MM-DD) of the week containing an ISO timestamp."""
    from datetime import datetime, timedelta, timezone
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None
    return (dt - timedelta(days=dt.weekday())).date().isoformat()


def build_from_cohorts(data):
    """Rebuild registry rows from a full (pre-slim) cohorts.json payload.

    The Phase-1 file flattened backfill tokens (deduplicated by mint
    across cohorts, so per-cohort slicing is unreliable) and appended
    snapshot-folded rows marked source="snapshot". Backfill rows get
    cohort_start = Monday of their true first-pool creation week;
    snapshot rows keep their creation date. Raises ValueError when the
    payload cannot be a full dataset (e.g. the slimmed 50-row file), so
    callers never silently rebuild a partial registry from it."""
    tokens = data.get("tokens") or []
    cohorts = data.get("cohorts") or []
    sampled_total = sum(c.get("sampled") or 0 for c in cohorts)
    backfill = [t for t in tokens if t.get("source") != "snapshot"]
    if not backfill or len(backfill) < 0.9 * sampled_total:
        raise ValueError(
            f"cohorts payload is not a full dataset: {len(backfill)} backfill "
            f"tokens vs {sampled_total} sampled across {len(cohorts)} cohorts")
    rows = {}
    for t in tokens:
        is_snapshot = t.get("source") == "snapshot"
        rows[t["mint"]] = _row(
            mint=t["mint"],
            symbol=t.get("symbol"),
            cohort_start=(t.get("created_at") or "")[:10] if is_snapshot
                         else _monday_of(t.get("created_at")),
            first_pool=t.get("first_pool"),
            first_dex=t.get("first_dex"),
            launchpad=t.get("launchpad") or attribute_launchpad(t.get("first_dex"), t["mint"]),
            created_at=t.get("created_at"),
            alive_day7=t.get("alive_day7"),
            alive_day30=t.get("alive_day30"),
            source="snapshot" if is_snapshot else "backfill",
            first_pool_resolved=not is_snapshot,
            liquid_today=t.get("liquid_today"),
            total_reserve_usd=t.get("total_reserve_usd"),
            volume_h24_usd=t.get("volume_h24_usd"),
        )
    return rows
