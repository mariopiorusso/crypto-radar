# DEV-041 results: calendar and tax-period patterns in BTC (four pre-registered tests)

**Date:** 2026-12-27. Offline historical simulation only: no trading, keys, capital, spending, deployment or
scanner/scoring/alert/snapshot change. Not investment advice. **Realised profit or loss: none.**
Plan: `docs/prereg/dev-041-plan.json` (PR-DEV041-v1), SHA-256
`9d653ce91966d1ad0fc575d2928343b1e980d97d69940f1b6c6b948bbe890717`, committed in `ef68570` before any calendar
statistic was computed. Full numbers, including every per-year value, are in `docs/dev-041-results.json`. Code: `research/calendar_study/`.

## 0. Plain answer

1. **No calendar rule passed.** Turn of the year (S1) and the 15 April tax deadline (S2) are **INCONCLUSIVE**. With
   8 confirmation years, the tests could only have detected effects of about 14.5 and 9.7 percentage points per event,
   far above the 5-point bar in the plan. On the numbers they also failed every criterion except S2's sign. Month (S4)
   is a **FAIL**: no evidence that months differ (p = 0.70), and the November rule chosen in discovery lost 15%.
2. **Weekday (S3) is the one real-looking pattern, but you cannot trade it.** In 2019-2026 the seven weekday means were
   not equal (Holm p = 0.034). Monday, the day chosen in discovery, was again above average (+38 bp a day against
   +9.6 bp). Thursday was below (−38 bp). But holding BTC only on Mondays means 52 round trips a year. At 0.3% each that
   costs about 15.7% a year. The rule ended at +39% against +80% for a constant BTC/cash mix with the same 14% exposure,
   so it is a **FAIL**. Discovery did not show the pattern (p = 0.45) and the best day moved from Monday to Wednesday.
   Treat it as a descriptive fact, not an edge.
3. **Tax makes the frequent rule worse.** After the flat 31% tax parameter, the Monday rule fell from +39% to +11%, and
   the mix from +80% to +53%.
4. **Rules tested since DEV-021: 32. Passes: 0.** Chance alone would give about 1.6 false passes. One raw
   p < 0.05 among 4 tests (S3) is about what chance produces (§7).

## 1. Data (AC-01)

| Input | What | Coverage | SHA-256 / check |
|---|---|---|---|
| DEV-037 BTC series: Coin Metrics community `PriceUSD`, asset btc, the exact DEV-037 URL | daily reference price at 00:00 UTC (close of the UTC day) | 6,006 rows 2010-07-18..2026-12-26 | `b853d6b0…` **byte-identical** to the DEV-037 file |
| Coin Metrics `PriceUSD`, asset eth (information only) | same | 4,159 rows 2015-08-08..2026-12-26 | `822c96f2…` |
| DEV-024 Binance spot 1d monthly zips (weekly top-50 universe incl. delisted coins; tokenized equities left out, never in the universe) | daily close and quote volume | 27,028 files, 593 symbols, 2017-08..2026-11 | all 27,028 equal to `docs/dev-024-file-checksums.csv`; file-list SHA-256 `1bc5c6a5…` |

All inputs are free and keyless and were fetched with a generic User-Agent. Total transfer was about 48 MB, under the 60 MB
cap. Full checksums are in `docs/dev-041-step1-access.json`. The runner refuses to compute if the plan or any input
differs. There is no lookahead: every rule depends only on the calendar, which is known in advance, and trades at daily closes.

## 2. Tests and pass criteria (verbatim from the plan)

- **S1 turn of the year:** BTC from the 31 December close to the 31 January close, minus the average of all
  overlapping 31-day returns of the same window.
- **S2 15 April tax deadline:** BTC over the 14 days after 15 April minus the 14 days before (closes of 1, 15 and 29 April).
  The date is fixed at 15 April every year, including 2020 and 2021 when the actual deadline moved.
- **S3 weekday:** one joint test that all seven weekday means of the daily log return (UTC day) are equal.
- **S4 month:** one joint test that all twelve month means are equal.

Discovery ran on 2012-01..2018-12 and confirmation on 2019-01..2026-11, each once (lock files). The discovery run fixed
the tradeable rules before confirmation: S1 discovery mean −13.7%, so the S1 rule is "hold BTC except in January". S2
discovery mean +11.9%, so the S2 rule is "hold BTC over the 14 days after 15 April". The S3 rule is Monday and the S4 rule is November.

