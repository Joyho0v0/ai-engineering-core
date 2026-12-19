# Start a project with a manager view

Use Python 3.10+ with a trusted Core v1.1.0 checkout on the host. The board belongs to the local harness. It is outside the project's pinned assets. It can display a project pinned to v1.0.0. The v1.0.0 CLI itself predates this launcher.

```sh
export AI_WORKSPACE_ROOT="$(cd ../.. && pwd)"  # when in engineering/core
cli="$AI_WORKSPACE_ROOT/engineering/core/scripts/engineering.py"
project="/path/on/another/volume/service"
git init -b main "$project"
python3 "$cli" start --project "$project" --project-id service --release v1.1.0
python3 "$cli" start --project "$project" -- make check
python3 "$cli" stop --project "$project"
```

For an existing installation omit --release. For a new one it runs init before launch. A fresh skeleton has no passing project tests by default. Supply --project-id with a lowercase slug for arbitrary directory names. Keep the workspace root pointing to the harness even on other disks. Choose a writable filesystem supporting Git, file locks, case distinctions and atomic rename. Use the actual path when binding a local project resource to a runtime on the same host.

Make `start --project "$project" -- <real application command>` the project's normal launch entry. The board starts or is reused before running the command in the project root. Start without a command to serve only the board. The process prints its loopback URL and stays available after the app exits. Stop explicitly. No hooks, scheduled jobs, inbound public access or shell profile changes are installed. Plain init, CI and arbitrary existing application commands remain side-effect free with respect to the board. For a remote server forward the same port over an authorized SSH session. Treat the printed URL as private. Use --port for a fixed port. Stop first to change settings.

## Live Multica source

```sh
python3 "$cli" start --project "$project" --multica "$PROJECT_UUID" --stale-hours 24
```

Use an authorized Multica CLI. The selected source persists locally by canonical checkout path. To return to file mode stop and restart with --local. Bind the main project path once. Other worktrees update the shared issues. The browser loads static HTML, CSS and JavaScript plus an allowlisted JSON snapshot. Only the launcher contacts the CLI. No Multica credentials go to the browser. All issue titles and selected fields must be suitable for the intended audience. No comments, raw descriptions, task transcripts or arbitrary metadata are displayed.

The coordinator maintains the project goal, current stage and target in engineering/progress.json. In Multica mode all task rows come from the platform. Use readable issue titles and native assignments, statuses and blocked_by edges. Keep metadata on the original issue, only where useful. Example for a real owner during delivery:

```sh
multica issue metadata set "$ISSUE" --key board_module --value "Checkout · API"
multica issue metadata set "$ISSUE" --key board_next --value "Verify a retry records one payment"
```

Optional plain strings include board_title, board_module, board_next, board_reason, board_ask, board_resource and board_at (ISO timestamp with zone for the last substantive progress). A person should see a decision only when genuinely needed. Put the question in board_ask and the recommendation and impact in board_next. Clear the question when answered. With no board_at the platform activity timestamp is a proxy. Backlog is unscheduled. Done counts towards the item ratio, never a product acceptance guarantee. Unknown statuses require reconciliation. Cancelled or missing dependencies require investigation. The ready view excludes unresolved edges, human questions and declared busy resources. It cannot infer hidden dependencies or actual runtime availability. Declare an exclusive resource only while the work needs it. Active development, review and testing reserve the named resource. Two ready items sharing it are flagged for sequencing.

## Manager view

The header summarizes the most consequential known wait, its downstream impact and the latest recorded activity. Follow a milestone or dependency to see the accountable member and next action. Blockers, potential risks and decisions for the reader are separate. The collaboration panel counts distinct named owners of active work, ready items, resource conflicts and reviews needing a progress check. No extra agent runs or periodic issue-history queries are required.

