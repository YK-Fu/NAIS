---
name: tp1-login
description: Help users on Windows, WSL, macOS or Linux log in to TP-1, hand code/MFA entry to them, load Slurm for normal shells, and configure non-login tmux shells on first login-node use.
---

# TP-1 browser login

Use this workflow when the user asks to log in to TP-1, Taipei-1, or TRDC01.
Having this skill installed does not authorize a connection or change local
shells; local-local work needs no TP-1 actions.

## Check authentication for every operation

TP-1 authentication expires. Before every TP-1 operation, check access for the
intended account through the actual browser, SSH client, transfer connection,
or editor connection that will perform it. Use a lightweight read-only check;
an earlier successful login or another client's session is not proof of access.
Do not force a fresh login when that connection is still valid or assume a fixed
session lifetime.

If the check or an ongoing operation reports expired authentication, pause it
and repeat this skill's authentication flow for the same verified account and
client. Reuse the account details collected for that operation; ask only for
missing or ambiguous details. Prefer Edge then Chrome on the UI computer,
send the access code once when needed, and wait for the user to enter it and
complete MFA in the browser. Renew the actual client's short-lived SSH
certificate when required; browser reauthentication alone may not renew it.
Verify access again before resuming. If reauthentication still fails, report
the blocker rather than repeatedly sending codes or retrying indefinitely.

Distinguish expiration from connectivity, permission, quota, and host-key errors;
do not bypass host-key checks or treat every connection failure as a timeout.
After reconnecting, inspect partial uploads and existing jobs before retrying
mutations. Authentication expiry does not mean a submitted job stopped or an
upload made no progress. Preserve the upload-only Slurm/tmux exemption.

## Collect the user's login details first

Before entering account information in a browser, prompt the user to type:

- Their registered TP-1 sign-in email address.
- Their Linux username, which may differ from the email prefix.

Ask for both in one short prompt. Wait for their response before proceeding.
If they supplied either field explicitly in the current login request, ask only
for the missing field. Do not use the skill author's account, another user's
browser session, or an identity inferred from the operating system or email
prefix. Do not embed collected values in this shared skill or save them for
future users. Only persist account preferences if that user explicitly asks.

## Browser and destination

- Default login URL: `https://trdc01.taipei-1.dev`. Ask for the cluster login URL
  if the user requests a different TP-1 cluster.
- Identify the UI computer, agent computer, SSH client environment, and target.
  Prefer **Edge**, then **Chrome**, on the user's UI computer. Under WSL use
  Windows browsers; on native Windows use Windows applications; on macOS use
  the installed macOS apps; on desktop Linux use the installed Linux browser.
  Do not invoke Windows paths on a Mac or require Windows interoperability there.
- If neither preferred browser is available, ask which available browser the
  user wants. A headless/remote agent can hand browser authentication to the UI
  computer; do not attempt to open a GUI on the cluster or bypass MFA.
- Site instructions: https://hackmd.io/-avT02tsQxK3HDr3CnNuvQ

## Login sequence

1. Open or reuse the cluster login tab in the selected browser. The
   documented authentication redirect is
   `round-forest-daa8.cloudflareaccess.com`. Check the active page's host before
   entering account information; do not submit it to an unexpected destination.
   For another explicitly requested cluster, verify its authentication redirect
   against the current site instructions rather than trusting arbitrary redirects.
2. On the email form, fill the email collected from this user and click
   **Send login code** (or **Send access code**) once. After collecting the login
   details, perform this browser step for them.
3. Verify that the next page asks for the emailed code for this account. Tell
   the user the code-entry page is ready, then wait for them to paste the code
   directly into the browser and complete any MFA. Do not retrieve codes from
   email, ask for them in chat, or record codes, MFA enrollment secrets, cookies,
   or authentication tokens in artifacts.
4. If the code-entry page is already open for this account, leave it ready for
   the user; do not send another code automatically. If the browser is already
   authenticated, report that state without forcing a new login; do not assume
   the session belongs to the user whose details were collected. If a visible
   account differs, stop and ask the user to switch accounts/profiles; do not
   send codes, log out another user, or change that account's settings.
5. If the user asks to continue after verification, enter their collected Linux
   username at the Linux login prompt when needed. Check `id -un` and the host
   against the intended account and target before changing remote settings.
   A mismatch stops setup. Confirm a shell prompt, then
   perform the post-login setup below before reporting the session ready.
   Login alone does not authorize job submission or workload installation.

## SSH authentication for tools

