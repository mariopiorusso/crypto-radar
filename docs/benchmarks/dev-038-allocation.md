# DEV-038: BTC and ETH allocation table (drawdown, cost, tax)

**Date:** 2026-12-27. This is a descriptive research table (DEV-025 FU-1 and FU-2). It is **not a strategy test, not a recommendation of any weight and not investment advice.**
Plan: `docs/prereg/dev-038-plan.json` (PR-DEV038-v1), SHA-256 `021d8f1f1b4e0a848c37da96fb2ce247e7aaff2fc769627358bf17249d45f443`, committed in 8d129de before any figure was computed. Machine-readable results: `docs/benchmarks/dev-038-allocation.json`.

## The answer in plain language

- **The drawdown limit drives the crypto share far more than the BTC/ETH split does.**
  - **2018-2021 and 2018-2026:** the largest share that stayed within the limit was **10% within a 20% fall, 20% within 30%, and 30% within 40%**. That holds for BTC alone and for 70/30. For 50/50 the 40% limit allows only 20%.
  - **2022-2026:** the shares were higher for all three splits: **20%, 30% and 50%**.
  - All the rest is cash at 0%, rebalanced monthly. Everything is after a 0.15% cost per side.
- **At a similar worst drawdown, ETH helped in one window and hurt in the other. Over the full span it made almost no difference.** Figures are CAGR after cost under tax cases a / b / c, at the largest share within a 30% drawdown:
  - **2018-2021:**
    - BTC-only 20%: DD −24.8%, 11.3% / 8.6% / 8.7%, Sharpe 0.80.
    - 70/30 at 20%: DD −26.4%, 13.7% / 10.4% / 10.6%, Sharpe 0.89.
    - 50/50 at 20%: DD −29.5%, 15.1% / 11.4% / 11.8%, Sharpe 0.92.
  - **2022-2026:**
    - BTC-only 30%: DD −25.3%, 4.4% / 3.4% / 3.3%, Sharpe 0.37.
    - 70/30 at 30%: DD −24.2%, 3.3% / 2.4% / 2.5%, Sharpe 0.29.
    - 50/50 at 30%: DD −24.7%, 2.5% / 1.7% / 1.9%, Sharpe 0.23.
  - **2018-2026:**
    - BTC-only 20%: DD −24.8%, 6.8% / 5.2% / 5.4%, Sharpe 0.58.
    - 70/30 at 20%: DD −26.4%, 7.4% / 5.6% / 5.9%, Sharpe 0.60.
    - 50/50 at 20%: DD −29.5%, 7.8% / 5.9% / 6.2%, Sharpe 0.59.
  - Over the full span the ETH mixes earned slightly more, but with a slightly deeper drawdown at the same share. Their Sharpe was within 0.02 of BTC-only. The whole advantage comes from 2018-2021; in 2022-2026 any ETH lowered both return and Sharpe.
- **Fully invested (Table A), BTC alone fell the least.** P1's worst drawdown was −81.2% (2018), against −83.7% to −88.1% for the BTC/ETH mixes. In 2022-2026, P1 returned 4.8% a year (3.6% after tax). The 70/30 mixes returned about 0%, and the 50/50 mixes lost about 3.4-4.5% a year.
- **Tax matters more than trading cost.** At the 26% placeholder rate, tax takes roughly a quarter of the gain under case b or c:
  - For buy-and-hold, cases b and c are identical.
  - For the passive mixes, case b (tax on each sale) and case c (tax deferred to the end) differ by at most 0.9 CAGR points in any window (the largest gap is 50/50 with cash in 2018-2021). Costs and turnover are small.
- **The P4 drawdown rule (reference variant only) did not cap the drawdown near 30%.**
  - In 2018 it exited and re-entered four times. Its running peak resets at each re-entry, so the losses added up to a −76.5% drawdown from the January 2018 peak.
  - It cut the 2022-2026 drawdown to −55.6%, but takes 1.4-3.8 actions a year. This is a timing rule, not a passive default, and it is not tested further here.
- **Caveats.**
  - These are **simulations on one historical path**. **Future drawdowns can be deeper** than any shown here: a share that stayed within a limit in this history may not stay within it again.
  - **ETH's history is short.** Binance ETHUSDT starts in 2017-08, which covers one full ETH bear market before 2022.
  - **The 26% tax rate is a placeholder**, not any country's law. The runner takes `--tax-rate`, so the owner's real rate can be applied without code changes. Rules other than a flat rate need a small code change (FU-3).
  - Cash earns 0%. USDT is treated as 1 USD.

## Data and checks (AC-01)

- **Input files:** BTCUSDT and ETHUSDT daily klines, 2017-08..2026-11, 112 + 112 monthly zips (473,665 bytes).
  - Copied read-only from the DEV-024 worker workspace into gitignored `data/dev038/raw/`.
  - **All 224 match bytes and SHA-256 in `docs/dev-024-file-checksums.csv`.** `python -m research.allocation.data` checks this, and the runner refuses to run on any mismatch.
  - No download was needed.
  - 3,393 daily closes per symbol (2017-08-17..2026-11-30). **No missing day in any window**, so no close was carried forward.
- **Order of work:**
  1. Checksums (no figure computed).
  2. Plan JSON and its SHA-256, committed in 8d129de.
  3. Engine and synthetic tests (74d01aa).
  4. Runner (real data first used after this commit).
  5. Results (2498c65).
  - The runner refuses to run if the plan bytes differ from `docs/prereg/dev-038-plan.sha256`.
- **`docs/benchmarks/passive-default-v1.json` is unchanged** (no diff against main).
- **Definitions come unchanged from passive-default-v1:**
  - 0.15% cost per side on every trade, including the entry and the final sale.
  - Tax cases a/b/c with average-cost basis, loss carry-forward in case b and a 26% placeholder rate.
  - CAGR on calendar days.
  - Volatility and Sharpe from weekly Sunday-close returns ×√52.
  - Max drawdown on daily NAV.
  - The three standard windows.
- **Interpretations fixed in the plan before computing:**
  - **Entry:** at the close of the day before the window start. **Exit:** at the close of the last day.
  - **Case b rebalances:** solved so that weights hit their targets after that day's cost and tax.
  - **Path metrics:** computed on the pre-tax path.
  - **Actions per year:** exclude the entry and the final sale.
  - **Turnover:** shown in total and rebalance-only.
  - **P4:** its running peak is the daily NAV maximum since entry or re-entry.

## FU-2: BTC drawdown dates (confirmed from daily closes)

| Episode | Peak (close) | Trough (close) | Depth |
|---|---|---|---|
| 2018, running max from the window entry 2017-12-31 | 2018-01-06 ($17,069.79) | 2018-12-15 ($3,211.72) | **−81.2%** |
| 2018, from the all-time high in the data | 2017-12-16 ($19,102.66) | 2018-12-15 ($3,211.72) | −83.2% |
| 2021-22 | 2021-11-08 ($67,525.83) | 2022-11-21 ($15,781.29) | **−76.6%** |

- DEV-025's −81.2% is the 2018 decline measured from the first peak **inside** the 2018-2021 window.
  - Measured from BTC's December 2017 high, it is −83.2%.
- DEV-025's inferred attribution of −76.6% to the Nov-2021 → Nov-2022 decline is **confirmed**.
- In the 2022-01-03 test window, P1's worst drawdown is −66.7% (2022-03-29 → 2022-11-21). The 2021-11-08 peak falls before the window starts.

