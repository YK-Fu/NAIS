---
name: tp1-editor
description: Open a user-requested TP-1 SSH window in VS Code or Cursor and configure remote-host terminal defaults so Slurm loads in initial and new terminals across folder changes.
---

# Open a TP-1 remote editor

Use this skill when the user asks to open an SSH-connected VS Code or Cursor
window for TP-1. Creating this skill does not itself request a connection.
Do not use editor drag-and-drop for dataset uploads; use `tp1-upload` for those.
Before every TP-1 editor operation, check the actual remote connection using
`tp1-login`; reauthenticate when expired, then reconnect and verify the intended
account and terminal initialization before continuing. An open window alone
does not prove the remote session is still authenticated.

## Identify the requested workspace

Use the editor named in the request; if unspecified, offer **VS Code / Cursor**.
Collect the remote folder, SSH host/alias, and account details that have not
been supplied for this request. Use `tp1-login` for Cloudflare authentication,
the platform-appropriate preferred browser and user-entered code/MFA, and first-login tmux
configuration. Do not hardcode a user's email, username, partition, or paths.

Check the requested editor's native executable and Remote-SSH extension. On
Windows invoke the Windows application even when the agent runs in WSL. On
native macOS/Linux use that platform's installed editor/Remote-SSH UI or native
launcher; do not run PowerShell, .cmd, or Windows application paths there. If
an editor's CLI is missing on macOS, use its installed application UI rather
than assuming the app is absent. Remote terminal settings still use **linux**
because the TP-1 shell runs on Linux, irrespective of the UI machine's OS.
Use each editor's supported Remote-SSH implementation, not a copied extension
or settings directory from the other editor. Reuse
working SSH configuration; preserve unrelated entries when adding the site's
Cloudflare short-lived-certificate settings. Verify SSH before launching the
editor. Node access must follow site allocation rules; do not submit a job or
connect to an unallocated compute node merely to open an editor.

## Configure initialization for every new terminal

Do not rely on `module load slurm` run in an unrelated SSH probe, a shell
inherited from an earlier connection, or commands typed into one terminal.
Configure a dedicated **TP-1 Slurm** integrated-terminal profile and make it the
default in the connected TP-1 host's **Remote settings**, preserving other
settings and profiles. Use **Preferences: Open Remote Settings (JSON)** or the
editor's Remote settings tab to identify the actual settings store. Do not
guess server-directory paths. Configure VS Code and Cursor separately: they do
not share a settings store, and completing one does not configure the other.
If remote homes/server data are shared across hosts, inspect the settings scope
before editing; do not assume an on-disk settings path is unique to one host.

Do not place this default only in `.vscode/settings.json` or a `.code-workspace`
file: it must survive opening another folder, an empty remote window, and
reconnecting to the same host. Keep it out of global local-editor settings and
unconditional SSH/shell startup hooks, so local terminals and file transfers
are unaffected. Use editor settings or JSONC-aware edits to preserve comments
and unrelated values.

Workspace/folder settings override Remote settings. Check effective profile
settings in the opened folder and after a folder change. Remove stale
NAIS-owned workspace overrides that defeat the host default; preserve unrelated
customizations. If a user-defined profile conflicts, resolve it with the user
or add equivalent Slurm initialization rather than silently deleting it or
promising that the Remote default overrides it.

For a verified Bash account, copy [the initializer](assets/terminal.bashrc) to
`~/.config/nais/tp1-editor.bashrc` on the remote account, backing up an existing
modified copy. Use [the profile template](assets/terminal-profile.json) as a
merge reference for the editor's Remote settings, not as an entire settings-file
replacement. Verify the Bash executable path on the target. The initializer
reads the user's ordinary interactive startup file, then loads Slurm and checks
`sinfo` and `squeue`. It creates a non-login interactive shell.
Transfer its bytes as UTF-8 without a BOM and with LF line endings; Windows
PowerShell's default text-output encoding may otherwise produce an unusable
Linux startup file. Run `bash -n` on the remote copy before selecting it.
Check relevant user startup logic for automatic `exec`/tmux/shell switching;
resolve conflicting startup behavior rather than assuming the rest of this
initializer will run after such a switch.

If `module` is not defined after the user's startup file, find the actual site's
module-initialization script in a working remote shell. Verify that path, then
set `NAIS_TP1_MODULE_INIT` in this profile's `env` to that remote path. Do not
use a relative path: initialization must not depend on the opened folder. Verify
the profile's home-variable expansion refers to the remote account, not the UI
computer; use the verified remote absolute initializer path if needed. Do not
guess an initialization path or source all of `/etc/profile` as a substitute.
For a non-Bash account, use a compatible profile/initializer and verify it;
do not silently replace the user's shell choice.

Use the same configured profile for new terminals and split terminals. If a
different explicitly selected profile bypasses it, configure equivalent Slurm
initialization for that profile or state that it is not covered. Reconnecting
must retain the Remote host default. Do not kill existing terminals with user
work to apply the new profile; initialize those in place or open fresh ones.

## Open and verify the actual editor terminals

Open a **new** window with the requested editor's Remote-SSH UI or its supported
CLI, such as `code --new-window --remote ssh-remote+<alias> <remote-folder>` or
the equivalent `cursor` command. Quote arguments for the actual launcher and
check that the window is connected to the intended host and folder.

1. Open the first remote integrated terminal using **TP-1 Slurm**. Confirm
   the matching remote user (`id -un`) and `hostname`, then
   that `printf '%s\n' "${NAIS_TP1_SLURM_READY:-0}"` prints `1`, the loaded Slurm
   module (`module list`), and `command -v sinfo`
   and `command -v squeue` in that terminal.
   Read the readiness value; do not set it manually to make a check pass. A zero
   value means setup failed even if inherited PATH still contains Slurm commands.
2. Create a **second fresh terminal** through the editor's New Terminal action
   without manually typing `module load slurm`. Repeat those checks and verify
   initialization occurred there, rather than assuming inherited PATH suffices.
3. Check a split terminal as well when split profiles differ. Restored terminals
   may predate the profile; verify or initialize them before calling them ready.
4. Open another folder on the **same SSH host**, create a fresh terminal without
   typing the load command, and repeat the host/module/command checks. Reopen
   the original folder or reconnect and check a new terminal again. Existing
   terminals retaining their environment do not prove the new-folder case.
5. Repeat these checks for each editor configured. Do not infer Cursor results
   from VS Code results or claim a live folder-switch test from a local shell
   startup test. A newly selected SSH host needs its own setup and verification.

Local terminals explicitly opened in a Remote-SSH window are outside this profile;
do not load TP-1 Slurm on the UI computer. Do not disable workspace trust to run
the initializer; resolve any trust prompt with the user.

If initialization fails or UI automation cannot inspect the terminals, report
exactly what remains unverified. An editor window title, successful SSH probe,
or local mocked test is not proof that a real editor terminal loaded Slurm.
Leave the requested window available to the user after verification. Keep
login-node terminals lightweight; opening an editor does not authorize training.

References: [VS Code terminal profiles](https://code.visualstudio.com/docs/terminal/profiles)
and [SSH host-specific settings](https://code.visualstudio.com/docs/remote/ssh#_ssh-hostspecific-settings),
plus [TP-1 site instructions](https://hackmd.io/-avT02tsQxK3HDr3CnNuvQ).
