"""Automated orchestrator step for the Agent Worker Queue (owner-authorised 2026-12-11).

Runs inside the Claude worker's scheduled run, before the worker step, under the same
lock, so the orchestrator and the worker never write at the same time. One handoff
at most per run, and only in states the WorkerProtocol gives to the orchestrator:

1. IN_REVIEW (no unresolved blocking clarification): review the PR against the task's
   acceptance criteria with a read-only Claude Code reviewer, then
   - APPROVE  -> MERGE_READY with approved_by/approved_at_utc/approved_head_sha
                 (the worker then merges it with its usual head and check guards);
   - CHANGES  -> an ANSWERED blocking review clarification carrying the feedback
                 (the worker resumes the same branch), at most MAX_REVIEW_ROUNDS times;
   - otherwise, or when the PR touches anything outside research paths, it stays
     IN_REVIEW with last_error "Needs owner review", and is not reviewed again at that head.
2. BLOCKED with a transient error (e.g. a Claude usage limit): once the limit's stated reset
   time (or a cool-down) has passed -> READY again, with max_attempts raised by one because the
   run did not count as a real attempt (up to MAX_TRANSIENT_ATTEMPTS). Until then nothing is
   promoted, since any other task would hit the same limit.
3. Nothing in flight -> promote the best BACKLOG task whose dependencies are DONE and whose
   spec and acceptance rows are filled, to READY. A dependency that closed NOT APPLICABLE
   (or was CANCELLED/FAILED) holds its dependents for the owner (accept it with "ID:ANY").

Answering a worker's own OPEN clarification stays with the owner, and so does any question a
worker asks the owner in its result (owner_questions) or PR text: such a PR is escalated, never
approved, so it waits IN_REVIEW for the owner. Choices that only shape later work (owner_followups)
are recorded in result_summary and do not hold the PR. Set CLAUDE_ORCHESTRATOR=off
to disable this step. Nothing here touches production, real capital or the scanner.
"""

import json
import os
import re
import shutil
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import claude_worker as cw
from claude_worker import (ACTIVE, DONE, Stop, as_int, blocking, log, parse_utc, read_rows, text,
                           unmet_dependencies, utc_now, utc_text, write_row)

ORCHESTRATOR_NAME = "Claude-orchestrator"
MAX_IN_FLIGHT = int(os.getenv("CLAUDE_ORCHESTRATOR_MAX_IN_FLIGHT", "1"))
MAX_REVIEW_ROUNDS = int(os.getenv("CLAUDE_ORCHESTRATOR_REVIEW_ROUNDS", "2"))
REQUEUE_COOLDOWN = timedelta(minutes=60)
MAX_TRANSIENT_ATTEMPTS = 8  # hard ceiling on max_attempts, so a permanent "transient" error stops
IN_FLIGHT = {"READY", "CLAIMED", "IN_PROGRESS", "IN_REVIEW", "MERGE_READY"}
# Research deliverables can be approved automatically; anything else needs the owner.
AUTO_APPROVE_PATHS = ("docs/", "research/", "scripts/", "tests/")
REVIEW_ALLOWED_TOOLS = ("Read,Glob,Grep,Bash(git diff *),Bash(git log *),Bash(git show *),"
                        "Bash(python -m pytest *),Bash(python -m unittest *),Bash(python -m research.*),"
                        "Bash(ls *),Bash(dir *)")
REVIEW_DISALLOWED_TOOLS = "Edit,Write,NotebookEdit,WebFetch,WebSearch,Bash(git push *),Bash(git commit *)"
AUTHORISATION = "Owner authorised automated review, MERGE_READY and promotion for research tasks (2026-12-11)."


def enabled():
    return os.getenv("CLAUDE_ORCHESTRATOR", "on").lower() not in ("0", "off", "false", "no")


def priority_rank(task):
    priority = text(task["priority"]).upper()
    return int(priority[1]) if re.fullmatch(r"P[0-3]", priority) else 9


def spec_ready(queue, task):
    spec_id = text(task["task_spec_id"]) or text(task["task_id"])
    specs = [r for r in read_rows(queue.workbook["TaskSpecs"], "task_spec_id") if text(r["task_spec_id"]) == spec_id]
    if len(specs) != 1:
        return False
    spec = specs[0]
    if not all(text(spec.get(k)) for k in ("objective", "worker_instructions", "guardrails", "required_deliverable")):
        return False
    return any(text(a["criterion"]) for a in queue.acceptance(text(task["task_id"])))


