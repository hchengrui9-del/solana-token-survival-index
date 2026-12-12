# Build Log — Solana Token Survival Index

A live survival census for Solana token launches, built for the Superteam Earn
Long Tail: Analytics, Data & Media hackathon (CoinGecko data).

- Live demo: https://hchengrui9-del.github.io/solana-token-survival-index/
- Source: https://github.com/hchengrui9-del/solana-token-survival-index
- Demo video (2:56): https://www.youtube.com/watch?v=0D4xz0DOiWo

## Headline findings

The figures below are the snapshot recorded in the demo video (December 8–9,
2026). The live site recomputes every 6 hours as new cohorts arrive, so the
percentages on the page move slightly over time; every figure on the site
shows its sample size and 95% confidence interval.

- 24.8% of sampled launches were still trading at day 7; 17.8% at day 30.
- Direct DEX launches survived best (~42%); pump.fun graduates ~31% vs
  non-graduates ~23%; Bags sat near 6%.
- Zombie-liquidity gap: 24.8% still traded at day 7, but only 20.8% still held
  ≥ $1,000 of usable liquidity — a 4.0-point gap of money parked in pools the
  market had already left.

Methodology and honesty notes are disclosed on the site and in the README:
"alive" means ≥ $100 of real volume on the measured day; backfill cohorts may
bias survival slightly upward (indexed launches only), with an unbiased
snapshot-forward cohort published alongside. This is a research and
risk-observation tool, not investment advice.

## Build-in-public record

The hackathon asks participants to share progress on X and tag
@coingecko_api and @superteam. That post was published by the builder on
**2026-12-09 22:36 CST (UTC+8)**:

- Post: https://x.com/ReggieHuangcr/status/2129980591961747816
- Account: @ReggieHuangcr

> Most Solana tokens are dead within a week. I measured exactly how many.
>
> 24.8% of launches are still trading at day 7. 17.8% at day 30.
> Direct DEX launches survive at ~42%. On Bags, ~6%.
>
> Live census, refreshed every 6 hours:
> https://hchengrui9-del.github.io/solana-token-survival-index/
>
> Built with @coingecko_api data for @superteam Long Tail. Data by CoinGecko API.

Minutes after that first post, the new X account was suspended by X's
automated systems ("inauthentic behaviors"). Two appeals with verifiable
context (this repository, the live demo, and the demo video) were submitted;
both were denied by X's automated review — the second on 2026-12-12, within
a minute of submission, without reaching human review. The account remains
frozen, so this build log preserves the post's text and timestamp to keep the
build-in-public step checkable.

## Timeline

- 2026-12-06 — Submission copy and demo script drafted; cohort methodology locked.
- 2026-12-08 — Demo video published on YouTube; live demo and repository verified public; README research-use disclaimer added.
- 2026-12-09 22:36 CST — Build-in-public post published on X (above).
- 2026-12-09 22:43 CST — X suspended the account.
- 2026-12-10 — First appeal submitted and denied by automated review. README judge quickstart added (60-second, no-API-key path).
- 2026-12-12 — Second appeal submitted and denied by automated review within a minute; account remains frozen. This build log is the preserved build-in-public record.

## Data attribution

Data by CoinGecko API. No other market-data source is used; every figure is
computed from CoinGecko onchain responses (megafilter, new_pools, token/pool
OHLCV, liquidity, holder and launchpad endpoints) for the Solana network.
