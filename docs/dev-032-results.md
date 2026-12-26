# DEV-032: BTC exchange netflow as a regime rule (R4). Pre-registered test 2023-2026

**Verdict: FAIL** (history, primary cost 0.2% per switch; also FAIL at 0.5%). Forward holdout 2026-12..2027-02: **PENDING**.

R4 did improve Sharpe in the test, and the improvement is statistically significant (p = 0.0095; Holm across R1-R4 p = 0.038). It also beats PB1 under the DEV-025 beat rule (tax case a only, so provisional). It still fails two pre-registered criteria:
- **C2 drawdown:** max drawdown −47.2% vs −53.0% for hold. That is 11% shallower; the plan requires 25%.
- **C4 per-year:** the 2024 drawdown is deeper than hold's, and the 2025 return (−8.0%) is below hold's (−6.5%).

The gain also does not survive the pre-registered label-revision check. With 7 extra days of lag the bootstrap p rises to 0.40 and C4 fails on Sharpe as well. So even a PASS on C1-C5 would have been reported as INCONCLUSIVE. Treat this as a near-miss whose edge lasts only a few days, not as a usable rule.

Research only. No trading, orders, keys, capital, scanner, scoring, alert or snapshot changes.

| Item | Value |
|---|---|
| Plan | `docs/prereg/dev-032-plan.json`, id PR-DEV032-v1. SHA-256 (LF-normalised) `736405c35cbf87d0507b9e3a33d0ad7da5ed6edb048eee6cfde031b64d5a5ae4`, committed in b633408 before any evaluation |
| Flow data (≤ 2026-05-23) | Coin Metrics community CSV `csv/btc.csv`, 2,482,497 bytes. SHA-256 `06495ff8e643432e6948b7b4686ce44fc106217287dabdc1b38351d9ddec46c3` |
| Flow data (≥ 2026-05-24) | Coin Metrics community API (keyless), full pull 2011-04-24..2026-12-24. SHA-256 `1d977004332877c054fb5a35bee2ad63102e6e89406bcf2e71432e0ffb4d78a6` |
| BTC price | Binance spot BTCUSDT 1d monthly klines 2018-01..2026-11. All 107 files VERIFIED against the published .CHECKSUM (`docs/dev-032-data-manifest.json`) |
| Licence | CC BY-NC 4.0 (Coin Metrics, Inc), "without any warranty". Use here is non-commercial research with attribution |
| Results | `docs/dev-032-test-results.json` (full), `docs/dev-032-dev-results.json`, `docs/dev-032-results.json` (summary), `docs/dev-032-step1-access.json` |

## 1. Access (step 1, before the plan)

- **CSV file:** FlowInExNtv and FlowOutExNtv run daily from 2011-04-24 to 2026-05-23 with no missing days. The last commit to the file was 2026-05-24.
- **Community API:** the keyless API **still serves both metrics**. The catalog's max_time is 2026-12-24, and there are 5,724 daily rows with no gaps. All rows have status `flash`. Day *t* is published at about 02:00 UTC on *t+1*, so the plan's lag of *t−2* at a 00:00 decision is safe.
- **What this means for the windows:**
  - The test runs to **2026-11-30**, not 2026-05-23. That is the last complete Binance monthly kline file and the DEV-023 test end, so R1-R4 share one window.
  - Because the source still updates, the forward holdout 2026-12..2027-02 is active.
- **Vintage check (flows only):** on all 5,509 common days the API values (December 2026) equal the CSV values (May 2026) exactly.
- **Ordering:** no flow-versus-return relation was computed before the plan was committed.

## 2. Rule (pre-registered, unchanged)

- **Netflow:** NF = FlowInExNtv − FlowOutExNtv.
- **7-day sum:** S7(d) is NF summed over d−6..d.
- **z-score:** Z(d) = (S7(d) − mean) / sd of the previous 365 S7 values (ddof 1, at least 330 values needed).
- **Decision:** at 00:00 UTC on day D, go to cash if Z(D−2) > 2, otherwise hold BTC.
- **Minimum stay:** 7 days.
- **Engine:** the state machine starts on 2018-03-01. Returns, costs, metrics, the bootstrap (block 30, B = 2000, seed 20261214) and Holm all reuse DEV-023's `research/regime_filter/core.py`.
- **Robustness:** the same rule with Z(D−9).

## 3. Test results (2023-01-01 .. 2026-11-30, 1,430 days)

| | R4 lag 2 @0.2% | R4 lag 2 @0.5% | R4 lag 9 @0.2% | BTC hold @0.2% |
|---|---|---|---|---|
| Net return | **+350.8%** | +325.7% | +279.3% | +259.6% |
| Sharpe (daily, √365) | **1.074** | 1.041 | 0.987 | 0.937 |
| Max drawdown | −47.2% | −48.1% | −46.5% | −53.0% |
| Switches / days in BTC | 18 / 95.6% | 18 / 95.6% | 18 / 95.6% | 0 / 100% |
| Bootstrap p (one-sided) | **0.0095** | 0.0285 | 0.404 | — |

