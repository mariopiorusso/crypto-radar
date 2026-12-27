"""One-off (2026-12-27): record DEV-043 as DONE (PR 70 merged). Changes one Tasks row and nothing else.

Run on the PC:  C:\\crypto-radar\\.venv\\Scripts\\python.exe close_dev043.py [--dry-run]
One md5-guarded save. Stops without writing if DEV-043 is not IN_REVIEW at the merged commit.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

WORKER = Path(r"C:\crypto-radar-worker")
sys.path[:0] = [str(WORKER / "orchestration_worker"), str(WORKER)]
import claude_worker as cw  # noqa: E402

NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
HEAD = "869f7aa7b41c0ffb16691b15d7411a575e076053"
MERGE = "a516b588b486fc085347bb1c3c20ab0263f438f6"


def apply(q):
    t = {cw.text(r["task_id"]): r for r in q.tasks}["DEV-043"]
    if cw.text(t["status"]) != "IN_REVIEW" or cw.text(t["commit_sha"]) != HEAD or not cw.text(t["pr_url"]).endswith("/pull/70"):
        sys.exit("DEV-043 is " + cw.text(t["status"]) + ", not IN_REVIEW at the merged commit; nothing written")
    cw.write_row(q.workbook["Tasks"], t["_row"], {
        "status": "DONE", "last_error": None, "updated_at_utc": NOW,
        "result_summary": cw.text(t["result_summary"]) + " | reviewed by Claude project thread: 15 tests pass, plan hash matches, research "
        "files only; merged under the owner's 2026-12-11 authorisation for research PRs. The 100 MB transfer limit is NOT confirmed (earlier "
        "runs unlogged; 15.6 MB logged) approved_head_sha=" + HEAD + " merge_commit_sha=" + MERGE + " merged_at_utc=2026-12-27T17:59:22Z"})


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
        q = book.save(q, "close DEV-043")
        for t in q.tasks:
            if cw.text(t["task_id"]) >= "DEV-038":
                print(*(cw.text(t[k]) for k in ("task_id", "status", "depends_on_task_ids", "attempt_count")))


if __name__ == "__main__":
    main()
