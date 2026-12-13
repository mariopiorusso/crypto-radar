# DEV-016: Paper trading: NOT APPLICABLE (gate not met)

**Decision, 12 December 2026:** DEV-016 does **not** proceed. The task note says "PAUSED 2026-12-10: do not
promote until DEV-015 passes". DEV-015 is merged (PR #38), but as **NOT APPLICABLE**, not as a pass: no
hypothesis passed DEV-021, so no strategy was frozen and no forward window was opened
(`docs/dev-015-forward-check.md`: "Nothing proceeds to paper trading"). ROADMAP V3 also allows paper trading
"only after predictive evidence warrants it". There is no such evidence.

So this change adds **no paper ledger code, no replay run and no prospective evaluation window**. Simulating
fills for a strategy that failed its pre-registered test would be a re-test of a FAIL on new terms, which
PR-DEV020-v1 does not allow. Building a ledger with no strategy to feed it would produce untested-in-context
machinery and invite exactly that re-test.

No data was downloaded, no network call was made, and no file under `C:/cradar-snap002`
(CRADAR-SNAPSHOT-002, 9 December 2026) was read for results: with no strategy there is nothing to replay, so
the snapshot's cutoff, hashes and findings were not needed and are not claimed here. The 26 November baseline
and PR #20/#21 evidence are untouched. No scanner, scoring, alert, trading, deployment or snapshot-workflow
file changed.

## Inputs checked

| Source | Version read |
|---|---|
| DEV-015 decision | `docs/dev-015-forward-check.md` (main `4e17489`, merged PR #38): NOT APPLICABLE |
| DEV-021 results | `docs/dev-021-test-results.json`, SHA-256 `2c1598a8a9ead399107ad950a31f872ec31ed2c85fffc954cfcff76b85e11f6b` (recomputed; matches DEV-015's record) |
| DEV-020 plan | `docs/prereg/dev-020-plan.json`, SHA-256 `0b952856032646bc0ca6313bbcf2e7bc53e6c28655bf9f9fe15e7a26d8cbf6bb` (recomputed; matches `dev-020-plan.sha256`) |
| DEV-021 audit | `python -m research.derivatives_test.audit` re-run on this branch: `"problems": [], "ok": true` |

DEV-021 verdicts: H1, H2, H4 **FAIL** (none significant after Holm, all negative net per trade even at 0.2%
cost, all behind cash and BTC buy-and-hold); H3, H5 **DEFERRED** (not a pass).

## Acceptance criteria

- **AC-01 (tested paper ledger and prospective evaluation plan; no real orders or live activation):** not
  applicable; the gate is not met. No orders, no activation. The plan below is the requirement set for when the
  gate opens, not an activated plan. The required ledger is **not delivered**, so closing DEV-016 as not
  applicable needs the owner's acceptance; until then AC-01 is unmet, not passed.
- **AC-02 (provenance, assumptions, limitations, reproducible results):** inputs and hashes are listed above
  and reproducible with `sha256sum` and the audit command. There are no paper-trading results to report.
- **AC-03 (deterministic tests pass; focused PR; guardrails respected):** this PR adds only this document.
  Tests run on this branch on 12 December 2026:
  `python -m unittest tests.test_derivatives_audit tests.test_derivatives_test tests.test_derivatives_prereg tests.test_validation_bench`:
  Ran 72 tests in 232.8s, OK. These are existing research tests; this PR adds no new code or tests.
  Offline only, no production change, no spending.

## What would reopen DEV-016

1. A hypothesis passes a pre-registered test (DEV-021-style PASS), **and**
2. DEV-015 freezes it and its post-freeze forward window ends with a **PASS**.

Then DEV-016 starts, still offline and still requiring separate owner approval for any prospective activation.
Requirements for that ledger, carried over from the task and ROADMAP V3:

- **Inputs:** the frozen strategy (code commit, plan hash, parameters) and only data timestamped at or before
  each decision time; the replay feeds bars in time order and the ledger rejects any signal or price newer than
  the simulated clock (no lookahead).
- **Fills:** next-bar fills, never the signal bar's close; taker fee plus half-spread plus size-dependent
  slippage tied to recorded volume; partial or rejected fills above a volume-participation cap; a latency delay;
  injected execution failures.
- **Costs:** the frozen plan's cost model as the base case, with the DEV-021 cost sweep (up to at least 0.2%
  round trip) as stress cases.
- **Risk limits (deterministic):** no leverage, per-position and gross exposure caps, max concurrent
  positions, daily loss and max-drawdown stops that halt new entries, kill switch.
- **Monitoring:** append-only ledger (orders, fills, cash, positions, P&L, limit breaches) with a hash chain;
  daily equity, drawdown, turnover, cost share and divergence from the DEV-015 forward results.
- **Tests:** deterministic fixture tests for each fill rule, each limit, the lookahead guard and the ledger
  invariants (cash + positions = equity; no negative cash).
- **Prospective evaluation:** pre-registered and hashed before it starts; at least the DEV-015 window length;
  pass/fail criteria fixed in advance; no real orders at any stage.
