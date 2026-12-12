# DEV-015: Forward check on post-freeze data: NOT APPLICABLE

**Decision, 12 December 2026:** DEV-015 does **not** proceed. Instruction 1 says to apply the forward check
"only to a hypothesis that passed DEV-021; if none passed, report not applicable". **No hypothesis passed
DEV-021.** So this change freezes no strategy, pre-registers no forward window, starts no clock and runs no
bench. No data was downloaded, no network call was made, and no file under `C:/cradar-snap002` was read for
results. No scanner, scoring, alert, trading, deployment or snapshot-workflow file changed. Nothing proceeds to
paper trading.

## Inputs checked

| Source | Version read |
|---|---|
| DEV-021 results | `docs/dev-021-results.md` and `docs/dev-021-test-results.json` (main `e9d0dca`, merged PR #37). SHA-256 of the results JSON as committed: `2c1598a8a9ead399107ad950a31f872ec31ed2c85fffc954cfcff76b85e11f6b` |
| DEV-020 plan | `docs/prereg/dev-020-plan.json`, SHA-256 `0b952856032646bc0ca6313bbcf2e7bc53e6c28655bf9f9fe15e7a26d8cbf6bb` (recomputed; matches `docs/prereg/dev-020-plan.sha256`) |
| DEV-013 bench | Not invoked: there is no passed strategy to run it on |

`python -m research.derivatives_test.audit` was re-run on this branch. It re-derives every criterion, the Holm
step-down and each verdict from the committed results and reported `"problems": [], "ok": true`.

## DEV-021 verdicts (PR-DEV020-v1, test period run once)

| Hypothesis | Verdict in results JSON | Report label | Eligible for DEV-015? |
|---|---|---|---|
| H1 `H1_funding_neg_extreme` | `FAIL` | FAIL | No |
| H2 `H2_oi_price_up` | `FAIL` | FAIL | No |
| H3 `H3_large_taker_buy` | `NOT_TESTED` | DEFERRED (owner, 2026-12-12: aggTrades not approved) | No |
| H4 `H4_top3_72h_gainer` (avoid filter) | `FAIL` | FAIL | No |
| H5 `H5_flow_and_position` | `NOT_TESTED` | DEFERRED (needs H3 data) | No |

Holm (m = 5, α = 0.025 one-sided) made no hypothesis significant. All three tested hypotheses lost to cash and
to BTC buy-and-hold on the test period, and all had negative net per trade even at 0.2% cost. A DEFERRED
hypothesis is not a PASS, so it does not qualify either.

## Acceptance criteria

- **AC-01 (protocol frozen and hashed before the window starts):** not applicable. There is no passed strategy
  to freeze. Writing a forward protocol for a FAIL hypothesis would amount to re-testing it on new data, which
  PR-DEV020-v1 does not allow and this task does not ask for.
- **AC-02 (report on post-freeze data with PASS/FAIL):** not applicable. No window was opened, so there is no
  end-of-window report.
- **AC-03 (focused PR, guardrails respected):** this PR adds only this document. Offline, no production
  change, no orders, no spending.

## What would reopen DEV-015

A hypothesis with a DEV-021-style **PASS** under a pre-registered plan, for example:

- H3/H5 tested under PR-DEV020-v1 after the owner approves the aggTrades download (the owner's rule is to
  revisit them only if H1/H2/H4 showed edge after costs, which they did not); or
- a new pre-registered plan version (DEV-020 v2 or a new task) whose test-period run passes.

Then DEV-015 starts from instruction 2: freeze the passed strategy byte-for-byte (code commit, plan hash,
parameters, cost model, universe), and pre-register a forward window starting strictly after the freeze
timestamp. The window lasts at least 6 weeks or 150 trades, whichever ends later, and uses that plan's pass
criteria (C1–C6 or the hypothesis-specific variants). Hash and commit the protocol before the window opens.
Run the DEV-013 bench once at the end, on post-freeze rows only.