> Pass criteria, fixed now: Holm p < 0.05 over the four tests in confirmation, the same sign in discovery, and a net return at 0.3% round trip above holding a constant BTC/cash mix with the same average exposure. S1 and S2 have about 8 confirmation cases: give the smallest effect that could be detected and use INCONCLUSIVE where the test has no real power.

How the plan made these operational:
- **p-values.** S1 and S2 use a two-sided block bootstrap over the yearly cases (blocks of 2, 10,000 resamples). S3 and
  S4 use a bootstrap of the between-group sum of squares under the null: group means are removed, then 30-day blocks are
  resampled, with each value keeping its label, 10,000 resamples.
- **Holm** runs over S1..S4.
- **Same sign for S3 and S4:** the discovery-best day or month must be above the all-day mean in confirmation.
- **The mix** is rebalanced monthly at 0.15% per side.
- **Detectable effect:** MDE80 = 3.34 × the bootstrap SE (80% power at two-sided α = 0.0125). INCONCLUSIVE applies
  when MDE80 is above 5 percentage points per event.

## 3. Verdicts, confirmation 2019-01-01..2026-11-30 (run once; AC-02, AC-03)

| Test | Raw p | Holm p | (a) Holm < 0.05 | (b) same sign | (c) net > equal-exposure mix | Cases | Smallest detectable effect (MDE80) | Verdict |
|---|---|---|---|---|---|---|---|---|
| S1 turn of year | 0.5982 | 1.0000 | no | no (disc −13.7%, conf +2.5%) | no | 8 years | 14.5 points | **INCONCLUSIVE** |
| S2 15 April | 0.9018 | 1.0000 | no | yes (+11.9%, +0.4%) | no | 8 years | 9.7 points | **INCONCLUSIVE** |
| S3 weekday | 0.0084 | 0.0336 | **yes** | yes (Monday +38.0 bp vs +9.6 all days) | no | 2,891 days | n/a | **FAIL** |
| S4 month | 0.7043 | 1.0000 | no | no (November −5.8 bp vs +9.6) | no | 2,891 days | n/a | **FAIL** |

PASS would only have meant a candidate for a forward paper test, never real money. Nothing here reaches that stage.

## 4. Per-year values: S1 and S2

| Year | Window | S1: 31 Dec→31 Jan BTC | S1 minus mean 31-day return | S2: 14 d after 15 Apr | S2: 14 d before | S2 after − before |
|---|---|---|---|---|---|---|
| 2012 | discovery | +17.5% | +3.2% | -1.2% | +3.5% | -4.7% |
| 2013 | discovery | +51.4% | +37.1% | +77.8% | -21.9% | +99.7% |
| 2014 | discovery | +10.1% | -4.2% | -14.2% | +8.9% | -23.1% |
| 2015 | discovery | -32.2% | -46.5% | +1.1% | -9.7% | +10.7% |
| 2016 | discovery | -14.7% | -29.0% | +6.1% | +3.2% | +2.9% |
| 2017 | discovery | -0.0% | -14.4% | +15.5% | +7.9% | +7.6% |
| 2018 | discovery | -27.8% | -42.1% | +12.6% | +22.6% | -10.0% |
| 2019 | confirmation | -7.5% | -12.5% | +2.1% | +21.9% | -19.8% |
| 2020 | confirmation | +30.6% | +25.5% | +32.2% | -0.3% | +32.5% |
| 2021 | confirmation | +14.2% | +9.2% | -15.3% | +7.5% | -22.8% |
| 2022 | confirmation | -17.0% | -22.1% | -4.7% | -12.4% | +7.6% |
| 2023 | confirmation | +40.0% | +34.9% | -3.7% | +6.5% | -10.2% |
| 2024 | confirmation | +0.9% | -4.1% | +0.8% | -9.2% | +10.0% |
| 2025 | confirmation | +9.5% | +4.5% | +12.5% | -1.8% | +14.3% |
| 2026 | confirmation | -10.1% | -15.1% | +1.4% | +9.8% | -8.4% |
| **mean** | discovery | | -13.7% (95% -31.9%..+12.1%) | | | +11.9% (95% -3.5%..+39.6%) |
| **mean** | confirmation | | +2.5% (95% -3.1%..+13.7%) | | | +0.4% (95% -3.1%..+8.0%) |

