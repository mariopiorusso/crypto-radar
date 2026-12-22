"""One-off (2026-12-22): return DEV-029 and DEV-027 to the queue after the 19 Dec usage limit, add DEV-032 (N5) and DEV-033 (N6).

Run on the PC:  C:\\crypto-radar\\.venv\\Scripts\\python.exe queue_n5_n6.py [--dry-run]
One md5-guarded save. Stops without writing if any row is not in the expected state.
"""
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

WORKER = Path(r"C:\crypto-radar-worker")
sys.path[:0] = [str(WORKER / "orchestration_worker"), str(WORKER)]
import claude_worker as cw  # noqa: E402

NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
SRC = "https://github.com/mariopiorusso/crypto-radar/blob/main/docs/research-summary-2026-12.md"
NOTE = ("Start only when READY; follow current WorkerProtocol. Queued 2026-12-22 under the owner's standing authorization to queue "
        "tasks. The worker run times out after about 100 minutes: keep the run small, commit early, save outputs incrementally.")
GUARD = ("Offline research and analysis code only; no trading execution, order placement, exchange keys, real capital, spending, "
         "deployment, scanner, scoring, alert or snapshot-workflow changes. Files only under docs/, research/, scripts/, tests/; "
         "downloads go to gitignored data/. No lookahead: every signal uses only data available before the decision time. Write the "
         "pre-registered plan JSON first, commit it and record its SHA-256 BEFORE any test-period evaluation; no rule changes after "
         "that. Free, keyless public sources only; never pay or sign up for anything. Use a generic User-Agent with no personal "
         "details. Do not create scheduled tasks. Submit a focused PR; no merge without approval.")
CM = "https://raw.githubusercontent.com/coinmetrics/data/master/csv/btc.csv"

