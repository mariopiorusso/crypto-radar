# DEV-030 (N3): Binance listing-announcement event study: results

**Verdict: FAIL.** Buying at announcement +30 min and selling at +24 h loses money after costs on 168 events. Mean net excess is **-1.06%** at 0.5% round trip (95% CI -2.44% to +0.48%), and it is negative in both chronological halves.

A scanner polling every few minutes cannot profit from these announcements. The price move happens before the +5 min entry is possible.

## Provenance
- **Plan:** `docs/prereg/dev-030-plan.json` (PR-DEV030-v1), committed in 79ef03b before any 1m/1h price was downloaded or any return computed.
  - **SHA-256 `b0d8a2192c2adbedc719da0b4fcd8d7dcb7bb97e69dc6b3e7fe7372a7fd1b999`** (`docs/prereg/dev-030-plan.sha256`, hash of the LF file). The runner refuses to run on a mismatch.
  - The pass/fail text is copied verbatim into the plan.
- **Events:** frozen in `docs/dev-030-events.csv` (SHA-256 `94743b44...`) and `docs/dev-030-events-freeze.json`.
  - Source: 457 Telegram preview pages, combined SHA-256 `5b809c03...`.
  - Eligibility used 1d candle dates only (archive hash `b8b762b1...`).
  - The evaluation ran once.
- **Step 1 sources:** see `docs/dev-030-step1-access.md`.
  - Only Binance qualified, via its official Telegram channel's public preview: keyless, timestamps to the second, history from 2017.
  - The Binance `bapi` JSON is robots-disallowed. Upbit's robots.txt disallows generic agents. Coinbase history needs an X login or is dated by day only.
  - So "by exchange" here means Binance only.

## Event counts by source (Binance Telegram, announcements dated 2022-01-01..2026-11-30)
| Kind | Mentions | Eligible | Main exclusions |
|---|---|---|---|
| Margin additions | 416 (all years) | **171** | 164 not on spot USDT the day before; 28 repeat margin mentions (e.g. new quote pairs); 6 stablecoins |
| Spot listings | 414 | 0 | 96 in-window listings were for coins not yet on Binance spot USDT (by design); the rest are outside the window |
| Futures launches | 6 | 0 | The channel carries almost no futures-launch posts; all 6 fall outside the window |

- 168 of the 171 frozen events have a pre-announcement price (t0-60 min) and enter every analysis.
- They span 85 announcement posts.
- **All tested events are margin additions.**

## Results: net excess return vs the same-hour top-50 equal-weight control (mean; 95% cluster-bootstrap CI)
| Entry -> exit | 0.2% cost | 0.5% cost | 1.0% cost | Gross coin | Control |
|---|---|---|---|---|---|
| +5 min -> +24 h | -0.64% | -0.94% (-2.36, +0.62) | -1.44% | -1.63% | -1.19% |
| **+30 min -> +24 h (primary)** | -0.76% | **-1.06% (-2.44, +0.48)** | -1.56% (-2.94, -0.02) | -1.75% | -1.19% |
| +2 h -> +24 h | -0.60% | -0.90% (-2.23, +0.59) | -1.40% | -1.43% | -1.04% |
| +5 min -> +7 d | -0.70% | -1.00% (-3.86, +1.86) | -1.50% | -4.75% | -4.25% |
| +30 min -> +7 d | -0.83% | -1.13% (-3.95, +1.73) | -1.63% | -4.88% | -4.25% |
| +2 h -> +7 d | -0.66% | -0.96% (-3.74, +1.81) | -1.46% | -4.56% | -4.10% |

**Primary rule checks (0.5% cost):**
- At least 100 events: yes (168).
- Mean > 0: no (-1.06%).
- CI lower bound > 0: no (-2.44%).
- First half > 0: no (-1.86%).
- Second half > 0: no (-0.25%).
- Hit rate: 39%.

## Descriptive (not tested)
- **Pre-run:** from t0-60 min to t0+5 min the coin beats the control by **+0.62%** (CI +0.15% to +1.07%; 61% positive).
  - The pop is already in the price at the earliest realistic entry.
- **7-day reversal:** from +24 h to +7 d, excess is -0.25% (CI -2.68% to +2.19%).
  - First half +0.66%, second half -1.16%.
  - There is no reliable reversal, so the evidence does not support using margin additions as an exit/avoid signal either.
- **By exchange:** Binance only. By kind: margin only (see the counts table).
- **Scanner alerts (snapshot-002):** the alert window is 2026-09-22..2026-12-08, and no eligible event falls inside it, so nothing can be said (`docs/dev-030-scanner-alerts.json`).

## Limitations
- The Telegram post time may lag the website by seconds to minutes. This makes entries slightly later, but the conclusion holds even for the +5 min entry.
- The test covers margin additions only. Futures launches are not on this channel, and new spot listings have no pre-listing Binance spot price.
- The scanner alert check had no overlapping events.

## Ranked next-step proposal
1. **Close N3 for margin announcements.** There is no tradable post-announcement drift for a few-minutes-late entry, and no exit/avoid value. Do not add listing-announcement alerts to the scanner.
2. **Only if wanted:** a small, separate pre-registered check of Binance futures-launch announcements. It would need a source that is allowed and keyless, such as a futures-specific public channel if one exists. Confirm access first, as in step 1. Expected value is low given the pre-run result.
3. **Deprioritise** other-exchange listings (Upbit, Coinbase) until a free, permitted minute-timestamped source exists. Move on to DEV-031 (N2).