## P1 reconciliation with DEV-024 and DEV-025 (AC-04)

| | DEV-038 P1 (0.15%/side, benchmark window) | DEV-024 BTC_BH 0.2% / 0.5% round trip | DEV-025 memo (interpolated 0.30%) |
|---|---|---|---|
| 2018-21 net total, case a | **+235.9%** (CAGR 35.4%) | +269.8% / +269.3% (CAGR 38.8% / 38.7%) | +269.6% (CAGR 38.7%) |
| 2018-21 after tax (c) | +174.6% (CAGR 28.7%) | n/a | +199.5% (CAGR 31.6%) |
| 2022-26 net total, case a | **+25.7%** (CAGR 4.8%) | +26.8% / +26.6% (CAGR 5.0% / 4.9%) | +26.7% (CAGR 4.9%) |
| 2022-26 after tax (c) | +19.0% (CAGR 3.6%) | n/a | +19.8% (CAGR 3.7%) |
| Vol / Sharpe 2018-21 | 76.1% / 0.82 | 76.1% / 0.82 | 76.1% / 0.82 |
| Vol / Sharpe 2022-26 | 49.1% / 0.34 | 49.1% / 0.34 | 49.1% / 0.34 |
| Max DD 2018-21 / 2022-26 | −81.2% / −66.7% | −81.2% / −66.7% | −81.2% / −66.7% |

- **Volatility and Sharpe match DEV-024 to the displayed precision** (e.g. 0.76088 vs 0.76082 volatility for 2018-21); **max drawdown matches exactly.**
- **The return gap has two causes, both from conventions, not errors:**
  1. **End date.**
     - DEV-024 measured only complete weeks: its NAV stops at the Monday 00:00 of the last full week, i.e. the close of 2021-12-26 and of 2026-11-29.
     - passive-default-v1 ends at the window's last close (2021-12-31 and 2026-11-30).
     - BTC fell from $50,775.49 (2021-12-26) to $46,216.93 (2021-12-31), −9.0%. That alone lowers the 2018-21 total from about +270% to about +236%.
     - The test window loses 0.7% from 11-29 to 11-30.
  2. **Final sale.** DEV-024 charged the entry cost but no final sale; passive-default-v1 charges both.
- **Check:** at DEV-024's end date, with the entry cost only, BTC's price ratio gives exactly **+269.6%** at 0.15%. That is the DEV-025 figure (tested in `tests/test_dev038_allocation.py`).
- **Consequence:** DEV-025's after-tax figures (+199.5%, +19.8%) carry the same end-date convention. On the passive-default-v1 window, the case b/c figures are +174.6% and +19.0%.
- **Turnover:** P1's "total" turnover (50%/yr for 2018-21) is only the entry and the final sale (200% over 4 years). Its rebalance turnover and actions are 0, as passive-default-v1 expects.

## Reading the tables

- **Columns:**
  - CAGR a / b / c are after all costs under tax case a (none), b (tax on each sale) and c (tax deferred to the end).
  - Volatility, Sharpe, worst drawdown, worst 12 months and turnover come from the pre-tax path, as the plan specifies. The case-b drawdown is in the JSON.
  - "Turnover/yr total (rebal.)" counts entry and final sale in the first number and only rebalances in the bracket.
  - "Actions/yr" counts rebalance dates (exits and re-entries for P4).
- **Table B:** with monthly rebalancing, every mix with cash or with two coins trades at nearly every month end (11.8-11.9 actions/yr). The BTC-only 100% row has no action at all.
- **Why 2022-2026 allows larger shares:** BTC's worst fall in that window (−66.7%) was shallower than in 2018 (−81.2%). The mixes' drawdowns were almost the same as BTC's at equal share in that window (about −25% at 30%), because ETH and BTC fell together in 2022. ETH then recovered less.
- **P2-N and P3-N:** in 2022-2026 their drawdown "peak" is the entry day. They never got back above their starting value net of entry cost before the 2022 trough.

## Full tables (AC-02, AC-03)

Generated by `python -m research.allocation.report --out <file>` from the JSON.

#### Table A, in_sample_2018_2021 (2018-01-01..2021-12-31)

| Id | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 | 35.4% | 28.7% | 28.7% | 76.1% | 0.82 | -81.2% | 2018-01-06 → 2018-12-15 | -77.8% (2019-01-05) | 50% (0%) | 0.00 |
| P2-N | 40.1% | 32.8% | 32.8% | 78.8% | 0.87 | -84.7% | 2018-01-13 → 2018-12-15 | -82.7% (2019-01-13) | 50% (0%) | 0.00 |
| P2-Q | 44.1% | 36.0% | 36.3% | 79.9% | 0.90 | -84.5% | 2018-01-13 → 2018-12-15 | -82.1% (2019-01-13) | 85% (35%) | 3.75 |
| P2-T | 46.9% | 38.5% | 38.8% | 79.7% | 0.93 | -83.7% | 2018-01-13 → 2018-12-15 | -81.1% (2019-01-13) | 88% (38%) | 1.75 |
| P3-N | 43.0% | 35.3% | 35.3% | 83.0% | 0.89 | -88.1% | 2018-01-13 → 2018-12-15 | -86.0% (2019-01-13) | 50% (0%) | 0.00 |
| P3-Q | 47.9% | 39.3% | 39.6% | 85.0% | 0.93 | -87.9% | 2018-01-13 → 2018-12-15 | -85.4% (2019-01-13) | 92% (42%) | 3.75 |
| P3-T | 50.3% | 41.4% | 41.7% | 84.8% | 0.95 | -87.4% | 2018-01-13 → 2018-12-15 | -84.6% (2019-01-13) | 96% (46%) | 2.00 |
| P4 | 23.2% | 17.9% | 18.4% | 67.1% | 0.65 | -76.5% | 2018-01-06 → 2019-02-07 | -73.8% (2019-01-05) | 400% (375%) | 3.75 |
| P5 | 0.0% | 0.0% | 0.0% | 0.0% | 0.00 | 0.0% | 2017-12-31 → 2017-12-31 | 0.0% (2018-12-31) | 0% (0%) | 0.00 |

#### Table A, test_2022_2026 (2022-01-03..2026-11-30)

| Id | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 | 4.8% | 3.6% | 3.6% | 49.1% | 0.34 | -66.7% | 2022-03-29 → 2022-11-21 | -64.7% (2023-01-02) | 41% (0%) | 0.00 |
| P2-N | 0.2% | 0.1% | 0.1% | 50.5% | 0.26 | -68.0% | 2022-01-02 → 2022-11-21 | -65.8% (2023-01-02) | 41% (0%) | 0.00 |
| P2-Q | 0.1% | -0.3% | 0.1% | 52.1% | 0.26 | -67.6% | 2022-01-02 → 2022-11-21 | -65.4% (2023-01-02) | 66% (25%) | 3.87 |
| P2-T | 0.2% | -0.5% | 0.1% | 51.6% | 0.26 | -68.0% | 2022-01-02 → 2022-11-21 | -65.8% (2023-01-02) | 53% (13%) | 0.61 |
| P3-N | -3.4% | -3.4% | -3.4% | 52.4% | 0.20 | -68.9% | 2022-01-02 → 2022-11-21 | -66.5% (2023-01-02) | 41% (0%) | 0.00 |
| P3-Q | -3.8% | -4.1% | -3.8% | 55.4% | 0.21 | -68.5% | 2022-01-02 → 2022-11-21 | -66.0% (2023-01-02) | 71% (31%) | 3.87 |
| P3-T | -3.9% | -4.5% | -3.9% | 55.0% | 0.20 | -68.9% | 2022-01-02 → 2022-11-21 | -66.5% (2023-01-02) | 59% (18%) | 0.81 |
| P4 | 7.0% | 4.1% | 5.3% | 44.8% | 0.37 | -55.6% | 2022-03-29 → 2023-03-10 | -53.8% (2023-01-02) | 163% (143%) | 1.43 |
| P5 | 0.0% | 0.0% | 0.0% | 0.0% | 0.00 | 0.0% | 2022-01-02 → 2022-01-02 | 0.0% (2023-01-02) | 0% (0%) | 0.00 |

