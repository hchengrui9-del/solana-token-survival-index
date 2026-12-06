# Solana Token Survival Index

**What share of newly launched Solana tokens are still alive a week later?**

Solana sees tens of thousands of token launches a day. This project tracks
launch cohorts from the CoinGecko onchain API and measures survival at day 7
and day 30 — still trading, and still liquid — split by launchpad
(pump.fun, Raydium LaunchLab, LetsBonk, Meteora DBC, Bags, …). A per-token
lookup adds an explainable 0–100 health score.

![Survival dashboard](docs/screenshots/dashboard.png)
<!-- screenshot placeholder: replace after first data publish -->

## What it shows

- **Headline survival rates** with 95% Wilson confidence intervals — every
  number ships with its sample size.
- **Survival by launchpad** chart + table (day 7 vs day 30).
- **The zombie gap**: tokens still trading vs tokens still holding ≥ $1,000
  liquidity. The distance between them is liquidity parked in pools the
  market has left.
- **Token lookup**: paste a mint, get a health score whose five components
  (liquidity, activity, holders, momentum, safety & age) each show their raw
  inputs.

![Token lookup](docs/screenshots/lookup.png)
<!-- screenshot placeholder -->

## Setup

Requirements: Python 3.10+ (stdlib only), a CoinGecko API key (Analyst plan
for megafilter/holders_chart; the hackathon complimentary key works).

```bash
git clone <this-repo>
cd solana-token-survival-index
cp .env.example .env   # then put your key in .env, or:
export COINGECKO_API_KEY=<your key>
```

Run the pipeline:

```bash
python3 pipeline/snapshot_new_pools.py 10   # capture new pools (run every 6h)
python3 pipeline/backfill_cohorts.py        # 8 Monday cohorts -> data/cohorts.json
python3 pipeline/refresh_cohorts.py         # liquidity cross-check refresh
python3 pipeline/lookup.py <mint>           # health score for one token
```

View the site (any static server):

```bash
python3 -m http.server 8000
# open http://localhost:8000
```

Without a key, the pipeline falls back to the keyless GeckoTerminal public
API (same backend dataset) for prototyping; shipped snapshots are always
re-run against CoinGecko. GitHub Actions (`.github/workflows/snapshot.yml`)
runs the snapshot + refresh every 6 hours and commits `data/` updates; it
reads the key from the `COINGECKO_API_KEY` repository secret and no-ops
gracefully when the secret is absent.

## How Coingecko API is used

All market data comes from the CoinGecko onchain API (network `solana`),
base `https://pro-api.coingecko.com/api/v3`, auth via `x-cg-pro-api-key`:

| Endpoint | Used for |
|---|---|
| `GET /onchain/pools/megafilter` | Backfill cohort enumeration by pool-age window + DEX |
| `GET /onchain/networks/solana/new_pools` | Snapshot-forward cohort capture (polled every 6h) |
| `GET /onchain/networks/solana/tokens/{address}/ohlcv/day` | Day-7/30 activity survival; ATH drawdown |
| `GET /onchain/networks/solana/tokens/{address}` | Lookup: reserve, volume, `launchpad_details`, last trade |
| `GET /onchain/networks/solana/tokens/{address}/info` | Holders + distribution, GT score, mint/freeze authority |
| `GET /onchain/networks/solana/tokens/{address}/pools` | First-pool (origin) detection, trader breadth |
| `GET /onchain/networks/solana/tokens/multi/{addresses}` | Batch cohort refresh (liquidity cross-check) |
| `GET /onchain/networks/solana/dexes` | Authoritative DEX ID list for launchpad attribution |

Data is attributed to CoinGecko wherever it is shown. The API key lives only
in environment variables / GitHub secrets — never in the repo
(`.env.example` shows the shape).

## How Solana is used

The product is built entirely on Solana onchain market structure:

- **Solana DEX pool data** (network `solana`): every cohort token, pool,
  reserve, volume and holder figure is Solana onchain data via CoinGecko's
  DEX aggregation.
- **Launchpad mechanics**: attribution uses Solana launchpad venues
  (pump.fun bonding curves, PumpSwap migration, Raydium LaunchLab,
  LetsBonk, Meteora DBC, Bags) and CoinGecko's `launchpad_details`
  graduation records — including a per-launchpad graduation rate.
- **Token-level Solana state**: mint/freeze authority status, holder
  distribution, and developer holding percentage feed the health score's
  safety component.

## Methodology

Dual survival metrics (activity vs liquidity), cohort construction, bias
controls, launchpad attribution, and the exact health-score formula:
[docs/methodology.md](docs/methodology.md).

## Repo layout

```
pipeline/   adapter (CoinGecko/GeckoTerminal), snapshot, backfill, refresh, lookup
data/       committed JSON snapshots (cohorts.json, snapshots/, samples/)
index.html  static site (no build step) + app.js + style.css
docs/       methodology
.github/    6-hourly snapshot workflow
```

Built for the Superteam Earn **Long Tail: Analytics, Data & Media with
Coingecko Data** hackathon track. Data by [CoinGecko API](https://www.coingecko.com/en/api).
