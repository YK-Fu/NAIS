---
name: tp1-editor
description: Open a TP-1 VS Code or Cursor Remote-SSH window with the tp1_editor tool.
---

Use `tp1_editor(host, username, folder="home", application="vscode")` for a
requested VS Code window; use `application="cursor"` for Cursor. Resolve missing
connection/folder details from the request/context, otherwise ask. The native
editor and its own Remote-SSH extension must already be installed.

The tool checks SSH identity and the remote folder before launching a new window.
Shared preflight repairs SSH settings and checks login, the native editor and its
extension. Missing software is reported without installation. Optional `email`
enables browser handoff; finish verification on `user_action_required`, then
call the operation again. No editor window is launched while login is pending.
`status="launched"` is not UI or Slurm-terminal verification. Report unverified
fields honestly. Never create an allocation merely to open an editor.

For first-time Slurm terminal profile setup, tmux, remote settings, and actual
new-terminal/folder-switch verification, read [the manual](references/manual.md).
Preserve unrelated settings and existing working terminals.
Without MCP use `nais tp1 call tp1_editor --arguments @request.json`.
