# DEV-024 results: slow weekly strategies on 2018-2026 daily history

**Verdict (out-of-sample test 2022-01-03..2026-11-30, 0.5% round trip, as pre-registered): M1 FAIL, M2 FAIL, F1 FAIL, M1F FAIL. Forward holdout 2026-12..2027-02: PENDING** (BTCUSDT 2027-02 monthly file returns HTTP 404 on 2026-12-14). The history verdict stands regardless.

| Strategy | History verdict (test, 0.5%) | Criteria failed | Forward holdout |
|---|---|---|---|
| M1 weekly momentum | **FAIL** | a, b, c, d, e (CAGR -65.1%/yr, Sharpe -0.89, max DD -99.4%) | PENDING |
| M2 weekly reversal | **FAIL** | a, b, c, d, e (CAGR -72.4%/yr, Sharpe -1.11, max DD -99.8%) | PENDING |
| F1 BTC 200-day trend cash filter | **FAIL** | only #4: Sharpe above BTC buy-and-hold in 1 of 5 test years (needs 3). Passed #1 Sharpe 0.55 vs 0.34, #2 max DD -40.9% vs -66.7%, #3 net return +92.0% vs +26.6% | PENDING |
| M1F momentum while F1 risk-on | **FAIL** | a, b, c, d, e (CAGR -38.3%/yr, Sharpe -0.49, max DD -93.0%) | PENDING |

## What was done

1. **Step 1 (access, before anything else), checked 2026-12-14T23:08:55Z:** data.binance.vision spot 1d monthly klines are keyless (plain GET, no key, no sign-up, nothing paid). History starts 2017-08 (BTCUSDT-1d-2017-08.zip, HTTP 200, with .CHECKSUM) and runs to 2026-11. The archive holds 3,788 spot symbols, 794 of them USDT pairs, 789 with 1d monthly files. **257 of those 789 USDT pairs are not TRADING in the live keyless exchangeInfo (delisted or halted).** 256 have their last monthly file before 2026-11. Details: `docs/dev-024-step1-access.json`.
2. **Pre-registration:** `docs/prereg/dev-024-plan.json` (id PR-DEV024-v1) was committed in b75f96d before any price, volume or return was computed. **SHA-256 `467acc0d34dd4c7e976256b664eca74a887e193cf231d88884008bae27f5a009`** (recorded in `docs/prereg/dev-024-plan.sha256`; the runner refuses to run on a mismatch). The PASS/FAIL text is copied verbatim into `pass_fail_verbatim`.
3. **Data:** 27,476 monthly zips (711 symbols, 2017-08..2026-11; stablecoin, fiat and leveraged-token pairs not downloaded). Total 47.4 MB, under the 200 MB cap, in gitignored `data/dev024/raw/`. **All 27,476 match their published .CHECKSUM.** Manifest: `docs/dev-024-data-manifest.json`; per-file SHA-256: `docs/dev-024-file-checksums.csv`.
4. **In-sample 2018-2021** was run first and is descriptive only; nothing was tuned. **The test period was run exactly once** (lock `data/dev024/results/test.lock`, 2026-12-14T23:29:34Z, same plan hash). Partial results were saved after each strategy.

## Design as pre-registered (summary; the plan JSON is authoritative)

- **Universe, rebuilt each Monday 00:00 UTC from earlier candles only:**
  - Eligible pairs have at least 90 days of history and a candle on the Sunday before.
  - The top 50 are chosen by the median daily quote volume of the prior 30 days.
  - **Delisted pairs stay in until their last close, where the exit is recorded with cost.** A gap of 7 days or more splits a symbol into separate assets. This handles ticker reuse such as LUNA in 2022.
- **Size:** the test universe was 50 in every week, with 320 distinct assets, 73 of which ended (delisted or long gap) inside the data. In-sample, the universe grew from 2 assets (2018-01) to 50 and was below 50 in 96 of 208 weeks.
- **Execution:** trades happen at the Monday 00:00 price (the Sunday close). The cost is half the round trip per side, charged on actual turnover. Cash earns 0%.
- **Metrics:** Sharpe, Sortino and volatility come from weekly returns (x sqrt 52). Max drawdown comes from the daily NAV. Calendar years are assigned by the week's Monday.

