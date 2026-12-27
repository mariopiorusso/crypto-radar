# MIX-001: a stock index fund, BTC and cash inside a 30% fall limit

**Descriptive, simulated and resampled history. Not a strategy, not a forecast, not a recommendation and not advice.**
Plan: `docs/prereg/mix-001-plan.json`, committed with its SHA-256 before any mix was computed. Run once. Full numbers: `docs/mix-001-results.json`.

## The answer

**Adding a broad stock index fund helped.** Seven mixes stayed inside the strict limit and also beat 15% BTC / 85% cash on both after-tax growth and the chance of ending with less money, in all four growth runs. They hold either 30-40% fund with 10% BTC, or 5-20% fund with 15% BTC.

The limit is at most a 5% chance of a fall deeper than 30% within five years.

| Mix (fund / BTC / cash) | Chance of a >30% fall, highest of the 12 strict-limit runs | Median growth a year after tax (A / B) | Cautious growth (A / B) | Chance of ending with less money (A / B) | Worst fall if a 2008-size stock crash met the 2021-22 BTC crash |
|---|---|---|---|---|---|
| 0 / 15 / 85 (reference) | 3.1% | 5.1% / 5.0% | 3.8% / 3.7% | 9.1% / 9.2% | 17% |
| **30 / 10 / 60** | **1.6%** | **6.2% / 5.6%** | **4.4% / 3.8%** | **4.2% / 4.0%** | **26%** |
| 35 / 10 / 55 | 2.5% | 6.6% / 5.9% | 4.6% / 3.9% | 4.3% / 3.9% | 28% |
| 40 / 10 / 50 | 3.8% | 7.0% / 6.1% | 4.9% / 4.0% | 4.5% / 4.1% | 31% |
| 20 / 15 / 65 | 4.7% | 6.6% / 6.2% | 4.7% / 4.3% | 6.8% / 6.7% | 26% |

30 / 10 / 60 is shown in bold because it was the qualifying mix with the lowest chance of a >30% fall. That choice was made after seeing the results.

- **A** uses fund and BTC weeks from 2018-2026 together. **B** uses fund weeks from 1996-2026, which include 2000-02 and 2008, next to BTC weeks from 2018-2026.
- **Cautious** assumes BTC grows 0% a year on average and the fund grows 4 points a year less than it did. The advantage of 30 / 10 / 60 in B then shrinks to almost nothing (3.79% against 3.73%), though its chance of ending with less money is still lower (12% against 17%).

## Largest fund share for each BTC share

| BTC | Basic limit (A and B, 8-week blocks) | Strict limit (also 26- and 52-week blocks, and in euro) |
|---|---|---|
| 0% | 55% | 50% |
| 5% | 55% | 50% |
| 10% | 40% | 40% |
| 15% | 20% | 20% |
| 20% | none | none |

## What the fund alone did

Weekly values, before tax, dividends reinvested after 15% withholding: 9.9% a year in 1996-2026 with a worst fall of 55%, but only **1.2% a year in 2000-2012**, with the same 55% fall. A start in 2018 would have hidden that (13.0% a year, worst fall 32%).

## What weakens the result

- **15% BTC / 85% cash is less safe than it looked.** In the 2011-2026 joint history with longer blocks (reported, not deciding), its chance of a >30% fall was 7-8%, above the limit. For 30 / 10 / 60 it was at most 1.3%.
- **The day the week closes on matters for the 15% BTC mixes, not for 30 / 10 / 60** (check added after the run, `research/fund_mix/weekday_check.py`). Weeks closing Monday to Friday, 2011-2026 joint history, 26- and 52-week blocks: 0 / 15 / 85 ranged from 3% to 14%, 20 / 15 / 65 from 4% to 15%, and 30 / 10 / 60 from 0.3% to 2.3%. In A and B every mix in the table stayed under 5% on every weekday (dollar values only).
- **BTC did not exist in 2000-02 or 2008**, so B draws the two assets separately and understates shared crashes. The aligned-crash paths are the check: 30 / 10 / 60 fell 26% on weekly values, against 17% for the reference. In that crash the fund mix fell more, not less.
- In the harsh 2000-2012 fund weeks (C, not deciding), 40 / 10 / 50 broke the limit with 26- and 52-week blocks (5.5% and 6.6%). 30 / 10 / 60 stayed at 2% or less.
- Weekly values hide falls inside a week. A daily check added after the run gave 27% for 30 / 10 / 60 and 32% for 40 / 10 / 50 in the 2008-type crash.
- BTC's past growth is unlikely to repeat, and resampling cannot show a crash worse than any in the data.

## Method in brief

5,000 paths of 260 weeks, the same paths for every mix, rebalanced every four weeks at 0.15% per side. The limit runs use cash at 0% and no tax, as DEV-039 did. Growth runs use 2% cash interest taxed at 33%, fund gains taxed at 35% with no relief for losses, BTC gains taxed at 31% with losses carried forward, and everything sold after five years. Tax on unsold fund gains after eight years was not modelled because the horizon is five years.

Replication: 15% BTC / 85% cash gave 2.8% here against DEV-039's 2.3%, inside the planned 1.5-point tolerance. This study uses Friday instead of Sunday closes and slightly longer data.

Data: SPY closes and dividends, Coin Metrics daily BTC price to 2026-05-22 and then the IBIT fund scaled to it, and daily USD/EUR rates. File checksums are in the results JSON.

The unit tests need `numpy`, which is not in the pinned requirements; they skip without it.
