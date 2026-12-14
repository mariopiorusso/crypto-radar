# DEV-017: Offline investment decision assistant

Builds a decision report from results the project has **already published and reviewed**. It recomputes
nothing from raw data, makes no network calls and produces no orders. Its strongest possible output is
`ELIGIBLE_FOR_OWNER_REVIEW`; it never outputs buy, sell or hold.

**Current result (snapshot 002, 14 Dec 2026): ABSTAIN.** See `docs/dev-017-decision-report.md`.

## Gate status (task note)

The task says "do not promote until DEV-016 shows prospective value". DEV-016 has **not** shown it: it closed as
NOT APPLICABLE because no hypothesis passed DEV-021 (`docs/dev-016-paper-trading-check.md`). This change therefore
adds no strategy, ledger or trading logic. It adds a tool that reads the gates and abstains while they are
unmet, plus tests showing that missing, tampered or failed evidence can only produce ABSTAIN.

## Reproduce

```powershell
# repository root; snapshot folder is only read
python -m research.decision_assistant.report --snapshot-dir C:/cradar-snap002 `
    --json data/dev-017/decision-report.json --md docs/dev-017-decision-report.md --verify-volumes
# tests (the RealSnapshot test runs only when CRADAR_SNAP002_WORKDIR is set)
python -m unittest tests.test_decision_assistant -v
```

The output has no wall-clock timestamps; the gated test regenerates the Markdown and checks it is identical to the
committed `docs/dev-017-decision-report.md`. Without `--snapshot-dir`, the scanner-scores results and the snapshot
manifest are reported as missing evidence and the report still abstains.

## Evidence (pinned by SHA-256 in `evidence.py`)

| Source | Kind | Used for |
|---|---|---|
| `docs/dev-021-test-results.json` | pre-registered test (PR-DEV020-v1) | H1, H2, H4 FAIL; H3, H5 NOT_TESTED |
| `docs/prereg/dev-020-plan.json`, `docs/prereg/scanner-scores-plan.json` | pre-registrations | integrity check |
| `C:/cradar-snap002/work/scanner_scores.json` | pre-registered test (snapshot 002) | pre_score books: FAIL |
| `research/cradar_snapshot_002/results.json` | exploratory simulation (snapshot 002) | context, costs, downside, calibration; can never pass gate G2 |
| `C:/cradar-snap002/manifest.json` | snapshot manifest (SHA-256 `489fc826...6f918`) | volume re-hash; archive `6359004f...1b52205`; cutoff 2026-12-09T16:24:31Z |
| `docs/dev-015-forward-check.md`, `docs/dev-016-paper-trading-check.md` | gate decisions (title line) | gates G4, G5 |
| `docs/candidate-shadow-report.md` (PR #20, 26 Nov baseline), `docs/coinbase-offline-research.md` (PR #21) | context | hashed and listed only; unchanged |

The repo copies of `results.json`, `direction_results.json` and `direction_followup.json` are byte-identical to the
files in `C:/cradar-snap002/work` (checked 14 Dec 2026).

## Decision rules (`decide.py`)

A candidate is eligible only if **all** of these hold: G1 evidence present, hash-verified and readable; G2 from a
pre-registered test; G3 verdict PASS; G4 DEV-015 forward check PASS; G5 DEV-016 paper trading PASS; G6 edge over the
same-time control has a 95% CI above zero; G7 net result positive at the stressed 1.0% round-trip cost.
Anything missing counts as a failure, never as a pass.

Confidence is rule-based: `none` (evidence missing, not validated or not PASS), `low` (PASS but later gates
unmet), `moderate` (all gates). It is never `high` from back-tests alone.

## Assumptions and limitations

- Cost scenarios 0.2% / 0.5% / 1.0% round trip are the source studies' assumptions, not measured fills. The
  implied gross result is `net at 0.5% + 0.5`, which is exact because the studies subtract costs linearly.
- Scanner-score figures are mean daily book returns; that study did not run a 1.0% cost case, so G7 fails for it.
- Studies are historical simulations on limited regimes (see the report's Limitations section).
- Gate decisions are parsed from the first line of the gate documents; an unrecognised title yields
  `UNPARSEABLE`, which fails the gate.
