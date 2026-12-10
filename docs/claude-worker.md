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

## Order of work (one action per run)
1. A blocking OPEN clarification on an open task, or a task CLAIMED/IN_PROGRESS by another
   worker, means wait (no write). A task still active for this worker is marked BLOCKED (orphaned run).
2. **MERGE_READY** (lowest `queue_order`): merge only if the PR head equals the
   `approved_head_sha` in `result_summary` and the checks are green, then DONE. Otherwise move it back to IN_REVIEW with `last_error`.
3. **Answered blocking clarification**: resume that task on its existing branch.
4. Any IN_REVIEW task means wait; IN_REVIEW belongs to the orchestrator.
5. **READY claim**: unassigned, attempts left, all `depends_on_task_ids` DONE. Pick by priority P0-P3,
   then `queue_order`. Claim (CLAIMED, re-read), start (IN_PROGRESS), and heartbeat every 10 minutes (2-hour lease).
6. On COMPLETED with new commits, the controller pushes the branch, opens a PR and publishes IN_REVIEW
   with `pr_url`, `commit_sha`, `result_summary` and `finished_at_utc` in one save.
   Other outcomes record an OPEN clarification, or FAILED or BLOCKED with `last_error`.

Every save first compares the workbook's current content md5 with the one read. A stale write is dropped and never retried.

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
