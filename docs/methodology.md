# Methodology — Solana Token Survival Index

## Question
What share of newly launched Solana tokens are still trading — and still
liquid — 7 and 30 days after launch, grouped by launchpad?

## Data source
CoinGecko onchain API (network `solana`): megafilter (cohort enumeration),
new_pools (snapshot-forward capture), token OHLCV (activity survival, ATH
drawdown), token data/info (reserve, volume, holders, security, launchpad
details), tokens/multi (batch refresh), dexes (attribution reference).

## Survival definitions
CoinGecko onchain has no historical liquidity/reserve time series (pool
objects are current-state; OHLCV is price + volume). We therefore report two
complementary metrics:

1. **Activity survival (headline, historical).** Alive at day N (7, 30) if
   daily OHLCV volume ≥ $100 on day N (max over days N−1…N+1, absorbing
   candle-boundary effects) with a non-zero close. Computable for any past
   cohort from one OHLCV call per token. A pool with no trades has no usable
   liquidity regardless of nominal reserves; $100/day sits above dust noise
   while remaining a low bar.
2. **Liquidity survival (current-state cross-check).** Liquid today if
   total reserve ≥ $1,000 AND 24h volume > 0 AND last trade within 24h.

The gap between the two is **zombie liquidity**: reserves parked in pools the
market has left. Both numbers are always shown together.

Two liquidity rates are published: `liquidity_crosscheck` over the full
token registry, and `liquidity_crosscheck_day7_universe` over the subset of
tokens old enough for day-7 activity to be observable. The headline zombie
gap is day-7 activity survival minus the day-7-universe liquidity rate, so
both sides describe the same tokens; comparing against the full registry
would mix in newborn tokens that have not had a day 7 yet.

## Cohorts
- **Backfill:** pools created on eight sampled Mondays, enumerated via
  megafilter age sub-windows (4 × 6h per day, `include_inactive_source=true`),
  deduplicated to tokens by first pool, stratified-sampled by origin DEX
  (≤600/cohort, fixed seed). Rates ship with n and Wilson 95% CIs.
- **Snapshot-forward:** new_pools polled every 6h from build start; every new
  pool persisted with first-seen reserve. Unbiased by construction and the
  source of our own daily liquidity series.

Bias note: backfill covers *indexed* launches; pools that vanished before
indexing would bias survival upward. Snapshot-forward cohorts are the primary
source as they mature; backfill-vs-snapshot deltas are disclosed when both
exist for overlapping days.

## Token registry (measurement universe)
All statistics are computed over `data/token_registry.jsonl` — one row per
tracked token (backfill sample + snapshot-forward captures), carrying
first-pool attribution and alive flags. `data/cohorts.json` ships only
summaries plus 50 example rows; it is a presentation artifact, never the
measurement universe. (An earlier revision measured the liquidity
cross-check over the trimmed example rows and understated the universe
10×; the registry exists so that cannot recur.)

Each 6-hour refresh: (1) batch-refreshes current liquidity for every
registry token via tokens/multi; (2) computes alive_day7/alive_day30 for
matured rows still missing flags, oldest first, capped at 800 API calls
per run — snapshot rows first get true-first-pool resolution (their
first-seen pool may be a migration pool) before their day-7 clock is
measured; (3) recomputes summaries and both liquidity cross-checks.
Backfill rows carry cohort_start = Monday of their first-pool creation
week; snapshot rows carry their creation date and join the day-7/day-30
denominators as they mature, with pending counts shown until then.

## Launchpad attribution
Launchpad = DEX of the token's earliest pool (`pool_created_at` min across
`/tokens/{address}/pools`), corroborated by mint suffix (`…pump`) and
`launchpad_details` (`graduation_percentage`, `completed`, migration pool).
PumpSwap tokens with a completed launchpad record count as pump.fun
graduates; otherwise "PumpSwap direct". DEX IDs verified 2026-12-06 against
`/onchain/networks/solana/dexes`: `pump-fun`, `pumpswap`, `raydium-launchlab`,
`letsbonk-fun`, `meteora-dbc`, `bags-fm`, `moonshot`, `moonit` are distinct
IDs — no launchpad merges are needed. `launchpad_details` also yields a
graduation-rate metric per launchpad. For graduates whose bonding-curve
pool has closed, the earliest remaining pool is the migration pool, so their
day-7 clock anchors at migration rather than launch; the launch-to-migration
gap is typically under a day and the ±1-day survival window absorbs most of
it. Graduates are shown both separately and merged into
"pump.fun (all launches)".

## Health score (0–100)
| Component | Max | Formula |
|---|---|---|
| Liquidity | 25 | `25 × clamp(log10(reserve/100)/log10(1000), 0, 1)` ($100→0, $100k→25) |
| Activity | 25 | vol/reserve: `15 × clamp(log10(1+ratio)/log10(11))`, halved if ratio > 20 (wash guard); breadth: `10 × clamp(log10(unique_traders_h24)/3)` |
| Holders | 20 | count `12 × clamp(log10(holders/10)/3)`; concentration `8 × clamp((60 − top_10_pct)/40)` |
| Momentum | 15 | `15 × clamp(1 − drawdown_from_ATH/0.95)` |
| Safety & age | 15 | mint_authority=no → 3; freeze_authority=no → 3; age ≥30d → 5, ≥7d → 3, ≥1d → 1; gt_score/100 × 4; developer holding > 20% → −3 |

Bands: 80+ Robust · 60–79 Healthy · 40–59 Fragile · 20–39 Critical ·
<20 Dead/near-dead. Missing inputs (e.g. Beta holder lag on tokens < 1 day
old) mark the component n/a and renormalize the rest to 100 — never silently
zero-filled. Token-level reserve/volume aggregates lag for brand-new tokens;
when null they are derived from pool-level data and flagged.

## Verified API facts (2026-12-06, Analyst key)
- Megafilter: page depth ≥ 400 verified; `include_inactive_source` accepted.
- new_pools: Analyst pages verified to ≥ 80 (Demo caps at 10).
- Token OHLCV works for pre-graduation pump.fun pools and follows the token
  across graduation migration (most-liquid pool), preserving day-7 volume
  continuity.
- Holder counts lag for minutes-old tokens (count = null, last_updated
  present); populated by ~1 day for active tokens.

## Limitations
- ATH = maximum daily high in the returned OHLCV window (≤1000 daily
  candles of the most-liquid pool).
- First-pool detection pages up to 4 pages of pools (80 pools); tokens with
  more pools may show a later "first" pool (age understated, capped impact:
  age points saturate at 30d).
- Survival thresholds ($100 volume, $1,000 reserve) are stated bars, not
  physical constants; sensitivity at other bars is future work.
