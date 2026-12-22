# DEV-028 (N4): forward collector for Binance USD-M liquidations and taker-flow hourly aggregates

Status: **code, tests and install script delivered. Not installed, not running.** The owner installs it
(see "Install"). No scheduled task was created by the worker.

## 1. What is collected and why

No public history of USD-M liquidations exists (DEV-019 inventory), so liquidation signals can only be tested on
data collected from today on. Every week not collected is lost evidence. The same process also records hourly
taker-flow aggregates for every coin, which gives N2 (DEV-031, large taker orders on historical aggTrades) a live
out-of-sample period with exactly the same definitions. Research summary §4.1 and §5 N4.

This is data collection only. It uses read-only public market-data streams, with no API key, no orders and no
account. It does not touch the scanner, its scoring, alerts, snapshots or the weekly report. This document makes
no claim that any signal is profitable.

Universe: the 73 USDT perpetuals of the DEV-021 plan universe, frozen in `research/dev028/universe.json`
(regenerate with `python -m research.dev028.freeze_universe`; source CSV SHA-256 recorded in the file).
New Binance listings are **not** added automatically. A delisted symbol stays in the list and gets zero-activity rows.

## 2. Binance stream facts and limits (checked 2026-12-19)

Sources: Binance developer docs, USDⓈ-M Futures "WebSocket Market Streams" (Connect page, All-Market Liquidation
Order Streams page, Aggregate Trade Streams section, Important WebSocket Change Notice).

| Item | Documented value | How the collector handles it |
|---|---|---|
| Endpoint | `wss://fstream.binance.com/market/stream?streams=…` (routed `/market` path; legacy unrouted paths were announced to end on 2026-04-23) | Uses `/market/stream` |
| Connection lifetime | "A single connection is only valid for 24 hours" | Reconnects proactively after 23 h (reason `scheduled_reconnect` in `gaps.csv`) |
| Streams per connection | max 1024 | 74 streams (73 × `@aggTrade` + `!forceOrder@arr`) on one connection |
| Incoming messages | 10 per second per connection | The client sends only pong frames |
| Ping/pong | Server pings every 3 min; no pong within 10 min → disconnect | Every ping is answered; no frame for 90 s → reconnect (`idle_timeout`) |
| `!forceOrder@arr` | All symbols, 1000 ms; "only the **largest** one liquidation order within 1000ms will be pushed as the snapshot" per symbol | Counts and notional are therefore a **lower bound**: at most one liquidation per symbol per second is seen |
| `<symbol>@aggTrade` | 100 ms; "Only market trades"; insurance-fund and ADL trades are not aggregated; `q` includes RPI fills, `nq` excludes them | Notional = `p × q` (all market trades); taker side from `m` (buyer is maker ⇒ taker sold) |

Note: one aggregate trade is all fills of one taker order at one price. A large order that sweeps several price
levels appears as several aggregate trades, so bucket counts describe aggregate-trade sizes, not order sizes.

## 3. Output (outside the repo)

Default folder `C:/crypto-radar-data/dev028` (`--out` or env `DEV028_OUT`). All files are append-only CSV, flushed
and fsynced per hour. A closed hour is never rewritten: on start-up the collector reads the last hour already in
`hours_*.csv` and refuses to write that hour or any earlier one. A lock file stops two collectors writing to the
same folder.

- `flow_YYYY-MM-DD.csv`: one row per **UTC hour × symbol** (73 rows per hour, also when a coin had no trades).
- `hours_YYYY-MM-DD.csv`: one row per UTC hour, with connection-level counters.
- `gaps.csv`: one row per outage (`start_utc, end_utc, seconds, reason`). Reasons: `start`, `process_down` (from
  the end of the last written hour to the restart), `error: …`, `idle_timeout`, `scheduled_reconnect`,
  `disk_guard`.
- `logs/collector.log`: rotating text log (5 × 1 MB).

An hour is closed 15 s after it ends. Trades are assigned to the hour of the exchange trade time `T`; a message
for an already-closed hour is counted in `late_messages` and otherwise dropped.

### `flow_*.csv` columns

