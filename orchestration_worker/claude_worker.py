"""Scheduled Claude worker for the Drive "Agent Worker Queue" workbook.

One run (every 15 minutes from Windows Task Scheduler, never overlapping):

1. Download the workbook and decide what the worker owns, following the
   WorkerProtocol sheet (schema 2.5):
   - blocking OPEN clarification, IN_REVIEW, BACKLOG -> orchestrator owns: the worker does
     not write (claude_orchestrator.py runs first in the same run and handles those);
   - MERGE_READY -> verify the exact approved head and merge, then DONE;
   - unresolved blocking ANSWERED clarification -> resume that task;
   - otherwise claim the best eligible READY task.
2. Claude Code (headless) does the coding in an isolated git worktree. It
   never pushes; this controller pushes the branch and opens the PR.
3. Every handoff is published in one workbook save, guarded by the workbook's
   content md5 observed at download. A stale write is dropped, never retried.

The controller is the only thing that writes to the workbook.
"""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

WORKBOOK_FILE_ID = os.getenv("CLAUDE_WORKER_WORKBOOK_ID", "1cAPiQ2IkfaK9o7VNEfNQvGRifyIabJSd")
WORKER_NAME = os.getenv("CLAUDE_WORKER_NAME", "Claude")
REPO_URL = "https://github.com/mariopiorusso/crypto-radar"
LEASE = timedelta(hours=2)
HEARTBEAT_SECONDS = 600
CLAUDE_TIMEOUT_SECONDS = int(os.getenv("CLAUDE_WORKER_TIMEOUT_SECONDS", str(100 * 60)))
DRIVE_API = "https://www.googleapis.com/drive/v3"
UPLOAD_API = "https://www.googleapis.com/upload/drive/v3"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

ACTIVE = {"CLAIMED", "IN_PROGRESS"}
DONE = "DONE"

WORKER_ROOT = Path(__file__).resolve().parent
REPO_ROOT = WORKER_ROOT.parent
WORKSPACES = WORKER_ROOT / "workspaces"
LOG_DIR = WORKER_ROOT / "logs"


class StaleWrite(Exception):
    """The workbook changed since it was read; the edit is discarded."""


class Stop(Exception):
    """Stop the run safely without writing."""


# --------------------------------------------------------------------------- time

def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def utc_text(value):
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(value):
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def log(event, **fields):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    line = json.dumps(dict(at=utc_text(utc_now()), event=event, **fields), ensure_ascii=False, default=str)
    with (LOG_DIR / "claude-worker.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    print(line, flush=True)


# ---------------------------------------------------------------------- workbook

def text(value):
    return "" if value is None else str(value).strip()


def as_int(value, default=0):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def header_map(sheet):
    first = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True))
    return {text(name): index + 1 for index, name in enumerate(first) if text(name)}


def read_rows(sheet, key):
    names = header_map(sheet)
    rows = []
    for number in range(2, sheet.max_row + 1):
        values = {name: sheet.cell(row=number, column=column).value for name, column in names.items()}
        if text(values.get(key)):
            values["_row"] = number
            rows.append(values)
    return rows


def write_row(sheet, row_number, values):
    names = header_map(sheet)
    missing = set(values) - set(names)
    if missing:
        raise ValueError("Workbook columns missing: " + ", ".join(sorted(missing)))
    for name, value in values.items():
        sheet.cell(row=row_number, column=names[name]).value = value


def first_empty_row(sheet, key):
    column = header_map(sheet)[key]
    for number in range(2, sheet.max_row + 2):
        if not text(sheet.cell(row=number, column=column).value):
            return number
    return sheet.max_row + 1


@dataclass
class Queue:
    workbook: object
    version: str
    tasks: list = field(default_factory=list)
    clarifications: list = field(default_factory=list)

    @classmethod
    def load(cls, content, version):
        from openpyxl import load_workbook
        workbook = load_workbook(io.BytesIO(content), data_only=False)
        protocol = {text(r[0]): text(r[1]) for r in workbook["WorkerProtocol"].iter_rows(min_row=2, values_only=True) if r and r[0]}
        if protocol.get("schema_version") != "2.5":
            raise Stop("Unsupported WorkerProtocol schema_version " + repr(protocol.get("schema_version")))
        return cls(workbook, version, read_rows(workbook["Tasks"], "task_id"),
                   read_rows(workbook["Clarifications"], "clarification_id"))

    def task(self, task_id):
        matches = [t for t in self.tasks if text(t["task_id"]) == task_id]
        if len(matches) != 1:
            raise Stop("Task " + task_id + " missing or duplicated")
        return matches[0]

    def spec(self, task_spec_id):
        for row in read_rows(self.workbook["TaskSpecs"], "task_spec_id"):
            if text(row["task_spec_id"]) == task_spec_id:
                return row
        raise Stop("TaskSpec " + task_spec_id + " missing")

    def acceptance(self, task_id):
        return [r for r in read_rows(self.workbook["Acceptance"], "task_id") if text(r["task_id"]) == task_id]


