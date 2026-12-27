import io
import sys
import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from openpyxl import Workbook as OpenpyxlWorkbook

import claude_worker as cw

TASK_COLUMNS = ["task_id", "queue_order", "priority", "status", "assigned_to", "claimed_at_utc",
                "lease_until_utc", "started_at_utc", "heartbeat_at_utc", "finished_at_utc",
                "depends_on_task_ids", "attempt_count", "max_attempts", "title", "repo_url", "base_branch",
                "task_spec_id", "pr_url", "commit_sha", "result_summary", "last_error", "created_at_utc",
                "updated_at_utc"]
CLAR_COLUMNS = ["clarification_id", "task_id", "asked_by", "asked_at_utc", "blocking", "status", "question",
                "context", "options", "recommendation", "checkpoint_ref", "answer", "answered_by",
                "answered_at_utc", "decision_evidence", "resolved_at_utc"]
_LOGS = tempfile.TemporaryDirectory()
cw.LOG_DIR = Path(_LOGS.name)  # never write test events into the production log


def tearDownModule():
    _LOGS.cleanup()


NOW = datetime(2026, 12, 10, 16, 0, tzinfo=timezone.utc)


def task(task_id, status="BACKLOG", priority="P0", order=10, assigned=None, deps="", attempts=0, maximum=2):
    return dict(task_id=task_id, queue_order=order, priority=priority, status=status, assigned_to=assigned,
                depends_on_task_ids=deps, attempt_count=attempts, max_attempts=maximum, title="Title " + task_id,
                repo_url=cw.REPO_URL, base_branch="main", task_spec_id=task_id)


def clar(clar_id, task_id, status, blocking="YES"):
    return dict(clarification_id=clar_id, task_id=task_id, blocking=blocking, status=status,
                question="Which?", answer="This one")


def workbook_bytes(tasks, clarifications=(), schema="2.5"):
    book = OpenpyxlWorkbook()
    sheet = book.active
    sheet.title = "Tasks"
    sheet.append(TASK_COLUMNS)
    for row in tasks:
        sheet.append([row.get(c) for c in TASK_COLUMNS])
    specs = book.create_sheet("TaskSpecs")
    specs.append(["task_spec_id", "objective", "context_evidence", "worker_instructions", "guardrails",
                  "required_deliverable", "source_url", "notes_for_worker"])
    for row in tasks:
        specs.append([row["task_id"], "Objective", "Evidence", "Do it", "Offline only", "A PR", "", ""])
    acceptance = book.create_sheet("Acceptance")
    acceptance.append(["task_id", "criterion_id", "criterion", "review_status", "evidence_link", "reviewer_notes"])
    for row in tasks:
        acceptance.append([row["task_id"], "AC-01", "Tests pass", "NOT_CHECKED", None, None])
    protocol = book.create_sheet("WorkerProtocol")
    protocol.append(["key", "value", "notes"])
    protocol.append(["schema_version", schema, ""])
    sheet = book.create_sheet("Clarifications")
    sheet.append(CLAR_COLUMNS)
    for row in clarifications:
        sheet.append([row.get(c) for c in CLAR_COLUMNS])
    for _ in range(5):
        sheet.append([None] * len(CLAR_COLUMNS))
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def queue(tasks, clarifications=()):
    return cw.Queue.load(workbook_bytes(tasks, clarifications), "7")


