"""Token lookup: mint -> token data + info + pools + daily OHLCV -> health
score JSON. Usable as CLI and as a serverless handler (lookup_token()).

  python3 lookup.py <mint> [--save-sample]
"""
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from adapter import OnchainClient, index_included, rel_id, ApiError
from common import attribute_launchpad, first_pool, health_score, parse_ts

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(REPO, "data", "samples")


def lookup_token(client, mint):
    token_payload = client.token(mint)
    token = token_payload.get("data") or {}
    tattrs = token.get("attributes") or {}

    info_attrs = {}
    try:
        info_attrs = (client.token_info(mint).get("data") or {}).get("attributes") or {}
    except ApiError:
        pass

    pools_data = []
    try:
        pools_data = client.token_pools(mint, page=1).get("data") or []
        # established tokens have >20 pools; page deeper so first-pool
        # (origin) detection and age stay honest
        page = 2
        while len(pools_data) >= 20 * (page - 1) and page <= 4:
            more = client.token_pools(mint, page=page).get("data") or []
            if not more:
                break
            pools_data.extend(more)
            page += 1
    except ApiError:
        pass
    # token-level aggregates lag for brand-new tokens (null); derive from pools
    derived = {}
    if tattrs.get("total_reserve_in_usd") is None and pools_data:
        total_reserve = 0.0
        total_vol = 0.0
        for p in pools_data:
            a = p.get("attributes") or {}
            try:
                total_reserve += float(a.get("reserve_in_usd") or 0)
            except (TypeError, ValueError):
                pass
            try:
                total_vol += float((a.get("volume_usd") or {}).get("h24") or 0)
            except (TypeError, ValueError):
                pass
        tattrs = dict(tattrs)
        tattrs["total_reserve_in_usd"] = total_reserve
        tattrs["volume_usd"] = {"h24": total_vol}
        derived = {"reserve_volume_from_pools": True, "pools_counted": len(pools_data)}

    candles = []
    try:
        ohlcv = client.token_ohlcv_day(mint, limit=1000)
        candles = ((ohlcv.get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
    except ApiError:
        pass
    if not candles and pools_data:
        # pre-graduation pump.fun pools: token OHLCV can be empty; use main pool
        main = max(pools_data, key=lambda p: float((p.get("attributes") or {}).get("reserve_in_usd") or 0))
        try:
            ohlcv = client.pool_ohlcv_day((main.get("attributes") or {}).get("address"), limit=1000)
            candles = ((ohlcv.get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
            derived["ohlcv_from_pool"] = True
        except ApiError:
            pass

    first, first_ts = first_pool(pools_data)
    first_attrs = (first or {}).get("attributes") or {}
    first_dex = rel_id(first, "dex") if first else None
    now = datetime.now(timezone.utc).timestamp()
    age_days = (now - first_ts) / 86400 if first_ts else None

    # trader breadth + main pool from most-liquid pool
    main_pool, main_reserve = None, -1
    for p in pools_data:
        a = p.get("attributes") or {}
        try:
            r = float(a.get("reserve_in_usd") or 0)
        except (TypeError, ValueError):
            r = 0
        if r > main_reserve:
            main_pool, main_reserve = p, r
    # breadth: max unique traders across pools (summing would double-count;
    # the single max-reserve pool can be a quiet vault-like pool)
    unique_traders = None
    for p in pools_data:
        txns = (p.get("attributes") or {}).get("transactions") or {}
        ut = (txns.get("h24") or {}).get("unique_traders")
        if ut is not None:
            unique_traders = ut if unique_traders is None else max(unique_traders, ut)

    launchpad_details = tattrs.get("launchpad_details") or info_attrs.get("launchpad_details")
    score = health_score(tattrs, info_attrs, candles, age_days, unique_traders)
    score["confidence"] = "low" if score["available_max"] < 50 else "ok"

    return {
        "mint": mint,
        "name": tattrs.get("name"),
        "symbol": tattrs.get("symbol"),
        "price_usd": tattrs.get("price_usd"),
        "fdv_usd": tattrs.get("fdv_usd"),
        "total_reserve_usd": tattrs.get("total_reserve_in_usd"),
        "volume_h24_usd": (tattrs.get("volume_usd") or {}).get("h24"),
        "launchpad": attribute_launchpad(first_dex, mint, launchpad_details),
        "first_pool_dex": first_dex,
        "first_pool_created_at": first_attrs.get("pool_created_at"),
        "age_days": round(age_days, 2) if age_days is not None else None,
        "launchpad_details": launchpad_details,
        "holders": (info_attrs.get("holders") or {}).get("count"),
        "gt_score": info_attrs.get("gt_score"),
        "health": score,
        "derived": derived,
        "source": client.mode,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    mint = sys.argv[1]
    client = OnchainClient()
    result = lookup_token(client, mint)
    print(json.dumps(result, indent=1))
    print(f"# mode={client.mode} calls={client.calls}", file=sys.stderr)
    if "--save-sample" in sys.argv:
        os.makedirs(SAMPLES, exist_ok=True)
        path = os.path.join(SAMPLES, f"lookup-{mint[:8]}.json")
        with open(path, "w") as f:
            json.dump(result, f, indent=1)
        print(f"# saved {path}", file=sys.stderr)


if __name__ == "__main__":
    main()
