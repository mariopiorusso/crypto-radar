import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone

import claude_orchestrator as co
import claude_worker as cw
from test_claude_worker import NOW, FakeBook, clar, queue, task, workbook_bytes

HEAD = "c" * 40
_STATE = tempfile.TemporaryDirectory()
cw.WORKER_ROOT = Path(_STATE.name)  # review-failure counts go to a temp folder in tests


def tearDownModule():
    _STATE.cleanup()
PR = cw.REPO_URL + "/pull/26"


def in_review(task_id="A", **extra):
    row = task(task_id, "IN_REVIEW", assigned="Claude", attempts=1)
    row.update(pr_url=PR, commit_sha=HEAD, result_summary="worker summary | branch=claude/a-a1")
    row.update(extra)
    return row


def details(files=("docs/a.md", "tests/test_a.py"), head=HEAD, state="open", body="Adds a study."):
    return lambda url: ({"state": state, "base": {"ref": "main"}, "head": {"sha": head}, "body": body}, list(files))


def reviewer(verdict):
    return lambda prompt, head: "Looked.\n```json\n" + json.dumps(verdict) + "\n```"


APPROVE = {"verdict": "APPROVE", "criteria": [{"id": "AC-01", "pass": True, "evidence": "tests ok"}],
           "summary": "All met", "tests": "pytest ok"}
CHANGES = {"verdict": "CHANGES_REQUESTED", "criteria": [{"id": "AC-01", "pass": False, "evidence": "fails"}],
           "summary": "Gaps", "feedback": "1. Fix the tests."}