The average 31-day BTC return was +14.3% in discovery and +5.0% in confirmation. The average 14-day return was +5.5%
and +2.1%. S1 changed sign between the windows. S2's discovery mean came mostly from one year, 2013 (+99.7 points).
The swings from year to year (−22 to +35 points) are far larger than any effect worth trading, and so is the
detectable effect (9.7 to 14.5 points). With about 8 cases a calendar effect of a few percent per year cannot be
confirmed or ruled out, which is why the plan calls these INCONCLUSIVE.

## 5. S3 weekday and S4 month

Daily log return means, in basis points per day:

| Weekday | Discovery | Confirmation | Confirmation 95% interval |
|---|---|---|---|
| Mon | +68.4 | +38.0 | +5.4..+71.6 |
| Tue | +39.7 | -4.6 | -36.5..+26.1 |
| Wed | +13.7 | +41.7 | +8.7..+75.4 |
| Thu | +31.6 | -37.7 | -71.5..-2.6 |
| Fri | +14.4 | +15.5 | -15.9..+48.6 |
| Sat | +12.2 | +10.1 | -10.2..+31.0 |
| Sun | +2.3 | +4.4 | -23.0..+28.9 |
| all days | +26.1 | +9.6 | |
| joint test p | 0.4478 | 0.0084 (Holm 0.0336) | |

Monday minus the all-day mean, per confirmation year: 2019 +40.8, 2020 +82.3, 2021 −25.2, 2022 +18.7, 2023 −20.6,
2024 +64.1, 2025 +6.9 and 2026 +62.3 bp a day. That is positive in 6 of 8 years.

| Month | Discovery | Confirmation | Confirmation 95% interval |
|---|---|---|---|
| Jan | -9.3 | +18.7 | -22.7..+62.7 |
| Feb | +27.8 | +20.4 | -28.9..+71.6 |
| Mar | +12.1 | +18.4 | -31.1..+57.2 |
| Apr | +46.0 | +19.0 | -16.2..+60.1 |
| May | +33.8 | +2.6 | -51.3..+57.4 |
| Jun | +9.5 | -21.6 | -69.4..+25.9 |
| Jul | +31.2 | +25.9 | -5.1..+56.6 |
| Aug | +12.3 | -4.2 | -35.4..+24.7 |
| Sep | -4.0 | -4.7 | -31.9..+19.4 |
| Oct | +45.9 | +39.5 | +7.5..+72.7 |
| Nov | +103.2 | -5.8 | -50.2..+53.3 |
| Dec | +6.1 | +6.2 | -30.7..+50.3 |
| all days | +26.1 | +9.6 | |
| joint test p | 0.5789 | 0.7043 | |

November minus the all-day mean, per confirmation year: 2019 −82.2, 2020 +79.7, 2021 −37.2, 2022 −30.5, 2023 +2.7,
2024 +83.5, 2025 −61.5 and 2026 −75.7 bp a day. Discovery's best month was a coin flip afterwards. October was the
best month in confirmation, but choosing it now would be choosing after seeing the data.

**Reading S3 honestly.** The joint test rejected equal weekday means in confirmation, and Holm still kept it below
0.05. Monday, chosen in discovery, stayed above the average. But discovery itself showed no significant difference.
The ranking of the other days changed a lot: Tuesday and Thursday went from above the average to below it, and
Wednesday became the best day. One rejection out of 4 tests, inside a running total of 32, is also about what chance
would give (§7). Even taken at face value, the Monday rule would only tie the equal-exposure mix at about 0.24% round
trip before tax (Monday gross ≈ +19.8% a year in log terms, against a mix CAGR of 7.7%). At the 0.3% decision cost it loses.

## 6. Net result at 0.3% round trip, the equal-exposure comparison and the income view (AC-03)

Confirmation window 2019-01-01..2026-11-30, BTC or cash at 0%. The mix holds the same average BTC share, rebalanced
monthly. Tax: the flat 31% tax parameter on realised gains, with losses carried forward and everything sold at the
window end. It is applied the same way to the rule, the mix and BTC hold. Figures before tax are shown too.

