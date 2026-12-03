# NAIS

A cross-platform research toolkit for Claude Code, Codex, and OpenClaw, with
optional alphaXiv OpenResearch, NVIDIA skills, NeMo Relay, and NeMo Switchyard.

## Installation

### Standalone executable

NAIS supports a single-file executable: `nais.exe` on Windows and `nais` on
macOS/Linux. Each OS and architecture needs its own native build. The executable
includes Python, the terminal menus, the NAIS policy and custom skills;
users do not need Python or `.sh`/`.cmd` launchers for this distribution. Agent
applications, Git, and selected external services remain separate dependencies.

Run the downloaded executable with `configure` for setup, or `start` to choose
an interface. With no arguments it opens setup in a new project, or the launch
menu in a configured project. Setup installs a copy at `.nais/bin/nais` (or
`.nais/bin/nais.exe`), avoiding a collision with the repository's `nais/` package.
That installed binary remembers its project location and can run from another
working directory. Skill checks run at launch with a 24-hour cache.

In a graphical desktop environment, setup asks whether to add a NAIS shortcut.
It creates a Windows `.lnk`, a macOS launcher `.app`, or a Linux `.desktop` entry
that opens the terminal launch menu. Source installations can also create a
shortcut targeting their Python entry point without going through a shell wrapper.
Linux desktop environments may require you to choose “Allow Launching.”

The NAIS icon is a green N/computation-graph mark on a charcoal badge.
`assets/nais.ico`, `assets/nais.icns`, and `assets/nais.png` supply Windows,
macOS, and Linux shortcuts respectively. Standalone Windows builds also embed
the ICO.

Build an executable in a dedicated development virtual environment:

```sh
python -m venv .venv
# Activate .venv using your platform's normal command, then:
python -m pip install '.[build]'
python tools/build_executable.py
python tools/smoke_executable.py
```

The build produces the executable, an OS/architecture-specific zip, and a SHA-256
checksum in `dist/`. The standalone-executables GitHub workflow builds and smoke
tests artifacts on Windows, macOS and Linux; it does not publish a GitHub release
automatically. Builds are unsigned. The Windows AMD64 executable has been built
and tested natively on Windows 11 using an isolated environment based on Python
3.12.4. Validation passed all 37 unit tests, the Python bootstrap, packaged TLS
and compression dependencies, arrow-key/checkbox handling using simulated input,
and executable installation/reinstallation against a local catalog. The build
bundles the required Conda DLLs when using a Conda-based Python environment.
This does not establish live agent GUI, model provider, cluster, or remote SSH
integration compatibility. macOS/Linux standalone binaries still need native
build verification.
Remote machines need an executable built for their own platform; automatic source
bootstrapping from a frozen local executable is intentionally rejected.

To start native Windows validation using Python:

```powershell
python .\tools\validate_windows.py
```

Use Windows Python 3.11+ with Git for Windows on PATH. This creates a temporary
checkout and isolated build environment, runs source checks and the Python
bootstrap and `nais.cmd --help`, builds `nais.exe`, and smoke-tests installation with a local catalog.
It makes no model calls, installs no agents, and changes no PowerShell execution
policy. Successful artifacts go to `dist/windows-validated`; the full output goes
to `windows-validation.log`. A WSL test pass does not establish a Windows pass.

Workload code must use an appropriate NVIDIA SDK for its core operation, even
in small examples. Agents must state the SDK decision before coding and obtain
an explicit user exception before using a non-NVIDIA alternative. This applies
through the project instruction files; external agent hosts are not confined
by a process-level enforcement sandbox.

## File organization

- `history/YYYY-MM-DD/<topic>/<run>/`: generated task scripts, configs, logs,
  reports, and results, using the execution host's local date.
- `reusable/<topic>/`: important or reusable scripts, recipes, and documentation.
  Preserve the original history and record provenance when promoting an artifact.
- `nais/config/switchyard/`: shipped Switchyard configuration templates.

