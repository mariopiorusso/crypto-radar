# DEV-036 results: volatility-scaled BTC exposure (pre-registered)

**Verdict: FAIL.** The rule fails every pass check in both windows, at 0.2% and at 0.5%. In both windows it had a lower Sharpe than BTC hold and than a constant mix holding the same average amount of BTC. Its maximum drawdown was only 0.8% (deciding) and 3.7% (replication) shallower than the constant mix; the bar was 10%. Against the constant mix, the one-sided bootstrap p was 0.79 in the deciding window (needed < 0.05). The rule also does not beat PB1 under the DEV-025 beat rule.

All figures are simulated backtest results on reference prices, not real profit. Nothing here is a trade recommendation.

## What was tested (governed by `docs/prereg/dev-036-plan.json`)

- Plan PR-DEV036-v1, SHA-256 (LF-normalised) `33d8174d4606ca1e5260246edd4d55bc7d124855ff063831b6cbd8fb2b9d63e3`. It was committed in `0612dee`, after the metadata-only access check (`1ea5b56`) and before any return or volatility was computed. The engine and tests were committed in a separate commit before the first run. Each window was run once: deciding run in its own commit, replication run in the next. The plan was not changed (`change_log` is empty).
- **Rule (one, no variants):** exposure = min(1, M / V). V is the 30-day realised volatility of daily log returns. M is the median of V over the previous 365 days. The rest is cash at 0%. The rule decides every Monday 00:00 UTC using prices up to Sunday's close. It trades only if the target differs from the drifted current weight by at least 10 percentage points. Cost is 0.2% of the amount traded; 0.5% was also run.
- **Comparators:** BTC hold, and a constant mix. The constant mix holds the rule's own average exposure in that window (w̄), with the same weekly band, costs and start from cash.
- **Windows:** deciding 2012-07-02..2016-12-31 (no earlier task used this era); replication 2017-01-02..2026-11-30.
- **No lookahead:** each target uses only prices up to the Sunday close before the decision. A unit test perturbs every later price and checks that the target does not change.

## Data (AC-01)

| Item | Value |
|---|---|
| Source | Coin Metrics community API, `PriceUSD`, asset btc, 1d (keyless). Same family as the DEV-032 CSV. |
| File | `data/dev036/raw/coinmetrics_api_priceusd.json` (gitignored), 6,005 rows, 2010-07-18..2026-12-25, **no missing days**, no non-positive prices |
| SHA-256 | `821ab87d5fa1c1d6974e1edb6164e19e3b26f4f1fe73ac8f5e78202d7b0281e4` (pinned; the runner refuses any other file) |
| Cross-check | GitHub CSV `coinmetrics/data/csv/btc.csv` (SHA-256 `06495ff8…46c3`, same file as DEV-032): PriceUSD 2010-07-18..2026-05-23, no gaps. On 5,789 common days the two match within a relative 7.6e-6. |
| Licence | Coin Metrics, Inc, CC BY-NC 4.0 (LICENSE SHA-256 `197c6cdd…0732`); "without any warranty. You are using it at your own risk." Used here for non-commercial research with attribution. |
| Transfer | about 3 MB (well under 20 MB) |

Access record: `docs/dev-036-step1-access.json`.

## Headline results at 0.2% (decision cost)

### Deciding window 2012-07-02..2016-12-31

| | Rule | BTC hold | Constant mix (w̄ = 0.857) |
|---|---:|---:|---:|
| Net return | 3,568% | 14,493% | 10,779% |
| Sharpe (daily, √365) | **1.58** | 1.69 | 1.72 |
| Max drawdown | **−80.0%** | −84.5% | −80.6% |

| Check | Result |
|---|---|
| S1 Sharpe > hold | FAIL (1.58 vs 1.69) |
| S2 Sharpe > constant mix | FAIL (1.58 vs 1.72) |
| D1 drawdown ≥ 10% shallower than constant mix | FAIL (needed ≤ −72.6%; got −80.0%) |
| P1 bootstrap p vs constant mix < 0.05 | FAIL (p = 0.794; vs hold p = 0.758) |

### Replication window 2017-01-02..2026-11-30

| | Rule | BTC hold | Constant mix (w̄ = 0.881) |
|---|---:|---:|---:|
| Net return | 2,810% | 5,863% | 4,956% |
| Sharpe | **0.88** | 0.95 | 0.95 |
| Max drawdown | **−77.0%** | −83.8% | −80.0% |