# Phrases a worker uses to ask the owner something in prose (e.g. DEV-016, DEV-017). Escalating on a
# false match only leaves the PR to the owner, which is the safe direction.
OWNER_ASK = re.compile(
    r"please confirm|\bconfirm (?:whether|if)\b|\bconfirm (?:that )?this\b.{0,80}\b(?:acceptable|ok|okay|fine)\b"
    r"|\bowner(?:'s)? (?:acceptance|confirmation|sign-off)\b"
    r"|\b(?:needs?|requires?|awaiting|pending) (?:the )?owner(?:'s)? (?:approval|decision|input)\b"
    r"|\bowner:\s|\b(?:ask|asks|asking|for) the owner to\b|questions? for the owner", re.I)


def recorded_followups(task):
    """The non-blocking choices the worker recorded for the owner."""
    found = re.findall(re.escape(cw.FOLLOWUP_FIELD) + r"([^|]+)", text(task["result_summary"]))
    return [q.strip() for q in found[-1].split(";") if q.strip()] if found else []


def owner_question(task, pr):
    """The question a worker left for the owner in its result or PR text, or ''."""
    asked = re.findall(r"owner_question=([^|]+)", text(task["result_summary"]))
    if asked:
        return asked[-1].strip()
    for source in (text(task["result_summary"]), text(pr.get("body"))):
        for followup in recorded_followups(task):  # only the recorded text is exempt, nothing around it
            if len(followup) >= 15:  # a fragment such as "please confirm" must not blank out a real question
                source = source.replace(followup, "")
        match = OWNER_ASK.search(source)
        if match:
            start = max(source.rfind(".", 0, match.start()) + 1, source.rfind("\n", 0, match.start()) + 1)
            end = min(i for i in (source.find(".", match.end()), source.find("\n", match.end()), len(source)) if i >= 0)
            return source[start:end + 1].strip()
    return ""


def escalated_at(task):
    return re.findall(r"review_escalated_head=([0-9a-f]{40})", text(task["result_summary"]))


RESET_AT = re.compile(r"resets (?:at )?(?:([A-Z][a-z]{2}) (\d{1,2})(?:,| at)? )?(\d{1,2})(?::(\d{2}))? ?([ap]m)"
                      r"(?: \(([A-Za-z_/+-]+)\))?")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def retry_at(task):
    """When a transient BLOCKED task may run again: the reset time named in the error
    ("resets Dec 21, 2am (Europe/Dublin)"), never sooner than the cool-down. None if undated."""
    blocked = parse_utc(task["updated_at_utc"])
    if not blocked:
        return None
    earliest = blocked + REQUEUE_COOLDOWN
    match = RESET_AT.search(text(task["last_error"]))
    if not match:
        return earliest
    month, day, hour, minute, half, zone = match.groups()
    try:
        tz = ZoneInfo(zone) if zone else None
    except Exception:  # Windows without tzdata: the message uses this machine's own zone
        tz = None
    try:
        local = blocked.astimezone(tz)
        reset = datetime(local.year, MONTHS.index(month) + 1 if month else local.month,
                         int(day) if day else local.day,
                         int(hour) % 12 + (12 if half == "pm" else 0), int(minute or 0))
        if month and reset < local.replace(tzinfo=None) - timedelta(days=180):
            reset = reset.replace(year=reset.year + 1)
        elif not month and reset <= local.replace(tzinfo=None):
            reset += timedelta(days=1)
        reset = reset.replace(tzinfo=tz) if tz else reset.astimezone()
        return max(earliest, reset.astimezone(timezone.utc))
    except ValueError:
        return earliest


