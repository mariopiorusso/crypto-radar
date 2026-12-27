# DEV-040 results: buy BTC after a sharp fall (five pre-registered dip rules)

**Date:** 2026-12-27. Offline historical simulation only: no trading, keys, capital, spending, deployment or
scanner/scoring/alert/snapshot change. Not investment advice. **Realised profit or loss: none.**
Plan: `docs/prereg/dev-040-plan.json` (PR-DEV040-v1), SHA-256
`bb1cd79028419dc0ceb170183aeaa937e19470a7a35fd9ad234ac0e3d8cc6dc6`, committed in `9bf2635` before any
post-dip return was computed. Full numbers and the event list are in `docs/dev-040-results.json`. Code: `research/dip_study/`.

## 0. Plain answer

1. **No.** Buying BTC after a 7-day fall of 10% or more did **not** beat holding BTC for the same 14 days in the
   2022-01..2026-11 test. **D0 (every dip): FAIL** on 30 trades. It averaged +0.40% net per trade against an average
   14-day BTC return of +0.76%. Excess −0.36% [−2.75, +3.14], Holm p = 1.0. Its Sharpe was 0.13, against 0.38 for a
   constant BTC/cash mix with the same 23% exposure, and its drawdown was deeper (33% against 20%).
2. **The free information did not separate good dips from bad ones.** D1 (fear), D2 (geopolitical shock), D3
   (negative funding) and D4 (year-end) had only 13, 5, 9 and 3 test trades. All four are **INCONCLUSIVE**, as the plan
   requires below 20 trades. On the numbers they would also have failed criteria (a), (b) and (c). Only D2 had a
   positive mean, +3.3% per trade on 5 trades, with an interval that includes zero.
3. **Not an income source.** D0 lost 21% in 2022 and 18% in 2026, and stayed below its previous peak for 545 days
   after tax. Over the whole test window it ended at −1.8% before tax and −9.1% after the flat 31% tax parameter.
   Holding BTC (PB1) made +28%.
4. **Rules tested since DEV-021: 28. Passes: 0.** Chance alone would give about 1.4 false passes (§6).

## 1. Data, publication delays and no-lookahead (AC-01, AC-02)

All four sources were free and keyless and were fetched with a generic User-Agent. Total download: 6.2 MB.
Checksums are in `docs/dev-040-step1-access.json`. The runner refuses to compute if any input or the plan differs.

| Source | What | Coverage | When a value is really known | Used at the decision (close of day D = 00:00 UTC D+1) |
|---|---|---|---|---|
| Coin Metrics community `PriceUSD` (btc, eth) | daily reference price | BTC 2010-07-18..2026-12-26, ETH 2015-08-08..; no gaps | row D = price at 00:00 UTC D+1 | rows D and D−7 (dip); trades at later closes |
| alternative.me Fear & Greed | daily index | 2018-02-01..2026-12-27; 4 missing days | row stamped 00:00 UTC of day d, present on day d | FG(D), one full day old; FG(D+1) is never used |
| Binance BTCUSDT funding (fapi 2019, monthly archive 2020-01..2026-11, all 83 zips match `.CHECKSUM`) | 8-hourly settled rate | 2019-09-10..2026-11-30 | at settlement time | the 9 settlements in [close−72 h, close); the one at the close is excluded |
| Caldara–Iacoviello daily GPR (`data_gpr_daily_recent.dta`, `GPRD`) | daily index | 1985-01-01..2026-12-21 | file updated **every Monday** (next business day after a holiday); the 21 Dec 2026 file ends on 21 Dec | newest usable day = the Sunday before the latest Monday ≤ D−1, a 2–8 day lag |

No rule was dropped. Unit tests check the timing (`tests/test_dev040_dip_study.py`): the funding settlement at
the close is ignored, and a GPR value after the usable day does not change the decision.

**GPR vintage limit:** the GPR file is today's vintage. The site says recent values are preliminary and that
older values can be revised slightly. In the earlier years this daily series was not published live in this form.
The 2–8 day lag reproduces the publication delay, but not past revisions.

## 2. Rules and pass criteria (verbatim from the plan)