class Workbook:
    """Drive download/upload with a version guard, using the scanner's OAuth sign-in.

    A worker run can last two hours, longer than one Google access token (one hour), and
    the heartbeat thread shares the HTTP session. So every request goes through `request`,
    which serialises access, renews the token before it expires or after a 401, and retries
    dropped connections. Writes stay idempotent through the content md5 (see `save`)."""

    TOKEN_MAX_AGE = 40 * 60  # Google access tokens expire after about an hour
    RETRIES = 3

    def __init__(self, client):
        self.client = client
        self.session = client.session
        self.lock = threading.RLock()
        self.authorized_at = time.monotonic()

    def reauthorize(self):
        self.client.refresh_authorization()
        self.session = self.client.session
        self.authorized_at = time.monotonic()

    def request(self, method, url, retry=True, **kwargs):
        import requests
        attempts = self.RETRIES if retry else 1
        with self.lock:
            for attempt in range(attempts):
                try:
                    if time.monotonic() - self.authorized_at > self.TOKEN_MAX_AGE:
                        self.reauthorize()
                    response = self.session.request(method, url, **kwargs)
                    if response.status_code == 401:
                        self.reauthorize()
                        response = self.session.request(method, url, **kwargs)
                    if response.status_code < 500 or attempt == attempts - 1:
                        return response
                except (requests.ConnectionError, requests.Timeout):
                    if attempt == attempts - 1:
                        raise
                time.sleep(5 * (attempt + 1))

    def metadata(self):
        response = self.request("GET", DRIVE_API + "/files/" + WORKBOOK_FILE_ID, params={
            "fields": "id,name,md5Checksum,modifiedTime,trashed,capabilities(canEdit)",
            "supportsAllDrives": "true"}, timeout=30)
        response.raise_for_status()
        data = response.json()
        if data.get("trashed") or not data.get("capabilities", {}).get("canEdit"):
            raise Stop("Workbook is trashed or not writable by this sign-in")
        return data

    def fetch(self, attempts=3):
        """Download a consistent copy. The guard token is the content md5, not Drive's
        `version`, which also moves on Drive's own post-upload metadata updates."""
        for attempt in range(attempts):
            meta = self.metadata()
            response = self.request("GET", DRIVE_API + "/files/" + WORKBOOK_FILE_ID,
                                    params={"alt": "media", "supportsAllDrives": "true"}, timeout=60)
            response.raise_for_status()
            if hashlib.md5(response.content).hexdigest() == meta.get("md5Checksum"):
                return Queue.load(response.content, meta["md5Checksum"])
            time.sleep(5 * (attempt + 1))  # reads may be retried; writes never are
        raise StaleWrite("Workbook kept changing during download")

    def save(self, queue, reason):
        """Upload once the md5 still matches the read. If the connection drops mid-upload,
        the md5 tells whether our bytes landed (done) or not (upload again); any other md5
        means someone else wrote: StaleWrite, never overwritten."""
        buffer = io.BytesIO()
        queue.workbook.save(buffer)
        ours = hashlib.md5(buffer.getvalue()).hexdigest()
        with self.lock:
            for attempt in range(self.RETRIES):
                current = self.metadata().get("md5Checksum")
                if current == ours and attempt:
                    break
                if current != queue.version:
                    raise StaleWrite("Workbook changed since it was read (" + reason + ")")
                try:
                    response = self.request("PATCH", UPLOAD_API + "/files/" + WORKBOOK_FILE_ID, retry=False, params={
                        "uploadType": "media", "supportsAllDrives": "true", "fields": "id,md5Checksum"},
                        data=buffer.getvalue(), headers={"Content-Type": XLSX_MIME}, timeout=120)
                except Exception as exc:
                    if attempt == self.RETRIES - 1:
                        raise
                    log("workbook_upload_retry", reason=reason, error=type(exc).__name__)
                    time.sleep(10 * (attempt + 1))
                    continue
                if response.status_code >= 500 and attempt < self.RETRIES - 1:
                    time.sleep(10 * (attempt + 1))
                    continue
                response.raise_for_status()
                uploaded = response.json()
                if uploaded.get("id") != WORKBOOK_FILE_ID or uploaded.get("md5Checksum") != ours:
                    raise RuntimeError("Workbook upload readback failed")
                break
        log("workbook_saved", reason=reason)
        # Re-read after publication, as the protocol requires.
        return self.fetch()


# ---------------------------------------------------------------------- decision

def blocking(clar):
    return text(clar.get("blocking")).upper() in ("YES", "Y", "TRUE", "1")


# A DONE task whose result says it closed as NOT APPLICABLE (its gate was not met) delivered nothing
# its dependents can build on. Legacy rows only say so in prose, hence the loose match; a false match
# only holds a dependent back. The owner can accept such a dependency by writing it as "DEV-016:ANY".
NOT_APPLICABLE = re.compile(r"\bnot[ _-]applicable\b", re.I)


def deps_of(task):
    return [d.strip() for d in re.split(r"[;,]", text(task["depends_on_task_ids"])) if d.strip()]


def unmet_dependencies(task, tasks_by_id):
    """Reasons the task's dependencies do not let it start; empty means it may start.
    A dependency must be DONE, and not closed as NOT APPLICABLE unless written as ID:ANY.
    CANCELLED, FAILED or missing dependencies never count."""
    unmet = []
    for dep in deps_of(task):
        dep_id, _, mode = (part.strip() for part in dep.partition(":"))
        row = tasks_by_id.get(dep_id)
        status = text(row["status"]).upper() if row else "MISSING"
        if status != DONE:
            unmet.append(dep_id + " is " + status)
        elif mode.upper() != "ANY" and NOT_APPLICABLE.search(text(row["result_summary"])):
            unmet.append(dep_id + " closed NOT APPLICABLE")
    return unmet


