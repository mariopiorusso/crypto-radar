# DEV-043: map of free information sources (whale wallets in other coins, exchange flows, dated regulation events and more)

**Date:** 2026-12-27. Offline research only: no trading, keys, capital, spending, sign-ups, deployment, collector,
scheduled task, or scanner/scoring/alert/snapshot change. **No signal and no return was computed.**
Plan: `docs/prereg/dev-043-plan.json` (PR-DEV043-v1), SHA-256
`1b8e8509f26ebaf4008cf87eeb94152e9d6f8e8c9825d393f46d1067dd0faec5`, committed in `6801441` before any source was requested.
Probe code: `scripts/dev043_probe_sources.py` (one request per source, User-Agent `research-client/1.0`, no key).
Dated per-request evidence (HTTP status, bytes, SHA-256, parsed facts): `docs/dev-043-access-log.json`; raw replies in
gitignored `data/dev043/raw/`. Logged transfer: **15,645,262 bytes (15.6 MB)** in the committed access log. Earlier
runs were not logged, so the true total across all runs is not known. An earlier, unlogged "about 46 MB" figure is
withdrawn. See §7, deviations from plan PR-DEV043-v1.

## 0. Answer

1. **Whale wallets in other coins: collect forward only. A history test is unusable.** Free keyless nodes and explorers
   return balances and transfers for BTC, DOGE, LTC, BCH, XRP, TRX, ETH and more (verified today). XRPL even returns a
   balance at any past ledger. But no free source gives **dated wallet names**. The free label lists (eth-labels,
   etherscan-labels) are today's labels, for EVM chains only. Arkham, Whale Alert, Glassnode, Dune, the Coin Metrics
   balance bands and Santiment history all need a key, a paid plan or a sign-up (verified). Choosing "whales" today and
   testing them on the past would be lookahead. Historical ETH balances also need an archive-node token (verified).
2. **Exchange flows beyond BTC and ETH: collect forward only.** Coin Metrics' free flows cover **only btc and eth**
   (catalog, verified). DefiLlama's exchange-held assets cover 46 chains for Binance and 28 for OKX, but only from
   **2022-11**, and new addresses keep being added (Bitcoin Cash and Zcash start 2026-10, Hyperliquid 2026-12). So the
   history is not point-in-time. Santiment's keyless free tier serves exchange inflow for XRP and other coins only for
   **365 to 30 days ago**: a 30-day lag that cannot time anything.
3. **Dated regulation events: testable on history now** through the Federal Register API (keyless, dated to the day,
   not revised). Since 2013, SEC, CFTC and Treasury published **550** documents matching crypto terms, including
   **128** rules or proposed rules. Main caveat: Federal Register publication often comes days to weeks after the
   agency's announcement. The SEC's own site asks automated clients to declare a contact e-mail in the User-Agent,
   which this project's guardrail forbids, so SEC.gov is not used.
4. **Picks (at most three):** (1) Federal Register crypto rules as a dated risk calendar, (2) Deribit implied
   volatility (DVOL) against realised volatility, (3) a forward-only collection of DefiLlama exchange holdings by token.
   Prior evidence is weak for all three: 23 rules since DEV-021 and 0 passes (research summary §2). Pick 3 extends
   a line that already failed for BTC and ETH (DEV-032, DEV-042).

## 1. Verified sources

Every row was requested on **2026-12-27** (UTC time per probe in the access log). "Probe" is the `name` in
`docs/dev-043-access-log.json`. **Verdict codes:** **T** = testable on history now, **F** = forward collection only,
**U** = unusable.
Start dates come from the reply unless marked **(UNVERIFIED)**. "Revised?" says whether past values change later.

### 1a. Whale wallets and large balances