A dip is a 7-day BTC return of −10% or worse at the daily close. Buy at the next daily close, hold 14 days, no new
entry while holding, cash at 0% otherwise. D0 every dip; D1 dip and Fear & Greed ≤ 20; D2 dip and 7-day mean GPR
above the 95th percentile of its previous 365 days; D3 dip and negative mean funding over the previous 3 days;
D4 dip between 15 November and 31 December.

> Pass criteria, fixed now, at 0.3% round trip: (a) mean net return per trade above the average 14-day BTC return of the same window, Holm p < 0.05 over the rules; (b) positive net mean in both test halves; (c) whole-period Sharpe above a constant BTC/cash mix with the same average exposure, and drawdown no deeper; (d) still positive at 0.6%. Fewer than 20 separate test trades means INCONCLUSIVE, never PASS.

How the plan made these operational: block bootstrap of the time-ordered trade excess (blocks of 3 trades, 10,000
resamples), with a one-sided centred p-value. Holm over D0–D4. Halves split by signal day at 2024-06-15/16. The mix is
rebalanced monthly at 0.15% per side. For (d), the excess over the 14-day benchmark must stay above zero at 0.6%.

## 3. Test 2022-01-01..2026-11-30 (run once; decides the verdict)

| Rule | Test trades | (a) excess > 0, Holm p < 0.05 | (b) both halves > 0 | (c) Sharpe > mix and DD no deeper | (d) excess > 0 at 0.6% | Verdict |
|---|---|---|---|---|---|---|
| D0 every dip | 30 | no (excess -0.36%, Holm p 1.0000) | no (17 tr +0.79%, 13 tr -0.12%) | no (Sharpe 0.13 vs 0.38; DD 33.1% vs 19.9%) | no (-0.67%) | **FAIL** |
| D1 dip + Fear & Greed <= 20 | 13 | no (excess -1.78%, Holm p 1.0000) | no (7 tr +0.40%, 6 tr -2.66%) | no (Sharpe -0.06 vs 0.38; DD 32.6% vs 8.9%) | no (-2.08%) | **INCONCLUSIVE** |
| D2 dip + 7-day GPR > 95th pct of 365 d | 5 | no (excess +2.49%, Holm p 0.5819) | no (3 tr +6.93%, 2 tr -2.25%) | no (Sharpe 0.28 vs 0.39; DD 21.6% vs 3.5%) | yes (+2.18%) | **INCONCLUSIVE** |
| D3 dip + negative 3-day funding | 9 | no (excess -1.72%, Holm p 1.0000) | no (7 tr +0.18%, 2 tr -4.93%) | no (Sharpe -0.04 vs 0.39; DD 27.8% vs 6.2%) | no (-2.02%) | **INCONCLUSIVE** |
| D4 dip on 15 Nov..31 Dec | 3 | no (excess -6.32%, Holm p 1.0000) | no (0 tr n/a, 3 tr -5.56%) | no (Sharpe -0.51 vs 0.39; DD 19.5% vs 2.1%) | no (-6.60%) | **INCONCLUSIVE** |

| Rule | Trades | Mean net/trade (0.3%) [95% CI] | Excess vs avg 14-day BTC [95% CI] | Raw p | Holm p (this window) | Win rate | Exposure | Rule Sharpe / max DD | Equal-exposure mix Sharpe / max DD |
|---|---|---|---|---|---|---|---|---|---|
| D0 every dip | 30 | +0.40% [-2.0, +3.9] | -0.36% [-2.7, +3.1] | 0.6805 | 1.0000 | 40% | 23.4% | 0.13 / 33.1% | 0.38 / 19.9% |
| D1 dip + Fear & Greed <= 20 | 13 | -1.02% [-4.9, +4.5] | -1.78% [-5.6, +3.7] | 0.8478 | 1.0000 | 31% | 10.1% | -0.06 / 32.6% | 0.38 / 8.9% |
| D2 dip + 7-day GPR > 95th pct of 365 d | 5 | +3.26% [-1.2, +8.0] | +2.49% [-2.0, +7.3] | 0.1164 | 0.5819 | 60% | 3.9% | 0.28 / 21.6% | 0.39 / 3.5% |
| D3 dip + negative 3-day funding | 9 | -0.96% [-3.0, +0.6] | -1.72% [-3.7, -0.2] | 0.8763 | 1.0000 | 22% | 7.0% | -0.04 / 27.8% | 0.39 / 6.2% |
| D4 dip on 15 Nov..31 Dec | 3 | -5.56% [-5.6, -5.6] | -6.32% [-6.3, -6.3] | 1.0000 | 1.0000 | 0% | 2.3% | -0.51 / 19.5% | 0.39 / 2.1% |
| PB1 BTC hold | - | - | - | - | - | - | 100% | 0.35 / 66.9% (total +28%) | - |