#### Table A, full_2018_2026 (2018-01-01..2026-11-30)

| Id | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 | 17.9% | 15.0% | 15.0% | 62.6% | 0.58 | -81.2% | 2018-01-06 → 2018-12-15 | -77.8% (2019-01-05) | 22% (0%) | 0.00 |
| P2-N | 15.8% | 13.1% | 13.1% | 65.1% | 0.56 | -84.7% | 2018-01-13 → 2018-12-15 | -82.7% (2019-01-13) | 22% (0%) | 0.00 |
| P2-Q | 18.3% | 15.5% | 15.3% | 66.1% | 0.59 | -84.5% | 2018-01-13 → 2018-12-15 | -82.1% (2019-01-13) | 53% (30%) | 3.93 |
| P2-T | 19.2% | 16.4% | 16.2% | 65.9% | 0.60 | -83.7% | 2018-01-13 → 2018-12-15 | -81.1% (2019-01-13) | 47% (24%) | 1.12 |
| P3-N | 14.3% | 11.8% | 11.8% | 68.5% | 0.55 | -88.1% | 2018-01-13 → 2018-12-15 | -86.0% (2019-01-13) | 22% (0%) | 0.00 |
| P3-Q | 17.2% | 14.7% | 14.3% | 70.3% | 0.58 | -87.9% | 2018-01-13 → 2018-12-15 | -85.4% (2019-01-13) | 59% (36%) | 3.93 |
| P3-T | 17.7% | 15.3% | 14.8% | 69.9% | 0.59 | -87.4% | 2018-01-13 → 2018-12-15 | -84.6% (2019-01-13) | 53% (30%) | 1.35 |
| P4 | 14.1% | 10.2% | 11.6% | 54.9% | 0.52 | -76.5% | 2018-01-06 → 2019-02-07 | -73.8% (2019-01-05) | 269% (258%) | 2.58 |
| P5 | 0.0% | 0.0% | 0.0% | 0.0% | 0.00 | 0.0% | 2017-12-31 → 2017-12-31 | 0.0% (2018-12-31) | 0% (0%) | 0.00 |

#### Table B, in_sample_2018_2021, BTC/ETH split 100/0 (rest cash at 0%, monthly rebalance)

| Crypto share | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| 10% | 5.9% | 4.4% | 4.4% | 7.8% | 0.79 | -13.0% | 2018-01-06 → 2018-12-15 | -11.7% (2019-01-05) | 24% (20%) | 11.8 |
| 20% | 11.3% | 8.6% | 8.7% | 15.5% | 0.80 | -24.8% | 2018-01-06 → 2018-12-15 | -22.5% (2019-01-05) | 44% (34%) | 11.8 |
| 30% | 16.4% | 12.6% | 12.8% | 23.2% | 0.80 | -35.3% | 2018-01-06 → 2018-12-15 | -32.3% (2019-01-05) | 59% (45%) | 11.8 |
| 40% | 21.0% | 16.3% | 16.6% | 30.8% | 0.80 | -44.7% | 2018-01-06 → 2018-12-15 | -41.1% (2019-01-05) | 70% (51%) | 11.8 |
| 50% | 25.1% | 19.7% | 20.0% | 38.3% | 0.81 | -53.0% | 2018-01-06 → 2018-12-15 | -49.1% (2019-01-05) | 76% (53%) | 11.8 |
| 60% | 28.5% | 22.7% | 22.9% | 45.9% | 0.81 | -60.3% | 2018-01-06 → 2018-12-15 | -56.3% (2019-01-05) | 79% (50%) | 11.8 |
| 70% | 31.3% | 25.2% | 25.2% | 53.4% | 0.81 | -66.7% | 2018-01-06 → 2018-12-15 | -62.7% (2019-01-05) | 78% (44%) | 11.8 |
| 80% | 33.4% | 27.1% | 27.0% | 60.9% | 0.81 | -72.2% | 2018-01-06 → 2018-12-15 | -68.4% (2019-01-05) | 72% (33%) | 11.8 |
| 90% | 34.8% | 28.3% | 28.2% | 68.5% | 0.82 | -77.0% | 2018-01-06 → 2018-12-15 | -73.4% (2019-01-05) | 63% (19%) | 11.8 |
| 100% | 35.4% | 28.7% | 28.7% | 76.1% | 0.82 | -81.2% | 2018-01-06 → 2018-12-15 | -77.8% (2019-01-05) | 50% (0%) | 0.0 |

#### Table B, in_sample_2018_2021, BTC/ETH split 70/30 (rest cash at 0%, monthly rebalance)

| Crypto share | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| 10% | 7.0% | 5.2% | 5.3% | 8.3% | 0.89 | -14.0% | 2018-01-13 → 2018-12-15 | -12.8% (2019-01-13) | 27% (22%) | 11.8 |
| 20% | 13.7% | 10.4% | 10.6% | 16.4% | 0.89 | -26.4% | 2018-01-13 → 2018-12-15 | -24.4% (2019-01-13) | 49% (40%) | 11.8 |
| 30% | 20.1% | 15.4% | 15.8% | 24.5% | 0.90 | -37.5% | 2018-01-13 → 2018-12-15 | -34.9% (2019-01-13) | 67% (53%) | 11.8 |
| 40% | 26.0% | 20.1% | 20.7% | 32.5% | 0.90 | -47.2% | 2018-01-13 → 2018-12-15 | -44.2% (2019-01-13) | 81% (62%) | 11.8 |
| 50% | 31.4% | 24.6% | 25.3% | 40.4% | 0.91 | -55.7% | 2018-01-13 → 2018-12-15 | -52.5% (2019-01-13) | 92% (68%) | 11.8 |
| 60% | 36.2% | 28.7% | 29.4% | 48.4% | 0.91 | -63.1% | 2018-01-13 → 2018-12-15 | -59.8% (2019-01-13) | 100% (72%) | 11.8 |
| 70% | 40.3% | 32.3% | 33.0% | 56.3% | 0.92 | -69.6% | 2018-01-13 → 2018-12-15 | -66.3% (2019-01-13) | 107% (73%) | 11.8 |
| 80% | 43.7% | 35.3% | 36.0% | 64.2% | 0.92 | -75.1% | 2018-01-13 → 2018-12-15 | -71.9% (2019-01-13) | 114% (75%) | 11.8 |
| 90% | 46.3% | 37.6% | 38.2% | 72.1% | 0.93 | -79.8% | 2018-01-13 → 2018-12-15 | -76.8% (2019-01-13) | 122% (78%) | 11.8 |
| 100% | 48.0% | 39.2% | 39.7% | 80.0% | 0.93 | -83.7% | 2018-01-13 → 2018-12-15 | -81.0% (2019-01-13) | 137% (87%) | 11.8 |