| Source (probe) | Keyless? | Terms | Start date | Delay | Coins | Revised? | Size | Verdict and reason |
|---|---|---|---|---|---|---|---|---|
| XRPL full-history server s2.ripple.com (`xrpl_full_history_old_ledger`) | Yes, 200 | Public server; no published usage terms found (UNVERIFIED) | Balance at ledger 50,000,000 (2019) returned; full history since 2013 (UNVERIFIED) | Seconds | XRP and issued tokens | No: ledger state is final | ~1 KB per call | **F.** Point-in-time balances at any past ledger, but no dated names for addresses, so a history test would pick wallets with hindsight |
| Blockchair API v2 (`blockchair_doge_address`, `blockchair_api_root`) | Yes, 200 (`request_cost` 1) | blockchair.com/api/docs; free limit without key (UNVERIFIED: about 1,440 calls/day) | Address first seen 2019-02-06; chain history from genesis | Minutes | 14 chains: bitcoin, bitcoin-cash, cardano, dash, dogecoin, ecash, ethereum, groestlcoin, litecoin, monero, ripple, stellar, zcash, cross-chain | No | ~1.4 KB per address | **F.** Current balance and transactions per address, not a balance time series. No dated labels |
| Blockchair dumps gz.blockchair.com (`blockchair_dumps_index`) | Index yes, 200 | Free downloads are throttled (UNVERIFIED speed) | Genesis (UNVERIFIED) | Daily files | DOGE dirs listed: addresses, blocks, inputs, outputs, transactions | No | Full chain: many GB | **U** for now. Rebuilding balances for many coins means many GB, beyond the 100 MB cap |
| Blockstream Esplora (`blockstream_btc_address`) | Yes, 200 | blockstream.info terms (UNVERIFIED) | Genesis | Seconds | BTC | No | 300 B per address | **F.** BTC is already covered by DEV-032 netflow; adds named-address views only |
| Ethereum public RPC publicnode (`eth_publicnode_balance_latest`, `_2020`) | Latest balance yes, 200. Past block: **403 "Archive requests require a personal token"** | allnodes terms | Latest only | Seconds | ETH, ERC-20 by contract call | No | 60 B | **F.** No keyless historical balance |
| Etherscan API v2 (`etherscan_v2_nokey`) | **No**: "Missing/Invalid API Key" | Key needs sign-up | — | — | EVM chains | — | — | **U.** Key required |
| TronGrid (`tron_trongrid_nowblock`, `tron_trc20_transfers_keyless`) | Yes, 200 | trongrid.io (rate limit without key, UNVERIFIED) | TRC-20 transfers back to 2021-04-06 for the queried address | Seconds | TRX, TRC-20 (USDT) | No | ~1 KB per row page; latest block 311 KB | **F.** Transfer lists per address; no dated labels |
| Solana public RPC (`solana_public_signatures`) | Yes, 200 | Solana Foundation public RPC, rate-limited | 1,000 signatures reached back only to 2026-12-27 for the busy address queried | Seconds | SOL, SPL | No | 230 KB per 1,000 | **U** for history (paging back years is impractical); **F** possible |
| eth-labels GitHub (`labels_eth_labels_repo`) | Yes, 200 | MIT | Repo created 2022-01-04; last push 2026-09-25 | Irregular | EVM | **Yes**: labels are added later and are not dated per address | 57 MB repo | **U** for history (lookahead); usable as today's list for forward collection |
| etherscan-labels GitHub (`labels_etherscan_labels_repo`) | Yes, 200 | MIT | Created 2022-07-28; last push **2023-10-01** (stale) | None | EVM | Same | 14 MB | **U.** Stale, undated |
| Arkham API (`arkham_nokey`) | **No**: 400 "please sign up for an api key" | Sign-up | — | — | Multi | — | — | **U** |
| Whale Alert API (`whale_alert_nokey`) | **No**: 404 without key | Paid plans (UNVERIFIED) | — | — | Multi | — | — | **U** |
| Coin Metrics community: address balance bands `AdrBalUSD1MCnt` (`cm_community_adrbal_multi`, `_catalog`) | **No**: 403 "not available with supplied credentials"; free catalog lists 0 assets | CC BY-NC 4.0 for free data | — | — | — | — | — | **U.** Not in the free tier |
| Santiment whale transaction count (`santiment_whale_tx_doge_2019`) | Keyless "SANAPI FREE", but 2019 refused | Santiment terms (UNVERIFIED) | Free window only 2025-12-27..2026-11-27 | **30 days** | Many slugs | Unknown | <1 KB | **U.** One year of history and a 30-day lag |

