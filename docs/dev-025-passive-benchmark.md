# DEV-025: Passive benchmark memo. The default every strategy must beat

**Date:** 2026-12-17. Research memo only. No new code, no downloads, and no change to the scanner, scoring, alerts, trading, deployment or snapshot workflow.
This sets a **research yardstick** for judging CryptoRadar strategies. It is not investment advice and recommends no trade, amount or allocation.

**Recommendation**
- **Official benchmark PB1:** 100% BTC buy-and-hold (P1).
- **Secondary benchmark PB2:** BTC/ETH 70/30 with 10-point threshold rebalancing, checked weekly (P2-T).
- **Rule for beating PB1:** a strategy must beat PB1 on net CAGR **and** Sharpe, with a max drawdown **no deeper** than PB1's. This must hold after a 0.15% per-side cost and under all three tax cases, on the pre-registered test window, with Sharpe above PB1 in at least 3 of its calendar years.
- **Not investing:** cash at 0% (P5), reported beside every result.
- **Machine-readable definition:** `docs/benchmarks/passive-default-v1.json`.

## 1. Why this is needed

Every strategy tested from DEV-021 to DEV-024 failed against BTC buy-and-hold or the equal-weight basket. Even so, the project never fixed which passive default it is trying to beat, or how costs and tax enter.

The task text frames the goals this way:
- G2: outperform passive benchmarks.
- G3: capital preservation.
- G5: low owner effort.

The mission document itself is not in this repository. Goal wording here follows the DEV-025 task text and `docs/p03-alternative-signals-ranking.md`.

## 2. Sources and how figures are marked

| Tag | Source | Date checked |
|---|---|---|
| [D24] | `docs/dev-024-results.md` and `docs/dev-024-test-results.json`, `docs/dev-024-in-sample-results.json`. BTC_BH: IS 2018-01..2021-12 and OOS 2022-01-03..2026-11-30, Binance BTCUSDT daily. Vol and Sharpe from weekly returns ×√52 | 2026-12-17 (repo) |
| [D23] | `docs/dev-023-results.md`, `docs/dev-023-test-results.json`, `docs/dev-023-dev-results.json`. BTC buy-and-hold per calendar year with max DD, 2019-2026/11 | 2026-12-17 (repo) |
| [CR] | ChartRow, https://chartrow.com/ethereum/drawdown. ETH peak-to-trough table, "as of market close Dec 16, 2026" | 2026-12-17 |
| [DT] | DrawdownTracker, https://www.drawdowntracker.com/crypto/ethereum. ETH closes, "as of Dec 16, 2026" | 2026-12-17 |
| [PX] | Phemex News, 2026-12-16, https://phemex.com/news/article/bitcoins-current-cycle-drawdown-shallower-than-previous-cycles-at-66-vs-7785-106800. BTC lowest close $43,025 on 2026-12-05, "approximately 66%" below the October 2025 high | 2026-12-17 |
| [ARITH] | Hand arithmetic on the figures above, with the formula shown. No new data and no new code | 2026-12-17 |
| **UNSOURCED** | No published or already-computed figure was found. Each one is listed as follow-up FU-1 (§10) | — |

Web figures ([CR], [DT], [PX]) are third-party, are not verified against the repo's checksummed data, and extend past the repo's last day (2026-11-30). They are context only. The JSON definition uses only the Binance archive.

## 3. Candidates

| Id | Definition |
|---|---|
| **P1** | 100% BTC, buy at start, sell at end |
| P2-N / P2-Q / P2-T | BTC/ETH 70/30: no rebalancing / quarterly (first Monday of Jan, Apr, Jul, Oct) / 10-point threshold (BTC weight outside 60-80%, checked each Monday) |
| P3-N / P3-Q / P3-T | BTC/ETH 50/50 with the same three rebalance rules (threshold band 40-60%) |
| P4 | Best of P1-P3 plus a drawdown limit. Go to cash when NAV falls 30% from its running peak. Re-enter when the base portfolio's shadow NAV is 20% above its lowest weekly value since the exit (exact rule in the JSON) |
| P5 | Cash / stablecoin, 0% return, no cost, no tax |

## 4. Risk figures

