# DEV-019: Public derivatives and trade-flow history inventory

**Decision, 11 December 2026:** For the **74 snapshot coins with a Binance USD-M
perpetual** (58 of the 100 coins in the last recorded scan, 57 of them
non-stablecoins), the following can be **tested on history now** from free
Binance public files: funding, 5-minute open interest, long/short ratios,
5-minute taker volume ratio and trade-by-trade taker direction. Each file
carries a published checksum. **Liquidations have no public file history** for
USD-M; they need forward collection, which is not authorized. Funding and OI for
the 8 coins that only have Bybit or OKX perpetuals are not in any public file
checked; they need a separately approved REST or OKX-download path, or forward
collection. 44 of 128 coin IDs (33 of the last 100) have no perpetual mapped by
canonical ID on any of the three venues. One of them, `aerodrome-finance`, is
ambiguous rather than absent.

This is an offline inventory. It is not an implementation, a trading
recommendation, or evidence of predictive value. It made no scanner, scoring,
alert, snapshot-workflow or production change. The sample is 70 MB of public,
unauthenticated files, within the approved 2 GB.

## Evidence and provenance

- **Universe.** The task names the 95-coin CRADAR-SNAPSHOT-002 universe. That
  list was **not available to this worker**: the 9 December snapshot's database
  is no longer on this PC (only its manifest is), and Drive search was not
  permitted. Coverage was therefore computed for the **superset of all 128
  CoinGecko `coin_id`s** observed in `market_observations` of the latest locally
  stored analysis database. That database is
  `C:\crypto-radar\data\social-audit-20261125\crypto-radar-analysis-2026-11-23T195418.608176Z.db`,
  opened read-only and immutable. It covers 2026-09-15T20:12:24Z to
  2026-11-23T19:53:51Z, and its name matches the manifest whose archive SHA-256 is
  `7bb8ca6c95ec1a70607f3c5c18119055980ed068b2f48bc383f0c3d400ad8105`; the
  database itself was not re-hashed. The CSV flags the 100 IDs in the last scan
  (`in_last_scan`) and stablecoins from `crypto_radar/filters.py`. Re-run
  `scripts/derivatives_coverage.py build` with the exact 95-ID list when it is
  available. Coins added after 23 November are not covered.
- **Crosswalk.** CoinGecko public tickers fetched 2026-12-11T12:07Z. Spot came
  from `/exchanges/{binance,bybit_spot,okex}/tickers?coin_ids=…`; perpetuals came
  from `/derivatives/exchanges/{binance_futures,bybit,okex_swap}`. Each ticker
  carries `coin_id`. This is **current listing state**, not a time-stamped
  listing history.
- **File listings.** The data.binance.vision S3 listing and the public.bybit.com
  directory listing were fetched 2026-12-11.
- **Sample and field checks.** See [sample verification notes](dev-019-sample-verification.md).
- **Documentation and terms.** Pages were checked 2026-12-11. The Binance README
  and Vision Dataset Terms were downloaded raw from GitHub and quoted verbatim.
  Bybit and OKX pages were read through a summarizing web fetcher; quotes from
  those are marked † and should be re-checked verbatim before being relied on.

## Dataset inventory

"Start" is the earliest file seen for BTCUSDT (or BTCUSD_PERP), unless stated
otherwise. Later listings start later: across the 74 mapped coins, the first
`metrics` file ranges from 2020-09-01 to 2026-07-02, with a median of
2023-07-24. "Lag" is the S3 `LastModified` time of the newest file observed on
2026-12-11.

### Binance — data.binance.vision ([binance-public-data](https://github.com/binance/binance-public-data))