class DecideTests(unittest.TestCase):
    def test_promotes_best_backlog_with_dependencies_done(self):
        q = queue([task("D", "DONE"), task("B1", "BACKLOG", "P1", 5, deps="D"),
                   task("B0", "BACKLOG", "P0", 50, deps="D"), task("B2", "BACKLOG", "P0", 1, deps="X"),
                   task("X", "BACKLOG", "P3", 99, deps="D;B0")])
        self.assertEqual(co.decide(q, NOW)[:2], ("promote", "B0"))

    def test_no_promotion_while_work_in_flight_or_blocked_on_owner(self):
        for status in ("READY", "IN_PROGRESS", "MERGE_READY"):
            q = queue([task("R", status, assigned="Claude" if status != "READY" else None), task("B", "BACKLOG")])
            self.assertEqual(co.decide(q, NOW)[0], "none", status)
        q = queue([task("R", "IN_PROGRESS", assigned="Claude"), task("B", "BACKLOG")], [clar("Q", "R", "OPEN")])
        self.assertEqual(co.decide(q, NOW)[0], "none")

    def test_no_promotion_without_spec_and_acceptance(self):
        content = workbook_bytes([task("B", "BACKLOG")])
        q = cw.Queue.load(content, "1")
        q.workbook["Acceptance"].delete_rows(2)
        self.assertEqual(co.decide(q, NOW)[0], "none")

    def test_reviews_in_review_unless_escalated_at_that_head(self):
        self.assertEqual(co.decide(queue([in_review()]), NOW)[:2], ("review", "A"))
        q = queue([in_review(result_summary="x | review_escalated_head=" + HEAD), task("B", "BACKLOG")])
        self.assertEqual(co.decide(q, NOW)[0], "none")

    def test_not_applicable_or_cancelled_dependency_holds_dependents(self):
        na = task("D16", "DONE")
        na["result_summary"] = "DEV-016 closes as NOT APPLICABLE: DEV-015 did not pass. | merge_commit_sha=x"
        for dep in (na, task("D16", "CANCELLED"), task("D16", "FAILED")):
            q = queue([dep, task("B", "BACKLOG", deps="D16")])
            action, _, detail = co.decide(q, NOW)
            self.assertEqual(action, "none", dep["status"])
            self.assertIn("held for the owner: B (D16", detail)
        # The owner accepts a not-applicable dependency explicitly.
        q = queue([na, task("B", "BACKLOG", deps="D16:ANY")])
        self.assertEqual(co.decide(q, NOW)[:2], ("promote", "B"))
        # The worker does not claim a READY dependent either.
        q = queue([na, task("B", "READY", deps="D16")])
        self.assertEqual(cw.decide(q, NOW)[0], "idle")
        self.assertEqual(cw.decide(queue([na, task("B", "READY", deps="D16 : any")]), NOW)[:2], ("claim", "B"))

    def test_answered_review_clarification_belongs_to_worker(self):
        q = queue([in_review()], [clar("REVIEW-A", "A", "ANSWERED")])
        self.assertEqual(co.decide(q, NOW)[0], "none")
        self.assertEqual(cw.decide(q, NOW)[:2], ("resume", "A"))

    def test_requeues_transient_block_after_cooldown(self):
        row = task("A", "BLOCKED", assigned="Claude", attempts=1)
        row.update(last_error="Transient, not a task failure: limit",
                   updated_at_utc=cw.utc_text(NOW - timedelta(minutes=90)))
        self.assertEqual(co.decide(queue([row]), NOW)[:2], ("requeue", "A"))
        row["updated_at_utc"] = cw.utc_text(NOW - timedelta(minutes=10))
        self.assertEqual(co.decide(queue([row]), NOW)[0], "none")
        # A usage limit is not a real attempt: used-up attempts do not strand the task...
        row.update(updated_at_utc=cw.utc_text(NOW - timedelta(hours=3)), attempt_count=2)
        self.assertEqual(co.decide(queue([row]), NOW)[:2], ("requeue", "A"))
        # ...but there is a ceiling, and a task at the ceiling does not hold the queue.
        row["attempt_count"] = co.MAX_TRANSIENT_ATTEMPTS
        self.assertEqual(co.decide(queue([row, task("B", "BACKLOG")]), NOW)[:2], ("promote", "B"))

    def test_waits_for_the_stated_reset_and_promotes_nothing_meanwhile(self):
        row = task("A", "BLOCKED", assigned="Claude", attempts=2)
        row.update(last_error="Transient, not a task failure: You've hit your weekly limit \u00b7 resets Dec 21, 2am "
                              "(Europe/Dublin)", updated_at_utc="2026-12-19T23:08:13Z")
        tasks = [row, task("B", "BACKLOG")]
        before, after = (datetime(2026, 12, 21, h, m, tzinfo=timezone.utc) for h, m in ((1, 59), (2, 0)))
        self.assertEqual(co.decide(queue(tasks), before)[0], "none")
        self.assertIn("2026-12-21T02:00:00Z", co.decide(queue(tasks), before)[2])
        self.assertEqual(co.decide(queue(tasks), after)[:2], ("requeue", "A"))

    def test_reset_time_formats(self):
        def due(message, blocked="2026-12-30T22:30:00Z"):
            return cw.utc_text(co.retry_at({"last_error": "Transient: " + message, "updated_at_utc": blocked}))
        self.assertEqual(due("resets 3:30am (Europe/Dublin)"), "2026-12-31T03:30:00Z")
        self.assertEqual(due("resets Jan 2, 12pm (Europe/Dublin)"), "2027-01-02T12:00:00Z")
        self.assertEqual(due("resets 11pm (Europe/Dublin)"), "2026-12-30T23:30:00Z")  # cool-down still applies
        self.assertEqual(due("no time given"), "2026-12-30T23:30:00Z")
        self.assertEqual(due("resets Feb 31, 2am (Europe/Dublin)"), "2026-12-30T23:30:00Z")