## Interpretations disclosed (all fixed in the plan before computing)

- **Tokenized equities and ETFs** (base ending in "B" and first listed 2026-06 or later, e.g. NVDAB, SPYB, SOXLB) were excluded as non-crypto assets.
  - Some are leveraged ETFs.
  - For information only: 13 of them would have entered the top 50 in 11 test weeks (2026-09-14..2026-11-23): CRCLB, GOOGLB, INTCB, KORUB, MSTRB, MUB, NVDAB, QQQB, SKHYB, SNDKB, SNXXB, SOXLB, SPCXB.
  - This affects only the last 11 of 256 weeks for M1/M2/M1F/EW and cannot affect F1.
  - Given the size of the M1/M2/M1F shortfalls, it cannot change any verdict.
- **F1 is BTC-only, so its bootstrap excess is measured against BTC buy-and-hold**, not EW. It enters the Holm family of m = 4 that way. The F1 PASS rule does not use a p-value.
- **A week spent fully in cash has Sharpe 0 by definition (pre-registered).** F1 was in cash for all of 2022 (return 0%, Sharpe 0 vs BTC -1.60). That is the one test year counted for F1 under criterion 4.

## Reading the results

- **Cross-sectional momentum and reversal do not work net of costs on this survivorship-safe Binance universe in 2022-2026.**
  - The equal-weight basket itself lost 96.7%: the average liquid altcoin, delisted coins included, collapsed against BTC.
  - M1 and M2 did worse still, even at the 0.2% cost case and even before costs (cost drag 4.7 and 6.3 CAGR points).
  - In-sample, M1 roughly matched BTC (CAGR 40.4% vs 38.7%) with a far deeper drawdown (-94% vs -81%). That edge did not carry over.
- **The BTC 200-day trend filter (F1) did what a trend filter does:**
  - It was in cash 48% of weeks.
  - It cut the drawdown from -66.7% to -40.9% and more than tripled the net return (+92% vs +27%).
  - It improved Sharpe (0.55 vs 0.34) with 7% weekly turnover.
  - But **it fails the pre-registered robustness criterion.** Its year-by-year Sharpe beat BTC only in 2022, by sitting in cash. In 2023, 2024, 2025 and 2026 it lagged, so the whole-period gain comes from avoiding one bear year.
  - Its mean weekly excess vs BTC was +0.04% (one-sided p = 0.45, Holm 1.0).
  - In-sample the picture was similar: Sharpe 0.81 vs 0.82, drawdown -53% vs -81%.
- **Adding the filter to momentum (M1F) cut losses but stayed deeply negative.**

Per-strategy numbers for all three cost levels, both periods side by side, per-year returns and the bootstrap follow. They were generated by `python -m research.slow_strategies.report` from `docs/dev-024-in-sample-results.json` and `docs/dev-024-test-results.json`.

## Tables

### Main case, 0.5% round trip

| Strategy | Period | CAGR | Net total | Vol | Sharpe | Sortino | Max DD | Calmar | Turnover/wk | Cost drag (CAGR) | Weeks in cash |
|---|---|---|---|---|---|---|---|---|---|---|---|
| BTC_BH | IS 2018-21 | 38.7% | 269.3% | 76.1% | 0.82 | 1.22 | -81.2% | 0.48 | 0.5% | 0.1% | 0% |
| BTC_BH | OOS 2022-26/11 | 4.9% | 26.6% | 49.1% | 0.34 | 0.52 | -66.7% | 0.07 | 0.4% | 0.1% | 0% |
| EW | IS 2018-21 | 27.6% | 164.3% | 97.9% | 0.76 | 1.12 | -91.0% | 0.30 | 16.0% | 2.7% | 0% |
| EW | OOS 2022-26/11 | -50.1% | -96.7% | 76.9% | -0.51 | -0.69 | -96.7% | -0.52 | 18.5% | 1.2% | 0% |
| M1 | IS 2018-21 | 40.4% | 287.6% | 114.1% | 0.86 | 1.40 | -94.2% | 0.43 | 89.1% | 17.3% | 0% |
| M1 | OOS 2022-26/11 | -65.1% | -99.4% | 80.0% | -0.89 | -1.18 | -99.4% | -0.65 | 96.1% | 4.7% | 0% |
| M2 | IS 2018-21 | -47.6% | -92.4% | 104.6% | -0.06 | -0.09 | -98.6% | -0.48 | 157.4% | 12.0% | 0% |
| M2 | OOS 2022-26/11 | -72.4% | -99.8% | 82.3% | -1.11 | -1.39 | -99.8% | -0.73 | 157.8% | 6.3% | 0% |
| F1 | IS 2018-21 | 34.0% | 221.3% | 53.2% | 0.81 | 1.31 | -53.0% | 0.64 | 6.7% | 1.2% | 50% |
| F1 | OOS 2022-26/11 | 14.2% | 92.0% | 34.0% | 0.55 | 0.99 | -40.9% | 0.35 | 7.0% | 1.1% | 48% |
| M1F | IS 2018-21 | 33.1% | 212.5% | 85.0% | 0.74 | 1.31 | -75.1% | 0.44 | 51.0% | 9.2% | 50% |
| M1F | OOS 2022-26/11 | -38.3% | -90.7% | 60.9% | -0.49 | -0.68 | -93.0% | -0.41 | 52.7% | 4.4% | 48% |

