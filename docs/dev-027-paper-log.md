# DEV-027 paper log: F1 and R1, judged 2027-03-29

Paper only: no orders, no exchange account or keys, no real capital. Not investment advice.

## Pre-registration
- Plan: `docs/prereg/dev-027-plan.json` (PR-DEV027-v1), committed in 41e6f25 on 2026-12-22.
  Its SHA-256 `fe430e465ea8aedfe99c0dcfefbf549d29e0a8e8b7ae3dd6dcaa021c966f490b` was recorded in f634636,
  before any forward week was evaluated and before the logger existed.
- It cites the source plans by hash: DEV-024 `467acc0d…a009` (F1), DEV-023 `40ecf09a…983b` (R1),
  DEV-025 benchmark `a0a24eb0…7dce7f` (hash of this checkout's CRLF bytes; the git blob is LF, `9eeb8a93…`).
  Both scripts verify all four digests and refuse to run on a mismatch.
- F1 and R1 are copied verbatim. The only adaptation is the cadence the task asked for: R1 (daily in DEV-023)
  is evaluated on Mondays, with the same G30 < 0 condition, the 7-day minimum stay and the same costs.
  The DEV-023 daily-path state is logged for information.
- Primary criterion (operational, PASS/FAIL): every logged decision is reproduced exactly by an independent
  point-in-time recomputation. Fresh data is recomputed with the DEV-024/DEV-023 code, and each decision is
  also recomputed from the inputs in its row. The hash chain must be intact, and at least 10 of the
  13 judged Mondays must be logged; otherwise the result is INCONCLUSIVE.
- Secondary criterion: descriptive only. It reports net return, max drawdown, weeks in cash and switches at
  0.2% and 0.5% per switch, against PB1 (DEV-025) and BTC hold. 13 weeks is too short for a Sharpe verdict,
  so none is made. The DEV-023/DEV-024 holdouts (2026-12 to 2027-02) are reported alongside.

## First logged decision (run 2026-12-22, shakedown row)
The plan was committed on Tuesday 2026-12-22, so the first forward Monday is 2026-12-28. The first run
recorded the most recent completed Monday, 2026-12-21, as a `shakedown` row. It is checked for
reproduction but excluded from the financial metrics.

| decision time | strategy | decision | inputs |
|---|---|---|---|
| 2026-12-21 00:00 UTC | F1 | OFF (cash) | BTC close 46,442.97 < SMA200 68,867.70 (200 closes, 0 forward-filled) |
| 2026-12-21 00:00 UTC | R1 | OFF (cash) | G30 = S(12-20)/S(11-20) - 1 = -1.26% < 0; previous weekly state OFF; DEV-023 daily path OFF |

The evaluator's dry run (2026-12-22) reproduced both rows from fresh point-in-time data and from the
logged inputs (2/2), with identical input hashes.

## Commands (follow-up runs for the orchestrator; no scheduled task was created)
Weekly, every Monday from 2026-12-28 to 2027-03-29, after that Monday's daily BTC candle file is
published (e.g. Monday 06:00 UTC or later):

    python scripts/dev027_paper_log.py
    git add research/dev027/paper_log.csv && git commit -m "DEV-027: paper log <YYYY-MM-DD>"

A missed week can still be logged later. It stays point-in-time but is flagged `late=true`.
The logger stops without writing if the Sunday candle is not yet published.

Judging, once, on 2027-03-29 (after the 2027-03-28 candle is published):

    python scripts/dev027_paper_log.py
    python scripts/dev027_evaluate.py

This writes `docs/dev-027-results.md` and `docs/dev-027-results.json`. It refuses to run before
2027-03-29 and refuses to overwrite existing results without `--force-rerun`; if that flag is used,
the results record it.

Dry run (any date; writes only to `data/dev027/dry_run/`):

    python scripts/dev027_evaluate.py --dry-run [--window-start YYYY-MM-DD --window-end YYYY-MM-DD]

Tests: `python -m pytest tests/test_dev027_paper_log.py` (or `python -m unittest tests.test_dev027_paper_log`).