### 1b. Exchange-labelled flows and holdings

| Source (probe) | Keyless? | Terms | Start date | Delay | Coins | Revised? | Size | Verdict and reason |
|---|---|---|---|---|---|---|---|---|
| Coin Metrics community flows `FlowInExNtv` (`cm_flow_catalog`, `cm_community_flow_doge`) | Yes | CC BY-NC 4.0 | BTC from 2011-04-24 (DEV-032) | 1 day | **btc, eth only** (catalog); doge/xrp/ltc: 400 "not supported" | **Yes**: labels revised (DEV-032/042) | ~2.5 MB per coin CSV | **U** beyond BTC/ETH. Already tested: DEV-032 and DEV-042 FAIL |
| Coin Metrics GitHub CSVs (`cm_github_*`) | Yes, 206 | CC BY-NC 4.0 | ltc 2011-10-07, doge 2013-12-08, xrp 2013-01-01 | Repo **stale**: last row 2026-05-24 | 1,000+ CSV files | Yes | 2–3 MB per coin | **U** for flows: ltc/doge/xrp have no flow or balance-band columns (24–27 columns: price, supply, active addresses, tx counts) |
| DefiLlama CEX holdings (`llama_binance_cex`, `llama_okx_cex`) | Yes, 200 | DefiLlama free API, open data (UNVERIFIED licence) | Binance: BTC and ETH chains 2022-11-12, Litecoin 2023-04-15, Bitcoin Cash 2026-10-20, Hyperliquid 2026-12-09. OKX: BTC 2022-11-11, Tron 2022-11-12 | Daily | Binance 46 chains, OKX 28 chains, per-token amounts | **Yes**: addresses added later, so earlier totals miss wallets | Measured lower bound only: Binance **more than 6 MB** (reply cut at the 6 MB cap), OKX **more than 3 MB** (cut at the 3 MB cap). No Content-Length header was sent, so the full size is unknown | **F.** Exchange-labelled holdings by token beyond BTC/ETH, but not point-in-time. See pick 3 |
| Santiment `exchange_inflow` (`santiment_exchange_inflow_xrp_window`, `santiment_restriction_text`) | Keyless free tier, 200 | Santiment terms (UNVERIFIED) | 330 daily points for XRP, 2026-01-01..2026-11-26 | **30 days** (allowed `to` = now − 30 d) | Many slugs | Unknown | <10 KB | **U** for timing. A 30-day lag cannot inform a decision |
| Glassnode (`glassnode_nokey`) | **No**: 401 | Paid | — | — | — | — | — | **U** |
| Dune API (`dune_nokey`) | **No**: 401 | Key | — | — | — | — | — | **U** |

### 1c. News and geopolitics