#### Table B, in_sample_2018_2021, BTC/ETH split 50/50 (rest cash at 0%, monthly rebalance)

| Crypto share | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| 10% | 7.7% | 5.8% | 5.9% | 8.8% | 0.91 | -15.7% | 2018-01-13 → 2018-12-15 | -14.3% (2019-01-13) | 28% (24%) | 11.8 |
| 20% | 15.1% | 11.4% | 11.8% | 17.5% | 0.92 | -29.5% | 2018-01-13 → 2018-12-15 | -26.9% (2019-01-13) | 52% (43%) | 11.8 |
| 30% | 22.2% | 17.0% | 17.6% | 26.2% | 0.92 | -41.4% | 2018-01-13 → 2018-12-15 | -38.1% (2019-01-13) | 71% (57%) | 11.8 |
| 40% | 28.8% | 22.3% | 23.1% | 34.7% | 0.93 | -51.6% | 2018-01-13 → 2018-12-15 | -47.9% (2019-01-13) | 86% (67%) | 11.8 |
| 50% | 34.7% | 27.3% | 28.2% | 43.1% | 0.94 | -60.4% | 2018-01-13 → 2018-12-15 | -56.5% (2019-01-13) | 98% (75%) | 11.8 |
| 60% | 40.0% | 31.8% | 32.7% | 51.6% | 0.94 | -67.8% | 2018-01-13 → 2018-12-15 | -64.0% (2019-01-13) | 108% (80%) | 11.8 |
| 70% | 44.5% | 35.8% | 36.7% | 59.9% | 0.95 | -74.1% | 2018-01-13 → 2018-12-15 | -70.4% (2019-01-13) | 118% (84%) | 11.8 |
| 80% | 48.1% | 39.0% | 39.8% | 68.3% | 0.95 | -79.4% | 2018-01-13 → 2018-12-15 | -75.9% (2019-01-13) | 127% (87%) | 11.8 |
| 90% | 50.8% | 41.4% | 42.2% | 76.7% | 0.96 | -83.8% | 2018-01-13 → 2018-12-15 | -80.6% (2019-01-13) | 138% (93%) | 11.8 |
| 100% | 52.4% | 42.9% | 43.6% | 85.1% | 0.96 | -87.4% | 2018-01-13 → 2018-12-15 | -84.6% (2019-01-13) | 151% (101%) | 11.8 |

#### Table B, test_2022_2026, BTC/ETH split 100/0 (rest cash at 0%, monthly rebalance)

| Crypto share | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| 10% | 1.7% | 1.3% | 1.3% | 4.9% | 0.38 | -9.0% | 2022-03-29 → 2022-11-21 | -8.3% (2023-01-02) | 16% (13%) | 11.8 |
| 20% | 3.2% | 2.4% | 2.4% | 9.8% | 0.37 | -17.4% | 2022-03-29 → 2022-11-21 | -16.2% (2023-01-02) | 30% (22%) | 11.8 |
| 30% | 4.4% | 3.4% | 3.3% | 14.7% | 0.37 | -25.3% | 2022-03-29 → 2022-11-21 | -23.7% (2023-01-02) | 40% (29%) | 11.8 |
| 40% | 5.3% | 4.2% | 4.0% | 19.6% | 0.36 | -32.6% | 2022-03-29 → 2022-11-21 | -30.8% (2023-01-02) | 48% (33%) | 11.8 |
| 50% | 6.0% | 4.7% | 4.5% | 24.5% | 0.36 | -39.4% | 2022-03-29 → 2022-11-21 | -37.4% (2023-01-02) | 54% (35%) | 11.8 |
| 60% | 6.3% | 5.0% | 4.8% | 29.4% | 0.36 | -45.8% | 2022-03-29 → 2022-11-21 | -43.7% (2023-01-02) | 56% (33%) | 11.8 |
| 70% | 6.4% | 5.1% | 4.9% | 34.3% | 0.35 | -51.7% | 2022-03-29 → 2022-11-21 | -49.5% (2023-01-02) | 56% (29%) | 11.8 |
| 80% | 6.1% | 4.9% | 4.7% | 39.2% | 0.35 | -57.1% | 2022-03-29 → 2022-11-21 | -55.0% (2023-01-02) | 54% (22%) | 11.8 |
| 90% | 5.6% | 4.4% | 4.3% | 44.1% | 0.35 | -62.1% | 2022-03-29 → 2022-11-21 | -60.1% (2023-01-02) | 49% (13%) | 11.8 |
| 100% | 4.8% | 3.6% | 3.6% | 49.1% | 0.34 | -66.7% | 2022-03-29 → 2022-11-21 | -64.7% (2023-01-02) | 41% (0%) | 0.0 |

#### Table B, test_2022_2026, BTC/ETH split 70/30 (rest cash at 0%, monthly rebalance)

| Crypto share | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| 10% | 1.4% | 1.0% | 1.1% | 5.2% | 0.30 | -8.4% | 2022-03-29 → 2022-11-21 | -8.0% (2023-01-02) | 18% (14%) | 11.8 |
| 20% | 2.5% | 1.8% | 1.9% | 10.4% | 0.29 | -16.5% | 2022-03-29 → 2022-11-21 | -15.6% (2023-01-02) | 32% (25%) | 11.8 |
| 30% | 3.3% | 2.4% | 2.5% | 15.6% | 0.29 | -24.2% | 2022-01-02 → 2022-11-21 | -23.0% (2023-01-02) | 44% (33%) | 11.8 |
| 40% | 3.8% | 2.8% | 2.8% | 20.8% | 0.28 | -31.6% | 2022-01-02 → 2022-11-21 | -30.1% (2023-01-02) | 53% (38%) | 11.8 |
| 50% | 3.9% | 2.9% | 2.9% | 26.0% | 0.28 | -38.6% | 2022-01-02 → 2022-11-21 | -36.9% (2023-01-02) | 60% (41%) | 11.8 |
| 60% | 3.7% | 2.8% | 2.8% | 31.2% | 0.27 | -45.2% | 2022-01-02 → 2022-11-21 | -43.3% (2023-01-02) | 65% (42%) | 11.8 |
| 70% | 3.2% | 2.4% | 2.4% | 36.4% | 0.27 | -51.4% | 2022-01-02 → 2022-11-21 | -49.3% (2023-01-02) | 68% (41%) | 11.8 |
| 80% | 2.3% | 1.7% | 1.8% | 41.6% | 0.26 | -57.1% | 2022-01-02 → 2022-11-21 | -55.0% (2023-01-02) | 71% (40%) | 11.8 |
| 90% | 1.2% | 0.6% | 0.9% | 46.8% | 0.26 | -62.5% | 2022-01-02 → 2022-11-21 | -60.3% (2023-01-02) | 75% (39%) | 11.8 |
| 100% | -0.4% | -0.9% | -0.4% | 52.1% | 0.25 | -67.4% | 2022-01-02 → 2022-11-21 | -65.2% (2023-01-02) | 82% (42%) | 11.8 |

#### Table B, test_2022_2026, BTC/ETH split 50/50 (rest cash at 0%, monthly rebalance)

