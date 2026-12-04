# TP-1 tools

The same MCP server also exposes `nais_environment()` for read-only local host
discovery without connection arguments. It reports OS/architecture, WSL, client
paths, configured compute target, GUI/allocation hints and a TP-1 login-node
candidate. It does not open browsers, repair settings, connect or submit jobs.
Use `nais environment` or `nais tp1 call nais_environment --arguments '{}'` from
the CLI. Verified TP-1 authentication/Slurm checks remain in `tp1_preflight`.

NAIS exposes `tp1_preflight`, `tp1_login`, `tp1_upload`, `tp1_editor`, and `tp1_submit` through
a local stdio MCP server (protocol 2025-06-18). No HTTP listener or extra Python
dependency is needed. Discovery is local and makes no cluster connections.

NAIS Codex/Claude **terminal** launches supply a session-scoped MCP registration,
including Relay and Switchyard terminal launches. Existing sessions need a new
launch. Desktop apps, OpenClaw, and OpenResearch's browser backend keep their own
tool configuration: use `nais tp1 config` to obtain the registration and add it
through that application's supported settings. This does not change global
agent configuration. A server runs on the machine hosting its process; use a
Windows-native server for Windows GUI applications, including from WSL.

Inspect schemas with `nais tp1 tools`. For hosts without MCP, the same API is:

```sh
nais tp1 call tp1_login --arguments @login.json
nais tp1 serve
```

`login.json` contains `{"host":"trdc01.taipei-1.dev","username":"YOUR_USER"}`.
The command accepts inline JSON too. Source checkouts can use
`python -m nais.cli` in place of `nais`; `--project PATH` goes before `tp1`.
The Python API is `nais.tp1_mcp.call(project_path, tool_name, arguments)`.

All tools require a user-authorized task and an explicit SSH host and Linux
username. Before connecting they ensure the native SSH config matches the
requested hostname/account and installed cloudflared proxy/certificate paths.
Missing entries are created; mismatched target entries are replaced after an
exact-byte backup next to the SSH config. Matching managed entries are unchanged.
Unrelated entries are preserved, including other aliases in shared Host/Match
blocks. Exact target entries precede wildcard/Include defaults.
They use the native credential store, batch mode and strict host-key checking. They verify the
remote username. No tokens, OTPs or browser authentication output enter tool
results or history. The remote account needs Python 3.11+ for lightweight host
operations. This is host tooling, not an experiment environment.

Every operation uses shared prerequisite checks: repair SSH settings, check the
required software/extension, and verify the remote account. Missing
software is reported with a next step; no applications or extensions are installed.
`tp1_preflight(operation="login"|"upload"|"editor"|"submit", ...)` runs these
checks independently without executing the requested work. Native submission
loads the site's Slurm module and discovers current assignments and limits.
Only the optional OpenResearch backend requires an adapter configuration.

All operations accept optional `email`. When SSH reports an authentication
failure, the tool returns `status="user_action_required"` before uploading,
launching an editor window, or marking a submission attempt. With email supplied,
it opens the preferred browser; without it, the result asks for a browser-login
call. Cloudflared's certificate Match command may itself initiate SSO during
the SSH check. Email/code/MFA entry stays in the browser. After verification the
caller repeats the operation, which verifies access again. There is no automatic
mutation retry. Failures after an upload or submission starts still require
partial-transfer inspection or job reconciliation.

Under WSL, NAIS browser links and TP-1 cloudflared certificate/token prompts open
the Windows default browser. A private `~/.local/share/nais/browser/xdg-open`
bridge and the TP-1 SSH command PATH route cloudflared's direct xdg-open calls.
Windows PowerShell interoperability must be available. WSL keeps its own SSH
keys/certificates; browser handoff does not switch SSH clients. Missing interop
is reported as a UI handoff requirement rather than using a Linux browser.

Host-key changes/unknown trust and network failures have separate error codes;
they never trigger the tool's browser-login handler. Failed authentication output
is classified in memory and never returned, avoiding bearer-URL/token leakage.

- `tp1_login`: `action="configure"` ensures SSH settings without connecting.
  `action="check"` ensures settings and probes SSH identity. `action="browser"` opens
  Edge/Chrome for the documented host with the supplied registered `email`.
  Email submission, OTP and MFA stay in the browser. The tool does not submit
  email forms or codes. The configured Cloudflare Match command obtains SSH
  certificates during connection as in the site procedure. Failed subprocess
  output is withheld because Cloudflare can print bearer URLs. Unknown SSH
  errors require client-side diagnosis rather than blind retries.
  An absent simple alias defaults to `trdc01.taipei-1.dev`. To remap an existing
  alias pointing elsewhere, use `action="configure", hostname="..."` explicitly.
  Email is never written to SSH config or used to infer the Linux username.
  SSH and cloudflared must already be installed; missing clients are reported
  before changing config. Native Windows and WSL configs remain separate.
