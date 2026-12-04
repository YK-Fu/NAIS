# NAIS usage guide

[English](guide.md) | [繁體中文](guide.zh-TW.md)

Start with the [README](../README.md) for installation and configuration.
Commands below use `nais`; in a source checkout, substitute `.\nais.cmd` on
Windows or `./nais.sh` on macOS/Linux.

## Skills

Setup selects the entire NVIDIA catalog by default. Choose **Browse/search and
select skills** for a subset, or **No NVIDIA skills** to skip the catalog and
update checks. You can also finish the custom picker with no selections.
Built-in NAIS workflow skills are still installed. Use arrows to navigate,
Space to select, type to search, and Ctrl-D to finish. Plain terminals offer
numbered choices; `/clear` followed by `/done` confirms an empty selection.
Changing a subset removes unselected NAIS-managed skills; custom and unmanaged
skills are preserved. Local edits to managed skills block replacement.

Before Apply, select **Back** to revisit earlier answers during setup. The first setting has
no Back option; later text fields offer **Enter value / Back**, and the skill tree
has a **Back** button. Completed settings remain visible above the current
prompt. Revising a setting hides its outdated answer and keeps earlier valid
answers visible. Changing a choice updates dependent prompts.

At **Apply this configuration?**, choose **Review details** to open an editable
list of settings and current values. Select a setting to change it directly;
unchanged answers are retained, and any new required fields are prompted.
Edit prompts have no Back option and return to the updated details afterward.
**Done** returns to the confirmation menu. Ctrl+C or Cancel exits without applying the proposed settings.

```sh
nais skills list --search "dataframe GPU"
nais skills check
nais skills check --force
nais skills upgrade --revision EXACT_APPROVED_COMMIT
nais skills rollback
```

Catalog browsing requires GitHub access. When enabled, automatic update checks
run at launch with a 24-hour cache. Checks never upgrade; approve the presented
revision before applying it. Rollback also requires approval.

Edit canonical custom skills under `.nais/custom-skills`, then reconfigure to
update their installed copies. Avoid editing managed copies in agent folders.

## Interfaces

Choose an interface at launch, or pass `start --ui cli`, `--ui desktop`, or
`--ui browser`. The menu lists only supported choices.

| Configuration | Available interfaces |
|---|---|
| Codex or Claude Code, without model proxies | CLI; local desktop on Windows/macOS |
| OpenClaw, without model proxies | CLI; Gateway browser dashboard |
| OpenResearch workspace, without Switchyard | CLI; browser dashboard |
| Switchyard enabled | CLI only |
| Relay without Switchyard | CLI; OpenResearch browser dashboard |

Managed model proxies support Codex and Claude Code, not OpenClaw. Desktop apps
keep their own provider settings and token tracking.

Agents run on the machine where NAIS is launched. Remote compute targets,
including TP-1 job submission, remain separate from the agent's location.

## Model routing and authentication

Enable Switchyard in `configure`, then select a recipe:

| Recipe | Models to choose |
|---|---|
| Plan/worker | Planner and worker |
| Adaptive stage | Capable and efficient |
| Single model | One target |
| Task classifier | Capable, efficient, and classifier |
| Escalation | Capable, efficient, and escalation judge |
| Composite | Capable, efficient, and tier classifier |
| Advisor gate | Executor and advisor |
| Custom TOML config file | A public route from your deployment |

Plan/worker hands off after a recognized edit/write; it does not launch separate
agents. Classifiers and advisors add model calls and need models that support
their verdict format. Built-in recipes share one upstream connection; use a
custom deployment for separate providers.

Set the credential environment variable before setup if the endpoint needs a
key. Setup lists advertised models, with retry or manual entry if discovery
fails. Listing a model does not establish its compatibility with a workload.
The public route alias defaults to `nais/research`. Reasoning effort is configured
per model role; choose `default` to retain the agent/provider choice.

Direct launches and Relay-only sessions preserve native agent authentication.
API routing requires credentials accepted by the endpoint.

### Codex web login

For a Codex-only Switchyard project, run `codex login` on the agent host, then
choose **Codex web login (saved ChatGPT session)** in setup. No API-key variable
is needed. Every routed target must use the same OpenAI login. This mode supports
CLI sessions, including Relay plus Switchyard; mixed-agent projects use the
API-key/no-auth setup instead.

