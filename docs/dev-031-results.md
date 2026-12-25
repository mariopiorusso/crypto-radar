# DEV-031 (N2): whale flow from large taker orders: preparation step

**Status: PREPARATION DONE, NOT YET TESTED.** The owner chose Option A (see
[`dev-031-sizing.md`](dev-031-sizing.md)): the full set of 20 coins × 35 months does not fit one worker run. This
task therefore delivers three things:

- the pre-registered plan;
- a resumable collector, to be run separately as a plain script;
- a test runner, checked on synthetic data only.

No aggTrades file from the study window (2024-01 → 2026-11) was processed, and no in-window return, signal or
statistic was computed. The verdict, the results at 0.2/0.5/1.0% and the PB1 comparison come from a later test task.

Offline research only: no trading, keys, orders, spending, or scanner/scoring/alert/snapshot changes.

## 1. Pre-registered plan (committed first)

| Item | Value |
|---|---|
| Plan | [`docs/prereg/dev-031-plan.json`](prereg/dev-031-plan.json), `PR-DEV031-v1` |
| SHA-256 | `395d189ca6e8ccc2fee260ca6a29eaca45d130c6836b5f021d105f042d0f5948` ([`.sha256`](prereg/dev-031-plan.sha256), also hard-coded as `common.PLAN_SHA256`) |
| Commit | `336e8c0`. Committed before any collector code change and before the smoke test, which used only a 2023-12 file |
| Subset | The 20 cheapest full-history coins (by HEAD sizes and listing dates only): ALGO, CRV, KAS, ATOM, QNT, DASH, ICP, TRX, PYTH, DOT, VET, CAKE, STX, FIL, NEAR, LTC, UNI, ETC, ARB, XMR. Monthly aggTrades zips 2024-01 → 2026-11: 700 files, 32.08 GB, plus 35 tiny BTCUSDT 1d kline files for the BTC/PB1 comparison |
| Large order | aggTrade notional ≥ the top-0.1% threshold of the coin's prior 30 UTC days (day d itself excluded). Computed from log histograms (100 bins per decade). Needs at least 20 prior days |
| Signal | W = (Σ large taker buy − Σ large taker sell) / Σ all taker notional over the 168 hours before Monday 00:00 UTC. Defined only if at least 160 hours are present and every present hour has a threshold. Ranked high = good; the only signal tested (m = 1) |
| Portfolio | Top quintile (k = ceil(N/5)) vs the equal-weight eligible universe. Entry is the first trade at or after t; weekly hold. Cash if fewer than 10 coins are eligible |
| Periods | 148 Mondays, 2024-01-29 → 2026-11-23. In-sample is the first 40%: 59 weeks, to 2025-03-10. Test is the other 89 weeks, 2025-03-17 → 2026-11-23, with halves of 45 and 44 weeks. Forward holdout from DEV-028 collector data: 12 weeks, PENDING |
| Costs | Base 0.5% round trip; 0.2% and 1.0% reported. DEV-022 turnover rule |
| Pass (verbatim DEV-022 C1–C6) | C1 mean weekly spread at 0.5% > 0 and block-bootstrap CI lower bound > 0. C2 Holm-adjusted p (m = 1) < 0.05. C3 positive in both test halves. C4 Sharpe above the universe and BTC hold. C5 drawdown no deeper than the universe. C6 holdout > 0. DEV-025 PB1 comparison reported |

## 2. Collector: resumable, stream-and-delete, with disk guard

`research/whale_flow/aggregate.py` handles one file at a time. Before every download it checks five things:

1. a stop request;
2. the optional time budget;
3. **free disk ≥ 25 GB** on the drive holding `--out`;
4. **kept data ≤ 1 GB**;
5. **transfer ≤ 40 GB across all runs**. A file is not started if the bytes already transferred plus its
   expected size would exceed 40 GB.

Each file is handled in this order:

1. Fetch the published `.CHECKSUM`.
2. Download the zip to `<out>/tmp_raw`.
3. Check its size and SHA-256. A mismatch is refused.
4. Stream-parse the CSV inside the zip. It is never extracted to disk.
5. Write `<out>/agg/<SYM>/<YYYY-MM>.json` atomically. This holds the hourly large/all buy/sell notional and counts,
   first/last price, the daily threshold and the daily histograms.
6. Delete the zip. This always happens, also on errors and Ctrl+C.
7. Append the ledger line.

A crash during a file redoes that file. `state.json` records the bytes transferred, the minimum free space seen, and
every run's start/end bytes and free space.

The per-day threshold is computed in a single streaming pass: when a new UTC day starts, only earlier days'
histograms are used, so there is no lookahead. A coin's earlier months are read from its own saved aggregates.

### Exact collection commands (run by the owner as a plain script; not started by this task)

```powershell
cd C:\crypto-radar            # after this branch is merged and pulled
# full collection, resumes automatically; stop any time with Ctrl+C or --request-stop
C:\crypto-radar\.venv\Scripts\python.exe -B -m research.whale_flow.aggregate
# optional: limit one session to N minutes (stops cleanly between files)
C:\crypto-radar\.venv\Scripts\python.exe -B -m research.whale_flow.aggregate --minutes 90
# progress, bytes transferred vs the 40 GB cap, kept bytes, free disk, complete yes/no (no network)
C:\crypto-radar\.venv\Scripts\python.exe -B -m research.whale_flow.aggregate --status
# from a second window: ask a running collector to stop after its current file
C:\crypto-radar\.venv\Scripts\python.exe -B -m research.whale_flow.aggregate --request-stop
```