Average 14-day BTC return of the window (benchmark of (a)): +0.76%.

Difference from D0 and the Sharpe gap to the equal-exposure mix (block bootstrap; 30-day blocks for Sharpe):

| Rule | Mean net minus D0 (test) | 95% CI | Sharpe(rule) - Sharpe(mix), 95% CI |
|---|---|---|---|
| D0 | - | - | [-1.18, +0.63] |
| D1 | -1.41% | [-6.8, +4.6] | [-1.43, +0.44] |
| D2 | +2.86% | [-4.0, +8.3] | [-1.27, +0.93] |
| D3 | -1.36% | [-5.8, +1.3] | [-1.48, +0.36] |
| D4 | -5.96% | [-9.5, -3.6] | [-1.84, +0.12] |

**How to read it:**
- D0's two halves had opposite signs: +0.79% on 17 trades in 2022-01..2024-06, then −0.12% on 13 trades. Only 40%
  of D0 trades made money after cost, and the median trade lost 0.4%.
- D2 (geopolitical shock) is the only rule with a positive excess. It has 5 trades, and 3 of them were in 2022.
  With so few trades the interval [−2.0%, +7.3%] includes zero, and the second half is negative. That counts as
  no evidence, not weak evidence.
- D4 had 3 trades, all losses. Its interval is a single point because a 3-trade list has only one block; it carries
  no statistical information.
- **Bootstrap caveat for small n:** with fewer than about 10 trades, blocks of 3 can only produce a handful of
  distinct resamples. The p-values and intervals of D2, D3 and D4 (and of the small-n rows below) are therefore not
  reliable. The 20-trade minimum in the plan exists for this reason.

## 4. Development 2018-02..2021-12 (run once, code check) and replication 2012-01..2017-12

Development (D3 can only fire from 2019-09-13):

| Rule | Trades | Mean net/trade (0.3%) [95% CI] | Excess vs avg 14-day BTC [95% CI] | Raw p | Holm p (this window) | Win rate | Exposure | Rule Sharpe / max DD | Equal-exposure mix Sharpe / max DD |
|---|---|---|---|---|---|---|---|---|---|
| D0 every dip | 35 | +0.84% [-3.9, +5.7] | -2.07% [-6.8, +2.7] | 0.7934 | 1.0000 | 46% | 34.3% | 0.21 / 73.4% | 0.89 / 31.3% |
| D1 dip + Fear & Greed <= 20 | 18 | +1.42% [-2.2, +4.0] | -1.49% [-5.1, +1.1] | 0.6783 | 1.0000 | 56% | 17.6% | 0.31 / 45.3% | 0.89 / 16.9% |
| D2 dip + 7-day GPR > 95th pct of 365 d | 4 | -1.18% [-1.8, +1.1] | -4.10% [-4.7, -1.8] | 1.0000 | 1.0000 | 50% | 3.9% | -0.02 / 19.4% | 0.89 / 3.9% |
| D3 dip + negative 3-day funding | 5 | +8.42% [+4.3, +18.3] | +5.51% [+1.4, +15.4] | 0.3323 | 1.0000 | 80% | 4.9% | 0.60 / 16.7% | 0.89 / 4.9% |
| D4 dip on 15 Nov..31 Dec | 6 | -4.43% [-6.4, +3.9] | -7.35% [-9.4, +1.0] | 1.0000 | 1.0000 | 33% | 5.9% | -0.32 / 35.3% | 0.89 / 5.8% |
| PB1 BTC hold | - | - | - | - | - | - | 100% | 0.90 / 72.4% (total +361%) | - |

Average 14-day BTC return of the window (benchmark of (a)): +2.92%.

Replication of D0, D2 and D4 (information only; it cannot rescue a failed test; D1 and D3 have no data in these years):