### Custom deployments

Enter a standalone schema-1 TOML file, using an absolute path or a path relative
to the project. Setup reads its public routes and uses the file directly without
rewriting it. The file owns model definitions and upstream credentials. Relay
merge fragments are not standalone deployments.

Keep the file available on the machine running NAIS. Restart Switchyard after
edits and reconfigure if the selected route changes. Run `nais doctor` for the available dry run.

Templates live in `nais/config/switchyard/`. Replace endpoint/model placeholders
and set referenced environment variables before validating:

```sh
switchyard-server --config nais/config/switchyard/stage.toml --dry-run
```

NAIS manages the session's loopback Switchyard service and stops it on exit.
The configured provider URL identifies the upstream model service.

## Observability and usage

Enable Relay to configure model-traffic observability. Metadata is the default;
full prompt/response capture requires explicit selection. Generated settings
live under `.nais/models/`. Relay plus Switchyard routes requests through
agent → Relay → Switchyard → provider. Current integration versions are
Relay 0.11.2 and Switchyard 0.4.0.

On exit, tracked sessions print provider-reported tokens per model and project
totals. Cache counts are included in input and reasoning counts in output;
Switchyard totals include routing and advisor calls. Counts and model IDs persist
under `.nais/usage/sessions/`. Missing provider fields and interrupted sessions
can leave counts incomplete; totals are not billing estimates. Direct launches
without either integration have no NAIS token accounting.

Model traces do not instrument experiment jobs.

## OpenResearch

Select **Research workspace = OpenResearch** in setup. In terminal mode, NAIS
loads the project-local OpenResearch CLI skill for Codex or Claude Code.
OpenResearch owns research projects, experiment trees, runs, logs, and submission.
Missing `orx` or a conflicting skill stops launch. OpenClaw terminal integration
is not supported.

For browser mode, run `nais start --ui browser --host codex` (or `--host claude`)
with Switchyard disabled. Relay can remain enabled. Open the project in the
dashboard and select the backend named at launch. Other backends do not inherit
that managed connection.

The managed browser workspace stores its database and agent account state under
`.nais/openresearch/`. Sign in there when required; global logins are not copied.
Keep port 4791 free. Ctrl+C stops the workspace and managed services; closing the
browser tab does not.

## Studies and reviews

`nais study init NAME` creates a dated run folder. Generated artifacts go under
`history/YYYY-MM-DD/<topic>/<run>/`; reusable material goes under `reusable/`.
Explicitly requested paths take precedence. `.nais/` holds local configuration
and runtime state; keep credentials out of task artifacts.

The [shared policy](../nais/agent-policy.md) defines SDK selection, experiment
isolation, finite budgets, and review requirements. These are agent instructions,
not a process-level sandbox or independent budget enforcer.

```sh
nais review init my-change --files path/to/implementation.py
nais review check history/YYYY-MM-DD/my-change/RUN/review.json
```

Fill in the generated JSON with findings and evidence before checking it.
The checker validates record completeness, evidence paths, and file hashes;
it does not run tests or establish correctness.

For TP-1 tool setup, arguments, and submission workflow, see the
[TP-1 API reference](../nais/tp1-tools.md).

## Troubleshooting

- **Setup menus do not work:** set `NAIS_PLAIN_PROMPTS=1` for text prompts.
- **Settings need repair:** run `nais configure`, then `nais doctor`.
- **Windows Switchyard build needs a restart:** restart Windows if requested by
  Microsoft Build Tools, then rerun configuration. Setup can install missing
  Rust/Cargo and C++ Build Tools; Microsoft components may require administrator
  approval.
- **Managed skill updates are blocked:** inspect local edits before retrying.
  If an interrupted operation left a lock, verify no operation is running before
  removing it.
- **New TP-1 tools are absent:** start a new NAIS terminal session. Other clients
  can obtain their MCP registration with `nais tp1 config`.

## Development

Run the required source checks:

```sh
python -m compileall -q nais tools
python bootstrap.py --help
```

Run `python -m unittest discover -s tests -v` and
`python tools/check_portability.py`. CI runs these checks on all supported
platforms. Run `python tools/check_wheel.py` to verify the built Python package.
For noninteractive configuration, use
`python -m nais.cli --project PATH configure --non-interactive CONFIG_JSON`.