| Candidate | Volatility (ann.) | Worst DD 2018 | Worst DD 2022 | Worst DD 2025-26 | Source |
|---|---|---|---|---|---|
| **P1 BTC** | 76.1% (2018-21), 49.1% (2022-26/11) | **−81.2%** (max over 2018-01..2021-12; see note 1) | **−66.9%** in calendar 2022; **−76.6%** for the 2021-22 decline (max over 2019-2022, note 1) | calendar 2025 **−32.0%**, 2026 Jan-Nov **−39.5%**. From the Oct-2025 peak to the 2026-12-05 close: about **−66%** [PX] | [D24], [D23], [PX] |
| ETH alone (component, not a candidate) | **UNSOURCED** | **−93.8%** (2018-01-13 → 2018-12-14) | **−79.3%** (2021-11-08 → 2022-06-18) | **−72.4%** (2025-08-22 → 2026-12-05, not yet recovered) | [CR] |
| P2-N/Q/T 70/30 | **UNSOURCED** (FU-1) | **UNSOURCED**. For P2-N, no deeper than ETH's −93.8% (note 2) | **UNSOURCED**. P2-N no deeper than −79.3% | **UNSOURCED** | — |
| P3-N/Q/T 50/50 | **UNSOURCED** (FU-1) | **UNSOURCED**. Same bound as P2-N | **UNSOURCED** | **UNSOURCED** | — |
| P4 (on P1) | **UNSOURCED** | **UNSOURCED**. Designed to cap the loss near −30% plus one week's gap; not verified | **UNSOURCED** | **UNSOURCED** | — |
| P5 cash | 0% | 0% | 0% | 0% (stablecoin depeg risk not modelled) | definition |

Notes:
1. **BTC 2018.** −81.2% is BTC_BH's max DD over the whole 2018-2021 window [D24]. The max over 2019-2022 is −76.6% [D23], so the −81.2% trough must lie in 2018. **BTC 2021-22.** Attributing −76.6% to the Nov-2021 → Nov-2022 decline is an inference: calendar-year DDs for 2019-2021 are all at most 53.6% [D23]. Peak and trough dates are a follow-up (FU-2).
2. **Upper bound for the mixes.** With no rebalancing, a portfolio's fall from any date is never larger than its worst component's fall from that date. So P2-N and P3-N drawdowns lie at or below ETH's. With rebalancing no such bound holds. Since ETH fell further than BTC in all three episodes, the mixes are **expected** to fall further than P1. This is the direction only; the size is UNSOURCED.
3. **Return context.** For the test window, BTC_BH's net total was **+26.6%** (CAGR 4.9%) [D24]. ETH closed at $3,828 on 2022-01-02 and $1,360 on 2026-12-16 [DT], so it lost value over roughly the same span. The end dates differ (DEV-024 ends 2026-11-30), so this shows sign only: **any ETH weight would have lowered the 2022-2026 return.** For 2018-2021 the comparison is UNSOURCED. ETH fell more in 2018 but rose more in 2020-21.

## 5. Turnover, costs and taxes

### 5.1 Cost model (applied to every candidate and strategy)

- **Fee:** 0.10% taker per side.
- **Spread:** 0.05% per side. This is conservative: the full quoted spread is charged on each side.
- **Total:** **0.15% per side, 0.30% round trip.** It applies to the first purchase, every rebalance leg and the final sale.

DEV-024 ran at 0.2% and 0.5% round trip. BTC_BH net total was +26.8% and +26.6% for the test window, and +269.8% and +269.3% for in-sample [D24]. At 0.30% it is therefore about **+26.7%** and **+269.6%** [ARITH, interpolated]. **For P1, cost drag is about 0.05 CAGR points.**

### 5.2 Turnover and cost drag

| Candidate | Trades | Turnover | Cost drag | Source |
|---|---|---|---|---|
| P1, P2-N, P3-N | entry and exit only | ~0 per year (DEV-024 measured 0.4%/wk for BTC_BH; that is entry and exit spread over the window) | ≈0.05 CAGR pts | [D24] |
| P2-T 70/30 threshold | A rebalance needs ETH to under-perform BTC by **41.7%** (BTC weight 80%) or out-perform by **55.6%** (60%) since the last rebalance [ARITH: w = 0.7r_B/(0.7r_B+0.3r_E)] | each rebalance trades about 10% of NAV per leg, 20% gross | ≈ **0.03% of NAV per rebalance** (0.20 × 0.15%). Number of rebalances: UNSOURCED, expected to be a few per year at most | [ARITH] |
| P3-T 50/50 threshold | Needs a relative move of −33.3% / +50% | about 20% gross per rebalance | ≈0.03% of NAV per rebalance | [ARITH] |
| P2-Q, P3-Q quarterly | 4 per year whatever the drift. Drift of *d* points trades 2*d*% of NAV | UNSOURCED | 2*d* × 0.15% per quarter. Even at *d* = 15 points every quarter, that is 0.18% of NAV per year | [ARITH] |
| P4 | Each exit and re-entry is 200% turnover (100% out, 100% in) | UNSOURCED (number of triggers) | ≈0.30% of NAV per cycle | [ARITH] |
| P5 | none | 0 | 0 | — |

**Conclusion: fees and spread are small (well under 0.3 CAGR points a year) for every passive candidate. Tax, not trading cost, separates them.**

### 5.3 Tax assumptions (stated explicitly; jurisdiction unknown)

