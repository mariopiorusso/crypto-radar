# P03: Which alternative signal sources to test next

**Date:** 2026-12-12. Offline research only. No scanner, scoring, alert, trading or deployment change.

**Answer.** The cheapest next tests reuse data we already hold rather than buying new data. DEV-021 showed
that funding (H1) and OI with price (H2) have a small positive edge over a random coin (+0.12% and +0.17% a trade).
The 0.5% round-trip cost on a 24 h holding period wiped that edge out. Two tests follow from this. First, use the
same Binance files at **lower turnover**, with weekly cross-sectional ranks and the free taker-flow ratio as a stand-in
for H3. Second, use market-level positioning and sentiment as a **regime filter** for BTC exposure. BTC fell
45% over the DEV-021 test window, so even just staying out of the market would have been worth a lot (G3).
Social attention and on-chain flows rank lower. Their history is too short, or they cost money and cover only
BTC/ETH.

## 1. Ranking

| # | Source | Cost | History | Coverage | Lead/lag test after costs | Effort | Why this rank |
|---|---|---|---|---|---|---|---|
| 1 | **Binance USD-M derivatives at low turnover**: taker buy/sell ratio (`metrics.sum_taker_long_short_vol_ratio`), top-trader and global long/short ratios, funding, OI. Weekly cross-sectional rank. | **Free, already downloaded** (1.48 GB on the PC, `data/dev021/`) | 2023-12 to 2026-11; new daily files keep arriving | 74 snapshot coins with a USD-M perp | Weekly long top quintile vs equal-weight universe, 0.5% cost on turnover. Reuse `research/validation_bench` | **Low**, about 1 worker task | DEV-021 found positive gross edge. Weekly rebalancing cuts cost drag several-fold. The taker ratio is a free H3 proxy, so the 152 GB aggTrades download isn't needed |
| 2 | **Market regime filter**: aggregate funding and OI (from #1), Crypto Fear & Greed index, stablecoin supply growth (DefiLlama). Applied to BTC (and ETH) exposure. | Free | F&G from 2018, stablecoins from about 2018, Binance from 2020 (BTC/ETH) | Market-wide | Hold BTC only when the filter is "on", else cash. Compare Sharpe and max drawdown with buy-and-hold after costs. Only a few switches a year, so costs are small | **Low to medium** | Targets G3 (capital preservation) and P04 directly. Long history allows several cycles. A slow rule is likely to survive costs |
| 3 | **Attention: Wikipedia pageviews** (free, daily, since 2015) and **ApeWisdom** (already collecting) | Free | Wikipedia: 10 years. ApeWisdom: about 5–6 weeks, 41 coins | Wikipedia: large caps with an article. ApeWisdom: retail-mentioned coins | Weekly change in attention as a cross-sectional rank. Same bench as #1 | Medium (mapping articles to coins) | Academic evidence links attention to volatility more than to direction, and the snapshot study found the same. Wikipedia history makes a fair test possible now. ApeWisdom needs about 12 more weeks before a test |
| 4 | **On-chain exchange flows** (exchange netflow, whale transfers) | Useful granularity is paid (CryptoQuant, Glassnode, Santiment). Free tiers are delayed or daily-only | Years, BTC/ETH | Mostly BTC/ETH and large ERC-20s | Daily netflow z-score vs next-week BTC return | Medium, plus a subscription | Pays only if #2 shows that regime timing works. Can be added to #2 later as an extra input |

Not ranked: X/Twitter (paid per read and has storage-policy duties; see `CRYPTO_SOCIAL_002.md`), Google Trends
(no official API, and values are rescaled per query), liquidations (no public history; forward collection only, see
DEV-019), and aggTrades H3/H5 (152 GB, owner-deferred).

**Caveat on sources.** Web search was not available to this session. Cost and history for Fear & Greed, DefiLlama,
Wikipedia pageviews and the on-chain vendors come from prior knowledge, not a check today. The first task for
#2 and #3 should confirm access before building anything. Everything about Binance in row 1 is verified in DEV-019
and DEV-021.

## 2. Honest limits

- **Data already seen.** The DEV-021 test window (2025-07-08 → 2026-11-29) has been looked at once, for funding
  and OI at a 24 h horizon. New hypotheses on the same window are not a clean out-of-sample test. So both plans
  below use a **forward holdout**: Binance publishes new daily files, and anything that passes history must also
  pass on 2026-12-01 → 2027-02-28 before it counts.
- **One regime.** Most of 2025-07 → 2026-11 was a falling market. A long-only cross-sectional rule can beat its
  universe and still lose money. The success criteria below therefore require beating both the universe and cash.
- The edge may simply not exist. A clean FAIL is a useful result (mission §9).

## 3. First test plans (ready to queue)

### DEV-022: Weekly derivatives ranks on data we already hold

- **Reason:** DEV-021 found positive gross edge for funding and OI, which 24 h turnover then destroyed. Taker
  flow (H3) was never tested because of the 152 GB download, but the 5-minute taker ratio is already on disk.
- **Goals:** G1, G2, G6. Project P03 (and P01).
- **Importance:** High. It is the cheapest remaining test of the most-studied free data we have.
- **Scope:** Offline. Use only files already in `data/dev021/` (plus Binance daily files after 2026-11-30 for the
  forward holdout, under 200 MB). No aggTrades.
- **Method:** Pre-register first (as DEV-020 did) and hash the plan before opening test data. Four signals, each
  ranked across the eligible coins every Monday 00:00 UTC using only data before that time:
  S1 7-day mean funding (low = good), S2 7-day mean taker buy/sell ratio (high = good),
  S3 7-day OI change minus 7-day price change (OI building without price), S4 7-day change in top-trader
  long/short ratio. Hold the top quintile equal-weighted for 7 days. Benchmarks: equal-weight eligible universe,
  BTC buy-and-hold, and cash. Cost: 0.5% round trip on the turnover actually incurred; also report 0.2% and 1.0%.
  Development 2024-01 → 2025-06, test 2025-07 → 2026-11, forward holdout 2026-12 → 2027-02.
- **Success criteria (each signal; Holm across m = 4):** In the test period, net return of the top quintile
  minus the universe is > 0 with a 95% block-bootstrap CI above 0, Holm p < 0.05, and the result is positive in
  both halves. The portfolio Sharpe beats both the universe and BTC hold, with max drawdown no deeper than the
  universe's. The forward holdout spread must also be > 0. Otherwise FAIL.
- **Cost:** One worker task (about 2–4 h of compute on the PC), no new spend, under 200 MB of new data.
- **Deliverable:** `docs/dev-022-results.md` with a PASS/FAIL table, like DEV-021.

### DEV-023: Market regime filter for BTC exposure

- **Reason:** The mission values avoiding losses as much as finding gains. BTC fell about 45% over the last
  test window. A slow filter trades rarely, so costs barely matter, and long history covers several cycles.
- **Goals:** G3, G2, G4. Projects P04 and P05.
- **Importance:** High for capital preservation. It is also the natural "when not to invest" layer for any later
  strategy.
- **Scope:** Offline. Step 1 confirms free access and history for Crypto Fear & Greed and DefiLlama stablecoin
  supply. Stop and report if either needs payment or a key. Binance BTCUSDT funding and OI come from DEV-021
  files. Total data under 50 MB.
- **Method:** Pre-register three rules, each evaluated daily at 00:00 UTC on data from before then:
  R1 risk-off when 30-day stablecoin supply growth is < 0; R2 risk-off when 7-day mean BTC funding is in its top
  decile over the trailing 365 days (crowded longs); R3 risk-off when Fear & Greed's 7-day mean is > 80. When on,
  hold BTC; when off, hold cash. Minimum 7-day stay in each state. Cost: 0.2% per switch, with 0.5% reported.
  Development 2019 → 2022, test 2023 → 2026-11, forward holdout 2026-12 → 2027-02.
- **Success criteria (each rule; Holm across m = 3):** In the test period, Sharpe exceeds BTC buy-and-hold **and**
  max drawdown is at least 25% shallower (for example −40% vs −53%). Net return must be at least 70% of
  buy-and-hold's when buy-and-hold is positive, and higher when it is negative. Results must hold in each test year,
  with at least 3 of 4 years better on Sharpe. The forward holdout must not be worse than buy-and-hold by more than
  2 percentage points. Otherwise FAIL.
- **Cost:** One worker task, no spend, under 50 MB.
- **Deliverable:** `docs/dev-023-results.md`.

### Later (do not queue yet)

- **DEV-024 attention:** Wikipedia weekly pageview change as a cross-sectional rank, on DEV-022's bench. Queue it
  only if DEV-022's bench is built, so the test reuses it.
- **ApeWisdom:** Keep collecting. Revisit around 2027-03, when there are about 4 months and the test can be
  pre-registered on data nobody has looked at yet.
- **On-chain netflow:** Only if DEV-023 passes, as a possible fourth regime input. Check free-tier terms first.