class DecideTests(unittest.TestCase):
    def test_idle_when_nothing_ready(self):
        q = queue([task("DONE-1", "DONE"), task("DEV-011", "BACKLOG", deps="DONE-1")])
        self.assertEqual(cw.decide(q, NOW)[0], "idle")

    def test_claims_by_priority_then_queue_order(self):
        q = queue([task("A", "READY", "P1", 1), task("B", "READY", "P0", 30), task("C", "READY", "P0", 20)])
        self.assertEqual(cw.decide(q, NOW)[:2], ("claim", "C"))

    def test_skips_assigned_exhausted_and_blocked_dependencies(self):
        q = queue([task("A", "READY", assigned="Codex"), task("B", "READY", attempts=2),
                   task("C", "READY", deps="X;D"), task("X", "DONE"), task("D", "BACKLOG"),
                   task("E", "READY", order=99, deps="X")])
        self.assertEqual(cw.decide(q, NOW)[:2], ("claim", "E"))

    def test_open_blocking_clarification_waits(self):
        q = queue([task("A", "IN_PROGRESS", assigned="Claude"), task("B", "READY")],
                  [clar("Q1", "A", "OPEN")])
        self.assertEqual(cw.decide(q, NOW)[0], "wait")

    def test_resolved_clarification_on_done_task_is_ignored(self):
        q = queue([task("A", "DONE"), task("B", "READY")], [clar("Q1", "A", "OPEN")])
        self.assertEqual(cw.decide(q, NOW)[:2], ("claim", "B"))

    def test_merge_ready_before_new_claims(self):
        q = queue([task("A", "MERGE_READY"), task("B", "READY")])
        self.assertEqual(cw.decide(q, NOW)[:2], ("merge", "A"))

    def test_answered_clarification_resumes(self):
        q = queue([task("A", "IN_REVIEW", assigned="Claude"), task("B", "READY")],
                  [clar("Q1", "A", "ANSWERED")])
        self.assertEqual(cw.decide(q, NOW), ("resume", "A", "Q1"))

    def test_answered_clarification_on_own_active_task_resumes_not_orphaned(self):
        # The protocol keeps the task IN_PROGRESS while a clarification is open.
        q = queue([task("A", "IN_PROGRESS", assigned="Claude", attempts=1), task("B", "READY")],
                  [clar("Q1", "A", "ANSWERED")])
        self.assertEqual(cw.decide(q, NOW), ("resume", "A", "Q1"))

    def test_in_review_blocks_new_claims(self):
        q = queue([task("A", "IN_REVIEW", assigned="Claude"), task("B", "READY")])
        self.assertEqual(cw.decide(q, NOW)[0], "wait")

    def test_other_active_worker_waits_and_own_orphan_is_reported(self):
        self.assertEqual(cw.decide(queue([task("A", "IN_PROGRESS", assigned="Codex"), task("B", "READY")]), NOW)[0], "wait")
        self.assertEqual(cw.decide(queue([task("A", "CLAIMED", assigned="Claude")]), NOW)[0], "orphaned")

    def test_unknown_schema_stops(self):
        with self.assertRaises(cw.Stop):
            cw.Queue.load(workbook_bytes([task("A")], schema="3.0"), "1")


class FakeBook:
    """In-memory Drive: every save round-trips through bytes and bumps the version."""

    def __init__(self, content):
        self.content, self.version, self.saves = content, 1, []

    def fetch(self):
        return cw.Queue.load(self.content, str(self.version))

    def save(self, q, reason):
        if q.version != str(self.version):
            raise cw.StaleWrite(reason)
        buffer = io.BytesIO()
        q.workbook.save(buffer)
        self.content, self.version = buffer.getvalue(), self.version + 1
        self.saves.append(reason)
        return self.fetch()


class WriteTests(unittest.TestCase):
    def test_claim_and_start_set_protocol_fields_in_separate_saves(self):
        book = FakeBook(workbook_bytes([task("A", "READY", attempts=0)]))
        attempt = cw.claim(book, book.fetch(), "A")
        row = book.fetch().task("A")
        self.assertEqual((attempt, row["status"], row["assigned_to"], row["attempt_count"]), (1, "CLAIMED", "Claude", 1))
        self.assertTrue(row["claimed_at_utc"].endswith("Z") and row["lease_until_utc"] > row["claimed_at_utc"])
        cw.start(book, "A", {"CLAIMED"})
        row = book.fetch().task("A")
        self.assertEqual(row["status"], "IN_PROGRESS")
        self.assertTrue(row["started_at_utc"] and row["heartbeat_at_utc"])
        self.assertEqual(book.saves, ["claim A", "start A"])

    def test_stale_write_is_not_retried(self):
        book = FakeBook(workbook_bytes([task("A", "READY")]))
        stale = book.fetch()
        book.save(book.fetch(), "someone else")
        with self.assertRaises(cw.StaleWrite):
            cw.claim(book, stale, "A")
        self.assertEqual(book.saves, ["someone else"])

    def test_failure_only_written_when_owned(self):
        book = FakeBook(workbook_bytes([task("A", "IN_REVIEW", assigned="Claude")]))
        cw.publish_failure(book, "A", "FAILED", "boom")
        self.assertEqual(book.saves, [])

    def test_clarification_goes_to_first_empty_row(self):
        q = queue([task("A")], [clar("Q1", "A", "RESOLVED")])
        self.assertEqual(cw.first_empty_row(q.workbook["Clarifications"], "clarification_id"), 3)

    def test_drive_save_refuses_changed_version(self):
        session = Mock()
        session.request.return_value.status_code = 200
        session.request.return_value.json.return_value = {"md5Checksum": "other", "capabilities": {"canEdit": True}}
        book = cw.Workbook(Mock(session=session))
        with self.assertRaises(cw.StaleWrite):
            book.save(queue([task("A")]), "test")
        self.assertNotIn("PATCH", [c.args[0] for c in session.request.call_args_list])

    def test_publish_in_review_retries_with_a_fresh_read(self):
        book = FakeBook(workbook_bytes([task("A", "IN_PROGRESS", assigned="Claude", attempts=1)]))
        real_save, calls = book.save, []

        def flaky(q, reason):
            calls.append(reason)
            if len(calls) == 1:
                raise ConnectionError("reset by peer")
            return real_save(q, reason)
        book.save = flaky
        cw.publish_in_review(book, "A", cw.REPO_URL + "/pull/9", "a" * 40, "done", sleep=lambda s: None)
        row = book.fetch().task("A")
        self.assertEqual((row["status"], row["pr_url"], len(calls)), ("IN_REVIEW", cw.REPO_URL + "/pull/9", 2))

    def test_orphan_with_open_pr_is_recovered_to_in_review(self):
        book = FakeBook(workbook_bytes([task("A", "IN_PROGRESS", assigned="Claude", attempts=2)]))
        pr = {"html_url": cw.REPO_URL + "/pull/26", "head": {"sha": "b" * 40}, "title": "A: work"}
        seen = []
        result = cw.recover_orphan(book, book.fetch(), "A", "x",
                                   find_pr=lambda t, a, b: seen.append((t, a, b)) or ("claude/a-a2", pr))
        row = book.fetch().task("A")
        self.assertEqual((row["status"], row["commit_sha"], seen), ("IN_REVIEW", "b" * 40, [("A", 2, "main")]))
        self.assertTrue(result["recovered"])

    def test_orphan_without_pr_is_blocked(self):
        book = FakeBook(workbook_bytes([task("A", "IN_PROGRESS", assigned="Claude", attempts=1)]))
        cw.recover_orphan(book, book.fetch(), "A", "x", find_pr=lambda t, a, b: ("claude/a-a1", None))
        self.assertEqual(book.fetch().task("A")["status"], "BLOCKED")


