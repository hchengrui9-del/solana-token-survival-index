# Demo video script — Solana Token Survival Index (≤ 3 minutes)

Target runtime **2:40–2:55**. Narration in English (judges). Numbers below
were live on 2026-12-06; the dashboard refreshes every 6 hours, so **read
the numbers off the screen at record time** — the script marks every
spoken figure with `[read live]` where drift is possible. Record the live
GitHub Pages site, not localhost.

- Live demo: https://hchengrui9-del.github.io/solana-token-survival-index/
- Repo: https://github.com/hchengrui9-del/solana-token-survival-index

## Recording checklist (before pressing record)

- [ ] 1080p (1920×1080), browser zoom 100%, cursor visible, notifications off
- [ ] Tabs pre-opened: (1) live demo top of page, (2) repo README,
      (3) `docs/methodology.md` on GitHub, (4) repo Actions tab showing
      the green 6-hourly runs
- [ ] Lookup mints copied to a notes file, ready to paste:
  - Fresh pump.fun token: pick the newest `pump-fun` row from
    `data/snapshots/pools.jsonl` at record time (fallback verified
    2026-12-06: BEER `45EgqvvtSf7NtLH5VihX34NGdaeMUvdR9JaPcLyjpump`,
    launched 2026-12-06 05:20 UTC, scored 38.9 Critical at minutes old)
  - Contrast token: SOL `So11111111111111111111111111111111111111112`
- [ ] Pre-run both lookups once so the Worker cache is warm; reload the
      demo tab so hero numbers are final
- [ ] Mic check; speak slightly slower than feels natural

## Shot-by-shot

### 0:00–0:15 — Hook (hero, static shot)

**On screen:** demo hero. Cursor rests on the "24.8%" stat card.

> "Most Solana tokens die within a week. We measured exactly how many.
> Of the launches we tracked, only **24.8 percent** `[read live]` were
> still trading seven days later — and by day thirty, **17.8 percent**
> `[read live]`. This is the Solana Token Survival Index: a live body
> count, built entirely on CoinGecko's onchain API."

### 0:15–0:40 — What the headline means (hero stats, slow pan)

**On screen:** move cursor across the four stat cards; pause on the
fine-print line (cohorts, CI).

> "Every number ships with its sample size and a 95% confidence
> interval. 'Alive' means at least a hundred dollars of real trading
> volume on day seven — a low bar, above dust noise. The cohorts are
> eight sampled Mondays of launches, enumerated with CoinGecko's
> megafilter, plus a snapshot-forward feed that polls new pools every
> six hours."

### 0:40–1:15 — Survival by launchpad (scroll to chart + table)

**On screen:** scroll to "Survival by launchpad". Hover the Direct DEX
bar, then pump.fun graduated vs pump.fun, then Bags.

> "Where a token launches matters. Direct DEX launches survive best —
> about **42 percent** `[read live]`. On pump.fun, graduation is the
> dividing line: graduated tokens survive at roughly **31 percent**
> `[read live]`, non-graduated at **23** `[read live]`. And some
> launchpads are brutal — Bags sits near **6 percent** `[read live]`.
> Small groups like LetsBonk, three tokens, are shown with their wide
> confidence intervals instead of being hidden."

### 1:15–1:40 — The zombie gap (scroll to zombie card)

**On screen:** "The zombie gap" section; cursor on the 4.0 pts stat if
visible, else on the card text.

> "Trading isn't the whole story. A pool can hold liquidity long after
> anyone trades in it. On the same tokens, **24.8 percent** `[read
> live]` were still trading at day seven, but only **20.8 percent**
> `[read live]` still hold a thousand dollars of usable liquidity
> today. That **four-point gap** `[read live]` is zombie liquidity —
> money parked in pools the market has already left. CoinGecko has no
> historical liquidity series, so we measure both sides honestly and
> publish both universes."

### 1:40–2:20 — Live lookup (scroll to Token lookup)

**On screen:** paste the fresh pump.fun mint, click "Check token". Let
the component bars render. Then clear, paste SOL, click again.

> "The lookup turns the same data into a per-token health score — five
> components, each showing its raw inputs. This token launched minutes
> ago on pump.fun: graduation under one percent, almost no activity —
> **Critical** `[read live]`. Now SOL, for contrast: deep liquidity,
> broad trading, **Healthy** `[read live]`. The bars are the product;
> the number is just a summary. Lookups run through a serverless proxy
> that holds the CoinGecko key server-side — the key never ships to
> the browser."

### 2:20–2:40 — Methodology & honesty beat (switch to methodology tab)

**On screen:** GitHub `docs/methodology.md`, scroll the Cohorts /
Limitations sections briefly.

> "Two honesty notes. Backfill cohorts cover indexed launches, so
> survival may be biased slightly upward — we disclose that, and the
> snapshot-forward cohorts are unbiased by construction. And every
> statistic is computed over a persistent token registry, so the
> denominators can't silently shrink."

### 2:40–2:55 — Close (Actions tab, then back to hero)

**On screen:** Actions tab with green runs for two seconds, then the
demo hero.

> "The pipeline refreshes itself every six hours on GitHub Actions —
> new pools in, survival recomputed, no human in the loop. Live demo
> and full source are linked in the submission. Data by CoinGecko.
> Thanks for watching."

## Fallbacks while recording

- If a lookup is slow (>5 s), keep narrating the component definitions
  and cut the wait in editing; do not re-record for latency alone.
- If the fresh mint's score band differs from the script (it will age),
  read the band off the screen — the narration already says `[read
  live]` at that point.
- If hero numbers moved since this script was written, trust the
  screen; only the structure of the sentences is fixed.
