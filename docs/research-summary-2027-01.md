# CryptoRadar research review, January 2027: evidence so far, what to stop, BTC exposure by drawdown limit

**Date:** 2026-12-27 (DEV-037). Research memo plus one descriptive table. No trading, keys, capital, spending,
deployment, or scanner/scoring/alert/snapshot change. Not investment advice.
**Previous summary:** `docs/research-summary-2026-12.md` (2026-12-18, covers everything up to DEV-025).

## 0. The answer in six lines

1. **Recommendation: change direction.** Stop running new historical signal tests. Spend the next weeks on two
   things: the forward results already scheduled (Feb–Mar 2027), and the practical allocation question (how much
   BTC, at what cost and tax). Section 6 lists the next tasks.
2. **23 pre-registered rules were tested on history since DEV-021. 0 passed.** Chance alone would produce about
   1.2 false passes at p < 0.05. The only significant p-value was R4 (netflow, p = 0.0095), and that is about what
   chance predicts. R4 also failed the drawdown and per-year criteria, and its edge vanished with 7 more days of lag.
3. **Every figure is a historical simulation.** No paper trading has been judged yet, and no real money was used.
   **Realised profit or loss: none.**
4. **The failures have a common pattern.** Costs eat small gross edges. BTC overlays that cut drawdown do it by
   holding less BTC, not through timing. Order-flow, attention and listing signals had the wrong sign before costs.
5. **A drawdown limit is mostly a choice of BTC weight.** With monthly rebalancing on 2010–2026 history, only a
   **10% BTC** mix stayed within 30% or 40% drawdown, and **no mix** stayed within 20%. On 2017–2026 alone the
   answer is 10% for a 20% limit and 20% for 30% or 40%. **Future drawdowns can be deeper** (§4).
6. **Still pending:** DEV-026 (social, 2027-02-15), DEV-027 paper log (2027-03-29), the DEV-028 collector's 8-week
   check, and five history holdouts (from 2027-03-02). None of the holdouts can reverse a FAIL. **None of the five
   holdout runners can produce a result yet**: each one stops and asks for its evaluation code to be written (§5).

## 1. Results since DEV-021

Every rule was pre-registered with a hashed plan and run once on its test period. "Net" means after the
decision cost stated in the source.

### 1a. Historical simulations (backtests; not realised profit)

