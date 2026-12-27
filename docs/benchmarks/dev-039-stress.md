# DEV-039 - Stress test of small BTC/ETH shares, rebalancing frequency and interest on cash

Plan `PR-DEV039-v1` (docs/prereg/dev-039-plan.json, SHA-256 `779fd9cf36ece393864ea571d858357e2f3efdf2052cc2d0e3c2ac03451b2602`), committed before any figure. All inputs matched their recorded checksums. Data: `docs/benchmarks/dev-039-stress.json`.

**DESCRIPTIVE ONLY. Simulated and resampled history, not a forecast, not a strategy, not advice, no weight recommended.**

## The answer in plain language

- In 5,000 resampled 5-year markets built from 2018-2026 weekly BTC and ETH returns, a **20% BTC share fell more than 30% in 10% of paths** (12% for 20% in a 70/30 BTC/ETH mix). In the harsher 2011-2026 BTC history it was 12%. So the 20% share that stayed inside 30% in the one observed 2018-2026 path (DEV-038: 24.8% worst fall) is not safe from a 30% fall in roughly one market in ten.
- The largest share in the grid with **at most a 5% chance of passing a 30% fall is 15% for BTC only and 15% for 70/30** (2018-2026 resampling), and **15% for BTC only on 2011-2026**. At 15% BTC the chance was 2.3%; at 10% it was 0.1%. These are descriptions of resampled history; no weight is recommended.
- All these chances are **more likely too low than too high**, for three reasons:weekly data hides falls inside the week, 8-week blocks cut long bear markets into pieces, and resampling cannot invent a crash worse than the worst stretches already seen.
- **Rebalancing frequency** mostly moved return, not the worst fall, on the real 2018-2026 path: for 20% BTC (cash 0%) the worst daily fall was 24.8% monthly, 26.4% yearly and 24.8% with the drift rule, against 42.3% never rebalanced. Yearly ended with the highest return on this one path (10.3% a year before tax vs 6.8% monthly) but let the share drift to 50%; that return ranking comes from one path and is not a rule.
- **Tax and cash interest**: with the flat 31% tax parameter, 20% BTC monthly fell from 6.8% to 4.9% a year (cash at 0%). Paying the 3-month bill rate on cash (average 2.75% a year) raised it to 6.5% after tax, and about 27% of that after-tax gain came from cash interest.

## 1. Stress test: chance of a large fall over 5 years

Method: moving block bootstrap of weekly (Sunday-close) returns, 8-week blocks, 5,000 paths of 260 weeks per history, fixed seeds (39 and 3939), the same paths for every share and mix. Portfolio: crypto share plus cash at 0%, rebalanced every 4 weeks, 0.15% cost per side, no tax inside the bootstrap. Drawdown = worst fall from the running peak of weekly NAV. 'Chance DD > x' counts paths whose worst fall was strictly deeper than x.

### 1a. BTC only, resampling 2018-2026 (465 weekly returns, Binance BTCUSDT)

| crypto share | chance DD > 20% | chance DD > 30% | chance DD > 40% | median DD | 95th pct DD | worst path DD |
|---|---|---|---|---|---|---|
| 5% | 0.0% | 0.0% | 0.0% | 5.0% | 9.5% | 17.6% |
| 10% | 3.1% | 0.1% | 0.0% | 9.8% | 18.3% | 32.3% |
| 15% | 19.3% | 2.3% | 0.1% | 14.5% | 26.4% | 44.7% |
| 20% | 44.3% | 10.2% | 1.6% | 19.0% | 33.8% | 55.1% |
| 25% | 67.9% | 23.6% | 5.6% | 23.4% | 40.6% | 63.7% |
| 30% | 83.7% | 40.0% | 13.6% | 27.6% | 46.9% | 70.8% |
| 35% | 92.7% | 56.6% | 23.7% | 31.7% | 52.6% | 76.6% |
| 40% | 97.4% | 70.6% | 35.9% | 35.6% | 57.9% | 81.4% |

Largest share with chance of DD > 30% at most 5%: **15%**.

### 1b. 70% BTC / 30% ETH, resampling 2018-2026 (joint blocks: same weeks for BTC and ETH)

| crypto share | chance DD > 20% | chance DD > 30% | chance DD > 40% | median DD | 95th pct DD | worst path DD |
|---|---|---|---|---|---|---|
| 5% | 0.0% | 0.0% | 0.0% | 5.3% | 10.0% | 18.9% |
| 10% | 4.0% | 0.1% | 0.0% | 10.4% | 19.2% | 34.5% |
| 15% | 23.1% | 3.0% | 0.2% | 15.4% | 27.6% | 47.4% |
| 20% | 51.2% | 12.0% | 2.1% | 20.2% | 35.4% | 58.0% |
| 25% | 73.9% | 28.4% | 7.2% | 24.8% | 42.4% | 66.6% |
| 30% | 87.9% | 46.9% | 16.1% | 29.2% | 48.8% | 73.6% |
| 35% | 95.9% | 63.4% | 28.3% | 33.5% | 54.7% | 79.3% |
| 40% | 98.7% | 76.5% | 41.9% | 37.6% | 60.1% | 83.8% |

