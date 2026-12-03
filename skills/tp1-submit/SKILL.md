---
name: tp1-submit
description: Prefer the native tp1_submit tool to prepare, submit, inspect, log and cancel authorized TP-1 jobs, without OpenResearch.
---

Prefer `tp1_submit` for TP-1 jobs. New requests default to `backend="native"`;
no OpenResearch installation or adapter is needed. Select `backend="openresearch"`
only for explicitly OpenResearch-managed work. Omit backend on existing requests
to retain their original owner. Never submit the same work through both paths.

Call `action="prepare"` with host, username, a unique stable request_id and job:
`nodes`, `gpus` per node, `wall_time_minutes`, `total_budget_minutes`, and exactly
one of `script` (absolute local Bash file) or `workload` (absolute remote Bash
file). Optional: partition (`auto`, `assigned`, `shared`, or assigned name), cpus
per task, memory_mb per node, working_directory, account and qos. Each node has
one task; use srun in the script when needed. No embedded #SBATCH directives.

The tool repairs SSH settings, verifies login, discovers assigned partitions,
snapshots the script and runs `sbatch --test-only`. Preparation allocates no job.
Missing software is reported without installation. Optional email enables a
browser handoff; user_action_required needs user-entered code/MFA, then repeat
the same operation. Never put authentication codes in tool arguments.

Read the returned plan. Prefer the assigned partition unless shared was requested
or the assigned resources cannot satisfy the job. Show the reason, effective
limits, duration and preemption warning before shared submission. Honor requests
to wait or use only assigned nodes. Resolve unknown availability and changed
resource/budget requirements before submitting.

When the authorized plan is concrete, call `action="submit"` with the same ID.
After any attempt call `action="status"`; never blindly submit again after a
disconnect. Native also supports `action="logs"` (last 64 KiB per stream) and
`action="cancel"` for its own jobs. One submission attempt, no requeue or retry.
Shared requires the full-node GPU count; never expand resources silently.

SDK selection, isolated workload environments and authorized aggregate budgets
remain agent obligations; this tool does not sandbox arbitrary Bash. Read
[the manual](references/manual.md) for partition/checkpoint details or first-time
setup. Without MCP: `nais tp1 call tp1_submit --arguments @request.json`.