def response(status=200, payload=None, content=b""):
    r = Mock(status_code=status, content=content)
    r.json.return_value = payload or {}
    return r


class DriveSessionTests(unittest.TestCase):
    def test_request_reauthorizes_on_401_and_retries_dropped_connections(self):
        import requests
        session = Mock()
        session.request.side_effect = [requests.ConnectionError("reset"), response(401), response(200, {"ok": 1})]
        client = Mock(session=session)
        with patch.object(cw.time, "sleep"):
            result = cw.Workbook(client).request("GET", "https://x")
        self.assertEqual(result.json(), {"ok": 1})
        client.refresh_authorization.assert_called_once()

    def test_request_renews_an_old_token_before_use(self):
        session = Mock()
        session.request.return_value = response(200)
        client = Mock(session=session)
        book = cw.Workbook(client)
        book.authorized_at -= book.TOKEN_MAX_AGE + 1
        book.request("GET", "https://x")
        client.refresh_authorization.assert_called_once()

    def test_save_treats_a_landed_upload_as_done(self):
        import hashlib
        q = queue([task("A")])
        meta = lambda md5: response(200, {"md5Checksum": md5, "capabilities": {"canEdit": True}})
        # openpyxl stamps the save time into the file, so a second save of the same workbook can
        # differ; take the md5 of the bytes save() actually uploaded, not of a copy saved here.
        landed = []

        def drive(method, url, **kwargs):
            if method == "PATCH":
                landed.append(hashlib.md5(kwargs["data"]).hexdigest())
                raise ConnectionError("dropped")
            return meta(landed[-1] if landed else "7")
        session = Mock()
        session.request.side_effect = drive
        book = cw.Workbook(Mock(session=session))
        with patch.object(cw.time, "sleep"), patch.object(book, "fetch", return_value="fresh"):
            self.assertEqual(book.save(q, "t"), "fresh")
        self.assertEqual([c.args[0] for c in session.request.call_args_list], ["GET", "PATCH", "GET"])


class FetchTests(unittest.TestCase):
    def test_fetch_uses_content_md5_and_retries_reads(self):
        import hashlib
        content = workbook_bytes([task("A")])
        meta = Mock(); meta.json.return_value = {"md5Checksum": hashlib.md5(content).hexdigest(), "capabilities": {"canEdit": True}}
        torn = Mock(content=b"partial"); good = Mock(content=content)
        for r in (meta, torn, good):
            r.status_code = 200
        session = Mock(); session.request.side_effect = [meta, torn, meta, good]
        with patch.object(cw.time, "sleep"):
            q = cw.Workbook(Mock(session=session)).fetch()
        self.assertEqual(q.version, hashlib.md5(content).hexdigest())