| # | Task (PR) | Rule | Test window | Verdict | Net result at decision cost | Why it failed | Source |
|---|---|---|---|---|---|---|---|
| 1 | DEV-021 (37) | H1 funding ≤ −0.05% → long 24 h | 2025-07..2026-11 | FAIL | −0.45%/trade at 0.5%; edge vs random coin +0.12% [−0.06, +0.31] | Small gross edge, wiped out by the 0.5% cost on 24 h turnover; first half ≤ 0 | `docs/dev-021-results.md` |
| 2 | DEV-021 | H2 OI +10% and price +3% → long 24 h | same | FAIL | −0.50%/trade; edge +0.17% [−0.05, +0.40] | Same as H1; second half ≤ 0 | same |
| 3 | DEV-021 | H4 avoid top-3 72 h gainers | 2025-07..2026-09 | FAIL | edge +0.13%: wrong sign (gainers did slightly *better*) | The "don't chase" pattern from the snapshot study did not hold | same |
| 4 | DEV-022 (42) | S1 weekly funding rank | 2025-07..2026-11 | FAIL | +0.66%/wk vs universe [−0.38, +1.58]; Holm p 0.31 | Not significant; second half negative | `docs/dev-022-results.md` |
| 5 | DEV-022 | S2 taker buy/sell ratio rank | same | FAIL | +0.31%/wk [−0.96, +1.54]; Holm p 0.60 | Not significant; second half negative | same |
| 6 | DEV-022 | S3 OI minus price rank | same | FAIL | +1.09%/wk [−0.15, +2.82]; Holm p 0.21 | Not significant; first half negative; deeper drawdown | same |
| 7 | DEV-022 | S4 top-trader long/short change | same | FAIL | −0.47%/wk | Wrong sign | same |
| 8 | DEV-023 (43) | R1 stablecoin growth → BTC/cash | 2023-01..2026-11 | FAIL | +195% vs hold +260%; Sharpe 0.92 vs 0.94; max DD −33% vs −53% | Cut the drawdown but missed most of the 2023 rally; Sharpe better in only 2 of 4 years | `docs/dev-023-results.md` |
| 9 | DEV-023 | R2 crowded funding → cash | same | FAIL | +154%; Sharpe 0.78; max DD −53% | Fired at euphoria, not before crashes | same |
| 10 | DEV-023 | R3 extreme greed → cash | same | FAIL | +276%; Sharpe 0.98; max DD −53% | Held BTC through every large fall; 1 of 4 years | same |
| 11 | DEV-024 (47) | M1 weekly altcoin momentum | 2022-01..2026-11 | FAIL | CAGR −65%/yr; max DD −99% | Liquid altcoins lost about 97% against BTC | `docs/dev-024-results.md` |
| 12 | DEV-024 | M2 weekly reversal | same | FAIL | CAGR −72%/yr | Same | same |
| 13 | DEV-024 | F1 BTC 200-day trend → cash | same | FAIL | +92% vs hold +27%; Sharpe 0.55 vs 0.34; DD −41% vs −67% | The whole gain comes from sitting out 2022; Sharpe better in 1 of 5 years | same |
| 14 | DEV-024 | M1F momentum while F1 is on | same | FAIL | CAGR −38%/yr | As M1 | same |
| 15 | DEV-029 (53) | Wikipedia: long the quiet quintile | 2022-01..2026-11 | FAIL | −0.40%/wk vs mapped basket [−0.99, +0.17] | Wrong sign; both halves negative | `docs/dev-029-results.md` |
| 16 | DEV-029 | Wikipedia: drop the loud quintile | same | FAIL | −0.10%/wk vs unfiltered; better in 0 of 5 years | Wrong sign | same |
| 17 | DEV-030 (55) | Binance margin-listing announcement: buy at +30 min, sell at +24 h | 2022-01..2026-11, 168 events | FAIL | −1.06% per event vs control [−2.44, +0.48] | The price move happens before +5 min; both halves negative | `docs/dev-030-results.md` |
| 18 | DEV-031 (tested in DEV-034, PR 59) | Whale flow: weekly rank by large-taker net buying | 2025-03..2026-11 | FAIL | −0.49%/wk at 0.5%; gross −0.20%/wk | Wrong sign even before costs; repeats DEV-022 S2 | `docs/dev-031-results.md` |
| 19 | DEV-032 (57) | R4 exchange netflow z > 2 → cash | 2023-01..2026-11 | FAIL | +351% vs +260%; Sharpe 1.07 vs 0.94; p 0.0095 (Holm R1–R4 0.038); DD −47% vs −53% | Drawdown cut 11% (25% needed); 2024 and 2025 checks failed; with lag 9, p = 0.40. Flow labels are revised after the fact, so the history is not point-in-time | `docs/dev-032-results.md` |
| 20 | DEV-033 (58) | Scanner alert count as a BTC volatility forecast | 21 test days, 2026-11..12 | FAIL (descriptive) | Forecast error 21% **worse** with alerts [+0.03, +0.19] | Realised volatility already holds the information | `docs/dev-033-results.md` |
| 21 | DEV-035 (60) | C1 funding carry, always on | 2023-01..2026-11 | FAIL | −0.09%/yr over the T-bill rate [−1.16, +1.18] | Idle margin earns nothing; funding fell below the bill rate from 2025 | `docs/dev-035-results.md` |
| 22 | DEV-035 | C2 funding carry above bill + 3 pp | same | FAIL | +0.60%/yr over bill [−0.32, +1.77]; Holm p 0.25 | Not significant; second half negative | same |
| 23 | DEV-036 (61) | Volatility-scaled BTC exposure | 2012-07..2016-12; replicated on 2017-01..2026-11 | FAIL in both | Sharpe 1.58 vs constant mix 1.72 (p 0.79); replication 0.88 vs 0.95 | Cuts exposure in rallies and reacts late to crashes. Its shallower drawdown comes from holding less BTC | `docs/dev-036-results.md` |

### 1b. Benchmarks, data and forward tests (no verdict yet; realised profit: none)

