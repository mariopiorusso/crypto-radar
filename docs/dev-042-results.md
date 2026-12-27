# DEV-042 results: the unchanged DEV-032 exchange-netflow rule (R4) on ETH

**Verdict: FAIL.** Deciding window 2018-09..2022-12: **FAIL**. Replication 2023-01..2026-11: **FAIL**. The same
holds at 0.5% cost.

**Date:** 2026-12-27. Offline historical simulation only: no trading, keys, capital, spending, deployment or
scanner/scoring/alert/snapshot change. Not investment advice.

| Item | Value |
|---|---|
| Plan | `docs/prereg/dev-042-plan.json`, id PR-DEV042-v1. SHA-256 (LF-normalised) `6c24099914f31de8a7ec2ade7127f32e4d5bc455f759a75238b23df5d6677263`, committed in `0860758` before any evaluation |
| Flows | Coin Metrics community API (keyless), `FlowInExNtv`, `FlowOutExNtv`, asset eth, 4,168 daily rows 2015-07-30..2026-12-26. SHA-256 `d661d68f74f888a7cb2b9e2113047d8d98218dd7b9f09fb3a927ca841c487992` |
| Prices | DEV-024 verified Binance spot 1d zips, ETHUSDT and BTCUSDT 2018-01..2026-11. All 214 files equal to `docs/dev-024-file-checksums.csv` |
| Licence | CC BY-NC 4.0 (Coin Metrics, Inc). Use here is non-commercial research with attribution |
| Results | `docs/dev-042-results.json` (summary), `docs/dev-042-deciding-results.json`, `docs/dev-042-replication-results.json`, `docs/dev-042-step1-access.json` |
| Code | `research/netflow_eth/` (fetch, vintage, core, run, summarize). The rule itself is `research/netflow_regime/core.py`, unchanged |

## 0. Plain answer

1. **On ETH, the rule does not pass in either window.** It beat ETH hold on Sharpe and on return in both windows. But
   it did not cut the drawdown by 25% (it was 4-5% shallower). It also failed the per-year check. And the gain was not
   significant: one-sided p was 0.098 in the deciding window and 0.188 in replication.
2. **The edge depends on lag again.** In 2018-2022, adding 7 days of lag turns the Sharpe gain negative (−0.17,
   p 0.93). The net return falls from +595% to +119%, against +324% for ETH hold. This is the same pattern as BTC
   in DEV-032.
3. **The data vintage matters more than the rule.** In May 2026 and December 2026, Coin Metrics published very
   different ETH exchange flows for the same past days. Rerun on the May vintage, the same rule in the same window
   has only 4 of its 14 risk-off spells starting on the same day. It ends *below* ETH hold (Sharpe 0.77 against 0.84,
   +230% against +324%). The deciding-window gain therefore rests on today's exchange labels.
4. **So BTC's p = 0.0095 in DEV-032 looks like luck, not a general netflow effect.** A second asset and earlier years
   do not reproduce it.
5. **Rules tested since DEV-021: 33. Passes: 0.** Chance alone would give about 1.65 false passes (§7).

## 1. Access (step 1, before the plan; AC-01)

- **Flows are still served.** The keyless community API still serves both metrics for ETH. Catalog: `community: true`,
  min_time 2015-07-30, max_time 2026-12-26. The full pull has 4,168 daily rows with **no gaps**, all with status `flash`.
- **CSV vintage.** `csv/eth.csv` on GitHub covers 2015-07-30..2026-05-23 (3,951 days, no gaps). Its last commit was
  2026-05-24. SHA-256 `46b18f3d…f2cc`.
- **Vintage check (flows only, no prices read).** Unlike BTC in DEV-032, where the two vintages were identical, the ETH
  May-2026 and December-2026 vintages **differ on 3,943 of 3,951 common days**:
  - In every year, the median daily change in netflow between vintages is 7,000 to 53,000 ETH. That is about the
    same size as the median daily netflow itself (22,000 to 57,000 ETH; 2026 is smaller, 7,300 against 31,400).
  - Yearly inflow totals moved by −40% (2024), −34% (2025), +16% (2017) and +7% to +8% (2020-2021).
  - The exchange labels were therefore revised heavily within seven months. Details are in
    `docs/dev-042-step1-access.json` (`vintage_by_year_flows_only`).