| Test | Rule (fixed in discovery) | Days in BTC | Rule total, before tax | Mix total, before tax | Rule after flat 31% tax parameter | Mix after tax | Rule CAGR | Mix CAGR | Rule max DD | Mix max DD | Round trips/yr | Annual log diff rule−mix (95%) | P(DD > 30% in 5 y) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | hold BTC except 31 Dec close to 31 Jan close | 91.4% | +891% | +1330% | +422% | +888% | +33.6% | +39.9% | 74% | 73% | 1 | -4.6% (-16.7%..+6.4%) | 100% |
| S2 | hold BTC from the 15 Apr close to the 29 Apr close | 3.9% | +18% | +18% | +8% | +12% | +2.1% | +2.1% | 28% | 5% | 1 | -0.0% (-8.0%..+8.5%) | 16% |
| S3 | hold BTC over every Monday (UTC), close to close | 14.3% | +39% | +80% | +11% | +53% | +4.3% | +7.7% | 54% | 16% | 52 | -3.3% (-19.0%..+12.4%) | 83% |
| S4 | hold BTC during November, month-end close to month-end close | 8.3% | -15% | +42% | -22% | +28% | -2.0% | +4.5% | 39% | 10% | 1 | -6.5% (-19.1%..+9.4%) | 64% |
| BTC hold | 100% BTC | 100% | +1511% | | +1043% | | +42.1% | | 77% | | 0 | | 100% |

Calendar-year net returns before tax (rule / equal-exposure mix):

| Year | S1 rule | S1 mix | S2 rule | S2 mix | S3 rule | S3 mix | S4 rule | S4 mix | BTC hold |
|---|---|---|---|---|---|---|---|---|---|
| 2019 | +109.5% | +86.4% | +1.8% | +3.6% | +16.3% | +13.3% | -17.7% | +7.7% | +94.1% |
| 2020 | +209.2% | +267.8% | +31.8% | +6.9% | +60.1% | +27.3% | +42.0% | +15.3% | +304.9% |
| 2021 | +39.4% | +57.0% | -15.5% | +3.0% | -19.8% | +10.8% | -7.3% | +6.3% | +59.7% |
| 2022 | -57.2% | -60.3% | -5.0% | -3.2% | -18.6% | -11.4% | -16.4% | -6.7% | -64.4% |
| 2023 | +82.0% | +138.1% | -4.0% | +4.3% | -12.3% | +16.4% | +8.6% | +9.3% | +155.5% |
| 2024 | +118.6% | +109.1% | +0.5% | +3.8% | +34.6% | +14.4% | +36.7% | +8.2% | +121.2% |
| 2025 | -14.7% | -5.3% | +12.1% | -0.0% | -12.2% | -0.2% | -17.5% | -0.1% | -6.3% |
| 2026 (to 30 Nov) | -24.5% | -29.1% | +1.1% | -1.1% | +10.5% | -4.0% | -23.2% | -2.3% | -32.0% |

What this shows:
- Every rule ended below its own equal-exposure mix. The mix carries the same BTC risk, spread evenly over the year,
  so a calendar rule has to beat it to be worth using.
- The rules also had deeper drawdowns than their mixes: 28% against 5% for S2, 54% against 16% for S3, 39% against
  10% for S4. Concentrating the exposure on a few dates adds risk without adding return.
- The S2 rule only tied its mix (+18% both, before tax) and lost after tax (+8% against +12%).
- **Planning limit** (decided 2026-12-27: at most a 5% chance of a fall deeper than 30% over 5 years): no rule meets
  it. The chances were S1 100%, S2 16%, S3 83%, S4 64%, against 100% for BTC hold. This comes from a block bootstrap
  of each rule's confirmation daily net returns, 2,000 five-year paths.
- Discovery-window comparisons (information) are in the JSON. Even in discovery, where the rules were chosen, the
  Monday rule (+308%) trailed its mix (+378%).

## 7. Information only: ETH and the equal-weight top-50 basket (2018-01..2026-11)

| Asset | S1 mean excess (p) | S2 after−before (p) | S3 joint p (best day) | S4 joint p (best month) | S1 rule−mix | S2 rule−mix | S3 rule−mix | S4 rule−mix |
|---|---|---|---|---|---|---|---|---|
| ETH | +10.8% (0.250, n=9) | -1.0% (0.863, n=9) | 0.0557 (Sat) | 0.3256 (Apr) | -464% | +13% | -91% | -41% |
| top-50 basket | +11.6% (0.261, n=9) | +2.0% (0.781, n=9) | 0.0258 (Fri) | 0.7064 (Jan) | -40% | -7% | -104% | -16% |

These runs have no verdict and are not counted in Holm or the running total. The "rule−mix" columns apply the BTC
discovery rules unchanged, from 2019-01-01, against an equal-exposure mix of the same asset (before tax). Figures are differences in total return, in points.

