# CryptoRadar research summary and next-research plan

**Date:** 2026-12-18. Research memo only. No code, no downloads, and no change to the scanner, scoring, alerts,
trading, deployment or snapshot workflow. Not investment advice.

**Scope:** everything tested from the CRADAR-SNAPSHOT-002 study (PR 29) to DEV-025 (PR 48), what failed and why,
what is still open, and a ranked plan for the next research, with a focus on news, social and whale-movement data.

## 0. The answer in five lines

1. **No strategy tested so far has an edge after costs.** About 25 signals and rules, across five pre-registered tests and
   two exploratory studies were tested. Every one is FAIL or no edge on its test period.
2. **All results are historical simulations.** No real money and no paper trading have ever been run. Realised
   performance is **none** (neither gain nor loss).
3. **The scanner's alerts find volatility, not direction.** They raise the chance of a +5% move and of a −5% move by
   about the same amount. That is why the alerts look "early" when you only look at the moves that happened.
4. **Small gross edges exist (funding, OI, some weekly ranks), but turnover costs eat them.** The two rules that
   protect capital (R1 stablecoin filter, F1 BTC 200-day trend) cut the worst drawdown but fail the robustness
   criteria.
5. **News, social and whale data have barely been tested.** News lags price, social history is weeks long and about 15%
   of real ApeWisdom polls were discarded as 'partial' (the 'cooldown' scans are just the 30-minute poll
   interval, not lost data; corrected by DEV-026), and there is no whale/on-chain data at all. This is the largest untested area,
   and §4 ranks how to test it cheaply.

## 1. What was tested (historical / simulated only)

All costs are round trip unless stated. "Edge" means return over a fair control (random coin at the same hour,
equal-weight universe, or BTC buy-and-hold). Every test after PR 29 was pre-registered with a hashed plan and run once
on its test period.

| # | Study (PR) | Question | Data | Result | Why it failed |
|---|---|---|---|---|---|
| 1 | Snapshot-002 alert study (PR 29) | Do scanner alerts (market anomaly, news, V1.1) make money? | Scanner DB, Sep to Dec 2026, 1,053 episodes | **No.** Every rule −0.7% to −1.3% per trade at 0.5%; edge vs random coin ≈ 0 for all | Alerts select volatility, not direction. Only 7% to 17% of alerts precede a +5% move. V1.1 is almost a subset of market alerts (488 of 489) |
| 2 | Snapshot-002 direction study (PR 29, part 2) | Can news, ApeWisdom or price features predict 24 h direction? | 95 coins × hours, train 8 weeks, test 3 weeks | **No.** No news or social feature kept its sign out of sample; best model about −0.6%/trade net | News is 91% price-recap headlines that follow the move. ApeWisdom had 4 weeks, 41 coins. One stable pattern: 72 h winners underperform next day |
| 3 | Candidate shadow (PR 20) | Does a lower V1.1 threshold catch moves earlier? | 26 Nov snapshot | **No-go.** Earlier recall came with more false candidates | Small, event-conditioned sample |
| 4 | Scanner scores study (PR 41) | Do `pre_score` or AI `surge_score` rank coins? | 145k coin-hours, test 22 days | **FAIL.** `pre_score` IC ≈ 0 (slightly negative); `surge_score` inversely related (−0.15) | The scores do not carry direction information |
| 5 | DEV-021 (PR 37) | Funding extreme (H1), OI + price (H2), avoid 72 h gainers (H4), 24 h hold | Binance USD-M 2023-12 to 2026-11, 1.48 GB | **All FAIL.** H1 −0.45%, H2 −0.50% net per trade; H4 wrong sign | H1/H2 had small positive gross edge (+0.12%, +0.17%) that the 0.5% cost on 24 h turnover wiped out |
| 6 | DEV-022 (PR 42) | Weekly ranks: funding, taker buy/sell ratio, OI minus price, top-trader L/S | Same files, 73 weeks | **All FAIL.** Best S3 +1.09%/week over universe, CI [−0.15, +2.82], one half negative | Not significant; unstable between halves. All beat BTC hold only because BTC fell 45% |
| 7 | DEV-023 (PR 43) | BTC regime filter: stablecoin growth (R1), crowded funding (R2), extreme greed (R3) | 2019 to 2026, 2 MB | **All FAIL.** R1 cut max DD −53% → −33% but Sharpe 0.92 vs 0.94; won 2 of 4 years | R1 sat out the 2023 rally. R2/R3 fire at euphoria, not before crashes |
| 8 | DEV-024 (PR 47) | Weekly momentum (M1), reversal (M2), BTC 200-day trend (F1), M1 + F1 | 711 Binance spot pairs 2017 to 2026, delisted included | **All FAIL.** M1/M2 lose ~99%; F1 Sharpe 0.55 vs 0.34, DD −41% vs −67%, but beat BTC in 1 of 5 years | Liquid altcoins lost 97% vs BTC. F1's gain is avoiding one bear year (2022) |
| 9 | DEV-017 (PR 44) | Decision report from all evidence | All of the above | **ABSTAIN** | No validated PASS |
| 10 | DEV-025 (PR 48) | Which passive default must strategies beat? | DEV-024 history | **PB1 = 100% BTC buy-and-hold**; PB2 = BTC/ETH 70/30 threshold | Benchmark, not a strategy |