| Source (probe) | Keyless? | Terms | Start date | Delay | Coverage | Revised? | Size | Verdict and reason |
|---|---|---|---|---|---|---|---|---|
| GDELT 2.0 raw event files (`gdelt_v2_lastupdate`, `gdelt_v2_first_file_head`, `gdelt_masterfilelist_head`) | Yes, 200 | Open, cite GDELT | First file **2015-02-18 23:00** (HEAD 200, 150 KB) | 15 min | Global news events (CAMEO codes, tone); not crypto-specific | No: files are static once published | Events ~30 KB per 15 min (~3 MB/day zipped), mentions ~47 KB, GKG ~2 MB per 15 min (**~200 MB/day**); file list 131 MB | **T** in principle, but ~10 GB of event files for 2015–2026 is far above the 100 MB cap. Needs owner approval for size |
| GDELT 1.0 daily events (`gdelt_v1_daily_2013_head`) | Yes, 200 | Open | 2013-04-01 file present (series starts 1979, UNVERIFIED) | 1 day | As above | No | Daily zip (size not given) | Same as above |
| GDELT DOC 2.0 API (`gdelt_doc_timeline`, `_retry`) | Keyless, but **429** twice even at ≥5 s spacing | "one request every 5 seconds" | UNVERIFIED (said to start 2017) | 15 min | Article volume and tone by keyword | Unknown | <50 KB | **U today** (rate-limited for this client). Retry later before relying on it |
| Caldara–Iacoviello GPR daily (DEV-040) | Yes | Academic | 1985 | 2–8 days | Geopolitical risk | Recent values preliminary | Small | Already used in DEV-040 (D2: 5 trades, INCONCLUSIVE) |

### 1d. Dated regulation events (official and market-implied)

| Source (probe) | Keyless? | Terms | Start date | Delay | Coverage | Revised? | Size | Verdict and reason |
|---|---|---|---|---|---|---|---|---|
| Federal Register API (`fedreg_crypto_*`, `fedreg_yearly_*`) | Yes, 200 | US public domain | Crypto terms, SEC + CFTC + Treasury, by year: 2013 1, 2014 1, 2016 4, 2017 6, 2018 15, 2019 9, 2020 13, 2021 33, 2022 37, 2023 58, 2024 81, 2025 163, 2026 129 (**550**). Rules and proposed rules only: **128** (2014–2026). Newest 2026-12-23 | Same day as publication; publication lags the agency announcement (days to weeks, UNVERIFIED per document) | US federal | No: publication dates are fixed | ~2 KB per page of results | **T.** See pick 1. The all-agency term search is noisy (1,023 hits, oldest an unrelated 2010 notice), so the agency filter is required |
| SEC press-release RSS (`sec_press_rss_generic_ua`) | Answered 200 with the generic UA | SEC fair-access policy asks for a declared User-Agent with a contact e-mail | Feed holds 25 items only (2026-11-10..12-21) | Minutes | SEC | No | 18 KB | **U** under this project's guardrail (no personal details in the UA). Owner choice if wanted |
| SEC EDGAR submissions (`sec_edgar_ibit_submissions`) | 200 | Same SEC policy | IBIT, 77 recent filings | Minutes | Filings | No | 14 KB | **U** for the same reason |
| CFTC press releases (`cftc_press_releases`) | Yes, 200 (HTML) | cftc.gov (public, UNVERIFIED reuse terms) | First page only checked; archive depth UNVERIFIED | Minutes | CFTC; 4 crypto mentions on page 1 | No | 64 KB per page | **F.** Release times are more timely than the Federal Register, but the archive was not checked |
| OFAC SDN list (`ofac_sdn_csv_head`) | Yes, 200 | Public | Current list, last modified 2026-12-18 | Same day | Sanctioned names and digital-currency addresses | List is replaced, not versioned | HEAD only | **F.** No dated history in this file; dated actions are on OFAC "recent actions" pages (not probed) |
| EUR-Lex MiCA (`eurlex_mica`) | Yes, 200 | EU reuse policy | Regulation 2023/1114 page (1.9 MB HTML) | — | EU | No | — | **F** at best. A single dated law; useful as a manual event list, not a series |
| Polymarket gamma and price history (`polymarket_crypto_events`, `polymarket_v2_price_history_sec_btc_etf`) | Yes, 200 | Polymarket terms (UNVERIFIED for reuse) | Oldest closed crypto event 2023-01-03 ("Ethereum ETF approved by...?"). "SEC approve BlackRock's Bitcoin ETF" priced every 12 h from **2023-06-30** (128 points) | Real time | Crypto, regulatory and political event odds | No: trade prices | ~8 KB per market | **F**, with about 2–3 years of history on a few dozen regulatory markets (count UNVERIFIED). Point-in-time odds, but too few events for a test now. The old CLOB price endpoint answered 410 (moved) |
| Kalshi (`kalshi_markets`) | Yes, 200 | Kalshi terms (UNVERIFIED) | Not checked | Real time | Event contracts | No | 6 KB | **F** (UNVERIFIED history) |