Browser-terminal login alone does not configure SSH. For SSH, SFTP, SCP, rsync,
or editors, follow the site's `cloudflared access ssh-config --hostname <host>
--short-lived-cert` procedure, including its identity and certificate entries.
Use the actual installed client executable and preserve unrelated SSH config.
Use the hostname component for SSH/cloudflared, not the entire HTTPS login URL;
an SSH alias may differ from that hostname. Quote argument values for the
actual client/shell instead of interpolating user paths into shell commands.
Ensure `cloudflared` is discoverable by the SSH/editor process, not just by an
unrelated shell; quote executable paths containing spaces for that client.

Native Windows and WSL have distinct SSH configs, homes, certificate caches,
path syntax, and key-permission rules. Configure the client actually executing
the connection; Windows browser SSO does not establish that WSL SSH credentials
exist. macOS/Linux use their native client config and installed cloudflared
path. Keep host-key checking enabled and stop on a changed host key.

Cloudflare CLI login may launch the OS default browser despite `BROWSER`.
Use an explicitly selected browser launcher and verify it. A process-local
`xdg-open` wrapper can direct WSL authentication to a Windows browser; do not
apply that Windows wrapper on native macOS/Linux or change global browser defaults.
Leave verification in the user's browser and keep authentication URLs/tokens
out of persistent logs.

## Post-login setup

For every normal node shell login, automatically run `module load slurm` in
that same remote shell and verify that `sinfo`/`squeue` are available. Repeat
this for new shell connections, including entering another node; a successful
module load in a separate short-lived SSH command does not initialize the
shell the user will actually use. If module initialization or loading fails,
report it rather than claiming Slurm is ready.
Inspect both stdout and stderr when checking `module list`; module systems may
print their normal status to stderr.

**Data-upload-only connections are exempt:** do not load Slurm or modify shell
startup/tmux settings for rsync, SFTP, SCP, or dataset staging/download sessions.
Do not install an unconditional login hook that would also affect transfers.

On the first normal login to a login node for this remote account, configure
tmux to create **non-login shells**. Check the existing effective configuration
first; if it already meets this requirement, leave it unchanged. Back up an
existing user tmux config and preserve unrelated settings. If its existing
default command launches a custom tool/workflow, resolve that conflict with the
user rather than replacing it wholesale. Set `default-command`
to the actual remote user's verified shell executable, without a login flag.
For a Bash account whose shell is `/bin/bash`, the tmux setting is:

```tmux
set -g default-command /bin/bash
```

Setting only `default-shell` is insufficient: tmux's empty `default-command`
starts a login shell. Do not add `-l`, `--login`, or a leading `-` to the shell.
Use the account's active tmux config location; do not hardcode a username or
replace an entire existing config. Keep the change idempotent so subsequent
logins do not append duplicate settings. Apply the option to a running tmux
server for future panes without killing or respawning the user's existing
sessions. If tmux is unavailable, report the setup limitation; do not claim it
was configured or install it without authorization. Do not start a persistent
tmux server solely for this configuration.

Verify a new, temporary pane uses a non-login shell and clean up that test pane;
if no server exists, use a temporary isolated server and remove it after the check.
for Bash, `shopt login_shell` should report `off`. Load Slurm again in any new
working shell if needed. Record setup completion only after verification; do
not claim the current remote account was configured based on a local test.

This preference does not move workloads onto a login node or make tmux immune
to allocation termination/preemption. Keep login-node sessions lightweight.

## Windows interaction from WSL

This section applies only to a Windows UI computer. Use macOS/Linux-native
browser automation or a user handoff on those platforms instead.
Use available browser automation for the actual Windows browser. When it is not
available, native Windows PowerShell and .NET UI Automation can interact with
Edge or Chrome. Find the login document and its labeled controls; use
`ValuePattern` for the email field and `InvokePattern` for the send-code button.
Wait for page controls to load rather than treating an empty accessibility tree
as a failed login. Avoid keystrokes sent to an unverified foreground window.

Common executable locations are under `Program Files (x86)/Microsoft/Edge`,
`Program Files/Microsoft/Edge`, `Program Files/Google/Chrome`, or the user's
`LOCALAPPDATA` browser installation. Invoke the native Windows executable, not a
Linux browser. Inspect only the relevant login tab and avoid logging full
authentication URLs containing query tokens.

The user enters verification codes and MFA in the browser. If automation cannot
reach the email form, explain the specific limitation; do not claim the access
code was sent without observing the next page.
