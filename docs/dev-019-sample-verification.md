# DEV-019 sample verification notes (11 December 2026)

Offline check of a small public sample, downloaded with
`scripts/public_history_download.py` into the gitignored `data/dev019/sample/`
and inspected with `scripts/derivatives_sample_check.py`. Nothing here is
committed data. All files are free, public and unauthenticated; no API keys,
accounts, REST market-data endpoints or websockets were used for the sample.

## Size and integrity

- **Total kept: 70,166,521 bytes (~70 MB)**, far below the approved 2 GB cap.
  Every run passed `--max-bytes 2000000000`, and the cap counts bytes already in
  the folder's `ledger.jsonl`, so the cap is cumulative across runs.
- **Binance (data.binance.vision): 403 of 403 files `VERIFIED`.** Each zip's
  SHA-256 matched the published `.CHECKSUM` file; 0 mismatches, 0 missing.
  364 `um_metrics`, 12 `um_fundingRate`, 16 `um_aggTrades`, 1 `um_trades`,
  8 `spot_aggTrades`, 2 `cm_liquidationSnapshot`.
- **Bybit (public.bybit.com): 3 files, `NO_CHECKSUM_PUBLISHED`.** The directory
  listing for `trading/STXUSDT/` contains only `.csv.gz` files (1,834 entries),
  no checksum files. Integrity relies on gzip CRC and HTTP length only.
- **OKX (static.okx.com): 1 file, `NO_CHECKSUM_PUBLISHED`.** No checksum
  location is known; the URL pattern was confirmed by a successful request, not
  from a documentation page.

| Dataset | Symbols | Period | Files |
| --- | --- | --- | ---: |
| Binance USD-M `metrics` (daily) | BTCUSDT, STXUSDT, VVVUSDT, 1000PEPEUSDT | 2026-09-01 to 2026-11-30 | 364 |
| Binance USD-M `fundingRate` (monthly) | same four | 2026-09 to 2026-11 | 12 |
| Binance USD-M `aggTrades` (daily) | STXUSDT, VVVUSDT (7 days); BTCUSDT (2 days) | from 2026-11-01 | 16 |
| Binance USD-M `trades` (daily) | STXUSDT | 2026-11-01 | 1 |
| Binance spot `aggTrades` (daily) | STXUSDT (7 days); BTCUSDT (1 day) | from 2026-11-01 | 8 |
| Binance COIN-M `liquidationSnapshot` | BTCUSD_PERP | 2024-10-13 to 2024-10-14 (last files) | 2 |
| Bybit `trading` (daily) | STXUSDT | 2026-11-01 to 2026-11-03 | 3 |
| OKX `trades` (daily) | STX-USDT-SWAP | 2026-11-01 | 1 |

## Results

### Open interest and positioning ratios — Binance USD-M `metrics`: PASS

- Header: `create_time, symbol, sum_open_interest, sum_open_interest_value,
  count_toptrader_long_short_ratio, sum_toptrader_long_short_ratio,
  count_long_short_ratio, sum_taker_long_short_vol_ratio`.
- **OI granularity is 5 minutes.** All 364 files have exactly 288 distinct stamps,
  `00:00:00` to `23:55:00` of the file date, and every consecutive gap is 300 s.
  No empty cells. There were no missing days for these four symbols from
  1 September to 30 November.
- `create_time` is text (`YYYY-MM-DD HH:MM:SS`) with no zone. UTC is assumed,
  because the file boundaries match UTC days. **Rows are not in time order**
  (the 2026-11-01 BTCUSDT file starts at 02:40 and ends at 22:40), so sort
  before use.
- The ratio column names don't match the REST field names. Treating
  `count_toptrader_long_short_ratio` as top-trader accounts,
  `sum_toptrader_long_short_ratio` as top-trader positions, `count_long_short_ratio`
  as global accounts and `sum_taker_long_short_vol_ratio` as taker buy/sell
  volume is an **inference from the names, not documented**. The README does
  not document `metrics`. Whether a value describes the 5 minutes ending or
  starting at `create_time` is also **undocumented**.

### Funding — Binance USD-M `fundingRate` (monthly): PASS