def decide(queue, now=None):
    """Return (action, task_id, detail) for the orchestrator. Pure: no I/O."""
    now = now or utc_now()
    statuses = {text(t["task_id"]): text(t["status"]).upper() for t in queue.tasks}
    open_tasks = {tid for tid, s in statuses.items() if s not in (DONE, "CANCELLED")}
    for clar in queue.clarifications:
        if blocking(clar) and text(clar["task_id"]) in open_tasks and \
                text(clar["status"]).upper() in ("OPEN", "ANSWERED"):
            return "none", text(clar["task_id"]), "unresolved blocking clarification " + text(clar["clarification_id"])
    if any(s in ACTIVE or s == "MERGE_READY" for s in statuses.values()):
        return "none", None, "worker owns the queue"

    review = sorted((as_int(t["queue_order"], 10**9), text(t["task_id"])) for t in queue.tasks
                    if statuses[text(t["task_id"])] == "IN_REVIEW" and text(t["pr_url"])
                    and text(t["commit_sha"]) not in escalated_at(t))
    if review:
        return "review", review[0][1], "IN_REVIEW"
    if any(s == "IN_REVIEW" for s in statuses.values()):
        return "none", None, "IN_REVIEW waits for the owner"

    waiting = None
    for task in sorted(queue.tasks, key=lambda t: as_int(t["queue_order"], 10**9)):
        if statuses[text(task["task_id"])] != "BLOCKED" or not text(task["last_error"]).startswith("Transient") \
                or as_int(task["attempt_count"]) >= MAX_TRANSIENT_ATTEMPTS:
            continue
        due = retry_at(task)
        if due and now >= due:
            return "requeue", text(task["task_id"]), "transient BLOCKED"
        if due and waiting is None:
            waiting = "waiting until " + utc_text(due) + " to retry " + text(task["task_id"])
    if waiting:
        return "none", None, waiting

    if sum(s in IN_FLIGHT for s in statuses.values()) >= MAX_IN_FLIGHT:
        return "none", None, "enough work in flight"
    eligible, held = [], []
    by_id = {text(t["task_id"]): t for t in queue.tasks}
    for task in queue.tasks:
        task_id = text(task["task_id"])
        if statuses[task_id] != "BACKLOG" or text(task["assigned_to"]):
            continue
        if as_int(task["attempt_count"]) >= as_int(task["max_attempts"]):
            continue
        if text(task["repo_url"]).removesuffix(".git").rstrip("/") != cw.REPO_URL:
            continue
        unmet = unmet_dependencies(task, by_id)
        if any(reason.endswith("NOT APPLICABLE") or reason.endswith(("CANCELLED", "FAILED")) for reason in unmet):
            held.append(task_id + " (" + ", ".join(unmet) + ")")
        if unmet or not spec_ready(queue, task):
            continue
        eligible.append((priority_rank(task), as_int(task["queue_order"], 10**9), task_id))
    if eligible:
        return "promote", min(eligible)[2], "BACKLOG with dependencies DONE"
    return "none", None, "nothing to promote" + ("; held for the owner: " + "; ".join(held) if held else "")


# ------------------------------------------------------------------------- writes

def owned(book, task_id, status):
    queue = book.fetch()
    task = queue.task(task_id)
    if text(task["status"]).upper() != status:
        raise Stop(task_id + " changed state to " + text(task["status"]) + " before the orchestrator wrote")
    return queue, task


def promote(book, task_id):
    queue, task = owned(book, task_id, "BACKLOG")
    now = utc_now()
    write_row(queue.workbook["Tasks"], task["_row"], {"status": "READY", "updated_at_utc": utc_text(now)})
    book.save(queue, "promote " + task_id)
    log("promoted", task_id=task_id)
    return {"action": "promoted", "task_id": task_id}


def requeue(book, task_id):
    queue, task = owned(book, task_id, "BLOCKED")
    now = utc_now()
    write_row(queue.workbook["Tasks"], task["_row"], {
        "status": "READY", "assigned_to": None, "claimed_at_utc": None, "lease_until_utc": None,
        "max_attempts": min(MAX_TRANSIENT_ATTEMPTS, max(as_int(task["max_attempts"]), as_int(task["attempt_count"])) + 1),
        "last_error": "Re-queued by " + ORCHESTRATOR_NAME + " after: " + text(task["last_error"])[:400],
        "updated_at_utc": utc_text(now)})
    book.save(queue, "requeue " + task_id)
    log("requeued", task_id=task_id)
    return {"action": "requeued", "task_id": task_id}


def review_rounds(queue, task_id):
    return sum(1 for c in queue.clarifications
               if text(c["task_id"]) == task_id and text(c["asked_by"]) == ORCHESTRATOR_NAME)


