# DEV-029 (N1): Wikipedia attention as a weekly rank and avoid filter, results

**Verdicts (test 2022-01-03 to 2026-11-23, 256 weeks, 0.5% round-trip cost, binding):**

| Use | Verdict | Beats PB1 (tax case a) |
|---|---|---|
| (a) Long the quiet quintile vs the equal-weight mapped universe | **FAIL** | No |
| (b) Avoid filter: drop the loud quintile from the equal-weight top-50 | **FAIL** | No |

Crowd attention measured by English Wikipedia pageviews did not help either way. The quiet coins did worse than the mapped basket. Dropping the coins whose attention jumped made the basket slightly worse in every test year. No filter candidate and no strategy.

## Pre-registration and data

- Plan: `docs/prereg/dev-029-plan.json`, SHA-256 `fca6951cd37ce4325b4e56954548bb47a23fc7c4add5f9b0365b907cd983d2b7` (`docs/prereg/dev-029-plan.sha256`). Committed in `9726844` **before any pageview was downloaded**. Both runs check the hash before starting.
- Step 1 access: the Wikimedia per-article pageviews REST API (en.wikipedia, all-access, agent=user) works with no key and a generic User-Agent. Data starts **2015-07-01**. The only pageviews fetched before the plan were 5 days of "Bitcoin" from July 2015, for the access check. The MediaWiki metadata API rate-limits with HTTP 429 and Retry-After, and the client waits as told.
- Mapping (frozen in the plan, built from titles and page metadata only): of the 361 bases that enter the DEV-024 top 50 at some point in 2018-01..2026-11, **58 mapped to 53 distinct articles and 303 are unmapped** and excluded from the ranking. Some majors have no qualifying title under the rule, so they stay unmapped (for example BNB, ATOM, NEAR, VET and NEO). "Arkham (blockchain analytics)" has no pageview data.
- Pageviews: 53 articles, 2017-11-01..2026-11-30. File SHA-256s are in `docs/dev-029-data-manifest.json`; the files are in gitignored `data/dev029/`. Prices come from the DEV-024 Binance archive: all 27,476 files were re-verified against `docs/dev-024-file-checksums.csv`.
- Signal at Monday t: mean views over t-8..t-2 divided by the mean over t-36..t-9, defined only if the prior mean is at least 10 views/day. The signal ends at **t-2**, not t-1, because Sunday's count is published only after the day ends. Using it would be lookahead.
- Universe, execution and costs follow DEV-024 exactly. In-sample was run once and the test period once; lock files are in `data/dev029/results/`.

## Coverage

Coverage counts mapped coins with a defined signal per week, inside the top 50.

| Period | Mean | Min | Max | Weeks < 15 |
|---|---|---|---|---|
| In-sample 2018-2021 | 9.9 | | | (below the bar, descriptive only) |
| **Test 2022-2026** | **19.0** | 11 | 30 | 64 of 256 |

Test-year means: 2022 17.9, 2023 15.4, 2024 13.7, 2025 22.4, 2026 26.3. The pre-registered minimum of 15 is met, so the verdicts are PASS or FAIL rather than INCONCLUSIVE.

## Use (a): quiet quintile long

The weekly spread is quiet basket minus EWM (equal weight over the mapped coins), net of costs. Holm adjustment is across m = 2 tests.

| Cost | Mean weekly spread | Bootstrap 95% CI | One-sided p | Holm p | 1st half / 2nd half |
|---|---|---|---|---|---|
| 0.2% | -0.26% | [-0.85%, +0.32%] | 0.81 | 1.00 | -0.40% / -0.12% |
| **0.5%** | **-0.40%** | **[-0.99%, +0.17%]** | **0.92** | **1.00** | **-0.54% / -0.27%** |
| 1.0% | -0.65% | [-1.23%, -0.08%] | 0.99 | 1.00 | -0.77% / -0.52% |

All four criteria fail at 0.5%: the mean is negative, the CI lower bound is below 0, the Holm p is 1.00 and both halves are negative. The quiet basket's turnover is 111% of NAV per week, against 13% for EWM.

## Use (b): avoid filter

The filtered basket EWF is the top-50 equal weight minus the loud quintile; EW is the unfiltered top 50. The criterion is that in a given year EWF has the higher Sharpe *and* no deeper max drawdown.