An explicit user-requested location takes precedence. There is no `examples/`
artifact category. Maintained application source and tests stay in `nais/` and
`tests/`; active installation configuration and runtime state stay in `.nais/`.
The `history/`, `reusable/`, and `tests/` folders are local and excluded from Git.
`nais study init NAME` creates a dated history
run and prints its location. Older history records retain the paths recorded
at the time rather than being rewritten after a relocation.

### Source installation

Use the same entry point for first-time setup and later launches:

```sh
# macOS / Linux: opens setup if needed; otherwise starts NAIS
./nais.sh
```

```powershell
# Native Windows PowerShell or Command Prompt
.\nais.cmd
```

`nais.cmd` handles both setup and launch. It reuses the local installer Python
or finds Python 3.11+ through `python.exe` or `py.exe`; if neither is available,
it offers user-scoped Python installation with winget. After installation,
reopen the terminal and run `nais.cmd` again. No PowerShell script or execution
policy change is needed. Organization application policies still apply.

The shared core requires Python 3.11+. Windows bootstrap offers winget installation;
Unix bootstrap can use an existing uv installation to provision Python. Otherwise
install Python from python.org and rerun. Node.js LTS/npm is required to install
missing coding agents. The wizard offers selected application installation using
vendor installers; accounts and authentication remain with their normal login
flows. No installer is run until you approve the displayed setup.

On Windows, accepting Switchyard installation also installs missing Rust/Cargo
and Microsoft C++ Build Tools with the Windows SDK. Existing C++ tools are reused;
installing missing Microsoft components may request administrator approval.
NAIS prepares the pinned Rust toolchain without changing an existing default,
builds Switchyard, and discovers it without a terminal restart. The first build
can take several minutes. If Microsoft components require a restart, restart
Windows and rerun `.\nais.cmd configure`.