- **Transfer:** 3.98 MB, under the 30 MB cap. Generic User-Agent `research-client/1.0`.
- **Window start:** ETH flows begin in 2015, so the z-score has a full 365-day history long before 2018-09-01. The
  deciding window starts on 2018-09-01, as planned, and the runner checks this.

## 2. Rule and pass criteria (pre-registered, unchanged from DEV-032)

- **NF** = FlowInExNtv − FlowOutExNtv. **S7** = the sum of NF over the last 7 days.
- **Z** = (S7 − mean) / sd of the previous 365 S7 values (ddof 1, at least 330 needed).
- **Decision:** at 00:00 UTC on day D, hold cash if **Z(D−2) > 2**, otherwise hold ETH.
- **Minimum stay:** 7 days. The state path starts on 2018-03-01.
- **Costs:** 0.2% per switch (primary) and 0.5% (sensitivity), as in DEV-032.
- **Robustness:** the same rule with Z(D−9).

**Pass criteria, per window** (the DEV-032 C1-C5, verbatim in the plan; buy-and-hold = ETH hold):
- **C1:** Sharpe above ETH hold.
- **C2:** max drawdown at least 25% shallower than ETH hold's.
- **C3:** net return at least 70% of ETH hold's (when ETH hold is positive).
- **C4:** in every year, drawdown no deeper and the C3 return condition met; and Sharpe better in at least 75% of the
  years. That is 4 of 5 periods in the deciding window (2018 Sep-Dec plus 2019-2022) and 3 of 4 in replication.
