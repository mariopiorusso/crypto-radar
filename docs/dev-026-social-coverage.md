# DEV-026 step 1: ApeWisdom coverage, last 14 days

**Data.** This worktree has no copy of the production `data/crypto_radar.db`, so the analysis
ran read-only (`mode=ro`) on the CRADAR-SNAPSHOT-002 extract (`C:/cradar-snap002/snap002.db`,
source = production DB, cutoff 2026-12-09T16:24:31Z). Window: **2026-11-25T16:24:31Z to
2026-12-09T16:24:31Z** (14 days). This run made no provider calls. The orchestrator's 24 h and 7 day figures
(29 of 66 and 90 of 335 polls partial, to 2026-12-17) come from the live DB. They show the
same mechanism and are not reproduced here.
Reproduce: `python scripts/dev026_coverage.py --db snap002.db --end 2026-12-09T16:24:31Z --json docs/dev-026-coverage.json`
([raw output](dev-026-coverage.json)).

## 'cooldown' is throttling, not missing data

`collector_runs` logs the ApeWisdom status on every scan (~5.5 min). With `poll_seconds: 1800`
the provider is only due every 30 min, so most scans log `cooldown` (3,085 of 3,727 scheduler
rows in the window, 83%). That means the poll was not yet due. It is not a failed or missing poll, and this
report counts real polls only (`attention_runs`). No code counted `cooldown` as missing:
`daily_health`/`validation_report.health` measure gaps from `attention_runs`, and
`experiment.py` already excludes `cooldown`. The one place that treated it as data loss was
prose in `docs/research-summary-2026-12.md` ("85% of polls lost to cooldown"). DEV-026
corrects it there.

## Polls per day vs 48 expected

| Day (UTC) | Real polls | With data (available/repeated) | Partial | Failed |
|---|---|---|---|---|
| 11-25 (from 16:24) | 14 | 14 | 0 | 0 |
| 11-26 | 51 | 37 | 0 | 14 |
| 11-27 | 58 | 17 | 15 | 26 |
| 11-28 | 45 | 40 | 5 | 0 |
| 11-29 | 44 | 44 | 0 | 0 |
| 11-30 | 45 | 45 | 0 | 0 |
| 12-01 | 45 | 45 | 0 | 0 |
| 12-02 | 43 | 38 | 5 | 0 |
| 12-03 | 45 | 27 | 18 | 0 |
| 12-04 | 44 | 42 | 2 | 0 |
| 12-05 | 44 | 18 | 26 | 0 |
| 12-06 | 44 | 21 | 23 | 0 |
| 12-07 | 45 | 44 | 1 | 0 |
| 12-08 | 44 | 44 | 0 | 0 |
| 12-09 (to 16:24) | 31 | 29 | 2 | 0 |
| **Total** | **642** (672 expected) | **505** | **97 (15.1%)** | **40** |

Full days have 43-45 polls rather than 48. The cause is scheduling: a poll fires at the first
scan after the 1800 s cooldown, so the median interval since 11-28 is 32.3 min (range
30.6-35.8). It is not data loss, and `poll_seconds` stays at 1800. 11-26/27 are retries after
failures (`retry_seconds` 900).

## Partial polls: cause

All 97 partial polls have the same diagnostic: `ambiguous_ticker`, `cross_page`. A ticker
already seen on page 1 reappeared on page 2 (60) or page 3 (37). Under the 24 Nov rule
(`docs/APEWISDOM_MALFORMED_20261113.md`) the collector then **discards the whole response**,
so a partial poll persists **0 rows**. Every mapped coin is missing from it, not only
the duplicated ticker. The 40 failed polls (26 Nov 19:17 to 27 Nov 12:21) are 39 of the same
duplicate reported under the old `failed/malformed` label, plus 1 connection error. So the same mechanism
explains 136 of 137 lost polls.

Nature of the collision: on 11-27, 12-02 and 12-03 the duplicate is row 0 of the last page,
which fits page-boundary drift while the ranking updates. From 12-05 to 12-06 it sits at a
stable row deep in the last page (page 3 rows 0-38 for 2 days, drifting slowly as the list
grows). That points to two ApeWisdom entries sharing one ticker, appearing whenever the
low-ranked twin is listed. Partials cluster: 62 of 97 are followed by another partial. Tickers
and names are not stored in diagnostics, so the colliding ticker cannot be named. Either way
the ticker is ambiguous, and it must be excluded, never merged.

