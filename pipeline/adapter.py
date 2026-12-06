"""Onchain data adapter: CoinGecko Pro API (production) / GeckoTerminal (prototyping).

Mode is env-switched:
  - COINGECKO_API_KEY set  -> CoinGecko Pro API (Analyst hackathon key),
    base https://pro-api.coingecko.com/api/v3, paths under /onchain,
    auth header x-cg-pro-api-key.
  - otherwise              -> GeckoTerminal public API (keyless, same backend
    dataset, identical JSON:API shapes) for prototyping only.

All shipped snapshots must be re-run against CoinGecko once the key lands.
Stdlib only (urllib). Handles 429/5xx with exponential backoff + jitter and
paces requests to stay under plan rate limits.
"""
import json
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request

CG_BASE = "https://pro-api.coingecko.com/api/v3"
GT_BASE = "https://api.geckoterminal.com/api/v2"
NETWORK = "solana"


class ApiError(RuntimeError):
    pass


class OnchainClient:
    """Transport selection:
      1. COINGECKO_API_KEY set  -> direct CoinGecko Pro API (GitHub Actions).
      2. COINGECKO_HELPER set   -> local dev via an external helper module that
         exposes get(path, params) and holds the credential (never in repo).
      3. otherwise              -> GeckoTerminal public API (prototyping).
    """

    def __init__(self, api_key=None):
        self.api_key = api_key if api_key is not None else os.environ.get("COINGECKO_API_KEY", "")
        self._helper = None
        helper_path = os.environ.get("COINGECKO_HELPER", "")
        if self.api_key:
            self.mode = "coingecko"
            self.base = os.environ.get("COINGECKO_BASE_URL", CG_BASE)
            self.prefix = "/onchain"
            self.min_interval = 0.15  # Analyst: 500/min
        elif helper_path:
            import importlib.util
            spec = importlib.util.spec_from_file_location("cg_helper", helper_path)
            self._helper = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self._helper)
            self.mode = "coingecko"
            self.base = CG_BASE
            self.prefix = "/onchain"
            self.min_interval = 0.15
        else:
            self.mode = "geckoterminal"
            self.base = GT_BASE
            self.prefix = ""
            self.min_interval = 2.1  # GT public: ~30/min, stay under
        self._last_call = 0.0
        self.calls = 0

    # -- transport ---------------------------------------------------------
    def _pace(self):
        wait = self.min_interval - (time.time() - self._last_call)
        if wait > 0:
            time.sleep(wait)

    def get(self, path, params=None, max_retries=5):
        if self._helper is not None:
            return self._get_via_helper(path, params, max_retries)
        url = self.base + self.prefix + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"accept": "application/json", "User-Agent": "solana-token-survival-index/0.1"}
        if self.mode == "coingecko":
            headers["x-cg-pro-api-key"] = self.api_key
        delay = 2.0
        for attempt in range(max_retries + 1):
            self._pace()
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    self._last_call = time.time()
                    self.calls += 1
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self._last_call = time.time()
                self.calls += 1
                if e.code == 429 or e.code >= 500:
                    if attempt == max_retries:
                        raise ApiError(f"HTTP {e.code} after {max_retries} retries: {url}") from e
                    retry_after = e.headers.get("Retry-After") if e.headers else None
                    sleep_s = float(retry_after) if retry_after else delay + random.uniform(0, 1)
                    time.sleep(min(sleep_s, 60))
                    delay *= 2
                    continue
                body = e.read().decode("utf-8", "replace")[:300] if e.fp else ""
                raise ApiError(f"HTTP {e.code}: {url} :: {body}") from e
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt == max_retries:
                    raise ApiError(f"network error after {max_retries} retries: {url} :: {e}") from e
                time.sleep(delay + random.uniform(0, 1))
                delay *= 2
        raise ApiError(f"unreachable: {url}")

    def _get_via_helper(self, path, params=None, max_retries=5):
        delay = 2.0
        for attempt in range(max_retries + 1):
            self._pace()
            try:
                out = self._helper.get("onchain" + path, params or {})
                self._last_call = time.time()
                self.calls += 1
                return out
            except urllib.error.HTTPError as e:
                self._last_call = time.time()
                self.calls += 1
                if (e.code == 429 or e.code >= 500) and attempt < max_retries:
                    time.sleep(min(delay + random.uniform(0, 1), 60))
                    delay *= 2
                    continue
                raise ApiError(f"HTTP {e.code} via helper: onchain{path}") from e
            except Exception as e:
                if attempt == max_retries:
                    raise ApiError(f"helper error: onchain{path} :: {e}") from e
                time.sleep(delay + random.uniform(0, 1))
                delay *= 2
        raise ApiError(f"unreachable: onchain{path}")

    # -- endpoints (paths are CoinGecko-style minus the /onchain prefix) ----
    def new_pools(self, page=1, include="base_token,quote_token,dex"):
        return self.get(f"/networks/{NETWORK}/new_pools", {"page": page, "include": include})

    def token(self, address, include_top_pools=True):
        params = {"include": "top_pools"} if include_top_pools else None
        return self.get(f"/networks/{NETWORK}/tokens/{address}", params)

    def token_info(self, address):
        return self.get(f"/networks/{NETWORK}/tokens/{address}/info")

    def token_ohlcv_day(self, address, limit=1000, before_timestamp=None):
        params = {"aggregate": 1, "limit": limit}
        if before_timestamp:
            params["before_timestamp"] = before_timestamp
        return self.get(f"/networks/{NETWORK}/tokens/{address}/ohlcv/day", params)

    def pool_ohlcv_day(self, pool_address, limit=1000, before_timestamp=None):
        params = {"aggregate": 1, "limit": limit}
        if before_timestamp:
            params["before_timestamp"] = before_timestamp
        return self.get(f"/networks/{NETWORK}/pools/{pool_address}/ohlcv/day", params)

    def token_pools(self, address, page=1):
        return self.get(f"/networks/{NETWORK}/tokens/{address}/pools", {"page": page})

    def pools_multi(self, addresses):
        return self.get(f"/networks/{NETWORK}/pools/multi/{','.join(addresses)}")

    def tokens_multi(self, addresses):
        return self.get(f"/networks/{NETWORK}/tokens/multi/{','.join(addresses)}")

    def megafilter(self, **params):
        """Cohort enumeration. CoinGecko: Analyst+ only. GeckoTerminal exposes
        the same route publicly; treat GT results as prototyping-grade."""
        params.setdefault("networks", NETWORK)
        params.setdefault("sort", "pool_created_at_desc")
        params.setdefault("include", "base_token,dex")
        return self.get("/pools/megafilter", params)

    def dexes(self):
        return self.get(f"/networks/{NETWORK}/dexes")

    def search_pools(self, query):
        return self.get("/search/pools", {"query": query})