### 1e. Macro calendars and rates

| Source (probe) | Keyless? | Terms | Start date | Delay | Coverage | Revised? | Size | Verdict |
|---|---|---|---|---|---|---|---|---|
| FRED graph CSV, DFF (`fred_graph_csv_dff`) | Yes, 200 | FRED terms; series-specific | 1954-07-01..2026-12-22 (26,473 rows) | 1 business day | Any FRED series by id | Rates: no. CPI, payrolls: **yes** | 425 KB | **T** for rates. Already used as the T-bill rate (DEV-035) |
| ALFRED vintages (`alfred_vintages_nokey`) | **No**: "api_key is not set" | Key | — | — | — | — | — | **U.** So revised macro series cannot be had point-in-time without a key |
| Fed FOMC calendar (`fed_fomc_calendar`) | Yes, 200 | Public | Page lists 2021–2027 meetings; older years on the historical page (UNVERIFIED) | Known in advance | FOMC dates | No | 167 KB | **T** for dates. Scheduled-calendar rules failed in DEV-041; not picked |
| BLS release calendar ICS (`bls_release_ics`) | Yes, 200 | Public | 313 events in the file (date span not parsed) | Known in advance | CPI, jobs releases | Dates no | 81 KB | **T** for dates (as FOMC) |
| US Treasury Fiscal Data (`treasury_fiscaldata_rates`) | Yes, 200 | Public | 2001-01-31 (5,057 records) | Monthly | Average interest rates | No | 2 KB | **T.** No new crypto information |
| ECB data API (`ecb_deposit_rate`) | **UNVERIFIED**: the TLS check failed in this Python client | Public | UNVERIFIED | — | Euro rates | No | — | Not needed: FRED covers rates |

### 1f. ETF flows, developer activity, search interest, token unlocks, options

| Source (probe) | Keyless? | Terms | Start date | Delay | Coverage | Revised? | Size | Verdict and reason |
|---|---|---|---|---|---|---|---|---|
| Farside BTC ETF flow table (`farside_btc_etf`, `farside_robots`) | Yes, 200 (HTML table) | "All rights reserved"; robots.txt has no rule for generic clients; reuse terms not found (**UNVERIFIED**) | 2024-01-11..2026-12-24 (about 740 trading days) | 1 day | US spot BTC ETFs | Occasionally corrected (UNVERIFIED) | 0.9 MB per page | **U** for automated use until terms are clear. BTC only; about 3 years |
| iShares IBIT holdings CSV (`ishares_ibit_holdings`) | Returned an HTML page, not the CSV | — | — | — | IBIT | — | 1.5 MB | **U.** No keyless data file |
| GitHub commit activity (`github_commit_activity_bitcoin`) | Yes, 200 | GitHub API terms; 60 calls/h without key | Only the last **52 weeks** (from 2026-01-04) | Weekly | Any repo | No | 3 KB | **F** |
| GH Archive (`gharchive_2015_file`) | Yes, 200 | Open | Hourly files from 2011 (2015 file checked) | 1 h | All public GitHub events | No | **3.8 MB per hour** (2015), far more today | **U** at this transfer cap |
| Google Trends (`google_trends_explore`) | **429** | No official API; values rescaled per query | — | — | — | Yes (rescaling) | — | **U** |
| Wikipedia pageviews (`wikipedia_pageviews_bitcoin`) | Yes, 200 | CC0 | 2015-07-01 | 1 day | Articles | No | Small | Already tested: DEV-029 FAIL |
| DefiLlama token unlocks (`llama_emissions`) | **No**: 402 "only available on the DefiLlama Pro API" | Paid | — | — | — | — | — | **U** |
| CryptoRank (`cryptorank_nokey`) | **No**: 403 Cloudflare challenge | Key | — | — | — | — | — | **U.** Tokenomist/Token Unlocks: key required (not probed, UNVERIFIED) |
| Deribit DVOL (`deribit_dvol_btc`, `deribit_dvol_eth`) | Yes, 200 | Deribit public API | **2021-03-24** for BTC and ETH (daily) | Real time | BTC, ETH implied volatility (30-day index) | Not revised (UNVERIFIED) | ~12 KB per currency-year | **T.** See pick 2 |
| Deribit instruments (`deribit_currencies`) | Yes, 200 | Same | — | — | Options and futures in many currencies (BTC, ETH, SOL, XRP and others) | — | 23 KB | Context only. Option history per strike is large (not sized) |

