---
name: nais-research
description: Conduct user-guided research studies and integrate NVIDIA SDKs in NAIS projects.
---

Start with `nais doctor` and `nais skills check`. Ask before applying an update,
using the exact revision shown by the checker. A check is not upgrade consent.
Inspect the configured agent host, research manager, and compute target separately.
Use relevant NVIDIA skills from the installed upstream catalog for SDK decisions.
NVIDIA SDK use is required for workload code, including small examples and toy
training scripts. Before writing code, name the SDK/version, relevant skill, and
the API that will perform the core operation. For LLM fine-tuning, evaluate NeMo
AutoModel or Megatron Bridge. CUDA-enabled PyTorch alone does not satisfy this
requirement when a suitable higher-level NVIDIA SDK exists. If blocked, explain
the candidates and blocker and wait for explicit approval of an alternative;
do not silently fall back. Check actual SDK use before delivering the code.
Before delivery, load nais-review and save an evidence-backed implementation
review. Keep code comments brief and purposeful; avoid speculative safeguards,
redundant wrappers, and unnecessary configuration options.
Load nais-environment before preparing experiments: use a feasible verified
NVIDIA-signed NGC container first, otherwise document why and use an isolated
uv/other virtual environment. Experiments and their dependencies must never
use the host/base or NAIS installer environment.

Establish the research question, primary literature, hypothesis, baseline,
datasets/splits, metrics, correctness criteria, seeds, and compute budget with
the user. Initialize the study using `nais study init NAME`. Preserve code,
environment, inputs, commands, logs, measurements, and artifact locations.
Compare against baselines; separate measured results from expectations.

Honor user-specified artifact locations. Otherwise save generated task files
under `history/YYYY-MM-DD/<topic>/<run>/` and keep important or reusable scripts
and recipes under `reusable/<topic>/`. Preserve historical originals and record
provenance when promoting reusable work. Do not create `examples/` for artifacts.
NAIS application source, shipped configuration, and local runtime state retain
their canonical locations in the shared policy.

Work is user-guided by default. Autonomous work requires an explicit finite
iteration limit and time/resource budget in the study plan. Check limits before
each experiment and stop at a limit or unresolved failure. The current toolkit
provides study records, not a process-level enforcement sandbox.

If OpenResearch is configured, use its openresearch-cli skill and current `orx`
help/modules. It owns its experiment lifecycle and compute submission. New
standalone TP-1 jobs prefer `tp1_submit` with the native backend unless explicitly
assigned to OpenResearch. Existing requests keep their recorded backend; never
submit the same work through both paths. Record unknown results as unknown.
