# Scanner scores study: results (FAIL)

Pre-registered plan `docs/prereg/scanner-scores-plan.json` (SHA-256 `cad41fa8...9799a`, checked by the runner).
Run 12 Dec 2026 on the owner PC against CRADAR-SNAPSHOT-002 (read-only), commit 840b269. Synthetic tests 7/7 OK.
Historical simulation only; not realised performance. Full JSON stays on the owner PC at
`C:/cradar-snap002/work/scanner_scores.json`.

Inputs: 2,267,300 market rows; 1,668,017 scored `candidate_evaluations`; 2,721 AI assessments; panel 145,482
coin-hours, 102 coins, 17 Sep to 9 Dec 2026. Median pre_score 16.8; 90th percentile 32.9.

## Verdict: FAIL

| Criterion (test period, 17 Nov to 8 Dec, 22 days) | Result |
|---|---|
| (a) top-quintile book beats equal weight, 95% CI lower bound > 0 at 0.5% cost | **No**: +0.03%/day, CI [-0.51, +0.59] |
| (b) top-quintile book beats BTC buy-and-hold | Yes, but only because everything fell: -21.4% vs BTC -27.7% |
| (c) 24 h IC sign the same in train and test | Yes, both slightly negative (-0.022, -0.006) |

## Findings

1. **pre_score does not rank coins.** 24 h IC -0.022 (t -1.84) in train, -0.006 (t -0.35) in test; 1, 6 and 72 h
   are also near zero. In the test period the *lowest* quintile did best (+0.63% excess over 24 h).
2. **Every daily book lost money after costs** in this falling market. Test, 0.5% cost: top quintile -21.4%,
   equal weight -21.9%, BTC -27.7%, cash 0%.
3. **The pre_score >= 45 book looks better but is not evidence of edge.** Its excess over equal weight is positive
   (all data +0.61%/day, CI [0.04, 1.20]) but the test CI includes zero ([-0.40, +1.05]), and the book sits in cash
   on days with no candidate (30 of 80 days), which flatters it in a falling market. Net it still lost (-15.3% test).
4. **AI surge_score is, if anything, inversely related to returns** (Spearman -0.09 train, -0.15 test). Only one
   assessment reached the alert threshold of 80 (-14% excess).
5. Dropping the bottom quintile (avoid filter) did not help (test excess -0.19%/day, CI below zero).

Consistent with the snapshot-002 alert study: the scanner's market signals select volume/volatility, not direction.

## Limitations

One ~12-week bearish regime; 22 test days, so CIs are wide. Full daily turnover assumed (conservative). 5-minute
sampled prices. The `gross` block in the JSON reuses the key name `cum_net_pct`; those figures are before costs.

## What more data would change

To detect a +0.2%/day excess with the observed daily volatility (~1%/day of excess) at 95% confidence needs
roughly 100+ independent test days and ideally a rising and a falling regime, i.e. about 4 more months of scanner
data. Given IC near zero, more data is unlikely to rescue this score; better to spend effort on new data sources.