## 2. What each usable source adds beyond price, volatility and what was already tested

- **Federal Register crypto rules:** a dated, non-revised record of *official* regulatory action. Nothing in DEV-021..042
  used regulation. DEV-041 tested calendar timers, not regulatory events.
- **Deribit DVOL:** the option market's *expected* 30-day volatility. DEV-033 and DEV-036 used only realised volatility.
  The new part is the gap between implied and realised volatility (the volatility risk premium). Expected to add
  little, because DEV-033 found realised volatility already holds most of the forecast information.
- **DefiLlama exchange holdings:** exchange-labelled holdings for **tokens and chains other than BTC and ETH**, which no
  free source has with clean history. DEV-031/032/042 covered only BTC/ETH flows and taker aggregates.
- **XRPL / Blockchair / TronGrid balances:** raw balances and transfers. They become information only once someone
  names the wallets, and dated names do not exist for free.
- **GDELT:** broad news tone and event counts. It overlaps with the GPR index already tried in DEV-040.
- **Polymarket:** market-implied odds for specific regulatory outcomes, point-in-time. A natural timestamp for when
  news arrived, but there are too few crypto-regulatory markets for a test today.

## 3. Picks (at most three; no signal or return computed)

Picks 1 and 2 compare an event group with a non-event group. For them the edge uses the two-group formula
MDE = 2.8 × sd × √(1/n1 + 1/n2) (two-sided α 0.05, power 0.8). The plan's one-sample formula, 2.8 × sd / √n, would
understate the smallest detectable edge for a two-group comparison (deviation D5 in §7). Pick 3 is one paired spread
series, so the one-sample formula applies there. The sd values are **assumptions** stated here. They were not
estimated from any price data in this task.

### Pick 1: Federal Register crypto rules as a dated risk calendar (testable now)

- **Hypothesis:** in the 5 days starting the day after a SEC, CFTC or Treasury crypto **RULE or PRORULE** is published in
  the Federal Register, BTC's mean return is lower than in matched non-event 5-day windows (regulation as risk-off).
- **Independent events:** at most **128** documents (2014–2026; 123 of them from 2020). Same-day and overlapping
  publications must be merged, so the independent count will be lower. The plan must count it before any return is
  seen. Assumed ≈ 90–128.
- **Smallest detectable edge:** assumed sd of BTC 5-day returns 8%. Assumed comparison group: the non-overlapping 5-day
  windows from 2014-01-01 to 2026-12-27 (about 948) minus the event windows, so about 820. Then
  2.8 × 8% × √(1/128 + 1/820) = **2.1 pp** per event (**2.5 pp** at 90 events vs about 858).
- **Cost:** keyless, under 1 MB, one worker task. Prices are already in the repo's Coin Metrics series.
- **Test date:** **2027-04-05**, after the DEV-026 (2027-02-15) and DEV-027 (2027-03-29) forward judgments. Assumption
  used: the research summary's "change direction" advice (§0) takes precedence, so no new history test runs before
  those judgments.