| Rule | Trades | Mean net/trade (0.3%) [95% CI] | Excess vs avg 14-day BTC [95% CI] | Raw p | Holm p (this window) | Win rate | Exposure | Rule Sharpe / max DD | Equal-exposure mix Sharpe / max DD |
|---|---|---|---|---|---|---|---|---|---|
| D0 every dip | 42 | +3.33% [-0.4, +5.7] | -3.76% [-7.5, -1.4] | 0.9753 | 1.0000 | 64% | 26.8% | 0.57 / 46.7% | 1.93 / 33.7% |
| D2 dip + 7-day GPR > 95th pct of 365 d | 5 | +11.30% [+4.4, +11.4] | +4.20% [-2.7, +4.3] | <0.0001 | 0.0003 | 80% | 3.2% | 0.62 / 11.4% | 1.88 / 5.3% |
| D4 dip on 15 Nov..31 Dec | 5 | +9.35% [+3.6, +19.6] | +2.26% [-3.5, +12.5] | 0.5594 | 1.0000 | 60% | 3.2% | 0.38 / 46.2% | 1.88 / 5.3% |
| PB1 BTC hold | - | - | - | - | - | - | 100% | 1.94 / 84.5% (total +294760%) | - |

Average 14-day BTC return of the window (benchmark of (a)): +7.09%.

- In every window, D0 trades earned less than an average 14-day BTC holding: −2.1% per trade in development, −0.4%
  in the test and −3.8% in replication. The dip entry did not add return in any of the three periods.
- Replication D2 shows p < 0.0001 on **5 trades**. This is the small-n bootstrap artefact described in §3, not
  evidence. Its 5 trades lost to the equal-exposure mix on Sharpe (0.62 against 1.88), and its drawdown was deeper.
- Development D3 had a positive excess (+5.5% on 5 trades, p 0.33). It did not repeat in the test (−1.7% on 9 trades).

## 5. ETH repeat (information only; same signals, ETH prices; no verdict, not counted)

Development 2018-02..2021-12:

| Rule | Trades | Mean net/trade (0.3%) [95% CI] | Excess vs avg 14-day BTC [95% CI] | Raw p | Holm p (this window) | Win rate | Exposure | Rule Sharpe / max DD | Equal-exposure mix Sharpe / max DD |
|---|---|---|---|---|---|---|---|---|---|
| D0 every dip | 43 | -1.44% [-6.0, +3.1] | -5.07% [-9.6, -0.5] | 0.9868 | 1.0000 | 47% | 42.1% | -0.14 / 87.6% | 0.84 / 59.0% |
| D1 dip + Fear & Greed <= 20 | 22 | +1.31% [-5.2, +5.9] | -2.31% [-8.8, +2.3] | 0.6461 | 1.0000 | 64% | 21.5% | 0.27 / 72.1% | 0.84 / 35.5% |
| D2 dip + 7-day GPR > 95th pct of 365 d | 3 | -1.70% [-1.7, -1.7] | -5.32% [-5.3, -5.3] | 1.0000 | 1.0000 | 33% | 2.9% | -0.05 / 20.3% | 0.83 / 5.7% |
| D3 dip + negative 3-day funding | 6 | +9.14% [+6.2, +12.0] | +5.51% [+2.6, +8.4] | <0.0001 | 0.0005 | 83% | 5.9% | 0.66 / 20.2% | 0.83 / 11.1% |
| D4 dip on 15 Nov..31 Dec | 6 | +0.01% [-3.7, +9.9] | -3.61% [-7.3, +6.3] | 0.9387 | 1.0000 | 50% | 5.9% | -0.01 / 42.0% | 0.83 / 11.1% |
| PB1 BTC hold | - | - | - | - | - | - | 100% | 0.81 / 92.5% (total +236%) | - |

Average 14-day ETH return of the window (benchmark of (a)): +3.63%.

Test 2022-01..2026-11:

| Rule | Trades | Mean net/trade (0.3%) [95% CI] | Excess vs avg 14-day BTC [95% CI] | Raw p | Holm p (this window) | Win rate | Exposure | Rule Sharpe / max DD | Equal-exposure mix Sharpe / max DD |
|---|---|---|---|---|---|---|---|---|---|
| D0 every dip | 39 | -1.03% [-3.6, +2.6] | -1.40% [-4.0, +2.2] | 0.8898 | 1.0000 | 44% | 30.4% | -0.10 / 61.9% | 0.13 / 28.9% |
| D1 dip + Fear & Greed <= 20 | 17 | -5.28% [-10.5, +0.9] | -5.65% [-10.8, +0.5] | 0.9840 | 1.0000 | 29% | 13.3% | -0.53 / 70.7% | 0.14 / 13.3% |
| D2 dip + 7-day GPR > 95th pct of 365 d | 6 | +2.46% [-6.2, +11.1] | +2.10% [-6.5, +10.7] | 0.0625 | 0.3125 | 50% | 4.7% | 0.19 / 35.7% | 0.14 / 4.8% |
| D3 dip + negative 3-day funding | 11 | -0.41% [-6.3, +5.3] | -0.78% [-6.7, +4.9] | 0.5392 | 1.0000 | 36% | 8.6% | 0.02 / 36.3% | 0.14 / 8.7% |
| D4 dip on 15 Nov..31 Dec | 5 | +0.74% [-3.0, +4.6] | +0.37% [-3.4, +4.2] | 0.2232 | 0.8927 | 60% | 3.9% | 0.10 / 16.5% | 0.14 / 4.0% |
| PB1 BTC hold | - | - | - | - | - | - | 100% | 0.10 / 74.1% (total -55%) | - |

Average 14-day ETH return of the window (benchmark of (a)): +0.37%.

ETH D0 lost to the ETH 14-day average in both periods (−5.1% and −1.4% per trade). ETH D3 in development
(6 trades, p < 0.0001) is again the small-n artefact, and it reversed in the test (−0.8% on 11 trades).

## 6. Rules tested since DEV-021 and false passes expected by chance (AC-04)

Counted as in `docs/research-summary-2027-01.md` §2. DEV-037, DEV-038 and DEV-039 were descriptive and tested no rule.
The development, replication and ETH runs are not counted.

| | Rules | Passes | Expected false passes at p < 0.05 | Chance of at least one false pass |
|---|---|---|---|---|
| Before this task (DEV-021..DEV-036) | 23 | 0 | 1.15 | 69% |
| This task (D0–D4, test 2022-01..2026-11) | 5 | 0 | 0.25 | 23% |
| **Total since DEV-021** | **28** | **0** | **1.40** | **76%** |

Counting the roughly 25 earlier snapshot, scanner and shadow rules gives about 53 rules, 2.65 expected false passes
and 0 passes.

## 7. Income view (test window, 0.3% round trip; AC-03)

Yearly return of the whole capital (cash at 0% when not in a trade). The tax is the flat 31% tax parameter on
realised gains at each exit, with losses carried forward inside the window.

| Rule | Trades/yr | Time invested | 2022 | 2023 | 2024 | 2025 | 2026 (to 30 Nov) | Whole window | Worst year | Most losing trades in a row | Longest below previous peak |
|---|---|---|---|---|---|---|---|---|---|---|---|
| D0 before tax | 6.1 | 23% | -21.0% | +38.4% | +5.5% | +3.2% | -17.6% | -1.8% | 2022 -21.0% | 4 | 421 days |
| D0 after flat 31% tax parameter | 6.1 | 23% | -21.0% | +34.2% | +1.8% | +2.1% | -17.6% | -9.1% | 2022 -21.0% | 4 | 545 days |
| D1 before tax | 2.6 | 10% | -1.5% | +0.0% | +10.6% | -6.6% | -18.8% | -17.4% | 2026 -18.8% | 5 | 1096 days |
| D1 after flat 31% tax parameter | 2.6 | 10% | -4.0% | +0.0% | +10.6% | -6.6% | -18.8% | -19.5% | 2026 -18.8% | 5 | 1096 days |
| D2 before tax | 1.0 | 4% | +21.3% | +0.0% | +0.0% | -4.5% | +0.0% | +15.8% | 2025 -4.5% | 2 | 1735 days |
| D2 after flat 31% tax parameter | 1.0 | 4% | +14.6% | +0.0% | +0.0% | -4.5% | +0.0% | +9.4% | 2025 -4.5% | 2 | 1735 days |
| D3 before tax | 1.8 | 7% | +0.8% | -1.1% | +0.0% | -0.4% | -9.5% | -10.0% | 2026 -9.5% | 5 | 1660 days |
| D3 after flat 31% tax parameter | 1.8 | 7% | -2.6% | -1.1% | +0.0% | -0.4% | -9.5% | -13.1% | 2026 -9.5% | 5 | 1735 days |
| D4 before tax | 0.6 | 2% | +0.0% | +0.0% | -5.5% | -2.7% | -8.5% | -15.9% | 2026 -8.5% | 3 | 693 days |
| D4 after flat 31% tax parameter | 0.6 | 2% | +0.0% | +0.0% | -5.5% | -2.7% | -8.5% | -15.9% | 2026 -8.5% | 3 | 693 days |

