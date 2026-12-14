# Claude worker

`orchestration_worker/claude_worker.py` is the scheduled worker for the Drive workbook
"Agent Worker Queue". It follows the workbook's WorkerProtocol sheet (schema 2.5 only;
any other version stops the run). The Python controller does every workbook read and write.
Claude Code runs headless (`claude -p`), edits code in an isolated git worktree and never pushes.

## Schedule
- `install_claude_worker.ps1` registers the Windows task **Crypto Radar - Claude Worker**:
  every 15 minutes by default (`-EveryMinutes`, 5-60), as the signed-in user,
  `MultipleInstances IgnoreNew`, 2-hour execution limit.
- A lock file (`orchestration_worker/state/claude-worker.lock`) also prevents overlapping runs.
- Run it from a dedicated clone (e.g. `C:\crypto-radar-worker`). It reuses the scanner's Drive sign-in (`--dotenv`).
- `--dry-run` downloads the workbook, logs the decision and writes nothing.

## Orchestrator step (runs first, same lock)
`orchestration_worker/claude_orchestrator.py` does the orchestrator's part of the protocol
automatically (owner-authorised 2026-12-11 for this research project). At most one handoff per run:
1. **Review IN_REVIEW**: if the worker asked the owner anything (an `owner_question=` in `result_summary`,
   or a phrase such as "please confirm" / "needs owner acceptance" in the summary or PR text), the PR is
   escalated straight away (no reviewer run, never approved) and waits for the owner. Otherwise a read-only Claude Code reviewer checks the PR at its recorded `commit_sha`
   against the task's acceptance criteria and guardrails and runs its tests.
   - APPROVE (every criterion shown as met) -> `MERGE_READY` with `approved_by`, `approved_at_utc`,
     `approved_head_sha` appended to `result_summary`; Acceptance rows get PASS/FAIL and notes.
     The worker step then merges it in the same run with its usual head and check guards.
   - CHANGES_REQUESTED -> an ANSWERED blocking review clarification (asked_by `Claude-orchestrator`)
     carrying the feedback; the worker resumes the same branch and PR. At most 2 rounds.
   - Otherwise (ESCALATE, too many rounds, PR moved, or the PR changes files outside
     `docs/`, `research/`, `scripts/`, `tests/`) it stays IN_REVIEW with `last_error` "Needs owner review"
     and is not reviewed again at that head. The owner sets MERGE_READY or answers.
     While it waits, later runs start no Claude Code at all (the worker also waits on IN_REVIEW).
   - A reviewer run that returns no verdict (CLI error, usage limit) is retried once on the next run;
     after 2 failures at the same head the PR is left to the owner the same way
     (count kept in `orchestration_worker/state/review-failures.json`).
2. **Re-queue** a BLOCKED task whose `last_error` starts with "Transient" (e.g. a usage limit) after
   60 minutes, if attempts are left.
3. **Promote** when nothing is READY/CLAIMED/IN_PROGRESS/IN_REVIEW/MERGE_READY: the best BACKLOG task
   (priority, then `queue_order`) whose dependencies are DONE and whose TaskSpec (objective, instructions,
   guardrails, deliverable) and Acceptance rows are filled becomes READY. A dependency that is DONE but
   closed NOT APPLICABLE (`resolution=NOT_APPLICABLE`, or "not applicable" in its `result_summary`), or that
   is CANCELLED/FAILED, does not count: its dependents are held and listed in the decision log. The owner
   accepts such a dependency by writing it as `DEV-016:ANY` in `depends_on_task_ids`.

OPEN clarifications from the worker are still answered by the owner. Disable the step with the
environment variable `CLAUDE_ORCHESTRATOR=off`; `CLAUDE_ORCHESTRATOR_MAX_IN_FLIGHT` (default 1) and
`CLAUDE_ORCHESTRATOR_REVIEW_ROUNDS` (default 2) tune it.

## Order of work (one action per run)
1. A blocking OPEN clarification on an open task, or a task CLAIMED/IN_PROGRESS by another
   worker, means wait (no write). A task still active for this worker is marked BLOCKED (orphaned run).
2. **MERGE_READY** (lowest `queue_order`): merge only if the PR head equals the
   `approved_head_sha` in `result_summary` and the checks are green, then DONE. Otherwise move it back to IN_REVIEW with `last_error`.
3. **Answered blocking clarification**: resume that task on its existing branch.
4. Any IN_REVIEW task means wait; IN_REVIEW belongs to the orchestrator.
5. **READY claim**: unassigned, attempts left, all `depends_on_task_ids` DONE (and not closed NOT APPLICABLE
   unless written `ID:ANY`, as above). Pick by priority P0-P3,
   then `queue_order`. Claim (CLAIMED, re-read), start (IN_PROGRESS), and heartbeat every 10 minutes (2-hour lease).
6. On COMPLETED with new commits, the controller pushes the branch, opens a PR and publishes IN_REVIEW
   with `pr_url`, `commit_sha`, `result_summary` and `finished_at_utc` in one save.
   Other outcomes record an OPEN clarification, or FAILED or BLOCKED with `last_error`.
   The worker's result may carry `owner_questions` (added to the PR and to `result_summary` as
   `owner_question=...`, so the orchestrator leaves the PR to the owner) and `resolution: NOT_APPLICABLE`
   (added as `resolution=NOT_APPLICABLE`, so dependents are held).

Every save first compares the workbook's current content md5 with the one read. A stale write is dropped and never retried.
Drive calls renew the Google access token before it is 40 minutes old or after a 401 (a task can run 2 hours),
and retry dropped connections; an upload interrupted mid-way is checked by md5 before it is sent again.
The final IN_REVIEW handoff is retried up to 4 times, each time from a fresh read with ownership re-checked.
If a run still dies after opening the PR, the next run finds the open PR for the task's branch and
publishes IN_REVIEW instead of marking the task BLOCKED.

## Local research data (owner-approved 2026-12-11)
Folders in `CLAUDE_WORKER_DATA_DIRS` (semicolon-separated; default `C:/cradar-snap002`, used only if it exists)
are passed to Claude Code with `--add-dir`, for the worker and the reviewer, so offline research tasks run on the
real snapshot instead of stopping for an owner-PC run. The prompts say to read them only, never modify or
commit them. If `<dir>/work/episodes.json` exists, `CRADAR_SNAP002_WORKDIR` is set so gated real-data tests run.

## Branches and worktrees
Branch: `claude/<task-id lowercased>-a<attempt>`, e.g. `claude/cradar-x-a1`.
Worktree: `orchestration_worker/workspaces/<TASK-ID>/`, created from `origin/<base_branch>`, or from the existing remote branch if there is one.

## Logs
- `orchestration_worker/logs/claude-worker.jsonl`: one JSON line per event (decision, claim, save, result).
- `orchestration_worker/logs/claude-<TASK-ID>-<UTC timestamp>.json`: the Claude Code output and stderr for each run.

## Disabling
- Pause: `Disable-ScheduledTask -TaskName 'Crypto Radar - Claude Worker'` (re-enable with `Enable-ScheduledTask`).
- Remove: `Unregister-ScheduledTask -TaskName 'Crypto Radar - Claude Worker'`.
- A run already in progress finishes its current task; stopping the task mid-run can leave the task to be marked BLOCKED on the next run.