- **The BTC Monday rule does not carry over.** On ETH, Monday was only +6.8 bp a day against +2.5 for all days, and
  the rule ended at +8% against +99% for its mix. In the basket, Monday was below average (−19.4 against −7.0 bp), and
  the rule lost 74% against +30% for its mix.
- **The best weekday differs by asset:** Saturday for ETH, Friday for the basket, Monday or Wednesday for BTC. The
  basket's joint weekday p (0.026) is below 0.05 before any correction.
- **One shared feature:** Thursday was the weakest day for all three assets in these years (BTC −37.7, ETH −49.6,
  basket −61.2 bp a day). The three series are highly correlated, so this is not three independent confirmations.
  It was not pre-registered as a rule and is reported only as a description.
- **No asset shows a month or a tax-deadline effect** (S2 p 0.78 to 0.86, S4 p 0.33 to 0.71). S1 was positive for
  ETH and the basket (+11%), but not significant with 9 cases.
- The basket held 43 coins on average: fewer than 50 qualified in 2018.

**Other tax calendars are untested:** other fiscal-year ends, other filing deadlines and other turn-of-year windows
were not examined. Holiday and month-end turn effects, halving or other event calendars, and intraday hour-of-day
patterns were not examined either.

## 8. Multiple testing: running total since DEV-021

| | Rules | Passes | Expected false passes at p < 0.05 | Chance of ≥ 1 false pass |
|---|---|---|---|---|
| Before this task (research summary §2: 23; DEV-040: 5) | 28 | 0 | 1.40 | 76% |
| This task (S1..S4) | 4 | 0 | 0.20 | 19% |
| **Total since DEV-021** | **32** | **0** | **1.60** | **81%** |

S3's raw p = 0.0084 sits next to the one earlier small p-value the research summary records (R4, 0.0095). With 32
tests, one or two raw p < 0.05 are expected from chance alone.

## 9. Limits and assumptions

- **Few yearly cases.** S1 and S2 have 7 discovery and 8 confirmation cases. Their tests cannot detect effects below
  about 10 to 15 points per event (§3).
- **Fixed date for S2.** S2 uses 15 April every year. In 2020 and 2021 the actual deadline moved to July and May, so
  those years test the date, not the deadline.
- **UTC weekdays.** Weekdays are UTC days of the Coin Metrics 00:00 UTC reference price. Other cut-off times (for
  example an equity-market close) could rank the days differently. That was not tested.
- **Cost model.** 0.3% round trip, cash earns 0%. Funding, slippage beyond the round-trip cost and spreads in thin
  hours are not modelled.
- **Tax model.** The flat 31% tax parameter is a simplified model: average cost, losses carried forward without limit
  inside the window, everything sold at the end. It is a parameter of the runner, not a statement about any
  particular regime.
- **Overlapping benchmark.** The 31-day benchmark of S1 averages all overlapping periods, including the January
  periods themselves, as the plan fixed. The effect of leaving January out was not computed.
- **Basket.** The top-50 basket uses the DEV-024 rule. Its last day is 2026-11-29 (the last full week), and it is
  gross of its weekly rebalancing cost.

## 10. Ranked next steps

1. **Close the calendar line for BTC trading rules.** None of the four passed. The only significant pattern
   (weekday) is not tradeable at 0.3% round trip, and it is weaker after the flat 31% tax parameter. Do not build a
   calendar timer, and do not move any of these rules to paper or real money.
2. **Add DEV-041 to the next research summary:** 32 rules since DEV-021, 0 passes, 1.6 expected false passes. Keep
   counting the weekday result as one of the chance-level rejections unless new data confirm it.
3. **If the weekday pattern is revisited, do it only as a forward, data-only observation, never a rule.** Pre-register
   the confirmation means (Monday and Wednesday above average, Thursday below) and recheck them on 2027 onwards
   without changing anything. About 52 cases per weekday per year means it needs several years before it can say much.
4. **Keep reporting every candidate after the flat 31% tax parameter.** In this task it roughly halved the large totals
   (S1 rule +891% → +422%) and cut the Monday rule from +39% to +11%. Because the frequent rule realises gains more
   often, the tax widened its gap to the mix.
5. **Tax calendars other than the 15 April date remain untested by design.** The assumption used: they are left out
   unless a later task asks for them, with the same pre-registration and the same power check, because yearly events
   give about 8 cases per decade.
