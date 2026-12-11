# CRADAR-SNAPSHOT-002: decision value of market, news and V1.1 signals

Historical simulation on the 9 Dec 2026 snapshot (cutoff 2026-12-09 16:24:31 UTC).
No result here is realised performance. Read-only: the scanner, scheduled tasks and workbooks were not touched.

## Reproduce

```powershell
# 1. Download the five volumes + manifest (Drive manifest 1t90uQEjb8bPznhhCdmOPwRHLVKqtYtT9), verify each
#    volume SHA-256, concatenate the chunks, verify archive SHA-256 6359004f...1b52205, extract the .db.
# 2. Extract episodes and price paths (read-only, mode=ro + query_only):
.\.venv\Scripts\python.exe -I research\cradar_snapshot_002\load_prices.py C:/cradar-snap002/snap002.db C:/cradar-snap002/work
# 3. Run the simulation (about 1 minute); writes results.json and alerts.csv:
.\.venv\Scripts\python.exe -I research\cradar_snapshot_002\decision_value.py C:/cradar-snap002/work
```

Verification done on 10 Dec 2026: manifest SHA-256 489fc826...6f918 matched the upload record; all five volume and
chunk hashes matched; reconstructed archive hash matched; SQLite `quick_check` = ok. Row counts: 1,053 episodes,
2,267,300 market observations, 90,662 news records.

## Method

* **Alert** = the first time a signal fired in a research episode (episodes reset after 24 quiet hours), so every
  firing counts, including the ~70-77% whose coin never made a +5% move. Combined alerts fire when the last component fires.
* **Entry** = first recorded price strictly after the alert (≤15 min, normally the next 5-minute scan). No look-ahead.
* **Exit** = +5% take-profit or -5% stop-loss on sampled prices, else close at 24 h. Also reported: plain 24 h hold.
* **Costs** = 0.5% round trip base case (fees ~0.1%/side + spread/slippage); 0.2% and 1.0% sensitivities.
* **Control** = every universe coin bought at every whole hour with identical rules (145,398 trades). An alert's
  *edge* is its return minus the average control trade entered in the same hour, so market regime cancels out.
* **Uncertainty** = 95% bootstrap resampling whole UTC days (alerts on one day are correlated).
* Only alerts with a full 24 h of follow-up before the cutoff are included.

## Results (all alerts, Sep 2026 to 8 Dec 2026)

| Signal | Alerts | +5% within 24 h | Same-hour random coin | −5% within 24 h | Random −5% | Net per trade (TP/SL, 0.5% cost) | Edge vs random (95% CI) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Market anomaly | 919 | 19.9% | 20.1% | 24.9% | 23.4% | −0.88% | −0.06% (−0.28, +0.14) |
| News | 620 | 25.3% | 18.0% | 27.9% | 23.2% | −0.96% | +0.05% (−0.22, +0.30) |
| V1.1 candidate | 489 | 23.9% | 20.9% | 26.4% | 25.7% | −0.74% | +0.19% (−0.14, +0.57) |
| Market or news | 1,006 | 21.2% | 19.6% | 23.6% | 23.0% | −0.84% | +0.02% (−0.15, +0.20) |
| Market and news | 533 | 23.8% | 18.5% | 31.0% | 23.9% | −1.05% | −0.09% (−0.38, +0.21) |
| Market + news + V1.1 | 305 | 32.5% | 20.6% | 32.5% | 24.3% | −0.72% | +0.17% (−0.28, +0.64) |
| M+N, V1.1 already fired | 129 | 28.7% | 18.1% | 32.6% | 25.1% | −1.25% | −0.11% (−0.84, +0.56) |
| M+N, V1.1 not yet fired | 404 | 22.3% | 18.6% | 30.4% | 23.6% | −0.98% | −0.08% (−0.39, +0.23) |
| Random coin-hour control | 145,398 | 16.3% | — | 22.5% | — | −1.01% | — |

Full metrics (1/6/24 h returns, hold-24 h results, exit mix, cost sensitivity, post-26-Nov subset) are in `results.json`.

## Findings