| Crypto share | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| 10% | 1.2% | 0.8% | 0.9% | 5.5% | 0.24 | -8.7% | 2022-01-02 → 2022-06-18 | -7.7% (2023-01-02) | 18% (15%) | 11.8 |
| 20% | 2.0% | 1.4% | 1.5% | 11.1% | 0.24 | -16.9% | 2022-01-02 → 2022-06-18 | -15.3% (2023-01-02) | 34% (27%) | 11.8 |
| 30% | 2.5% | 1.7% | 1.9% | 16.6% | 0.23 | -24.7% | 2022-01-02 → 2022-06-18 | -22.7% (2023-01-02) | 46% (35%) | 11.8 |
| 40% | 2.6% | 1.8% | 2.0% | 22.1% | 0.23 | -32.1% | 2022-01-02 → 2022-06-18 | -29.8% (2023-01-02) | 56% (41%) | 11.8 |
| 50% | 2.4% | 1.5% | 1.8% | 27.6% | 0.22 | -39.0% | 2022-01-02 → 2022-06-18 | -36.7% (2023-01-02) | 64% (45%) | 11.8 |
| 60% | 1.7% | 1.0% | 1.3% | 33.2% | 0.22 | -45.5% | 2022-01-02 → 2022-06-18 | -43.2% (2023-01-02) | 70% (47%) | 11.8 |
| 70% | 0.7% | 0.1% | 0.6% | 38.7% | 0.21 | -51.7% | 2022-01-02 → 2022-11-21 | -49.4% (2023-01-02) | 74% (47%) | 11.8 |
| 80% | -0.6% | -1.2% | -0.6% | 44.2% | 0.21 | -57.6% | 2022-01-02 → 2022-11-21 | -55.2% (2023-01-02) | 78% (47%) | 11.8 |
| 90% | -2.3% | -2.8% | -2.3% | 49.8% | 0.20 | -63.1% | 2022-01-02 → 2022-11-21 | -60.7% (2023-01-02) | 83% (47%) | 11.8 |
| 100% | -4.3% | -4.7% | -4.3% | 55.4% | 0.20 | -68.2% | 2022-01-02 → 2022-11-21 | -65.8% (2023-01-02) | 90% (50%) | 11.8 |

#### Table B, full_2018_2026, BTC/ETH split 100/0 (rest cash at 0%, monthly rebalance)

| Crypto share | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| 10% | 3.6% | 2.7% | 2.7% | 6.4% | 0.58 | -13.0% | 2018-01-06 → 2018-12-15 | -11.7% (2019-01-05) | 18% (16%) | 11.9 |
| 20% | 6.8% | 5.2% | 5.4% | 12.7% | 0.58 | -24.8% | 2018-01-06 → 2018-12-15 | -22.5% (2019-01-05) | 32% (28%) | 11.9 |
| 30% | 9.7% | 7.5% | 7.8% | 19.0% | 0.58 | -35.3% | 2018-01-06 → 2018-12-15 | -32.3% (2019-01-05) | 43% (37%) | 11.9 |
| 40% | 12.2% | 9.6% | 9.9% | 25.2% | 0.58 | -44.7% | 2018-01-06 → 2018-12-15 | -41.1% (2019-01-05) | 50% (42%) | 11.9 |
| 50% | 14.3% | 11.4% | 11.8% | 31.5% | 0.58 | -53.0% | 2018-01-06 → 2018-12-15 | -49.1% (2019-01-05) | 54% (43%) | 11.9 |
| 60% | 15.9% | 13.0% | 13.2% | 37.7% | 0.58 | -60.3% | 2018-01-06 → 2018-12-15 | -56.3% (2019-01-05) | 54% (41%) | 11.9 |
| 70% | 17.1% | 14.1% | 14.3% | 43.9% | 0.58 | -66.7% | 2018-01-06 → 2018-12-15 | -62.7% (2019-01-05) | 51% (36%) | 11.9 |
| 80% | 17.9% | 14.9% | 15.0% | 50.1% | 0.58 | -72.2% | 2018-01-06 → 2018-12-15 | -68.4% (2019-01-05) | 45% (28%) | 11.9 |
| 90% | 18.1% | 15.2% | 15.2% | 56.4% | 0.58 | -77.0% | 2018-01-06 → 2018-12-15 | -73.4% (2019-01-05) | 35% (16%) | 11.9 |
| 100% | 17.9% | 15.0% | 15.0% | 62.6% | 0.58 | -81.2% | 2018-01-06 → 2018-12-15 | -77.8% (2019-01-05) | 22% (0%) | 0.0 |

#### Table B, full_2018_2026, BTC/ETH split 70/30 (rest cash at 0%, monthly rebalance)

| Crypto share | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| 10% | 3.9% | 2.9% | 3.0% | 6.8% | 0.60 | -14.0% | 2018-01-13 → 2018-12-15 | -12.8% (2019-01-13) | 20% (18%) | 11.9 |
| 20% | 7.4% | 5.6% | 5.9% | 13.4% | 0.60 | -26.4% | 2018-01-13 → 2018-12-15 | -24.4% (2019-01-13) | 36% (32%) | 11.9 |
| 30% | 10.6% | 8.2% | 8.5% | 20.1% | 0.60 | -37.5% | 2018-01-13 → 2018-12-15 | -34.9% (2019-01-13) | 48% (42%) | 11.9 |
| 40% | 13.3% | 10.5% | 10.9% | 26.7% | 0.60 | -47.2% | 2018-01-13 → 2018-12-15 | -44.2% (2019-01-13) | 58% (50%) | 11.9 |
| 50% | 15.6% | 12.5% | 12.9% | 33.3% | 0.60 | -55.7% | 2018-01-13 → 2018-12-15 | -52.5% (2019-01-13) | 64% (54%) | 11.9 |
| 60% | 17.4% | 14.2% | 14.5% | 39.8% | 0.60 | -63.1% | 2018-01-13 → 2018-12-15 | -59.8% (2019-01-13) | 68% (56%) | 11.9 |
| 70% | 18.7% | 15.4% | 15.7% | 46.4% | 0.60 | -69.6% | 2018-01-13 → 2018-12-15 | -66.3% (2019-01-13) | 71% (56%) | 11.9 |
| 80% | 19.5% | 16.3% | 16.4% | 52.9% | 0.60 | -75.1% | 2018-01-13 → 2018-12-15 | -71.9% (2019-01-13) | 73% (56%) | 11.9 |
| 90% | 19.7% | 16.6% | 16.6% | 59.5% | 0.60 | -79.8% | 2018-01-13 → 2018-12-15 | -76.8% (2019-01-13) | 76% (57%) | 11.9 |
| 100% | 19.4% | 16.6% | 16.3% | 66.1% | 0.60 | -83.7% | 2018-01-13 → 2018-12-15 | -81.0% (2019-01-13) | 84% (62%) | 11.9 |

#### Table B, full_2018_2026, BTC/ETH split 50/50 (rest cash at 0%, monthly rebalance)

