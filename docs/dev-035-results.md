# DEV-035: Funding carry (long spot, short USD-M perpetual), BTC + ETH, pre-registered test 2023-01 to 2026-11

**Verdict: FAIL for both rules (C1 and C2).** In the test period neither rule beat the US Treasury bill rate by a margin the statistics can tell apart from zero. Both also fail on the halves/years criterion and at 0.6% cost.

All figures are **simulated backtest results, not real profit**. No trading, keys or real capital were used.

## 1. Pre-registration and runs

| Item | Value |
|---|---|
| Plan | `docs/prereg/dev-035-plan.json` (PR-DEV035-v1) |
| Plan SHA-256 | `bc2fb933790d5d8d2d6ddae7b5a27fc7f1d12d079a978ec22f3d57c6f3737c66` (`docs/prereg/dev-035-plan.sha256`) |
| Plan commit | `8d4d864`, before any carry return, funding average or signal was computed |
| Engine + tests commit | committed before the first evaluation run |
| Development run (2020-01-06 to 2022-12-31) | once, code check only → `docs/dev-035-development-results.json` |
| Test run (2023-01-02 to 2026-11-30) | once → `docs/dev-035-test-results.json` |
| Summary | `docs/dev-035-results.json` |

No rule, parameter or criterion was changed after the plan commit.

## 2. Data (free, keyless; SHA-256 in `docs/dev-035-data-manifest.json`)

| Series | Source | Range | Files |
|---|---|---|---|
| Spot daily klines BTCUSDT, ETHUSDT | data.binance.vision monthly archives | 2020-01 to 2026-11 | 166, all match the published `.CHECKSUM` |
| USD-M perpetual daily klines | data.binance.vision | 2020-01 to 2026-11 | 166, all verified |
| USD-M funding rates | data.binance.vision `fundingRate` | 2020-01 to 2026-11 | 166, all verified |
| 13-week T-bill rate (coupon equivalent) | US Treasury "Daily Treasury Bill Rates" CSV, home.treasury.gov | 2019 to 2026 | 8 yearly CSVs, SHA-256 recorded |

Total 986 KB (cap 100 MB). The DEV-021/DEV-023 files were not reachable from this worktree, so all files were downloaded again and checksum-verified. FRED (DTB3) refused the connection, so the Treasury CSV was used.

## 3. What was simulated (summary of the plan)

- **Position:** for each asset with capital K: spot N, short perpetual N, idle margin 0.5N (K = 1.5N). Split 50/50 BTC/ETH, reset weekly on Monday 00:00 UTC at Sunday closes. Returns are on all capital. **Idle margin earns nothing.**
- **Daily P&L:** spot change minus perpetual change, with quantities fixed between resets, so basis moves count, plus funding (negative funding is paid).
- **C1:** always on. **C2:** on for the week if the annualised mean funding of the previous 7 days, averaged over BTC and ETH and using only events strictly before Monday 00:00, is above bill + 3 pp. Otherwise the capital sits in cash at the bill rate.
- **Costs:** a full round trip of both legs costs 0.3% of N (0.075% per dollar traded), or 0.6% as the stress case. Weekly resets pay on the amount traded. Each period ends with a full exit.
- **Statistics:** daily excess over the bill rate, annualised as 365 × mean. Circular block bootstrap with 28-day blocks, 10,000 draws, seed 35. Holm correction over C1 and C2.

## 4. Test result (2023-01-02 to 2026-11-30, 1,429 days)

| | C1 @0.3% | C2 @0.3% | C1 @0.6% | C2 @0.6% |
|---|---|---|---|---|
| CAGR (simulated) | 4.60% | 5.33% | 4.25% | 4.51% |
| Bill CAGR, same days | 4.70% | 4.70% | 4.70% | 4.70% |
| Annualised excess over bill | **−0.09%** | **+0.60%** | −0.43% | −0.18% |
| Bootstrap 95% interval of excess | [−1.16%, +1.18%] | [−0.32%, +1.77%] | [−1.51%, +0.85%] | [−1.27%, +1.10%] |
| One-sided p | 0.582 | 0.126 | 0.769 | 0.628 |
| Holm p (0.3%, 2 rules) | 0.582 | 0.253 | – | – |
| Max drawdown | −0.41% | −0.19% | −0.48% | −0.39% |
| Weeks on / total | 205/205 | 67/205 | 205/205 | 67/205 |
| Switches | 0 | 27 | 0 | 27 |
| Costs paid (fraction of start capital) | 1.47% | 3.35% | 2.93% | 6.61% |

### Pass criteria (verbatim, test period)

| Criterion | C1 | C2 |
|---|---|---|
| (a) net annual return above bill at 0.3%, bootstrap lower bound > 0, Holm p < 0.05 | **FAIL** (excess < 0) | **FAIL** (lower bound −0.32%, Holm p 0.25) |
| (b) positive excess in both halves and ≥ 3 of 4 calendar years | **FAIL** (H2 negative, 1/4 years) | **FAIL** (H2 negative, 2/4 years) |
| (c) max drawdown no deeper than 5% | pass | pass |
| (d) excess still above 0 at 0.6% | **FAIL** | **FAIL** |
| Short-leg liquidation (daily highs) | none | none |
| **Verdict** | **FAIL** | **FAIL** |

### Halves and calendar years (annualised excess over bill, 0.3%)