class WriteTests(unittest.TestCase):
    def test_promote_and_requeue(self):
        book = FakeBook(workbook_bytes([task("B", "BACKLOG")]))
        co.promote(book, "B")
        self.assertEqual(book.fetch().task("B")["status"], "READY")
        self.assertEqual(cw.decide(book.fetch(), NOW)[:2], ("claim", "B"))
        row = task("C", "BLOCKED", assigned="Claude", attempts=1)
        row["last_error"] = "Transient: x"
        book = FakeBook(workbook_bytes([row]))
        co.requeue(book, "C")
        row = book.fetch().task("C")
        self.assertEqual((row["status"], row["assigned_to"], row["max_attempts"]), ("READY", None, 3))

    def test_approval_sets_merge_ready_with_exact_head(self):
        book = FakeBook(workbook_bytes([in_review()]))
        result = co.review(book, book.fetch(), "A", reviewer=reviewer(APPROVE), details=details())
        row = book.fetch().task("A")
        self.assertEqual((result["verdict"], row["status"]), ("APPROVE", "MERGE_READY"))
        self.assertIn("approved_head_sha=" + HEAD, row["result_summary"])
        self.assertIn("approved_by=Claude-orchestrator", row["result_summary"])
        self.assertEqual(book.fetch().acceptance("A")[0]["review_status"], "PASS")
        self.assertEqual(cw.decide(book.fetch(), NOW)[:2], ("merge", "A"))

    def test_changes_requested_hand_back_to_worker_then_escalate(self):
        book = FakeBook(workbook_bytes([in_review()]))
        co.review(book, book.fetch(), "A", reviewer=reviewer(CHANGES), details=details())
        q = book.fetch()
        review_clar = [c for c in q.clarifications if c["asked_by"] == "Claude-orchestrator"]
        self.assertEqual((q.task("A")["status"], review_clar[0]["status"]), ("IN_REVIEW", "ANSWERED"))
        self.assertIn("Fix the tests", review_clar[0]["answer"])
        self.assertEqual(cw.decide(q, NOW)[0], "resume")
        # After MAX_REVIEW_ROUNDS rounds the owner decides.
        q.workbook["Clarifications"].cell(row=review_clar[0]["_row"], column=6).value = "RESOLVED"
        q = book.save(q, "worker resolved")
        co.review(book, q, "A", reviewer=reviewer(CHANGES), details=details())
        q = book.fetch()
        q.workbook["Clarifications"].cell(row=3, column=6).value = "RESOLVED"
        q = book.save(q, "worker resolved")
        co.review(book, q, "A", reviewer=reviewer(CHANGES), details=details())
        row = book.fetch().task("A")
        self.assertEqual(row["status"], "IN_REVIEW")
        self.assertTrue(row["last_error"].startswith("Needs owner review"))
        self.assertEqual(co.decide(book.fetch(), NOW)[0], "none")

    def test_non_research_files_escalate_without_running_the_reviewer(self):
        book = FakeBook(workbook_bytes([in_review()]))
        ran = []
        co.review(book, book.fetch(), "A", reviewer=lambda p, h: ran.append(1),
                  details=details(files=("docs/a.md", "config.yaml")))
        row = book.fetch().task("A")
        self.assertEqual((row["status"], ran), ("IN_REVIEW", []))
        self.assertIn("config.yaml", row["last_error"])
        self.assertIn("review_escalated_head=" + HEAD, row["result_summary"])

    def test_owner_question_escalates_without_running_the_reviewer(self):
        cases = [
            (in_review(result_summary="x | branch=b | owner_question=Is an abstain-only build OK?"), "Adds a study."),
            # DEV-017: the question was only in the PR text and the summary.
            (in_review(result_summary="ABSTAIN. Gate unmet (DEV-016 N/A); confirm this abstain-only build is "
                                      "acceptable. | branch=claude/dev-017-a1"), "Adds a tool."),
            (in_review(), "### Gate note\nNo strategy added. **Owner: please confirm this is acceptable.**"),
            (in_review(result_summary="AC-01 not delivered, so closing as not applicable needs owner acceptance."), ""),
        ]
        for row, body in cases:
            book = FakeBook(workbook_bytes([row]))
            ran = []
            co.review(book, book.fetch(), "A", reviewer=lambda p, h: ran.append(1), details=details(body=body))
            after = book.fetch().task("A")
            self.assertEqual((after["status"], ran), ("IN_REVIEW", []), body)
            self.assertTrue(after["last_error"].startswith("Needs owner review: Worker asked the owner"))
            self.assertEqual(co.decide(book.fetch(), NOW)[0], "none")

    def test_owner_followup_is_reviewed_and_does_not_hold_the_queue(self):
        choice = "Please confirm the 5% chance used here"
        row = in_review(result_summary="x | branch=b | owner_followup=" + choice)
        body = "Adds a study.\n\n## Later choices for the owner (not blocking)\n- " + choice
        book = FakeBook(workbook_bytes([row]))
        prompts = []

        def run(prompt, head):
            prompts.append(prompt)
            return reviewer(APPROVE)(prompt, head)

        co.review(book, book.fetch(), "A", reviewer=run, details=details(body=body))
        after = book.fetch().task("A")
        self.assertEqual(after["status"], "MERGE_READY")
        self.assertIn(choice, after["result_summary"])  # still there for the owner to read
        self.assertIn("recorded by the worker: " + choice, prompts[0])

    def test_owner_followup_does_not_hide_a_real_question(self):
        choice = "Which risk level?"
        for summary, body in (
                ("x | owner_question=Accept the gap? | owner_followup=" + choice, "Adds a study."),
                ("x | owner_followup=" + choice, choice + " Owner: please confirm the scope change."),
                ("Gate unmet, needs owner approval. | owner_followup=" + choice, "Adds a study.")):
            book = FakeBook(workbook_bytes([in_review(result_summary=summary)]))
            ran = []
            co.review(book, book.fetch(), "A", reviewer=lambda p, h: ran.append(1), details=details(body=body))
            self.assertEqual((book.fetch().task("A")["status"], ran), ("IN_REVIEW", []), summary)

    def test_plain_research_text_is_not_an_owner_question(self):
        body = "Results confirm this finding. Real capital stays the owner's decision. Strongest output: OWNER_REVIEW."
        book = FakeBook(workbook_bytes([in_review()]))
        co.review(book, book.fetch(), "A", reviewer=reviewer(APPROVE), details=details(body=body))
        self.assertEqual(book.fetch().task("A")["status"], "MERGE_READY")

    def test_moved_pr_head_is_not_approved(self):
        book = FakeBook(workbook_bytes([in_review()]))
        co.review(book, book.fetch(), "A", reviewer=reviewer(APPROVE), details=details(head="d" * 40))
        self.assertEqual(book.fetch().task("A")["status"], "IN_REVIEW")

    def test_usage_limit_during_review_never_escalates(self):
        limit = json.dumps({"is_error": True, "result": "You've hit your weekly limit \u00b7 resets 2am"})
        book = FakeBook(workbook_bytes([in_review()]))
        for _ in range(3):
            result = co.review(book, book.fetch(), "A", reviewer=lambda p, h: limit, details=details())
            self.assertEqual((result["action"], book.saves), ("review_deferred", []))
        self.assertEqual(co.decide(book.fetch(), NOW)[0], "review")

    def test_reviewer_failure_is_retried_once_then_left_to_owner(self):
        book = FakeBook(workbook_bytes([in_review(), task("B", "BACKLOG")]))
        result = co.review(book, book.fetch(), "A", reviewer=lambda p, h: "no verdict", details=details())
        self.assertEqual((result["action"], book.saves), ("review_failed", []))
        self.assertEqual(co.decide(book.fetch(), NOW)[0], "review")
        co.review(book, book.fetch(), "A", reviewer=lambda p, h: {"error": "crashed"}, details=details())
        row = book.fetch().task("A")
        self.assertEqual(row["status"], "IN_REVIEW")
        self.assertIn("review failed 2 times", row["last_error"])
        # Not reviewed again at this head, and nothing else is promoted while it waits for the owner.
        self.assertEqual(co.decide(book.fetch(), NOW)[:2], ("none", None))

    def test_owner_wait_does_not_start_claude(self):
        q = queue([in_review(result_summary="x | review_escalated_head=" + HEAD)])
        self.assertEqual(co.decide(q, NOW)[0], "none")
        self.assertEqual(cw.decide(q, NOW)[0], "wait")


class VerdictTests(unittest.TestCase):
    def test_approval_needs_every_criterion(self):
        verdict = dict(APPROVE, criteria=[{"id": "AC-01", "pass": True}])
        body = json.dumps({"result": "```json\n" + json.dumps(verdict) + "\n```"})
        self.assertEqual(co.parse_verdict(body, ["AC-01", "AC-02"])["verdict"], "CHANGES_REQUESTED")
        self.assertEqual(co.parse_verdict(body, ["AC-01"])["verdict"], "APPROVE")
        self.assertEqual(co.parse_verdict(json.dumps({"is_error": True, "result": "x"}), [])["verdict"], "ERROR")

    def test_review_tools_are_read_only(self):
        args = cw.claude_args("claude", co.REVIEW_ALLOWED_TOOLS, co.REVIEW_DISALLOWED_TOOLS, mode="default")
        allowed = args[args.index("--allowedTools") + 1].split(",")
        self.assertNotIn("Edit", allowed)
        self.assertNotIn("Write", allowed)
        self.assertIn("Edit", args[args.index("--disallowedTools") + 1].split(","))
        self.assertEqual(args[args.index("--permission-mode") + 1], "default")


if __name__ == "__main__":
    unittest.main()