- **Known weakness:** publication lags the announcement. A move may already be priced in, as with listings in DEV-030.

### Pick 2: Deribit DVOL against realised volatility (testable now)

- **Hypothesis:** weeks that start with DVOL minus 30-day realised volatility in its top quintile over the trailing
  365 days have a lower mean next-7-day BTC return than the other weeks.
- **Independent events:** weekly, non-overlapping. The 365-day warm-up starts at the first DVOL day (2021-03-24),
  leaving about 2022-03..2026-12 ≈ **247 weeks**, of which ≈ **49** are in the top quintile.
- **Smallest detectable edge:** assumed weekly BTC return sd 10%, 49 top-quintile weeks against 198 other weeks:
  2.8 × 10% × √(1/49 + 1/198) = **4.5 pp per week**. This is large: only a big effect could be detected.
- **Cost:** keyless, under 200 KB, one worker task.
- **Test date:** **2027-04-05**, under the same assumption as pick 1.

### Pick 3: forward collection of DefiLlama exchange holdings by token (collect forward only; also answers the whale/exchange gap)

- **Hypothesis:** for tokens other than BTC and ETH, a week in which exchange-held units fall by more than a set threshold
  (net withdrawal) is followed by a higher next-week return than the equal-weight token basket.
- **Independent events:** forward only. With ~20 tokens over 26 weeks, the 520 token-weeks are cross-sectionally
  correlated, so count ≈ **26** independent weeks.
- **Smallest detectable edge:** assumed sd of the weekly long-minus-basket spread of 5%, giving 2.8 × 5% / √26 =
  **2.7 pp per week**.
- **Cost:** free and keyless, but each call returns the exchange's full history. Measured: Binance **more than 6 MB**,
  OKX **more than 3 MB**. Both replies were cut at the cap, so these are lower bounds, not sizes. With Binance at
  ≥ 6 MB and four other exchanges at ≥ 3 MB each (assumed from OKX), five exchanges need **at least 18 MB of download
  a day**, so **at least about 6.6 GB a year**. The true figure is higher by an unknown amount. Keeping only the latest
  day per token after parsing would store about 1 MB a day (estimate). Collecting needs a collector and a scheduled
  task. This task created neither.
  **The owner would have to approve:** a daily scheduled job on the owner PC; the exchange list; and a daily download
  cap. Because only a lower bound was measured, the approval would have to cover an unknown daily size. Assumption
  used: a cap of 100 MB a day, with the first collector run measuring the full reply size and stopping if it is over
  the cap. The collector would also record label changes between vintages, which measures how much history gets
  revised.
- **Test date:** 26 weeks after collection starts. If approved and started 2027-01-04, the test date is **2027-07-05**.
- **Known weakness:** it extends a line that already failed for BTC and ETH (DEV-031, DEV-032, DEV-042). It ranks last.

## 4. Not picked, and why

- **Whale wallets by name in other coins:** no dated free labels (§0.1). A forward list of today's labelled wallets
  (XRPL, Blockchair, TronGrid, eth-labels) is possible at a few KB a day per address. It was not picked because pick 3
  covers exchange wallets with less effort.
- **GDELT raw files:** ~10 GB for 2015–2026, above the cap. The DOC API was rate-limited (429) for this client.
- **Farside ETF flows:** terms unclear, BTC only, ~3 years. **Polymarket:** too few regulatory markets today.
  **Santiment:** 30-day lag. **Token unlocks, Google Trends, Arkham, Whale Alert, Glassnode, Dune, Etherscan:** key,
  payment or block.

## 5. Assumptions used (not questions)

- The SEC's declared-UA rule conflicts with the generic-UA guardrail, so SEC.gov was not used beyond one check.
- Sources whose reuse terms were not found (Farside, Polymarket, Kalshi, Blockchair limits) are marked UNVERIFIED. None
  is scraped further.
