# DEV-022: Weekly derivatives ranks on data we already hold (PR-DEV022-v1)

**Answer: no.** After costs, none of the four weekly ranks (S1 funding, S2 taker ratio, S3 OI minus price,
S4 top-trader long/short change) picks a top quintile that reliably beats the equal-weight universe on the
2025-07 → 2026-11 test period. **All four are FAIL on history.** The forward holdout (2026-12 → 2027-02) is
**PENDING** because its data do not exist yet. It cannot rescue a history FAIL, so all four final verdicts are FAIL.

Offline research only. Nothing here changes the scanner, scoring, alerts, trading, deployment or the snapshot
workflow.

| Signal | Verdict | Test, 0.5% round trip: mean weekly spread vs universe (95% block CI) | Holm p | Halves | Why |
|---|---|---|---|---|---|
| S1 `S1_funding7` (low = good) | **FAIL** | +0.66%/wk [−0.38, +1.58] | 0.313 | +1.57 / −0.28 | CI includes 0; not significant; second half negative. Sharpe and drawdown criteria do hold |
| S2 `S2_taker7` (high = good) | **FAIL** | +0.31%/wk [−0.96, +1.54] | 0.604 | +1.09 / −0.49 | CI includes 0; not significant; second half negative |
| S3 `S3_oi_minus_price7` (high = good) | **FAIL** | +1.09%/wk [−0.15, +2.82] | 0.210 | −0.39 / +2.61 | CI includes 0; not significant; first half negative; drawdown −59.2% deeper than universe −51.6% |
| S4 `S4_toptrader_ls7` (rise = good) | **FAIL** | −0.47%/wk [−1.75, +1.24] | 0.744 | −0.99 / +0.07 | wrong sign; fails every criterion |

Forward holdout (C6): **PENDING** for every signal. The history verdict is FAIL regardless.

## 1. Plan hash and the single test run (AC-01)

- `docs/prereg/dev-022-plan.json` SHA-256 = `b42f46696cd268cb7f259196737e64f260b5d409715c2922f6d27f92f17d34f2`,
  recorded in `docs/prereg/dev-022-plan.sha256`.
- The plan was committed as `b16b10a` at 2026-12-14T12:00:58Z, before any code that computes features existed and
  before any test-period file was opened by this task. The hash of the committed blob equals the recorded hash.
  The runner (`research/derivatives_ranks/run.py`) refuses any other hash.
- The development run (diagnostics only) read only files dated before 2025-07-01.
- **The test period was run exactly once**: 2026-12-14T12:16:14Z → 12:39:43Z, with the code at commit `d0ff4c1`
  (committed 5 s earlier, clean tree). The runner wrote `data/dev022/TEST_RUN.lock` first and refuses to run
  again. The lock records start, finish and plan hash.
- The run saved its outputs incrementally: one cache file per coin as it was extracted, then one
  `data/dev022/test_partial_<signal>.json` per signal, then `docs/dev-022-test-results.json`.
- Prior exposure, declared in the plan: DEV-021's 24 h event results; a format check that printed the header and
  two BTCUSDT rows of the 2026-11-30 metrics file while the plan was written (no signal or return computed);
  CRADAR-SNAPSHOT-002 prices.
- No parameter was changed after the plan. There was one code fix before the test run: the console log crashed
  on a non-ASCII symbol name. The fix touched printing only.

## 2. Data (AC-04)

[`dev-022-data-manifest.json`](dev-022-data-manifest.json) describes the data. The DEV-021 files were read in place,
read-only, from `workspaces/dev-021-a1/data/dev021/dl`; this sandbox can read but not copy there. **Every file was
SHA-256 hashed on read and matched its DEV-021 ledger hash.** DEV-021 had verified those ledger hashes against
Binance `.CHECKSUM` files.

| Dataset | Files | Bytes | Periods |
|---|---|---|---|
| `um_klines_5m` (monthly) | 2,186 | 752,583,638 | 2023-11 → 2026-11 |
| `um_fundingRate` (monthly) | 2,139 | 2,252,372 | 2023-12 → 2026-11 |
| `um_metrics` (daily) | 63,345 | 721,128,650 | 2023-12-31 → 2026-11-30 |
| **Total read** | **67,670** | **1,475,964,660** | identical to the DEV-021 manifest |

- Per-file checksums for klines and funding are in [`dev-022-file-checksums.csv`](dev-022-file-checksums.csv)
  (4,325 rows, SHA-256 `1137671a…e9eabc`).
