# DEV-011: false-positive analysis on a full eligible asset-hour denominator

**Status: method, code and tests only. DO NOT PROMOTE.** Offline research. Nothing here changes the scanner, scoring,
alerts, trading, deployment or the snapshot workflow; it downloads nothing and opens the snapshot extract read-only.

The CRADAR-SNAPSHOT-002 study (`research/cradar_snapshot_002/`, PR #29/#30) already shows that every alert
(including non-movers) loses money after costs and has no edge over a same-hour random coin. DEV-011 adds the
classification view that the earlier evidence lacked: the 26 Nov candidate-shadow study (PR #20,
`docs/candidate-shadow-report.md`) explicitly drew its controls "from existing research episodes rather than all
eligible asset-days" and therefore could not state population precision or a false-alert rate. This module builds
that full denominator.

## Provenance (not re-verified in this worktree)

| Item | Value | Source |
|---|---|---|
| Snapshot | CRADAR-SNAPSHOT-002, cutoff `2026-12-09T16:24:31.108124Z` | `research/cradar_snapshot_002/README.md` |
| Archive SHA-256 | `6359004fec7f6b81fb13833893c1a7582bf83626ae9ddd276cc431e1a1b52205` | same (verified on the owner PC 10 Dec 2026: manifest, 5 volumes, archive, `quick_check` ok) |
| Row counts | 1,053 episodes; 2,267,300 market observations; 90,662 news records | same |
| Baseline | 26 Nov snapshot, cutoff `2026-11-26T19:47:11.507850Z`, archive `afa96325…5592262` | `docs/candidate-shadow-report.md` (PR #20) |

The snapshot extract lives on the owner PC (`C:/cradar-snap002`) and is outside this worker's sandbox; it was not
downloaded here (guardrail: snapshots stay on that PC). **No snapshot numbers are reported in this PR.** The runner
re-checks what it can at run time: episode count vs 1,053, no price after the cutoff (refuses to run otherwise), and,
with `--archive`, the archive SHA-256 (exit 3 on mismatch).

## Reproduce

```powershell
# workdir = output of research\cradar_snapshot_002\load_prices.py on the verified snapshot (episodes.json, paths.pkl)
python -m research.false_positive.snapshot002 C:/cradar-snap002/work --out data/dev011_false_positive.json `
    --archive C:/cradar-snap002/snap002.zip            # optional hash re-check
python -m research.false_positive.snapshot002 C:/cradar-snap002/work --universe all --out data/dev011_fp_all.json
$env:CRADAR_SNAP002_WORKDIR = 'C:/cradar-snap002/work'; python -m unittest tests.test_false_positive -v
```

Run from the repository root. Prints one table per period (`all`, `baseline_to_nov26`, `after_nov26`) and writes
the full JSON report. Deterministic (bootstrap seed 7, 1,000 reps). About 15 s on 95 assets x 78 days of 5-min data.

## Definitions (frozen before any snapshot run)

| Item | Definition |
|---|---|
| Grid | every universe asset x every whole UTC hour from the first episode start to the cutoff |
| Universe | `episodes` (default; assets with an episode and a price series, same as the study control) or `all` (every priced asset) |
| Eligible cell | reference price in `[h-15 min, h]`; an observation in `[h+24 h, h+24 h+30 min]` before the cutoff; no gap > 60 min in the forward window |
| Excluded (reported, never negatives) | `no_reference_price`, `incomplete_horizon`, `data_gap` |
| Positive (event window) | any sampled price in `(h, h+24 h]` >= reference x 1.05; reference = last price <= h |
| Strategies | first firing per research episode, frozen definitions from the study: **market only** (market anomaly), **news only** (news event), **market OR news** (earliest), **market AND news** (when the later fires), **V1.1** (candidate). Secondary: *market, no news yet* / *news, no market yet* (decided at the firing moment) |
| Alert -> cell | first whole hour >= alert time; the alert is known at that hour (no look-ahead) |
| Deduplication | per strategy and asset: one alert per cell; then drop alerts whose cell is < 24 h after the previous kept alert (overlapping event window). Counts in `dedup` |
| Events | positive cells of one asset < 24 h apart overlap and are merged into one event; onset = first +5% crossing |
| Precision | TP / alerts on eligible cells, with a day-block bootstrap CI and lift vs the same-hour base rate (the grid itself is the random-coin control) |
| Recall | cell recall TP / positive cells (small by construction: one alert covers one hour) and **event recall** = events with an alert on one of their positive cells / events |
| False alerts/day | FP / eligible UTC days |
| Lead time | first +5% crossing in the alert's own window minus alert time; `onset_lag_h` = how far into the event the alert came |
| Coverage | eligible share of the grid, assets alerted, share of events on assets that were ever alerted |
| Subsequent returns | mean/median 1 h, 6 h, 24 h from the reference price, 24 h excess vs same-hour mean, -5% touch rate; for all, true and false alerts |
| Periods | `all`; `baseline_to_nov26` (horizon complete by the 26 Nov cutoff); `after_nov26` (cell hour after it) |

## Missing denominator evidence (stated, not imputed)

Also written into every report under `missing_denominator_evidence`:

* Only the **first** firing of each signal per episode is stored; raw alert volume and re-firings are unknown.
* The scanner's evaluated universe per scan is not stored; episodes exist only where some signal fired.
* Hours without a fresh price (downtime) are excluded; moves there are uncounted.
* Forward windows with > 60 min gaps and horizons past the cutoff are excluded, not treated as negatives.
* Labels use 5-minute sampled prices; signal times are scan times, not provider publication/receipt times.

## Limitations

* No snapshot results yet (owner-PC run required). Do not quote synthetic test numbers as findings.
* One bearish ~12-week regime; same-day alerts and events are correlated (hence day-block CIs).
* "Market only" is read as the single-source signal (as in the study); the exclusive variants are reported beside it.
* +5% / 24 h is the scanner's `significant_move` definition; no thresholds were searched.

## Tests

`tests/test_false_positive.py` (synthetic only): labels and no-look-ahead (prices at/before the hour and after the
horizon cannot change a label), missing data (stale reference, 14 vs 16 min, horizon past cutoff, missing end price,
forward gaps, NaN/zero/negative prices, universe asset with no prices, alerts on ineligible cells), deduplication
(same cell, refractory, per strategy, order invariance, outside universe), event overlap (merged windows, separate
moves, two assets, two alerts in one long event detected once), confusion arithmetic, rates, lead time, returns,
period filters, determinism, the snapshot runner end to end, and refusal to run when prices pass the cutoff.