The checks were S1 FAIL, S2 FAIL and D1 FAIL (needed ≤ −72.0%). Bootstrap p against the constant mix was 0.856 (reported only; not required in this window).

**At 0.5%:** the results are almost the same and every check still fails. Deciding: rule Sharpe 1.56, constant mix 1.72, p = 0.807. Replication: rule 0.87, constant mix 0.95, p = 0.889. The rule trades rarely, so the cost level barely matters.

## Exposure and turnover

| | Deciding | Replication |
|---|---:|---:|
| Average exposure (w̄) | 0.857 | 0.881 |
| Share of weeks with target < 1 | 41% | 47% |
| Lowest weekly target | 0.13 | 0.32 |
| Trades | 51 | 87 |
| Turnover (traded amount / NAV), per year | 2.61 | 1.76 |

## Per-year table (0.2%; year slices of the single window path)

| Year | Rule ret | Hold ret | Const ret | Rule Sh | Hold Sh | Const Sh | Rule MDD | Hold MDD | Const MDD | Avg exp | Turnover | Trades |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2012 (Jul–Dec) | 70.6% | 104.0% | 89.2% | 1.94 | 2.27 | 2.21 | −41.8% | −41.8% | −38.6% | 0.92 | 1.99 | 4 |
| 2013 | 2058.7% | 5286.0% | 4306.0% | 4.40 | 3.53 | 3.68 | −54.1% | −71.2% | −63.7% | 0.69 | 4.07 | 18 |
| 2014 | −58.4% | −56.0% | −52.1% | −0.92 | −0.76 | −0.79 | −63.2% | −66.1% | −62.3% | 0.94 | 1.63 | 7 |
| 2015 | 15.9% | 34.0% | 29.1% | 0.55 | 0.78 | 0.74 | −41.9% | −45.2% | −38.6% | 0.88 | 2.02 | 10 |
| 2016 | 106.3% | 125.5% | 111.4% | 1.90 | 1.88 | 1.88 | −29.3% | −31.3% | −29.3% | 0.89 | 2.01 | 12 |
| 2017 | 670.8% | 1293.2% | 1080.0% | 3.21 | 3.29 | 3.27 | −29.2% | −35.8% | −34.2% | 0.71 | 4.98 | 18 |
| 2018 | −67.7% | −73.5% | −68.5% | −1.28 | −1.18 | −1.20 | −74.5% | −81.4% | −77.2% | 0.90 | 1.04 | 7 |
| 2019 | 95.1% | 94.4% | 83.6% | 1.38 | 1.29 | 1.24 | −43.5% | −48.6% | −46.9% | 0.90 | 2.01 | 11 |
| 2020 | 205.7% | 304.9% | 282.3% | 2.04 | 2.29 | 2.30 | −52.1% | −52.1% | −49.8% | 0.91 | 1.38 | 5 |
| 2021 | 51.8% | 59.7% | 53.2% | 0.98 | 0.99 | 0.95 | −45.3% | −53.1% | −50.3% | 0.82 | 1.34 | 10 |
| 2022 | −65.2% | −64.4% | −59.8% | −1.44 | −1.29 | −1.33 | −67.2% | −66.9% | −62.2% | 0.92 | 1.78 | 8 |
| 2023 | 153.5% | 155.5% | 127.9% | 2.37 | 2.36 | 2.33 | −20.0% | −20.0% | −18.0% | 0.98 | 0.69 | 5 |
| 2024 | 117.5% | 121.2% | 111.8% | 1.92 | 1.76 | 1.74 | −22.1% | −26.3% | −25.1% | 0.86 | 2.16 | 10 |
| 2025 | −4.9% | −6.3% | −6.1% | 0.06 | 0.05 | 0.05 | −29.8% | −32.1% | −31.2% | 0.92 | 0.39 | 3 |
| 2026 (Jan–Nov) | −29.2% | −31.9% | −30.7% | −0.75 | −0.72 | −0.74 | −36.4% | −39.7% | −38.3% | 0.90 | 1.70 | 10 |

How to read it:

- BTC volatility spikes often came during rallies (2013, 2017, 2020). The rule cut exposure then and missed much of the upside: in 2013 it held 0.69 on average and earned 2,059% against the constant mix's 4,306%.
- In crashes (2014, 2018, 2022) volatility rose only after the fall had started. Weekly decisions then cut exposure late; in the 2014 and 2022 years the rule lost more than the constant mix.
- In calmer years (2016, 2019, 2023–2026) the rule was close to the constant mix, a little better on drawdown. Those gains are small and do not make up for the rally years.

## DEV-025 beat rule vs PB1 (reported; does not change the verdict)

PB1 here is BTC hold priced with Coin Metrics PriceUSD, at 0.15% per side on entry and exit. Binance klines do not exist before 2017-08, so they could not be used. Tax case a only, so this result is provisional.

| Window (0.2%) | Rule CAGR | PB1 CAGR | Rule Sharpe (weekly) | PB1 Sharpe | Rule MDD | PB1 MDD | Years Sharpe > PB1 | Beats PB1 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Deciding | 122.5% | 202.5% | 1.44 | 1.57 | −80.0% | −84.5% | 2 of 4 (needed 3) | **No** (only the drawdown check passes) |
| Replication | 40.5% | 51.0% | 0.88 | 0.95 | −77.0% | −83.8% | 3 of 10 (needed 6) | **No** (only the drawdown check passes) |

The same holds at 0.5%. The rule would pass the literal "at least 3 years" count in the replication window, but checks (a) and (b) fail regardless. P5 (cash): net 0, Sharpe 0, max drawdown 0.

## Caveats

- **Early prices are fragile.** BTC prices in 2010–2016 came from thin, fragile exchanges: Mt. Gox until its February 2014 collapse, then Bitstamp, BTC-e, Bitfinex and others. Those venues had outages, withdrawal freezes and different prices from each other. A reference price from that era is not a price at which size could have been traded. Real costs then were probably above 0.2% or 0.5%, so the deciding window is weaker evidence than its numbers suggest. Here, the rule fails even on these favourable assumptions.
- The constant-mix weight w̄ is the rule's realised average exposure, so it is known only after the fact. That is the task's purpose for it: it controls for "holding less BTC". It is not a tradable rule.
- PriceUSD is a Coin Metrics reference rate. The API and CSV vintages agree, but vintage agreement does not prove the history is point-in-time.
- This is one rule with fixed parameters. The FAIL says nothing about other volatility windows, other caps or daily rebalancing. Testing those on these same windows now would be data-mining.

## Ranked next-step proposal

1. **Stop adding price-only "capital protection" overlays on BTC as a G3 avenue (recommended).** DEV-023 (R1–R3) and DEV-032 (R4) failed their pre-registered tests. DEV-033 found scanner alerts add nothing to recent volatility. DEV-036 now shows that the plain volatility rule itself, on an era no task had used and replicated on 2017–2026, does not beat simply holding less BTC. Its slightly shallower drawdown comes from lower exposure, not from timing. If the owner wants lower drawdown, a constant lower BTC weight (or PB2-style diversification) already gives it, without rule risk. Cost: none (a decision only).
2. **If volatility rules are kept on the list, pre-register a reversed-question check only on an untouched holdout.** The asymmetry above suggests a separate test: does vol targeting help only in downside-vol regimes (e.g. a downside semi-volatility version)? It would need a new plan and its deciding window must be data no task has used. Only the 2026-12 onward forward window is left (about 3 months to 2027-02), so this would be a slow forward test. Cost: small, but slow.
3. **Move research effort to sources not yet exhausted.** Candidates are non-price data with real point-in-time history, ranked in `docs/p03-alternative-signals-ranking.md`, or cost and tax work on PB1/PB2 (DEV-025 FU-1). Either is more likely to change a decision than another BTC overlay. Cost: one small worker run each.

## Files

- `docs/prereg/dev-036-plan.json` and `docs/prereg/dev-036-plan.sha256`: frozen plan.
- `docs/dev-036-step1-access.json`: source metadata, hashes, gaps, licence.
- `docs/dev-036-deciding-results.json` and `docs/dev-036-replication-results.json`: full run outputs, including the trade lists.
- `docs/dev-036-results.json`: summary with verdict, per-year table, exposure, turnover and beat rule.
- `research/vol_scaling/` (`fetch.py`, `core.py`, `run.py`, `report.py`) and `tests/test_dev036_vol_scaling.py`.