def publish_verdict(book, task_id, head, verdict):
    """One save carrying the whole handoff, after checking the task did not move."""
    queue, task = owned(book, task_id, "IN_REVIEW")
    if text(task["commit_sha"]) != head:
        raise Stop(task_id + " head changed during review")
    now = utc_now()
    outcome = verdict["verdict"]
    summary = text(task["result_summary"])
    notes = text(verdict.get("summary"))[:300].replace("|", "/")
    for row in queue.acceptance(task_id):
        found = [c for c in verdict.get("criteria", []) if text(c.get("id")) == text(row["criterion_id"])]
        if found:
            write_row(queue.workbook["Acceptance"], row["_row"], {
                "review_status": "PASS" if found[0].get("pass") is True else "FAIL",
                "evidence_link": text(task["pr_url"]),
                "reviewer_notes": (ORCHESTRATOR_NAME + " at " + head[:12] + ": " + text(found[0].get("evidence")))[:1000]})
    values = {"updated_at_utc": utc_text(now)}
    if outcome == "APPROVE":
        values.update(status="MERGE_READY", last_error=None, result_summary=summary
                      + " | approved_by=" + ORCHESTRATOR_NAME + " approved_at_utc=" + utc_text(now)
                      + " approved_head_sha=" + head + " review=" + notes)
    elif outcome == "CHANGES_REQUESTED":
        sheet = queue.workbook["Clarifications"]
        clar_id = "REVIEW-" + re.sub(r"[^A-Z0-9]+", "", task_id.upper()) + "-" + now.strftime("%Y%m%d%H%M%S")
        write_row(sheet, cw.first_empty_row(sheet, "clarification_id"), {
            "clarification_id": clar_id, "task_id": task_id, "asked_by": ORCHESTRATOR_NAME,
            "asked_at_utc": utc_text(now), "blocking": "YES", "status": "ANSWERED",
            "question": "Review of " + text(task["pr_url"]) + " at " + head + ": changes requested.",
            "context": notes, "answer": text(verdict.get("feedback"))[:4000],
            "answered_by": ORCHESTRATOR_NAME, "answered_at_utc": utc_text(now),
            "decision_evidence": AUTHORISATION, "checkpoint_ref": "PR head " + head})
        values.update(result_summary=summary + " | review_changes_requested_head=" + head)
    else:
        values.update(last_error=("Needs owner review: " + text(verdict.get("summary")))[:2000],
                      result_summary=summary + " | review_escalated_head=" + head)
    write_row(queue.workbook["Tasks"], task["_row"], values)
    book.save(queue, "review " + outcome.lower() + " " + task_id)
    log("reviewed", task_id=task_id, verdict=outcome, head=head)
    return {"action": "reviewed", "task_id": task_id, "verdict": outcome, "head": head}


# ------------------------------------------------------------------------- review

def protected_files(files):
    return [f for f in files if not f.startswith(AUTO_APPROVE_PATHS)]


