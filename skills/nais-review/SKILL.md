---
name: nais-review
description: Review an implementation before delivery, checking meaningful NVIDIA SDK use, correctness evidence, reproducibility, and concise code, and record the findings with nais review.
---

Review the requested implementation before claiming it is complete. Scale the
review to the task: a toy example needs a short review; an experiment needs its
execution and environment evidence. Reviewing does not authorize running new
experiments, installing dependencies, or exceeding the agreed compute budget.

Inspect the actual execution path. For workloads, identify the SDK/version and
the API performing the core operation; an unused import or CUDA-enabled PyTorch
alone is insufficient when a suitable NVIDIA SDK exists. Honor an SDK explicitly
chosen by the user and record any approved exception. For unrelated project
maintenance, explain why the SDK and experiment-isolation criteria do not apply.

Check requirements, target compatibility, environment isolation, correctness,
claims, reproducibility, and code quality. Use concise comments for non-obvious
decisions, rather than narrating the code. Reject unnecessary defensive wrappers,
fallbacks, configuration flags, and speculative validation; retain checks at real
input boundaries and for costly or destructive operations.

Check artifact placement too: user-requested locations take precedence;
otherwise generated work belongs in dated `history/<date>/<topic>/<run>/`
folders and important or reusable files in `reusable/`. Shipped Switchyard
templates belong in `nais/config/switchyard/`. Keep maintained application
source/tests and active `.nais/` configuration in their canonical locations.
Do not introduce an `examples/` artifact directory.

Create a record after implementing the change:

```sh
nais review init <topic> --files path/to/implementation.py path/to/relevant-test.py
```

Use the project's launcher when `nais` is not on PATH. Repository developers
can use `python -m nais.cli review ...` without installing a research project.
The command creates `history/<local-date>/<topic>/<run>/review.json` and
`review.md`. Include all changed implementation files in the declared scope.

Fill in the request, reviewer, and each check's finding and status in JSON.
Statuses are `passed`, `failed`, `unverified`, and `not_applicable`. A passed
check needs project-relative evidence-file paths, such as tests, captured command
output, environment records, or measurements. Cite exact commands and outcomes
in the findings. Explain every `not_applicable` choice. Static inspection alone
does not establish successful SDK execution or GPU performance.

Run `nais review check <path/to/review.json>` to render the report and validate
the record. Exit codes: 0 means the record is complete and reviewer assertions
are positive; 1 means a failed criterion; 2 means incomplete or unverified.
The command checks file hashes and evidence existence, not the truth of claims.
Do not describe exit code 0 as an independently verified correctness result.

If implementation files change, create a new review for the revised scope.
Report failed and unverified checks in the delivery message. Correct issues
within the authorized scope and review again; do not turn missing GPU access or
unrun experiments into a pass. Preserve previous review records.
