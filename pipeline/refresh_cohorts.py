"""Refresh tracked cohort tokens: batch tokens/multi (50/call paid, 30 demo/GT),
compute the liquidity-survival cross-check, and merge into data/cohorts.json.
Also folds snapshot-forward pools (data/snapshots/pools.jsonl) into cohorts
once they age past day 7 / day 30."""
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from adapter import OnchainClient, ApiError
from common import attribute_launchpad, liquidity_survival, survival_stat

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COHORTS = os.path.join(REPO, "data", "cohorts.json")
JSONL = os.path.join(REPO, "data", "snapshots", "pools.jsonl")


def load_cohorts():
    if os.path.exists(COHORTS):
        with open(COHORTS) as f:
            return json.load(f)
    return {"tokens": [], "cohorts": [], "summary": None, "status": "empty"}


def snapshot_tokens():
    """Tokens first seen by snapshot-forward polling, with first-seen pool."""
    out = {}
    if not os.path.exists(JSONL):
        return out
    with open(JSONL) as f:
        for line in f:
            rec = json.loads(line)
            tok = rec.get("base_token")
            if tok and tok not in out:
                out[tok] = rec
    return out


def main():
    client = OnchainClient()
    data = load_cohorts()
    tracked = {r["mint"]: r for r in data.get("tokens", [])}
    # fold in snapshot-forward tokens not yet tracked
    for mint, rec in snapshot_tokens().items():
        if mint not in tracked:
            tracked[mint] = {
                "mint": mint, "symbol": rec.get("base_symbol"),
                "first_pool": rec.get("pool"), "first_dex": rec.get("dex"),
                "launchpad": attribute_launchpad(rec.get("dex"), mint), "created_at": rec.get("pool_created_at"),
                "alive_day7": None, "alive_day30": None, "source": "snapshot",
            }
    mints = list(tracked)
    batch = 50 if client.mode == "coingecko" else 30
    now = datetime.now(timezone.utc).timestamp()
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
            if mint in tracked:
                tracked[mint]["liquid_today"] = liquidity_survival(attrs, now)
                tracked[mint]["total_reserve_usd"] = attrs.get("total_reserve_in_usd")
                tracked[mint]["volume_h24_usd"] = (attrs.get("volume_usd") or {}).get("h24")
                refreshed += 1
    rows = list(tracked.values())
    liquid = survival_stat([r.get("liquid_today") for r in rows])
    data["tokens"] = rows
    data["liquidity_crosscheck"] = liquid
    data["refreshed_at"] = datetime.now(timezone.utc).isoformat()
    data["refresh_source"] = client.mode
    with open(COHORTS, "w") as f:
        json.dump(data, f, indent=1)
    print(f"mode={client.mode} calls={client.calls} tracked={len(rows)} refreshed={refreshed}")
    print(f"liquidity cross-check: {json.dumps(liquid)}")


if __name__ == "__main__":
    main()
