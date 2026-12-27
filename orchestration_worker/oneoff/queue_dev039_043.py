"""One-off (2026-12-27): queue DEV-039 to DEV-043 (stress test, buy-the-dip, seasonality, ETH netflow, free-source map).

Run on the PC:  C:\\crypto-radar\\.venv\\Scripts\\python.exe queue_dev039_043.py [--dry-run]
One md5-guarded save. Adds five tasks and changes no other row; stops without writing if any id exists or DEV-038 is not DONE.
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
TAX = ("Tax: apply a flat 31% on realised gains with losses carried forward, as a parameter; show the figures before tax too. In every "
       "file call it only 'flat 31% tax parameter': name no country, exemption or person. ")
STATS = ("Block bootstrap for every interval and p-value, Holm over all rules of this task, and the running total of rules tested since "
         "DEV-021 with the false passes expected by chance (see docs/research-summary-2027-01.md section 2). A pass on history is only a "
         "candidate: recommend a forward paper test, never real money. ")
GUARD = ("Offline research and analysis code only; no trading execution, order placement, exchange keys, real capital, spending, "
         "deployment, scanner, scoring, alert or snapshot-workflow changes. Files only under docs/, research/, scripts/, tests/; "
         "downloads go to gitignored data/. No lookahead: every signal uses only data available before the decision time. Write the "
         "pre-registered plan JSON first, commit it and record its SHA-256 BEFORE any test-period evaluation; no rule changes after "
         "that. Free, keyless public sources only; never pay or sign up for anything. Use a generic User-Agent with no personal "
         "details. Do not create scheduled tasks. Write tests with unittest (pytest is not installed). Submit a focused PR; no merge without approval.")

TASKS = [
    dict(
        task=dict(task_id="DEV-039", queue_order=350, priority="P2", status="READY", depends_on_task_ids=None,
                  title="Stress test of small BTC/ETH shares, rebalancing frequency and interest on cash"),
        spec=dict(
            objective=("Show how likely a small crypto share is to lose more than 30% in markets worse than the observed one, and how rebalancing "
                       "frequency, tax and interest on cash change the result. Descriptive; no weight is recommended."),
            context_evidence=("Reason: the owner set a 30% maximum drawdown. DEV-038 found that 20% crypto stayed within it in 2018-2026, but that is "
                              "one path, and 20% BTC fell 43% in 2011 (DEV-037). Goals G3, G4; projects P05, P06. Importance: high. Cost: one small "
                              "worker run, no spend. Source: " + DOCS + "benchmarks/dev-038-allocation.md (ranked next steps 2, 4 and 5)"),
            worker_instructions=(
                "1. Reuse research/allocation, the DEV-038 verified files and the DEV-037 BTC series. Write docs/prereg/dev-039-plan.json with its "
                "SHA-256 before computing anything.\n"
                "2. Stress: joint block bootstrap of weekly BTC and ETH returns (8-week blocks, at least 5,000 paths of 5 years, fixed seed) for "
                "crypto shares 5% to 40% in steps of 5, BTC only and 70/30. Report the chance of a drawdown beyond 20%, 30% and 40%, the median "
                "and the 95th percentile drawdown, and the largest share with at most a 5% chance of passing 30%. Repeat for BTC only on 2011-2026 "
                "returns as the harsher case. Say that weekly data hides falls inside the week.\n"
                "3. Rebalancing on the real history: monthly, quarterly, yearly and only when the share drifts by a quarter of its target, for 10%, "
                "20% and 30% shares. Show return after cost and tax, drawdown, highest share reached and trades per year.\n"
                "4. Cash: 0% and the 3-month Treasury bill series used in DEV-035, taxed at the same rate. Show how much of the return comes from "
                "cash and how much from crypto.\n"
                "5. Write docs/benchmarks/dev-039-stress.md and JSON, opening with the answer in plain language, ending with ranked next steps. "
                + TAX),
            guardrails=GUARD + " No signal or timing rule. Transfer <= 10 MB.",
            required_deliverable="Plan JSON + SHA-256 committed first; runner; docs/benchmarks/dev-039-stress.md and JSON; unittest tests; focused PR."),
        acceptance=[
            "Plan with seed, block length, shares and limits committed with SHA-256 before any figure; inputs match their recorded checksums.",
            "Chance of passing 20%, 30% and 40% drawdown per share, for both histories, with the largest share at a 5% chance of passing 30%.",
            "Rebalancing and cash comparisons complete, before and after tax, with drawdown and trades per year.",
            "Caveats stated; no weight recommended; unittest tests pass; focused PR ending with ranked next steps.",
        ]),
    dict(
        task=dict(task_id="DEV-040", queue_order=360, priority="P2", status="BACKLOG", depends_on_task_ids="DEV-039:ANY",
                  title="Buy-the-dip study: BTC falls combined with fear, war shocks, funding and year-end, five pre-registered rules"),
        spec=dict(
            objective=("Test with one pre-registered plan whether buying BTC after a sharp fall earns more than simply holding the same amount of BTC, "
                       "and whether free information (fear, geopolitical shocks, funding, year-end) separates good dips from bad ones."),
            context_evidence=("Reason: the owner asked for it. Earlier tests asked whether news and sentiment predict direction (no) or warn of falls (no); "
                              "none tested buying after a panic. One study with five rules replaces separate tests, to limit false passes. Goals G1, "
                              "G2; projects P02, P03. Importance: high. Cost: one worker run, no spend. Known limit: few independent events, so "
                              "INCONCLUSIVE is a likely and valid answer. Background: " + DOCS + "dev-023-results.md and " + SRC),
            worker_instructions=(
                "1. Confirm free keyless access and record SHA-256: BTC daily price (Coin Metrics or the verified Binance files), Fear & Greed "
                "(alternative.me, as DEV-023), BTCUSDT funding (Binance archive, as DEV-023), and the daily Geopolitical Risk index "
                "(https://www.matteoiacoviello.com/gpr.htm). For each source establish when a value was really published and use only values "
                "available at the decision; the GPR file is not updated daily, so lag it by its real publication delay. If a source is unreachable, "
                "drop its rule in the plan and say so. Compute no return after a dip yet.\n"
                "2. Write docs/prereg/dev-040-plan.json and commit it with its SHA-256. A dip is a 7-day BTC return of -10% or worse at the daily "
                "close. Buy at the next daily close, hold 14 days, no new entry while holding, cash otherwise. Five rules, no others: D0 every dip; "
                "D1 dip and Fear & Greed at 20 or below; D2 dip and the 7-day mean GPR above the 95th percentile of its previous 365 days; D3 dip and "
                "negative mean funding over the previous 3 days; D4 dip between 15 November and 31 December (tax-loss selling).\n"
                "3. Development 2018-02 to 2021-12 (D3 from its first funding date), run once to check the code. Test 2022-01 to 2026-11, run once. "
                "Replicate D0, D2 and D4 on 2012-01 to 2017-12, reported but unable to rescue a failed test. Repeat all rules on ETH as "
                "information only.\n"
                "4. Pass criteria, fixed now, at 0.3% round trip: (a) mean net return per trade above the average 14-day BTC return of the same window, "
                "Holm p < 0.05 over the rules; (b) positive net mean in both test halves; (c) whole-period Sharpe above a constant BTC/cash mix with "
                "the same average exposure, and drawdown no deeper; (d) still positive at 0.6%. Fewer than 20 separate test trades means INCONCLUSIVE, "
                "never PASS. For D1 to D4 also report the difference from D0. Report BTC hold (PB1) beside every rule.\n"
                "5. Income view: trades per year, share of time invested, yearly return after cost and tax, the worst year and the longest losing "
                "spell, so the owner can see whether this could ever serve as income. Do not search other thresholds or holding periods; list them "
                "as untested.\n"
                "6. Write docs/dev-040-results.md and JSON with an event list, ending with ranked next steps. " + STATS + TAX),
            guardrails=GUARD + " Transfer <= 60 MB.",
            required_deliverable="Plan JSON + SHA-256 committed first; analysis scripts; docs/dev-040-results.md and JSON; unittest tests; focused PR."),
        acceptance=[
            "Sources, SHA-256 and real publication delays recorded; plan with the five rules, windows, costs and verbatim pass/fail committed before any post-dip return was computed.",
            "Decisions use only published data; development, test and replication each run once; no threshold search.",
            "Verdict per rule with event count, interval, Holm, halves, the equal-exposure mix and BTC hold, and the income view before and after tax.",
            "Total rules tested and expected false passes stated; unittest tests pass; focused PR ending with ranked next steps.",
        ]),
    dict(
        task=dict(task_id="DEV-041", queue_order=370, priority="P3", status="BACKLOG", depends_on_task_ids="DEV-040:ANY",
                  title="Calendar and tax-period patterns in BTC and other coins, four pre-registered tests"),
        spec=dict(
            objective=("Test whether well-known calendar patterns, including tax periods, are real and large enough to use after costs."),
            context_evidence=("Reason: the owner asked for it, and no earlier task tested the calendar. Calendar rules need no data feed and trade rarely, "
                              "so costs matter less. The risk is the opposite one: with 12 months and 7 weekdays some pattern always looks good, and "
                              "yearly events give only about 14 cases. Goals G1, G2; projects P03, P04. Importance: medium. Cost: one small run, no "
                              "spend. Background: " + SRC),
            worker_instructions=(
                "1. Reuse the DEV-037 BTC series and the DEV-024 verified daily files (weekly top-50 universe including delisted coins). Record "
                "checksums. Compute no calendar statistic yet.\n"
                "2. Write docs/prereg/dev-041-plan.json and commit it with its SHA-256. Four tests, no others: S1 turn of the year, BTC from the 31 "
                "December close to the 31 January close; S2 US tax deadline, BTC over the 14 days after 15 April minus the 14 days before; S3 weekday, "
                "one joint test that all weekdays have the same mean return; S4 month, one joint test that all months have the same mean return. "
                "Compare S1 with the average of all periods of the same length.\n"
                "3. Discovery 2012-01 to 2018-12; confirmation 2019-01 to 2026-11, run once. For S3 and S4 the only tradeable rule is the best weekday "
                "or month chosen in discovery, applied unchanged in confirmation.\n"
                "4. Pass criteria, fixed now: Holm p < 0.05 over the four tests in confirmation, the same sign in discovery, and a net return at 0.3% "
                "round trip above holding a constant BTC/cash mix with the same average exposure. S1 and S2 have about 8 confirmation cases: give the "
                "smallest effect that could be detected and use INCONCLUSIVE where the test has no real power.\n"
                "5. Repeat on ETH and the equal-weight top-50 basket from 2018 as information only. Mention other tax calendars as untested.\n"
                "6. Write docs/dev-041-results.md and JSON with per-year values, ending with ranked next steps. " + STATS + TAX),
            guardrails=GUARD + " Transfer <= 60 MB.",
            required_deliverable="Plan JSON + SHA-256 committed first; analysis scripts; docs/dev-041-results.md and JSON; unittest tests; focused PR."),
        acceptance=[
            "Plan with the four tests, split, costs and verbatim pass/fail committed with SHA-256 before any calendar statistic was computed.",
            "Best weekday and month chosen in discovery only; confirmation run once; number of cases and detectable effect given for S1 and S2.",
            "Verdict per test with Holm, per-year values, net result at 0.3% and the equal-exposure comparison.",
            "ETH and top-50 shown as information only; unittest tests pass; focused PR ending with ranked next steps.",
        ]),
    dict(
        task=dict(task_id="DEV-042", queue_order=380, priority="P3", status="BACKLOG", depends_on_task_ids="DEV-041:ANY",
                  title="ETH exchange netflow: the unchanged DEV-032 rule on ETH, decided on 2018-2022"),
        spec=dict(
            objective=("Test the DEV-032 exchange-netflow rule on ETH without changing it, on years no netflow test has used."),
            context_evidence=("Reason: on BTC this was the closest miss of the project (p 0.0095, but it failed drawdown and per-year checks and vanished with "
                              "7 more days of lag). A second asset and earlier years show whether that was luck. Goal G3; projects P02, P05. "
                              "Importance: medium, low odds. Cost: one small run, no spend. Source: " + DOCS + "dev-032-results.md"),
            worker_instructions=(
                "1. Confirm that the Coin Metrics community data still serves FlowInExNtv and FlowOutExNtv for ETH; record range, gaps, licence and "
                "SHA-256. ETH prices: the DEV-024 verified files. If flows are missing, raise a blocking clarification.\n"
                "2. Write docs/prereg/dev-042-plan.json and commit it with its SHA-256 before any evaluation. One rule, copied from DEV-032: cash when "
                "the 7-day netflow z-score at lag 2 is above 2, minimum stay 7 days. Change no threshold. Robustness at lag 9.\n"
                "3. Deciding window 2018-09 to 2022-12, or the first date with a full z-score history if later; replication 2023-01 to 2026-11. Run "
                "each once. Compare with ETH hold, BTC hold (PB1) and a constant ETH/cash mix with the same average exposure.\n"
                "4. Pass criteria: the DEV-032 criteria C1 to C5 applied to ETH in the deciding window, plus Sharpe above the constant mix, plus the "
                "same sign at lag 9. A pass in only one window is INCONCLUSIVE. Flow labels are revised later, so history is not point-in-time; say so.\n"
                "5. Write docs/dev-042-results.md and JSON, ending with ranked next steps. " + STATS + TAX),
            guardrails=GUARD + " Transfer <= 30 MB.",
            required_deliverable="Plan JSON + SHA-256 committed first; analysis scripts; docs/dev-042-results.md and JSON; unittest tests; focused PR."),
        acceptance=[
            "Access, range, licence and SHA-256 recorded; plan with the unchanged rule, windows and verbatim pass/fail committed before any evaluation.",
            "Each window run once at lag 2, with lag 9 reported; costs as in DEV-032.",
            "Verdict against ETH hold, BTC hold and the constant mix, with p-value, drawdown and per-year table.",
            "Label-revision caveat stated; unittest tests pass; focused PR ending with ranked next steps.",
        ]),
    dict(
        task=dict(task_id="DEV-043", queue_order=390, priority="P3", status="BACKLOG", depends_on_task_ids="DEV-042:ANY",
                  title="Map of free information sources, including whale wallets in other coins and dated regulation news"),
        spec=dict(
            objective=("List every free source that could add new information, with proof of access and history, and pick at most three worth testing or "
                       "collecting."),
            context_evidence=("Reason: the owner wants every free source considered. Known gaps: named whale wallets for any coin, exchange flows beyond BTC "
                              "and ETH, and dated political or regulatory events. A map comes first because most free sources have no usable history. "
                              "Goals G1, G5, G6; project P03. Importance: medium. Cost: one small run, no spend. Background: " + SRC),
            worker_instructions=(
                "1. For each source check by a real request, not from memory: keyless access, terms, start date, update delay, coins covered, whether "
                "history is revised later, and size. Cover at least: large wallet balances and transfers for major coins and ERC-20 tokens; "
                "exchange-labelled flows; geopolitical and news archives such as GDELT; dated regulation events from official sites; macro calendars "
                "and rates; ETF flows; developer activity; search interest; token unlocks; options volatility.\n"
                "2. Mark each as testable on history now, forward collection only, or unusable, with the reason. State what a source would add beyond "
                "price, volatility and what was already tested.\n"
                "3. Pick at most three. For each give one hypothesis, the number of independent events available, the smallest edge it could detect, "
                "cost and the test date. Compute no signal or return.\n"
                "4. Write docs/dev-043-free-sources.md. Create no collector and no scheduled task. If collection is the only way, describe size per "
                "day and what the owner would have to approve."),
            guardrails=GUARD + " No sign-ups, no scraping against a site's terms, no returns computed. Transfer <= 100 MB.",
            required_deliverable="docs/dev-043-free-sources.md with a table of verified sources; focused PR."),
        acceptance=[
            "Every listed source has a dated access check with start date, delay, terms and coverage; unverified claims are marked.",
            "Whale wallets in other coins and dated regulation events each get a clear answer: testable, collect forward or unusable.",
            "At most three picks with hypothesis, event count, detectable edge, cost and test date; no returns computed.",
            "Free keyless sources only; no collector or scheduled task created; focused PR.",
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
    status = cw.text(tasks["DEV-038"]["status"])
    if status != "DONE":
        sys.exit("DEV-038 is " + status + ", not DONE; nothing written")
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
        q = book.save(q, "queue DEV-039 to DEV-043")
        print("saved; worker now decides:", cw.decide(q))
        for t in q.tasks:
            if cw.text(t["task_id"]) >= "DEV-037":
                print(*(cw.text(t[k]) for k in ("task_id", "status", "priority", "depends_on_task_ids", "attempt_count", "max_attempts")))


if __name__ == "__main__":
    main()