Largest share with chance of DD > 30% at most 5%: **15%**.

### 1c. Harsher case: BTC only, resampling 2011-2026 (830 weekly returns, Coin Metrics PriceUSD)

| crypto share | chance DD > 20% | chance DD > 30% | chance DD > 40% | median DD | 95th pct DD | worst path DD |
|---|---|---|---|---|---|---|
| 5% | 0.0% | 0.0% | 0.0% | 5.6% | 10.1% | 18.8% |
| 10% | 3.9% | 0.2% | 0.0% | 10.9% | 19.2% | 34.4% |
| 15% | 24.3% | 2.6% | 0.2% | 16.0% | 27.5% | 47.2% |
| 20% | 53.9% | 12.2% | 1.8% | 20.8% | 34.9% | 57.7% |
| 25% | 75.9% | 28.3% | 7.1% | 25.0% | 41.8% | 66.3% |
| 30% | 90.2% | 47.2% | 16.0% | 29.2% | 48.0% | 73.3% |
| 35% | 96.3% | 63.2% | 27.3% | 33.3% | 53.7% | 79.0% |
| 40% | 98.8% | 77.7% | 40.9% | 37.3% | 58.8% | 83.6% |

Largest share with chance of DD > 30% at most 5%: **15%**.

Reading the tables: the 2011-2026 history is harsher in the drawdown columns (for each share the chance of passing 20%, 30% and 40% is equal or a little higher than in 1a) even though its average returns are much higher (early BTC rises); the JSON keeps the mean final NAV of each row for information only. The share at the 5% line does not change between the two histories at this grid step.

**Weekly data hides falls inside the week.** On the observed 2018-2026 path the daily-close drawdown was deeper than the Sunday-close drawdown in 30 of 30 real-history rows (cash 0%), by up to 4.2% points (BTC only, 20%, yearly: 26.4% daily vs 22.2% Sunday). Intraday lows are deeper again and are not measured here.

## 2. Rebalancing frequency on the real history (2018-01-01 to 2026-11-30, cash 0%)

Entry at the 2017-12-31 close, final sale at the 2026-11-30 close, 0.15% cost per side. Rules: monthly (last day of month), quarterly (Sunday before the first Monday of Jan/Apr/Jul/Oct), yearly (31 December), drift (at any daily close, trade back when the crypto share is below 3/4 or above 5/4 of its target), never (reference). After tax = flat 31% tax parameter on realised gains, losses carried forward, final sale taxed. Drawdown, highest share and trades are from the before-tax path. Trades / year counts rebalance dates (not the entry or the final sale).

### BTC only

| share | rebalance | CAGR before tax | CAGR after tax | max DD (daily) | max DD (Sunday) | highest share reached | trades / year | turnover / year |
|---|---|---|---|---|---|---|---|---|
| 10% | monthly | 3.59% | 2.51% | -13.0% | -12.4% | 16.2% | 11.9 | 16% |
| 10% | quarterly | 5.19% | 3.66% | -12.5% | -11.8% | 26.2% | 3.9 | 12% |
| 10% | yearly | 5.64% | 4.01% | -15.6% | -12.0% | 30.8% | 0.9 | 8% |
| 10% | drift > 1/4 of target | 3.63% | 2.55% | -12.4% | -11.8% | 12.5% | 4.0 | 12% |
| 10% | never (reference) | 3.28% | 2.35% | -27.1% | -26.1% | 50.2% | 0.0 | 0% |
| 20% | monthly | 6.83% | 4.88% | -24.8% | -23.7% | 30.2% | 11.9 | 28% |
| 20% | quarterly | 9.55% | 6.89% | -23.8% | -22.6% | 44.4% | 3.9 | 20% |
| 20% | yearly | 10.25% | 7.50% | -26.4% | -22.2% | 50.1% | 0.9 | 13% |
| 20% | drift > 1/4 of target | 7.64% | 5.46% | -24.8% | -23.7% | 25.0% | 3.9 | 22% |
| 20% | never (reference) | 5.90% | 4.34% | -42.3% | -40.9% | 69.4% | 0.0 | 0% |
| 30% | monthly | 9.72% | 7.09% | -35.3% | -34.0% | 42.6% | 11.9 | 37% |
| 30% | quarterly | 13.14% | 9.69% | -34.0% | -32.4% | 57.8% | 3.9 | 25% |
| 30% | yearly | 14.01% | 10.48% | -34.4% | -31.1% | 63.2% | 0.9 | 15% |
| 30% | drift > 1/4 of target | 9.59% | 7.00% | -36.3% | -35.0% | 37.5% | 2.7 | 22% |
| 30% | never (reference) | 8.09% | 6.07% | -52.0% | -50.5% | 79.6% | 0.0 | 0% |