### Criteria (DEV-023 C1-C5; C5 = unadjusted p because this is one test)

| Criterion | Lag 2 @0.2% | Lag 2 @0.5% | Lag 9 @0.2% |
|---|---|---|---|
| C1 Sharpe > hold | ✅ | ✅ | ✅ |
| C2 MDD ≥ 25% shallower (needs ≤ 39.8%) | ❌ 47.2% | ❌ 48.1% | ❌ 46.5% |
| C3 return ≥ 70% of hold | ✅ | ✅ | ✅ |
| C4 every year: MDD not deeper and return condition; Sharpe better in ≥ 3/4 years | ❌ (2024 MDD, 2025 return; Sharpe 3/4) | ❌ | ❌ (Sharpe only 2/4) |
| C5 p < 0.05 | ✅ 0.0095 | ✅ 0.0285 | ❌ 0.404 |
| **Result** | **FAIL** | **FAIL** | **FAIL** |

- **Spells:** 9 risk-off spells (≥ 5), so the spell rule does not bind.
- **Verdict rule:** the plan's verdict is FAIL whenever C1-C5 fail at lag 2. Lag 9 would have turned a PASS into INCONCLUSIVE.

### Holm across R1-R4 (same test window; R1-R3 p-values from `docs/dev-023-test-results.json`)

| Rule | raw p @0.2% | Holm p @0.2% | raw p @0.5% | Holm p @0.5% |
|---|---|---|---|---|
| R1 stablecoin growth | 0.552 | 1.000 | 0.610 | 1.000 |
| R2 crowded funding | 0.840 | 1.000 | 0.921 | 1.000 |
| R3 extreme greed | 0.276 | 0.829 | 0.336 | 1.000 |
| **R4 exchange netflow** | **0.0095** | **0.038** | 0.0285 | 0.114 |

R4 is the first regime rule whose Sharpe gain survives Holm at the primary cost. It does not survive at 0.5%.

### DEV-025 beat rule vs PB1 (100% BTC, 0.15% per side entry and exit; weekly Sharpe; tax case a only, so provisional)

| | Net CAGR | Weekly Sharpe | Max DD | Years Sharpe > PB1 | Beats PB1 |
|---|---|---|---|---|---|
| PB1 | 38.6% | 0.925 | −53.0% | — | — |
| R4 lag 2 @0.2% | 46.8% | 1.058 | −47.2% | 3/4 (not 2025) | **yes** |
| R4 lag 2 @0.5% | 44.6% | 1.027 | −48.1% | 3/4 (not 2025) | **yes** |
| R4 lag 9 @0.2% | 40.5% | 0.964 | −46.5% | 3/4 | yes |
| R4 lag 9 @0.5% | 38.3% | 0.933 | −47.4% | 2/4 | no |
| P5 cash | 0% | 0 | 0% | — | — |

R4 beats PB1, but the history verdict is FAIL, so this does not promote it. The plan uses the stricter DEV-023 criteria, and tax cases b and c are not computed.

### Per-year table (test; net return / Sharpe / max drawdown; costs 0.2%)

| Year | R4 lag 2 | BTC hold | R4 lag 9 | Lag-2 year checks |
|---|---|---|---|---|
| 2023 | +173.7% / 2.57 / −20.0% | +155.1% / 2.35 / −20.0% | +137.6% / 2.20 / −20.0% | ✅ |
| 2024 | +133.9% / 1.88 / −27.9% | +120.9% / 1.75 / −26.2% | +120.8% / 1.77 / −25.6% | ❌ MDD deeper |
| 2025 | −8.0% / 0.01 / −32.0% | −6.5% / 0.05 / −32.0% | −7.0% / 0.03 / −32.0% | ❌ return and Sharpe below hold |
| 2026 (Jan-Nov) | −23.8% / −0.47 / −32.1% | −32.1% / −0.72 / −39.5% | −22.7% / −0.54 / −32.3% | ✅ |

At 0.5% the same years pass and fail (2024 MDD −28.3% vs −26.2%; 2025 −8.8% vs −6.8%).

### Risk-off spells in the test (lag 2). Every spell lasted exactly the 7-day minimum