- `tp1_upload`: absolute local `source`, `destination="home"` or an existing
  absolute remote directory. Copies the source basename; never overwrites an
  existing target. Native Unix rsync is preferred, otherwise native SFTP.
  Rsync capabilities are checked first; older clients without protected remote
  arguments use SFTP before any transfer starts. SFTP local paths use native
  client quoting, including platform-specific handling of literal brackets.
  It does not borrow WSL credentials. Symlinks/special files are rejected.
  Full source/destination SHA-256 manifests verify contents. Free filesystem
  space is checked; user quota is explicitly unverified. Partial targets remain
  on failure; retries need inspection and a separately authorized resume.
  Source mutation during transfer causes hash failure. Metadata and empty
  directory preservation are not asserted by the file hash manifest.
- `tp1_editor`: `application="vscode"|"cursor"`, `folder="home"` or an existing
  absolute folder. Uses the editor's own Remote-SSH extension and launches a
  new native window. The result distinguishes SSH verification from editor UI
  and Slurm-terminal verification. First-time terminal/profile configuration
  remains in `skills/tp1-editor/references/manual.md`; opening an editor does
  not allocate nodes. On macOS, standard app-bundle CLI paths are discovered
  even without a PATH entry. Linux needs a graphical session for editor launch;
  headless sessions report a UI handoff. WSL uses a Windows-native tool server
  for Windows editor windows.

From a source checkout, `python tools/check_portability.py` runs offline checks for native
MCP/JSON entry points, SSH config, browser/editor dispatch, upload selection,
submission-client state and Git update checks. CI runs it on Windows, macOS and
Linux. External browser/editor/cluster actions in that suite are mocked; passing
it does not establish live authentication, GUI readiness or job execution.
- `tp1_submit`: preferred native Slurm submission over SSH, independent of
  OpenResearch. Installation does not itself authorize jobs.

Uploads and submission results live in dated `history/` run folders. Uploads
record their expected manifests. Submission state under `.nais/tp1-submissions/`
survives process restarts; do not delete it to retry an ambiguous job.

## Native submission (default)

New requests default to `backend="native"`, including installations without
OpenResearch. No `.nais/tp1.json` or `orx` is required. Existing request IDs retain
their original backend, including older adapter records. Explicit backend changes
are rejected; never create another request to bypass an unresolved attempt.

Prepare a Bash script with a Bash shebang and no `#SBATCH` directives. The script
runs on the batch node; use `srun` for distributed tasks when needed. SDK selection,
verified workload environments and aggregate study budgets remain agent duties;
the tool controls one Slurm allocation, not arbitrary commands inside a script.

```json
{
  "host": "trdc01.taipei-1.dev",
  "username": "YOUR_USER",
  "action": "prepare",
  "request_id": "unique-job-id",
  "job": {
    "script": "/absolute/local/job.sh",
    "partition": "auto",
    "nodes": 1,
    "gpus": 1,
    "wall_time_minutes": 1,
    "total_budget_minutes": 1
  }
}
```

On Windows, use an absolute Windows path for `script`. Alternatively, use
`workload` with an absolute remote Bash file path. Exactly one is required, up
to 1 MiB. Optional fields: `cpus` per task (default 1), `memory_mb` per node
(default 1024), absolute remote `working_directory` (default home), `account`,
and `qos`. There is one task per requested node; `gpus` is per node. Unknown
fields, invalid budgets and embedded scheduler directives are rejected.

`partition="auto"` prefers an assigned partition whose group matches the remote
account and whose live nodes fit the request. `assigned` forbids shared fallback;
an explicit assigned partition name is also accepted. Shared requires the whole
node's GPU count and reports its current time/preemption/grace policy. Resources
are never silently increased. Unknown/busy capacity is reported for an explicit
queue/wait/revise decision; availability checks do not reserve nodes.

Preparation normalizes newlines, snapshots the script under the remote account's
`~/.local/state/nais/tp1-jobs/<token>/`, checks Bash syntax, and calls
`sbatch --test-only`; no job is allocated. Inspect the returned plan and warnings.
Submit the authorized plan with the same host, username, request_id and
`action="submit"`, omitting `job`. The script hash and current resources are
rechecked. Explicit Slurm resource flags override inherited `SBATCH_*` variables,
which are cleared. Requeue is disabled and each request gets one submit attempt.

Use `action="status"` after an attempt, especially a disconnect. Local and remote
ledgers plus a unique scheduler name reconcile queued/accounted jobs. Absence
does not prove an interrupted submit created no job. Do not delete ledgers or
retry blindly. Native `job_id` is the numeric Slurm identifier.

`action="logs"` returns the last 64 KiB of each `slurm.out`/`slurm.err`, with paths,
byte counts and truncation indicators; log bodies are not automatically copied
into local audit history. `action="cancel"` cancels only the recorded job after
checking scheduler owner/name. A prepared plan can be cancelled without any
scheduler cancellation. An active cancellation response is a request, not proof
the job has terminated; query status again.