# -- JSON:API helpers -------------------------------------------------------
def index_included(payload):
    """Map (type, id) -> included object."""
    out = {}
    for obj in payload.get("included", []) or []:
        out[(obj.get("type"), obj.get("id"))] = obj
    return out


def rel_id(obj, rel_name):
    rel = (obj.get("relationships") or {}).get(rel_name) or {}
    data = rel.get("data") or {}
    return data.get("id")


def pool_record(pool, included, snapshot_ts):
    """Flatten a pool object into our snapshot record shape."""
    attrs = pool.get("attributes") or {}
    base_id = rel_id(pool, "base_token")
    quote_id = rel_id(pool, "quote_token")
    dex_id = rel_id(pool, "dex")
    base = included.get(("token", base_id), {}) if base_id else {}
    quote = included.get(("token", quote_id), {}) if quote_id else {}
    base_attrs = base.get("attributes") or {}
    quote_attrs = quote.get("attributes") or {}
    txns = attrs.get("transactions") or {}
    return {
        "pool": attrs.get("address"),
        "name": attrs.get("name"),
        "dex": dex_id,
        "base_token": base_attrs.get("address"),
        "base_symbol": base_attrs.get("symbol"),
        "quote_token": quote_attrs.get("address"),
        "quote_symbol": quote_attrs.get("symbol"),
        "pool_created_at": attrs.get("pool_created_at"),
        "reserve_in_usd": _f(attrs.get("reserve_in_usd")),
        "volume_h24_usd": _f((attrs.get("volume_usd") or {}).get("h24")),
        "unique_traders_h24": ((txns.get("h24") or {}).get("unique_traders")),
        "snapshot_ts": snapshot_ts,
    }


def _f(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
