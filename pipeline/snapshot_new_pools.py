"""Snapshot-forward cohort capture: poll Solana new_pools, append new pools
to data/snapshots/pools.jsonl (deduped by pool address). Run every 6h so no
pool ages out of the API's 48h new_pools window unseen. Also records reserve
at first sight, seeding our own liquidity time series."""
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from adapter import OnchainClient, index_included, pool_record, ApiError
import registry as reg

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAP_DIR = os.path.join(REPO, "data", "snapshots")
JSONL = os.path.join(SNAP_DIR, "pools.jsonl")
SEEN = os.path.join(SNAP_DIR, "seen_pools.json")


def load_seen():
    if os.path.exists(SEEN):
        with open(SEEN) as f:
            return set(json.load(f))
    return set()


def main(pages=6):
    os.makedirs(SNAP_DIR, exist_ok=True)
    client = OnchainClient()
    snapshot_ts = datetime.now(timezone.utc).isoformat()
    seen = load_seen()
    new_records = []
    for page in range(1, pages + 1):
        try:
            payload = client.new_pools(page=page)
        except ApiError as e:
            print(f"page {page}: {e}")
            break
        included = index_included(payload)
        data = payload.get("data") or []
        if not data:
            break
        fresh = 0
        for pool in data:
            rec = pool_record(pool, included, snapshot_ts)
            if not rec["pool"] or rec["pool"] in seen:
                continue
            seen.add(rec["pool"])
            new_records.append(rec)
            fresh += 1
        print(f"page {page}: {len(data)} pools, {fresh} new")
        if fresh == 0 and page > 1:
            break
    if new_records:
        with open(JSONL, "a") as f:
            for rec in new_records:
                f.write(json.dumps(rec) + "\n")
    with open(SEEN, "w") as f:
        json.dump(sorted(seen), f)
    # Register newly seen tokens so refresh measures them as they mature.
    rows = reg.load_registry()
    added = reg.fold_snapshot_pools(rows)
    if added:
        reg.save_registry(rows)
    print(f"registry: {len(rows)} tokens (+{added} new snapshot tokens)")
    by_dex = {}
    for rec in new_records:
        by_dex[rec["dex"]] = by_dex.get(rec["dex"], 0) + 1
    print(f"mode={client.mode} calls={client.calls} new_pools_captured={len(new_records)} "
          f"total_seen={len(seen)} by_dex={by_dex}")
    return new_records


if __name__ == "__main__":
    pages = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    main(pages)