| Task (PR) | What | Status | Net figure | Source |
|---|---|---|---|---|
| DEV-025 (48) | Passive yardstick: PB1 = 100% BTC hold, PB2 = BTC/ETH 70/30 threshold | Defined; follow-up FU-1 (the mixes' figures) not computed | PB1 test 2022–26: +26.7% (CAGR 4.9%), DD −66.7% (simulated) | `docs/dev-025-passive-benchmark.md` |
| DEV-026 (50) | ApeWisdom data fix + forward test of social ranks S1/S2 | Forward test running; judged **2027-02-15** | none yet | `docs/dev-026-social-coverage.md` |
| DEV-027 (54) | Weekly paper log of F1 and R1 | Logging from 2026-12-28; judged **2027-03-29**. The primary criterion is reproducibility, not profit | none yet (paper, no money) | `docs/dev-027-paper-log.md` |
| DEV-028 (51) | Forward collector: liquidations + taker-flow aggregates | Running on the owner PC; 8-week reliability check pending | data only | `docs/dev-028-flow-collector.md` |
| History holdouts (DEV-022/023/024/029/032) | 2026-12..2027-02 | PENDING; informative only, because every history verdict is FAIL | none yet | per results docs |

## 2. How many tests, and how many passes chance would produce (AC-02)

Each rule is counted once, on the window where its verdict was decided. Overlapping calendar windows are grouped.

| Window (test period) | Rules tested | Passes | Expected false passes at p < 0.05 (0.05 × rules) | Chance of ≥ 1 false pass (1 − 0.95ⁿ) |
|---|---|---|---|---|
| 2025-03/07..2026-11, altcoin derivatives and flow (DEV-021 ×3, DEV-022 ×4, DEV-031 ×1) | 8 | 0 | 0.40 | 34% |
| 2023-01..2026-11, BTC/ETH regime and carry (DEV-023 ×3, DEV-032 ×1, DEV-035 ×2) | 6 | 0 | 0.30 | 26% |
| 2022-01..2026-11, weekly spot, attention, listings (DEV-024 ×4, DEV-029 ×2, DEV-030 ×1) | 7 | 0 | 0.35 | 30% |
| 2012-07..2016-12, BTC (DEV-036 deciding run; replicated 2017–26) | 1 | 0 | 0.05 | 5% |
| 2026-11-18..12-08, scanner (DEV-033) | 1 | 0 | 0.05 | 5% |
| **Total since DEV-021** | **23** | **0** | **1.15** | **69%** |

What this means:
- **One raw p < 0.05 at the decision cost appeared: R4 at 0.0095.** About one such hit (1.15) is what 23
  tests with no real edge would produce. That alone makes R4 weak evidence. Holm across the four BTC regime
  rules (p = 0.038) controls only that family, not the 23 tests.
- The pass bars were stricter than p < 0.05 alone (both halves, years, drawdown, PB1), so the true chance rate of
  a full PASS is lower than 5% per rule. Zero passes is therefore what a world without exploitable edges in these
  data would look like. It does not prove edges cannot exist elsewhere.
- The windows overlap heavily in 2025–2026, a falling market (BTC about −45% from mid-2025). The tests are not
  independent, so the counts are approximate.
- Before DEV-021 there were about 25 more rules, from the snapshot-002 studies, the scanner scores and the candidate
  shadow (previous summary §1). None passed either. Counting them gives about 48 rules in total, 2.4 expected false
  passes, and 0 passes.

## 3. What the evidence says, by research line

| Line | Tests | Recommendation | Reason |
|---|---|---|---|
| Scanner alerts and scores as **direction** signals | Snapshot-002 study, scanner scores, candidate shadow | **Stop** | Three studies: alerts mark volatility, not direction |
| Scanner alerts as a **volatility** forecast (N6) | DEV-033 | **Stop**; do not run the 2027-06-28 forward evaluator | Adds nothing beyond realised volatility; made the forecast worse |
| 24 h derivatives event signals (funding, OI) | DEV-021 | **Stop** | Small gross edges cannot cover a 0.5% round trip |
| Weekly derivatives ranks | DEV-022 | **Stop**; holdout is informative only | Not significant, unstable halves |
| Whale flow, exchange side (aggTrades large takers) | DEV-031 | **Stop** | Wrong sign before costs; repeats DEV-022 |
| Whale flow, on-chain netflow (R4) | DEV-032 | **Stop** on history. **Wait** for the holdout's label-revision measurement | Near-miss whose edge lasted only days. The data is not point-in-time, so no historical result can be trusted. Reopen only with a point-in-time archive and a fresh forward window |
| BTC timing overlays (R1–R3, F1, volatility scaling) | DEV-023, -024, -036 | **Stop** new overlays. **Wait** for the DEV-027 paper log | Each lowered drawdown by holding less BTC, which a constant lower weight does without rule risk (§4) |
| Altcoin momentum/reversal baskets | DEV-024 | **Stop** | Liquid altcoins lost about 97% against BTC |
| Wikipedia attention | DEV-029 | **Stop** | Wrong sign; an attention-momentum idea would be post hoc |
| Listing announcements | DEV-030 | **Stop** | The move is priced in before a realistic entry |
| Funding carry | DEV-035 | **Stop** at these settings. **Wait** for an owner answer on perpetual access before any forward variant | No excess over T-bills; liquidation risk |
| Social (ApeWisdom) | DEV-026 | **Wait** until 2027-02-15 | Only a forward test is possible |
| Liquidations | DEV-028 data | **Wait** for the 8-week reliability check, then consider one forward plan | No public history exists |
| **Passive allocation, cost and tax (P05/P06)** | DEV-025, this task | **Continue** | This is where the evidence can change an owner decision: BTC weight, PB1 vs PB2, tax case |

## 4. BTC exposure by drawdown limit (AC-03): descriptive, not a strategy

**Method.** Plan `docs/prereg/dev-037-plan.json` (PR-DEV037-v1). SHA-256
`23724f9acc9fc73b66f083f4efa64022048049921abb7c7bf8f3e91fb72d08e1`. The plan was committed in `b4a9e19`
before any figure was computed. A fraction *w* of NAV is held in BTC and the rest in cash at 0%. The mix is
rebalanced to *w* at every month-end close. It enters at the close before the window and exits at the last close.
Each buy or sell costs 0.2% of the amount traded. Prices: Coin Metrics community `PriceUSD` (keyless, CC BY-NC 4.0).
This is the series DEV-036 used, the longest BTC history in the repository's tasks. It has 6,006 days
(2010-07-18..2026-12-26) and no missing days in either window. The file is gitignored, with SHA-256
`b853d6b0…5aa9`. Output: `docs/dev-037-exposure.json`. Code: `research/exposure_mix/`.

- **Worst drawdown:** the deepest peak-to-trough fall of the daily NAV.
- **Worst 12 months:** the worst 365-day NAV change in the window.
- **Turnover:** traded amount ÷ average NAV, per year.

### 4a. Full history 2010-08-01..2026-11-30 (pre-registered primary)

| BTC weight | CAGR | Worst drawdown | Worst 12 months | Annual vol | Turnover/yr |
|---|---|---|---|---|---|
| 10% | 15.4% | −25.6% | −17.5% | 11% | 0.21 |
| 20% | 30.4% | −43.3% | −30.5% | 21% | 0.33 |
| 30% | 45.1% | −56.2% | −40.7% | 30% | 0.41 |
| 40% | 59.4% | −66.0% | −49.6% | 39% | 0.46 |
| 50% | 73.2% | −73.5% | −57.7% | 47% | 0.48 |
| 60% | 86.5% | −79.3% | −64.7% | 55% | 0.47 |
| 70% | 99.1% | −83.9% | −70.6% | 63% | 0.43 |
| 80% | 110.8% | −87.6% | −75.7% | 72% | 0.37 |
| 90% | 121.5% | −90.5% | −80.1% | 80% | 0.28 |
| 100% | 131.1% | −92.7% | −83.7% | 88% | 0.16 |

Every worst drawdown in this window is the 2011 crash (peak 2011-06-08, trough 2011-11-18).

### 4b. 2017-01-01..2026-11-30 (liquid-exchange era; same as the DEV-036 replication window)

| BTC weight | CAGR | Worst drawdown | Worst 12 months | Annual vol | Turnover/yr |
|---|---|---|---|---|---|
| 10% | 6.6% | −15.7% | −15.7% | 7% | 0.19 |
| 20% | 13.1% | −28.9% | −28.9% | 14% | 0.32 |
| 30% | 19.3% | −40.1% | −40.0% | 21% | 0.41 |
| 40% | 25.2% | −49.6% | −49.6% | 27% | 0.46 |
| 50% | 30.8% | −57.8% | −57.7% | 34% | 0.48 |
| 60% | 36.0% | −64.7% | −64.7% | 41% | 0.47 |
| 70% | 40.7% | −70.7% | −70.6% | 47% | 0.44 |
| 80% | 44.8% | −75.8% | −75.7% | 54% | 0.37 |
| 90% | 48.5% | −80.1% | −80.1% | 61% | 0.28 |
| 100% | 51.4% | −83.8% | −83.7% | 67% | 0.16 |

Every worst drawdown in this window is the 2018 bear market (2017-12-16 → 2018-12-15). The 100% row matches
DEV-036's BTC hold drawdown (−83.8%).

### 4c. Largest mix whose worst drawdown stayed within the limit

| Drawdown limit | Full history 2010–2026 | 2017–2026 |
|---|---|---|
| 20% | **none** (even 10% fell 25.6%) | 10% |
| 30% | **10%** | 20% |
| 40% | **10%** | 20% (30% missed by 0.1 pt: −40.1%) |

**How to read it:**
- **Future drawdowns can be deeper than any of these.** Past worst cases are not limits. The 30% mix fell 40.1%
  in 2018 and 56.2% in 2011. A new crash, an exchange failure or a long bear market could go further.
- Monthly rebalancing **deepens** drawdowns in long declines, because each month-end buys more BTC as it falls.
  In 2011 a 10% mix fell 25.6%, not the 9.3% that a buy-and-hold 10% position would have lost.
- The 2010–2016 prices come from thin, fragile exchanges (DEV-036 caveat). The 2017–2026 table is the more
  realistic of the two. The full history is the harsher stress case.
- CAGR is high in every row because the window includes BTC's early growth. It says nothing about future returns.
- This table answers the DEV-025 owner question "acceptable max drawdown" in terms of BTC weight. It does not
  recommend a weight, and it ignores tax, ETH, and costs other than 0.2% per trade.

## 5. Pending forward checks (AC-04): not run or scheduled by this task

| Check | Earliest date | Command | What it can change | Note |
|---|---|---|---|---|
| DEV-026 social forward test (S1/S2 vs EW and PB1) | **2027-02-15** | `python scripts/dev026_evaluate.py --db <read-only DB> --download-binance` | The only live social verdict | Needs the owner's scanner restart with the DEV-026 ApeWisdom fix (`exclude_ticker`); confirm it happened, otherwise the forward data still has the discarded polls |
| DEV-028 collector reliability (8 weeks) | 8 weeks after install. The install date is the first `start` row in `C:\crypto-radar-data\dev028\gaps.csv`; the 2026-12-21 outage means about mid-Feb 2027 | `C:\crypto-radar\.venv\Scripts\python.exe -B scripts\dev028_health.py --out C:\crypto-radar-data\dev028` | Whether liquidation data can be used by a later plan | The 24 h outage on 2026-12-21 counts as missing hours |
| DEV-022 holdout | 2027-03-02 | `python -m research.derivatives_ranks.run holdout` | Nothing (history FAIL) | **The runner stops and asks for the holdout files and evaluation; that code is not written** |
| DEV-023 holdout (R1–R3) | 2027-03-01 | `python -m research.regime_filter.run --period holdout` | Nothing (history FAIL) | Runner raises "implement the holdout evaluation per plan" |
| DEV-024 holdout (M1, M2, F1, M1F) | about 2027-03-01 (when Binance publishes the 2027-02 monthly files) | `python -m research.slow_strategies.run --period holdout` | Nothing (history FAIL) | Runner stops with "download 2026-12..2027-02 and evaluate per plan" |
| DEV-032 holdout (R4) + label-revision check | 2027-03-01 | `python -m research.netflow_regime.run --period holdout` | Nothing (history FAIL), but it measures revisions to the netflow labels | Runner raises "implement the holdout evaluation per plan" |
| DEV-029 holdout (Wikipedia) | 2027-03-01 | none yet: `research.wiki_attention.run` has only `in_sample` and `test` periods | Nothing (history FAIL) | Needs code |
| DEV-027 paper log, weekly | every Monday 2026-12-28..2027-03-29, after the Sunday candle | `python scripts/dev027_paper_log.py`, then commit `research/dev027/paper_log.csv` | — | Missed weeks can be logged later, flagged `late` |
| DEV-027 judging | **2027-03-29** | `python scripts/dev027_paper_log.py` then `python scripts/dev027_evaluate.py` | PASS/FAIL on reproducibility; F1/R1 money figures descriptive | It also reports the DEV-023/024 holdouts alongside |
| DEV-031 C6 | — | none | Nothing | DEV-034 recommended closing it administratively. This review agrees |
| DEV-033 forward | 2027-06-28 | `python scripts/dev033_evaluate.py <snapshot_workdir> --out docs/dev-033-forward-results.json` | Low value | Recommended to drop (§3) |

## 6. Recommendation and the next ranked tasks

**Overall: change direction, and pause new signal tests until the forward results arrive.**

The free, keyless data tested so far shows no exploitable edge after costs: scanner, derivatives, order flow,
on-chain flow, attention, listings and carry. Outperforming PB1 (G2) with these sources looks unlikely, and
another historical test on the 2022–2026 windows would add multiple-testing risk faster than evidence. The
decisions with the most value now concern capital preservation and allocation (G3, P05): how much BTC fits the
owner's drawdown limit, BTC alone or with ETH, and at what tax and cost. The forward tests already running answer
the remaining open signal questions at no extra cost.

**Owner input that unlocks the most (no worker cost):** answer the three open DEV-025 questions: maximum
drawdown limit (use §4), tax jurisdiction and rules, and rebalance cadence.

Ranked by mission value per cost. None is queued by this task.

| Rank | Task | Reason | Goal / project | Success criterion | Cost |
|---|---|---|---|---|---|
| 1 | **DEV-025 FU-1: compute the passive candidates.** BTC/ETH mixes (PB2 and the others) with the §4 method plus tax cases a/b/c, on the already-verified DEV-024 Binance files. Add BTC/ETH rows to the exposure table | It turns §4 into a full allocation menu and settles whether ETH helps or hurts drawdown at a given risk. It is the evidence the owner needs before any real-money decision | G3, G4; P05, P06 | A reproducible table (CAGR, worst drawdown, worst 12 months, turnover, after-tax CAGR for a/b/c) for PB1, PB2 and the P2/P3 variants on both standard windows, with tests; no plan change after the hash | One small worker run, no spend, no download (files exist) |
| 2 | **DEV-026 judging run** | Already pre-registered. It is the only live test of the social idea | G1, G6; P03 | The plan's verdict is produced once, with the plan hash verified | Tiny; queue on or after 2027-02-15. First confirm the scanner restart with the fix |
| 3 | **Holdout batch:** write the missing holdout evaluators under the frozen plans for DEV-022/023/024/029/032 and run each once. Include R4's label-revision comparison | Closes the open loops honestly in one task instead of five. The R4 revision measurement is the one piece of new information | G6; P09 | Each holdout reported once with PB1 alongside. No plan edited (hashes verified). Revision size of the 2023–2026 netflow rows reported | One worker run after 2027-03-02, under 250 MB download, no spend |
| 4 | **DEV-028 health check, then at most one forward liquidation plan** | Liquidations are the one data source with no history, so the forward window is the only test. Pre-register only if coverage is at least 95% | G1, G6; P02, P09 | Health check reports coverage and disk growth. If it passes, a hashed plan whose test window starts after the plan date | Tiny (health) + one small plan task |
| 5 | **DEV-027 judging** (and weekly logging until then) | Confirms the paper process works end to end before any real-money discussion | G4, G5; P05 | The plan's reproducibility verdict on 2027-03-29 | Tiny |

**Not recommended:** any new historical signal test on the 2022–2026 windows; variants of failed rules (other
thresholds, sign-flipped whale flow, attention momentum on spent data, re-tuned carry); paid data sources; the
DEV-033 forward run; expanding the aggTrades universe.

## 7. Files

- `docs/research-summary-2027-01.md`: this review.
- `docs/prereg/dev-037-plan.json`, `docs/prereg/dev-037-plan.sha256`: exposure-table plan.
- `docs/dev-037-exposure.json`: exposure results, both windows, all metrics.
- `research/exposure_mix/` (`core.py`, `run.py`): `python -m research.exposure_mix.run --fetch` (about 3 MB to
  gitignored `data/dev037/`), then `python -m research.exposure_mix.run`.
- `tests/test_dev037_exposure_mix.py`: synthetic tests plus a gated real-data recomputation.
