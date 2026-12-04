---
name: nais-configure
description: Inspect, change, or troubleshoot an existing NAIS project's configuration through nais configure, including agent hosts, remote targets, model infrastructure, observability, and daily skill checks.
---

Use the existing `nais configure` workflow. Do not add a Settings launch-menu
entry, a `nais setting` command, or a second configuration file.

The source checkout uses `./nais.sh` on Unix and `.\nais.cmd` on Windows for
both bootstrap and launch; there are no separate install scripts. Windows uses
a batch launcher and requires no PowerShell execution policy change. Startup opens this wizard when saved configuration
is missing or invalid in an interactive terminal. No configuration is written
until Apply is confirmed. Non-interactive startup reports the configure command.
Explicit `configure` remains available; diagnostic commands do not start setup.

## Locate the project

Identify the intended project before changing settings. Its saved configuration
is `.nais/project.toml`; generated runtime state and model configurations live
under `.nais/`. Agents run on the current machine; remote compute targets such as TP-1 are
configured separately. Remote agent provisioning and forwarding are not supported.

Inspect only fields relevant to the request and preserve unrelated settings.
Keep API keys in environment variables or credential storage; configuration
contains credential variable names, not their secret values. Do not print
credentials when inspecting an existing file.

Model setup discovers IDs from the configured endpoint after selecting the
credential variable. Set required variables before starting the wizard. Choose
models from its list; use explicit manual entry only when discovery is
unavailable. A local Switchyard route name is a separate alias, not an upstream
model. Its efficient and capable targets come from the discovered model list.
Listing models does not prove inference compatibility or routing readiness.

Switchyard setup first asks for a configuration preset: Plan/worker
(`stage_router`, capable first), Adaptive stage (`stage_router`), Single model (`passthrough`),
Task classifier, Escalation, Composite, Advisor gate, or Custom TOML config file.
Task classifier/Escalation/Composite need capable, efficient and a judge model;
Advisor gate needs executor and advisor. Show reasoning choices for every role.
Do not ask for unused roles or reuse a two-model validation rule for all recipes.
Classifier judges need structured JSON support and add model calls. Built-ins
share an upstream; custom files support separate providers. Keep Adaptive stage
as the only Auto-style choice, and do not offer Random.
For supported protocols, select reasoning effort after each model:
`(default/low/medium/high/xhigh)`. Default preserves the caller/provider setting;
explicit efforts override each target, including Codex web login. Saved choices
prefill on reconfiguration. Check model support; discovery does not guarantee it.
Switchyard 0.4.0 supports separate efforts for targets sharing a model ID and
for Anthropic Messages. Custom files own their settings.
NAIS manages standalone Switchyard for the CLI session: it starts on an
automatic loopback port, waits for readiness, and stops on session exit. Do not
ask for an existing Switchyard gateway URL. Provider URLs identify upstream
model services. Relay forwards to the managed standalone Switchyard process. Ask Relay observability only when Relay is enabled.

For a custom deployment, select its file and public route; preserve its model
definitions and contents. The path is stored under `switchyard.config_file`,
and the source file is used directly. Do not overwrite it with generated presets
or request endpoint model discovery for a complete custom file. The custom file
owns upstream credentials; gateway authentication is separate. Keep the file on the machine running NAIS.

Codex-only standalone Switchyard projects can instead select Codex web login.
Do not request an OpenAI API key in that mode. Sign in with `codex login` on
the actual agent host and use its app-server model list. Keep saved tokens
inside Codex; do not extract them into environment variables or configuration.
The generated route forwards native authentication only to the ChatGPT Codex
backend. Mixed-host configurations do not support shared Codex login; explain that boundary rather than silently changing the user's setup.

## Configure

Run the installed `nais --project <project-directory> configure` command in an
interactive terminal. When using a project-local launcher instead:

- Unix: `./nais configure`, or `./nais.sh configure` when the source package
  occupies `nais/`.
- Windows PowerShell: `.\nais.cmd configure`, or
  the installed `nais configure` Python entry point.

The wizard loads existing configuration, but not every question currently
prefills its previous value. Review the complete proposed configuration before
applying it, preserving values outside the requested change. If interactive
input is unavailable, explain the fields to change or use the installed CLI's
supported `configure --non-interactive CONFIG_JSON` path only when the complete
intended configuration is known. That input is JSON, not `project.toml`.

Configuration applies installation work as well as saving values: it can
redeploy skills, generate model integration files, and create a shortcut.
`daily_check` controls launch-time update checks cached for 24 hours; no new
background job is registered. Reconfiguration attempts to remove any recorded
legacy updater job. Respect the wizard's confirmations and the user's
authorized scope; loading this skill does not authorize tool installation, a skill revision
upgrade, remote provisioning, or full prompt/response capture.

Prefer the wizard when applying changes. Direct TOML edits alone may leave
generated Relay/Switchyard files or OS registrations inconsistent. Disabling
an option may also require removing its previous registration: inspect the
actual result rather than assuming reconfiguration reconciles every old state.

## Verify

Run the project's `nais doctor` after applying changes. Treat its output as
local diagnostics, not proof of endpoint connectivity, trace delivery, or remote
job readiness. Relaunch the agent to use updated launch settings; do not claim
an existing agent session was reconfigured. Keep UI selection at launch.

If validation fails, explain the failing field and correct the requested change
without deleting the project configuration or rerunning a fresh installation.
Cluster-specific procedures remain unconfigured until supplied by the owner.

Setup walks through settings directly with saved answers as defaults. At Apply,
Review details opens editable answers; edit prompts have no Back option and Done
returns to confirmation. Relay-only uses native agent models/login. Combined
Relay/Switchyard uses managed standalone proxies, never the native plugin. Preserve
the public route ID and reasoning defaults. Unowned global integrations stay intact.

Verified versions: Relay 0.11.2 and Switchyard 0.4.0. Metadata-only export
requires trajectory_context sanitization; enable_full_payloads=false alone
does not remove all prompt content. NAIS regenerates managed exporters on launch.