Effect on usable history: 16 gaps over 2 h between polls *with data*, the longest **8.1 h**
(12-05 20:38 to 12-06 04:43), plus 4.5 h on 12-03 and 3.7 h on 12-05. There are **no gaps over
2 h between real polls**: the scanner and API were up throughout, and the data was discarded.

## Mapped coins

`config.yaml` maps 100 coins. In the 505 complete polls of the window:

* **43 mapped tickers appear** at least once, from always (BTC.X, ETH.X, SOL.X, XRP.X, LINK.X
  and others) down to rare (NEXO.X 3.6%, JUP.X and LIT.X 6.1%).
* **57 never appear.** Cause: **not in ApeWisdom's ranked list.** Every complete poll fetched all reported pages
  (`complete=1` means `page >= pages`), so pagination did not hide them. They
  include ARB, TAO, SUI, PEPE, ONDO, RENDER, KAS, ENA, WLD and APT, plus most stablecoins and
  RWA funds. ApeWisdom only lists tickers with recent mentions (444 distinct tickers in 14 days).
  No mapping can fix this. The coins stay unavailable (NULL, never zero), as before.
* **Mapping errors:** none found against the snapshot's market symbols. Each mapped coin's
  CoinGecko symbol history (all retained rows) was checked: `pearl-2` was `prl` until 10-20
  (PRL.X never seen either), and no other coin changed symbol. One **unverified lead**:
  `the-open-network` is mapped to `GRAM.X` (its current market symbol) and GRAM.X never
  appears, while `TON.X` appears in 293 retained polls since 11-21. Stored rows hold no
  provider name or ID, and `TON` is also an English word, so this is not changed (repo
  policy in `docs/social-coverage.md`: candidate tickers are leads, not mappings). Check the
  provider's `name` field for TON.X before mapping it.
* **Page limit:** complete runs used 1-3 pages, and on 12-06/07 the last page held 85-91 rows
  (291 of the 300 rows that `max_pages: 3` allows). One more page of listings would have
  made every poll incomplete (`partial`, unused by consumers). This was not hit, but it was
  within 3% of the limit.

## Gaps fixed (step 2)

1. **Cross-page ambiguous ticker.** New `ambiguous_ticker_policy` (`discard_run` default =
   unchanged legacy behaviour; `config.yaml` sets `exclude_ticker`). Under `exclude_ticker` every copy of
   a ticker seen on more than one page is dropped (never merged or picked). All other rows of
   the fully paginated response are kept, and the run is `available`/`repeated`, `complete=1`.
   The `error` column holds a bounded note (`category: ambiguous_excluded`, counts of excluded
   tickers and of excluded *mapped* tickers, first page/page/row). It holds no ticker text.
   Same-page duplicates and invalid counts still fail the run. Expected effect on the 14-day
   window: 136 of 137 lost polls would have kept data, and the 16 data gaps over 2 h would be 0.
2. **Page headroom.** `max_pages` 3 to 5. Requests still stop at the provider's reported page
   count, so the extra pages cost nothing until the list exceeds 300 rows.

## Forward test (steps 3-5)

* Plan: [`docs/prereg/dev-026-plan.json`](prereg/dev-026-plan.json), committed on its own
  before the evaluator existed, before any forward data was read. SHA-256 (CRLF normalised to LF)
  `457731d3a87195c94c29bf0ba7a668cb618390491031a8e20f6683df538ce308`, recorded in
  `docs/prereg/dev-026-plan.sha256` and hard-coded in the evaluator.
* Evaluator: `scripts/dev026_evaluate.py`. It verifies the hash, reads only data received
  before each Monday 00:00 UTC decision, and opens the DB read-only. It refuses a judging run
  before 2027-02-15. `--dry-run` never computes a verdict, never writes `docs/`, and refuses any
  window ending after the earliest possible forward start.
* Dry run on snapshot-002 pre-window history (Mondays 2026-11-16 to 2026-12-07, 3 weeks;
  output in `data/dev026/`, not committed). This only exercises the pipeline and says nothing
  about the hypothesis. S1 had 20/17/15 eligible coins and held 3-4 coins a week. Net results:
  S1 -23.0%, S2 -22.2%, EW basket -16.2%, PB1 -28.9% (market_observations fallback, since no
  Binance daily files are offline). The point-in-time check passed on all 22 reads.
* Judging run: a separate follow-up task on or after 2027-02-15, using
  `python scripts/dev026_evaluate.py --db <read-only DB> --download-binance`.

Not changed: `poll_seconds` (1800; no evidence the provider updates faster, and terms are
unconfirmed), the 57 absent coins, and the TON.X lead. The scanner was not restarted. The
fix takes effect when the owner restarts it.
