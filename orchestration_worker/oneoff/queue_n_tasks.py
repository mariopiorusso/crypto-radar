"""One-off: queue research tasks DEV-028..DEV-031 (N4, N1, N3, N2 from docs/research-summary-2026-12.md).

Run on the PC:  C:\\crypto-radar\\.venv\\Scripts\\python.exe queue_n_tasks.py [--dry-run]
Uses the worker's own md5-guarded Drive save. Refuses if any of the task ids already exist.
Queued under the owner's standing authorization to queue research tasks; the owner delegated the N1-N6 sequence.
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
NOTE = ("Start only when READY; follow current WorkerProtocol. Queued 2026-12-19 under the owner's standing authorization "
        "to queue tasks; the owner delegated the order of N1-N6 (research summary, PR 49). Sequence: DEV-028 (N4) and "
        "DEV-029 (N1) now, DEV-030 (N3) after DEV-029, DEV-031 (N2) last; N5/N6 not queued until earlier results. "
        "The worker run times out after 100 minutes: keep the run small, commit early and save outputs incrementally.")
COMMON_RESEARCH = ("Offline research and analysis code only; no trading execution, order placement, exchange keys, real capital, "
                   "spending, deployment, scanner, scoring, alert or snapshot-workflow changes. Files only under docs/, research/, "
                   "scripts/, tests/; downloads go to gitignored data/. No lookahead: every signal uses only data available before "
                   "the decision time. Write the pre-registered plan JSON first, commit it and record its SHA-256 BEFORE any "
                   "test-period evaluation; no rule changes after that. Free, keyless public sources only; never pay or sign up "
                   "for anything; if a source needs payment or a key, stop and say so. Use a generic User-Agent with no personal "
                   "details. Submit a focused PR; no merge without approval.")

TASKS = [
    dict(
        task=dict(task_id="DEV-028", queue_order=240, priority="P1", status="READY", depends_on_task_ids=None,
                  title="N4: build a forward collector for Binance liquidations and large-trade hourly aggregates (code + install script; not installed)"),
        spec=dict(
            objective=("Build a small, separate collector that records, from Binance USD-M public websocket streams, hourly per-coin "
                       "aggregates of liquidations and of large taker trades, so that liquidation and whale-flow signals that have no "
                       "public history can be tested forward. Deliver the code, tests and an install script; do NOT install or start it."),
            context_evidence=("Reason: no public USD-M liquidation history exists (DEV-019), so every week not collected is evidence lost; "
                              "it also gives N2 (DEV-031) a live out-of-sample period. Goals G6, G1; projects P02, P09. Importance: medium, "
                              "it enables tests in about three months. Cost: one worker run now, then PC uptime and under 50 MB/week of disk; "
                              "no spend. Disk: C: had about 41 GB free on 2026-12-16. Research summary §5 N4: " + SRC),
            worker_instructions=(
                "1. Read docs/research-summary-2026-12.md §4-5 and docs/dev-019-derivatives-history-inventory.md. Check the current Binance "
                "USD-M websocket docs (WebFetch) for the all-market liquidation stream (!forceOrder@arr) and the aggTrade stream, their "
                "limits (connection lifetime, streams per connection, the liquidation stream's one-order-per-symbol-per-second snapshot) "
                "and record them in the doc.\n"
                "2. Universe: the USDT perpetuals in the DEV-021 manifest (docs/dev-021-data-manifest.json), frozen as a list in "
                "research/dev028/universe.json; new listings are not added automatically.\n"
                "3. Add scripts/dev028_flow_collector.py: one long-running process, independent of the scanner. For each coin and UTC hour "
                "write one row: liquidation count and notional by side; taker buy and sell notional and trade count (all sizes); and, by "
                "side, counts and notional in fixed log-spaced notional buckets (for example 4 per decade from 1,000 USDT up) so that any "
                "later 'large trade' threshold, including a per-coin top-0.1% rule, can be computed. Also record per hour the seconds "
                "connected and the number of messages, so coverage can be measured. Append-only daily CSV files under an output folder "
                "outside the repo (default C:/crypto-radar-data/dev028, configurable), never rewrite closed hours. Reconnect with backoff "
                "and before Binance's 24 h disconnect; log gaps. Disk guard: stop writing and log an error if free space on the output "
                "drive falls below 5 GB. Use the standard library and packages already in the repo requirements where possible; if a new "
                "dependency is unavoidable, add it to requirements with a short justification.\n"
                "4. Add scripts/dev028_health.py: reads the output and prints, for the last 7 days, hourly coverage per coin, missing hours, "
                "disk used and growth per week. Exit code non-zero if coverage < 95% or growth > 50 MB/week.\n"
                "5. Add scripts/install_dev028_collector.ps1 that registers a Windows scheduled task 'Crypto Radar - Flow Collector' "
                "(start at logon and at boot, restart on failure, no admin rights if possible, uses C:/crypto-radar/.venv) and an "
                "uninstall/disable command. Do NOT run it and do not create any scheduled task: the owner installs it.\n"
                "6. Unit tests for the hourly aggregation, bucket assignment, gap accounting and disk guard using recorded sample "
                "messages (no network in tests). Then run the collector live for about 10 minutes to a temporary folder and report "
                "the rows written, message rate and projected MB/week.\n"
                "7. Write docs/dev-028-flow-collector.md: what is collected and why, stream limits, schema, how to install, check health "
                "and disable, projected disk use, and the pre-registered operational success criterion below. No financial claims."),
            guardrails=("Data collection code only: read-only public market-data streams, no API keys, no orders, no trading, no real "
                        "capital, no spending. Do not modify the scanner, its scoring, alerts, snapshot workflow or the weekly report task. "
                        "Do not install, register or start any scheduled task or background process; the 10-minute test run must end "
                        "before the worker run ends. Files only under docs/, research/, scripts/, tests/ (and requirements if a dependency "
                        "is unavoidable). Submit a focused PR; no merge without approval."),
            required_deliverable=("scripts/dev028_flow_collector.py, scripts/dev028_health.py, scripts/install_dev028_collector.ps1, "
                                  "research/dev028/universe.json, tests, docs/dev-028-flow-collector.md with the 10-minute live run "
                                  "results and projected disk use; focused PR."),
        ),
        acceptance=[
            "Collector writes append-only hourly per-coin rows (liquidations by side; taker buy/sell notional and counts; log-spaced notional buckets by side; seconds connected and message counts) outside the repo, reconnects, logs gaps and stops below 5 GB free disk.",
            "Unit tests cover aggregation, buckets, gap accounting and the disk guard without network; tests pass.",
            "A ~10-minute live run is reported with rows written and projected MB/week; install script provided but NOT run; no scheduled task created.",
            "Doc states the pre-registered operational criterion: >= 95% hourly coverage per coin over 8 weeks after install and disk growth < 50 MB/week; no scanner, trading or key changes; focused PR.",
        ]),
    dict(
        task=dict(task_id="DEV-029", queue_order=250, priority="P1", status="READY", depends_on_task_ids=None,
                  title="N1: Wikipedia attention as a weekly rank and avoid filter, pre-registered test 2022-2026"),
        spec=dict(
            objective=("Test, with a pre-registered plan, whether crowd attention measured by Wikipedia pageviews predicts weekly "
                       "returns of the DEV-024 top-50 universe after costs, as (a) a long rank on quiet coins and (b) an avoid filter "
                       "on the equal-weight basket."),
            context_evidence=("Reason: the owner's idea is that news, social and whale data catch moves early. Wikipedia pageviews are the "
                              "only free, keyless attention source with ~10 years of daily history, so the social idea can be tested now "
                              "instead of waiting months. Planned in P03 (#3) but never run. Goals G1, G3, G6; projects P03, P05. "
                              "Importance: medium-high, cheapest fair test of 'attention moves price'. Cost: one worker run, no spend, "
                              "under 50 MB. Reuse the DEV-022/DEV-024 weekly bench and the DEV-024 universe rules "
                              "(docs/prereg/dev-024-plan.json). Benchmarks: equal-weight universe and PB1 from DEV-025 "
                              "(docs/benchmarks/passive-default-v1.json). Research summary §5 N1: " + SRC),
            worker_instructions=(
                "1. Step 1 access: confirm the Wikimedia pageviews REST API (per-article, daily, user agent, en.wikipedia) works without a "
                "key and from which date it has data. Stop with a blocking clarification if it does not.\n"
                "2. Write docs/prereg/dev-029-plan.json and commit it with its SHA-256 BEFORE downloading any pageviews: coin-to-article "
                "mapping rule and the frozen mapping table (made from article titles only, never from pageview or return data; unmapped "
                "coins excluded and counted); signal = 7-day pageviews / prior 28-day mean, using data up to day t-1 only; weekly "
                "rebalance Monday 00:00 UTC; universe = DEV-024 top-50 rule; in-sample 2018-01 to 2021-12, test 2022-01 to 2026-11, "
                "forward holdout 2026-12 to 2027-02 (reported later); costs 0.5% round trip (0.2% and 1.0% also reported).\n"
                "3. Two pre-registered uses, judged on the test period at 0.5% cost: (a) long the bottom quintile of attention change "
                "(quiet coins) vs the equal-weight mapped universe; PASS if the weekly spread is > 0 with bootstrap 95% CI lower bound "
                "> 0, Holm-adjusted p < 0.05 across the tests in the plan, and positive in both chronological halves. (b) avoid filter: "
                "drop the top quintile of attention change from the equal-weight basket; PASS if the filtered basket's Sharpe is higher "
                "than the unfiltered basket with no deeper max drawdown, in at least 3 of the 5 test years. Minimum coverage: if fewer "
                "than 15 mapped coins per week on average in the test period, the result is INCONCLUSIVE, not PASS.\n"
                "4. Also report each use against PB1 with the DEV-025 beat rule; a PASS that does not also beat PB1 is a filter "
                "candidate only, not a strategy.\n"
                "5. Run in-sample once to check the code, then the test period once. Write docs/dev-029-results.md and JSON with the "
                "plan hash, coverage, results at all three costs, per-year table, and a plain verdict (PASS / FAIL / INCONCLUSIVE) "
                "for each use. End with a ranked next-step proposal."),
            guardrails=COMMON_RESEARCH,
            required_deliverable=("docs/prereg/dev-029-plan.json + SHA-256 committed first; analysis script(s) under scripts/ or research/; "
                                  "docs/dev-029-results.md and results JSON; tests; focused PR."),
        ),
        acceptance=[
            "Plan JSON with frozen coin-to-article mapping, signal, splits, costs and verbatim pass/fail committed with SHA-256 before any pageviews were downloaded.",
            "Pageviews use only data up to t-1; universe follows the DEV-024 rule; costs 0.2/0.5/1.0% reported; in-sample run once, test once.",
            "Verdict per use (PASS/FAIL/INCONCLUSIVE) against the pre-registered criteria, with coverage, per-year table and the DEV-025 PB1 comparison.",
            "Free keyless data only; no trading, keys or scanner changes; tests pass; focused PR ending with a ranked next-step proposal.",
        ]),
    dict(
        task=dict(task_id="DEV-030", queue_order=260, priority="P2", status="BACKLOG", depends_on_task_ids="DEV-029:ANY",
                  title="N3: exchange listing-announcement event study (can a few-minutes-late entry still profit?)"),
        spec=dict(
            objective=("Measure, with a pre-registered event study, whether coins move after exchange listing announcements in a way a "
                       "scanner polling every few minutes could still profit from after costs, or whether listings are better used as an "
                       "exit or avoid signal."),
            context_evidence=("Reason: listing announcements are the most clearly price-moving news type, with years of history, while the "
                              "scanner's RSS news mostly reports moves after the fact (snapshot-002 study). Goals G1, G2, G4; projects P02, "
                              "P03. Importance: medium, high if access is free. Cost: one worker run, no spend, under 100 MB. Price data: "
                              "Binance spot 1-minute klines from data.binance.vision (free, keyless). Sequenced after DEV-029 by the "
                              "orchestrator; it does not use DEV-029 results. Research summary §5 N3: " + SRC),
            worker_instructions=(
                "1. Step 1 access: check whether free, keyless announcement history with timestamps to the minute exists for Binance "
                "(new listings, futures and margin additions), Upbit and Coinbase. Record what you checked. If no source gives at least "
                "two years of minute-timestamped history for free, stop and report; do not scrape anything that needs login or breaks "
                "a site's terms.\n"
                "2. Events: announcements for coins that already trade on Binance spot USDT at announcement time (so a pre- and "
                "post-announcement price exists). Exclude stablecoins and leveraged tokens. Freeze the event list and its source hashes "
                "before computing any return.\n"
                "3. Write docs/prereg/dev-030-plan.json and commit it with SHA-256 before computing returns: entries at announcement "
                "+5 min, +30 min and +2 h; exits at +24 h and +7 days; control = same-hour equal-weight return of the Binance spot top-50 "
                "universe (DEV-024 rule); costs 0.5% round trip (0.2% and 1.0% reported). One tradable rule pre-registered: buy at "
                "+30 min, sell at +24 h. PASS if its net mean excess return > 0 with bootstrap 95% CI lower bound > 0, on at least 100 "
                "events, positive in both chronological halves. Also report the post-announcement drift by exchange and whether it "
                "reverses after 7 days (avoid/exit use, descriptive).\n"
                "4. Descriptive only: whether the scanner's own alerts fired before the announcement, using the snapshot-002 data if it is "
                "available to you read-only; skip and say so if not.\n"
                "5. Write docs/dev-030-results.md and JSON with the plan hash, event counts by source, results at all costs, and a plain "
                "verdict. End with a ranked next-step proposal."),
            guardrails=COMMON_RESEARCH,
            required_deliverable=("docs/dev-030-step1-access.md (or a section of the results) on sources; docs/prereg/dev-030-plan.json + "
                                  "SHA-256 committed first; analysis script(s); docs/dev-030-results.md and JSON; tests; focused PR."),
        ),
        acceptance=[
            "Step 1 records which announcement sources were checked and whether >= 2 years of free minute-timestamped history exists; stops cleanly if not.",
            "Event list frozen and plan JSON (entries, exits, control, costs, verbatim pass/fail) committed with SHA-256 before any return was computed.",
            "Verdict on the +30 min / +24 h rule against the pre-registered criteria (>= 100 events, CI > 0, both halves), plus descriptive drift by exchange and 7-day reversal.",
            "Free keyless data only; no trading, keys or scanner changes; tests pass; focused PR ending with a ranked next-step proposal.",
        ]),
    dict(
        task=dict(task_id="DEV-031", queue_order=270, priority="P2", status="BACKLOG", depends_on_task_ids="DEV-030:ANY",
                  title="N2: whale flow from large taker orders on a sized-down aggTrades set (stream-and-delete, disk guard, <= 40 GB transfer)"),
        spec=dict(
            objective=("Test, with a pre-registered weekly rank, whether net buying by LARGE taker orders (exchange-side 'whale' flow) "
                       "predicts weekly returns after costs, using Binance USD-M aggTrades processed one file at a time and deleted, so "
                       "that almost nothing is kept on disk."),
            context_evidence=("Reason: large taker orders are the only whale signal with multi-year free history across the coins traded; "
                              "DEV-021 H3 was deferred only because the full aggTrades set is 152 GB. DEV-022's all-size taker ratio FAILED, "
                              "so the prior is modest; the question is whether large orders differ. Goals G1, G2, G6; projects P02, P03. "
                              "Importance: high for the owner's whale idea, it is the direct test. Cost: one worker run, up to 40 GB of "
                              "bandwidth, under 1 GB kept, no spend. Disk: C: had about 41 GB free on 2026-12-16, so the disk guard below is "
                              "mandatory. Bench and criteria as DEV-022 (docs/dev-022-results.md, docs/prereg/dev-022-plan.json). "
                              "Research summary §5 N2: " + SRC),
            worker_instructions=(
                "1. Disk guard (mandatory, before anything else and before every download): measure free space on the drive holding "
                "data/; if it is below 25 GB, stop cleanly, keep what is aggregated and report. Never hold more than one raw file at a "
                "time; delete each zip and its extract right after aggregation and after recording its size and SHA-256 against the "
                "published .CHECKSUM. Count transferred bytes and stop at 40 GB.\n"
                "2. Step 1 sizing (HEAD requests only): DEV-021 USDT perpetuals excluding BTC and ETH, 2024-01 to 2026-11, daily aggTrades. "
                "Time 3 sample files end to end (download, parse, aggregate, delete). Choose and pre-register a subset (coins, months) whose "
                "projected transfer is <= 40 GB and whose projected processing fits in 70 minutes of this run, chosen only from sizes and "
                "listing dates, never from returns. If that subset would be under 20 coins or under 12 months, stop and raise a blocking "
                "clarification proposing a split into a resumable collection task and a separate test task.\n"
                "3. Write docs/prereg/dev-031-plan.json and commit it with SHA-256 BEFORE any aggTrades is processed: large = top 0.1% of "
                "trade notional per coin over the prior 30 days (point in time); signal = 7-day net large-taker buy notional / 7-day total "
                "notional; weekly rank Monday 00:00 UTC; in-sample = first 40% of weeks, test = the rest; forward holdout from DEV-028 "
                "collector data when it exists; costs 0.5% round trip (0.2% and 1.0% reported). PASS as DEV-022: top quintile beats the "
                "equal-weight universe with bootstrap 95% CI lower bound > 0, Holm-adjusted, positive in both halves, Sharpe above the "
                "universe and the DEV-025 PB1 comparison reported.\n"
                "4. Aggregate to hourly per-coin totals (large buy, large sell, all buy, all sell notional, counts) saved incrementally "
                "with a checkpoint so a rerun resumes. Run in-sample once, test once.\n"
                "5. Write docs/dev-031-results.md and JSON: plan hash, bytes transferred, bytes kept, disk free before/after, coverage, "
                "results at all costs, verdict. End with a ranked next-step proposal."),
            guardrails=(COMMON_RESEARCH + " Disk: never let free space on the data drive fall below 25 GB, never keep raw aggTrades "
                        "files after aggregation, total transfer <= 40 GB, kept data <= 1 GB. Do not touch C:/crypto-radar-data or any "
                        "other folder outside the worker's data/ directory."),
            required_deliverable=("docs/prereg/dev-031-plan.json + SHA-256 committed first; resumable stream-and-delete aggregator with "
                                  "disk guard; hourly aggregates under gitignored data/; docs/dev-031-results.md and JSON; tests; focused PR."),
        ),
        acceptance=[
            "Disk guard enforced: free space checked before every download, stop below 25 GB; one raw file at a time, deleted after aggregation; transfer <= 40 GB and kept data <= 1 GB, all reported.",
            "Subset chosen from sizes and listing dates only and pre-registered with the large-order rule, signal, splits, costs and verbatim pass/fail, SHA-256 committed before any aggTrades was processed.",
            "Verdict against the DEV-022-style criteria with results at 0.2/0.5/1.0% and the PB1 comparison; or a clean stop with a blocking clarification if the subset is too small.",
            "Free keyless data only; no trading, keys or scanner changes; tests pass; focused PR ending with a ranked next-step proposal.",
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


def main():
    from dotenv import load_dotenv
    from crypto_radar.drive_report import DriveClient
    load_dotenv(r"C:\crypto-radar\.env")
    with DriveClient() as client:
        book = cw.Workbook(client)
        q = book.fetch()
        existing = {cw.text(t["task_id"]) for t in q.tasks}
        clash = [t["task"]["task_id"] for t in TASKS if t["task"]["task_id"] in existing]
        if clash:
            sys.exit("Task ids already exist: " + ", ".join(clash) + "; nothing written")
        print("before: worker decides", cw.decide(q))
        rows = []
        for t in TASKS:
            tid = t["task"]["task_id"]
            task = dict(t["task"], assigned_to=None, attempt_count=0, max_attempts=2, repo_url=cw.REPO_URL,
                        base_branch="main", task_spec_id=tid, created_at_utc=NOW, updated_at_utc=NOW)
            spec = dict(t["spec"], task_spec_id=tid, source_url=SRC, notes_for_worker=NOTE)
            rows.append(append(q.workbook["Tasks"], "CryptoRadarTasks", task))
            rows.append(append(q.workbook["TaskSpecs"], "CryptoRadarTaskSpecs", spec))
            for i, criterion in enumerate(t["acceptance"], 1):
                rows.append(append(q.workbook["Acceptance"], "CryptoRadarAcceptance",
                                   dict(task_id=tid, criterion_id="AC-%02d" % i, criterion=criterion, review_status="NOT_CHECKED")))
        print("rows", rows)
        if "--dry-run" in sys.argv:
            print("dry run: not saved")
            return
        q = book.save(q, "queue N1-N4 research tasks DEV-028..031")
        print("saved; worker now decides:", cw.decide(q))
        for t in q.tasks:
            if cw.text(t["task_id"]) in {x["task"]["task_id"] for x in TASKS}:
                print(cw.text(t["task_id"]), cw.text(t["status"]), cw.text(t["priority"]), cw.text(t["depends_on_task_ids"]))


if __name__ == "__main__":
    main()
