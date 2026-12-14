# DEV-023: Market regime filter for BTC exposure. Results

**Date:** 2026-12-14. Offline research only. No scanner, scoring, alert, trading, deployment or snapshot-workflow change.

**Answer: all three rules FAIL on the 2023-01 to 2026-11 test period.** None beats BTC buy-and-hold on the
pre-registered criteria at either 0.2% or 0.5% per switch. R1 (stablecoin supply growth) cut the maximum drawdown
from −53% to −33% and kept 75% of buy-and-hold's return. But its Sharpe was slightly lower (0.92 vs 0.94), it was
better on Sharpe in only 2 of 4 years, it gave up most of 2023's rally, and its bootstrap p was 0.55. R2 and R3
stayed in BTC through every large drawdown, so they did not reduce the maximum drawdown at all. The forward holdout
(2026-12 to 2027-02) is **PENDING**.

## 1. Pre-registration and procedure

| Item | Value |
|---|---|
| Plan | `docs/prereg/dev-023-plan.json` (PR-DEV023-v1), committed in `402f48f` before any download or computation |
| Plan SHA-256 | `40ecf09ae55ae7bea11a0a36429d129cf49ecb737ca1781833a53fbb0305983b` (`docs/prereg/dev-023-plan.sha256`) |
| Step 1 (access) | `docs/dev-023-step1-access.md`: Fear & Greed and DefiLlama free and keyless, checked 2026-12-14 |
| Data | `docs/dev-023-data-manifest.json`: 193 files, 2.05 MB (cap 50 MB). 154 Binance archive files VERIFIED against `.CHECKSUM`, 36 BTCUSDT funding files copied read-only from DEV-021 (2023-12 to 2026-11), 3 API downloads. SHA-256 recorded for every file |
| Added sources (owner clarification 2026-12-14) | BTCUSDT funding 2019-09-10 to 2019-12 (`fapi/v1/fundingRate`) and 2020-01 to 2023-11 (data.binance.vision monthly), BTCUSDT spot 1d klines 2018-01 to 2026-11 |
| Development run | 2019-01-01 to 2022-12-31, descriptive only, nothing tuned (`docs/dev-023-dev-results.json`, commit `4da4817`) |
| Test run | 2023-01-01 to 2026-11-30, **run once** at 2026-12-14T14:46:17Z (lock file `data/dev023/results/test.lock`), partial results saved after each rule, final `docs/dev-023-test-results.json` (commit `134f498`) |

The rules are evaluated daily at 00:00 UTC using only data timestamped before then. R1 is risk-off when stablecoin
supply (DefiLlama `peggedUSD`) is lower than 30 days earlier. R2 is risk-off when the 7-day mean BTCUSDT funding is
above the 90th percentile of the previous 365 daily values. R3 is risk-off when the 7-day mean Fear & Greed is above 80.
When a rule is on the strategy holds BTC; when it is off it holds cash. Each state lasts at least 7 days. The full
definitions are in the plan.

## 2. Test period verdicts (0.2% per switch, primary; Holm across m = 3)

Buy-and-hold over the test period: net return **+259.6%**, Sharpe **0.937**, max drawdown **−53.0%**.

| Rule | Net return | Sharpe | Max DD | Switches / % days in BTC | C1 Sharpe > B&H | C2 DD ≥25% shallower | C3 return ≥70% of B&H | C4 every year + Sharpe in ≥3/4 years | Holm p (C5 < 0.05) | **Verdict** | Verdict at 0.5% |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R1 stablecoin growth | +195.4% | 0.923 | −32.9% | 28 / 67% | ✗ | ✓ (−32.9 vs −53.0) | ✓ (75%) | ✗ (2/4; 2023 return 25% vs 155%) | 1.00 (raw 0.55) | **FAIL** | FAIL |
| R2 crowded funding | +154.2% | 0.775 | −53.0% | 28 / 86% | ✗ | ✗ | ✗ (59%) | ✗ (2/4) | 1.00 (raw 0.84) | **FAIL** | FAIL |
| R3 extreme greed | +276.1% | 0.977 | −53.0% | 6 / 97% | ✓ | ✗ | ✓ | ✗ (1/4) | 0.83 (raw 0.28) | **FAIL** | FAIL |

### Per test year (0.2%): strategy vs buy-and-hold (net return / Sharpe / max DD)