### Sensitivity, 0.2pct

| Strategy | Period | CAGR | Net total | Vol | Sharpe | Sortino | Max DD | Calmar | Turnover/wk | Cost drag (CAGR) | Weeks in cash |
|---|---|---|---|---|---|---|---|---|---|---|---|
| BTC_BH | IS 2018-21 | 38.8% | 269.8% | 76.1% | 0.82 | 1.22 | -81.2% | 0.48 | 0.5% | 0.0% | 0% |
| BTC_BH | OOS 2022-26/11 | 5.0% | 26.8% | 49.1% | 0.34 | 0.52 | -66.7% | 0.07 | 0.4% | 0.0% | 0% |
| EW | IS 2018-21 | 29.2% | 177.9% | 97.9% | 0.77 | 1.14 | -90.9% | 0.32 | 16.0% | 1.1% | 0% |
| EW | OOS 2022-26/11 | -49.3% | -96.5% | 76.9% | -0.49 | -0.67 | -96.5% | -0.51 | 18.5% | 0.5% | 0% |
| M1 | IS 2018-21 | 50.6% | 412.1% | 114.3% | 0.92 | 1.51 | -93.3% | 0.54 | 89.1% | 7.2% | 0% |
| M1 | OOS 2022-26/11 | -62.3% | -99.2% | 80.2% | -0.80 | -1.07 | -99.2% | -0.63 | 96.1% | 1.9% | 0% |
| M2 | IS 2018-21 | -40.7% | -87.5% | 104.8% | 0.05 | 0.07 | -98.1% | -0.41 | 157.4% | 5.1% | 0% |
| M2 | OOS 2022-26/11 | -68.8% | -99.7% | 82.5% | -0.96 | -1.22 | -99.7% | -0.69 | 157.8% | 2.7% | 0% |
| F1 | IS 2018-21 | 34.7% | 228.1% | 53.2% | 0.82 | 1.33 | -52.8% | 0.66 | 6.7% | 0.5% | 50% |
| F1 | OOS 2022-26/11 | 14.8% | 97.2% | 34.0% | 0.57 | 1.02 | -40.1% | 0.37 | 7.0% | 0.4% | 48% |
| M1F | IS 2018-21 | 38.5% | 266.5% | 85.1% | 0.79 | 1.40 | -73.7% | 0.52 | 51.0% | 3.7% | 50% |
| M1F | OOS 2022-26/11 | -35.7% | -88.6% | 60.9% | -0.42 | -0.60 | -92.0% | -0.39 | 52.7% | 1.8% | 48% |

### Sensitivity, 1.0pct