| Dataset (path) | Fields (from file header or README) | Granularity | Start | Lag observed | Format |
| --- | --- | --- | --- | --- | --- |
| USD-M `metrics` (`futures/um/daily/metrics`) | create_time, symbol, sum_open_interest, sum_open_interest_value, count_toptrader_long_short_ratio, sum_toptrader_long_short_ratio, count_long_short_ratio, sum_taker_long_short_vol_ratio | 5 min (288 rows/day, verified) | 2020-09-01 (ETHUSDT 2021-12-01) | 2026-12-10 file at 2026-12-11T06:57Z | daily zip of CSV with header, + `.CHECKSUM` |
| USD-M `fundingRate` (`futures/um/monthly/fundingRate`) | calc_time, funding_interval_hours, last_funding_rate | per settlement (8 h; 4 h for some symbols, e.g. VVVUSDT) | 2020-01 | 2026-11 file at 2026-12-01T08:09Z | **monthly only** zip of CSV |
| USD-M `aggTrades` (daily and monthly) | agg_trade_id, price, quantity, first_trade_id, last_trade_id, transact_time, is_buyer_maker | per taker order and price level, ms | 2019-12-31 | 2026-12-10 file at 2026-12-11T08:53Z | zip of CSV with header |
| USD-M `trades` | id, price, qty, quote_qty, time, is_buyer_maker | per fill, ms | not listed | similar | zip of CSV |
| Spot `aggTrades` (daily and monthly) | README: Aggregate tradeId, Price, Quantity, First tradeId, Last tradeId, Timestamp, Was the buyer the maker, Was the trade the best price match | per taker order and price level, **µs from 2025** | 2017-08-17 | 2026-12-10 file at 2026-12-11T02:18Z | zip of CSV, **no header** |
| USD-M `bookDepth`, `bookTicker`, `klines`, `markPriceKlines`, `indexPriceKlines`, `premiumIndexKlines` | not needed for this task; klines include taker buy volume (README) | various | not checked | — | zip of CSV |
| COIN-M `liquidationSnapshot` (`futures/cm/daily/liquidationSnapshot`) | time, side, order_type, time_in_force, original_quantity, price, average_price, order_status, last_fill_quantity, accumulated_fill_quantity | per event; **every row duplicated** in the sample | 2023-06-25 | **last file 2024-10-14** | zip of CSV |
| USD-M liquidations | — | — | **no folder exists** | — | — |

