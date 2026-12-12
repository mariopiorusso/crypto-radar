# DEV-021: Historical test of the pre-registered hypotheses (PR-DEV020-v1)

**Answer: no.** Neither funding (H1) nor open interest with price (H2) has a real edge that survives costs on the
test period. The 72 h-gainer avoid filter (H4) is not confirmed either. All three in-scope hypotheses are **FAIL**.
H3 and H5 are **DEFERRED** by owner decision (2026-12-12; aggTrades not approved).

Offline research only. Nothing here changes the scanner, scoring, alerts, trading, deployment or the snapshot
workflow.

| Hypothesis | Verdict | Why (test period, 0.5% cost) |
|---|---|---|
| H1 `H1_funding_neg_extreme` (F8 ≤ −0.05%) | **FAIL** | net −0.45%/trade; edge +0.12% with a CI that includes 0 [−0.06, +0.31]; Holm p = 0.092; first half ≤ 0; worse than BTC hold |
| H2 `H2_oi_price_up` (dOI24 ≥ 10%, dPm24 ≥ 3%) | **FAIL** | net −0.50%/trade; edge +0.17% with a CI that includes 0 [−0.05, +0.40]; Holm p = 0.072; second half ≤ 0; worse than BTC hold |
| H3 `H3_large_taker_buy` | **DEFERRED** | owner 2026-12-12: aggTrades (~152 GB) not approved. Plan-equivalent `NOT_TESTED`, enters Holm with p = 1 |
| H4 `H4_top3_72h_gainer` (avoid filter) | **FAIL** | the edge has the **wrong sign**: +0.13% [−0.07, +0.33], not < 0; one-sided p = 0.89; positive in both halves |
| H5 `H5_flow_and_position` | **DEFERRED** | needs H3's aggTrades; same owner decision |

Per the owner's rule ("revisit H3/H5 only if H1/H2/H4 show edge after costs"), these results do not trigger H3/H5.

## 1. Plan hash and the single test run (AC-01)

- `docs/prereg/dev-020-plan.json` SHA-256 = `0b952856032646bc0ca6313bbcf2e7bc53e6c28655bf9f9fe15e7a26d8cbf6bb`. This
  matches `docs/prereg/dev-020-plan.sha256`, and the run recorded the same hash. Both the runner and the bench gate
  refuse any other hash.
- **The test period was run exactly once, by DEV-021 attempt 1** (branch `claude/dev-021-a1`). It started at
  2026-12-12T01:51:58Z and finished at 02:13:30Z, taking 1,292 s. It ran with the code at commit `4f84ea7`,
  committed 3 s before it started. The runner writes `data/dev021/TEST_RUN.lock` first and refuses to run if the
  lock exists. Attempt 1's session then hit its 6000 s timeout **before committing** the results. The run itself
  had completed, and its outputs remained on disk in attempt 1's worktree (lock, `test_run.log`,
  `test_report_full.json`, `test_trades.csv`, `docs/dev-021-test-results.json`).
- **This attempt (a2) did not run the test period again.** A second run would break the plan's "run once" rule.
  Instead it:
  1. restored attempt 1's code, manifest and development results byte-for-byte from commits `c8ae191` and
     `4f84ea7`;
  2. committed attempt 1's results file as [`dev-021-test-results.json`](dev-021-test-results.json). The content
     was transcribed; line endings may differ from the CRLF original;
  3. re-derived every criterion, the Holm step-down, the regime check, every verdict and the data budget from it
     with `research/derivatives_test/audit.py`. The audit found zero mismatches.
- Limitation: this worker's sandbox can read attempt 1's worktree but cannot hash or copy files there. Two
  things were therefore not checked mechanically: that attempt 1's working tree was clean at run time, and
  byte-identity of the copied results. The evidence that the run used `4f84ea7` is the 3 s gap between commit and
  start, and the fact that the output's structure and reason strings match that code exactly. To check by hand,
  `sha256sum` the files in `workspaces/dev-021-a1/data/dev021/`.
- The run labelled H3/H5 `NOT_TESTED`. Its reason text cites a 50 GB cap, because attempt 1's fetcher used that
  cap before the owner scope was set. This report labels them `DEFERRED` per the owner decision. The
  statistical treatment is identical (p = 1, m = 5), so no H1/H2/H4 number depends on the label.

## 2. Data (AC-03)

