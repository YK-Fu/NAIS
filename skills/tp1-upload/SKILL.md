---
name: tp1-upload
description: Upload local files or directories to TP-1 with the tp1_upload tool and verify SHA-256 integrity.
---

Use `tp1_upload(host, username, source, destination)` for a requested transfer.
`source` is an absolute path on the tool host. `destination` is `home` or an
existing absolute shared/custom directory; the source basename is created there.
Resolve paths from the request/context, otherwise ask. For a requested sample,
create it locally first.

The tool checks prerequisites and SSH identity through shared `tp1_preflight`,
and repairs SSH settings.
Missing software is reported without installation. Optional `email` enables a
browser handoff when login is needed; `user_action_required` returns before any
destination is reserved. Complete verification, then call the operation again.

The transfer measures files, uses native rsync or SFTP, reserves a new path,
verifies full SHA-256, and returns a history record. Existing targets
are rejected. Inspect recorded partial destinations before retrying failures.
Quota may remain unverified; do not claim otherwise. Windows and WSL use separate
clients and credentials. No editor drag-and-drop or Slurm setup for uploads.

For TB-scale datasets agree on verification I/O cost first; for optional Hugging
Face staging, symlinks, resuming partial transfers, or unusual routes, read
[the manual](references/manual.md). Never stage externally without consent.
Without MCP use `nais tp1 call tp1_upload --arguments @request.json`.