| Column | Meaning |
|---|---|
| `hour_utc` | Hour start, ISO UTC |
| `symbol` | USD-M symbol |
| `seconds_connected` | Seconds of that hour with an open stream connection (same for all symbols) |
| `msgs_agg`, `msgs_liq` | aggTrade / forceOrder messages for the symbol |
| `agg_id_gap` | Aggregate-trade IDs skipped between consecutive messages (IDs are contiguous per symbol when nothing is lost; a 45 s, 3-coin check on 2026-12-19 found 0 gaps). Measures lost trades, e.g. across a reconnect |
| `liq_long_count`, `liq_long_notional` | Liquidation orders with side SELL (longs force-closed); notional = `ap × z` if filled, else `p × q` |
| `liq_short_count`, `liq_short_notional` | Liquidation orders with side BUY (shorts force-closed) |
| `buy_count`, `buy_notional`, `sell_count`, `sell_notional` | Taker buy / sell aggregate trades of all sizes and their USDT notional |
| `{buy,sell}_n_<bucket>`, `{buy,sell}_v_<bucket>` | Count and notional per taker side and notional bucket |

Buckets: `lt1000` (< 1,000 USDT), then 4 per decade from 1,000 USDT: `ge1000` = [1,000, 1,778),
`ge1778`, `ge3162`, `ge5623`, `ge10000`, … up to `ge1000000000` (≥ 1e9, open-ended). That is 26 buckets per side.
Any later "large trade" threshold can be applied at bucket resolution (a factor of 1.78), including a per-coin
top-0.1% rule: find the bucket where the cumulative count from the top reaches 0.1% of the coin's trades.

### `hours_*.csv` columns

`hour_utc, seconds_connected, messages_total, messages_unparsed, late_messages, connects, disconnects,
disk_guard_active, disk_free_gb`

### Disk guard

Free space on the output drive is checked every 60 s and before every write. Below **5 GB** the collector logs an
ERROR (`DISK GUARD`), stops writing, closes the stream and does not reconnect. It resumes only above 5.5 GB. The
hours in between are missing from the output and show up in the health check.

## 4. Live 10-minute run (2026-12-19, temporary folder `data/dev028-live`, gitignored)

Command: `python scripts/dev028_flow_collector.py --out data/dev028-live --duration-s 600`, 21:03:07–21:13:07 UTC.
With `--duration-s`, the open partial hour is flushed at the end so the run leaves rows to inspect. Normal
operation writes only complete hours.

| Measure | Value |
|---|---|
| Rows written | 73 (one partial hour, 21:00 UTC, every universe coin) |
| Seconds connected | 597.1 of ~600 |
| Messages | 64,303 (≈ 107 per second), 0 unparsed, 0 late |
| aggTrade / forceOrder messages for universe coins | 64,164 / 70 (liquidation notional ≈ 302k USDT) |
| Coins with at least one trade | 73 of 73 |
| Aggregate trades ≥ 100,000 USDT | 94 |
| Reconnects | 1. The server closed the TCP connection at 21:11:55 without a close frame; reconnected in 2.1 s, logged in `gaps.csv` as `error: connection closed by peer` |
| `agg_id_gap` | 81,814 skipped aggregate-trade IDs, from the disconnect episode |
| `flow` file size | 27,917 bytes (≈ 382 bytes per row) |

The aggregate-ID gap is far larger than 2 seconds of trading. It suggests the stream was already stalling or
dropping messages before the server closed the connection. A parallel CPU-heavy test run on the same PC overlapped
that window, but the cause was not established. To check, a second clean run was made (`--duration-s 180`,
21:19:55–21:22:54 UTC): 179.2 s connected, 23,558 messages, no reconnect, **`agg_id_gap` = 0** for all 73 coins,
73 rows, 26,658 bytes. A separate 45 s check on BTC/ETH/ZEC also found no ID gaps. `agg_id_gap` is therefore a
working loss detector: losses appear in the data and are not silent. The health check's coverage measure uses
connected seconds, so the owner should also watch `agg_id_gap` in the first weeks.

## 5. Install, check health, disable

The worker did **not** run any of these commands.

```powershell
# from C:\crypto-radar after this branch is merged and pulled
.\scripts\install_dev028_collector.ps1            # no admin: runs as you, starts at logon (+1 min)
.\scripts\install_dev028_collector.ps1 -AtBoot    # admin: LOCAL SERVICE, starts at boot (+2 min) and at logon
.\scripts\install_dev028_collector.ps1 -Disable   # stop and disable, task kept
.\scripts\install_dev028_collector.ps1 -Enable    # re-enable and start
.\scripts\install_dev028_collector.ps1 -Uninstall # stop and remove the task; data is kept
```