[`dev-021-data-manifest.json`](dev-021-data-manifest.json) lists the data. Per-file SHA-256 for klines and funding
is in [`dev-021-file-checksums.csv`](dev-021-file-checksums.csv). The metrics list (63,345 files) is gitignored at
`data/dev021/metrics-file-checksums.csv` (SHA-256 recorded in the manifest).

| Dataset | Files VERIFIED / MISSING | Bytes | Periods |
|---|---|---|---|
| `um_klines_5m` | 2,186 / 515 | 752,583,638 | 2023-11 → 2026-11 |
| `um_fundingRate` | 2,139 / 489 | 2,252,372 | 2023-12 → 2026-11 |
| `um_metrics` | 63,345 / 14,473 | 721,128,650 | 2023-12-31 → 2026-11-30 |
| **Total** | | **1,475,964,660 (1.48 GB, under the 2 GB cap)** | |

Every file is either VERIFIED against Binance's `.CHECKSUM` or MISSING because the coin was not yet listed. No
aggTrades file was downloaded. Their size was measured with HTTP HEAD only: 51,611 files totalling 152 GB.

Attempt 1's fetcher (`fetch.py`, left unchanged for provenance) enforces a run-wide 50 GB cap. Its docstring calls
that cap "owner-approved", but this task's cap is **2 GB**. The download actually made is 1.48 GB, so it stays
within the 2 GB cap. `audit.py` checks the manifest total against 2 GB and that no aggTrades dataset is present.

## 3. Regime precondition (computed by the run)

BTCUSDT monthly close-to-close returns, Aug 2025 to Nov 2026:

| Month | 2025-08 | 09 | 10 | 11 | 12 | 2026-01 | 02 | 03 | 04 | 05 | 06 | 07 | 08 | 09 | 10 | 11 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Return % | −6.5 | +5.3 | −3.9 | −17.6 | −3.0 | −10.2 | −15.0 | +1.9 | +11.8 | −3.5 | −20.4 | +7.3 | +25.0 | +6.4 | −7.2 | −23.1 |

Both conditions hold (≥ +5% and ≤ −5% months exist), for the full window and for H4's window ending Aug 2026.
The verdicts are therefore PASS/FAIL, not `INCONCLUSIVE_REGIME`.

## 4. Per-hypothesis results (AC-02)

The bench call follows the plan: `cutoff=2026-12-01T00:00Z`, `FrozenSplit(2025-07-01, 168 h)`, `period='test'`, the
plan path and hash as above, `benchmark_asset='bitcoin'`, `reps=2000`, `seed=7`. H4 is restricted to its window
2025-07-08 → 2026-09-15. The halves are separate bench calls.

Holm, m = 5, α = 0.025 one-sided: sorted p = H2 0.0725 (threshold 0.005), H1 0.0920 (0.00625), H4 0.892
(0.00833), H3 1, H5 1. The first p already fails, so **no hypothesis is significant**.

### H1: funding ≤ −0.05% per 8 h → long. **FAIL**

| # | Criterion | Value | Holds |
|---|---|---|---|
| C1 | net per trade > 0 | −0.45% (CI [−0.75, −0.15]) | ✗ |
| C2 | edge > 0 and CI lo > 0 | +0.12%, CI [−0.06, +0.31] | ✗ |
| C3 | ≥ 300 trades, ≥ 60 days | 1,667 trades (3 dropped: incomplete horizon), 475 days, 59 coins | ✓ |
| C4 | Holm significant | p = 0.0920 vs 0.00625 | ✗ |
| C5 | edge > 0 in each half | −0.002% (1,088 trades) / +0.36% (579 trades) | ✗ |
| C6 | Sharpe > BTC and DD no deeper | Sharpe −1.04 vs −0.80; DD −83.2% vs −53.0% | ✗ |

### H2: OI +10% and price +3% over 24 h → long. **FAIL**

| # | Criterion | Value | Holds |
|---|---|---|---|
| C1 | net per trade > 0 | −0.50% (CI [−0.78, −0.18]) | ✗ |
| C2 | edge > 0 and CI lo > 0 | +0.17%, CI [−0.05, +0.40] | ✗ |
| C3 | ≥ 300 trades, ≥ 60 days | 1,492 trades, 440 days, 73 coins | ✓ |
| C4 | Holm significant | p = 0.0725 vs 0.005 | ✗ |
| C5 | edge > 0 in each half | +0.33% (768) / −0.007% (724) | ✗ |
| C6 | Sharpe > BTC and DD no deeper | Sharpe −3.15 vs −0.80; DD −96.6% vs −53.0% | ✗ |