Supporting work: DEV-011 false-positive counter (PR 32, results on the PC only), DEV-013 validation bench (PR 30),
DEV-019 derivatives data inventory (PR 26), DEV-020 pre-registration (PR 35). DEV-015, DEV-016 and DEV-018 closed as
NOT APPLICABLE because nothing passed.

## 2. What we learned (patterns across tests)

- **Volatility, not direction.** Market and news alerts reliably mark coins that are about to move, in either
  direction. That is useful for risk (when to expect turbulence), not for picking longs.
- **Costs decide everything at short horizons.** A +0.1% to +0.2% gross edge per 24 h trade cannot survive 0.5% round
  trip. Future signals should be tested at weekly or slower horizons, or as filters that reduce trades.
- **One regime dominates.** Most test windows are from a falling market (BTC −45% in the DEV-021 window, −32% in
  2026). Long-only rules "beat BTC" there by holding cash or other falling coins. The benchmark rule from DEV-025
  (beat PB1 on CAGR **and** Sharpe, no deeper drawdown, 3 of N years) is now the bar.
- **Capital protection is the only near-miss.** R1 and F1 both cut drawdowns by about 35% to 40%. Neither is robust
  year by year. DEV-027 tracks them forward on paper.
- **"Don't chase" is mixed evidence.** The snapshot study found 72 h winners underperform next day, but DEV-021's
  pre-registered H4 test found the opposite sign. Treat it as unproven.
- **Early alert timing is misleading on its own.** Measuring only alerts that preceded a move made signals look
  profitable (+1% to +4%). Every evaluation must count all alerts, including those followed by nothing or a drop.

## 3. Still open

| Item | Status | When |
|---|---|---|
| Forward holdouts DEV-022, DEV-023, DEV-024 (2026-12 to 2027-02) | PENDING; cannot reverse the FAILs | After 2027-03-01 |
| DEV-026 social data fix and forward test | Queued 2026-12-18 | Judged 2027-02-15 |
| DEV-027 paper log for F1 and R1 | Starts after DEV-026 | Pre-registered date in the task |
| DEV-021 H3/H5 large taker trades (aggTrades, 152 GB) | DEFERRED by owner 2026-12-12 | See §4, task W1 |
| Owner questions from DEV-025: tax rules (26% is a placeholder), max drawdown limit, rebalance cadence | Open | Needed before any real-money decision, not before research |
| Scanner health: ApeWisdom 'partial' (discarded) on ~15% of real polls ('cooldown' on ~85% of scans is the expected 30-min throttle, not a gap; see `docs/dev-026-social-coverage.md`); weekly report task times out; C: drive ~41 GB free | Open (DEV-026 covers ApeWisdom) | |