def decide(queue, now=None, worker=WORKER_NAME):
    """Return (action, task_id, detail). Pure: no I/O, no writes."""
    now = now or utc_now()
    statuses = {text(t["task_id"]): text(t["status"]).upper() for t in queue.tasks}
    open_tasks = {tid for tid, s in statuses.items() if s not in (DONE, "CANCELLED")}

    for clar in queue.clarifications:
        if blocking(clar) and text(clar["status"]).upper() == "OPEN" and text(clar["task_id"]) in open_tasks:
            return "wait", text(clar["task_id"]), "blocking OPEN clarification " + text(clar["clarification_id"])

    answered = {}
    for clar in queue.clarifications:
        if blocking(clar) and text(clar["status"]).upper() == "ANSWERED" and text(clar["task_id"]) in open_tasks:
            answered.setdefault(text(clar["task_id"]), text(clar["clarification_id"]))

    for task in queue.tasks:
        if statuses[text(task["task_id"])] in ACTIVE:
            owner = text(task["assigned_to"])
            if owner == worker and text(task["task_id"]) in answered:
                # A clarification keeps the task IN_PROGRESS (protocol): resume it, it is not orphaned.
                return "resume", text(task["task_id"]), answered[text(task["task_id"])]
            if owner == worker:
                return "orphaned", text(task["task_id"]), "own task left " + statuses[text(task["task_id"])] + " by an earlier run"
            return "wait", text(task["task_id"]), "task active for " + (owner or "unknown worker")

    merge = sorted((as_int(t["queue_order"], 10**9), text(t["task_id"])) for t in queue.tasks
                   if statuses[text(t["task_id"])] == "MERGE_READY")
    if merge:
        return "merge", merge[0][1], "MERGE_READY"

    if answered:
        task_id, clar_id = next(iter(answered.items()))
        return "resume", task_id, clar_id

    review = [tid for tid, s in statuses.items() if s == "IN_REVIEW"]
    if review:
        return "wait", review[0], "IN_REVIEW belongs to the orchestrator"

    eligible = []
    for task in queue.tasks:
        task_id = text(task["task_id"])
        if statuses[task_id] != "READY" or text(task["assigned_to"]):
            continue
        if as_int(task["attempt_count"]) >= as_int(task["max_attempts"]):
            continue
        if unmet_dependencies(task, {text(t["task_id"]): t for t in queue.tasks}):
            continue
        priority = text(task["priority"]).upper()
        rank = int(priority[1]) if re.fullmatch(r"P[0-3]", priority) else 9
        eligible.append((rank, as_int(task["queue_order"], 10**9), task_id))
    if eligible:
        return "claim", min(eligible)[2], "READY"
    return "idle", None, "no eligible work"


# ------------------------------------------------------------------------- shell

def run(args, cwd=None, timeout=300, check=True, env=None):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=timeout, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if check and result.returncode:
        raise RuntimeError(" ".join(args[:3]) + " failed: " + (result.stderr or result.stdout)[-800:])
    return result.stdout.strip()


def git(*args, cwd=REPO_ROOT, timeout=300):
    return run(["git", *args], cwd=cwd, timeout=timeout)


def branch_name(task_id, attempt):
    return "claude/" + re.sub(r"[^a-z0-9-]+", "-", task_id.lower()).strip("-") + "-a" + str(attempt)


def prepare_worktree(task_id, branch, base):
    # One worktree per attempt: a retry gets a fresh branch and folder; a resume reuses its own.
    path = WORKSPACES / re.sub(r"[^A-Za-z0-9_-]+", "-", branch.removeprefix("claude/"))
    git("fetch", "origin", base)
    if path.exists():
        if git("rev-parse", "--abbrev-ref", "HEAD", cwd=path) != branch:
            raise RuntimeError("Existing worktree is on a different branch")
        return path
    WORKSPACES.mkdir(parents=True, exist_ok=True)
    remote = run(["git", "ls-remote", "--heads", "origin", branch], cwd=REPO_ROOT)
    if remote:
        git("fetch", "origin", branch)
        git("worktree", "add", "-B", branch, str(path), "origin/" + branch)
    else:
        git("worktree", "add", "-B", branch, str(path), "origin/" + base)
    return path


# ------------------------------------------------------------------------ claude

USAGE_LIMIT = re.compile(r"hit your .*limit|usage limit|rate limit", re.I)
RESULT_PATTERN = re.compile(r"```json\s*(\{.*?\})\s*```", re.S)


def data_dirs():
    """Owner-PC research data that Claude Code may read (never write or commit), e.g. the
    snapshot extract that offline research tasks must run on. Semicolon-separated; only
    existing folders are passed. Owner-approved 2026-12-11."""
    raw = os.getenv("CLAUDE_WORKER_DATA_DIRS", "C:/cradar-snap002")
    return [d.strip() for d in raw.split(";") if d.strip() and Path(d.strip()).is_dir()]


def data_env(dirs=None):
    """Environment that lets gated real-data tests find the snapshot-002 extract."""
    for root in (data_dirs() if dirs is None else dirs):
        work = Path(root) / "work"
        if (work / "episodes.json").is_file():
            return {"CRADAR_SNAP002_WORKDIR": str(work)}
    return {}