1. **Timing figures reproduce exactly.** 237 moves (210 by 26 Nov, 27 new). Early on the 27 new moves: market 15
   (median 6.12 h), news 16 (7.60 h), V1.1 11 (5.35 h), social 0; market or news 23 of 27. Baseline: market 149,
   news 97, V1.1 26. Every V1.1 early detection had a market or news signal at the same time or earlier.
   "Still in follow-up": 14 unresolved episodes inside the 24 h window (16 if the two that already moved are counted).
2. **The timing view hides the false positives.** Only 17% of market alerts, 17% of news alerts and 7% of V1.1
   alerts preceded a +5% move in their episode. Looking only at the alerts that preceded a move, the
   simulated trades earn +1% to +4% net, which is why the timing analysis looks promising. Across all alerts it is negative.
3. **Signals select volatility, not direction.** News, market+news and market+news+V1.1 raise the chance of a +5%
   move (by 5 to 12 points, CIs exclude zero) but raise the chance of a −5% move about as much. Net edge over a random
   coin bought in the same hour is indistinguishable from zero for every signal and combination.
4. **Every rule loses money after costs**, about −0.7% to −1.3% per trade at 0.5% round trip, and still loses at 0.2%.
   The period was a falling market (random 24 h hold −0.53% gross), so passive holding also lost; the signals did not do better.
5. **V1.1 does not add value over market+news.** As a filter decided when market+news fires, it cuts alerts from 533
   to 129, raises the +5% hit rate (28.7% vs 22.3%) but also the −5% rate, and the net result is no better
   (−1.25% vs −0.98% per trade; edge CIs overlap zero). V1.1 is also almost a subset of the market signal (488 of 489 V1.1 alerts also had a market anomaly).

## Limitations

* One ~12-week, mostly bearish regime; 72 to 76 trading days, so CIs are wide.
* 5-minute sampled prices: stop/take-profit fills use the sampled price (gaps can overshoot, worst trade −55%).
* No position sizing, no shorting, no tax. Episode alerts on the same coin/day remain correlated.
* Rules (±5%, 24 h) were fixed before looking at the results and not tuned; other exit rules were not searched, to avoid overfitting.

## Part 2: can news, social or whale data predict direction? (10 Dec 2026)

```powershell
# separate analysis venv (numpy/pandas/scikit-learn); the scanner's .venv is untouched
python -m venv C:\cradar-snap002\venv; C:\cradar-snap002\venv\Scripts\python.exe -m pip install numpy pandas scikit-learn scipy
C:\cradar-snap002\venv\Scripts\python.exe -I research\cradar_snapshot_002\extract_panel_inputs.py C:/cradar-snap002/snap002.db C:/cradar-snap002/work
C:\cradar-snap002\venv\Scripts\python.exe -I research\cradar_snapshot_002\direction_study.py C:/cradar-snap002/work
C:\cradar-snap002\venv\Scripts\python.exe -I research\cradar_snapshot_002\direction_followup.py C:/cradar-snap002/work
```

Panel: 95 coins x every whole hour, 23 Sep to 8 Dec (145,090 rows). Features use only data at or before the hour;
entry is the next price after the hour. Train before 15 Nov, 24 h embargo, test 16 Nov to 8 Dec. Target = 24 h
return in excess of the same-hour average coin. IC = cross-sectional Spearman correlation, averaged by day; t-stat from daily means.

Data available: market prices/volume; 90,662 news items (91% uncategorised, mostly price-recap headlines);
ApeWisdom for 41 mapped coins from 11 Nov only. **No whale, on-chain, order-flow, funding or open-interest data exists in the
snapshot**; X, StockGeist and other social tables are empty.

Results are in `direction_results.json` and `direction_followup.json`. Summary: no news or ApeWisdom feature kept its sign
and significance out of sample; the only consistent pattern is that recent 72 h winners underperform (IC −0.076 train,
−0.097 test). Combined models reach test IC 0.04 to 0.06 (t 1.3 to 1.7), and their top-3 picks beat random by
+0.28% to +0.38% (CIs include zero) but still lose 0.6% to 0.7% per trade net; long-short loses after costs.
Market-wide news or BTC trend shows no relation to the next day's market return (|rho| ≤ 0.08, 75 days).