PB1 (100% BTC hold) over the same window: +28.3% (CAGR 5.2%), Sharpe 0.35, max drawdown 66.9%.

**Could this ever serve as income?** Not on this evidence. D0 trades about 6 times a year and is invested 23% of the
time. It had two losing years out of five (−21% and −18%), ended slightly negative before tax, lost about 9% after
tax, and spent up to 545 days below its previous peak. The filtered rules trade 0.6–2.7 times a year, too rarely to
produce a regular income. Four of the five rules (all but D2) ended the window below where they started.

**Owner planning limit** (decided 2026-12-27: at most a 5% chance of a fall deeper than 30% over 5 years). These
are block-bootstrap resamples of each rule's own 2022–2026 daily returns (30-day blocks, 2,000 paths of 1,826 days):

| Series (test window daily returns) | Chance of a drawdown deeper than 30% over 5 years (block bootstrap) | Observed max drawdown 2022-01..2026-11 | Within the planning limit (<= 5%)? |
|---|---|---|---|
| D0 | 84.7% | 33.1% | no |
| D1 | 63.9% | 32.6% | no |
| D2 | 6.3% | 21.6% | no |
| D3 | 28.0% | 27.8% | no |
| D4 | 2.4% | 19.5% | yes |
| PB1 BTC hold | 100.0% | 66.9% | no |

D2 and D4 come close to the limit only because they hold BTC 2–4% of the time; D4 does so while losing money.
The sample is one 4.9-year window, so these chances are rough.

## 8. Event list (test window)

Every window's full trade list (signal, entry, exit, prices, gross and net) is in `docs/dev-040-results.json`
under `windows.<window>.rules.<rule>.trades`.