| Year | Sharpe EWF | Sharpe EW | MDD EWF | MDD EW | Both? |
|---|---|---|---|---|---|
| 2022 | -1.92 | -1.92 | -86.5% | -86.3% | no (EWF Sharpe 0.003 higher, but drawdown deeper) |
| 2023 | 1.14 | 1.18 | -53.8% | -53.4% | no |
| 2024 | 0.60 | 0.66 | -62.1% | -61.1% | no |
| 2025 | -1.33 | -1.18 | -78.9% | -76.4% | no |
| 2026 (to Nov) | -1.49 | -1.38 | -65.4% | -63.7% | no |

**0 of 5 years against at least 3 required, so FAIL.** The weekly EWF minus EW difference is -0.10% at 0.5% cost (CI [-0.15%, -0.05%]), -0.08% at 0.2% and -0.12% at 1.0%. It is negative at every cost.

## Full test period at 0.5% cost, with PB1 (DEV-025)

| Series | Net CAGR | Sharpe | Max DD | Weekly turnover |
|---|---|---|---|---|
| (a) Quiet quintile | -47.1% | -0.41 | -95.7% | 111% |
| EWM (mapped EW) | -30.9% | -0.16 | -83.8% | 13% |
| EW top-50 (unfiltered) | -50.1% | -0.51 | -96.7% | 19% |
| (b) EWF (filtered) | -52.6% | -0.57 | -97.5% | 28% |
| **PB1 BTC buy-and-hold** (0.15%/side) | **+4.9%** | **0.34** | **-66.7%** | |

Per-year return and Sharpe at 0.5%:

| Year | Quiet (a) | EWM | EW | EWF (b) | PB1 |
|---|---|---|---|---|---|
| 2022 | -82.4% / -1.62 | -78.7% / -1.60 | -86.0% / -1.92 | -86.3% / -1.92 | -64.9% / -1.60 |
| 2023 | +6.2% / 0.39 | +59.5% / 1.07 | +77.0% / 1.18 | +73.1% / 1.14 | +154.5% / 2.08 |
| 2024 | +26.2% / 0.70 | +68.5% / 1.00 | +22.0% / 0.66 | +15.8% / 0.60 | +132.6% / 1.88 |
| 2025 | -47.7% / -0.46 | -44.4% / -0.52 | -71.0% / -1.18 | -74.3% / -1.33 | -6.9% / -0.01 |
| 2026 | -64.3% / -1.23 | -48.9% / -0.83 | -62.1% / -1.38 | -63.9% / -1.49 | -34.5% / -0.82 |

Under the DEV-025 beat rule, neither use beats PB1: CAGR, Sharpe and max drawdown are all worse, and Sharpe is above PB1 in 0 of 5 years. Only tax case a (no tax) was computed; cases b and c would not change a FAIL. Full numbers for all three costs are in `docs/dev-029-test-results.json` and `docs/dev-029-in-sample-results.json`.

## In-sample check (2018-2021, run once, not binding)

Coverage was 9.9 per week, below the bar. At 0.5% cost the quiet spread was -0.25%/week (CI [-1.43%, +1.19%]) and EWF minus EW was -0.15%/week (CI [-0.54%, +0.08%]). This is the same sign as the test period and nothing was tuned.

## Limitations

- English Wikipedia only. Article renames cut each title's history: per-article pageviews do not follow page moves, so a newly renamed title starts near zero. That is one reason in-sample coverage is low.
- 303 of 361 bases are unmapped, so the result is about larger, established coins with an article. A larger avoid-filter effect could only come from more mapped coins.
- Holdout 2026-12..2027-02: **PENDING**, to be reported later under the same plan.
- Observation, not tested: both uses point the same way, with high-attention coins doing a bit better than quiet ones in the following week. That suggests short-term attention *momentum* rather than reversal. It was not pre-registered, is small (about 0.1%/week in use b) and must not be treated as a finding.

## Ranked next steps

1. **Close N1 as tested and failed, and go ahead with DEV-030 (N3) as queued.** Wikipedia attention as tested adds nothing after costs.
2. **Record the holdout (2026-12..2027-02) in March 2027** under this frozen plan, for completeness (a script run, no new rules).
3. **Optional and lower priority: pre-register an attention-momentum test** (long the loud quintile vs EWM) with a fresh plan, judged only on the 2026-12..2027-05 forward window. The 2022-2026 data is already used, so it cannot serve as evidence for this reversed idea.
4. **Do not spend effort on better Wikipedia mapping** (redirect histories, other languages) unless step 3 shows a signal. Coverage was not the binding problem: the signs were wrong.