Task name: `Crypto Radar - Flow Collector`. Action: `C:\crypto-radar\.venv\Scripts\pythonw.exe -B
scripts\dev028_flow_collector.py --out C:\crypto-radar-data\dev028`. Settings: one instance only, restart every
minute on failure (up to 999 times), no run-time limit, runs on battery. It is also started every 5 minutes, which
does nothing while it runs. Without admin rights Windows allows no boot trigger, and the task runs only in your own session, so collection pauses while you are logged off. `-AtBoot` needs an
administrator PowerShell. It grants LOCAL SERVICE read access to the code and Python runtime and write access to
the output folder only, the same pattern as `install_startup_tasks.ps1`. The installer refuses to install if the
output drive has less than 5 GB free.

Health (read-only; run by hand or from a weekly job):

```powershell
C:\crypto-radar\.venv\Scripts\python.exe -B scripts\dev028_health.py --out C:\crypto-radar-data\dev028
```

The health check prints, for the last 7 days (or since the first collected hour, if later), per-coin hourly coverage,
the missing hours, disk used and growth per week. An hour counts as covered for a coin when its row exists and
`seconds_connected ≥ 3240` (90% of the hour). Exit code 0 = OK; 1 = some coin below 95% coverage or growth above
50 MB/week; 2 = no data. `--json` gives machine-readable output.

## 6. Projected disk use

- Rows per week: 73 coins × 168 hours = 12,264 `flow` rows, plus 168 `hours` rows.
- Measured row size: 365–382 bytes for partial hours. A full hour has more non-zero buckets, so the projection
  assumes 450 bytes.
- **Projection: ≈ 5.5 MB per week** (12,264 × 450 B), about 290 MB per year. The `hours` and `gaps` files add
  < 0.1 MB per week. Logs rotate and are capped at about 6 MB in total, so they do not add weekly growth.
- Worst case: every one of the 104 bucket cells non-zero with long numbers (≈ 1 KB per row) gives ≈ 12 MB per
  week, still well under the 50 MB/week limit.
- Against C: (about 41 GB free on 2026-12-16), 8 weeks use about 45 MB.

### Incident 2026-12-21

The collector ended at 11:34 UTC with exit code 0xC000013A (console closed or Ctrl+C) and stayed down for about 24 h,
because Windows doesn't restart a task that ends that way and the only trigger was logon. The install script now
uses `pythonw.exe` (no console window) and a trigger that starts the task again every 5 minutes if it isn't running.
Re-run the install script to apply it. The lost hours count as missing in the criterion below.

## 7. Pre-registered operational success criterion (fixed 2026-12-19, before install)

Over the **8 weeks after install**, with `scripts/dev028_health.py` as the measuring tool:

1. **Coverage:** every coin in `research/dev028/universe.json` has **≥ 95% hourly coverage** (covered hour =
   row present with `seconds_connected ≥ 3240`), measured over the 8 weeks as a whole; and
2. **Disk:** growth of the output folder is **< 50 MB per week**.

If both hold, the collection is judged operationally reliable and its data can be used by later pre-registered
tests (liquidation signals; the N2/DEV-031 live out-of-sample period). If either fails, the cause (for example PC
downtime or network) is reported before any test uses the period. This criterion is about data collection only. It
says nothing about any trading signal.

## 8. Tests

`python -m unittest tests.test_dev028_flow_collector` (no network; 18 tests). They cover bucket edges and
assignment; hourly aggregation of real recorded messages (`tests/fixtures/dev028_sample_messages.jsonl`,
40 aggTrade + 3 forceOrder messages captured 2026-12-19); liquidation side and notional; exchange-hour assignment
and late messages; aggregate-ID gap counting; connected seconds split across hours; gap logging across a failed
reconnect; the 23 h proactive reconnect; the append-only restart (`process_down` gap, closed hour not rewritten);
the disk guard threshold and hysteresis; no writing and no connecting below 5 GB; and health coverage, missing
hours, growth limit and exit codes.

## 9. Limitations

- Liquidations are a lower bound (one per symbol per second, the largest).
- Bucket counts are aggregate trades, not parent orders. Thresholds can only be applied at bucket resolution.
- Collection depends on PC uptime and network. Hours the PC is off or asleep are missing, not estimated.
- The stdlib websocket client supports only what this stream needs (no compression, no proxies).