- The pick test dates follow the January research summary: no new history test before the forward judgments in
  February and March 2027.
- The return sd values in §3 are generic assumptions for sizing only. A later plan must restate them before testing.

## 6. Limits

- One request per source, on one day. Rate limits and terms can change. GDELT DOC and ECB could not be verified today.
- "Not revised" claims for Deribit and GDELT files come from the nature of the data, not from comparing vintages.
- The 550/128 Federal Register counts depend on the search terms in the probe. Other wording would change them.

## 7. Deviations from plan PR-DEV043-v1

The plan file `docs/prereg/dev-043-plan.json` is unchanged; its SHA-256 still matches the record. These are the ways
the probe run departed from its rules.

| # | Plan rule | What happened | Effect |
|---|---|---|---|
| D1 | `max_bytes_per_response` 3,000,000 | `llama_binance_cex` ran with a **6 MB** cap (`cap=6_000_000` in the script). Its reply was cut at 6,000,000 bytes (`truncated_at_cap: true` in the log) | One reply 3 MB over the plan's per-reply limit |
| D2 | Same | `llama_emissions` was given an **8 MB** cap. It answered 402 with 713 bytes, so the higher cap was not used | No extra transfer, but the rule was set aside in the code |
| D3 | Same | An earlier run, before the committed log, cut the DefiLlama Binance reply at **12 MB**. That run's status, bytes and time per probe were **not logged**: the script rewrites `docs/dev-043-access-log.json` on each run and keeps only the newest entry per probe | At least one reply four times the plan's limit. The 12 MB figure is not supported by any committed log and is no longer used as a measurement in this report |
| D4 | `max_total_bytes` 60,000,000 | The script enforces 60 MB **per run** (`TOTAL_CAP` is reset in each `run()` call), not across runs. There were several runs: earlier unlogged full runs, the logged full run at 17:13 UTC, and follow-ups with `--only` from 17:14 to 17:17 UTC | The plan's cross-run limit was not enforced by code |
| D5 | `detectable_edge_method`: one-sample MDE = 2.8 × sd / √n | Picks 1 and 2 use the two-group formula 2.8 × sd × √(1/n1 + 1/n2), as the review asked. The one-sample formula understates the edge a two-group test can detect. Pick 3 keeps the one-sample formula | Pick 1 moves from 2.0 to 2.1 pp, pick 2 from 4.0 to 4.5 pp. No return was computed |

**Total transfer.** The committed log records **15,645,262 bytes (15.6 MB)** across 70 probe entries:

| Minute (UTC, 2026-12-27) | Entries | Bytes | What |
|---|---|---|---|
| 17:13 | 47 | 15,515,681 | Full run (kept entries) |
| 17:14 | 10 | 72,958 | Rest of the full run and follow-ups |
| 17:15 | 10 | 27,020 | Follow-ups (`--only`) |
| 17:16 | 1 | 8,503 | Follow-up (Polymarket v2 price history) |
| 17:17 | 2 | 21,100 | Follow-ups (Santiment window and restriction text) |

Status, bytes and elapsed time for every one of these entries are in `docs/dev-043-access-log.json`. Replies that
were replaced by a later `--only` re-run, and every reply from the earlier full runs, were not logged. So the **true
total across all runs is not known**. It is at least 15.6 MB. The earlier "about 46 MB" figure was an unlogged estimate
and is withdrawn. Against the plan's 60 MB total: the logged part is within it, but the unlogged runs cannot be shown
to be within it, so the plan's total limit **cannot be confirmed as met**. The same holds for the task's 100 MB cap.
No new request was made in this revision, so the total did not grow.

**Fix for later tasks (assumption, not applied here):** a probe script should append every response to the log
rather than replace entries, and should keep the total cap in a file so it holds across runs.