| Window | Rule | Signal day | 7-day return at signal | Entry | Exit | Gross | Net 0.3% |
|---|---|---|---|---|---|---|---|
| test | D0 | 2022-01-07 | -10.4% | 2022-01-08 | 2022-01-22 | -16.3% | -16.5% |
| test | D0 | 2022-01-22 | -19.0% | 2022-01-23 | 2022-02-06 | +16.8% | +16.4% |
| test | D0 | 2022-02-21 | -13.0% | 2022-02-22 | 2022-03-08 | +1.4% | +1.1% |
| test | D0 | 2022-03-08 | -12.7% | 2022-03-09 | 2022-03-23 | +1.8% | +1.5% |
| test | D0 | 2022-04-11 | -15.3% | 2022-04-12 | 2022-04-26 | -5.0% | -5.3% |
| test | D0 | 2022-05-08 | -11.4% | 2022-05-09 | 2022-05-23 | -4.5% | -4.8% |
| test | D0 | 2022-06-12 | -10.3% | 2022-06-13 | 2022-06-27 | -7.0% | -7.3% |
| test | D0 | 2022-07-02 | -10.4% | 2022-07-03 | 2022-07-17 | +8.0% | +7.7% |
| test | D0 | 2022-08-19 | -14.3% | 2022-08-20 | 2022-09-03 | -6.4% | -6.6% |
| test | D0 | 2022-09-18 | -10.6% | 2022-09-19 | 2022-10-03 | +0.4% | +0.1% |
| test | D0 | 2022-11-09 | -21.8% | 2022-11-10 | 2022-11-24 | -5.5% | -5.7% |
| test | D0 | 2023-03-09 | -13.3% | 2023-03-10 | 2023-03-24 | +35.7% | +35.3% |
| test | D0 | 2023-04-21 | -10.4% | 2023-04-22 | 2023-05-06 | +3.9% | +3.5% |
| test | D0 | 2023-08-18 | -11.4% | 2023-08-19 | 2023-09-02 | -0.9% | -1.2% |
| test | D0 | 2024-01-18 | -11.0% | 2024-01-19 | 2024-02-02 | +3.7% | +3.4% |
| test | D0 | 2024-03-19 | -13.2% | 2024-03-20 | 2024-04-03 | -2.5% | -2.8% |
| test | D0 | 2024-04-15 | -11.6% | 2024-04-16 | 2024-04-30 | -4.9% | -5.2% |
| test | D0 | 2024-07-07 | -10.6% | 2024-07-08 | 2024-07-22 | +19.1% | +18.8% |
| test | D0 | 2024-08-03 | -10.9% | 2024-08-04 | 2024-08-18 | +0.8% | +0.5% |
| test | D0 | 2024-09-01 | -11.1% | 2024-09-02 | 2024-09-16 | -1.6% | -1.9% |
| test | D0 | 2024-12-23 | -10.4% | 2024-12-24 | 2025-01-07 | -1.7% | -2.0% |
| test | D0 | 2025-02-26 | -13.1% | 2025-02-27 | 2025-03-13 | -4.2% | -4.4% |
| test | D0 | 2025-03-13 | -10.1% | 2025-03-14 | 2025-03-28 | +0.2% | -0.1% |
| test | D0 | 2025-04-08 | -10.4% | 2025-04-09 | 2025-04-23 | +13.3% | +12.9% |
| test | D0 | 2025-10-15 | -10.2% | 2025-10-16 | 2025-10-30 | -0.1% | -0.4% |
| test | D0 | 2025-11-04 | -10.3% | 2025-11-05 | 2025-11-19 | -12.1% | -12.4% |
| test | D0 | 2025-11-19 | -10.2% | 2025-11-20 | 2025-12-04 | +6.1% | +5.8% |
| test | D0 | 2026-01-31 | -11.8% | 2026-02-01 | 2026-02-15 | -10.8% | -11.0% |
| test | D0 | 2026-06-02 | -12.2% | 2026-06-03 | 2026-06-17 | +0.3% | -0.0% |
| test | D0 | 2026-11-13 | -10.2% | 2026-11-14 | 2026-11-28 | -7.0% | -7.3% |
| test | D1 | 2022-01-07 | -10.4% | 2022-01-08 | 2022-01-22 | -16.3% | -16.5% |
| test | D1 | 2022-01-22 | -19.0% | 2022-01-23 | 2022-02-06 | +16.8% | +16.4% |
| test | D1 | 2022-02-22 | -14.2% | 2022-02-23 | 2022-03-09 | +12.5% | +12.2% |
| test | D1 | 2022-04-12 | -12.2% | 2022-04-13 | 2022-04-27 | -4.7% | -5.0% |
| test | D1 | 2022-05-08 | -11.4% | 2022-05-09 | 2022-05-23 | -4.5% | -4.8% |
| test | D1 | 2022-06-12 | -10.3% | 2022-06-13 | 2022-06-27 | -7.0% | -7.3% |
| test | D1 | 2022-07-02 | -10.4% | 2022-07-03 | 2022-07-17 | +8.0% | +7.7% |
| test | D1 | 2024-08-06 | -15.3% | 2024-08-07 | 2024-08-21 | +10.9% | +10.6% |
| test | D1 | 2025-02-27 | -14.0% | 2025-02-28 | 2025-03-14 | -0.2% | -0.5% |
| test | D1 | 2025-11-16 | -10.0% | 2025-11-17 | 2025-12-01 | -5.9% | -6.2% |
| test | D1 | 2026-01-31 | -11.8% | 2026-02-01 | 2026-02-15 | -10.8% | -11.0% |
| test | D1 | 2026-06-03 | -13.5% | 2026-06-04 | 2026-06-18 | -1.3% | -1.6% |
| test | D1 | 2026-11-13 | -10.2% | 2026-11-14 | 2026-11-28 | -7.0% | -7.3% |
| test | D2 | 2022-01-21 | -15.3% | 2022-01-22 | 2022-02-05 | +18.6% | +18.3% |
| test | D2 | 2022-02-21 | -13.0% | 2022-02-22 | 2022-03-08 | +1.4% | +1.1% |
| test | D2 | 2022-03-08 | -12.7% | 2022-03-09 | 2022-03-23 | +1.8% | +1.5% |
| test | D2 | 2025-02-26 | -13.1% | 2025-02-27 | 2025-03-13 | -4.2% | -4.4% |
| test | D2 | 2025-03-13 | -10.1% | 2025-03-14 | 2025-03-28 | +0.2% | -0.1% |
| test | D3 | 2022-02-22 | -14.2% | 2022-02-23 | 2022-03-09 | +12.5% | +12.2% |
| test | D3 | 2022-05-12 | -20.5% | 2022-05-13 | 2022-05-27 | -2.3% | -2.6% |
| test | D3 | 2022-06-15 | -25.5% | 2022-06-16 | 2022-06-30 | -4.8% | -5.1% |
| test | D3 | 2022-07-02 | -10.4% | 2022-07-03 | 2022-07-17 | +8.0% | +7.7% |
| test | D3 | 2022-08-21 | -11.4% | 2022-08-22 | 2022-09-05 | -7.1% | -7.3% |
| test | D3 | 2022-11-10 | -13.2% | 2022-11-11 | 2022-11-25 | -2.3% | -2.6% |
| test | D3 | 2023-08-21 | -11.2% | 2023-08-22 | 2023-09-05 | -0.8% | -1.1% |
| test | D3 | 2025-10-15 | -10.2% | 2025-10-16 | 2025-10-30 | -0.1% | -0.4% |
| test | D3 | 2026-02-03 | -15.2% | 2026-02-04 | 2026-02-18 | -9.2% | -9.5% |
| test | D4 | 2024-12-23 | -10.4% | 2024-12-24 | 2025-01-07 | -1.7% | -2.0% |
| test | D4 | 2025-11-16 | -10.0% | 2025-11-17 | 2025-12-01 | -5.9% | -6.2% |
| test | D4 | 2026-11-15 | -13.0% | 2026-11-16 | 2026-11-30 | -8.3% | -8.5% |