| Strategy | Period | CAGR | Net total | Vol | Sharpe | Sortino | Max DD | Calmar | Turnover/wk | Cost drag (CAGR) | Weeks in cash |
|---|---|---|---|---|---|---|---|---|---|---|---|
| BTC_BH | IS 2018-21 | 38.7% | 268.3% | 76.1% | 0.82 | 1.22 | -81.2% | 0.48 | 0.5% | 0.2% | 0% |
| BTC_BH | OOS 2022-26/11 | 4.9% | 26.3% | 49.1% | 0.34 | 0.52 | -66.8% | 0.07 | 0.4% | 0.1% | 0% |
| EW | IS 2018-21 | 25.0% | 143.2% | 97.8% | 0.74 | 1.09 | -91.3% | 0.27 | 16.0% | 5.3% | 0% |
| EW | OOS 2022-26/11 | -51.3% | -97.1% | 76.8% | -0.54 | -0.73 | -97.1% | -0.53 | 18.5% | 2.4% | 0% |
| M1 | IS 2018-21 | 25.0% | 143.4% | 113.9% | 0.76 | 1.22 | -95.4% | 0.26 | 89.1% | 32.8% | 0% |
| M1 | OOS 2022-26/11 | -69.2% | -99.7% | 79.8% | -1.05 | -1.36 | -99.7% | -0.69 | 96.1% | 8.8% | 0% |
| M2 | IS 2018-21 | -57.3% | -96.7% | 104.2% | -0.26 | -0.36 | -99.1% | -0.58 | 157.4% | 21.8% | 0% |
| M2 | OOS 2022-26/11 | -77.6% | -99.9% | 82.0% | -1.36 | -1.67 | -99.9% | -0.78 | 157.8% | 11.5% | 0% |
| F1 | IS 2018-21 | 32.8% | 210.2% | 53.3% | 0.80 | 1.29 | -53.2% | 0.62 | 6.7% | 2.4% | 50% |
| F1 | OOS 2022-26/11 | 13.2% | 83.5% | 34.0% | 0.53 | 0.94 | -42.0% | 0.31 | 7.0% | 2.1% | 48% |
| M1F | IS 2018-21 | 24.5% | 139.5% | 84.8% | 0.66 | 1.16 | -77.2% | 0.32 | 51.0% | 17.7% | 50% |
| M1F | OOS 2022-26/11 | -42.4% | -93.4% | 60.7% | -0.60 | -0.83 | -95.0% | -0.45 | 52.7% | 8.5% | 48% |

### In-sample per calendar year, 0.5% (return, S = Sharpe)

| Strategy | 2018 | 2019 | 2020 | 2021 |
|---|---|---|---|---|
| BTC_BH | -71% (S -0.93) | 85% (S 1.24) | 348% (S 2.61) | 54% (S 0.96) |
| EW | -78% (S -0.79) | -6% (S 0.30) | 194% (S 1.77) | 342% (S 1.94) |
| M1 | -74% (S -0.56) | -24% (S 0.10) | 379% (S 1.88) | 314% (S 1.80) |
| M2 | -94% (S -1.68) | -37% (S -0.18) | 2% (S 0.48) | 93% (S 1.19) |
| F1 | -29% (S -1.42) | 46% (S 0.97) | 237% (S 2.59) | -8% (S 0.25) |
| M1F | -29% (S -1.42) | -54% (S -1.09) | 293% (S 1.73) | 143% (S 1.40) |

### In-sample cost sensitivity

| Strategy | CAGR @0.2% | CAGR @0.5% | CAGR @1.0% | Sharpe @0.2% | Sharpe @0.5% | Sharpe @1.0% |
|---|---|---|---|---|---|---|
| BTC_BH | 38.8% | 38.7% | 38.7% | 0.82 | 0.82 | 0.82 |
| EW | 29.2% | 27.6% | 25.0% | 0.77 | 0.76 | 0.74 |
| M1 | 50.6% | 40.4% | 25.0% | 0.92 | 0.86 | 0.76 |
| M2 | -40.7% | -47.6% | -57.3% | 0.05 | -0.06 | -0.26 |
| F1 | 34.7% | 34.0% | 32.8% | 0.82 | 0.81 | 0.80 |
| M1F | 38.5% | 33.1% | 24.5% | 0.79 | 0.74 | 0.66 |

### Out-of-sample per calendar year, 0.5% (return, S = Sharpe)