def build_review_prompt(task, spec, acceptance, base, head, files, pr_body=""):
    lines = [
        "You are the Crypto Radar orchestrator, reviewing a worker's pull request before merge.",
        "The current directory is a read-only checkout of the PR head " + head + ". Base: origin/" + base + ".",
        "Inspect the change with `git diff origin/" + base + "...HEAD` and by reading files. Do not edit anything.",
        "Run the tests the PR adds or changes (python -m unittest <modules>; pytest is not installed) and report the result.",
        "If the PR has a real-data runner or gated real-data tests and the data below is available, run them",
        "(write outputs only under the worktree's data/ folder) and judge the real results, not just synthetic ones.",
    ] + cw.data_rules() + [
        "",
        "Task " + text(task["task_id"]) + ": " + text(task["title"]),
        "## Objective\n" + text(spec.get("objective")),
        "## Instructions given to the worker\n" + text(spec.get("worker_instructions")),
        "## Guardrails (any breach means CHANGES_REQUESTED or ESCALATE)\n" + text(spec.get("guardrails")),
        "## Required deliverable\n" + text(spec.get("required_deliverable")),
        "## Worker's summary\n" + text(task["result_summary"]),
        "## PR description\n" + text(pr_body)[:6000],
        "## Changed files\n" + "\n".join(files),
        "## Acceptance criteria",
    ]
    lines += ["- " + text(a["criterion_id"]) + ": " + text(a["criterion"]) for a in acceptance]
    lines += [
        "",
        "## How to decide",
        "- APPROVE only if every acceptance criterion is met with evidence in the PR, the tests pass, no guardrail",
        "  is breached, nothing touches production, trading or the scanner, and no claim is unsupported.",
        "- CHANGES_REQUESTED if the worker can fix the gaps on the same branch; give concrete, actionable feedback.",
        "- ESCALATE if the owner must decide (scope change, guardrail question, real-money or production impact),",
        "  or if the worker asks the owner to confirm, accept or decide anything about this PR. Never answer it yourself.",
        "- A later choice for the owner (listed below, or a suggested next step) is not a reason to escalate if the PR",
        "  states the assumption it used and no answer could change this deliverable or whether it may be merged.",
        "  If an answer could change either, or it concerns money, production or a guardrail, ESCALATE.",
        "- If gated real-data tests cannot run only because their input files are missing here, say so in tests;",
        "  that alone is not a reason to escalate.",
        "Later choices recorded by the worker: " + ("; ".join(recorded_followups(task)) or "none"),
        "- Judge the work on evidence; do not reward length. Missing evidence is a failed criterion.",
        "",
        "Finish with exactly one fenced ```json block, nothing after it:",
        '{"verdict": "APPROVE" | "CHANGES_REQUESTED" | "ESCALATE",',
        ' "criteria": [{"id": "AC-01", "pass": true | false, "evidence": "<=300 chars"}],',
        ' "tests": "what you ran and the result",',
        ' "summary": "<=300 chars overall assessment",',
        ' "feedback": "for CHANGES_REQUESTED: numbered, actionable fixes for the worker"}',
    ]
    return "\n".join(lines)


def parse_verdict(output, criterion_ids):
    try:
        envelope = json.loads(output)
        body = envelope.get("result", "") if isinstance(envelope, dict) else output
        if isinstance(envelope, dict) and envelope.get("is_error"):
            return {"verdict": "ERROR", "summary": "Reviewer error: " + text(body)[:300]}
    except json.JSONDecodeError:
        body = output
    matches = cw.RESULT_PATTERN.findall(body or "")
    try:
        verdict = json.loads(matches[-1]) if matches else None
    except json.JSONDecodeError:
        verdict = None
    if not isinstance(verdict, dict) or verdict.get("verdict") not in ("APPROVE", "CHANGES_REQUESTED", "ESCALATE"):
        return {"verdict": "ERROR", "summary": "Reviewer returned no valid verdict"}
    passed = {text(c.get("id")) for c in verdict.get("criteria", []) if c.get("pass") is True}
    if verdict["verdict"] == "APPROVE" and not set(criterion_ids) <= passed:
        verdict["verdict"] = "CHANGES_REQUESTED"
        verdict["feedback"] = (text(verdict.get("feedback")) + "\nNot every acceptance criterion was shown as met: "
                               + ", ".join(sorted(set(criterion_ids) - passed))).strip()
    return verdict


def pr_details(pr_url):
    match = re.fullmatch(re.escape(cw.REPO_URL) + r"/pull/(\d+)", pr_url)
    if not match:
        raise Stop("Not a PR of " + cw.REPO_URL + ": " + pr_url)
    number = match.group(1)
    with cw.github_session() as session:
        pr = cw.github(session, "GET", "/pulls/" + number)
        pr.raise_for_status()
        files = cw.github(session, "GET", "/pulls/" + number + "/files", params={"per_page": 100})
        files.raise_for_status()
    return pr.json(), [f["filename"] for f in files.json()]


def run_reviewer(prompt, head):
    path = cw.WORKSPACES / ("review-" + head[:12])
    cw.git("fetch", "origin")  # the head is on a pushed worker branch
    if path.exists():
        cw.run(["git", "worktree", "remove", "--force", str(path)], cwd=cw.REPO_ROOT, check=False)
        shutil.rmtree(path, ignore_errors=True)
    cw.WORKSPACES.mkdir(parents=True, exist_ok=True)
    cw.git("worktree", "add", "--detach", str(path), head)
    try:
        args = cw.claude_args(os.getenv("CLAUDE_EXECUTABLE", "claude"), REVIEW_ALLOWED_TOOLS,
                              REVIEW_DISALLOWED_TOOLS, mode="default")
        return cw.run_claude(prompt, path, args=args, parse=lambda out: out)
    finally:
        cw.run(["git", "worktree", "remove", "--force", str(path)], cwd=cw.REPO_ROOT, check=False)