TASKS = [
    dict(
        task=dict(task_id="DEV-032", queue_order=280, priority="P2", status="BACKLOG", depends_on_task_ids="DEV-031:ANY",
                  title="N5: BTC exchange netflow as a regime rule (R4), pre-registered test 2023-2026"),
        spec=dict(
            objective=("Test, with a pre-registered plan, whether unusually large net BTC inflow to exchanges is a useful risk-off "
                       "signal: hold BTC, move to cash when the 7-day exchange netflow z-score is above 2, judged against BTC hold."),
            context_evidence=("Reason: coins moving onto exchanges is the classic 'whales preparing to sell' signal, and the regime-filter "
                              "family is where the only near-misses came from (R1, F1). Access checked 2026-12-22: the free, keyless Coin "
                              "Metrics community file " + CM + " (2.4 MB) has daily FlowInExNtv and FlowOutExNtv from 2011-04-24 to "
                              "2026-05-23 with no missing days; that file was not updated after 2026-05-24. Known weakness: exchange "
                              "address labels are revised later, so the history is not point-in-time. Goals G3, G2; projects P04, P05. "
                              "Importance: medium. Cost: one small worker run, no spend, under 20 MB. Research summary §5 N5: " + SRC),
            worker_instructions=(
                "1. Confirm access, record the file's SHA-256 and its stated licence and terms. Check whether the keyless Coin Metrics "
                "community API serves the same metrics after 2026-05-23; if not, the test ends on 2026-05-23. Do not look at any "
                "relation between flows and returns yet.\n"
                "2. Write docs/prereg/dev-032-plan.json and commit it with its SHA-256 before any evaluation. Rule R4: netflow = "
                "FlowInExNtv - FlowOutExNtv; 7-day sum; z-score against the previous 365 daily values of that sum; risk-off (cash) when "
                "z > 2, else hold BTC; minimum stay 7 days; decision daily at 00:00 UTC using flow data of day t-2 or earlier (one full "
                "day of publication lag). Development 2019-01 to 2022-12, test 2023-01 to the last available flow date, forward "
                "holdout 2026-12 to 2027-02 only if the source still updates. Costs 0.2% per switch (also 0.5%). Reuse the DEV-023 code, "
                "criteria C1-C5 (docs/prereg/dev-023-plan.json) and the DEV-025 beat rule. This is one test, but report the Holm "
                "correction across R1-R4 as well, because it is the fourth rule tried on the same period.\n"
                "3. Pre-register one robustness check for label revisions: repeat with a 7-day extra lag. A PASS that disappears with the "
                "extra lag is reported as INCONCLUSIVE.\n"
                "4. Run development once to check the code, the test once. Write docs/dev-032-results.md and JSON: plan hash, data hash, "
                "verdict, per-year table, number of risk-off spells, what happened in each, and the not-point-in-time caveat stated "
                "plainly. If there are fewer than 5 risk-off spells in the test, the verdict cannot be PASS. End with a ranked next-step "
                "proposal."),
            guardrails=GUARD + " Transfer <= 50 MB.",
            required_deliverable=("docs/prereg/dev-032-plan.json + SHA-256 committed first; analysis script(s); docs/dev-032-results.md and "
                                  "results JSON; tests; focused PR.")),
        acceptance=[
            "Source, licence, SHA-256 and usable date range recorded; plan JSON with rule R4, lags, splits, costs and verbatim pass/fail committed with SHA-256 before any evaluation.",
            "Flow data used only with the pre-registered lag; development run once, test run once; costs 0.2% and 0.5% reported.",
            "Verdict against the DEV-023 criteria and the DEV-025 beat rule, with per-year table, spell list, Holm across R1-R4, the extra-lag check and the label-revision caveat.",
            "Free keyless data only; no trading, keys or scanner changes; tests pass; focused PR ending with a ranked next-step proposal.",
        ]),
    dict(
        task=dict(task_id="DEV-033", queue_order=290, priority="P3", status="BACKLOG", depends_on_task_ids="DEV-032:ANY",
                  title="N6: scanner alert count as a volatility forecast and BTC risk-sizing rule, pre-registered forward test"),
        spec=dict(
            objective=("Check whether the scanner's daily alert count forecasts next-day market volatility beyond what recent volatility "
                       "already tells us, and pre-register a forward test of halving BTC exposure on high-alert days."),
            context_evidence=("Reason: across every study the scanner's alerts predicted volatility, not direction. Volatility is only useful "
                              "for risk, so this is the one test of whether the scanner adds value there. The scanner history is about three "
                              "months (Sep to Dec 2026), far too short for a financial verdict, so history is descriptive and the verdict is "
                              "forward. Goal G3; project P05. Importance: medium-low. Cost: one small worker run, no spend. "
                              "Research summary §5 N6: " + SRC),
            worker_instructions=(
                "1. Use the snapshot-002 extract if it is available read-only (CRADAR_SNAP002_WORKDIR); if it is not, raise a blocking "
                "clarification. Count market and news alerts per UTC day; document outages so that a quiet day and a scanner-down day "
                "are not confused.\n"
                "2. Write docs/prereg/dev-033-plan.json and commit it with its SHA-256 before relating alerts to volatility or returns. "
                "Descriptive part: does the alert count of day t-1 improve a forecast of day t realised volatility (BTC, and the "
                "equal-weight top-50) over a baseline of 1-, 7- and 30-day realised volatility? Measure out-of-sample error on the last "
                "third of days, with a block-bootstrap interval. Forward rule: hold 50% BTC instead of 100% on day t when the alert count "
                "of day t-1 is above its trailing 60-day 90th percentile; cost 0.2% per unit traded (also 0.5%).\n"
                "3. Forward criteria, fixed now: at least 26 weeks of data after the plan is committed; PASS if Sharpe is above BTC hold and "
                "maximum drawdown is at least 10% shallower, and the rule also beats the same rule driven by trailing 7-day realised "
                "volatility instead of alerts. Without that last comparison the scanner adds nothing over a free price-based rule.\n"
                "4. If the descriptive part shows no improvement over the volatility baseline, say so and recommend dropping the forward "
                "test rather than running it.\n"
                "5. Add an evaluator script that takes a later snapshot extract and refuses to run if the plan hash differs; test it in "
                "dry-run mode. Write docs/dev-033-results.md and JSON. Document the evaluation command and date; do not schedule it. End "
                "with a ranked next-step proposal."),
            guardrails=GUARD + " Read the snapshot data only; never modify or commit it.",
            required_deliverable=("docs/prereg/dev-033-plan.json + SHA-256 committed first; analysis and evaluator scripts; "
                                  "docs/dev-033-results.md and JSON; tests; focused PR.")),
        acceptance=[
            "Plan JSON (alert count definition, outage handling, volatility baseline, forward rule, verbatim pass/fail) committed with SHA-256 before alerts were related to volatility or returns.",
            "Descriptive result: out-of-sample volatility forecast error with and without alert counts, with an interval, clearly labelled as about three months of history.",
            "Forward evaluator refuses a changed plan and has a dry-run test; evaluation date and command documented; or a clear recommendation to drop the forward test.",
            "No scanner, alert, trading or key changes; snapshot data not committed; tests pass; focused PR ending with a ranked next-step proposal.",
        ]),
]