| # | Cash from .. to | Trigger Z | BTC during spell (avoided) | BTC max DD in spell | BTC 30 d after re-entry |
|---|---|---|---|---|---|
| 1 | 2023-03-21 .. 03-27 | 2.19 | −2.1% | −4.1% | +4.8% |
| 2 | 2023-12-11 .. 12-17 | 2.16 | −5.5% | −5.8% | +4.3% |
| 3 | 2024-01-13 .. 01-19 | 2.24 | −2.6% | −4.2% | +25.2% |
| 4 | 2024-07-18 .. 07-24 | 3.56 | +2.0% (missed) | −4.1% | −2.0% |
| 5 | 2024-12-26 .. 2025-01-01 | 2.05 | −4.9% | −6.7% | +8.3% |
| 6 | 2025-07-17 .. 07-23 | 2.25 | +0.1% (missed) | −1.6% | −1.5% |
| 7 | 2026-01-24 .. 01-30 | 2.12 | −6.0% | −6.0% | **−21.9%** (back in before the early-February fall of −16.2% in one week) |
| 8 | 2026-02-07 .. 02-13 | 3.13 | −2.4% | −6.1% | +5.8% |
| 9 | 2026-06-04 .. 06-10 | 2.04 | −4.1% | −5.1% | +4.3% |

**What happened**
- **Lag 2:** in 7 of 9 spells BTC fell while R4 was in cash, but only by 2-6%. Every spell ended after the 7-day minimum, and none sidestepped a large decline. In spell 7, R4 re-entered on 2026-01-31, just before BTC fell 16.2% in the following week (2026-01-31..02-06).
- **Lag 9:** the same 9 triggers, 7 days later. Only 4 of 9 spells see BTC fall. The lag-9 total is held up by one spell, 2026-01-31..02-06 (BTC −16.2%), so that result is luck of timing rather than the signal.

**Reading:** the information in a netflow spike, if real, fades within about a week. That is too short to cut drawdowns by 25%, and too short to survive a revision-sized delay.

### Development period (2019-2022; run once, descriptive only)

| | R4 lag 2 @0.2% | R4 lag 9 @0.2% | BTC hold |
|---|---|---|---|
| Net return | +275.1% | +207.1% | +345.8% |
| Sharpe | 0.834 | 0.759 | 0.886 |
| Max drawdown | −72.7% | −76.6% | −76.6% |
| Spells / switches | 11 / 22 | 11 / 22 | — |

R4 lagged BTC hold in the development period. It was behind in 2019 and 2020 and ahead in 2021 and 2022. So the test-period Sharpe gain is not stable across periods either.

## 4. Caveat: the flow history is NOT point-in-time

Coin Metrics assigns exchange addresses using labels that are revised after the fact. When a new exchange wallet is identified, past flows to and from it are re-labelled. **The flows used for every past decision here are today's view of history, not what was knowable on the decision day.** A backtest on such data can show an edge that no real-time user could have had.

The checks done here are partial mitigations only:
- The CSV (May 2026) and API (December 2026) vintages agree exactly on all common days. This rules out revisions between those two dates only.
- The pre-registered 7-day extra lag removes the significance (p 0.0095 → 0.40). That is consistent with a short-lived real effect, and equally consistent with a revision artefact. This test cannot tell the two apart.

## 5. Ranked next steps (proposal; none started)

1. **Close R4 as FAIL; do not tune it.** Searching lag, threshold or window on 2023-2026 after seeing these results would be data-snooping on a window already used four times. The lag-9 collapse is the warning sign.
2. **Run the pre-registered forward holdout after 2027-03** with the same code and plan: `python -m research.netflow_regime.run --period holdout` once the 2027-02 data exist. The plan's holdout refresh rule also re-pulls the API and compares the 2023-2026 rows with the frozen file. That gives a real (if small) measurement of label revisions over three months, at no cost. Since the history verdict is FAIL, the holdout is informative only.
3. **If the owner wants to keep netflow alive:** first build a point-in-time archive. Store each day's API response (about 0.3 KB per day), with an owner-approved collector like DEV-028, since workers must not create scheduled tasks. Revisit only with a fresh, pre-registered forward window. Without point-in-time data, no historical netflow result can be trusted.
4. **Stop adding regime rules on the 2023-2026 window.** R1-R4 all fail the DEV-023 bar. R4 is the closest (C1, C3 and C5 pass; it beats PB1) but fails on drawdown, and so did F1 and R1. A fifth rule on the same window would add multiplicity faster than evidence. Effort is better spent on genuinely forward tests (DEV-026/027 style).

## 6. Tests

Command: `python -m unittest tests.test_netflow_regime`. Result: **11 tests, OK**. pytest is not installed in this environment's interpreters.

The tests are synthetic only. They cover:
- S7 and z-score arithmetic: the current day is excluded, ddof 1, and at least 330 history values are required;
- no lookahead: a spike on day *t* is invisible at *t* and *t+1*, and acts at *t+2* (or *t+9*);
- the minimum stay and undefined-signal handling;
- spell counting, including a spell already running at the window start;
- the verdict logic (FAIL / PASS / INCONCLUSIVE);
- PB1 entry and exit costs and the weekly Sunday-close Sharpe;
- the plan hash, including on a CRLF checkout, and code constants equal to the plan.