- **Rate:** a flat **26%** placeholder. It is not a claim about any country's law.
- **Cost basis:** average cost per asset. Fees count in basis and proceeds.
- **Taxable events:** every sale, including crypto-to-crypto rebalance swaps.
- **Case (a), no tax:** no tax at any time.
- **Case (b), taxed on each sale:** tax is due on the realized gain of every sale and paid from proceeds on that day. Losses carry forward within the window; any unused loss at the end expires.
- **Case (c), deferred:** one tax at the final sale, on max(0, final value − initial capital). Path metrics (vol, Sharpe, max DD) are pre-tax; CAGR is after the final tax.

**How each candidate is affected**

- **P1, P2-N, P3-N:** cases (b) and (c) are identical, because the only sale is the final one.
  - P1 test window: +26.7% before tax becomes **+19.8% after tax, CAGR 4.9% → 3.7%**.
  - P1 in-sample: +269.6% becomes **+199.5%, CAGR 38.7% → 31.6%** [ARITH: after-tax gain = 0.74 × gain].
- **P2-Q/T, P3-Q/T:** under (b), each rebalance sells part of the winning asset and pays tax on that gain early. Example: if BTC has doubled since purchase, selling 10% of NAV of BTC realizes about 5% of NAV in gain, so about 1.3% of NAV goes to tax. Under (c) the same tax is paid only at the end. The cost of (b) is the lost compounding on tax paid early, plus losses that may expire unused. Threshold rules trigger fewer sales than quarterly ones, so they suffer less. Exact size: UNSOURCED (FU-1).
- **P4:** every exit sells 100% and realizes all accumulated gains. Under (b) this is the worst-hit candidate whenever an exit happens above cost basis.
- **P5:** no gains, no tax. Interest on stablecoin yield is out of scope.
- **For future strategies:** cash-filter strategies such as F1 realize gains at every exit, so case (b) penalises them more than PB1. F1's pre-tax test-window total of +92.0% at 0.5% [D24], about +95.5% at 0.3%, becomes about +70.7% under (c), CAGR 11.5% [ARITH]. Its case (b) figure is UNSOURCED.

### 5.4 Ranking under each tax case (test window 2022-2026, net of 0.15% per side)

| Rank | (a) No tax | (b) Tax on each sale | (c) Tax deferred |
|---|---|---|---|
| By net return (direction from §4 note 3; gaps UNSOURCED except P1 vs P5) | **P1** (+26.7%) > P2 variants > P3 variants; P5 (0%) below P1 | **P1** (+19.8%) > P2-N > P2-T > P2-Q > P3 variants (fewer taxable sales rank higher); P4 last among invested | **P1** (+19.8%) > P2 > P3. Same order as (a), with gains compressed by 26% |
| By max drawdown | P5 (0%) > P1 (−66.7%) > mixes (expected deeper, §4 note 2). P4: UNSOURCED | same as (a) plus tax paid early (P4, Q/T variants) | same as (a); the tax hits only the end value |
| By owner effort (§6) | P5 = P1 = P2-N = P3-N > P2-T/P3-T > P2-Q/P3-Q > P4 | same | same |

**The tax case does not change the top choice.** P1 makes no sale before the end, so it is identical under (b) and (c). It has the best sourced test-window return of the invested candidates. Tax case (b) widens P1's lead over every rebalanced or timed variant. The magnitudes of the mix and P4 rows need FU-1. If FU-1 shows that a mix beats P1 on the in-sample window, that does not change PB1, which is set on simplicity and comparability as well as performance (§7).

## 6. Owner effort (G5)

| Candidate | Checks per year | Trade dates per year | Notes |
|---|---|---|---|
| P1 | 0 | 0 (one buy at start, one sale at end) | lowest possible |
| P2-N, P3-N | 0 | 0 | weights drift freely |
| P2-T, P3-T | 52 (weekly glance; monthly would be a variant) | rare: only after a ≥33-56% relative move (§5.2); count UNSOURCED | 2 legs per rebalance |
| P2-Q, P3-Q | 4 | 4 | 2 legs each, always |
| P4 | 52 | 2 per trigger cycle; count UNSOURCED | must also track the running peak and the shadow NAV. This is a timing rule, closer to an active strategy |
| P5 | 0 | 0 | — |

## 7. Recommendation