### 70% BTC / 30% ETH

| share | rebalance | CAGR before tax | CAGR after tax | max DD (daily) | max DD (Sunday) | highest share reached | trades / year | turnover / year |
|---|---|---|---|---|---|---|---|---|
| 10% | monthly | 3.90% | 2.71% | -14.0% | -13.8% | 15.5% | 11.9 | 18% |
| 10% | quarterly | 5.23% | 3.70% | -13.9% | -13.7% | 24.7% | 3.9 | 13% |
| 10% | yearly | 6.31% | 4.50% | -15.5% | -13.0% | 33.6% | 0.9 | 8% |
| 10% | drift > 1/4 of target | 4.41% | 3.09% | -12.8% | -12.6% | 12.5% | 5.6 | 16% |
| 10% | never (reference) | 2.73% | 1.95% | -28.8% | -27.7% | 47.9% | 0.0 | 0% |
| 20% | monthly | 7.45% | 5.27% | -26.4% | -26.2% | 29.3% | 11.9 | 32% |
| 20% | quarterly | 9.68% | 6.99% | -26.1% | -25.8% | 42.5% | 3.9 | 22% |
| 20% | yearly | 11.40% | 8.36% | -26.4% | -23.2% | 53.3% | 0.9 | 14% |
| 20% | drift > 1/4 of target | 8.05% | 5.77% | -24.5% | -24.3% | 25.0% | 3.9 | 22% |
| 20% | never (reference) | 4.99% | 3.63% | -44.1% | -42.6% | 67.4% | 0.0 | 0% |
| 30% | monthly | 10.60% | 7.67% | -37.5% | -37.2% | 41.5% | 11.9 | 42% |
| 30% | quarterly | 13.37% | 9.88% | -36.9% | -36.6% | 55.9% | 3.9 | 28% |
| 30% | yearly | 15.49% | 11.63% | -34.6% | -31.6% | 66.1% | 0.9 | 17% |
| 30% | drift > 1/4 of target | 13.40% | 9.80% | -33.8% | -33.5% | 37.5% | 3.9 | 33% |
| 30% | never (reference) | 6.91% | 5.13% | -53.6% | -52.0% | 78.0% | 0.0 | 0% |

What the table shows on this one path: rules that rebalance less often left more of the 2020-2021 rise invested, so they ended with higher returns, more tax and a higher peak share. For the rebalanced portfolios the worst fall came mostly in the 2018 decline right after the entry near the 2017-2018 peak (trough years across rows: 2018, 2019, 2020) and changed less between rules than between shares; never-rebalanced portfolios had their worst fall in 2021-2022 (troughs 2022-11), when the drifted share was large. The drift rule kept the share inside its band by construction and traded 2.7 to 5.6 times a year (quarterly: 3.9). A different path could reverse the return ranking.

## 3. Interest on cash: 0% vs the 3-month Treasury bill series (DEV-035 source)

Cash earns, each day, the latest 13-week coupon-equivalent bill rate published before that day / 365 (average 2.75% a year over the window). Interest is taxed at the same flat 31% tax parameter on the day it is credited; crypto losses do not offset it. Cash part = interest credited after its tax; crypto part = the rest of the gain (price moves net of costs and of tax on realised gains). Monthly rebalancing shown; every rule is in the JSON.

### BTC only, monthly rebalancing

| share | cash | CAGR before tax | CAGR after tax | gain before tax: cash part / crypto part | gain after tax: cash part / crypto part | cash share of after-tax gain | max DD (daily) |
|---|---|---|---|---|---|---|---|
| 10% | 0% | 3.59% | 2.51% | 0.0% / 36.9% | 0.0% / 24.7% | 0% | -13.0% |
| 10% | 3-month bill | 6.18% | 4.28% | 31.2% / 39.4% | 19.5% / 25.8% | 43% | -11.6% |
| 20% | 0% | 6.83% | 4.88% | 0.0% / 80.3% | 0.0% / 53.0% | 0% | -24.8% |
| 20% | 3-month bill | 9.20% | 6.50% | 34.0% / 85.1% | 20.2% / 55.1% | 27% | -23.6% |
| 30% | 0% | 9.72% | 7.09% | 0.0% / 128.6% | 0.0% / 84.1% | 0% | -35.3% |
| 30% | 3-month bill | 11.84% | 8.54% | 35.8% / 135.3% | 20.5% / 87.1% | 19% | -34.4% |