## Optional OpenResearch submission adapter

Use `backend="openresearch"` explicitly on preparation for work owned by that
workflow. Later calls can omit backend; they retain the original owner. Native
submission is never a fallback for an attempted OpenResearch request.

`nais tp1 orx-adapter --config PATH` supplies a bounded OpenResearch diagnostic
adapter. Its configuration pins `host`, `username`, assigned `partition`,
`experiment_id`, local Git `source`, and `commit`. It accepts exactly one node,
one H100, a one-minute wall limit and a one-minute total budget. It rechecks the
assigned Unix group and idle partition, validates the source commit, preserves
the prepared plan, and launches only through `orx exp run --backend slurm`.
The configured OpenResearch version must submit with `--no-requeue` (verified
for v0.2.31). It never adds `--force` or blindly repeats a launch.

Adapter `job_id` values are explicitly tagged `id_type="openresearch_run"`:
they identify the owning OpenResearch run, not a Slurm job number. Obtain the
Slurm ID and accounting from that run's log and scheduler state. This adapter
is for its pinned diagnostic, not a general training/environment validator.
Keep a diagnostic configuration once it has been used so its recorded requests
can still be reconciled; use a separate configuration for a different study.

TP-1 requires Slurm's module in the noninteractive OpenResearch helper as well
as interactive terminals. The verified TP-1 setup uses an account-local Bash
hook before the ordinary noninteractive return, restricted to OpenResearch's
`ORX1` bootstrap command. It sources the verified `/etc/profile.d/modules.sh`
and loads `slurm`; transfer shells and unrelated commands do not match the
hook. Preserve a backup and run `orx compute test slurm --host HOST --json`
after setup. Revalidate the bootstrap condition when changing OpenResearch
versions. The diagnostic integration was validated with a real completed job;
evidence is under `history/2026-12-03/tp1-gpu-minute/`.

The owner supplies `.nais/tp1.json`:

```json
{
  "submission": {
    "owner": "openresearch",
    "command": ["/absolute/path/to/owner-supplied-adapter"]
  }
}
```

The executable receives one JSON object on stdin and returns one JSON object
on stdout. It is invoked directly without a shell. The request contains
`action`, `request_id`, `host`, `username`, `job`, and `previous` (the prior
adapter response). Use absolute executable paths. An OpenResearch project or
active OpenResearch terminal requires `owner="openresearch"`; its adapter must
use the installed `orx` workflow and its real project/experiment IDs. Otherwise
the adapter follows the supplied site procedure. This configuration applies only
to the explicitly selected adapter backend.

1. `prepare`: `job` requires `partition`, `nodes`, `gpus` (zero for CPU jobs),
   `wall_time_minutes`, `total_budget_minutes`, and `workload`. Additional
   site fields pass through unchanged. Discover current allocation, availability,
   limits and checkpoint policy without submitting. Return `{"ready":true,
   "summary":"..."}` plus the exact site plan/reference. The summary must cover
   chosen partition, requested resources, current effective limits, fallback
   reason and shared/preemption warning where relevant. The agent presents it
   before submission; existing authorization can cover the concrete plan.
2. `submit`: the tool supplies the same stored job and preparation response;
   callers cannot replace its job. The adapter must recheck availability/limits,
   verify the selected SDK and isolated environment, and enforce the authorized
   **total** budget across attempts/requeues. If circumstances require a change
   to the reviewed plan, return a failure rather than silently changing it.
   Return a nonempty `job_id` and observed scheduler state on success.
3. `status`: reconcile the durable request ID with the owning workflow's jobs,
   including ambiguous prior submissions. It must never submit or restart work.

Only the first submit attempt is permitted by NAIS. A timeout, malformed response
or missing job ID marks it ambiguous. Use `status`; a second submit is rejected.
Plans are bound to their host, account and adapter. Local locking prevents
concurrent submit attempts. Adapter/site enforcement is a trust boundary, not a
claim that NAIS independently enforces scheduler budgets or workload isolation.

## References

- [MCP stdio transport](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)
- [MCP tools and structured results](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)
- [MCP lifecycle](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle)
- [VS Code command line](https://code.visualstudio.com/docs/configure/command-line)
- [VS Code Remote SSH](https://code.visualstudio.com/docs/remote/ssh)
- [TP-1 site guide](https://hackmd.io/-avT02tsQxK3HDr3CnNuvQ) (not reachable during implementation; no new scheduler procedures inferred)
- [Cloudflare short-lived certificate configuration](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/non-http/short-lived-certificates-legacy/)
- [OpenSSH configuration precedence](https://man.openbsd.org/ssh_config.5)

Native submission responses separate `submission_phase` (request lifecycle) from
`job_state` (the scheduler observation). `status` follows `job_state` when
available, so cancelled/completed jobs are not reported as merely submitted.