**Official benchmark PB1 = P1, 100% BTC buy-and-hold.** Reasons:
- **Comparability.** It is the benchmark DEV-021 to DEV-024 already used (DEV-024's F1, DEV-023's R1-R3), so past verdicts remain valid.
- **No ambiguity.** It has no weights, no rebalance trigger and no re-entry rule, so DEV-026/027 will compute it identically.
- **Tax-robust.** It is identical under cases (b) and (c) and taxes are paid only once, which makes it the hardest passive default for a trading strategy to beat after tax.
- **Lowest effort (G5)** of any invested candidate.
- **Best sourced.** Every P1 figure in this memo comes from checksummed repo data.
- **Weakness:** deep drawdowns (−81% in 2018, about −77% in 2021-22 and −66% in 2025-26 on a web source). This is exactly the room a G3-oriented strategy can exploit. The beat rule rewards a shallower drawdown only together with higher CAGR and Sharpe.

**Secondary benchmark PB2 = P2-T, BTC/ETH 70/30 with 10-point threshold rebalancing, checked each Monday at 00:00 UTC.** Reasons:
- It is the passive diversified default. A strategy holding altcoins should show it beats "just add ETH", not only "just hold BTC".
- A threshold rule triggers fewer taxable sales and fewer actions than quarterly rebalancing.
- 70/30 limits the drag from ETH's deeper drawdowns (−94/−79/−72% versus BTC's −81/−77/−66%).

**Not chosen:**
- **P3:** higher ETH exposure with deeper expected drawdowns.
- **P2-Q:** more tax events and effort for no sourced benefit.
- **P2-N:** drift makes the weights path-dependent.
- **P4:** a market-timing rule. The DEV-023 and DEV-024 timing filters (R1, F1) cut drawdowns but failed robustness, so it cannot serve as a passive default.
- **P5:** not a benchmark for G2. It defines "not investing".

The JSON holds the exact definitions of both benchmarks: data source, symbols, valuation time, cost model, tax cases, windows and metrics.

## 8. How a strategy must beat PB1

1. **All three together, versus PB1:**
   - net CAGR strictly higher;
   - Sharpe strictly higher;
   - max drawdown no deeper.
   All are computed with the JSON's cost model and metric formulas.
2. **Under every tax case.** Until the owner names a jurisdiction, (a), (b) and (c) must each pass. After that, the owner's case and (a) must pass.
3. **Periods.**
   - The strategy's pre-registered test window (historical default: 2022-01-03..2026-11-30).
   - Its forward window, if it has one. DEV-026/027 compute PB1 over exactly the same dates.
   - Robustness: Sharpe above PB1 in at least 3 of the calendar years of the test window (3 of 5 for 2022-2026), as in DEV-024.
   - Any bootstrap or Holm test the strategy pre-registered is applied versus PB1. This benchmark never lowers a pre-registered bar.
4. **Check against PB2.** The result versus PB2 is always reported. Beating PB1 while trailing PB2 on both net CAGR and Sharpe is labelled "not distinguishable from passive diversification" and needs owner review before any promotion.

**What "not investing" means.** It is P5: cash at a 0% return, with no cost, no tax, Sharpe 0 and max drawdown 0. It is reported next to every result.
- PB1 itself can lose to P5 in a window. BTC lost 65% in 2022 and about 34% in 2026 through November [D24].
- A strategy can beat PB1 in such a window while still losing money (net CAGR ≤ 0). It then counts toward G2 but loses to not investing. The report must say so plainly.
- A strategy that sits in cash still has to beat PB1 on all three criteria. Avoiding one bear year is not enough; this is exactly why F1 failed (§5.3).

## 9. Owner questions (non-blocking)

1. **Tax jurisdiction and rate.** Is the 26% flat rate right? Are crypto-to-crypto swaps and stablecoin conversions taxable? Can losses be carried forward, and for how long? Is there an annual exemption?
2. **Acceptable max drawdown.** Is there a hard limit, for example "never below −30%"? If so, a drawdown cap becomes a pass criterion in its own right, and PB1's −66% to −81% history means PB1 alone would fail it.
3. **Rebalance effort tolerance.** Is a weekly 1-minute check acceptable (PB2 as defined), or only monthly or quarterly checks? The JSON's check schedule would change to match.

## 10. Follow-ups (need computation, so not done here)

- **FU-1.** Compute P1-P5 and every variant (vol, max DD per episode, turnover, actions per year, CAGR and Sharpe under tax cases a/b/c) on the standard windows. Use the **already-verified** DEV-024 files: BTCUSDT and ETHUSDT, 2017-08..2026-11, 112 months each, all `matches_published=True` in `docs/dev-024-file-checksums.csv`. No download is needed. This requires a small runner, so it is a separate coding task. Results go under `docs/benchmarks/`.
- **FU-2.** Confirm the peak and trough dates of BTC's −81.2% (2018) and −76.6% (2021-22) drawdowns from the daily NAV.
- **FU-3.** Re-run tax cases (b) and (c) with the owner's real rules once known (owner question 1).

Guardrails: docs only (`docs/dev-025-passive-benchmark.md`, `docs/benchmarks/passive-default-v1.json`). No code, no download, no production change, no trading advice.
