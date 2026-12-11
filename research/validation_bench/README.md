# CryptoRadar validation bench (DEV-013)

A single, reusable way to judge any trading signal by **money made after costs**, against a same-hour
random-coin control and passive benchmarks (cash, BTC buy-and-hold). Offline research only: it reads price
paths and signal events you give it and writes a JSON report. It never touches the scanner, scoring, alerts,
trading, deployment or the snapshot workflow, and it downloads nothing.

The trade rules are extracted **unchanged** from the CRADAR-SNAPSHOT-002 decision-value study
(`research/cradar_snapshot_002/decision_value.py`, committed unchanged in c80a2b1):

| Rule | Value (frozen) |
|---|---|
| Entry | first recorded price **strictly after** the signal receipt time, at most 15 min later; otherwise dropped |
| Exit | +5% take-profit / −5% stop-loss on sampled prices, else close at 24 h (price within 30 min of the target) |
| Horizon | trades whose 24 h horizon ends after the cutoff are dropped (`incomplete_horizon`) |
| Costs | round trip, deducted once per trade: 0.2% / **0.5% (base)** / 1.0% |
| Control | every universe asset entered at every whole hour, same rules; edge = trade return − mean control trade of the same hour (fallback next hour, then previous hour), same direction |
| Uncertainty | 95% bootstrap that resamples whole UTC entry days (2000 reps, seed 7) |

## Inputs

* **Signal events**: `SignalEvent(signal, asset, ts, direction=+1, size=1.0)`. `ts` is the epoch time the signal
  was *received*. `direction` −1 simulates a short (TP/SL apply to the short P&L). `size` weights capital in the
  portfolio comparison only. CSV form: `signal,asset,ts[,direction][,size]` (ISO times, naive = UTC; direction
  `long`/`short`/`1`/`-1`).
* **Price source**: `PriceSource({asset: [(epoch_ts, price), ...]})`, a CSV `ts,asset,price`, or the `paths.pkl`
  written by `research/cradar_snapshot_002/load_prices.py`.

## Report (per signal)

* `trades`, `distinct_days`, `assets`, `trades_per_day`, `dropped` (by reason: no price series, no entry price,
  incomplete horizon, no exit price, no control)
* `hit_plus5_pct` / `hit_minus5_pct` (price touched +5% / −5% within 24 h of entry), the same-hour control rates
  and lift CIs
* `net_per_trade_pct` at 0.2/0.5/1.0% cost (TP/SL rule), base-cost CI, plain 24 h hold net, win rate, exit mix
* `edge_vs_random_pct` with day-bootstrap 95% CI (TP/SL and plain hold)
* `portfolio`: net return, annualised volatility, Sharpe (365 d, rf 0) and max drawdown for the signal strategy,
  **cash** and **BTC buy-and-hold** (`--benchmark-asset`, default `bitcoin`) at each cost level, plus day-bootstrap
  CIs of the strategy's mean daily return and of its daily excess over buy-and-hold.
  Strategy book: each UTC day's capital is split (by `size`) across the trades entered that day and earns their net
  TP/SL return; days without trades sit in cash. Buy-and-hold runs 00:00 UTC of the first trade day to 00:00 UTC
  after the last, with one round-trip cost. This is a simple daily book, not an intraday mark-to-market: trades
  entered late in a day can overlap the next day's book.

## Frozen train/test split and pre-registration

A split file `{"train_end": "2026-11-15T00:00:00Z", "embargo_hours": 24}` defines:

* **train**: signals received before `train_end`; prices after `train_end` are invisible, so every train trade must
  finish by `train_end`. No plan needed.
* **test**: signals received at or after `train_end + embargo`. The bench **refuses** (`PreregistrationError`, CLI
  exit code 2) unless you pass a pre-registration plan and its SHA-256. The plan must be JSON, hash to the supplied
  digest, contain the identical `split` and list every signal being reported, e.g.
  `{"id": "PR-001", "split": {...}, "signals": ["market"], "hypothesis": "...", "decision_rule": "..."}`.
* `all` with a split supplied also needs the plan (it contains test data).

Freeze the plan before looking at test results; record its SHA-256 (`certutil -hashfile plan.json SHA256` or
`python -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" plan.json`).

## Run

```powershell
# generic signal evaluation
python -m research.validation_bench.cli --events data/events.csv --prices data/prices.csv `
    --cutoff 2026-12-09T16:24:31Z --out data/bench_report.json

# frozen split: train is open, test needs the hashed plan
python -m research.validation_bench.cli --events data/events.csv --prices data/prices.csv --cutoff 2026-12-09T16:24:31Z `
    --split data/split.json --period test --prereg data/plan.json --prereg-sha256 <sha256> --out data/test_report.json
```

From Python: `report, rows = run_bench(events, prices, cutoff=..., split=..., period=..., prereg_path=..., prereg_sha256=...)`.
Run from the repository root (`-m` needs the root on `sys.path`, so `python -I` cannot be used for these modules).

## Reproducing CRADAR-SNAPSHOT-002 (regression)

```powershell
# workdir = output of research\cradar_snapshot_002\load_prices.py on the verified snapshot
#   (archive SHA-256 6359004fec7f6b81fb13833893c1a7582bf83626ae9ddd276cc431e1a1b52205, cutoff 2026-12-09T16:24:31Z)
python -m research.validation_bench.snapshot002 C:/cradar-snap002/work         # prints table, exit 0 only if exact
$env:CRADAR_SNAP002_WORKDIR = 'C:/cradar-snap002/work'; python -m unittest tests.test_validation_bench
```

`snapshot002.reproduce()` rebuilds `results.json` (every field, both the full period and the post-26-Nov subset)
using the bench; the command diffs it against the committed `research/cradar_snapshot_002/results.json`.

Reproduced study table (rendered by `snapshot002.render_table` from the study results; the test suite checks it is
byte-identical to the table in the study README):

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

### Verification status

* **Verified here:** on a synthetic snapshot (8 coins, 90 episodes, gaps and missing scans, spanning the 26 Nov
  subset) the committed, unchanged `decision_value.py` and the bench produce **identical** `results.json` (all
  fields, all signals, control and bootstrap CIs) — `test_bench_equals_original_study_script_on_synthetic_snapshot`.
* **Needs the owner PC:** the snapshot extract (`episodes.json`, `paths.pkl`) is not in the repository and was not
  downloaded (guardrail). `test_reproduces_snapshot002_results_exactly` runs when `CRADAR_SNAP002_WORKDIR` is set and
  is skipped otherwise.

## Tests

```powershell
python -m unittest tests.test_validation_bench -v
```

Covers no-lookahead entry (strictly-after entry, tamper-invariance to prices at/before the signal, 15-min entry
tolerance, train cannot see prices after `train_end`), incomplete horizons (cutoff boundary, missing exit price,
drop counts), cost accounting (TP/SL/time exits, gap overshoot, shorts, one round-trip cost per trade at each level,
portfolio vs cash and BTC hold), the day-level bootstrap (whole-day resampling, determinism, equality with the study's
`boot_ci`), the pre-registration gate (API and CLI), and the study reproduction.