class MainTests(unittest.TestCase):
    def test_network_error_is_an_error_not_a_skipped_run(self):
        import requests
        with tempfile.TemporaryDirectory() as root, patch.object(cw, "WORKER_ROOT", Path(root)), \
                patch.object(cw, "run_once", side_effect=requests.HTTPError("401")), \
                patch.object(sys, "argv", ["claude_worker.py"]), patch.object(cw, "log") as log:
            self.assertEqual(cw.main(), 1)
        self.assertEqual(log.call_args_list[-1].args[0], "error")


class ClaudeArgsTests(unittest.TestCase):
    @patch.dict(cw.os.environ, {"CLAUDE_WORKER_DATA_DIRS": ""})  # the owner PC has the data folder
    def test_tool_lists_are_single_comma_values(self):
        args = cw.claude_args("claude")
        allowed = args[args.index("--allowedTools") + 1]
        self.assertIn("Bash(git status *)", allowed.split(","))
        self.assertIn("WebFetch", allowed.split(","))
        self.assertEqual(args[args.index("--disallowedTools") + 1], "Bash(git push *)")
        self.assertEqual(args[args.index("--permission-mode") + 1], "acceptEdits")
        self.assertEqual(len(args), 10)
        self.assertEqual(cw.claude_args("c", " Read , Edit ")[7], "Read,Edit")


class DataDirTests(unittest.TestCase):
    def test_existing_data_dirs_are_readable_and_set_the_snapshot_workdir(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "work").mkdir()
            (Path(root) / "work" / "episodes.json").write_text("[]")
            with patch.dict(cw.os.environ, {"CLAUDE_WORKER_DATA_DIRS": root + ";C:/missing-dir-xyz"}):
                self.assertEqual(cw.data_dirs(), [root])
                args = cw.claude_args("claude")
                self.assertEqual(args[-2:], ["--add-dir", root])
                self.assertEqual(cw.data_env(), {"CRADAR_SNAP002_WORKDIR": str(Path(root) / "work")})
                self.assertIn("never modify", cw.data_rules()[0])

    def test_no_data_dirs_means_no_flags(self):
        with patch.dict(cw.os.environ, {"CLAUDE_WORKER_DATA_DIRS": "C:/missing-dir-xyz"}):
            self.assertNotIn("--add-dir", cw.claude_args("claude"))
            self.assertEqual((cw.data_env(), cw.data_rules()), ({}, []))


class ResultTests(unittest.TestCase):
    def envelope(self, body, error=False):
        return json.dumps({"type": "result", "is_error": error, "result": body})

    def test_parses_last_json_block(self):
        body = "notes\n```json\n{\"outcome\": \"FAILED\"}\n```\nmore\n```json\n{\"outcome\": \"COMPLETED\", \"summary\": \"ok\"}\n```"
        self.assertEqual(cw.parse_result(self.envelope(body))["summary"], "ok")

    def test_missing_or_bad_block_fails(self):
        self.assertEqual(cw.parse_result(self.envelope("done!"))["outcome"], "FAILED")
        self.assertEqual(cw.parse_result(self.envelope("```json\n{\"outcome\": \"MAYBE\"}\n```"))["outcome"], "FAILED")
        self.assertEqual(cw.parse_result(self.envelope("x", error=True))["outcome"], "FAILED")

    def test_owner_questions_accepts_a_list_or_a_string(self):
        self.assertEqual(cw.owner_questions({"owner_questions": ["OK?", " "]}), ["OK?"])
        self.assertEqual(cw.owner_questions({"owner_questions": "OK?"}), ["OK?"])
        self.assertEqual(cw.owner_questions({}), [])

    def test_owner_followups_are_short_and_free_of_separators(self):
        found = cw.owner_followups({"owner_followups": ["Limit? | used 5%; ok", "x" * 500, " ", "c", "d"]})
        self.assertEqual((found[0], len(found[1]), found[2], len(found)), ("Limit? used 5% ok", 200, "c", 3))
        self.assertEqual(cw.owner_followups({}), [])

    def test_usage_limit_is_blocked_not_failed(self):
        body = "You've hit your 5-hour limit \u00b7 resets 6:10pm (Europe/Dublin)"
        self.assertEqual(cw.parse_result(self.envelope(body, error=True))["outcome"], "BLOCKED")

    def test_prompt_contains_spec_acceptance_and_rules(self):
        q = queue([task("DEV-011", "READY")])
        prompt = cw.build_prompt(q.task("DEV-011"), q.spec("DEV-011"), q.acceptance("DEV-011"), "claude/dev-011-a1")
        for expected in ("Offline only", "AC-01: Tests pass", "Do NOT push", "```json", "owner_questions", "owner_followups",
                         "NOT_APPLICABLE"):
            self.assertIn(expected, prompt)
        self.assertEqual(cw.branch_name("DEV-011", 1), "claude/dev-011-a1")


if __name__ == "__main__":
    unittest.main()
