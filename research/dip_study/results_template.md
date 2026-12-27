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

{{verdict}}

{{test}}

Difference from D0 and the Sharpe gap to the equal-exposure mix (block bootstrap; 30-day blocks for Sharpe):

{{diff}}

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

{{dev}}

Replication of D0, D2 and D4 (information only; it cannot rescue a failed test; D1 and D3 have no data in these years):

{{rep}}

- In every window, D0 trades earned less than an average 14-day BTC holding: −2.1% per trade in development, −0.4%
  in the test and −3.8% in replication. The dip entry did not add return in any of the three periods.
- Replication D2 shows p < 0.0001 on **5 trades**. This is the small-n bootstrap artefact described in §3, not
  evidence. Its 5 trades lost to the equal-exposure mix on Sharpe (0.62 against 1.88), and its drawdown was deeper.
- Development D3 had a positive excess (+5.5% on 5 trades, p 0.33). It did not repeat in the test (−1.7% on 9 trades).

## 5. ETH repeat (information only; same signals, ETH prices; no verdict, not counted)

Development 2018-02..2021-12:

{{eth_dev}}

Test 2022-01..2026-11:

{{eth_test}}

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

{{income}}

PB1 (100% BTC hold) over the same window: +28.3% (CAGR 5.2%), Sharpe 0.35, max drawdown 66.9%.

**Could this ever serve as income?** Not on this evidence. D0 trades about 6 times a year and is invested 23% of the
time. It had two losing years out of five (−21% and −18%), ended slightly negative before tax, lost about 9% after
tax, and spent up to 545 days below its previous peak. The filtered rules trade 0.6–2.7 times a year, too rarely to
produce a regular income. Four of the five rules (all but D2) ended the window below where they started.

**Owner planning limit** (decided 2026-12-27: at most a 5% chance of a fall deeper than 30% over 5 years). These
are block-bootstrap resamples of each rule's own 2022–2026 daily returns (30-day blocks, 2,000 paths of 1,826 days):

{{planning}}

D2 and D4 come close to the limit only because they hold BTC 2–4% of the time; D4 does so while losing money.
The sample is one 4.9-year window, so these chances are rough.

## 8. Event list (test window)

Every window's full trade list (signal, entry, exit, prices, gross and net) is in `docs/dev-040-results.json`
under `windows.<window>.rules.<rule>.trades`.

{{events}}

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
