"""One-off (2026-12-27): record DEV-039 as DONE (PR 65 merged) and add one planning note to DEV-040 to DEV-043.

Run on the PC:  C:\\crypto-radar\\.venv\\Scripts\\python.exe close_dev039.py [--dry-run]
One md5-guarded save. Stops without writing if DEV-039 is not IN_REVIEW at the merged commit. The next worker run
then promotes DEV-040 by itself.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

WORKER = Path(r"C:\crypto-radar-worker")
sys.path[:0] = [str(WORKER / "orchestration_worker"), str(WORKER)]
import claude_worker as cw  # noqa: E402

NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
HEAD = "9e13db1e6214c13b107b0540fc0d574c5e9b6b60"
MERGE = "b01ee035f0614d683ad97b25f9d52fa8a404d49a"
NEXT = ("DEV-040", "DEV-041", "DEV-042", "DEV-043")
NOTE = (" Planning limits already decided (2026-12-27): at most a 5% chance of a fall deeper than 30%, over 5 years; report against them, "
        "do not ask again. Do not put questions to the owner in the PR or in the next steps: state the assumption you used and list open "
        "choices as assumptions. If a decision truly blocks the work, stop with NEEDS_CLARIFICATION as usual.")


def apply(q):
    tasks = {cw.text(t["task_id"]): t for t in q.tasks}
    t = tasks["DEV-039"]
    if cw.text(t["status"]) != "IN_REVIEW" or cw.text(t["commit_sha"]) != HEAD or not cw.text(t["pr_url"]).endswith("/pull/65"):
        sys.exit("DEV-039 is " + cw.text(t["status"]) + ", not IN_REVIEW at the merged commit; nothing written")
    cw.write_row(q.workbook["Tasks"], t["_row"], {
        "status": "DONE", "last_error": None, "updated_at_utc": NOW,
        "result_summary": cw.text(t["result_summary"]) + " | reviewed by Claude project thread: tests pass, the 2018-2026 bootstrap and the "
        "zero-cash history reproduced exactly; merged under the owner's 2026-12-11 authorisation for research PRs approved_head_sha=" + HEAD
        + " merge_commit_sha=" + MERGE + " merged_at_utc=2026-12-27T15:13:50Z | owner question answered 2026-12-27: 5% chance (as relayed and "
        "interpreted by the project assistant), 5-year horizon kept from the study"})
    for spec in cw.read_rows(q.workbook["TaskSpecs"], "task_spec_id"):
        tid = cw.text(spec["task_spec_id"])
        if tid in NEXT and cw.text(tasks[tid]["status"]) == "BACKLOG" and NOTE not in cw.text(spec["notes_for_worker"]):
            cw.write_row(q.workbook["TaskSpecs"], spec["_row"], {"notes_for_worker": cw.text(spec["notes_for_worker"]) + NOTE})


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
        q = book.save(q, "close DEV-039")
        for t in q.tasks:
            if cw.text(t["task_id"]) >= "DEV-038":
                print(*(cw.text(t[k]) for k in ("task_id", "status", "priority", "depends_on_task_ids", "attempt_count", "max_attempts")))


if __name__ == "__main__":
    main()