## 4. News, social and whale data: what exists, what is missing, what it costs

Web search is disabled for this project, so vendor prices and free-tier terms below are from prior knowledge and are
**unverified**. Every proposed task starts with a step-1 access check and stops if a source needs payment or a key
that was not approved.

### 4.1 Inventory

| Source | Have now | Missing | Cost | Usable history |
|---|---|---|---|---|
| **News: Google News RSS** (scanner `collectors/news.py`) | 90,662 items in snapshot 002 | Event type (91% uncategorised), publisher timestamps, coverage of exchange announcements | Free | Since Sep 2026 |
| **News: catalyst calendars** (exchange listing announcements, token unlocks, hacks) | Nothing | Everything | Listing announcements: exchange sites, likely free. Unlock calendars: mostly paid vendors | Years (if accessible) |
| **Social: ApeWisdom** (Reddit/4chan mention counts) | ~72k rows, 30 to 41 mapped coins, from Nov 2026 | ~15% of real polls discarded as 'partial' (cross-page duplicate ticker; 'cooldown' is throttling, not loss); 611 failed runs vs 543 available; no provider timestamps | Free; licence terms unconfirmed | ~5 weeks, fragmented |
| **Social: X/Twitter** | Adapter exists, disabled | Account, budget, deletion-compliance process | Paid per read | 7 days back only |
| **Social: StockGeist, LunarCrush, Santiment** | StockGeist adapter, disabled | Account and plan | Paid | Vendor-dependent |
| **Attention: Wikipedia pageviews** | Nothing | Coin-to-article mapping | Free, keyless | ~10 years, daily |
| **Whales, exchange side: Binance aggTrades** (every taker order, with size and side) | Size measured only (51,611 files, 152 GB for the DEV-021 coins) | Download; owner deferred it | Free; cost is disk and bandwidth | 2019-12 (USD-M), 2017-08 (spot) |
| **Whales, exchange side: taker ratio, top-trader L/S** | Downloaded (DEV-021 metrics) | — | Free | Tested in DEV-022: FAIL |
| **Liquidations** | Nothing | No USD-M history exists anywhere public (DEV-019) | Free stream, forward only | From the day collection starts |
| **Whales, on-chain** (exchange inflow/outflow, large transfers) | Nothing | Everything | Useful granularity is paid (CryptoQuant, Glassnode, Nansen, Arkham, Whale Alert). Free paths: daily free tiers (BTC/ETH), Etherscan-style APIs with a free key, Dune free credits | Years for BTC/ETH; thin for small caps |

### 4.2 What this means for the "early movement" idea

- The idea is sound in principle: whales, catalysts and crowd attention plausibly move before price. But the evidence
  so far says the scanner's current news feed **follows** price, and attention predicts **volatility**, not direction.
  A new source has to show direction after costs, not just earliness.
- The cheapest fair tests are on sources with **long free history**: Wikipedia attention, Binance large-trade flow
  and exchange listing announcements. They can be tested now on years of data.
- Sources with **no history** (liquidations, ApeWisdom, X) can only be judged forward. Every week they are not
  collected is a week of evidence lost, so collection should start before any test.
- Paid on-chain data should wait until a free proxy shows an edge. Its coverage is mostly BTC/ETH, where moves are
  slow and well watched.

## 5. Proposed research tasks, ranked by mission value per cost

Each task follows the project template (pre-register, hash the plan, run the test period once, forward holdout,
0.5% round trip with 0.2% and 1.0% reported, judged against the equal-weight universe and PB1). None duplicates
DEV-026 or DEV-027.

### N1. Wikipedia attention as a weekly rank and avoid filter (social, long history)

