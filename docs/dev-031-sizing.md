# DEV-031 (N2) step 1 sizing: clean stop, blocking clarification

**Result:** stopped at step 1, as the task requires. In one run, the largest subset that fits the
70-minute processing budget is 20 coins × **2 months**, and one of those months is the 30-day
large-order warm-up. That is below the task's minimum of 20 coins × 12 months.

So, as the task requires, **no plan was pre-registered and no aggTrades file from the study window
(2024-01 → 2026-11) was processed.** No signal, return or statistic was computed.

The stream-and-delete aggregator is built and tested, so a collection task can use it directly.

Offline research only. Nothing here touches trading, keys, the scanner, scoring, alerts or the snapshot workflow.

## What was measured

| Item | Value |
|---|---|
| Universe | 71 DEV-021 USDT perpetuals (MAPPED, not stablecoin, BTC and ETH excluded) |
| HEAD requests | 2,485 (71 coins × 35 monthly aggTrades files, 2024-01 → 2026-11). 461 returned 404, all for months before a coin's listing. 0 errors |
| Full-universe size, 2024-01 → 2026-11 | **179.5 GB** compressed (monthly-file Content-Length; daily files hold the same trades) |
| Coins with a full 35-month history | 38 |
| Disk free on the data drive at start | 298.6 GB (the 25 GB guard was never close) |
| Bytes downloaded | ≈ 19.1 MB: three sample daily zips plus their `.CHECKSUM` files. HEAD requests carry no body |
| Raw files kept | 0. Each sample zip was SHA-256 checked against `.CHECKSUM` and then deleted, and the sample aggregates were discarded |

### Three timed samples (end to end: disk guard, checksum, download, SHA-256, parse, aggregate, delete)

The samples are dated 2023-12-13, outside the study window. They measured timing only; no flow statistic was kept.

| File | Bytes | Rows | Seconds |
|---|---|---|---|
| SOLUSDT 2023-12-13 | 13,755,229 | 1,109,019 | 8.23 |
| LINKUSDT 2023-12-13 | 3,967,757 | 261,020 | 3.33 |
| AAVEUSDT 2023-12-13 | 1,324,209 | 95,242 | 2.78 |

Fitted time model: **1.89 s per file + 0.455 s per MB**. Most of the per-file cost is the round trips for the
checksum and the download. Parsing is pure Python: this environment has no numpy or pandas.

### Projections (sizes and listing dates only; cheapest coins with a full history first)

| Subset | Transfer | Daily files | Minutes, daily files | Minutes, monthly files |
|---|---|---|---|---|
| 20 coins × 13 months (2025-11 → 2026-11) | 10.1 GB | 7,904 | **326** | 85 |
| 20 coins × 35 months (2024-01 → 2026-11) | 32.1 GB | 21,280 | 913 | 266 |
| 30 coins × 13 months | 17.7 GB | 11,856 | 507 | 146 |
| 30 coins × 35 months | 65.5 GB | 31,920 | 1,502 | 530 |

At 20 coins, only 2 months fit in the 70-minute budget. **Transfer is not the problem: processing time is.** Even 20 coins × 13
months would take about 5.4 h with daily files, one file at a time. The worker run also times out at 100 minutes.

Details: [`dev-031-sizing.json`](dev-031-sizing.json). It lists the cheapest-first coin order: ALGO, CRV, KAS, ATOM, QNT,
DASH, ICP, TRX, PYTH, DOT, VET, CAKE, STX, FIL, NEAR, LTC, UNI, ETC, ARB, XMR, ….

## Proposed split (needs owner decision)

1. **DEV-031a: resumable collection.** `python -m research.whale_flow.aggregate --minutes 70`, repeated across runs.
   - The collector checkpoints after every file and resumes where it stopped.
   - It keeps the disk guard (stop below 25 GB free, checked before every download), the 40 GB transfer cap and one
     raw file at a time.
   - It needs the plan first: a short pre-registration task commits `docs/prereg/dev-031-plan.json` and its SHA-256
     (subset, large-order rule, signal, splits, costs, verbatim criteria) **before the first study file**. The
     collector refuses to run without it.
   - Recommended subset: the 20 cheapest full-history coins × 35 months (2024-01 → 2026-11). That is 32 GB, which
     gives about 126 weekly rebalances, comparable to DEV-022's 73 test weeks.
   - Run count:
     - daily files: about 913 min, roughly 13 runs of 70 min;
     - monthly files (same trades, 35× fewer round trips; each zip is about 15–90 MB for these coins and is still deleted after parsing):
       about 266 min, roughly 4 runs.
2. **DEV-031b: test.** Weekly rank on the frozen hourly aggregates, using the DEV-022 bench and criteria. It downloads
   nothing apart from BTCUSDT 1d klines for the PB1 comparison.

A 12-month subset (20 × 13 months) would fit in about 2 runs with monthly files. But it gives only about 52 weeks,
which is about 31 test weeks after the 40% in-sample split. DEV-022's 73 test weeks already produced CIs of ±1%/week,
so that design is underpowered. I don't recommend it.

## What is in this PR

- `research/whale_flow/common.py`: universe, URLs, disk guard helpers, generic User-Agent.
- `research/whale_flow/aggregate.py`: the stream-and-delete, checkpointed collector.
  - Hourly large/all buy/sell notional and counts, first/last price, and a daily log-notional histogram.
  - Point-in-time top-0.1% threshold from the prior 30 days' histograms.
  - Checks `.CHECKSUM` SHA-256 and deletes the raw file in a `finally` block.
  - Refuses to start without a hash-verified plan.
- `research/whale_flow/sizing.py` and `research/whale_flow/project.py`: this step-1 measurement and projection.
- `tests/test_dev031_whale_flow.py`: parsing, the threshold rule, deletion, checkpoint/resume, the disk guard, the
  transfer cap, checksum refusal, and the projection.