def review(book, queue, task_id, reviewer=None, details=None):
    task = queue.task(task_id)
    head, base = text(task["commit_sha"]), text(task["base_branch"]) or "main"
    pr, files = (details or pr_details)(text(task["pr_url"]))
    if pr.get("state") != "open" or pr["base"]["ref"] != base or pr["head"]["sha"] != head:
        return publish_verdict(book, task_id, head, {"verdict": "ESCALATE", "summary":
                               "PR is not open on " + base + " at the recorded commit_sha " + head})
    question = owner_question(task, pr)
    if question:  # the worker asked the owner: the reviewer must not answer it by approving
        return publish_verdict(book, task_id, head, {"verdict": "ESCALATE", "summary":
                               "Worker asked the owner: " + question[:250]})
    risky = protected_files(files)
    if risky:
        return publish_verdict(book, task_id, head, {"verdict": "ESCALATE", "summary":
                               "PR changes files outside research paths: " + ", ".join(risky)[:250]})
    acceptance = queue.acceptance(task_id)
    prompt = build_review_prompt(task, queue.spec(text(task["task_spec_id"]) or task_id), acceptance, base, head, files,
                                 pr.get("body"))
    try:
        output = (reviewer or run_reviewer)(prompt, head)
    except Exception as exc:
        output = {"error": type(exc).__name__ + ": " + str(exc)}
    if not isinstance(output, str):  # run_claude's own failure dict (e.g. the CLI exited), or a crash
        return review_failed(book, task_id, head, text(output.get("error")))
    verdict = parse_verdict(output, [text(a["criterion_id"]) for a in acceptance])
    if verdict["verdict"] == "ERROR":
        return review_failed(book, task_id, head, text(verdict.get("summary")))
    clear_failures(head)
    if verdict["verdict"] == "CHANGES_REQUESTED" and review_rounds(queue, task_id) >= MAX_REVIEW_ROUNDS:
        verdict = dict(verdict, verdict="ESCALATE", summary="Still not accepted after "
                       + str(MAX_REVIEW_ROUNDS) + " review rounds. " + text(verdict.get("summary")))
    return publish_verdict(book, task_id, head, verdict)


MAX_REVIEW_FAILURES = 2


def failures_path():
    return cw.WORKER_ROOT / "state" / "review-failures.json"


def load_failures():
    try:
        return json.loads(failures_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def clear_failures(head):
    failures = load_failures()
    if failures.pop(head, None) is not None:
        failures_path().write_text(json.dumps(failures), encoding="utf-8")


def review_failed(book, task_id, head, detail):
    """A reviewer run that gives no verdict is retried on the next run, but only
    MAX_REVIEW_FAILURES times per PR head; then the PR is left to the owner, so a broken
    review never re-runs Claude every 15 minutes. A Claude usage limit is not counted."""
    if cw.USAGE_LIMIT.search(detail):  # not the PR's fault: try again next run, never hand it to the owner
        log("review_deferred", task_id=task_id, head=head, detail=detail[:300])
        return {"action": "review_deferred", "task_id": task_id}
    failures = load_failures()
    failures[head] = failures.get(head, 0) + 1
    failures_path().parent.mkdir(parents=True, exist_ok=True)
    failures_path().write_text(json.dumps(failures), encoding="utf-8")
    log("review_failed", task_id=task_id, head=head, failures=failures[head], detail=detail[:300])
    if failures[head] < MAX_REVIEW_FAILURES:
        return {"action": "review_failed", "task_id": task_id}
    return publish_verdict(book, task_id, head, {"verdict": "ESCALATE", "summary":
                           "Automated review failed " + str(failures[head]) + " times: " + detail[:200]})


def orchestrate(book, queue, dry_run=False):
    """At most one orchestrator handoff. Returns the result dict, or None if nothing was done."""
    if not enabled():
        return None
    action, task_id, detail = decide(queue)
    log("orchestrator_decision", action=action, task_id=task_id, detail=detail, dry_run=dry_run)
    if dry_run or action == "none":
        return None
    if action == "promote":
        return promote(book, task_id)
    if action == "requeue":
        return requeue(book, task_id)
    return review(book, queue, task_id)
