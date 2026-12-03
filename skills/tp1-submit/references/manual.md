
# TP-1 job partition selection

Use this skill before submitting jobs to TP-1/Taipei-1. A request to configure
this policy is not a request to submit a job.
Do not query or submit to TP-1 merely because these skills are installed in a
local-local project. Slurm inspection runs on the remote cluster, not the user's
Windows/macOS/WSL computer unless that computer is itself the actual Slurm host.
Before every TP-1 query, submission, or job-management operation, follow
`tp1-login` to check the connection and reauthenticate if expired. After an
authentication timeout during submission, locate any existing job before retrying.

Site guide: https://hackmd.io/-avT02tsQxK3HDr3CnNuvQ

## Discover the user's allocation

Collect the user's assigned partition if it has not been established for this
account. Do not assume a partition such as `p01` or infer ownership merely
because a partition is visible. Follow `tp1-login` post-login initialization:
automatically run `module load slurm` in each normal node shell connection and
configure non-login tmux shells on the account's first normal login-node use.
Upload-only connections are exempt. Inspect current partition/node availability with `sinfo`
and relevant Slurm details on the actual cluster.

Assess whether the assigned nodes can satisfy this job's requested node count,
GPUs, memory, and time. A mixed node may still have usable resources; an idle
node alone does not establish eligibility or reserve it. Distinguish occupied
nodes from maintenance, unavailable state, permissions errors, and failed
queries. Unknown availability is not proof that all assigned nodes are busy.

## Partition priority

1. If the user explicitly requests **shared**, use `shared` even when their
   assigned nodes are available, subject to its resource and time limits.
2. Otherwise, use the user's **assigned partition** when its nodes have the
   required capacity available. Let Slurm allocate eligible nodes; do not
   borrow another group's private partition or pin arbitrary hostnames.
3. If the assigned nodes cannot currently satisfy the job, use **shared** if
   it can satisfy the request. Before submission, tell the user why this
   fallback was selected and give the shared-partition reminder below. This
   default fallback does not require another permission question when the job
   itself is already authorized.

Respect an explicit request to wait for the user's own nodes or use only a
specific partition. If neither partition can satisfy the job, report the
availability and ask whether to queue, wait, or revise the request; do not
silently change its compute requirements. Recheck availability near submission
and report the resulting scheduler state rather than promising immediate start.

## Remind the user before every shared submission

Explain the current effective wall-time limit and the requested job duration.
The supplied TP-1 guide states:

- Default time when omitted: **1 hour**.
- Maximum time: **4 hours**.
- Shared nodes are borrowed and **preemptible** when their owner needs them.

Check the current scheduler/site limits before submitting; the values above are
the documented reference, not a substitute for current configuration. Set an
explicit duration within the effective limit. If the job requires longer, ask
whether to use the assigned partition or adapt it to checkpoint/resume; do not
silently shorten the requested work or create repeated jobs.

The guide specifies whole-node allocation in shared, batch-job requeue after
preemption, and a 300-second checkpoint grace period. Explain relevant resource
implications and verify current settings when relying on them. A requeued job
starts again from its command: progress only survives if the workload saves and
restores checkpoints on persistent storage. Interactive allocations do not
automatically requeue, and SSH/tmux processes attached to an allocation can end
with it. Do not promise uninterrupted shared execution.
Whole-node shared allocation does not authorize increasing the user's requested
node/GPU budget. If that changes their resource requirements, resolve it first.
Account for repeated attempts and automatic requeues in the user's finite total
compute/time budget; a per-attempt wall-time limit alone does not bound them.
Monitor restarts and stop at the authorized budget instead of allowing indefinite
requeues or automatically creating replacement jobs.

## Submit through the configured research workflow

Prefer the native `tp1_submit` tool for new standalone TP-1 jobs. It discovers
assigned groups and live Slurm limits and needs no OpenResearch installation.
Existing requests retain their original backend; never switch an ambiguous
attempt to another backend or request ID.

Apply this partition decision to the actual submission path. When OpenResearch
manages experiments, use its supported compute configuration and submission
commands; inspect current `orx` help instead of inventing flags. Do not also
submit the same experiment directly with Slurm. Otherwise follow the supplied
site Slurm procedure for the user's authorized job.

Honor NAIS's NVIDIA SDK, experiment isolation, and compute-budget requirements;
never run training on a login node. Record the partition, resource request,
wall time, fallback reason if applicable, job ID, and observed job state in the
study/history record. After an ambiguous submission or disconnect, locate the
existing job before retrying. Do not duplicate a pending assigned-partition job
in shared without resolving the original submission.