def data_rules(dirs=None):
    dirs = data_dirs() if dirs is None else dirs
    if not dirs:
        return []
    return ["- Local research data you may READ (never modify, move, delete or commit anything there): "
            + "; ".join(dirs) + ". " + ("CRADAR_SNAP002_WORKDIR is set to the CRADAR-SNAPSHOT-002 extract; run the "
            "real-data steps and gated tests on it and report the real results." if data_env(dirs) else "")]


def build_prompt(task, spec, acceptance, branch, clarifications=()):
    lines = [
        "You are the Crypto Radar worker. Work only in the current directory, a git worktree on branch "
        + branch + ".",
        "Task " + text(task["task_id"]) + ": " + text(task["title"]),
        "Base branch: " + text(task["base_branch"]),
        "",
        "## Objective\n" + text(spec.get("objective")),
        "## Context and evidence\n" + text(spec.get("context_evidence")),
        "## Instructions\n" + text(spec.get("worker_instructions")),
        "## Guardrails (mandatory)\n" + text(spec.get("guardrails")),
        "## Required deliverable\n" + text(spec.get("required_deliverable")),
        "## Notes\n" + text(spec.get("notes_for_worker")),
        "## Acceptance criteria",
    ]
    lines += ["- " + text(a["criterion_id"]) + ": " + text(a["criterion"]) for a in acceptance]
    if clarifications:
        lines.append("## Answered clarifications (apply these; continue the existing branch)")
        for clar in clarifications:
            lines.append("Q: " + text(clar["question"]) + "\nA: " + text(clar["answer"]))
    lines += [
        "",
        "## Rules",
        "- Commit your work to this branch with clear messages. Do NOT push, open PRs, merge, or touch other branches.",
        "- Never change production config, restart the scanner, deploy, trade, spend money, or edit the workbook.",
        "- Put downloaded or generated data under data/ (gitignored); never commit large data files.",
    ] + data_rules() + [
        "- Write new tests with the standard library's unittest and run the relevant ones with",
        "  python -m unittest <modules> before finishing. pytest is not installed here, and the reviewer can only",
        "  confirm tests it can run. Report the result honestly.",
        "- Do not invent evidence. If a material ambiguity blocks progress, stop and ask instead of guessing.",
        "- If the owner must confirm, accept or decide anything (e.g. a gate in the notes is unmet, or the deliverable",
        "  changes scope), ask with NEEDS_CLARIFICATION before building it. If the question only arises at the end,",
        "  list it in owner_questions: the PR then waits for the owner. Never leave such a question only in prose.",
        "- owner_questions stops every other task until the owner answers, so use it only if the answer could change this",
        "  deliverable or whether it may be merged. A preference that only shapes later work (e.g. which risk level to",
        "  plan for) goes in owner_followups: state the assumption you used, and the queue carries on. Do not repeat it",
        "  as a request to the owner in the PR text or the next steps.",
        "- If the task cannot apply (e.g. its precondition failed) and you deliver only a closing note, set",
        "  resolution to NOT_APPLICABLE: tasks that depend on this one will then wait for the owner.",
        "",
        "Finish with exactly one fenced ```json block, nothing after it:",
        '{"outcome": "COMPLETED" | "NEEDS_CLARIFICATION" | "FAILED",',
        ' "summary": "<=600 chars: what changed, tests run and results, limitations",',
        ' "pr_title": "short PR title", "pr_body": "markdown PR description",',
        ' "resolution": "DELIVERED" | "NOT_APPLICABLE", "owner_questions": ["only what the owner must answer"],',
        ' "owner_followups": ["at most 3 later choices, each with the assumption used; these do not hold the PR"],',
        ' "question": "only for NEEDS_CLARIFICATION", "context": "", "options": "", "recommendation": "",',
        ' "error": "only for FAILED"}',
    ]
    return "\n".join(lines)


def parse_result(output):
    try:
        envelope = json.loads(output)
        body = envelope.get("result", "") if isinstance(envelope, dict) else ""
        if isinstance(envelope, dict) and envelope.get("is_error"):
            if USAGE_LIMIT.search(text(body)):
                return {"outcome": "BLOCKED", "error": "Transient, not a task failure: " + text(body)[:500]}
            return {"outcome": "FAILED", "error": "Claude Code error: " + text(body)[:500]}
    except json.JSONDecodeError:
        body = output
    matches = RESULT_PATTERN.findall(body or "")
    if not matches:
        return {"outcome": "FAILED", "error": "Claude Code returned no result block"}
    try:
        result = json.loads(matches[-1])
    except json.JSONDecodeError:
        return {"outcome": "FAILED", "error": "Claude Code result block was not valid JSON"}
    if result.get("outcome") not in ("COMPLETED", "NEEDS_CLARIFICATION", "FAILED"):
        return {"outcome": "FAILED", "error": "Unknown outcome " + repr(result.get("outcome"))}
    return result


def owner_questions(result):
    questions = result.get("owner_questions") or []
    if isinstance(questions, str):
        questions = [questions]
    return [text(q).strip() for q in questions if text(q).strip()]


MAX_FOLLOWUPS = 3
FOLLOWUP_FIELD = "owner_followup="


def owner_followups(result):
    """Choices for the owner that do not hold the PR. Kept short and free of the field separators, so the
    same text goes to the PR and the workbook."""
    followups = owner_questions({"owner_questions": result.get("owner_followups")})[:MAX_FOLLOWUPS]
    return [re.sub(r"[|;\s]+", " ", q)[:200].strip() for q in followups]