| Strategy | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|
| BTC_BH | -65% (S -1.60) | 154% (S 2.08) | 133% (S 1.88) | -7% (S -0.01) | -34% (S -0.81) |
| EW | -86% (S -1.92) | 77% (S 1.18) | 22% (S 0.66) | -71% (S -1.18) | -62% (S -1.38) |
| M1 | -91% (S -2.30) | 20% (S 0.62) | -2% (S 0.41) | -74% (S -1.35) | -80% (S -2.12) |
| M2 | -91% (S -1.98) | 0% (S 0.34) | -22% (S 0.21) | -87% (S -2.04) | -79% (S -2.33) |
| F1 | 0% (S 0.00) | 76% (S 1.45) | 51% (S 1.07) | -13% (S -0.30) | -16% (S -1.01) |
| M1F | 0% (S 0.00) | -10% (S 0.18) | -52% (S -0.45) | -63% (S -1.08) | -42% (S -1.10) |

### Out-of-sample cost sensitivity

| Strategy | CAGR @0.2% | CAGR @0.5% | CAGR @1.0% | Sharpe @0.2% | Sharpe @0.5% | Sharpe @1.0% |
|---|---|---|---|---|---|---|
| BTC_BH | 5.0% | 4.9% | 4.9% | 0.34 | 0.34 | 0.34 |
| EW | -49.3% | -50.1% | -51.3% | -0.49 | -0.51 | -0.54 |
| M1 | -62.3% | -65.1% | -69.2% | -0.80 | -0.89 | -1.05 |
| M2 | -68.8% | -72.4% | -77.6% | -0.96 | -1.11 | -1.36 |
| F1 | 14.8% | 14.2% | 13.2% | 0.57 | 0.55 | 0.53 |
| M1F | -35.7% | -38.3% | -42.4% | -0.42 | -0.49 | -0.60 |

### Bootstrap (4-week circular blocks, 10,000 resamples), Holm m = 4

| Strategy | Excess vs | Mean weekly excess @0.5% | p one-sided | Holm p @0.2% | Holm p @0.5% | Holm p @1.0% |
|---|---|---|---|---|---|---|
| M1 | EW | -0.626% | 0.9954 | 1.0000 | 1.0000 | 1.0000 |
| M2 | EW | -1.010% | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| F1 | BTC_BH | 0.041% | 0.4549 | 1.0000 | 1.0000 | 1.0000 |
| M1F | EW | 0.179% | 0.3679 | 1.0000 | 1.0000 | 1.0000 |

### Verdicts

| Strategy | Criteria (test, 0.5% cost) | History verdict | Forward holdout |
|---|---|---|---|
| M1 | a_cagr_above_both=False; b_sharpe_above_both=False; c_mdd_not_deeper_than_btc=False; d_holm_p_below_0.05=False; e_years_sharpe_above_btc=0; e_at_least_3_of_5=False | **FAIL** | PENDING |
| M2 | a_cagr_above_both=False; b_sharpe_above_both=False; c_mdd_not_deeper_than_btc=False; d_holm_p_below_0.05=False; e_years_sharpe_above_btc=0; e_at_least_3_of_5=False | **FAIL** | PENDING |
| F1 | 1_sharpe_above_btc=True; 2_mdd_25pct_shallower=True; 3_return_rule=True; 4_years_sharpe_above_btc=1; 4_at_least_3_of_5=False | **FAIL** | PENDING |
| M1F | a_cagr_above_both=False; b_sharpe_above_both=False; c_mdd_not_deeper_than_btc=False; d_holm_p_below_0.05=False; e_years_sharpe_above_btc=1; e_at_least_3_of_5=False | **FAIL** | PENDING |

## Reproduce

```
python -m research.slow_strategies.inventory            # step 1 access check + inventory
python -m research.slow_strategies.fetch                # download + verify vs .CHECKSUM (resumable)
python -m research.slow_strategies.run --period in_sample
python -m research.slow_strategies.run --period test    # refuses to rerun (lock / results file exist)
python -m research.slow_strategies.run --period holdout # prints PENDING until 2027-02 files exist
python -m research.slow_strategies.report
python -B -m unittest tests.test_slow_strategies
```

**Holdout follow-up:** once the 2026-12..2027-02 monthly files are published (from about 2027-03-01), download them and evaluate under the plan's 2-percentage-point rule. The benchmark is EW for M1/M2/M1F and BTC buy-and-hold for F1. The runner stops with a message instead of guessing when the data appear.

Scope: offline research only. There is no trading, no keys, and no change to the scanner, scoring, alerts or deployment.
