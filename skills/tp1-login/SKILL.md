---
name: tp1-login
description: Check TP-1 SSH access or hand authentication to the user's browser with the tp1_login tool.
---

Use `tp1_login(host, username, action="check")` for the intended connection.
The other TP-1 tools check access themselves; a separate probe is unnecessary.
`tp1_preflight(..., operation="login"|"upload"|"editor"|"submit")` provides the
same checks independently. Missing software is reported, never auto-installed.
Use the user's account, never infer it from the local OS or email prefix.
Tools first ensure native SSH settings match the requested account, creating or
updating the target entry with a backup and preserving other hosts. SSH and
cloudflared must be installed. For local setup only use `action="configure"`.
To intentionally remap an existing alias use `hostname="..."` with configure;
a new simple alias defaults to `trdc01.taipei-1.dev`. Email stays in the browser.

All operations accept optional `email` for a preferred-browser handoff on an
authentication failure. For `status="user_action_required"`, complete browser
verification, then call the operation again. That call has not started its
requested action. Otherwise use `action="browser"` with the user's registered `email`,
then let them enter email/code/MFA directly in the browser. Check again before
resuming. The tool does not send codes; the configured cloudflared Match command
obtains SSH certificates during connection. Do not retry
indefinitely; inspect partial uploads/existing jobs before resuming mutations.

Under WSL always use the Windows default browser, including cloudflared's
certificate/token prompts. NAIS supplies a private xdg-open bridge in TP-1 SSH
commands; WSL retains its own SSH keys/certificates. If Windows interoperability
is unavailable, report a UI handoff requirement instead of opening a Linux browser.

NAIS Codex/Claude CLI launches register the tools automatically. Without MCP,
use `nais tp1 call tp1_login --arguments @request.json`; schemas: `nais tp1 tools`.
For dependency installation, unusual SSH layouts, certificate renewal, normal-shell
Slurm/tmux setup, or unsupported UI handoff, read [the manual](references/manual.md).
Upload-only connections need no Slurm/tmux setup.