## 9. Untested by design

Other dip thresholds (−5%, −15%, −20%); other look-backs (3, 14, 30 days); other holding periods (7, 30, 60 days);
other fear, GPR, funding or calendar thresholds; position sizing, scaling in, stop losses; other coins as the traded
asset; intraday entry. None of them were searched. Trying them now on the same history would add false passes (§6).

## 10. Assumptions used (no owner question needed)

- Coin Metrics `PriceUSD` (one series for 2012–2026) instead of Binance klines. It is the same source as DEV-036/037.
- Criterion (d) is read as "the excess over the 14-day benchmark stays above zero at 0.6%", the stricter reading;
  the 0.6% net mean is also shown.
- The equal-exposure mix is rebalanced at month-end at 0.15% per side. PB1 pays 0.15% at entry only.
- ETH uses the BTC Fear & Greed, the GPR and **BTCUSDT** funding, because no ETH funding was downloaded.
- Tax: the flat 31% tax parameter, paid at each exit. Losses are carried forward inside the window, and unused losses
  lapse at the window end.

## 11. Ranked next steps

1. **Close the buy-the-dip line on history.** D0 failed; D1–D4 cannot reach 20 trades in any free history window.
   Do not search other thresholds or holding periods. A forward paper test is **not** recommended, because no rule
   passed. Even if one had, a filtered rule would need roughly 5–20 years to collect 20 forward events.
2. **Add DEV-040 to the research summary:** 28 rules since DEV-021, 0 passes, 1.4 expected false passes.
3. **Keep the effort on allocation (P05/P06).** In every window a constant BTC/cash mix at the same exposure had a
   better Sharpe and a shallower drawdown than buying dips. This matches DEV-023/024/036: timing rules mostly lower
   risk by holding less BTC.
4. **Run the forward checks already scheduled:** DEV-026 (2027-02-15) and DEV-027 (2027-03-29).
5. **Only if the owner later wants geopolitical data again:** a point-in-time GPR archive could be built from the
   site's dated daily vintages. With about one D2 event a year, it would remain information only.