- **Reason:** The only free attention source with 10 years of history, so the social idea can be tested now instead
  of waiting months. Planned in P03 (#3) but never run (the DEV-024 number was reused for momentum).
- **Goals:** G1, G3, G6. Projects P03, P05.
- **Importance:** Medium-high. It is the cheapest fair test of "crowd attention moves price".
- **Method:** Map the DEV-024 top-50 universe to Wikipedia articles (pre-registered mapping, unmapped coins
  excluded). Signal = 7-day pageviews ÷ prior 28-day mean. Two pre-registered uses: (a) long the bottom quintile
  of attention change (quiet coins), (b) avoid filter that drops the top quintile from the equal-weight basket.
  Reuse the DEV-022/024 weekly bench. In-sample 2018 to 2021, test 2022 to 2026-11, forward holdout 2026-12 to
  2027-02.
- **Success:** (a) spread over the universe > 0 with CI lower bound > 0, Holm p < 0.05, positive in both halves;
  (b) basket Sharpe higher than the unfiltered basket with no deeper drawdown, in at least 3 of 5 test years.
- **Cost:** One worker task, no spend, under 50 MB.

### N2. Exchange-side whale flow: large taker orders on a sized-down aggTrades set (whale)

- **Reason:** Large taker orders are the only "whale" signal with multi-year free history across every coin we
  trade. DEV-021's H3 was deferred only because of the 152 GB download. A stream-and-discard design keeps disk use
  under 1 GB: download one daily file, compute hourly large-buy and large-sell totals, keep the totals and the
  checksum, delete the file. DEV-022's taker ratio (all sizes) failed, so the prior is modest; the question is
  whether **large** orders differ.
- **Goals:** G1, G2, G6. Projects P02, P03.
- **Importance:** High for the whale idea. It is the direct test of it.
- **Method:** Step 1 sizes the subset with HEAD requests: the DEV-021 coins excluding BTC and ETH (the largest
  files), 2024-01 to 2026-11, capped at 40 GB transferred. Large = top 0.1% of order size per coin over the prior
  30 days (pre-registered). Signal = 7-day net large-taker buying ÷ volume, weekly rank, same bench and criteria as
  DEV-022.
- **Success:** As DEV-022 (top quintile beats universe, CI > 0, Holm, both halves, Sharpe beats universe and PB1).
- **Cost:** One worker task of about 6 to 12 h on the PC, up to 40 GB of bandwidth, under 1 GB kept, no spend.
  **Needs owner approval**, because it reverses the 2026-12-12 aggTrades deferral.

### N3. Catalyst news: exchange listing announcements event study (news)

- **Reason:** Listing announcements are the most clearly price-moving news type, and their history goes back years.
  The current RSS feed mostly reports moves after the fact. The question is whether a scanner that polls every few
  minutes can still profit after the announcement, or whether listings are better used as an exit or avoid signal.
- **Goals:** G1, G2, G4. Projects P02, P03.
- **Importance:** Medium. High if access is free.
- **Method:** Step 1 confirms free access to announcement history (Binance, Coinbase, Upbit) with exact timestamps;
  stop if paid. Event study: return from announcement +5 min, +30 min and +2 h (realistic entry delays) to +24 h and
  +7 days, versus the same-hour universe. Also measure whether the scanner's own alerts fired before the
  announcement (snapshot data, from Sep 2026). Pre-register one tradable rule.
- **Success:** Net mean > 0 at the +30 min entry with CI lower bound > 0, on at least 100 events, in both halves.
- **Cost:** One worker task, no spend, under 100 MB.

### N4. Start forward collection of liquidations and large-trade aggregates (data accumulation)

- **Reason:** Liquidation history does not exist publicly, and every week not collected is lost. Hourly aggregates
  of Binance's liquidation stream and large-trade stream cost almost nothing to store. This also gives N2 a live,
  out-of-sample period.
- **Goals:** G6, G1. Projects P02, P09.
- **Importance:** Medium. It enables tests in about three months.
- **Method:** A separate collector on the PC (not inside the scanner's scoring) that writes hourly per-coin totals:
  liquidation count and notional by side, large-taker buy and sell notional. Health check in the weekly report.
- **Success:** At least 95% hourly coverage over 8 weeks, with the disk growth measured under 50 MB per week.
- **Cost:** One worker task to build, then PC uptime. **Needs owner approval**, because it adds a running process
  on the PC. Check C: drive space first (about 41 GB free on 2026-12-16).

### N5. On-chain exchange netflow as a fourth BTC regime rule (whale, on-chain)

- **Reason:** Coins moving onto exchanges is the classic "whales preparing to sell" signal. It fits the regime
  filter family, which is where the only near-misses (R1, F1) came from.
- **Goals:** G3, G2. Projects P04, P05.
- **Importance:** Medium-low until a free daily history is confirmed.
- **Method:** Step 1 checks free daily BTC exchange netflow history back to 2019 (free vendor tiers or a free
  on-chain query service). Stop if paid. If free: rule R4 = risk-off when the 7-day netflow z-score > 2. Same
  design and criteria as DEV-023, judged against PB1.
- **Success:** DEV-023 criteria plus the DEV-025 beat rule.
- **Cost:** One worker task, no spend if step 1 passes.

### N6. Use the scanner's alerts as a volatility forecast for risk (reuse of existing data)

- **Reason:** The one thing the scanner does predict is volatility. Under P05, that may cut drawdowns, for example
  by holding less BTC on days when market-wide alerts spike.
- **Goals:** G3. Project P05.
- **Importance:** Medium-low. The scanner history is about 3 months, so this mostly sets up a forward test.
- **Method:** Pre-register a rule that cuts BTC exposure by half when the daily count of market and news alerts
  is above its trailing 90th percentile. Judge it forward against PB1, alongside DEV-027.
- **Cost:** Small, no spend.

### Not recommended now

- **X/Twitter, LunarCrush, Santiment, Nansen, Arkham, Whale Alert paid plans:** spend before any free proxy shows
  an edge. Revisit only if N1, N2 or N5 passes.
- **More work on `pre_score`, `surge_score` or V1.1 thresholds:** three studies found no direction information.
- **New 24 h-horizon trading signals:** costs have killed every one tested.
- **Google Trends:** no official API, and values are rescaled per query.

## 6. Ranked next steps for the owner

1. **Queue N1 (Wikipedia attention) now.** Free, one task, a fair test of the social idea on 10 years of data. It
   can run alongside DEV-026 and DEV-027.
2. **Decide on N2 (large-trade whale flow).** It needs your approval to download up to 40 GB that is processed and
   deleted as it goes. It is the most direct test of your whale idea.
3. **Queue N3 (listing announcements)** after N1. Its step 1 stops at no cost if the history is not free.
4. **Decide on N4 (forward liquidation and large-trade collection).** It adds a process on the PC. The sooner it
   starts, the sooner liquidations can be tested.
5. **N5 and N6 later:** N5 after a free netflow history is confirmed; N6 once DEV-027 is running.

Separately, the three DEV-025 owner questions (tax, drawdown limit, rebalance cadence) do not block research but
must be answered before any real-money decision.

## 7. Sources in this repository

`docs/dev-021-results.md`, `docs/dev-022-results.md`, `docs/dev-023-results.md`, `docs/dev-024-results.md`,
`docs/dev-025-passive-benchmark.md`, `docs/dev-017-decision-report.md`, `docs/scanner-scores-results.md`,
`docs/p03-alternative-signals-ranking.md`, `docs/dev-019-derivatives-history-inventory.md`,
`docs/social-coverage.md`, `docs/CRYPTO_SOCIAL_002.md`, `docs/SOCIAL_PROVIDERS.md`, `docs/candidate-shadow-report.md`,
`research/cradar_snapshot_002/README.md`. The ApeWisdom cooldown figure (234 of 271 scans in 24 h, about 85%) comes from
a scanner check on 2026-12-16 on the owner PC. DEV-026 correction: with `poll_seconds: 1800` and scans every ~5.5 min,
'cooldown' only means the next poll is not yet due; it is expected throttling, not missing data.