- **C5:** block-bootstrap p < 0.05 (Holm over this task's single rule, so equal to the raw p).
- **C6 (task):** Sharpe above a constant ETH/cash mix with the same average exposure.
- **C7 (task):** the Sharpe gain has the same sign at lag 9.
- **Spells (copied from DEV-032):** fewer than 5 risk-off spells means a window cannot PASS.
- **Overall:** PASS needs both windows to PASS. A pass in only one window is INCONCLUSIVE.

## 3. Verdicts (each window run once; AC-02, AC-03)

| Criterion (0.2%) | Deciding 2018-09..2022-12 | Replication 2023-01..2026-11 |
|---|---|---|
| C1 Sharpe > ETH hold | ✅ 0.960 vs 0.838 | ✅ 0.511 vs 0.444 |
| C2 MDD ≥ 25% shallower | ❌ −75.7% vs −79.3% (needs ≤ 59.5%) | ❌ −64.0% vs −67.6% (needs ≤ 50.7%) |
| C3 return ≥ 70% of hold | ✅ +594.9% vs +324.2% | ✅ +65.1% vs +39.0% |
| C4 per year | ❌ Sharpe better in 3 of 5 (needs 4); 2018 return not above hold | ❌ Sharpe better in 2 of 4 (needs 3) |
| C5 p < 0.05 | ❌ p = 0.098 | ❌ p = 0.188 |
| C6 Sharpe > constant mix | ✅ 0.959 vs 0.835 | ✅ 0.510 vs 0.443 |
| C7 same sign at lag 9 | ❌ −0.167 | ✅ +0.006 |
| Risk-off spells (≥ 5) | 14 | 5 |
| **Window result** | **FAIL** | **FAIL** |

At 0.5% both windows also FAIL. Lag 9 has the wrong sign in both windows at that cost.

### Main numbers (net, 0.2% per switch)

| | Deciding: R4 lag 2 | R4 lag 9 | ETH hold | Mix (w 93.6%) | BTC hold (PB1) |
|---|---|---|---|---|---|
| Net return | **+594.9%** | +119.2% | +324.2% | +333.3% | +135.2% |
| Sharpe (daily, √365) | **0.960** | 0.671 | 0.838 | 0.835 | — |
| Max drawdown | −75.7% | −77.3% | −79.3% | −76.5% | −76.6% |
| Switches / days in ETH | 28 / 93.6% | 28 / 93.6% | 0 / 100% | monthly | — |

| | Replication: R4 lag 2 | R4 lag 9 | ETH hold | Mix (w 97.3%) | BTC hold (PB1) |
|---|---|---|---|---|---|
| Net return | **+65.1%** | +42.1% | +39.0% | +40.3% | +259.3% |
| Sharpe (daily, √365) | **0.511** | 0.451 | 0.444 | 0.443 | — |
| Max drawdown | −64.0% | −67.2% | −67.6% | −66.5% | −53.0% |
| Switches / days in ETH | 10 / 97.3% | 10 / 97.3% | 0 / 100% | monthly | — |

### P-values and intervals (all from block bootstraps)

| Window, cost | Sharpe gain lag 2 (95% interval) | p lag 2 | Holm p (m = 1) | Sharpe gain lag 9 (95%) | p lag 9 | R4 − mix, annual log return (95%) |
|---|---|---|---|---|---|---|
| Deciding 0.2% | +0.121 (−0.061..+0.326) | 0.098 | 0.098 | −0.167 (−0.401..+0.057) | 0.928 | +10.8% (−3.3%..+31.0%) |
| Deciding 0.5% | +0.100 (−0.082..+0.302) | 0.154 | 0.154 | −0.188 (−0.428..+0.034) | 0.949 | +9.0% (−5.1%..+28.9%) |
| Replication 0.2% | +0.067 (−0.053..+0.215) | 0.188 | 0.188 | +0.006 (−0.146..+0.159) | 0.479 | +4.1% (−3.4%..+13.3%) |
| Replication 0.5% | +0.055 (−0.066..+0.202) | 0.233 | 0.233 | −0.006 (−0.162..+0.144) | 0.552 | +3.4% (−4.1%..+12.4%) |

- **How the Sharpe test works:** one-sided paired circular block bootstrap, block 30 days, B = 2000, seed 20261214,
  as in DEV-032. The 95% interval is the percentile interval of the same resamples.
- **How the R4 − mix interval works:** paired block bootstrap of daily log-return differences, block 30, B = 2000.
- **Reading:** every interval includes zero.

### Against BTC hold (DEV-025 beat rule vs PB1; tax case a only)

| Window | R4 net CAGR | PB1 net CAGR | R4 weekly Sharpe | PB1 weekly Sharpe | R4 MDD | PB1 MDD | Years Sharpe > PB1 | Beats PB1 |
|---|---|---|---|---|---|---|---|---|
| Deciding | 56.3% | 21.8% | 0.946 | 0.632 | −75.7% | −76.6% | 2 of 4 full years (needs 3) | no |
| Replication | 13.6% | 38.6% | 0.501 | 0.925 | −64.0% | −53.0% | 2 of 4 (needs 3) | no |

ETH was far ahead of BTC in 2018-2022 and far behind in 2023-2026. Holding ETH with or without the rule is mostly a bet
on ETH against BTC, and that bet changed sign between the windows.

## 4. Per-year table (net return / Sharpe / max drawdown; 0.2%)

| Year | R4 lag 2 | ETH hold | R4 lag 9 | Mix | BTC hold | Lag-2 year checks |
|---|---|---|---|---|---|---|
| 2018 (Sep-Dec) | −53.4% / −1.80 / −68.2% | −53.4% / −1.46 / −71.7% | −65.7% / −2.75 / −71.6% | −50.4% | −47.3% | Sharpe ❌ DD ✅ return ❌ |
| 2019 | +7.1% / 0.47 / −63.0% | −1.9% / 0.38 / −64.1% | +3.9% / 0.44 / −59.3% | +0.0% | +94.3% | ✅ ✅ ✅ |
| 2020 | +421.6% / 2.24 / −62.2% | +469.0% / 2.29 / −62.2% | +499.4% / 2.36 / −62.2% | +426.6% | +302.0% | Sharpe ❌ DD ✅ return ✅ |
| 2021 | +449.4% / 2.20 / −57.0% | +398.2% / 2.03 / −57.2% | +216.4% / 1.62 / −61.8% | +361.6% | +59.8% | ✅ ✅ ✅ |
| 2022 | −51.7% / −0.49 / −69.5% | −67.5% / −0.86 / −74.0% | −67.8% / −0.91 / −71.5% | −64.1% | −64.3% | ✅ ✅ ✅ |
| 2023 | +90.4% / 1.61 / −27.3% | +90.4% / 1.61 / −27.3% | +90.4% / 1.61 / −27.3% | +87.5% | +155.2% | Sharpe ❌ (no spell) ✅ ✅ |
| 2024 | +56.2% / 1.02 / −42.7% | +46.0% / 0.90 / −45.3% | +30.3% / 0.73 / −50.8% | +45.6% | +121.3% | ✅ ✅ ✅ |
| 2025 | −10.9% / 0.19 / −60.0% | −11.1% / 0.21 / −60.0% | +0.7% / 0.37 / −54.7% | −10.0% | −6.3% | Sharpe ❌ DD ✅ return ✅ |
| 2026 (Jan-Nov) | −38.0% / −0.56 / −48.2% | −44.1% / −0.74 / −53.3% | −43.5% / −0.73 / −52.8% | −42.9% | −32.1% | ✅ ✅ ✅ |

The mix and BTC hold columns come from the tax-view simulation before tax (calendar-year returns).

## 5. Risk-off spells (lag 2)

Deciding window, 14 spells:

| Cash from .. to | Days | Trigger Z | ETH during spell | ETH max DD in spell | ETH 30 d after |
|---|---|---|---|---|---|
| 2018-09-11 .. 09-19 | 9 | 2.56 | +6.4% (missed) | −11.4% | −2.3% |
| 2018-11-22 .. 11-28 | 7 | 3.00 | −11.1% | −19.9% | +10.1% |
| 2018-12-11 .. 12-17 | 7 | 2.18 | +4.6% (missed) | −6.8% | +29.2% |
| 2019-02-23 .. 03-01 | 7 | 2.51 | −8.2% | −16.3% | +4.5% |
| 2019-05-18 .. 05-24 | 7 | 2.30 | +1.9% (missed) | −6.1% | +24.0% |
| 2019-08-03 .. 08-09 | 7 | 2.24 | −3.3% | −9.9% | −13.9% |
| 2020-03-14 .. 03-21 | 8 | 2.44 | −1.0% | −17.2% | +28.3% |
| 2020-11-28 .. 12-04 | 7 | 2.06 | +9.4% (missed) | −8.0% | +72.5% |
| 2021-01-07 .. 01-13 | 7 | 2.35 | −6.5% | −17.7% | +62.9% |
| 2021-02-25 .. 03-03 | 7 | 2.38 | −3.4% | −12.6% | +36.1% |
| 2021-05-22 .. 05-28 | 7 | 2.09 | −0.8% | −16.4% | −17.8% |
| 2022-05-13 .. 05-19 | 7 | 2.13 | +3.0% (missed) | −10.7% | **−50.7%** (back in before the June 2022 fall) |
| 2022-06-16 .. 06-22 | 7 | 3.11 | −15.1% | −19.6% | +46.2% |
| 2022-09-15 .. 09-21 | 7 | 3.27 | −24.0% | −24.0% | +4.3% |

Replication window, 5 spells:

| Cash from .. to | Days | Trigger Z | ETH during spell | ETH max DD in spell | ETH 30 d after |
|---|---|---|---|---|---|
| 2024-03-13 .. 03-20 | 8 | 2.05 | −11.6% | −21.1% | −13.1% |
| 2024-09-06 .. 09-14 | 9 | 2.17 | +2.1% (missed) | −6.1% | +8.8% |
| 2024-09-22 .. 09-28 | 7 | 2.09 | +2.4% (missed) | −2.8% | −4.0% |
| 2025-03-02 .. 03-08 | 7 | 3.77 | −0.6% | −15.0% | −29.5% |
| 2026-05-11 .. 05-17 | 7 | 2.02 | −10.1% | −10.1% | −15.9% |

**What the spells show**
- **Like BTC, every spell is short.** It ends after the 7-day minimum or one or two days later.
- **The gain comes from a few spells.** In the deciding window, ETH fell in 9 of 14 spells. Two September-2022 and
  June-2022 spells avoided −15% and −24%. In five spells ETH rose and was missed.
- **No spell avoided a large decline.** The big drawdowns (2018, May-June 2022, 2025) happened mostly while R4 was
  back in ETH. That is why C2 fails by a wide margin.

## 6. Tax view, planning limit and data-vintage check

**Before and after the flat 31% tax parameter (0.2% per side; BTC hold at 0.15%).** The tax is 31% on realised gains,
with losses carried forward and everything sold at the window end.

| Window | Series | Total before tax | Total after flat 31% tax parameter | CAGR before | CAGR after | Max DD | Trades | P(DD > 30% in 5 y) |
|---|---|---|---|---|---|---|---|---|
| Deciding | R4 lag 2 | +593.6% | +295.2% | +56.3% | +37.3% | 75.7% | 30 | 100% |
| Deciding | Constant mix | +333.3% | +243.3% | +40.3% | +32.9% | 76.5% | 53 | 100% |
| Deciding | ETH hold | +323.4% | +223.1% | +39.5% | +31.1% | 79.3% | 2 | 100% |
| Deciding | BTC hold | +135.2% | +93.3% | +21.8% | +16.4% | 76.6% | 2 | 100% |
| Replication | R4 lag 2 | +64.8% | +29.1% | +13.6% | +6.8% | 64.0% | 12 | 100% |
| Replication | Constant mix | +40.3% | +28.9% | +9.0% | +6.7% | 66.5% | 48 | 100% |
| Replication | ETH hold | +38.7% | +26.7% | +8.7% | +6.2% | 67.6% | 2 | 100% |
| Replication | BTC hold | +259.3% | +178.9% | +38.6% | +30.0% | 53.0% | 2 | 99% |

- **Tax shrinks the rule's lead.** Every switch to cash realises gains, so the rule pays tax earlier than hold. In
  replication its lead over the mix fell from +24.5 points before tax to +0.2 points after.
- **Planning limit** (decided 2026-12-27: at most a 5% chance of a fall deeper than 30% over 5 years): **nothing here
  meets it.** The chance is 99-100% for R4, the mix, ETH hold and BTC hold in both windows. It comes from a block
  bootstrap (block 30) of each window's daily net returns, 2,000 paths of 1,826 days. A rule that is in ETH 94-97% of
  the time keeps ETH's drawdown profile.

**Data-vintage check (information only; deciding window, lag 2, 0.2%, May-2026 CSV flows)**

| Flows vintage | Spells | Switches | Days in ETH | Net return | Sharpe | Max DD | Sharpe gain vs hold | p |
|---|---|---|---|---|---|---|---|---|
| December 2026 (API, used for the verdict) | 14 | 28 | 93.6% | +594.9% | 0.960 | −75.7% | +0.121 | 0.098 |
| May 2026 (CSV) | 9 | 18 | 95.7% | +230.4% | 0.773 | −82.9% | −0.065 | 0.733 |

Only 4 of the 14 spell start dates are the same in both vintages. The two vintages are seven months apart. With
the earlier labels, the rule loses to ETH hold over the same days. This run has no verdict and is not counted as a rule.

## 7. Multiple testing: running total since DEV-021

| | Rules | Passes | Expected false passes at p < 0.05 | Chance of ≥ 1 false pass |
|---|---|---|---|---|
| Before this task (research summary §2: 23; DEV-040: 5; DEV-041: 4) | 32 | 0 | 1.60 | 81% |
| This task (R4 on ETH; Holm over m = 1) | 1 | 0 | 0.05 | 5% |
| **Total since DEV-021** | **33** | **0** | **1.65** | **82%** |

Lag 9, the 0.5% cost and the CSV vintage are checks on the same rule, so they are not counted as extra rules. BTC R4's
p = 0.0095 (DEV-032) and BTC weekday's p = 0.0084 (DEV-041) remain the only raw p < 0.05 in the running total. With 33
tests, chance alone would give one or two.

## 8. Caveat: the flow history is NOT point-in-time (AC-04)

Coin Metrics assigns exchange addresses with labels that are revised after the fact. When a wallet is newly
identified, its past flows are re-labelled. **Every flow value used here is the December 2026 view of history, not
what was knowable on the decision day.** For ETH this matters in practice, not just in principle:
- the May-2026 and December-2026 vintages differ on almost every day, by amounts the size of the netflow itself (§1);
- the same rule on the May vintage gives a different set of spells and loses to hold (§6).

Lag 9 and the vintage rerun are partial checks only. A historical netflow backtest cannot show an edge that a real-time
user could have had. A PASS would still have been only a candidate for a forward paper test, never real money.

## 9. Limits and assumptions

- **C4 with 5 periods.** The deciding window has 5 periods, counting 2018 Sep-Dec as one. The DEV-032 share "3 of 4"
  was applied as "at least 4 of 5" (ceil 75%), as fixed in the plan. With "3 of 5", C4 would still fail, because 2018's
  return was not above hold.
- **Spell rule.** The DEV-032 rule of at least 5 spells was kept. It did not bind: there were 14 and 5 spells.
- **C6 and the tax view use a separate simulation.** They come from the DEV-041 simulation (calendar_study
  `simulate`), with an entry at the prior close, rebalancing or switching at closes and a full sale at the end. Both R4
  and the mix are simulated the same way, so they can be compared. The C1-C5 numbers use the DEV-032 engine, so totals
  differ by the exit cost (for example +594.9% against +593.6%).
- **Costs.** 0.2% or 0.5% per switch, as in DEV-032. Cash earns 0%. Slippage beyond the cost, funding and the
  stablecoin peg are not modelled.
- **The flat 31% tax parameter** is a simplified model: average cost, losses carried forward without limit inside the
  window, everything sold at the end. It is a runner parameter only.
- **Overlap with DEV-032.** The replication window 2023-01..2026-11 is the window DEV-032 used for BTC. For ETH it is
  new, but the BTC result was known when this task was written.

## 10. Ranked next steps

1. **Close exchange netflow as a trading-rule family.** It failed on BTC (DEV-032) and on ETH in two windows. On both
   assets it collapses at lag 9, and on ETH it flips with the data vintage. Do not tune the threshold, lag or window,
   and do not move it to paper or real money.
2. **Add DEV-042 to the next research summary:** 33 rules since DEV-021, 0 passes, 1.65 expected false passes. Record
   that BTC R4's p = 0.0095 did not carry over to ETH (p 0.098 and 0.188, lag-9 sign negative in 2018-2022).
3. **Record the ETH label-revision finding as a data fact for every on-chain source.** Between May and December
   2026, the ETH flow history changed by about as much as the netflow itself. Any later test on Coin Metrics exchange
   flows (any asset) should assume the history is revised and is not point-in-time. Assumption used: no flow-based
   backtest is trusted without a point-in-time archive.
4. **If flows are ever revisited, build the point-in-time archive first.** That means one stored API response per day
   through an owner-approved collector like DEV-028; workers do not create scheduled tasks. Then pre-register a purely
   forward test. Assumption used: this is not started, because the evidence above does not justify the effort now.
5. **Keep the DEV-032 BTC forward holdout (2026-12..2027-02) as planned.** It is information only, since the history
   verdict is FAIL. Its refresh step re-pulls BTC flows and also measures BTC label revisions over three months, at no
   cost.

## 11. Tests (AC-04)

Command: `python -m unittest tests.test_dev042_netflow_eth tests.test_netflow_regime`. Result: **24 tests, OK**
(13 new, 11 from DEV-032). The new tests are synthetic only. They cover:
- the DEV-032 constants and the plan values (windows, years, hashes, costs) matching the code;
- the plan hash, including on a CRLF checkout;
- no lookahead: a spike acts exactly at lag 2 or 9, and truncating later data does not change Z;
- the deciding-start rule;
- the bootstrap p being identical to the DEV-023 function, with an ordered interval;
- the C4 75% rule for 4 and 5 periods, and the window and overall verdict logic;
- an end-to-end synthetic evaluation: the mix weight equals the exposure, tax never adds value, and with no switches
  R4 equals ETH hold;
- the PB1 eligibility of years with at least 26 weeks;
- the fetch helpers (gaps, vintage comparison).