| Period | C1 | C2 | C2 weeks on | Bill return | Mean annualised funding BTC / ETH |
|---|---|---|---|---|---|
| H1 2023-01-02 to 2024-12-31 | +1.44% | +1.54% | | | |
| H2 2025-01-01 to 2026-11-30 | −1.69% | −0.39% | | | |
| 2023 | −0.20% | +0.06% | 40% | 5.34% | 7.9% / 8.3% |
| 2024 | +3.06% | +3.01% | 64% | 5.25% | 11.9% / 13.0% |
| 2025 | −1.09% | −0.37% | 19% | 4.25% | 5.1% / 4.9% |
| 2026 (Jan to Nov) | −2.34% | −0.40% | 6% | 3.57% | 3.4% / 2.2% |

Share of negative funding events rose from 8–10% (2023–2024) to 23–29% (2026).

### Why it fails

Funding is paid on the short notional N, which is only **two thirds of the capital**. The other third is idle margin that earns nothing. A 7.9–8.3% funding year such as 2023 therefore yields about 5.4% on capital before costs, which is about the same as the 5.3% bill rate then. Weekly resets cost about 0.38% a year at 0.3% (C1). From 2025 on, funding fell below the bill rate. C2 mostly sat in cash and was close to the bill by construction, and its switching costs ate most of its small edge.

## 5. Short-leg liquidation check (50% margin, weekly resets, daily highs, assumed 1% maintenance margin)

| Period | Rule | Worst rise vs reset price (BTC) | Worst rise (ETH) | Lowest margin ratio | Liquidated? |
|---|---|---|---|---|---|
| Test | C1 | +29.2% (week of 2023-03-13) | **+44.3% (week of 2025-05-05)** | 4.1% (ETH) | No |
| Test | C2 | +24.2% (2024-02-26) | +32.4% (2024-11-04) | 13.5% | No |
| Development (info) | C1, C2 | +36.2% / +32.4% | **+61.9% (2020-03-13)** | −7.3% | **Yes** |

- In the test period no rule would have been liquidated. **C1 came close, though:** in the week of 2025-05-05, ETH's perpetual high was 44% above the reset price, leaving about 4% of notional as margin. A maintenance rate above 4%, or margin below 50%, would have liquidated the short leg.
- In development, the ETH perpetual's daily high on 2020-03-13 was 323.0, while spot's high that day was 139.68. That is a last-price spike in Binance's archive. Under the pre-registered daily-high rule it counts as a liquidation. Development is information only, but the case shows that a single wick can wipe out the short leg's margin. Whether the exchange's mark price, which is what liquidates, also spiked is not modelled.
- **Exchange default, withdrawal freezes and auto-deleveraging are not modelled.** The loss on default would be the whole margin plus any unrealised short-leg gain held on the exchange, far larger than the excess studied here.

## 6. Against BTC hold (PB1)

PB1 (BTC spot buy-and-hold, 0.15% per side) over the same test days: CAGR 38.5%, Sharpe (rf = 0) 0.94, max drawdown −53.0%. Both carry rules have far lower return and far shallower drawdown. **PB1's beat rule does not decide this verdict**, because the carry position has no market exposure and is judged against the bill rate instead. Measured by the PB1 rule, the carry rules lose on CAGR and win on Sharpe and drawdown, so they would not "beat PB1" either.

## 7. Development run (2020-01 to 2022-12, code check, information only)

C1 at 0.3%: CAGR 14.1%, excess +12.4% a year, driven by 2020 (+14.7%) and 2021 (+23.3%), when funding paid 17–38% a year. 2022 was already negative (−0.7%). The 2020-03-13 liquidation makes it FAIL even there. The strong 2020–2021 numbers come from the high-leverage bull market and did not carry over to 2023–2026.

## 8. Capacity and access caveats

- These are simulated returns on daily bars. Real funding is applied to mark-price notional at each settlement, and positions opened exactly at 00:00 may miss the 00:00 settlement. The model credits the Monday 00:00 event to a position opened at that moment, a small favourable simplification.
- No interest on margin, no spot-borrow or transfer delays, no taxes.
- Capacity: BTC/ETH perpetual depth is large relative to a small account, but at size, funding itself falls as more capital chases it.
- Access: **whether the owner may legally and practically use USD-M perpetuals at all is not established.** This test does not answer it.
- Counterparty: both legs sit on one exchange, so exchange default hits the whole position.

## 9. Ranked next steps

1. **Close the funding-carry line at these settings.** Do not re-tune the threshold, margin or rebalancing on 2023–2026, because that data is spent. Like the earlier directional and regime-filter tests, it shows no edge after costs, here measured against the bill rate.
2. **Only if the owner confirms perpetuals are usable** (access, jurisdiction, risk appetite): pre-register a **forward-only** test (from 2026-12) of a capital-efficient variant in which idle margin is held in a bill-yielding collateral. Unpaid idle margin was the main drag. Paper only, with the same bill-rate hurdle.
3. Low priority: a broader coin set or other venues. Capacity, counterparty and wick risk grow faster than the expected carry.

## 10. Reproduce

```
python -m research.funding_carry.fetch                     # download + manifest (≈1 MB)
python -m research.funding_carry.run --period development  # refuses to run twice
python -m research.funding_carry.run --period test         # refuses to run twice
python -m research.funding_carry.report                    # docs/dev-035-results.json
python -m unittest tests.test_dev035_funding_carry
```