DEFAULT_ALLOWED_TOOLS = ("Read,Edit,Write,Glob,Grep,WebSearch,WebFetch,Bash(python *),Bash(py *),Bash(pytest *),"
                         "Bash(git status *),Bash(git diff *),Bash(git log *),Bash(git add *),"
                         "Bash(git commit *),Bash(git show *),Bash(ls *),Bash(dir *)")
# Research tasks need official web sources; `python` could reach the web anyway.
DISALLOWED_TOOLS = "Bash(git push *)"


def claude_args(executable, allowed=None, disallowed=DISALLOWED_TOOLS, mode="acceptEdits"):
    """argv for headless Claude Code. Each tool list is ONE comma-separated value:
    a variadic list would swallow following arguments, and tool rules contain spaces."""
    allowed = ",".join(t.strip() for t in (allowed or DEFAULT_ALLOWED_TOOLS).split(",") if t.strip())
    args = [executable, "-p", "--output-format", "json", "--permission-mode", mode,
            "--allowedTools", allowed, "--disallowedTools", disallowed]
    for folder in data_dirs():  # --add-dir is variadic, so it goes last, one folder per flag
        args += ["--add-dir", folder]
    return args


def run_claude(prompt, cwd, args=None, parse=None):
    args = args or claude_args(os.getenv("CLAUDE_EXECUTABLE", "claude"), os.getenv("CLAUDE_WORKER_ALLOWED_TOOLS"))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GOOGLE_DRIVE_", "GITHUB_TOKEN", "GH_TOKEN"))}
    # Let `python` resolve to the worker's own venv (the repo's dependencies) so tests can run.
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    env.update(data_env())
    result = subprocess.run(args, input=prompt, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=CLAUDE_TIMEOUT_SECONDS, env=env,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    (LOG_DIR / ("claude-" + cwd.name + "-" + utc_now().strftime("%Y%m%dT%H%M%SZ") + ".json")).write_text(
        result.stdout + "\n--- stderr ---\n" + result.stderr, encoding="utf-8")
    if result.returncode and not result.stdout.strip():
        return {"outcome": "FAILED", "error": "Claude Code exited " + str(result.returncode) + ": " + result.stderr[-400:]}
    return (parse or parse_result)(result.stdout)


# ------------------------------------------------------------------------ github

def github(session, method, path, **kwargs):
    response = session.request(method, "https://api.github.com/repos/mariopiorusso/crypto-radar" + path,
                               timeout=30, allow_redirects=False, **kwargs)
    return response


def github_session():
    sys.path.insert(0, str(WORKER_ROOT))
    from issue_action import github_session as session
    return session()


def open_pull_request(branch, base, title, body):
    with github_session() as session:
        existing = github(session, "GET", "/pulls", params={"state": "open", "head": "mariopiorusso:" + branch})
        existing.raise_for_status()
        if existing.json():
            return existing.json()[0]["html_url"]
        response = github(session, "POST", "/pulls", json={"title": title, "head": branch, "base": base,
                                                           "body": body[:60000], "draft": False})
        if response.status_code != 201:
            raise RuntimeError("PR creation failed: HTTP " + str(response.status_code))
        return response.json()["html_url"]


# ---------------------------------------------------------------------- actions

def heartbeat_loop(book, task_id, stop):
    while not stop.wait(HEARTBEAT_SECONDS):
        try:
            queue = book.fetch()
            task = queue.task(task_id)
            if text(task["status"]).upper() != "IN_PROGRESS" or text(task["assigned_to"]) != WORKER_NAME:
                log("heartbeat_skipped", task_id=task_id, reason="not owned")
                return
            now = utc_now()
            write_row(queue.workbook["Tasks"], task["_row"], {
                "heartbeat_at_utc": utc_text(now), "lease_until_utc": utc_text(now + LEASE),
                "updated_at_utc": utc_text(now)})
            book.save(queue, "heartbeat")
        except Exception as exc:  # a missed heartbeat is not fatal; never retry the same write
            log("heartbeat_failed", task_id=task_id, error=type(exc).__name__, detail=str(exc)[:300])


def owned_task(book, task_id, allowed_status):
    queue = book.fetch()
    task = queue.task(task_id)
    if text(task["status"]).upper() not in allowed_status or text(task["assigned_to"]) != WORKER_NAME:
        raise Stop(task_id + " is no longer owned by " + WORKER_NAME + " (" + text(task["status"]) + ")")
    return queue, task


def claim(book, queue, task_id):
    task = queue.task(task_id)
    now = utc_now()
    attempt = as_int(task["attempt_count"]) + 1
    write_row(queue.workbook["Tasks"], task["_row"], {
        "assigned_to": WORKER_NAME, "claimed_at_utc": utc_text(now), "lease_until_utc": utc_text(now + LEASE),
        "status": "CLAIMED", "attempt_count": attempt, "updated_at_utc": utc_text(now)})
    queue = book.save(queue, "claim " + task_id)
    task = queue.task(task_id)
    if text(task["status"]).upper() != "CLAIMED" or text(task["assigned_to"]) != WORKER_NAME \
            or as_int(task["attempt_count"]) != attempt:
        raise Stop("Claim of " + task_id + " did not stick")
    log("claimed", task_id=task_id, attempt=attempt)
    return attempt


def start(book, task_id, allowed_status):
    queue, task = owned_task(book, task_id, allowed_status)
    now = utc_now()
    values = {"status": "IN_PROGRESS", "heartbeat_at_utc": utc_text(now),
              "lease_until_utc": utc_text(now + LEASE), "updated_at_utc": utc_text(now)}
    if not text(task["started_at_utc"]) or text(task["status"]).upper() == "CLAIMED":
        values["started_at_utc"] = utc_text(now)
    write_row(queue.workbook["Tasks"], task["_row"], values)
    book.save(queue, "start " + task_id)


def publish_failure(book, task_id, status, error):
    try:
        queue, task = owned_task(book, task_id, ACTIVE)
        now = utc_now()
        write_row(queue.workbook["Tasks"], task["_row"], {
            "status": status, "last_error": error[:2000], "finished_at_utc": utc_text(now),
            "updated_at_utc": utc_text(now)})
        book.save(queue, status.lower() + " " + task_id)
    except Exception as exc:
        log("failure_publish_failed", task_id=task_id, error=type(exc).__name__, detail=str(exc)[:300])


def work(book, task_id, attempt, clarification_ids=()):
    queue = book.fetch()
    task = queue.task(task_id)
    base = text(task["base_branch"]) or "main"
    if text(task["repo_url"]).removesuffix(".git").rstrip("/") != REPO_URL:
        raise Stop("Task repository is not " + REPO_URL)
    clarifications = [c for c in queue.clarifications if text(c["clarification_id"]) in clarification_ids]
    branch = branch_name(task_id, attempt)
    path = prepare_worktree(task_id, branch, base)
    prompt = build_prompt(task, queue.spec(text(task["task_spec_id"]) or task_id), queue.acceptance(task_id),
                          branch, clarifications)

    stop = threading.Event()
    beat = threading.Thread(target=heartbeat_loop, args=(book, task_id, stop), daemon=True)
    beat.start()
    try:
        result = run_claude(prompt, path)
    except subprocess.TimeoutExpired:
        result = {"outcome": "FAILED", "error": "Claude Code timed out after " + str(CLAUDE_TIMEOUT_SECONDS) + "s"}
    finally:
        stop.set()
        beat.join(timeout=60)
    log("claude_finished", task_id=task_id, outcome=result.get("outcome"))

    if result["outcome"] == "NEEDS_CLARIFICATION":
        head = git("rev-parse", "HEAD", cwd=path)
        queue, task = owned_task(book, task_id, ACTIVE)
        sheet = queue.workbook["Clarifications"]
        now = utc_now()
        clar_id = "CLAR-" + re.sub(r"[^A-Z0-9]+", "", task_id.upper()) + "-" + now.strftime("%Y%m%d%H%M%S")
        write_row(sheet, first_empty_row(sheet, "clarification_id"), {
            "clarification_id": clar_id, "task_id": task_id, "asked_by": WORKER_NAME,
            "asked_at_utc": utc_text(now), "blocking": "YES", "status": "OPEN",
            "question": text(result.get("question")), "context": text(result.get("context")),
            "options": text(result.get("options")), "recommendation": text(result.get("recommendation")),
            "checkpoint_ref": "local branch " + branch + " at " + head + "; attempt " + str(attempt)})
        book.save(queue, "clarification " + clar_id)
        return {"action": "clarification", "task_id": task_id, "clarification_id": clar_id}

    if result["outcome"] == "BLOCKED":  # e.g. Claude usage limit: let the orchestrator re-queue it
        publish_failure(book, task_id, "BLOCKED", text(result.get("error")))
        return {"action": "blocked", "task_id": task_id}
    if result["outcome"] != "COMPLETED":
        publish_failure(book, task_id, "FAILED", text(result.get("error")) or "Claude Code reported FAILED")
        return {"action": "failed", "task_id": task_id}

    if run(["git", "status", "--porcelain"], cwd=path):
        publish_failure(book, task_id, "BLOCKED", "Worktree has uncommitted changes after Claude Code finished")
        return {"action": "blocked", "task_id": task_id}
    head = git("rev-parse", "HEAD", cwd=path)
    if git("rev-list", "--count", "origin/" + base + "..HEAD", cwd=path) == "0":
        publish_failure(book, task_id, "BLOCKED", "Claude Code reported COMPLETED but made no commits")
        return {"action": "blocked", "task_id": task_id}

    try:
        git("push", "origin", "HEAD:refs/heads/" + branch, cwd=path, timeout=600)
        remote = run(["git", "ls-remote", "origin", "refs/heads/" + branch], cwd=path).split()
        if not remote or remote[0] != head:
            raise RuntimeError("Remote branch does not match local head")
        title = text(result.get("pr_title")) or text(task["title"])
        questions, followups = owner_questions(result), owner_followups(result)
        body = (text(result.get("pr_body")) or text(result.get("summary"))) + \
            ("\n\n## Questions for the owner\n" + "\n".join("- " + q for q in questions) if questions else "") + \
            ("\n\n## Later choices for the owner (not blocking)\n" + "\n".join("- " + q for q in followups)
             if followups else "") + \
            "\n\nWorkbook task: `" + task_id + "` (attempt " + str(attempt) + "). Do not merge without MERGE_READY approval."
        pr_url = open_pull_request(branch, base, task_id + ": " + title, body)
    except Exception as exc:
        publish_failure(book, task_id, "BLOCKED", "Push/PR failed: " + str(exc)[:500])
        return {"action": "blocked", "task_id": task_id}

    summary = text(result.get("summary"))[:1500] + " | branch=" + branch
    if text(result.get("resolution")).upper().replace(" ", "_") == "NOT_APPLICABLE":
        summary += " | resolution=NOT_APPLICABLE"
    if questions:  # the orchestrator leaves the PR to the owner instead of reviewing it
        summary += " | owner_question=" + "; ".join(questions).replace("|", "/")[:600]
    if followups:  # recorded for the owner; the review and the queue carry on
        summary += " | " + FOLLOWUP_FIELD + "; ".join(followups)
    publish_in_review(book, task_id, pr_url, head, summary, clarification_ids)
    return {"action": "in_review", "task_id": task_id, "pr_url": pr_url, "commit_sha": head}


PUBLISH_ATTEMPTS = 4


def publish_in_review(book, task_id, pr_url, head, summary, clarification_ids=(), sleep=time.sleep):
    """The final handoff after the PR exists. Each attempt re-reads the workbook and
    re-checks ownership (a fresh evaluation, not a stale retry), so a dropped connection,
    an expired token or an unrelated edit no longer strands the task IN_PROGRESS.
    If every attempt fails, the next run's orphan recovery finds the PR and finishes it."""
    for attempt in range(PUBLISH_ATTEMPTS):
        try:
            queue, task = owned_task(book, task_id, ACTIVE)
            now = utc_now()
            for clar in queue.clarifications:
                if text(clar["clarification_id"]) in clarification_ids:
                    write_row(queue.workbook["Clarifications"], clar["_row"], {"status": "RESOLVED",
                                                                              "resolved_at_utc": utc_text(now)})
            write_row(queue.workbook["Tasks"], task["_row"], {
                "status": "IN_REVIEW", "pr_url": pr_url, "commit_sha": head, "result_summary": summary,
                "finished_at_utc": utc_text(now), "heartbeat_at_utc": utc_text(now), "last_error": None,
                "updated_at_utc": utc_text(now)})
            book.save(queue, "in_review " + task_id)
            return
        except Stop:
            raise
        except Exception as exc:
            log("in_review_publish_failed", task_id=task_id, attempt=attempt + 1,
                error=type(exc).__name__, detail=str(exc)[:300])
            if attempt == PUBLISH_ATTEMPTS - 1:
                raise
            sleep(30 * (attempt + 1))


def find_task_pr(task_id, attempt, base):
    """The open PR this worker opened for the task's current attempt, if any."""
    branch = branch_name(task_id, attempt)
    with github_session() as session:
        response = github(session, "GET", "/pulls", params={"state": "open", "head": "mariopiorusso:" + branch,
                                                            "base": base})
        response.raise_for_status()
        pulls = response.json()
    return (branch, pulls[0]) if pulls else (branch, None)


def recover_orphan(book, queue, task_id, detail, find_pr=None):
    """An earlier run left our task CLAIMED/IN_PROGRESS. If it already opened the PR,
    finish its handoff (IN_REVIEW); otherwise mark it BLOCKED as before."""
    task = queue.task(task_id)
    base = text(task["base_branch"]) or "main"
    try:
        branch, pr = (find_pr or find_task_pr)(task_id, as_int(task["attempt_count"]), base)
    except Exception as exc:
        log("orphan_pr_lookup_failed", task_id=task_id, error=type(exc).__name__, detail=str(exc)[:300])
        branch, pr = None, None
    if pr:
        summary = ("Recovered handoff: the worker opened this PR but its final workbook save failed. "
                   + text(pr.get("title"))[:300] + " | branch=" + branch)
        publish_in_review(book, task_id, pr["html_url"], pr["head"]["sha"], summary)
        log("orphan_recovered", task_id=task_id, pr_url=pr["html_url"])
        return {"action": "in_review", "task_id": task_id, "pr_url": pr["html_url"], "recovered": True}
    publish_failure(book, task_id, "BLOCKED", "Worker run ended without publishing a result (" + detail + ")")
    return {"action": "blocked", "task_id": task_id}


def resume(book, queue, task_id, clarification_id):
    task = queue.task(task_id)
    if text(task["assigned_to"]) != WORKER_NAME:
        raise Stop("Answered clarification for " + task_id + " belongs to " + (text(task["assigned_to"]) or "nobody"))
    ids = tuple(text(c["clarification_id"]) for c in queue.clarifications
                if text(c["task_id"]) == task_id and blocking(c) and text(c["status"]).upper() == "ANSWERED")
    start(book, task_id, ACTIVE | {"IN_REVIEW"})
    return work(book, task_id, as_int(task["attempt_count"]), ids)


def merge(book, queue, task_id):
    task = queue.task(task_id)
    summary = text(task["result_summary"])
    approved = re.findall(r"approved_head_sha=([0-9a-f]{40})", summary)
    match = re.fullmatch(re.escape(REPO_URL) + r"/pull/(\d+)", text(task["pr_url"]))
    base = text(task["base_branch"]) or "main"

    def back_to_review(reason):
        queue2 = book.fetch()
        row = queue2.task(task_id)
        if text(row["status"]).upper() != "MERGE_READY":
            raise Stop(task_id + " changed state during merge")
        now = utc_now()
        write_row(queue2.workbook["Tasks"], row["_row"], {
            "status": "IN_REVIEW", "last_error": "Merge refused: " + reason,
            "result_summary": text(row["result_summary"]) + " | approval_invalidated_at_utc=" + utc_text(now),
            "updated_at_utc": utc_text(now)})
        book.save(queue2, "merge refused " + task_id)
        return {"action": "merge_refused", "task_id": task_id, "reason": reason}

    if not approved or not match:
        return back_to_review("missing approved_head_sha or PR URL")
    approved_sha, number = approved[-1], match.group(1)
    with github_session() as session:
        pr = github(session, "GET", "/pulls/" + number)
        pr.raise_for_status()
        pr = pr.json()
        if pr["base"]["ref"] != base or pr["head"]["sha"] != approved_sha:
            return back_to_review("PR base/head differs from approval")
        if not pr.get("merged"):
            checks = github(session, "GET", "/commits/" + approved_sha + "/check-runs")
            checks.raise_for_status()
            bad = [c["name"] for c in checks.json().get("check_runs", [])
                   if c.get("status") != "completed" or c.get("conclusion") not in ("success", "neutral", "skipped")]
            if bad:
                return back_to_review("checks not green: " + ", ".join(bad)[:300])
            response = github(session, "PUT", "/pulls/" + number + "/merge",
                              json={"sha": approved_sha, "merge_method": "merge"})
            if response.status_code != 200:
                return back_to_review("GitHub merge HTTP " + str(response.status_code))
            pr = github(session, "GET", "/pulls/" + number).json()
        if not pr.get("merged") or pr["head"]["sha"] != approved_sha:
            return back_to_review("GitHub does not report the approved head merged")
    queue = book.fetch()
    task = queue.task(task_id)
    if text(task["status"]).upper() != "MERGE_READY":
        raise Stop(task_id + " changed state during merge")
    now = utc_now()
    write_row(queue.workbook["Tasks"], task["_row"], {
        "status": "DONE", "commit_sha": approved_sha, "updated_at_utc": utc_text(now),
        "result_summary": text(task["result_summary"]) + " | merge_commit_sha=" + text(pr.get("merge_commit_sha"))
        + " merged_at_utc=" + text(pr.get("merged_at"))})
    book.save(queue, "done " + task_id)
    return {"action": "merged", "task_id": task_id, "merge_commit_sha": pr.get("merge_commit_sha")}


def run_once(dry_run=False, dotenv_path=None):
    from dotenv import load_dotenv
    dotenv_path = Path(dotenv_path or REPO_ROOT / ".env")
    if not dotenv_path.is_file():
        raise Stop("Drive sign-in .env not found: " + str(dotenv_path))
    load_dotenv(dotenv_path)
    sys.path.insert(0, str(REPO_ROOT))
    from crypto_radar.drive_report import DriveClient

    with DriveClient() as client:
        book = Workbook(client)
        queue = book.fetch()
        # Orchestrator step first (same lock, so never concurrent with the worker): at most one
        # review, re-queue or promotion. Then the worker acts on the fresh state, so an approval
        # is merged and a promotion is claimed in the same run.
        from claude_orchestrator import orchestrate
        try:
            orchestrated = orchestrate(book, queue, dry_run=dry_run)
        except Exception as exc:  # the orchestrator never blocks the worker step
            orchestrated = {"action": "orchestrator_error", "detail": type(exc).__name__ + ": " + str(exc)[:300]}
            log("orchestrator_error", detail=orchestrated["detail"])
        if orchestrated:
            log("orchestrator_result", **orchestrated)
            queue = book.fetch()
        action, task_id, detail = decide(queue)
        log("decision", action=action, task_id=task_id, detail=detail, dry_run=dry_run)
        if dry_run or action in ("idle", "wait"):
            return {"action": action, "task_id": task_id, "detail": detail, "dry_run": dry_run,
                    "orchestrator": orchestrated}
        if action == "orphaned":
            return recover_orphan(book, queue, task_id, detail)
        if action == "merge":
            return merge(book, queue, task_id)
        if action == "resume":
            return resume(book, queue, task_id, detail)
        attempt = claim(book, queue, task_id)
        try:
            start(book, task_id, {"CLAIMED"})
            return work(book, task_id, attempt)
        except (Stop, StaleWrite):
            raise
        except Exception as exc:
            publish_failure(book, task_id, "BLOCKED", "Worker error: " + type(exc).__name__ + ": " + str(exc)[:500])
            raise


class AlreadyRunning(Exception):
    """Another worker run holds the lock."""


@contextmanager
def single_run(path):
    """Non-blocking exclusive lock; raises AlreadyRunning if another run holds it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0)
        if not handle.read(1):
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:  # only the lock maps to "skipped"; network errors are OSErrors too
            raise AlreadyRunning() from exc
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="read and decide only; never write")
    parser.add_argument("--dotenv", help="path to the .env holding the scanner's Drive OAuth sign-in")
    parser.add_argument("--claude", help="path to the Claude Code executable (claude.exe)")
    args = parser.parse_args()
    if args.claude:
        os.environ["CLAUDE_EXECUTABLE"] = args.claude
    try:
        with single_run(WORKER_ROOT / "state" / "claude-worker.lock"):
            result = run_once(dry_run=args.dry_run, dotenv_path=args.dotenv)
    except AlreadyRunning:
        result = {"action": "skipped", "detail": "another worker run is active"}
    except (Stop, StaleWrite) as exc:
        result = {"action": "stopped", "detail": type(exc).__name__ + ": " + str(exc)}
    except Exception as exc:
        log("error", error=type(exc).__name__, detail=str(exc)[:1000])
        return 1
    log("run_result", **result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