Answer prompts for project directory, agent(s), compute cluster,
submission method, the NVIDIA catalog, launch-time update checks, model infrastructure,
and observability. All of [NVIDIA/skills](https://github.com/NVIDIA/skills) is
selected by default; browse/search the catalog to choose a subset. Skills are
instructions and resources, not installations of every SDK runtime.

Choose **Browse/search and select skills** to filter the full NVIDIA catalog by
keywords in names and descriptions. Interactive terminals show one persistent,
scrolling tree with friendly category names. Right expands, Left collapses, and
Space selects a skill or category (`[-]` means partially selected). Type keywords
to filter and expand matching branches, then Enter to resume selection; Esc clears
search. Full names and descriptions appear below the highlighted row. Ctrl-R
reviews selected skills, Ctrl-A selects all, Ctrl-X clears, and Ctrl-D finishes;
Tab reaches the buttons. Selections persist across searches.
Choosing a custom subset starts unchecked when the previous setting was the entire
catalog; a previously saved custom subset is preselected when edited.
Plain-text terminals retain numbered category browsing and `/selected`, `/clear`,
`/done`, `/all` commands.
Before applying, setup shows a compact summary with install/update/remove counts.
List/search without changing the installation with `nais skills list` or
`nais skills list --search "dataframe GPU"`. Listing and skill configuration first
query GitHub for the current catalog revision and fetch missing Git objects, so
additions and deletions appear immediately. Browsing does not modify installed
skills. Configuration shows the exact revision before asking to apply it; an
unreachable GitHub query reports failure instead of silently showing stale results.
Applying a subset removes previously NAIS-managed NVIDIA skills outside that
selection from every configured agent folder. Custom and unmanaged skills are
preserved; local edits to managed skills stop the operation before changes.

Compute targets are `local`, `Taipei-1`, and `other cluster`. Local and other
targets ask for Python/Bash, Slurm, or another submission tool; other clusters
also need connection information. Provide SSH aliases/access instructions, never
passwords or tokens. Site-specific scheduler details must be established before
execution. Taipei-1 submission detects the known Linux login-node environment
and operates there directly; PCs connect through SSH. Selecting a target does
not submit a job. The agent runs in the environment where NAIS was launched.

On startup, missing, malformed, or invalid saved settings open the configuration
wizard in an interactive terminal. Settings change only after the wizard's Apply
confirmation. After setup, run the launcher again to start the agent. Use
`./nais.sh configure` or `.\nais.cmd configure` to reconfigure explicitly. Non-interactive startup reports
how to configure the project instead of prompting. Validation checks saved
configuration structure; it does not prove login, endpoint, or GPU readiness.
The checkout's `nais.sh` and `nais.cmd` bootstrap an isolated installer environment
when needed and are preserved during configuration and uninstall. There are no
separate `install.sh` or `install.ps1` scripts.

Project-local launchers are `./nais` on Unix and `.\nais.cmd` on Windows. The toolkit
uses `./nais.sh` on Unix when the project already contains a `nais/` directory,
including installation in this repository. The installer prints the correct command.
Launchers installed in a source checkout use that checkout's current code, so
source updates are available to `configure` without another installation. Other
project installations continue to use their copied runtime. Older launchers need
a one-time refresh from the updated installer.
The toolkit
can also be installed into an existing Python environment with `pip install .`.
For automation, use `python -m nais.cli --project PATH configure
--non-interactive CONFIG_JSON`. The JSON uses the same fields produced by the
wizard; project configuration itself is stored in `.nais/project.toml`.

Interactive terminals use arrow-key selection menus. Use Enter to confirm a
single choice, or Space to toggle checkboxes and Enter to confirm multiple agents.
Defaults are preselected. Custom directories, URLs and other custom values remain
text inputs. Ctrl+C cancels setup without applying the configuration.

The installer prepares an isolated `.nais-installer` Python environment with
Questionary. If menus are unavailable, or input/output is redirected, prompts
fall back to inline `(option A/option B/option C)` choices. Set
`NAIS_PLAIN_PROMPTS=1` to force that fallback. Plain prompts accept position
numbers, option names, or displayed answers (case-insensitive), including Yes/No.
Multi-select plain prompts accept comma-separated numbers or answers.

Gateway setup defaults to the selected agent's public API endpoint: Codex uses
`https://api.openai.com/v1` and Claude Code uses `https://api.anthropic.com`.
Choose Agent default or Custom URL; when both agents are configured, the default
URL follows the agent launched. Default endpoints automatically select Responses
for Codex and Messages for Claude Code; only custom gateways prompt for an
upstream API protocol. Ordinary launches without Relay/Switchyard retain
the agent's native configuration and authentication. Explicit API routing still
requires credentials accepted by the chosen endpoint; a subscription login is
not automatically converted into an API key.

## Commands

```sh
./nais doctor
./nais configure
./nais start
./nais start --ui cli
./nais start --ui desktop
./nais start --ui browser
./nais study init my-study
./nais review init my-change --files path/to/implementation.py path/to/test.py
./nais review check history/YYYY-MM-DD/my-change/RUN/review.json
./nais skills check
./nais skills check --force
./nais skills upgrade --revision EXACT_APPROVED_COMMIT
./nais skills rollback
./nais uninstall
```

Choose the interface each time you launch with `nais start`; installation does
not select or restrict a UI. The launch selection menu offers the modes supported
by the configured agent and your operating system. Use `--ui cli`, `--ui desktop`,
or `--ui browser` to choose directly (required for non-interactive launch).
Existing saved UI preferences are ignored. On Windows, Claude's executable path
can be supplied and saved the first time you launch its desktop interface.

`--yes` on upgrade/rollback is for agents that already obtained the user's
approval. Checks never upgrade. The launcher checks overdue updates before
starting a session. Directly launching the vendor application relies on the
installed project instruction block; this is guidance, not a guaranteed hook.

## Installation state and skills

The installer copies its runtime into the project, installs complete upstream
skills and custom research skills, and appends a bounded instruction block without
replacing existing instructions. Skill projections are real copies under the
host discovery roots. Reinstall preserves the upstream revision and canonical
custom skills. Edit canonical custom skills under `.nais/custom-skills`, then
reconfigure; modifying managed projections blocks replacement.

Update checks compare the pinned installed Git revision with upstream HEAD.
Matching revisions and skill selections return immediately. For different
revisions, Git tree hashes identify added, changed and removed selected skills;
Git diffs list changed files and a commit summary is shown for approval.
Checks do not check out the repository or hash the installed skill files.
History is labeled partial for shallow repositories or more than 20 commits;
the file comparison still covers the two exact revisions. Successful checks are
cached for 24 hours. Checks never upgrade; the presented revision needs approval.
Local-edit hashing remains part of an approved upgrade. Updates
are staged, detect local edits, roll back installed files on write failure, and
retain the previous upstream revision for explicit rollback. Interrupted processes
leave an operation lock: verify no operation is running before removing it.

When enabled, update checks run on NAIS launch, using the last successful check
for up to 24 hours. There are no new Task Scheduler, launchd, or cron jobs and no
checks while NAIS is closed. The existing `daily_check` configuration field now
enables or disables these automatic launch checks; `nais skills check` remains
available manually. Updates still require explicit approval. Starting or
reconfiguring an older installation attempts to remove its recorded background
updater; failures are reported and its registration record is retained for retry.

## Implementation review

The installed `nais-review` skill and shared policy require a review before
delivery. Reviews cover requirements, actual NVIDIA SDK use, compatibility,
experiment isolation, correctness, claims, reproducibility, and code quality.
Keep comments focused on non-obvious decisions and validation proportional to
real input and execution risks; avoid redundant guards and speculative options.

Create a record after implementation with `nais review init TOPIC --files ...`.
It creates `history/<machine-local-date>/<topic>/<unique-run>/review.json` and
`review.md`, with every criterion initially unverified. Record the request,
reviewer, findings, and project-relative evidence paths in JSON, then run
`nais review check <record>` to update the Markdown report. Run folders preserve
earlier reviews of the same topic. Include all changed files in the declared scope.

Statuses are `passed`, `failed`, `unverified`, and `not_applicable`; every passed
criterion needs evidence files and every non-applicable criterion needs an
explanation. Repository maintenance can mark SDK use and experiment isolation
not applicable. Unrun GPU tests remain unverified. Evidence can include captured
test output, code/API references, environment records, and benchmark results.

The checker verifies record completeness, evidence existence, and the hashes of
the declared implementation files. A changed file requires a fresh review.
Exit codes are 0 for a complete record with positive reviewer assertions, 1 for
failed criteria, and 2 for unverified/incomplete records.
This does not run tests, prove SDK execution, validate scientific claims, or
automatically stop external agent hosts. The agent performs the substantive
review and must disclose failures and unknowns. No extra model service is required.
Repository developers can run `python -m nais.cli review ...` without installing.

`.nais/` is machine-local state. Do not commit it wholesale or put credentials
in project skills. Credentials are referenced by environment-variable name.
Uninstallation removes managed projections and launchers, and preserves studies,
configuration, canonical custom skills, and acquired upstream history.

## Interfaces and remote agents

| Host | CLI | Desktop | Browser |
|---|---|---|---|
| Codex | Windows/macOS/Linux | Windows/macOS, via `codex app` | Not enabled by NAIS |
| Claude Code | Windows/macOS/Linux | macOS app; configurable Windows executable | Not enabled with custom proxies |
| OpenClaw | Windows/macOS/Linux | Use its browser UI | Gateway dashboard |
| OpenResearch | `orx up` workspace | Vendor app can be opened separately | Local dashboard |

For a remote agent, setup offers to transfer toolkit sources into a dedicated `.nais-bootstrap` directory and run the server-side wizard over SSH. Authenticate the agent on the server too. The remote machine needs Python 3.11+ and a Unix shell.
NAIS currently accepts SSH aliases and absolute Unix remote project paths. Remote
Windows agent shells are not yet supported. `nais start --ui cli` uses SSH;
desktop mode opens the local supported app and prints the SSH project settings
for its native connection selector. It does not automate undocumented desktop UI.

OpenClaw browser mode forwards loopback port 18789 over SSH; start that backend
on the server first. OpenResearch browser mode starts the server-side NAIS
workspace and forwards loopback port 4791. Keep NAIS and its SSH connection
running. Complete vendor pairing/authentication.
No public listener or server desktop is required. NAIS currently checks that the
SSH process remains alive before opening the browser; it does not establish
backend readiness or vendor authentication. SSH disconnection can stop agent
work depending on host lifecycle; NAIS does not claim persistent sessions.

## Model infrastructure: current integration boundary

After enabling Switchyard, choose **Switchyard configuration** before selecting
models:

| Choice | Switchyard type | Model choices |
|---|---|---|
| Plan/worker | `stage_router`, capable first, pinned worker after handoff | Planner and worker |
| Adaptive stage | `stage_router`, efficient first | Capable and efficient |
| Single model | `passthrough` | One target model |
| Task classifier | `llm_classifier`, capability | Capable, efficient, classifier |
| Escalation | `llm_classifier`, escalation | Capable, efficient, escalation judge |
| Composite | `composite` | Capable, efficient, tier classifier |
| Advisor gate | `advisor` | Executor and advisor |
| Custom TOML config file | Defined by your file | Select a public route from the file |

After each built-in model selection, supported upstream protocols offer reasoning
effort `(default/low/medium/high/xhigh)`, separately for each role. `default`
keeps the agent/provider choice; explicit values become Switchyard target
`reasoning_effort` overrides, including with Codex web login. Reconfiguration
prefills saved efforts. The upstream model must support the selected level;
model listing and configuration validation do not establish that support.
Switchyard 0.4.0 supports different efforts for targets sharing a model ID,
and effort overrides for Anthropic Messages. Custom files retain
their own reasoning configuration and are never rewritten.

The setup wizard asks only for the selected recipe's model roles. Classifiers
need models that support structured JSON verdicts; the advisor must follow its
approval/revision instruction. Judge roles add calls and cost. They can reuse a
completion model, with separate reasoning effort. All built-in roles share one
configured upstream connection; use a custom file for separate providers or
advanced recipe parameters. Missing required roles are rejected before install.
Escalation retains state using a stable session ID and needs two consecutive
fresh failure verdicts. Composite classifies each user turn and uses Stage
between turns. Advisor errors stop the request. Neither Random nor a duplicate
Auto option is offered; Adaptive stage covers the Auto-style policy. Prefill,
VGR and custom multi-target classifiers remain available through suitable custom
files with their required assets, validation and policy settings.

Built-in presets use endpoint discovery or the Codex web-login picker for each
model role. Existing projects keep Adaptive stage unless another preset is
selected. Plan/worker uses a capable model for inspection/planning, then hands
off after a recognized edit/write; it does not create two separate agents or
guarantee research-phase recognition. See the
[Switchyard 0.4.0 plan/execute guide](https://github.com/NVIDIA-NeMo/Switchyard/blob/v0.4.0/docs/routing_algorithms/stage_router_routing.md#plan-and-execute).
NAIS starts standalone Switchyard in the background before launching the CLI
agent, waits for its health check, and stops it when the session exits, including
Ctrl+C, agent errors, and supported termination signals. It binds to an automatically
chosen loopback port; no gateway URL or local/existing choice is needed.
Provider/custom endpoint URLs configure the upstream model service. NAIS does
not stop independently running gateways. Forced process termination or host failure
cannot guarantee cleanup.

Standalone Switchyard sessions currently support CLI launch. Detached desktop
and browser sessions do not yet expose a reliable session lifecycle to NAIS.
With Relay enabled, NAIS runs Relay in front of the standalone gateway.

For a custom file, enter an absolute path or a path relative to the selected
project. NAIS reads a standalone schema-1 deployment, presents its public route
IDs, and stores the selected path in `.nais/project.toml`. It uses that file
directly when starting Switchyard; it does not copy, overwrite, or replace its
models, clients, routes, or comments. The file owns upstream credentials and
model definitions; the wizard only asks about authentication to the gateway.
Codex-login forwarding is recognized for single-provider ChatGPT configurations.
Relay merge fragments are not standalone deployments. Model-list discovery is
skipped for a complete custom deployment.

Keep the custom file available on the configuration/agent host and manage any
relative paths according to Switchyard's runtime rules. For a remote agent,
configure its file on the server; NAIS does not upload custom deployments or
credentials automatically. File edits take effect when Switchyard restarts;
rerun configure if its selected public route changes. `nais doctor` uses the
selected file for its available Switchyard dry run. Basic TOML/schema checks
do not replace the installed Switchyard version's semantic validation.

The wizard collects upstream protocol, endpoint, model/route IDs, and credential
references. Observability is asked once as **Relay observability**, only when
Relay is enabled; Switchyard adds no second observability question. It generates reviewable
Switchyard schema-1 settings and Relay exporter settings under `.nais/models/`.
Metadata is the default; full payloads require explicit selection. NAIS adds
Relay trajectory_context sanitization when payload capture is off; the Relay
enable_full_payloads flag alone does not exclude conversational content.

On exit, NAIS prints this session's reported input, output, total, cache read,
cache write, and reasoning tokens for each model, followed by project totals.
Cache tokens are already included in input; reasoning tokens are already
included in output. Switchyard accounting includes routing/classifier and
advisor calls and takes precedence over Relay to avoid double counting.
Relay-only sessions use an in-memory loopback collector even with observability
disabled or OTLP-only; it stops on exit and adds no raw event files. Only counters and model IDs persist
under `.nais/usage/sessions/`, independently of prompt/response capture settings.
Project totals cover completed tracked sessions, starting with this feature's first launch; old traces are not
backfilled. Direct agent/GUI launches without Relay or Switchyard report usage
as unavailable. Provider omissions, failed requests, crashes, and forced kills
can leave totals incomplete; these are reported counts, not billing estimates.
Detail columns default to zero reported when the provider/Relay omits them;
this does not establish zero actual cache or reasoning usage.
Remote CLI launches print and retain their accounting in the server project.

After choosing the endpoint and credential environment-variable name, the wizard
fetches its advertised model IDs and offers them in the existing selection menu.
Set the credential variable before starting setup if the endpoint requires a
key. Public local endpoints may list models without credentials. The same list
is used for Switchyard's efficient and capable targets; existing values are
preselected when still available. Basic terminals accept a position number or
the model ID. Discovery only lists models; it does not make inference calls or
prove that every listed model supports the agent's workload.

For a locally created Switchyard route (also when Relay is enabled),
the public route ID is a separate user-defined alias, defaulting to
`nais/research`. Choose its efficient and capable upstream models from the
endpoint list.

Discovery uses the [OpenAI models API](https://developers.openai.com/api/reference/resources/models/methods/list)
or [Anthropic models API](https://platform.claude.com/docs/en/api/models/list),
according to the selected protocol. Authentication failures, unsupported model
listing, empty responses, and connection errors offer retry, manual entry, or
cancellation. Credentials are read from the named environment variable, never
stored in the configuration or printed. Discovery does not follow redirects.

### Codex web login with Switchyard

For a Codex-only project using Switchyard, select
**Codex web login (saved ChatGPT session)** under **Model authentication**.
Run `codex login` on the agent host first. NAIS asks for no API key or credential
variable in this mode. It uses Codex's app-server `account/read` and `model/list`
methods to populate model choices, including over SSH for a remote agent.
It does not read or copy Codex login tokens. If login is needed, select
**Sign in with Codex**, or sign in in a separate terminal on the agent host and
retry discovery. When the local Codex CLI is missing, discovery offers its
installation explicitly. Remote sign-in uses Codex's device-code flow over SSH.

Generated Switchyard settings use the ChatGPT Codex backend with
`forward_auth = true`. NAIS launches Codex with `requires_openai_auth = true`
and no `env_key`, and removes API-key environment overrides from that child
process. Every routed target must use this same OpenAI login. The managed
Switchyard gateway receives this authentication locally and forwards it to
the configured ChatGPT backend.

Built-in routing uses Switchyard 0.4.0 without a model classifier. Plan/worker
uses capable-first Stage Router; the removed plan_execute type is not generated. The managed Relay proxy chain uses the same forwarding configuration.
Mixed agent-host configurations also retain API-key/no-auth setup rather than
sharing a Codex login with another host. Ordinary direct Codex launches continue
to use their native authentication.
This integration applies to CLI launch; desktop provider configuration remains
separate, so NAIS offers CLI mode for this authentication choice.

References: [Switchyard 0.4.0 forwarding](https://github.com/NVIDIA-NeMo/Switchyard/blob/v0.4.0/crates/switchyard-server/README.md),
[Codex authentication](https://learn.chatgpt.com/docs/auth),
[Codex model picker API](https://learn.chatgpt.com/docs/app-server#list-models-modellist).

Relay-only sessions preserve the agent's native model and authentication. A custom
upstream URL is optional. NAIS does not install global agent integrations.
Relay plus Switchyard uses a session-owned proxy chain: agent -> Relay ->
standalone Switchyard -> provider. Relay 0.11.2 is required. Codex web login is
available with this chain; tokens remain in Codex. Relay records outer requests;
internal routing telemetry remains separate. Codex login was verified through
Relay 0.11.2 and Switchyard 0.4.0, including sanitized local/OTLP export and
service cleanup. Verification evidence is recorded under history.

Managed infrastructure supports Codex/Claude CLI and their OpenResearch browser
backends. Native Codex/Claude desktop apps and OpenClaw remain outside the
managed proxy integration. Remote projects run their model services on the
server; clusters other than the supported TP-1 path need site configuration.

With `Research workspace = OpenResearch`, terminal mode loads the installed
`orx skill` guide into a project-local `openresearch-cli` skill and adds session
instructions directing Codex or Claude Code to use OpenResearch for research
projects, experiment trees, runs, logs, and compute submission. Detailed modules
are available through `orx skill <name>`. This uses OpenResearch's supported
external-terminal workflow; app-only MCP tools are not supplied. Missing `orx`
or a conflicting existing skill stops launch instead of starting an ordinary
agent. Session-created skills and instructions are removed on exit; user edits
are preserved. No skills are installed globally. Relay and Switchyard still
route the terminal agent's model requests. OpenClaw terminal integration with
OpenResearch is not supported.

For the browser workspace, launch `nais start --ui browser
--host codex` (or `--host claude`). NAIS starts Switchyard when enabled and
keeps Relay alive around the workspace when enabled. Open the project in the
dashboard, select the backend named at launch, and use the configured public
route when Switchyard is enabled. Other agents offered by OpenResearch do not
inherit this managed connection automatically.

The workspace database and native agent account stores live under
`.nais/openresearch/`. Existing global agent settings and logins are not copied;
sign in once through OpenResearch if the selected backend requires web login.
API-key configurations reference environment variables. Close other services
using port 4791 before launching. Ctrl+C stops the workspace and the managed
gateways, then prints token usage. Closing a browser tab alone does not stop it.
Relay captures model traffic; OpenResearch retains control of backend tool and
plugin setup. This does not instrument remote experiment jobs.

Existing projects use section-based `nais configure`. Only changed components
are applied. Public route IDs and reasoning defaults are preserved. Deprecated
execution/deployment fields are retired on Apply. Disabling a managed shortcut
removes it. Legacy global Relay integrations are not automatically removed because
they may be shared; inspect their native configuration if Relay remains active.

Templates in `nais/config/switchyard/` cover baseline, Plan/worker, Stage routing, separate
providers, and a Relay merge fragment. Replace endpoint/model placeholders and
set the referenced variables. Validate without making provider requests:

```sh
switchyard-server --config nais/config/switchyard/stage.toml --dry-run
```

For personal evaluation, run the server explicitly on loopback:

```sh
switchyard-server --config YOUR_CONFIG --host 127.0.0.1 --port 4000
```

The Relay file is a merge fragment, not a complete plugin deployment. Keep the
plugin installer's manifest/trust settings. Routing does not establish experiment
correctness or savings. Provider-backed live tests are not run automatically.

References: [Switchyard schema](https://github.com/NVIDIA-NeMo/Switchyard/blob/main/docs/reference/toml_schema.md),
[Relay integration](https://docs.nvidia.com/nemo/relay/dev/configure-plugins/switchyard),
[OpenResearch](https://github.com/alphaXiv/OpenResearch),
[Codex remote connections](https://learn.chatgpt.com/docs/remote-connections),
[Claude desktop](https://code.claude.com/docs/en/desktop).

## Research and cluster boundary

Experiment environments follow a mandatory order: use a feasible NVIDIA-signed
NGC container and verify its signature for the pinned image digest; otherwise
document why that is infeasible and use a dedicated uv or other isolated virtual
environment. Never run experiment code or install experiment dependencies in the
host/base, base Conda, or NAIS installer environment. Record verification evidence
or the fallback reason and environment lock with the experiment. If neither
option is usable, stop. This policy is distributed through project instructions
and the NAIS research, environment, and experiment skills. It is an agent policy,
not yet an independent container launcher or process-level enforcement mechanism.

Custom skills guide hypothesis development, literature, baselines, correctness,
metrics, budgets, and reproducibility. Studies are user-guided by default.
Autonomous budgets are recorded and enforced through agent instructions; there
is no independent experiment orchestrator or hard process-level budget enforcer.
When OpenResearch is selected, its current CLI/modules own experiment lifecycle;
NAIS configures the selected backend connection for managed browser launches;
add or open the research project in OpenResearch itself.

TP-1 has a native submission tool described below. Other clusters need the owner's
site procedures for access, environment preparation and scheduler configuration.
NAIS detects allocation variables and scheduler commands without inventing site
defaults. Model traces do not automatically instrument remote experiments.

## TP-1 tools

NAIS Codex/Claude terminal launches expose `tp1_preflight`, `tp1_login`, `tp1_upload`,
`tp1_editor`, and `tp1_submit` through a local MCP server. The short TP-1 skills
route to these tools; detailed first-time setup remains in manual references.
Use `nais tp1 tools` for schemas, `nais tp1 config` for another MCP client,
or `nais tp1 call TOOL --arguments @request.json` for the JSON CLI.
Existing agent sessions need a new launch to discover the tools.

GUI handoffs use each vendor's supported launch path. Claude Code uses
`claude --desktop` in the project directory and requires a signed-in Claude
account, a compatible CLI and Claude Desktop. OpenClaw browser mode checks
`dashboard --json` readiness before the native dashboard's private browser
handoff; a configured/running Gateway and browser pairing are required. These
handoffs do not create terminal token-usage sessions. Missing software and
authentication are reported without automatic installation or confirmation.

Launch selection skips menus when only one agent or interface is available.
Switchyard permits CLI launch only, including OpenResearch configurations;
explicit desktop/browser requests are rejected while Switchyard is enabled.

Login retains browser MFA handoff; editor launch reports UI/terminal checks
separately. Tools create or repair the target SSH entry for the requested account,
with a backup and preservation of other hosts; SSH/cloudflared must be installed.
All operations share prerequisite/login checks and report missing software
without installing it. Authentication handoff pauses work until browser
verification is completed; uploads/submissions are never retried blindly.
Uploads verify SHA-256 and never overwrite existing destinations.
New submissions prefer native Slurm over SSH and work without OpenResearch or
an external adapter. `tp1_submit` supports prepare, submit, status, logs and cancel;
preparation checks the script with `sbatch --test-only` without allocating a job.
Requests retain their original backend, preventing a second submission path for
existing OpenResearch jobs. See [the TP-1 API](nais/tp1-tools.md).

## Development

```sh
python -m compileall -q nais tools
python bootstrap.py --help
```

The local unittest suite, when available, can be run with
`python -m unittest discover -s tests -v`; it is not included in Git.
GitHub Actions runs source checks on native Windows, macOS and Linux, Python 3.11/3.12.
CI is configured but has not been run from this workspace. Native Windows
validation was run directly through Windows PowerShell. GUI, scheduler-service,
SSH, and live provider integrations still need actual integration testing.