| Year | Buy-and-hold | R1 | R2 | R3 |
|---|---|---|---|---|
| 2023 | +155.1% / 2.35 / −20.0% | +25.4% / 1.08 / −11.3% | +136.5% / 2.44 / −19.0% | = B&H (always in BTC) |
| 2024 | +120.9% / 1.75 / −26.2% | +115.2% / 1.72 / −22.4% | +64.2% / 1.31 / −24.7% | +131.0% / 1.97 / −24.7% |
| 2025 | −6.5% / 0.05 / −32.0% | −5.7% / 0.05 / −30.8% | = B&H | = B&H |
| 2026 (Jan–Nov) | −32.1% / −0.72 / −39.5% | **+15.5% / 0.74 / −12.6%** | −30.2% / −0.72 / −39.5% | = B&H |

At 0.5% per switch the picture is the same and slightly worse. R1 then also fails C3 (net +171.5% vs +258.6% for
buy-and-hold, which is 66%). Full numbers, including 0.5%, every off-spell and per-year criteria, are in
`docs/dev-023-test-results.json`.

## 3. Forward holdout (2026-12-01 to 2027-02-28)

**PENDING.** BTCUSDT daily closes through 2027-02-28 do not exist yet (checked 2026-12-14). To run it after
2027-03, apply the same code and the unchanged plan; the criterion is a strategy return no worse than buy-and-hold
minus 2 percentage points. Because every history verdict is FAIL, no rule can reach a final PASS whatever the
holdout shows.

## 4. Development period (2019–2022, descriptive only, 0.2%)

| Rule | Net return | Sharpe | Max DD | Switches / % in BTC | B&H: +345.8% / 0.89 / −76.6% |
|---|---|---|---|---|---|
| R1 | +674.3% | 1.10 | −65.1% | 13 / 80% | |
| R2 (active only from 2020-08-12, see below) | +234.1% | 0.79 | −76.6% | 12 / 95% | |
| R3 | +64.3% | 0.53 | −76.6% | 8 / 92% | |

R1 looked good in development, but the advantage did not carry into the test period. R2 is defined only from
2020-08-12: the first BTCUSDT funding is 2019-09-10, and the 365-day percentile needs at least 330 prior 7-day values.
Before that date R2 stays in its initial ON state, which is the same as buy-and-hold. The plan expected "about 2020-09".

## 5. Reading the result

- **R1 is the only rule that protects capital.** It is the only rule that met C2 (38% shallower drawdown) and
  the only one ahead of buy-and-hold in 2026 (+15% vs −32%). It does this by sitting out long stretches,
  including most of early 2023. That cost the Sharpe criterion, the per-year criteria and significance. On this
  evidence, it is not a filter to adopt.
- **R2 and R3 trigger on euphoria, not before crashes.** They went to cash in short spells near local tops but
  held BTC through the deepest part of the 2025–2026 decline (R2's 2026 off-spells were 1–2 weeks each), so their
  maximum drawdown equals buy-and-hold's.
- **Sample size.** Four test years and 6 to 28 switches per rule give the bootstrap little power. No p-value came
  close to 0.05.
- No parameter, rule or signal was changed after looking at any result. The test period was run once. Per the plan,
  any follow-up idea (for example, combining R1 with another rule) needs a new pre-registration and fresh data.

## 6. Limits

- Prices are Binance spot BTCUSDT daily closes, and cash earns 0%. Costs are a flat 0.2% or 0.5% per switch, with
  no slippage model.
- DefiLlama's stablecoin history can be revised after the fact; the file used is the 2026-12-14 download, so
  supply values are not necessarily what was visible in real time. Fear & Greed has 4 missing days after 2018-02;
  the rule needs 6 of 7 values.
- The C4 per-year rule and the Holm/bootstrap criterion C5 are the plan's pre-registered reading of the task text.
  Without C5, all three rules still FAIL on C4.

## 7. Reproduce

```
python -m research.regime_filter.access_check            # step 1 (writes data/dev023/access_check.json)
python -m research.regime_filter.fetch                   # data + docs/dev-023-data-manifest.json
python -m research.regime_filter.run --period development
python -m research.regime_filter.run --period test       # refuses to run again (lock / results file present)
python -m research.regime_filter.run --period holdout    # prints PENDING until 2027-03
python -m unittest tests.test_regime_filter -v
```