def append(sheet, table_name, values):
    row = max([r for r in range(2, sheet.max_row + 1) if cw.text(sheet.cell(r, 1).value)] or [1]) + 1
    cw.write_row(sheet, row, values)
    table = sheet.tables[table_name]
    start, end = table.ref.split(":")
    if int(re.sub(r"\D", "", end)) < row:
        table.ref = start + ":" + re.sub(r"\d+", str(row), end)
        if table.autoFilter is not None:
            table.autoFilter.ref = table.ref
    return row


def apply(q):
    tasks = {cw.text(t["task_id"]): t for t in q.tasks}
    clash = [t["task"]["task_id"] for t in TASKS if t["task"]["task_id"] in tasks]
    if clash:
        sys.exit("Task ids already exist: " + ", ".join(clash) + "; nothing written")
    for tid, status in (("DEV-029", "READY"), ("DEV-027", "BACKLOG")):
        t = tasks[tid]
        if cw.text(t["status"]) != "BLOCKED" or not cw.text(t["last_error"]).startswith("Transient"):
            sys.exit(tid + " is " + cw.text(t["status"]) + ", not BLOCKED by the usage limit; nothing written")
        # Attempts stay as a record; max_attempts goes up so the lost runs don't count.
        cw.write_row(q.workbook["Tasks"], t["_row"], {
            "status": status, "assigned_to": None, "claimed_at_utc": None, "lease_until_utc": None, "started_at_utc": None,
            "heartbeat_at_utc": None, "finished_at_utc": None, "max_attempts": cw.as_int(t["attempt_count"]) + 2,
            "last_error": "Re-queued 2026-12-22 after: " + cw.text(t["last_error"])[:400], "updated_at_utc": NOW})
    for t in TASKS:
        tid = t["task"]["task_id"]
        append(q.workbook["Tasks"], "CryptoRadarTasks",
               dict(t["task"], assigned_to=None, attempt_count=0, max_attempts=2, repo_url=cw.REPO_URL, base_branch="main",
                    task_spec_id=tid, created_at_utc=NOW, updated_at_utc=NOW))
        append(q.workbook["TaskSpecs"], "CryptoRadarTaskSpecs", dict(t["spec"], task_spec_id=tid, source_url=SRC, notes_for_worker=NOTE))
        for i, criterion in enumerate(t["acceptance"], 1):
            append(q.workbook["Acceptance"], "CryptoRadarAcceptance",
                   dict(task_id=tid, criterion_id="AC-%02d" % i, criterion=criterion, review_status="NOT_CHECKED"))


def main():
    from dotenv import load_dotenv
    from crypto_radar.drive_report import DriveClient
    load_dotenv(r"C:\crypto-radar\.env")
    with DriveClient() as client:
        book = cw.Workbook(client)
        q = book.fetch()
        apply(q)
        if "--dry-run" in sys.argv:
            print("dry run: not saved")
            return
        q = book.save(q, "requeue DEV-029/027, queue DEV-032/033")
        print("saved; worker now decides:", cw.decide(q))
        for t in q.tasks:
            if cw.text(t["task_id"]) >= "DEV-027":
                print(*(cw.text(t[k]) for k in ("task_id", "status", "priority", "depends_on_task_ids", "attempt_count", "max_attempts")))


if __name__ == "__main__":
    main()