| Crypto share | CAGR a | CAGR b | CAGR c | Vol | Sharpe | Worst DD | DD peak → trough | Worst 12m (end) | Turnover/yr total (rebal.) | Actions/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| 10% | 4.1% | 3.0% | 3.2% | 7.2% | 0.59 | -15.7% | 2018-01-13 → 2018-12-15 | -14.3% (2019-01-13) | 21% (19%) | 11.9 |
| 20% | 7.8% | 5.9% | 6.2% | 14.4% | 0.59 | -29.5% | 2018-01-13 → 2018-12-15 | -26.9% (2019-01-13) | 38% (34%) | 11.9 |
| 30% | 11.0% | 8.4% | 8.9% | 21.4% | 0.59 | -41.4% | 2018-01-13 → 2018-12-15 | -38.1% (2019-01-13) | 51% (45%) | 11.9 |
| 40% | 13.8% | 10.7% | 11.3% | 28.5% | 0.59 | -51.6% | 2018-01-13 → 2018-12-15 | -47.9% (2019-01-13) | 62% (53%) | 11.9 |
| 50% | 16.0% | 12.7% | 13.3% | 35.5% | 0.60 | -60.4% | 2018-01-13 → 2018-12-15 | -56.5% (2019-01-13) | 69% (59%) | 11.9 |
| 60% | 17.6% | 14.3% | 14.8% | 42.4% | 0.60 | -67.8% | 2018-01-13 → 2018-12-15 | -64.0% (2019-01-13) | 75% (62%) | 11.9 |
| 70% | 18.7% | 15.4% | 15.7% | 49.4% | 0.60 | -74.1% | 2018-01-13 → 2018-12-15 | -70.4% (2019-01-13) | 79% (64%) | 11.9 |
| 80% | 19.2% | 16.0% | 16.2% | 56.4% | 0.60 | -79.4% | 2018-01-13 → 2018-12-15 | -75.9% (2019-01-13) | 83% (65%) | 11.9 |
| 90% | 19.1% | 16.1% | 16.1% | 63.4% | 0.60 | -83.8% | 2018-01-13 → 2018-12-15 | -80.6% (2019-01-13) | 87% (68%) | 11.9 |
| 100% | 18.3% | 15.5% | 15.4% | 70.4% | 0.60 | -87.4% | 2018-01-13 → 2018-12-15 | -84.6% (2019-01-13) | 95% (73%) | 11.9 |

#### Largest crypto share within each drawdown limit

| Window | Split BTC/ETH | ≤20% DD | ≤30% DD | ≤40% DD |
|---|---|---|---|---|
| in_sample_2018_2021 | 100/0 | 10% | 20% | 30% |
| in_sample_2018_2021 | 70/30 | 10% | 20% | 30% |
| in_sample_2018_2021 | 50/50 | 10% | 20% | 20% |
| test_2022_2026 | 100/0 | 20% | 30% | 50% |
| test_2022_2026 | 70/30 | 20% | 30% | 50% |
| test_2022_2026 | 50/50 | 20% | 30% | 50% |
| full_2018_2026 | 100/0 | 10% | 20% | 30% |
| full_2018_2026 | 70/30 | 10% | 20% | 30% |
| full_2018_2026 | 50/50 | 10% | 20% | 20% |

#### ETH vs BTC-only at each drawdown limit (row at the largest share within the limit)

| Window | DD limit | Split | Share | Worst DD | CAGR a | CAGR b | CAGR c | Sharpe |
|---|---|---|---|---|---|---|---|---|
| in_sample_2018_2021 | 20% | 100/0 | 10% | -13.0% | 5.9% | 4.4% | 4.4% | 0.79 |
| in_sample_2018_2021 | 20% | 70/30 | 10% | -14.0% | 7.0% | 5.2% | 5.3% | 0.89 |
| in_sample_2018_2021 | 20% | 50/50 | 10% | -15.7% | 7.7% | 5.8% | 5.9% | 0.91 |
| in_sample_2018_2021 | 30% | 100/0 | 20% | -24.8% | 11.3% | 8.6% | 8.7% | 0.80 |
| in_sample_2018_2021 | 30% | 70/30 | 20% | -26.4% | 13.7% | 10.4% | 10.6% | 0.89 |
| in_sample_2018_2021 | 30% | 50/50 | 20% | -29.5% | 15.1% | 11.4% | 11.8% | 0.92 |
| in_sample_2018_2021 | 40% | 100/0 | 30% | -35.3% | 16.4% | 12.6% | 12.8% | 0.80 |
| in_sample_2018_2021 | 40% | 70/30 | 30% | -37.5% | 20.1% | 15.4% | 15.8% | 0.90 |
| in_sample_2018_2021 | 40% | 50/50 | 20% | -29.5% | 15.1% | 11.4% | 11.8% | 0.92 |
| test_2022_2026 | 20% | 100/0 | 20% | -17.4% | 3.2% | 2.4% | 2.4% | 0.37 |
| test_2022_2026 | 20% | 70/30 | 20% | -16.5% | 2.5% | 1.8% | 1.9% | 0.29 |
| test_2022_2026 | 20% | 50/50 | 20% | -16.9% | 2.0% | 1.4% | 1.5% | 0.24 |
| test_2022_2026 | 30% | 100/0 | 30% | -25.3% | 4.4% | 3.4% | 3.3% | 0.37 |
| test_2022_2026 | 30% | 70/30 | 30% | -24.2% | 3.3% | 2.4% | 2.5% | 0.29 |
| test_2022_2026 | 30% | 50/50 | 30% | -24.7% | 2.5% | 1.7% | 1.9% | 0.23 |
| test_2022_2026 | 40% | 100/0 | 50% | -39.4% | 6.0% | 4.7% | 4.5% | 0.36 |
| test_2022_2026 | 40% | 70/30 | 50% | -38.6% | 3.9% | 2.9% | 2.9% | 0.28 |
| test_2022_2026 | 40% | 50/50 | 50% | -39.0% | 2.4% | 1.5% | 1.8% | 0.22 |
| full_2018_2026 | 20% | 100/0 | 10% | -13.0% | 3.6% | 2.7% | 2.7% | 0.58 |
| full_2018_2026 | 20% | 70/30 | 10% | -14.0% | 3.9% | 2.9% | 3.0% | 0.60 |
| full_2018_2026 | 20% | 50/50 | 10% | -15.7% | 4.1% | 3.0% | 3.2% | 0.59 |
| full_2018_2026 | 30% | 100/0 | 20% | -24.8% | 6.8% | 5.2% | 5.4% | 0.58 |
| full_2018_2026 | 30% | 70/30 | 20% | -26.4% | 7.4% | 5.6% | 5.9% | 0.60 |
| full_2018_2026 | 30% | 50/50 | 20% | -29.5% | 7.8% | 5.9% | 6.2% | 0.59 |
| full_2018_2026 | 40% | 100/0 | 30% | -35.3% | 9.7% | 7.5% | 7.8% | 0.58 |
| full_2018_2026 | 40% | 70/30 | 30% | -37.5% | 10.6% | 8.2% | 8.5% | 0.60 |
| full_2018_2026 | 40% | 50/50 | 20% | -29.5% | 7.8% | 5.9% | 6.2% | 0.59 |

#### ETH mixes vs the BTC-only row with the closest worst drawdown