### 70% BTC / 30% ETH, monthly rebalancing

| share | cash | CAGR before tax | CAGR after tax | gain before tax: cash part / crypto part | gain after tax: cash part / crypto part | cash share of after-tax gain | max DD (daily) |
|---|---|---|---|---|---|---|---|
| 10% | 0% | 3.90% | 2.71% | 0.0% / 40.7% | 0.0% / 26.9% | 0% | -14.0% |
| 10% | 3-month bill | 6.50% | 4.48% | 32.1% / 43.2% | 19.8% / 28.0% | 42% | -12.5% |
| 20% | 0% | 7.45% | 5.27% | 0.0% / 89.7% | 0.0% / 58.1% | 0% | -26.4% |
| 20% | 3-month bill | 9.83% | 6.89% | 36.0% / 94.7% | 21.0% / 60.1% | 26% | -25.3% |
| 30% | 0% | 10.60% | 7.67% | 0.0% / 145.6% | 0.0% / 93.3% | 0% | -37.5% |
| 30% | 3-month bill | 12.74% | 9.12% | 38.9% / 152.5% | 21.7% / 96.1% | 18% | -36.6% |

The crypto part is a little larger with bill interest than at 0% because each rebalance moves part of the interest earned into crypto. Interest on cash also makes the worst fall slightly smaller (the cash cushion grows), and adds to after-tax return more at small shares, where most of the money is cash. Interest rates were near zero in 2020-2021 and 4-5% in 2023-2025, so this split depends on the rate path.

## 4. Consistency check

The monthly, 0%-cash, before-tax rows use the DEV-038 engine unchanged and reproduce DEV-038 table B (full 2018-2026) exactly:

| mix | share | CAGR DEV-039 | CAGR DEV-038 | max DD DEV-039 | max DD DEV-038 |
|---|---|---|---|---|---|
| BTC only | 10% | 3.59% | 3.59% | -13.0% | -13.0% |
| BTC only | 20% | 6.83% | 6.83% | -24.8% | -24.8% |
| BTC only | 30% | 9.72% | 9.72% | -35.3% | -35.3% |
| 70% BTC / 30% ETH | 10% | 3.90% | 3.90% | -14.0% | -14.0% |
| 70% BTC / 30% ETH | 20% | 7.45% | 7.45% | -26.4% | -26.4% |
| 70% BTC / 30% ETH | 30% | 10.60% | 10.60% | -37.5% | -37.5% |

## 5. Limits and caveats

- Simulated history only, not a forecast. Resampled paths reuse observed weeks, so they cannot contain a crash worse than the worst 8-week stretches in the sample. Weekly data hides falls inside the week. ETH has a short history (from 2017-08). 2011-2016 BTC prices come from thin exchanges. The 31% figure is only a flat tax parameter. No weight is recommended.
- Weekly closes hide falls inside the week; the real-history section reports, for the same portfolios, the daily-close drawdown next to the Sunday-close drawdown to show the size of that gap on the observed path.
- 8-week blocks keep short-term clustering but cut long bear markets (about one year) into pieces, so the bootstrap can understate long, slow declines; it also cannot produce a market worse than the worst 8-week stretches in the sample.
- The bootstrap uses cash at 0% and no tax; the real-history section shows that bill interest reduces drawdowns a little, so the bootstrap is the stricter case on that point.
- ETH weeks exist only from 2017-12 in the joint resampling, so the 70/30 stress sees one full ETH bear market (2018) and one deep decline (2021-2022).
- The tax treatment is only a flat 31% tax parameter (realised gains, losses carried forward, interest taxed when credited). It is not a statement about any tax law.
- Real-history results are one path; the order of rebalancing rules by return is not a forecast.
- No weight, rule or timing is recommended. Nothing here is a trade instruction.

## 6. Ranked next steps

1. **Daily-data and longer-block stress** (pre-registered): repeat section 1 on daily returns and with 26- and 52-week blocks, to measure how much the weekly sampling and the 8-week blocks understate the chance of passing 30%. Highest value: both biases point the same way.
2. **Owner input on the tolerance**: the 5% chance and the 5-year horizon are the task's reference points; the owner may want to confirm which chance of passing the 30% limit is acceptable, since the share at that line moves with it (see the 10%-15%-20% rows).
3. **Rebalancing rules on resampled paths**: compare monthly, quarterly, yearly and drift on the bootstrap paths with cost and the flat 31% tax parameter, so that the return differences in section 2 can be judged across many paths instead of one.
4. **Cash interest inside the stress**: add the bill series (resampled with the same blocks from 2018-2026) so that sections 1 and 3 use the same cash assumption.
5. **Refresh with new data** each year: append new weeks and re-run with the same plan (new plan id) to see whether the 5% line moves.
