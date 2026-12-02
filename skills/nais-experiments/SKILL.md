---
name: nais-experiments
description: Prepare reproducible research experiments and interpret results in an NAIS study.
---

Read the study's question, baseline, budget, and authorized experiment plan.
Record exact code revision, dirty changes, dependency versions, command, inputs,
seeds, logs, metrics, and output paths. Check numerical correctness before
performance claims; account for warmup, synchronization, repetitions and transfers.

Unless the user specifies a location, put generated experiment files under
`history/YYYY-MM-DD/<topic>/<run>/`, using the execution host's local date.
Store important or reusable recipes under `reusable/<topic>/`, retaining the
original history and provenance. Do not use `examples/` as an artifact directory.

Before executing, load nais-environment and verify experiment isolation. Use a
feasible signature-verified NVIDIA NGC container first, pinned by digest. If no
such image can be used, document why and use a dedicated uv/other virtual
environment with an explicitly verified interpreter. Never execute experiments
or install their dependencies in the host/base or agent environment. Record
image signature verification evidence and digest, or the fallback reason,
virtual environment path and dependency lock, with the experiment's command.
Stop if neither isolated option is available. This also applies to OpenResearch
and remote experiments.

Use OpenResearch's lifecycle when selected. Otherwise execute only experiments
authorized by the user, recording results in the study. Cluster submission awaits
site setup. After an ambiguous remote submission or disconnect, inspect the
scheduler/job record before considering another submission; never retry blindly.
An empty job queue alone does not establish success. Inspect exit codes, logs,
correctness checks, and expected artifacts.

Before delivery, use nais-review to record implementation findings and evidence.
Mark unrun GPU checks unverified and keep comments and defensive checks
proportionate to the task's actual risks.