### H4: top-3 72 h gainer, avoid filter (edge must be < 0). **FAIL**

| # | Criterion | Value | Holds |
|---|---|---|---|
| C1 | (reported only) net per trade | −0.39% | n/a |
| C2-H4 | edge < 0 and CI hi < 0 | **+0.13%**, CI [−0.07, +0.33] | ✗ |
| C3 | ≥ 300 trades, ≥ 60 days (H4 window) | 2,395 trades, 434 days, 71 coins | ✓ |
| C4 | Holm significant (one-sided, edge < 0) | p = 0.892 vs 0.00833 | ✗ |
| C5-H4 | edge < 0 in each H4 half | +0.22% (1,146) / +0.04% (1,249) | ✗ |
| C6 | (reported only) | Sharpe −2.05 vs BTC −0.45; DD −80.2% vs −53.0% | n/a |

The CRADAR-SNAPSHOT-002 finding (72 h winners underperform the next day) does **not** carry over to the earlier
14 months. Under the bench's TP/SL rule, top-3 gainers did slightly *better* than a random coin in the same hour,
though not significantly. A FAIL here means the filter is not licensed.

### Portfolio vs BTC buy-and-hold and cash (0.5% cost, daily book)

| | Window | Strategy net | Sharpe | Max DD | BTC hold net | BTC Sharpe | BTC DD | Cash |
|---|---|---|---|---|---|---|---|---|
| H1 | 2025-07-08 → 2026-11-29 (510 d) | −69.4% | −1.04 | −83.2% | −44.8% | −0.80 | −53.0% | 0.0% |
| H2 | 2025-07-08 → 2026-11-29 (510 d) | −96.1% | −3.15 | −96.6% | −44.8% | −0.80 | −53.0% | 0.0% |
| H4 | 2025-07-08 → 2026-09-14 (434 d) | −72.6% | −2.05 | −80.2% | −28.1% | −0.45 | −53.0% | 0.0% |

Every strategy loses to cash. Each also loses to BTC buy-and-hold, which itself fell 28–45% over these windows.
Daily strategy-minus-hold mean CI (%/day): H1 [−0.39, +0.21], H2 [−0.79, −0.18], H4 [−0.48, +0.04].

Cost sensitivity, net per trade (reported, not decision inputs):

| | 0.2% | 0.5% | 1.0% |
|---|---|---|---|
| H1 | −0.15 | −0.45 | −0.95 |
| H2 | −0.20 | −0.50 | −1.00 |
| H4 | −0.09 | −0.39 | −0.89 |

All three are negative even at 0.2%.

Hit rates show that the signals pick volatile coins, not direction. Each signal hits +5% more often than the
control but hits −5% about as much more often: H1 34.0% vs 22.8% for +5% and 32.4% vs 23.1% for −5%; H2 41.7% vs
22.8% and 39.4% vs 22.8%. More volatility without a directional edge cannot cover 0.5% costs.

## 5. Development period (diagnostics, changed no parameter)

From the bench `train` period, 2024-01-01 → 2025-07-01, with no row at or after 2025-07-01 loaded
([`dev-021-dev-results.json`](dev-021-dev-results.json)):

| | Trades | Days | Net @0.5% | Edge |
|---|---|---|---|---|
| H1 | 1,071 | 428 | −0.56% | −0.14% |
| H2 | 1,590 | 459 | −0.44% | −0.03% |
| H4 | 2,980 | 546 | −0.59% | +0.10% |

These are consistent with the test result.

## 6. Reproduce

```powershell
python -m research.derivatives_test.fetch                     # klines 5m, fundingRate, metrics -> data/dev021/dl (gitignored), ~1.48 GB
python -m research.derivatives_test.run dev                   # development period only
python -m research.derivatives_test.run test                  # REFUSES once data/dev021/TEST_RUN.lock exists (run once)
python -m research.derivatives_test.manifest                  # data manifest + checksums
python -m research.derivatives_test.audit                     # re-derives all verdicts from the committed results
python -m unittest tests.test_derivatives_audit tests.test_derivatives_test tests.test_derivatives_prereg
```

`research/derivatives_test/run.py` is the exact code that ran (commit `4f84ea7`, unchanged). Do not delete
`TEST_RUN.lock` to re-run: under PR-DEV020-v1 the test period is closed.