| Window | Mix (split, share) | Mix DD | Mix CAGR a / b / c | Mix Sharpe | BTC-only share at closest DD | BTC DD | BTC CAGR a / b / c | BTC Sharpe |
|---|---|---|---|---|---|---|---|---|
| in_sample_2018_2021 | 70/30 10% | -14.0% | 7.0% / 5.2% / 5.3% | 0.89 | 10% | -13.0% | 5.9% / 4.4% / 4.4% | 0.79 |
| in_sample_2018_2021 | 70/30 20% | -26.4% | 13.7% / 10.4% / 10.6% | 0.89 | 20% | -24.8% | 11.3% / 8.6% / 8.7% | 0.80 |
| in_sample_2018_2021 | 70/30 30% | -37.5% | 20.1% / 15.4% / 15.8% | 0.90 | 30% | -35.3% | 16.4% / 12.6% / 12.8% | 0.80 |
| in_sample_2018_2021 | 70/30 40% | -47.2% | 26.0% / 20.1% / 20.7% | 0.90 | 40% | -44.7% | 21.0% / 16.3% / 16.6% | 0.80 |
| in_sample_2018_2021 | 70/30 50% | -55.7% | 31.4% / 24.6% / 25.3% | 0.91 | 50% | -53.0% | 25.1% / 19.7% / 20.0% | 0.81 |
| in_sample_2018_2021 | 70/30 60% | -63.1% | 36.2% / 28.7% / 29.4% | 0.91 | 60% | -60.3% | 28.5% / 22.7% / 22.9% | 0.81 |
| in_sample_2018_2021 | 70/30 70% | -69.6% | 40.3% / 32.3% / 33.0% | 0.92 | 80% | -72.2% | 33.4% / 27.1% / 27.0% | 0.81 |
| in_sample_2018_2021 | 70/30 80% | -75.1% | 43.7% / 35.3% / 36.0% | 0.92 | 90% | -77.0% | 34.8% / 28.3% / 28.2% | 0.82 |
| in_sample_2018_2021 | 70/30 90% | -79.8% | 46.3% / 37.6% / 38.2% | 0.93 | 100% | -81.2% | 35.4% / 28.7% / 28.7% | 0.82 |
| in_sample_2018_2021 | 70/30 100% | -83.7% | 48.0% / 39.2% / 39.7% | 0.93 | 100% | -81.2% | 35.4% / 28.7% / 28.7% | 0.82 |
| in_sample_2018_2021 | 50/50 10% | -15.7% | 7.7% / 5.8% / 5.9% | 0.91 | 10% | -13.0% | 5.9% / 4.4% / 4.4% | 0.79 |
| in_sample_2018_2021 | 50/50 20% | -29.5% | 15.1% / 11.4% / 11.8% | 0.92 | 20% | -24.8% | 11.3% / 8.6% / 8.7% | 0.80 |
| in_sample_2018_2021 | 50/50 30% | -41.4% | 22.2% / 17.0% / 17.6% | 0.92 | 40% | -44.7% | 21.0% / 16.3% / 16.6% | 0.80 |
| in_sample_2018_2021 | 50/50 40% | -51.6% | 28.8% / 22.3% / 23.1% | 0.93 | 50% | -53.0% | 25.1% / 19.7% / 20.0% | 0.81 |
| in_sample_2018_2021 | 50/50 50% | -60.4% | 34.7% / 27.3% / 28.2% | 0.94 | 60% | -60.3% | 28.5% / 22.7% / 22.9% | 0.81 |
| in_sample_2018_2021 | 50/50 60% | -67.8% | 40.0% / 31.8% / 32.7% | 0.94 | 70% | -66.7% | 31.3% / 25.2% / 25.2% | 0.81 |
| in_sample_2018_2021 | 50/50 70% | -74.1% | 44.5% / 35.8% / 36.7% | 0.95 | 80% | -72.2% | 33.4% / 27.1% / 27.0% | 0.81 |
| in_sample_2018_2021 | 50/50 80% | -79.4% | 48.1% / 39.0% / 39.8% | 0.95 | 100% | -81.2% | 35.4% / 28.7% / 28.7% | 0.82 |
| in_sample_2018_2021 | 50/50 90% | -83.8% | 50.8% / 41.4% / 42.2% | 0.96 | 100% | -81.2% | 35.4% / 28.7% / 28.7% | 0.82 |
| in_sample_2018_2021 | 50/50 100% | -87.4% | 52.4% / 42.9% / 43.6% | 0.96 | 100% | -81.2% | 35.4% / 28.7% / 28.7% | 0.82 |
| test_2022_2026 | 70/30 10% | -8.4% | 1.4% / 1.0% / 1.1% | 0.30 | 10% | -9.0% | 1.7% / 1.3% / 1.3% | 0.38 |
| test_2022_2026 | 70/30 20% | -16.5% | 2.5% / 1.8% / 1.9% | 0.29 | 20% | -17.4% | 3.2% / 2.4% / 2.4% | 0.37 |
| test_2022_2026 | 70/30 30% | -24.2% | 3.3% / 2.4% / 2.5% | 0.29 | 30% | -25.3% | 4.4% / 3.4% / 3.3% | 0.37 |
| test_2022_2026 | 70/30 40% | -31.6% | 3.8% / 2.8% / 2.8% | 0.28 | 40% | -32.6% | 5.3% / 4.2% / 4.0% | 0.36 |
| test_2022_2026 | 70/30 50% | -38.6% | 3.9% / 2.9% / 2.9% | 0.28 | 50% | -39.4% | 6.0% / 4.7% / 4.5% | 0.36 |
| test_2022_2026 | 70/30 60% | -45.2% | 3.7% / 2.8% / 2.8% | 0.27 | 60% | -45.8% | 6.3% / 5.0% / 4.8% | 0.36 |
| test_2022_2026 | 70/30 70% | -51.4% | 3.2% / 2.4% / 2.4% | 0.27 | 70% | -51.7% | 6.4% / 5.1% / 4.9% | 0.35 |
| test_2022_2026 | 70/30 80% | -57.1% | 2.3% / 1.7% / 1.8% | 0.26 | 80% | -57.1% | 6.1% / 4.9% / 4.7% | 0.35 |
| test_2022_2026 | 70/30 90% | -62.5% | 1.2% / 0.6% / 0.9% | 0.26 | 90% | -62.1% | 5.6% / 4.4% / 4.3% | 0.35 |
| test_2022_2026 | 70/30 100% | -67.4% | -0.4% / -0.9% / -0.4% | 0.25 | 100% | -66.7% | 4.8% / 3.6% / 3.6% | 0.34 |
| test_2022_2026 | 50/50 10% | -8.7% | 1.2% / 0.8% / 0.9% | 0.24 | 10% | -9.0% | 1.7% / 1.3% / 1.3% | 0.38 |
| test_2022_2026 | 50/50 20% | -16.9% | 2.0% / 1.4% / 1.5% | 0.24 | 20% | -17.4% | 3.2% / 2.4% / 2.4% | 0.37 |
| test_2022_2026 | 50/50 30% | -24.7% | 2.5% / 1.7% / 1.9% | 0.23 | 30% | -25.3% | 4.4% / 3.4% / 3.3% | 0.37 |
| test_2022_2026 | 50/50 40% | -32.1% | 2.6% / 1.8% / 2.0% | 0.23 | 40% | -32.6% | 5.3% / 4.2% / 4.0% | 0.36 |
| test_2022_2026 | 50/50 50% | -39.0% | 2.4% / 1.5% / 1.8% | 0.22 | 50% | -39.4% | 6.0% / 4.7% / 4.5% | 0.36 |
| test_2022_2026 | 50/50 60% | -45.5% | 1.7% / 1.0% / 1.3% | 0.22 | 60% | -45.8% | 6.3% / 5.0% / 4.8% | 0.36 |
| test_2022_2026 | 50/50 70% | -51.7% | 0.7% / 0.1% / 0.6% | 0.21 | 70% | -51.7% | 6.4% / 5.1% / 4.9% | 0.35 |
| test_2022_2026 | 50/50 80% | -57.6% | -0.6% / -1.2% / -0.6% | 0.21 | 80% | -57.1% | 6.1% / 4.9% / 4.7% | 0.35 |
| test_2022_2026 | 50/50 90% | -63.1% | -2.3% / -2.8% / -2.3% | 0.20 | 90% | -62.1% | 5.6% / 4.4% / 4.3% | 0.35 |
| test_2022_2026 | 50/50 100% | -68.2% | -4.3% / -4.7% / -4.3% | 0.20 | 100% | -66.7% | 4.8% / 3.6% / 3.6% | 0.34 |
| full_2018_2026 | 70/30 10% | -14.0% | 3.9% / 2.9% / 3.0% | 0.60 | 10% | -13.0% | 3.6% / 2.7% / 2.7% | 0.58 |
| full_2018_2026 | 70/30 20% | -26.4% | 7.4% / 5.6% / 5.9% | 0.60 | 20% | -24.8% | 6.8% / 5.2% / 5.4% | 0.58 |
| full_2018_2026 | 70/30 30% | -37.5% | 10.6% / 8.2% / 8.5% | 0.60 | 30% | -35.3% | 9.7% / 7.5% / 7.8% | 0.58 |
| full_2018_2026 | 70/30 40% | -47.2% | 13.3% / 10.5% / 10.9% | 0.60 | 40% | -44.7% | 12.2% / 9.6% / 9.9% | 0.58 |
| full_2018_2026 | 70/30 50% | -55.7% | 15.6% / 12.5% / 12.9% | 0.60 | 50% | -53.0% | 14.3% / 11.4% / 11.8% | 0.58 |
| full_2018_2026 | 70/30 60% | -63.1% | 17.4% / 14.2% / 14.5% | 0.60 | 60% | -60.3% | 15.9% / 13.0% / 13.2% | 0.58 |
| full_2018_2026 | 70/30 70% | -69.6% | 18.7% / 15.4% / 15.7% | 0.60 | 80% | -72.2% | 17.9% / 14.9% / 15.0% | 0.58 |
| full_2018_2026 | 70/30 80% | -75.1% | 19.5% / 16.3% / 16.4% | 0.60 | 90% | -77.0% | 18.1% / 15.2% / 15.2% | 0.58 |
| full_2018_2026 | 70/30 90% | -79.8% | 19.7% / 16.6% / 16.6% | 0.60 | 100% | -81.2% | 17.9% / 15.0% / 15.0% | 0.58 |
| full_2018_2026 | 70/30 100% | -83.7% | 19.4% / 16.6% / 16.3% | 0.60 | 100% | -81.2% | 17.9% / 15.0% / 15.0% | 0.58 |
| full_2018_2026 | 50/50 10% | -15.7% | 4.1% / 3.0% / 3.2% | 0.59 | 10% | -13.0% | 3.6% / 2.7% / 2.7% | 0.58 |
| full_2018_2026 | 50/50 20% | -29.5% | 7.8% / 5.9% / 6.2% | 0.59 | 20% | -24.8% | 6.8% / 5.2% / 5.4% | 0.58 |
| full_2018_2026 | 50/50 30% | -41.4% | 11.0% / 8.4% / 8.9% | 0.59 | 40% | -44.7% | 12.2% / 9.6% / 9.9% | 0.58 |
| full_2018_2026 | 50/50 40% | -51.6% | 13.8% / 10.7% / 11.3% | 0.59 | 50% | -53.0% | 14.3% / 11.4% / 11.8% | 0.58 |
| full_2018_2026 | 50/50 50% | -60.4% | 16.0% / 12.7% / 13.3% | 0.60 | 60% | -60.3% | 15.9% / 13.0% / 13.2% | 0.58 |
| full_2018_2026 | 50/50 60% | -67.8% | 17.6% / 14.3% / 14.8% | 0.60 | 70% | -66.7% | 17.1% / 14.1% / 14.3% | 0.58 |
| full_2018_2026 | 50/50 70% | -74.1% | 18.7% / 15.4% / 15.7% | 0.60 | 80% | -72.2% | 17.9% / 14.9% / 15.0% | 0.58 |
| full_2018_2026 | 50/50 80% | -79.4% | 19.2% / 16.0% / 16.2% | 0.60 | 100% | -81.2% | 17.9% / 15.0% / 15.0% | 0.58 |
| full_2018_2026 | 50/50 90% | -83.8% | 19.1% / 16.1% / 16.1% | 0.60 | 100% | -81.2% | 17.9% / 15.0% / 15.0% | 0.58 |
| full_2018_2026 | 50/50 100% | -87.4% | 18.3% / 15.5% / 15.4% | 0.60 | 100% | -81.2% | 17.9% / 15.0% / 15.0% | 0.58 |