Official statements, verbatim from [README.md](https://github.com/binance/binance-public-data/blob/master/README.md):

- "All symbols are supported, with new `daily` data becoming available the next day and new `monthly` data at the first monday of the month."
- "Each zip file has a `.CHECKSUM` file together in the same folder to verify data integrity."
- "**Note**: The timestamp for SPOT Data from January 1st 2025 onwards will be in microseconds."
- "Archived files may be updated at a later date as a result of recently discovered issues."

The README does not document `metrics`, `fundingRate` or `liquidationSnapshot`.
Their fields above come from the sampled file headers. The mapping from metrics
column names to the REST definitions (top-trader account and position ratios,
global account ratio, taker buy/sell ratio) is **inferred, not documented**.

For context only, nothing was downloaded through REST. The Binance REST statistics
endpoints (`openInterestHist`, `globalLongShortAccountRatio`, `basis`) state
"Only the data of the latest 1 month is available" / "…latest 30 days…"
([Open Interest Statistics](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Open-Interest-Statistics)).
So history older than 30 days exists only in the `metrics` files. Binance
announced on 2021-04-23 that the REST endpoint "will stop future maintenance"
for `GET /fapi/v1/allForceOrders`
([announcement](https://www.binance.com/en/support/announcement/bcc9e902421a46398771c5f15f550685)).
The replacement websocket `!forceOrder@arr` is described as a 1000 ms
snapshot†, which means it is not a complete liquidation record.

### Bybit — public.bybit.com

| Dataset | Fields (from file header) | Granularity | Start | Lag | Format |
| --- | --- | --- | --- | --- | --- |
| `trading/<SYMBOL>/` (derivatives trades) | timestamp, symbol, side, size, price, tickDirection, trdMatchID, grossValue, homeNotional, foreignNotional, RPI | per trade, float seconds, UTC days | BTCUSDT 2020-03-25 | 2026-12-10 file present on 2026-12-11 | daily `.csv.gz`, **no checksums** |
| `spot/<SYMBOL>` | not sampled | — | — | — | — |
| `premium_index/`, `spot_index/`, `kline_for_metatrader4/` | not needed; `premium_index/` has only 11 inverse symbols | — | — | — | — |

The public files include no funding, OI, long/short or liquidation data. Bybit's
V5 REST API documents open interest at 5min–1d intervals, back to each symbol's
launch time, and long/short `account-ratio` from "July 20, 2020"†
([open-interest](https://bybit-exchange.github.io/docs/v5/market/open-interest),
[long-short-ratio](https://bybit-exchange.github.io/docs/v5/market/long-short-ratio),
[funding history](https://bybit-exchange.github.io/docs/v5/market/history-fund-rate)).
REST is outside this task's files-only guardrail and was not used.

### OKX — [historical-data page](https://www.okx.com/historical-data)

The page states†: "Tick-level trading history from September 2021 onwards";
"Historical perpetual funding rates from March 2022 onwards"; "High-resolution L2
data from March 2023 onwards". It lists no OI, long/short or liquidation files and
gives no format or update schedule. The trades URL
`static.okx.com/cdn/okex/traderecords/trades/daily/YYYYMMDD/<INST>-trades-YYYY-MM-DD.zip`
was confirmed by download (header `instrument_name, trade_id, side, price, size,
created_time, source`). **Its daily files use UTC+8 day boundaries.** No checksum
was found. The funding-file URL pattern was not confirmed and was not sampled.

## Terms of use and geographic access (checked 2026-12-11)

| Source | Rights for personal research | Geographic restriction | Status |
| --- | --- | --- | --- |
| Binance Vision datasets | [Vision Dataset Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md), "Last Updated: August 26, 2026", verbatim: §3.1 "Datasets are provided to you under the Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International Public License"; §4.1 "Permitted non-commercial uses are limited to academic research, non-monetized open educational projects, algorithmic historical backtesting for purely personal non-production research, and non-commercial open-source data science evaluations."; §4.2 "You shall not use the Datasets for live proprietary trading execution, automated commercial order generation, or signal distribution to third parties for direct or indirect compensation."; §4.5 requires attribution and identical licence for redistributed derivative work; §7.2 forbids "continuous automated queries designed to circumvent rate restrictions". The README's licence line says "MIT", which conflicts; the dataset-specific terms are stricter and are treated as governing. | §1.2: the terms "are supplemental to, form part of and are subject to the Binance Terms of Use". That page (and its prohibited-countries list) rendered only a JS shell, so **restricted locations were not verified**. | Personal offline backtesting: **covered**. Use inside the production scanner, or alerts to others: **not covered by §4.1**; needs an explicit determination. |
| Bybit public files | No terms page found on public.bybit.com. The Bybit ToS / restricted-countries page timed out. | UNKNOWN | UNKNOWN |
| OKX historical data | [Terms of Service](https://www.okx.com/help/terms-of-service), "Last Updated: 29 October 2026"†, §2.2: "We may not make all of the Services available in all markets and jurisdictions."† The country list lives in a separate disclosure that was not loaded. | UNKNOWN | UNKNOWN |
| CoinGecko public API (crosswalk only) | API terms not reviewed | — | UNKNOWN |

**Access from this PC on 2026-12-11:** HTTP 200 from data.binance.vision, its S3
listing, public.bybit.com, static.okx.com and api.coingecko.com, with no
redirect or geo-block. That shows the hosts are reachable, not that use is
permitted. The owner's jurisdiction was not assessed by this worker.

## Universe coverage ([CSV](dev-019-universe-coverage.csv))

Mapping uses the canonical CoinGecko `coin_id` in each venue ticker, never the
ticker text. A ticker that matches but belongs to another or unattributed
`coin_id` is **AMBIGUOUS**, with an empty symbol. Contract-size multipliers
(1000PEPE, SHIB1000) are normalized for that check only.

| Venue | All 128 IDs: mapped / ambiguous / missing | Last scan (100) | Last scan, non-stable (86) |
| --- | --- | --- | --- |
| Binance USD-M perp | 74 / 3 / 51 | 58 / 2 / 40 | 57 / 2 / 27 |
| Bybit linear perp | 82 / 1 / 45 | 66 / 0 / 34 | 63 / 0 / 23 |
| OKX swap | 68 / 2 / 58 | 55 / 1 / 44 | 54 / 1 / 31 |
| Binance spot | 74 / 1 / 53 | 61 / 0 / 39 | 53 / 0 / 33 |
| Bybit spot | 78 / 1 / 49 | 66 / 0 / 34 | 59 / 0 / 27 |
| OKX spot | 75 / 1 / 52 | 63 / 0 / 37 | 55 / 0 / 31 |
| **Any perp venue mapped** | 84 | 67 | 64 |

All 74 Binance-USD-M-mapped coins have `metrics`, `fundingRate` and `aggTrades`
folders. None has a missing `metrics` day between 2026-09-15 and 2026-12-09.
Two use a venue symbol that differs from the snapshot ticker: `pepe` →
1000PEPEUSDT and `raydium` → RAYSOLUSDT.

**Ambiguous** (`*` = not in the last scan):

- `shiba-inu`: Binance 1000SHIBUSDT is attributed to a separate CoinGecko ID,
  `1000shib`. Bybit SHIB1000USDT and OKX SHIB-USDT-SWAP map cleanly.
- `pump-fun`: Binance PUMPUSDT perp is attributed to `pumpbtc-2`, while Binance
  spot PUMPUSDT, Bybit PUMPFUNUSDT and OKX PUMP-USDT-SWAP map to `pump-fun`.
  Manual confirmation is required.
- `aerodrome-finance`*: every venue attributes AERO to `aero`, and the snapshot
  holds both IDs (`aero` has 8 rows, the legacy ID 10,934). This looks like a
  CoinGecko ID migration; treat the two as one asset only after review.
- `quant-network`: maps cleanly on Binance and Bybit. OKX QUANT-USDT-SWAP is
  attributed to it, but a QNT ticker on OKX is unattributed.

**Perpetual only on Bybit or OKX (8):** crypto-com-chain, ethena-usde (stable),
flare-networks*, mantle, okb, pi-network, usd1-wlfi (stable), xdce-crowd-sale.

**Spot only (14):** bfusd, euro-coin, global-dollar, htx-dao, kucoin-shares,
leo-token, nexo, ondo-us-dollar-yield, paypal-usd, ripple-usd, tether, true-usd,
united-stables, usds.

**None of the three venues (29):** a7a5*, beldex, bitget-token, blackrock-usd-institutional-digital-liquidity-fund,
blockchain-capital*, blockchain-usd*, dai, eutbl*, falcon-finance, figure-heloc, gatechain-token, gho,
hashnote-usyc, invesco-qqq-trust-eqx-tokenized-etf*, janus-henderson-anemoy-aaa-clo-fund,
janus-henderson-anemoy-treasury-fund*, marscat-token*, midas-fasanara-global-euro*, open-usd, pearl-2,
quantixai*, rain, spiko-amundi-overnight-swap-fund-eur, superstate-short-duration-us-government-securities-fund-ustb,
usdd, usdgo, usual-usd, whitebit, ylds*. These are mostly exchange tokens,
tokenized funds and stablecoins.

## Input classification

| Input | Class | Evidence |
| --- | --- | --- |
| Funding rate | **AVAILABLE_HISTORY** for the 74 Binance-USD-M coins | Monthly `fundingRate` files: all 74 present through 2026-11; 12 sampled files verified; 8 h or 4 h intervals read per row. The current month appears only after month end, so data is complete to the last full month. |
| Funding rate, Bybit/OKX-only perps (8) | **UNAVAILABLE** as verified public files | Bybit files have none. OKX's page lists funding history† but the file was not located or sampled. Bybit REST history exists† but is outside the guardrail. |
| Open interest | **AVAILABLE_HISTORY** (5 min) for the 74 | `metrics.sum_open_interest[_value]`: 288 rows/day, 364/364 files complete, 0 missing days in the snapshot window. REST keeps only 30 days. |
| Open interest, Bybit/OKX-only perps | **UNAVAILABLE** as files (REST only†) → NEEDS_FORWARD_COLLECTION or a separately approved REST backfill | Not in public.bybit.com or the OKX page list. |
| Long/short ratios (top-trader account and position, global account) | **AVAILABLE_HISTORY** for the 74, with semantics UNVERIFIED | Present in `metrics` at 5 min. The column-to-definition mapping is inferred, and whether a value covers the 5 minutes ending or starting at `create_time` is undocumented. |
| Taker buy/sell volume ratio (aggregate) | **AVAILABLE_HISTORY** for the 74 | `metrics.sum_taker_long_short_vol_ratio` (5 min). It can also be computed exactly from aggTrades. |
| Trade-by-trade taker direction | **AVAILABLE_HISTORY** | Binance USD-M and spot aggTrades `is_buyer_maker`: 0 unknown sides, and STXUSDT aggTrades and raw trades give identical taker-buy and taker-sell totals. Bybit `side` and OKX `side` are only Buy/Sell. Covers the 74 Binance USD-M coins, 74 Binance spot coins, 82 Bybit perp coins and OKX swaps. |
| Large-trade buy/sell pressure | **AVAILABLE_HISTORY** (derived) | Derived from aggTrades. One aggTrade is one taker order at one price, so an order that sweeps several levels spans several rows. Parent-order size is therefore approximate; pre-register the threshold and grouping rule. |
| Liquidations, USD-M (all venues checked) | **NEEDS_FORWARD_COLLECTION**, which is not authorized | No USD-M `liquidationSnapshot` folder. The COIN-M folder ended 2024-10-14 and its rows are duplicated. REST `allForceOrders` maintenance stopped in 2021. Bybit and OKX list no liquidation files. Even forward, Binance's stream is a 1000 ms snapshot†. |
| Any derivatives input for the 44 coins with no canonical-ID perp on these venues | **UNAVAILABLE** (`aerodrome-finance` pending identity review) | See the coverage lists. Taker direction is still available for those listed on Binance spot. |

## Gate checklist

| Gate | State | Evidence and condition to pass |
| --- | --- | --- |
| Canonical identity and listing history | PARTIAL | 74 coin IDs map by CoinGecko `coin_id` to Binance USD-M. The 4 ambiguous coins above need manual review. The crosswalk shows current listings, not listing intervals; file date ranges (`*_first`/`*_last` in the CSV) give the observed history per symbol. The exact 95-ID universe was not obtained; re-run against it. |
| Research use and derived-data rights | PASS for personal offline backtesting (Binance), UNKNOWN for others | Binance Vision terms §4.1 cover "purely personal non-production research". Production scanner use, alerts or redistribution are not covered (§4.2, §4.5). Bybit, OKX and CoinGecko terms were not established. |
| Geographic access | UNKNOWN | Hosts were reachable from this PC on 2026-12-11. The Binance Terms of Use and Bybit restricted-location pages could not be loaded. The owner must confirm their jurisdiction against them. |
| Integrity | PASS (Binance), WEAK (Bybit/OKX) | 403/403 Binance files matched SHA-256 `.CHECKSUM`. Bybit and OKX publish no checksums. Archives may be revised, so pin hashes (the ledger does). |
| Continuity and alignment | PASS for the sample, with documented quirks | Metrics are complete at 5 minutes. Normalize these before joining: unsorted metrics rows, UTC+8 OKX days, µs spot versus ms futures versus float-second Bybit timestamps, ID gaps in USD-M trades (so no completeness proof from IDs), duplicated liquidation rows, and per-symbol funding intervals. A missing file or interval stays **unknown, never zero**. |
| As-of / lookahead | CONDITIONAL | Use a row only when its timestamp is strictly before the anchor. For metrics, conservatively treat a value as known at `create_time` + 5 min until its window semantics are confirmed. Funding is known at `calc_time`. Daily files appeared 2–9 h after the UTC day ended (observed 2026-12-11), so these are for historical tests only, not live features. |
| Size and access limits | PASS | The downloader requires `--max-bytes`, caps it at 2 GB, counts prior ledger bytes and refuses unknown sizes. Binance terms §7.1 and §7.2 (respect rate limits, no circumvention) apply. `metrics` + `fundingRate` for the 74 coins over the 86-day snapshot window is about 80 MB at ~12 KB/day/symbol. Full aggTrades for the whole universe would far exceed 2 GB (BTCUSDT alone is ~35 MB/day). |

## Reproduce

```powershell
# coverage (fetch caches public listings under data/dev019/; build is offline)
python -m scripts.derivatives_coverage fetch --universe data/dev019/universe_20261123.csv
python -m scripts.derivatives_coverage build --universe data/dev019/universe_20261123.csv
# capped downloads (refuses without --max-bytes; --plan downloads nothing)
python -m scripts.public_history_download --dataset um_metrics --symbols STXUSDT --start 2026-09-15 --end 2026-12-09 --out-dir data/dev019/sample --max-bytes 2000000000 --plan
python -I scripts/derivatives_sample_check.py --sample data/dev019/sample
python -m unittest tests.test_public_history_download tests.test_derivatives_coverage tests.test_derivatives_sample_check
```

The universe CSV input (`coin_id, symbol, name, observations, first_ts, last_ts,
in_last_scan, episodes`) was extracted read-only from the analysis database
named above. It is not committed, because it is derived from local snapshot
data; its coin columns are reproduced in the coverage CSV. Recheck terms and
listings at decision time. This report is evidence for review, not legal advice.
