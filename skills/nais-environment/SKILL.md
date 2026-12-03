---
name: nais-environment
description: Inspect execution context before NVIDIA dependencies or research workloads are installed or run.
---

Use the read-only `nais_environment()` tool (no arguments), or `nais environment`,
for local OS/WSL, tool paths, compute preferences and scheduler/GUI/TP-1 hints.
It does not connect, install or verify authentication/allocation/GUI readiness.
Use `tp1_preflight` for actual TP-1 identity and Slurm checks when authorized.
Run `nais doctor` for the broader configuration diagnostics. Distinguish the UI computer, agent computer, model gateway,
and experiment target. An installed scheduler is not proof of allocation.
A login node with no visible GPU says nothing about available compute nodes.
Inspect the actual allocation before installing SDK runtimes or running workloads.
Keep heavy experiments off login nodes. On a remote agent, load project skills
from its remote project; installing skills on the UI computer is insufficient.

For every experiment, follow the project instructions' experiment environment
isolation policy. First find a feasible NVIDIA-signed NGC Docker/OCI image and
verify NVIDIA's signature for its exact digest before execution. Check workload,
GPU, driver, SDK, and site-runtime compatibility. Record verification evidence
and pin that digest; an NGC URL or digest alone is not signature verification.

If no feasible verified NGC image can be used, document the candidates and
specific limitations, then create a dedicated environment with `uv venv` or
another isolated virtual environment. An incomplete catalog search means image
availability is unknown, not absent. Verify the interpreter/environment before
running experiments. Never install experiment dependencies or run experiment
code in host/system Python, base Conda, or the agent/NAIS installer environment.
If isolation cannot be established, stop and report the blocker.