- The metrics list (63,345 rows) is gitignored at `data/dev022/metrics-file-checksums.csv` (SHA-256 `39108c54…c438`).
- **New downloads: none (0 bytes). No aggTrades.**

## 3. Method (as pre-registered)

- **Universe:** the 73 DEV-021 coins.
- **Eligibility:** a coin is eligible on a Monday if its first kline is at least 30 days old, its P and E prices are
  defined, and all four signals are defined. The same eligible set is used for every signal and for the universe
  benchmark.
- **Weekly book:**
  - Test: 73 Mondays, 2025-07-07 → 2026-11-23. 68 coins eligible on average (minimum 58), so k = ceil(N/5) ≈ 14
    coins. There were no cash weeks and no delisting exits.
- **Signals:** computed with data known by Monday 00:00 UTC only:
  - S1 = mean 8 h-normalised funding over the prior 7 days;
  - S2 = mean of the 5-minute `sum_taker_long_short_vol_ratio`;
  - S3 = 7-day OI change minus 7-day price change;
  - S4 = 7-day change of `sum_toptrader_long_short_ratio` (position ratio).
- **Trading:** entry at the first 5m close after Monday 00:00, held 7 days, equal weight.
- **Costs:** round-trip cost × ½ × actual turnover, including the first buy and the final liquidation.
- **Statistics:**
  - Spread = weekly net top-quintile return minus weekly net universe return.
  - CI from a circular block bootstrap: 4-week blocks, 2,000 replicates, seed 7. One-sided p from the same
    replicates. Holm across m = 4.
- **S4 direction:** neither the task nor the P03 doc states it. The plan fixed it a priori as "a rise is good" and
  tested only that variant. See *Limitations*.

## 4. Per-signal results, test period (AC-02)

Criteria: C1 = spread > 0 and CI lower bound > 0; C2 = Holm p < 0.05; C3 = spread > 0 in both halves (37 / 36 weeks);
C4 = Sharpe beats both the universe and BTC hold; C5 = drawdown no deeper than the universe's; C6 = forward holdout
spread > 0.

| | C1 | C2 | C3 | C4 | C5 | C6 | History | Final |
|---|---|---|---|---|---|---|---|---|
| S1 | ✗ | ✗ (0.313) | ✗ | ✓ | ✓ | PENDING | FAIL | **FAIL** |
| S2 | ✗ | ✗ (0.604) | ✗ | ✓ | ✓ | PENDING | FAIL | **FAIL** |
| S3 | ✗ | ✗ (0.210) | ✗ | ✓ | ✗ | PENDING | FAIL | **FAIL** |
| S4 | ✗ | ✗ (0.744) | ✗ | ✗ | ✗ | PENDING | FAIL | **FAIL** |

Holm: the sorted one-sided p values are S3 0.0525, S1 0.104, S2 0.302 and S4 0.744. Adjusted, they are S3 0.210,
S1 0.313, S2 0.604 and S4 0.744, so none is below 0.05.

### Portfolio vs universe, BTC hold and cash (0.5% round trip, 73 weeks, weekly NAV)

| | Cum. net | Sharpe | Max DD | Mean weekly turnover | Gross mean weekly spread |
|---|---|---|---|---|---|
| S1 top quintile | +71.4% | 0.87 | −39.6% | 0.86 | +0.85% |
| S2 top quintile | +41.9% | 0.69 | −35.9% | 0.53 | +0.42% |
| S3 top quintile | +97.7% | 0.93 | −59.2% | 1.65 | +1.49% |
| S4 top quintile | −30.0% | 0.05 | −72.8% | 1.75 | −0.05% |
| Equal-weight universe | +13.7% | 0.44 | −51.6% | 0.09 | n/a |
| BTC buy-and-hold | −45.4% | −0.82 | −51.9% | n/a | n/a |
| Cash | 0.0% | n/a | 0.0% | n/a | n/a |

Turnover is the sum of |Δweight| per rebalance; the maximum is 2.

### Cost sensitivity: mean weekly spread % (95% CI); halves are first / second

| | 0.2% | 0.5% (decision) | 1.0% |
|---|---|---|---|
| S1 | +0.77 [−0.26, +1.69]; +1.68 / −0.16 | +0.66 [−0.38, +1.58]; +1.57 / −0.28 | +0.46 [−0.57, +1.38]; +1.38 / −0.48 |
| S2 | +0.38 [−0.90, +1.62]; +1.15 / −0.43 | +0.31 [−0.96, +1.54]; +1.09 / −0.49 | +0.20 [−1.06, +1.43]; +0.98 / −0.61 |
| S3 | +1.33 [+0.09, +3.06]; −0.16 / +2.86 | +1.09 [−0.15, +2.82]; −0.39 / +2.61 | +0.69 [−0.54, +2.40]; −0.77 / +2.20 |
| S4 | −0.22 [−1.50, +1.48]; −0.75 / +0.33 | −0.47 [−1.75, +1.24]; −0.99 / +0.07 | −0.88 [−2.17, +0.82]; −1.40 / −0.36 |

