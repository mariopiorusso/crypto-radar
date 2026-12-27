"""One-off (2026-12-27): queue DEV-038, the BTC/ETH allocation table (DEV-025 follow-up FU-1).

Run on the PC:  C:\\crypto-radar\\.venv\\Scripts\\python.exe queue_dev038.py [--dry-run]
One md5-guarded save. Adds one task only; stops without writing if DEV-038 exists or DEV-037 is not DONE.
"""
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

WORKER = Path(r"C:\crypto-radar-worker")
sys.path[:0] = [str(WORKER / "orchestration_worker"), str(WORKER)]
import claude_worker as cw  # noqa: E402

NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
DOCS = "https://github.com/mariopiorusso/crypto-radar/blob/main/docs/"
SRC = DOCS + "research-summary-2027-01.md"
NOTE = ("Start only when READY; follow current WorkerProtocol. Queued 2026-12-27 under the owner's standing authorization to queue "
        "tasks. The worker run times out after about 100 minutes: keep the run small, commit early, save outputs incrementally.")
GUARD = ("Offline research and analysis code only; no trading execution, order placement, exchange keys, real capital, spending, "
         "deployment, scanner, scoring, alert or snapshot-workflow changes. Files only under docs/, research/, scripts/, tests/; "
         "downloads go to gitignored data/. No lookahead: every signal uses only data available before the decision time. Write the "
         "pre-registered plan JSON first, commit it and record its SHA-256 BEFORE any test-period evaluation; no rule changes after "
         "that. Free, keyless public sources only; never pay or sign up for anything. Use a generic User-Agent with no personal "
         "details. Do not create scheduled tasks. Write tests with unittest (pytest is not installed). Submit a focused PR; no merge without approval.")

TASKS = [
    dict(
        task=dict(task_id="DEV-038", queue_order=340, priority="P2", status="READY", depends_on_task_ids=None,
                  title="BTC and ETH allocation table: drawdown, cost and tax for the passive mixes (DEV-025 FU-1)"),
        spec=dict(
            objective=("Compute the passive allocation figures DEV-025 left open, so the owner can compare BTC alone with BTC/ETH mixes at a "
                       "given drawdown limit, after costs and under three tax cases. Descriptive only: not a strategy test and not a "
                       "recommendation of a weight."),
            context_evidence=("Reason: the DEV-037 review found 0 passes in 23 pre-registered rules and ranks this first, because the open "
                              "decision with the most value is how much to hold, not when to trade. DEV-037 covers BTC/cash only, without ETH "
                              "or tax. Goals G3, G4; projects P05, P06. Importance: high. Cost: one small worker run, no spend. Sources: " + SRC
                              + " (sections 4 and 6), " + DOCS + "dev-025-passive-benchmark.md and " + DOCS +
                              "benchmarks/passive-default-v1.json"),
            worker_instructions=(
                "1. Data: the BTCUSDT and ETHUSDT daily files DEV-024 already verified. Look for them in earlier worker workspaces, read-only; "
                "if they are gone, download the same files again from data.binance.vision to gitignored data/. Check every file against "
                "docs/dev-024-file-checksums.csv and stop with a blocking clarification on any mismatch.\n"
                "2. Write docs/prereg/dev-038-plan.json and commit it with its SHA-256 before computing any figure. Take definitions, cost "
                "(0.15% per side), tax cases a/b/c with the 26% placeholder rate, metrics and the three historical windows unchanged from "
                "docs/benchmarks/passive-default-v1.json. Do not edit that file.\n"
                "3. Table A: P1, P2-N, P2-Q, P2-T, P3-N, P3-Q, P3-T, P4 (on P1) and P5.\n"
                "4. Table B: crypto share 10% to 100% in steps of 10, the rest in cash at 0%, with the crypto part split BTC/ETH 100/0, 70/30 "
                "and 50/50, monthly rebalance as in DEV-037. No other mixes.\n"
                "5. For both tables and each window: CAGR for tax cases a, b and c, volatility, Sharpe, worst drawdown with dates, worst 12 "
                "months, turnover and actions per year. For each split and window, give the largest crypto share whose worst drawdown stayed "
                "within 20%, 30% and 40%. Compare ETH with BTC-only at a similar worst drawdown, not only at the same share.\n"
                "6. Confirm the peak and trough dates of BTC's 2018 and 2021-22 drawdowns (FU-2). Check that the P1 figures reproduce the "
                "DEV-025 ones and explain any difference.\n"
                "7. Write docs/benchmarks/dev-038-allocation.md and JSON, opening with the answer in plain language. State that these are "
                "simulations, that future drawdowns can be deeper, that ETH history is short, and that the tax rate is a placeholder. Keep "
                "the tax rate a parameter so the owner's real rules can be applied later. End with a ranked next-step proposal."),
            guardrails=GUARD + " No signal or timing test beyond the P4 reference variant. Transfer <= 20 MB.",
            required_deliverable=("docs/prereg/dev-038-plan.json + SHA-256 committed first; small runner; docs/benchmarks/dev-038-allocation.md "
                                  "and results JSON; unittest tests; focused PR.")),
        acceptance=[
            "Input files match the DEV-024 checksums; plan JSON committed with SHA-256 before any figure was computed; passive-default-v1.json unchanged.",
            "Tables A and B complete for all three historical windows and tax cases a, b and c, with drawdown dates, worst 12 months and turnover.",
            "Largest crypto share within 20%, 30% and 40% drawdown given per split and window, ETH compared with BTC-only at similar drawdown, with the caveats.",
            "P1 figures reconciled with DEV-025 and DEV-024; unittest tests pass; no recommendation of a weight; focused PR ending with a ranked next-step proposal.",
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
    status = cw.text(tasks["DEV-037"]["status"])
    if status != "DONE":
        sys.exit("DEV-037 is " + status + ", not DONE; nothing written")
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
        q = book.save(q, "queue DEV-038")
        print("saved; worker now decides:", cw.decide(q))
        for t in q.tasks:
            if cw.text(t["task_id"]) >= "DEV-036":
                print(*(cw.text(t[k]) for k in ("task_id", "status", "priority", "depends_on_task_ids", "attempt_count", "max_attempts")))


if __name__ == "__main__":
    main()