- Header: `calc_time, funding_interval_hours, last_funding_rate`. `calc_time` is in ms UTC,
  for example `1788220800005` = 2026-09-01T00:00:00.005Z (a few ms of jitter).
- BTCUSDT, STXUSDT and 1000PEPEUSDT have an 8-hour interval and 273 rows (91 days × 3).
  **VVVUSDT has a 4-hour interval and 546 rows.** The interval varies by symbol and
  must be read from the file, not assumed.
- The file is monthly only. The November file was last modified 2026-12-01T08:09Z.

### Taker direction — trade files: PASS

- **Binance USD-M aggTrades**: header `agg_trade_id, price, quantity, first_trade_id,
  last_trade_id, transact_time, is_buyer_maker`. ms timestamps. `is_buyer_maker` is
  only `true`/`false`; 0 rows had an unknown side. Taker side =
  sell if `is_buyer_maker` is true, else buy.
- **aggTrades vs raw trades**, STXUSDT 2026-11-01: the aggTrades and the raw
  `trades` file (header `id, price, qty, quote_qty, time, is_buyer_maker`) give
  **identical taker-buy (23,779,388) and taker-sell (23,442,977) quantity**.
- **ID gaps exist in both USD-M files.** The raw trades file has 28 non-consecutive
  IDs, and the aggTrades `first_trade_id` continuity has 27 gaps that day
  (6–133 a day over the week). Because both files agree, the gaps are in the
  venue's ID sequence. ID continuity can't prove completeness for USD-M. The
  spot BTCUSDT aggTrades file had 0 gaps.
- **Binance spot aggTrades**: no header row; 8 columns as in the README.
  **Timestamps are microseconds** (`1793491200447286`), as the README note for
  spot data from 2025 says. USD-M stays in milliseconds. Normalize before
  joining.
- **Bybit `trading`**: header `timestamp, symbol, side, size, price, tickDirection,
  trdMatchID, grossValue, homeNotional, foreignNotional, RPI`. `side` is only `Buy`/`Sell`;
  timestamps are float **seconds**. The files start at 00:00:01 UTC, so the
  boundaries are UTC days. `RPI` was 0 on all 79,059 rows checked. That `side`
  means the taker side follows the convention but is **not confirmed by a
  loaded Bybit page**.
- **OKX `trades`**: header `instrument_name, trade_id, side, price, size, created_time, source`.
  `side` is only `buy`/`sell`; timestamps are ms. **The daily file uses UTC+8
  day boundaries**: the "2026-11-01" file runs from 2026-10-31T16:00:00.503Z to
  2026-11-01T15:59:58Z. `source` took the values 0 (198,934) and 1 (192), and
  its meaning is undocumented here. `size` is in contracts, so a contract
  multiplier is needed for base quantity.

### Liquidations — Binance COIN-M `liquidationSnapshot`: DATASET LIMITED / FAILED for USD-M

- Header: `time, side, order_type, time_in_force, original_quantity, price, average_price,
  order_status, last_fill_quantity, accumulated_fill_quantity`.
- **Every row appears exactly twice.** The 2024-10-13 file has 96 rows (48
  distinct) and the 2024-10-14 file has 100 rows (50 distinct). Deduplicate
  before counting.
- The folder exists only under COIN-M (`data/futures/cm/daily/`). BTCUSD_PERP
  files run 2023-06-25 to 2024-10-14 (472 files) and stop there. **No USD-M
  `liquidationSnapshot` folder exists**, so there is no public file history of
  USD-M liquidations for the CryptoRadar universe.

## Reproduce

```powershell
python -m scripts.public_history_download --dataset um_metrics --symbols BTCUSDT --start 2026-11-01 --end 2026-11-03 --out-dir data/dev019/sample --max-bytes 2000000000 --plan
python -I scripts/derivatives_sample_check.py --sample data/dev019/sample
```

Archives "may be updated at a later date" (Binance README). For example,
BTCUSDT `metrics` files from 2020 were last modified 2026-03-18. Record each
file's SHA-256 (the ledger does) and re-verify it before any frozen analysis.