At 0.2%, S3's CI excludes 0, with one-sided p = 0.0175, but that is not a decision input. Even there it would fail
C2 after Holm, C3 because its first half is negative, and C5 because of its drawdown.

### Reading the result

- **Weekly rebalancing fixed the cost problem DEV-021 had.** Costs now take only about 0.1–0.25%/week from the
  spread. The weekly spreads point the right way for S1–S3, and the S1–S3 books beat the universe, BTC and cash in
  cumulative terms. A 45% BTC decline happened over the same window.
- **The edge is not stable, though.** With 73 weekly observations, every CI includes 0. S1 and S2 earned their
  spread in the first half and lost in the second. S3 did the opposite and took a deeper drawdown than the
  universe.
- **The development period was weak too:**
  - S1 +0.08%/wk, S2 +0.11%/wk (both CIs include 0).
  - S3 −0.98%/wk and S4 −0.79%/wk (both CIs below 0).
  - So S3's test-period spread reverses its development sign.
  - Nothing supports a reliable edge.
- **Universe benchmark:** the equal-weight universe itself beat BTC (+13.7% vs −45.4%). Part of that is
  survivorship: the coins come from the late-2026 universe. The bias cancels in the spread but not in absolute
  returns.

## 5. Forward holdout (AC-03)

**PENDING.** The holdout weeks run from 2026-12-07 to 2027-02-22 and need data up to 2027-03-01. Today is
2026-12-14. `python -m research.derivatives_ranks.run holdout` reports PENDING until 2027-03-02.

The history verdict is FAIL for all four signals, so the holdout cannot change any final verdict. If someone still
wants it evaluated, it needs:

- Binance daily klines and metrics from 2026-12-01 to 2027-03-01 (≤ 200 MB, no aggTrades);
- the monthly fundingRate files 2026-12 to 2027-02. Binance publishes no daily fundingRate files, so this needs the
  owner to confirm an exception to "daily files only".

## 6. Development period (diagnostics, changed no parameter)

78 Mondays, 2024-01-01 → 2025-06-23. The run read 29,662 files, all dated before 2025-07-01.

| | Mean weekly spread @0.5% (CI) | Cum. net top | Universe | BTC hold | Sharpe top / univ / BTC |
|---|---|---|---|---|---|
| S1 | +0.08% [−0.58, +0.81] | +27.4% | +27.1% | +153.8% | 0.61 / 0.60 / 1.54 |
| S2 | +0.11% [−0.74, +0.91] | +54.9% | +27.1% | +153.8% | 0.75 / 0.60 / 1.54 |
| S3 | −0.98% [−1.84, −0.18] | −44.0% | +27.1% | +153.8% | −0.00 / 0.60 / 1.54 |
| S4 | −0.79% [−1.48, −0.16] | −32.1% | +27.1% | +153.8% | 0.12 / 0.60 / 1.54 |

## 7. Limitations

- **S4 direction and ratio.** These were set a priori ("rise = good", position ratio), because the source documents
  leave them unspecified. A contrarian S4 was not tested and must not be inferred from these numbers. Testing it
  now would be a post-hoc variant needing a new plan version and fresh data.
- **Sample size.** 73 weekly observations give wide CIs. A weekly spread of +0.5–1% is not distinguishable from 0
  here.
- **Data access.** Data were read in place from the DEV-021 attempt-1 worktree, not copied, because the sandbox
  allows reading but not copying there. Byte identity is guaranteed by the per-file SHA-256 check against the
  ledger.
- **Excluded effects.** Funding carry is excluded. Survivorship bias affects absolute returns, not the spread.

## 8. Reproduce

```powershell
python -m research.derivatives_ranks.run dev        # development diagnostics (reads files < 2025-07-01 only)
python -m research.derivatives_ranks.run test       # REFUSES: data/dev022/TEST_RUN.lock exists (run once)
python -m research.derivatives_ranks.run holdout    # PENDING until 2027-03-02
python -m research.derivatives_ranks.run manifest   # data manifest + checksums from the per-coin caches
python -m unittest tests.test_derivatives_ranks
```

Set `DEV022_SOURCE_DL` if the DEV-021 download folder is elsewhere.
