# DEV-020: Pre-registered test plan for derivatives and trade-flow signals

**Plan ID `PR-DEV020-v1`. Governing file: [`docs/prereg/dev-020-plan.json`](prereg/dev-020-plan.json).**
**SHA-256: `0b952856032646bc0ca6313bbcf2e7bc53e6c28655bf9f9fe15e7a26d8cbf6bb`** (also in [`docs/prereg/dev-020-plan.sha256`](prereg/dev-020-plan.sha256)).
`docs/prereg/.gitattributes` marks the files there as binary (`-text`), so checkout never changes the bytes. The bench gate
(`research/validation_bench`, DEV-013) refuses test-period results unless it gets this file and this hash.

Status: frozen on 11 December 2026, **pending owner approval**. DEV-021 (the test run) must not start before the
owner approves. Any later change needs a version 2 file with the reason added to `change_log`. Version 1 then
stays in the repository unchanged. If the JSON and this page disagree, the JSON wins.

Offline research only. Nothing here changes the scanner, scoring, alerts, trading, deployment or the snapshot
workflow. No test-period data was downloaded or opened, and no statistic was computed on it (see
[Evidence that test data was not accessed](#evidence-that-test-data-was-not-accessed)).

## 1. Hypotheses (5)

All five are long-only. Each fires at a whole UTC hour `t` for coin `s`. Section 2 defines the features.

| ID | Mechanism | Condition at `t` | Expected edge |
|---|---|---|---|
| **H1** `H1_funding_neg_extreme` | Deeply negative funding means shorts are crowded and paying to stay in. Short covering leads to an upward reversal. | `F8 ≤ −0.0005` (−0.05% per 8 h) | + |
| **H2** `H2_oi_price_up` | When open interest and price rise together, new longs are entering with conviction, so the trend continues for the next day. | `dOI24 ≥ +10%` and `dPm24 ≥ +3%` | + |
| **H3** `H3_large_taker_buy` | Net aggressive buying by large takers reflects informed or persistent demand that the price does not yet show. | `N ≥ 20` large trades and `LTP24 ≥ +0.20` | + |
| **H4** `H4_top3_72h_gainer` | Short-term overextension reverses. CRADAR-SNAPSHOT-002 found that 72 h winners underperform the next day. **This is an avoid/exit filter only.** A pass never licenses buying or shorting these coins. | coin's 72 h return ranks in the top 3 of eligible coins | − |
| **H5** `H5_flow_and_position` | Large-taker buying carries more information when positioning supports it: either crowded shorts (H1) or new longs building with price (H2). | H3 **and** (H1 **or** H2), at the same `t` | + |

**Event rule.** Each hypothesis is processed separately, hour by hour. A coin can fire at most once per 24 h per
hypothesis: an event at `(s, t)` needs no earlier event for `s` in `(t − 24 h, t)`. The event is a bench
`SignalEvent(signal, coin_id, ts=t, direction=+1, size=1)`.

## 2. Features (exact, as-of)

Data: Binance USD-M perpetual public files from data.binance.vision. A file counts only if its SHA-256 matches the
published `.CHECKSUM`; otherwise it is treated as missing. A missing file, row or cell makes the feature
**undefined, never zero**. An undefined feature makes the condition false.

| Feature | Definition | Known at |
|---|---|---|
| `P(s,t)` | close of the 5m kline with `open_time = t − 5 min` | that kline closes at `t − 1 ms` |
| `F8(s,t)` | `last_funding_rate × 8 / funding_interval_hours` from the fundingRate row with the largest `calc_time < t`. Undefined if none, or if `t − calc_time > interval + 1 h`. Intervals are read per row (8 h or 4 h). | `calc_time` (strictly before `t`) |
| `OI(s,t)`, `Pm(s,t)` | from the metrics row with `create_time = t − 5 min`: `OI = sum_open_interest` (base units), `Pm = sum_open_interest_value / sum_open_interest`. Rows are sorted and de-duplicated first. Undefined if the row is missing or either value is ≤ 0. | conservatively `create_time + 5 min` = `t` (DEV-019 gate) |
| `dOI24`, `dPm24` | `OI(s,t)/OI(s,t−24h) − 1`, `Pm(s,t)/Pm(s,t−24h) − 1` | `t` |
| **Large-trade threshold** `T(s,d)` | for UTC day `d`: `max(10,000 USDT, Q99)`, where `Q99` is the 99th percentile (numpy "linear") of aggTrade notional `price × quantity` over all aggTrades of `s` in UTC days `d−7 … d−1`. Undefined unless all 7 daily files are present. Each aggTrade row counts as one trade; rows are not regrouped into parent orders. | end of day `d−1` |
| `LTP24(s,t)`, `N` | over aggTrades with `transact_time ∈ [t − 24 h, t)`: a trade is large if its notional ≥ `T(s, day of trade)`. It is a taker buy if `is_buyer_maker = false`, a sell if `true`. `B` and `S` are the large-trade notional by side and `N` is the count. `LTP24 = (B − S)/(B + S)`, or 0 if `N = 0`. Undefined if a needed `T` or a daily file is missing. | `t` |
| `R72(s,t)`, rank | `P(s,t)/P(s,t−72h) − 1`. Rank is descending among coins eligible at `t` with a defined `R72`; ties go to `coin_id` ascending. | `t` |

## 3. Universe and periods

**Universe.** 73 coins: the rows of `docs/dev-019-universe-coverage.csv` (as on main `5407587`) with
`binance_um_status = MAPPED` and `stablecoin ≠ 1`. That is the 74 DEV-019 Binance-perp coins minus `usd-coin`.
The asset key is `coin_id` and the venue symbol is `binance_um_symbol`. A coin is **eligible** at `t` once its
first 5m kline is at least 30 days old and `P(s,t)` is defined. Survivorship bias: these are coins still in the
late-2026 scanner universe. The same-hour control draws from the same universe, so the edge comparison shares
the bias. Absolute net returns do not cancel it.

| Period | Signal times (UTC) | Notes |
|---|---|---|
| Development | 2024-01-01 → 2025-07-01 (H3/H5: from 2025-01-01) | bench `train`; every trade must finish by 2025-07-01 |
| Embargo | 2025-07-01 → 2025-07-08 (168 h) | no signals; covers the 24 h horizon and the 72 h / 7-day lookbacks |
| **Test** | **2025-07-08 → 2026-12-01** | bench `test`, cutoff 2026-12-01T00:00Z |
| Test halves | 2025-07-08 → 2026-03-20 (255 d) and 2026-03-20 → 2026-12-01 (256 d) | split by signal time |
| H4 test window | 2025-07-08 → 2026-09-15; halves at 2026-02-10 | excludes the CRADAR-SNAPSHOT-002 window where H4 was found |

Bench split file: `{"train_end": "2025-07-01T00:00:00Z", "embargo_hours": 168}`.

The test period ends on 1 December 2026, not at the snapshot cutoff (2026-12-09T16:24:31Z), because data is
not yet available: Binance publishes `fundingRate` monthly, and the December 2026 file is not out yet.

**Regime precondition.** The test run checks this; it was not checked before freezing. Among calendar months
August 2025 to November 2026 (H4: to August 2026), at least one BTCUSDT monthly close-to-close return must be
≥ +5% and at least one ≤ −5%. Otherwise every verdict is `INCONCLUSIVE_REGIME`. Public knowledge of a BTC
peak in October 2025 followed by a decline is why this split is expected to cover both an up and a down market.
No data was examined to check it.

## 4. Trading rules and bench outputs

The DEV-013 bench at main `5407587` is used with `STUDY_RULES` unchanged:

- **Entry**: the first price strictly after `t`, within 15 min. Normally this is the 5m kline that closes at
  `t + 5 min`.
- **Exit**: +5% take-profit or −5% stop-loss on the sampled 5-minute closes, otherwise close at 24 h.
- **Costs**: 0.5% round trip as the base case, deducted once per trade. The bench also reports 0.2% and 1.0% as
  sensitivities; they are not decision inputs.
- **Price series**: for every coin, the points `(open_time + 300 s, close)` of each 5m kline, starting 30 days
  after its first kline.
- **Funding carry**: not included. These are last-price returns, equivalent to a spot long.
- **Same-hour random control**: every eligible coin is entered at every whole hour under the same rules. Edge is
  the trade's net minus the mean control trade of that hour.
- **BTC buy-and-hold**: asset `bitcoin` (BTCUSDT). The bench runs it over its own hold window, which spans the
  first to the last trade day.

The bench call is `run_bench(events, prices, cutoff=2026-12-01T00:00:00Z, split=FrozenSplit(2025-07-01, 168 h),
period='test', prereg_path=docs/prereg/dev-020-plan.json, prereg_sha256=<above>, benchmark_asset='bitcoin',
reps=2000, seed=7)`. H4 events are filtered to the H4 window first. Each test half is a separate call, with its
events filtered by signal time.

These bench outputs decide the verdict:
- `trades` and `distinct_days`
- `net_per_trade_pct` at 0.5%
- `edge_vs_random_pct` and `edge_vs_random_ci95`
- `portfolio` Sharpe and max drawdown for the strategy and for BTC buy-and-hold at 0.5%

## 5. Pass / fail criteria (test period, 0.5% cost)

H1, H2, H3 and H5 each **PASS** only if all six criteria hold:

| # | Criterion |
|---|---|
| C1 | mean net per trade (TP/SL rule) > 0 |
| C2 | mean edge vs same-hour random coin > 0 **and** 95% day-bootstrap CI lower bound > 0 |
| C3 | ≥ 300 trades **and** ≥ 60 distinct UTC entry days, after bench drops |
| C4 | significant under Holm (below) |
| C5 | mean edge vs random > 0 in **each** test half |
| C6 | strategy portfolio Sharpe > BTC buy-and-hold Sharpe **and** strategy max drawdown no deeper than BTC buy-and-hold's |

**H4 uses different criteria because it is a filter, not a buy signal.** Its long evaluation trades on top-3
gainers PASS only if all of these hold:
- the mean edge vs random is < 0 and its 95% CI **upper** bound is < 0
- C3 holds in the H4 window
- Holm is significant on the one-sided p for an edge below 0
- the edge is < 0 in each H4 half

C1 and C6 are reported but do not apply. A PASS licenses H4 only as an exclusion filter for other long rules.

**Multiple testing.** The family is fixed at m = 5, H1–H5. A `NOT_TESTED` hypothesis enters with p = 1. Each
p-value is the one-sided day-bootstrap value from the bench's 2,000 replicates (seed 7):
`p = (1 + #{replicate mean edge ≤ 0}) / 2001`. For H4 the count is of replicates with mean edge ≥ 0. Holm
step-down runs at family-wise α = 0.025 one-sided, which matches a 95% two-sided CI. Sort the p-values
ascending and reject `p_(k)` while `p_(k) ≤ 0.025 / (6 − k)`.

**Verdicts.** The only possible verdicts are:
- `PASS`
- `FAIL`
- `NOT_TESTED` (required data not approved or not obtainable)
- `INCONCLUSIVE_REGIME`

Nothing is re-run with changed parameters under this version.

## 6. Data volume and the H3 decision the owner needs to make

H1, H2 and H4 need these files for the 73 coins:
- 5m klines
- `fundingRate`, which is tiny
- `metrics`, at about 12 KB per symbol-day, roughly 0.6 GB over 2024-01 to 2026-11

These fit within the 2 GB research ceiling. DEV-021 measures the exact size with the downloader's `--plan`
after approval.

H3 and H5 need **aggTrades**. The development sample measured about 1.9 MB per day for mid caps. DEV-019 saw
about 35 MB per day for BTCUSDT. The H3 windows cover about 50,000 symbol-days, which comes to roughly
**100–250 GB**. That is far above the 2 GB approved for DEV-019. **The owner must decide before DEV-021**
whether to approve that download. Downloading, aggregating and then deleting each file is acceptable and keeps
disk use small. Without approval, H3 and H5 are `NOT_TESTED`, and Holm still uses m = 5.

DEV-021 also needs a 5m-klines dataset in `scripts/public_history_download.py`. The path is in the JSON.

## 7. Development-period feature checks

These checks use development data only. They compute no returns, no prices after a decision time, and no
outcomes. They show only that each feature can be computed as-of, how often each rule fires, and whether the
data are complete. The code is `research/derivatives_prereg/dev_checks.py`, and the tests
`tests/test_derivatives_prereg.py` check that its parameters equal the JSON. The full output is in
`data/dev020/dev_checks_log.json` (gitignored); its hash is in the manifest below.

The sample was small:
- **Funding**: monthly files, 2024-07 to 2025-06, for 72 symbols. The non-ASCII symbol was skipped because the
  downloader cannot request it.
- **Metrics**: 2025-06-27 to 2025-06-30.
- **aggTrades**: STXUSDT, AAVEUSDT and ARBUSDT, 2025-06-23 to 2025-06-30.

| Check | Result |
|---|---|
| Funding coverage | 59 of 73 coins have dev-period funding; the others listed later. 648 files verified; 216 coin-months do not exist (coin not yet listed). Settlements: 40,489 on 8 h, 35,825 on 4 h, so per-row interval scaling is needed. |
| F8 distribution (76,314 settlements) | median +0.0100%; 5th percentile −0.0354%; 1st percentile −0.112%. 3.4% of settlements are ≤ −0.05%. |
| H1 firing rate, 2024-08-01 to 2025-07-01 (with cooldown) | 874 events on 297 distinct days across 39 coins. The 300-trade / 60-day floor is reachable. |
| Metrics completeness | 232 of 232 symbol-days have exactly 288 rows; 56 symbol-days do not exist (coin not yet listed). |
| H2 firing rate, 2025-06-28 to 2025-07-01 (3 days, 58 coins) | 111 of 4,176 coin-hours meet the condition, giving 10 events after cooldown, about 3 a day. That is about 1,500 over the test period at a similar rate, though the rate depends on the regime. |
| H3 large-trade threshold `T` for 2025-06-30 | AAVE 12,485 USDT (2,604 large trades, 21.6% of notional); ARB 19,930 USDT (3,158, 24.9%); STX at the 10,000 floor (49 large trades, 5.9%). `N ≥ 20` holds in all three. |
| LTP24 at 2025-07-01T00:00Z (window = 30 June) | AAVE −0.109, ARB −0.014, STX −0.694; none flagged. The decision hour before it is correctly undefined, because day 06-29 lacks 7 lookback days. |
| Thresholds changed after the checks? | **No.** All parameters are as written before any data was opened. |

## Evidence that test data was not accessed

- **Download manifest**: [`docs/dev-020-dev-data-manifest.json`](dev-020-dev-data-manifest.json), built from
  the downloader ledger. 1,176 file requests were made, and the latest period requested was **2025-06-30**:
  - fundingRate 2024-07 to 2025-06
  - metrics 2025-06-27 to 2025-06-30
  - aggTrades 2025-06-23 to 2025-06-30

  All are Binance `.CHECKSUM` VERIFIED or MISSING. The ledger SHA-256 is recorded there.
- **Size checks**: one size-check run (HTTP HEAD only) for metrics 2025-06-17 to 06-30 was stopped before it
  downloaded anything. It was replaced by the 4-day request above. Those dates are also development dates.
- **Read guard**: `dev_checks.Guard` stops the run if any row is at or after 2025-07-01T00:00Z. The access log
  shows 904 files and 3,355,639 rows read, from 2024-07-01T00:00Z to **2025-06-30T23:59:59.97Z**, with
  `all_rows_before_dev_end = true`.
- **Fetch script**: `research/derivatives_prereg/fetch_dev_sample.py` refuses any job that ends after
  2025-06-30, and a test asserts this.
- **Snapshot extract**: the CRADAR-SNAPSHOT-002 extract (`C:/cradar-snap002`) lies inside the test window. No
  DEV-020 code reads it. **Disclosure:** one early test run had `CRADAR_SNAP002_WORKDIR` set by the worker
  environment, so the existing regression test `test_reproduces_snapshot002_results_exactly` ran once.
  - That test re-derives the **already-committed** `research/cradar_snapshot_002/results.json` (scanner
    signals, 2026-09 to 2026-12) and checks equality. It passed.
  - It reads no derivatives or trade-flow data and printed no new statistic. No plan parameter was set or
    changed after it.
  - The final test run removed the variable (301 tests OK, 2 gated snapshot tests skipped).

Reproduce (requires network for the fetch only):

```powershell
python -m research.derivatives_prereg.fetch_dev_sample              # or: ... um_fundingRate | um_metrics | um_aggTrades
python -m research.derivatives_prereg.dev_checks --dl data/dev020/dl --log data/dev020/dev_checks_log.json
python -m research.derivatives_prereg.manifest data/dev020/dl/ledger.jsonl data/dev020/dev_checks_log.json docs/dev-020-dev-data-manifest.json
python -m unittest tests.test_derivatives_prereg
```

## Known prior exposure (disclosed, not removable)

- **CRADAR-SNAPSHOT-002** (2026-09-15 to 2026-12-09, inside the test window). Scanner prices, the 72 h reversal
  result and a mostly falling market were seen. The snapshot held no derivatives or trade-flow data. H4's test
  window excludes this period.
- **DEV-019** sampled metrics and funding (2026-09 to 2026-11) and aggTrades (2026-11) for BTC, STX, VVV and
  1000PEPE. These were field and format checks only; no relation to returns was computed.
- **PR #20** saw holdout aggregates of scanner signals, not of derivatives features.
- **General knowledge** of BTC price history up to mid-2026.

The thresholds in section 1 were written before any development data was opened. They were not tuned on returns.