- Output goes to `C:/crypto-radar-data/dev031` by default. Override it with `--out` or `DEV031_OUT`.
- Exit codes:
  - `0`: complete;
  - `3`: clean stop; the reason is printed and stored in `state.json`;
  - `2`: refused.
- A `COLLECT.lock` file prevents two collectors from running at once. If a hard kill leaves it behind, delete it
  only when no collector is running.
- **Projection:** about 32.1 GB transferred and about 4–4.5 hours of processing. This is based on 0.45 s per MB
  measured below, plus per-file round trips. About 165 MB is kept.

### Smoke test on real Binance files (outside the study window)

The real collector was run once on **ALGOUSDT aggTrades 2023-12** and **BTCUSDT 1d klines 2023-12**. Both months are
before the study window. It wrote to a gitignored `data/dev031/smoke_out`, which was then deleted. Only format,
timing and deletion were checked; no flow or return figure was looked at.

| Item | Value |
|---|---|
| ALGOUSDT 2023-12 | 31,407,596 bytes, SHA-256 matches `.CHECKSUM`, 1,998,683 rows, 744 hours, 0 out-of-order, 0 out-of-month, 14.05 s |
| Threshold days | 11 of 31: 1–20 December correctly have none, because no earlier month was collected |
| BTCUSDT 1d 2023-12 | 2,129 bytes, checksum OK, 31 daily opens |
| Raw files left | 0 |
| Kept (before discard) | 232,899 bytes for one coin-month |

## 3. Test runner: checked on synthetic data only

`research/whale_flow/evaluate.py` refuses to run unless all three of these hold:

1. The plan bytes match the committed SHA-256.
2. The collection under `--out` is complete. Every planned coin-month and BTC month must have a final ledger status.
3. `<out>/<PHASE>_RUN.lock` does not exist. The runner writes this lock before it computes anything, which
   enforces in-sample once and test once.

The test phase also refuses until the in-sample phase has run. The runner reuses DEV-022's portfolio maths,
bootstrap and criteria (`research/derivatives_ranks/portfolio.py`), with Holm m = 1. It also reports DEV-025 PB1:
BTC hold at 0.15% per side, with CAGR, Sharpe, max drawdown, Sharpe by year, and the beat rule.

### Exact test commands (later task, after `--status` shows `"complete": true`)

```powershell
C:\crypto-radar\.venv\Scripts\python.exe -B -m research.whale_flow.evaluate insample   # once -> docs/dev-031-in-sample-results.json
C:\crypto-radar\.venv\Scripts\python.exe -B -m research.whale_flow.evaluate test       # once -> docs/dev-031-test-results.json
```

## 4. Bytes and disk (this run)

| Item | Value |
|---|---|
| Bytes transferred | 31,409,911 (smoke test only; the step-1 run on 2026-12-22 added about 19.1 MB of HEAD-sized samples) |
| Bytes kept | 0. Smoke aggregates were deleted; `data/dev031` holds only the step-1 `sizing.json` and small helper files |
| Disk free on C: before / after | 292.45 GB / 292.45 GB. The guard needs 25 GB |
| Study-window files processed | 0 |

## 5. Tests

Command: `python -m unittest tests.test_dev031_whale_flow`. Result: **29 tests, OK**. pytest is not installed in any
interpreter in this environment. The tests cover:

- plan hash (also on a CRLF checkout) and code constants equal to the plan;
- subset and period arithmetic;
- point-in-time threshold, sides, hours, and out-of-order/out-of-month rows;
- BTC kline parsing;
- stream-and-delete with checkpoint/resume and threshold carry-over across months;
- the disk guard, both up front and part-way through;
- the transfer cap, using expected size;
- the kept-data cap, stop request, time budget, checksum refusal, `--status` and the lock;
- on synthetic data, the runner:
  - finds an informative signal;
  - fails an uninformative one;
  - holds cash when fewer than 10 coins are eligible;
  - refuses on an incomplete collection, a rerun, or a hash mismatch.

## 6. Ranked next steps

1. **Owner: run the collection.** Use the commands in §2, in one or more sessions, until `--status` reports
   `complete: true`. It needs about 4–4.5 h and about 32 GB of bandwidth. It stays under the 40 GB cap and keeps
   about 165 MB.
2. **Queue DEV-031b (test task):** run `evaluate insample`, then `evaluate test`, once each. Then write the results
   at 0.2/0.5/1.0%, the PB1 comparison and the verdict into this file.
3. **Forward holdout (C6):** once DEV-028 has collected at least 30 + 7 days plus 12 weeks for the 20 coins, run the
   pre-registered bucket-resolution holdout in a separate task.
4. Only if N2 passes: consider a larger universe (coins 21–38, about 33 GB more) as a new plan version. Do not
   change v1.