## What this does not say

- It does **not** say which weight to hold. The tables relate a drawdown limit to the shares that historically stayed within it, at the stated cost and tax assumptions.
- It is not a test of P4 or of any timing rule. P4 is shown only as the reference variant passive-default-v1 defines.
- It does not change PB1 or PB2. They are set by `docs/benchmarks/passive-default-v1.json`, which this task did not edit.

## Reproduce

```
python -m research.allocation.data --source <DEV-024 workspace>/data/dev024/raw   # copy + checksum gate
python -m research.allocation.run                  # writes docs/benchmarks/dev-038-allocation.json
python -m research.allocation.run --tax-rate 0.xx --out data/dev038/owner-rate.json   # owner's rate later
python -m research.allocation.report --out data/dev038/tables.md
python -m unittest tests.test_dev038_allocation
```

## Ranked next steps (proposal)

1. **Owner inputs, then re-run (no new data, minutes).**
   - The owner gives a drawdown limit (DEV-025 owner question 2) and the real tax rules (question 1, FU-3).
   - A flat rate needs only `--tax-rate`. An annual exemption, holding-period rules or swap treatment need a small change to `Book._plan`.
   - This turns the table into the owner's own answer.
2. **Stress beyond the historical path (descriptive, small).** Reuse the DEV-037 Coin Metrics BTC series from 2010, plus a block bootstrap of 2018-2026 BTC/ETH weekly returns, to show how deep each Table B share could fall in paths worse than the one observed. This addresses the main caveat that future drawdowns can be deeper.
3. **Forward check (append-only, near zero cost).** When the 2026-12..2027-02 monthly files exist, recompute Table B drawdowns on the extended data. In the checksummed files, BTC's highest 2025 close was $124,658.54 on 2025-10-06; the 2026-11-30 close was $59,612.76, a fall of −52.2% (lowest close in between: $58,624.71 on 2026-06-30, −53.0%). Tested in `tests/test_dev038_allocation.py`. This tests whether the 2022-2026 shares still held.
4. **Rebalance-frequency sensitivity under tax case b (descriptive).** Compare monthly with quarterly and annual rebalancing for the Table B mixes. Monthly rebalancing realizes gains 12 times a year, so a less frequent schedule may matter once real tax rules are known.
5. **Cash-yield parameter.** Cash is at 0% here. A parameter for a stablecoin or T-bill yield (keyless public rate series) would show how much the low-share rows understate a realistic cash leg. Out of scope until the owner says what "cash" means in practice.

Guardrails kept:
- Offline research only, with files under `docs/`, `research/` and `tests/`. Data stays in gitignored `data/`.
- No download, no keys, no spend, no scanner, scoring, alert or snapshot change.
- No signal or timing test beyond the P4 reference variant.