Use optional issue metadata only when it changes a decision. `board_risk` describes a potential problem, `board_reason` an actual obstacle, `board_recovery` the last verified recovery outcome and `board_check_at` the agreed next check with time zone. Record a changed condition before retrying. A trigger count alone says nothing about progress. The board neither schedules checks nor estimates idle agent capacity.

In either mode the project file may include a top-level `milestones` array. Each entry takes a title and optional task identifier, owner and ISO calendar dates. A linked task supplies its current status and default owner. Fill in actual only on observed completion. Keep task and milestone text appropriate for the viewer.

```json
{"milestones":[{"title":"Checkout integration","task":"A","planned":"2027-01-10","actual":"2027-01-11"}]}
```

## Local source

Maintain a single project-owned engineering/progress.json. No copy of the team roster is needed. Set human-facing fields in the reader's language.

```json
{
  "name": "Service desk",
  "goal": "Track a service request from intake to resolution",
  "stage": "Integration",
  "target": "2027-01-10",
  "tasks": [
    {"id":"A","module":"Intake · API","title":"Save a service request","owner":"API team","status":"in_progress","next":"Verify the returned case number","updated":"2026-12-19T08:00:00Z"},
    {"id":"B","module":"Intake · UI","title":"Show the saved case","owner":"UI team","status":"todo","depends":["A"]}
  ]
}
```

Statuses are backlog, todo, in_progress, in_review, testing, blocked, done and cancelled. Optional fields include reason, ask, due, resource, risk, recovery and check_at. Local task owners update the authoritative project file at meaningful changes. Use one coordinator for shared-file edits. If the project has no source yet the board stays empty. The separately labelled example uses fictional data.

## Timing and recovery

A visible page reads the snapshot every ten seconds. The publisher refreshes local data every ten seconds or Multica about every 90 seconds plus query time. It pauses after three minutes without a viewer. A failed refresh keeps the prior in-memory view marked as stale. The board never reassigns work, closes issues or changes permissions.

At intake, completion and recovery, trace the earliest unresolved dependencies and check the actual owner, evidence and active runs. When input is already delivered, reconcile the stale edge. Otherwise arrange a single successor and a bounded event or deadline for an authorized unattended wait. Use the current roster and check existing wakeups before creating one. On timeout inspect first, never replay a whole chain. Keep independent work moving. If no actor runs and no wakeup exists, the board alone cannot restart the team.

## Scheduled inspection

A host may run `scripts/patrol.py` via a trusted scheduler adapter. The adapter calls `patrol(state, assess)` every 15 minutes, outside the page lifetime. It scans projects registered by the launcher. Place a file named `paused` in a board's private state directory to pause it. Stopping the viewer alone leaves inspection enabled. Without an adapter the viewer still works. A report older than 30 minutes is marked stale.

Use the original issue for verified recovery evidence. In Multica, `board_attempt` holds a JSON string for the latest attempt. A local task can use the same key with an object or a chronological array. The fields are a unique execution `id`, `condition` identifying the changed input, `result` of `unchanged` or `progress`, and a non-sensitive `proof` reference. A completed process, comment or heartbeat alone proves no progress. The private ledger retains prior attempts across restarts and ignores duplicate receipts. Conflicting evidence requires reconciliation. Unobserved outcomes must be reconciled before another attempt.

Only the root owner may reserve one changed condition through the host recovery adapter before scheduling an authorized one-shot event. Check the current run and existing wakeups first. Record the same condition with the verified result. The first unchanged outcome requires a diagnosis and a different condition. Two consecutive unchanged outcomes stop retries pending a verified change to the approach or an actual outcome. The observer cannot trigger work. Native platform actions outside this adapter are outside its enforcement boundary.

The board reads the latest inspection separately from issue data. It shows scope, next check, active and ready work, declared conflicts, retries on hold and a short exception assessment. Two consecutive snapshots with ready work but no recorded activity warrant a capacity check. A missing capacity feed cannot establish that a specific agent is idle. Never put transcripts or credentials into issue metadata.
