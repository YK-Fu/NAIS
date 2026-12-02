---
name: tp1-upload
description: Upload user-selected files or directories to TP-1 after collecting source and destination paths and measuring size; prefer rsync, then SFTP, then SCP, with optional explicitly approved Hugging Face staging for several-TB datasets.
---

# Upload data to TP-1

Use this skill when the user asks to upload files or datasets to TP-1/Taipei-1.
Do not connect or upload merely because the skill is installed.
Do not use VS Code or Cursor drag-and-drop for uploads.
Upload-only connections skip automatic Slurm loading and first-login tmux
configuration; these are for normal node shell logins, not file transfers.
Before every transfer operation, follow `tp1-login` to check the actual client's
authentication and reauthenticate if expired. If a transfer times out, inspect
partial destination files and resume safely after access is verified.

## Collect paths for every upload

Prompt the user to type the input file or directory path, including which
computer holds it. Ask them to select the destination from these three options:

- **Home directory**
- **Shared directory**
- **Custom directory — enter path**

Use a selection box when available, otherwise present the options as
`(Home directory/Shared directory/Custom directory)`. Collect these choices for
each upload request rather than reusing paths from previous transfers. If the
current request already explicitly supplies a source or destination, show it
in the prompt for confirmation rather than asking the user to retype it.

Resolve the home directory on the actual TP-1 account; the documented convention
is `/mnt/home/<username>`. For Shared directory, ask for the user's assigned
partition/shared directory, then verify the path; the documented convention is
`/mnt/shared/<partition>`. Never assume a partition or use another user's home.
For Custom directory, require the user to type the destination path. Clarify
whether to copy the source directory itself or only its contents when ambiguous.

Use `tp1-login` for the correct user's authentication, platform-appropriate
browser and client-specific SSH/certificate configuration. Do not treat a
browser login or Windows credentials as proof that WSL/native macOS SSH works.
Keep code and MFA entry in the user's browser.

## Measure before selecting a transfer route

Inspect only the selected source. Report its logical payload bytes and file count
(and allocated size where sparse files make it differ significantly);
include the requested directory contents and account for symlinks without
silently including data outside the selected source. Check that the chosen
remote directory is writable and has enough quota/free space before starting.
Measuring and transferring data are host operations, not GPU experiments.
Use tools/flags supported by the source OS: macOS BSD utilities and its bundled
rsync may not accept newer GNU/Linux flags. Resolve Windows paths in Windows
clients and `/mnt/...` paths in WSL; do not mix them. Do not accidentally include
credential stores or follow external symlinks in a dataset upload.

For **several-terabyte datasets**, offer two choices: **Stage through Hugging
Face** or **Transfer directly to TP-1**. Before the choice, explicitly warn:

> Hugging Face is third-party storage. Uploading your data there may violate
> your dataset's license, confidentiality requirements, or data-use agreement,
> even if the repository is private. Do you want to use Hugging Face staging,
> or transfer directly to TP-1?

Wait for the user's explicit choice. Do not upload anything to Hugging Face
before they select it. If they decline, use direct transfer without repeatedly
asking. Small datasets use direct transfer without an unnecessary staging offer.

## Direct transfer: rsync → SFTP → SCP

Use this priority order, checking availability on the actual source and target:

1. **rsync**: preferred for resumable and incremental transfers. On Windows,
   use an available WSL rsync with working Cloudflare SSH authentication;
   Windows does not include rsync by default. Preserve partial transfers for
   resumption and show progress for large uploads. WSL is optional: if it is
   absent, fall back to native SFTP rather than requiring a new WSL install.
   On macOS/Linux use the available native rsync and inspect its supported flags.
2. **SFTP**: use when rsync is unavailable or cannot work on this connection.
3. **SCP**: use when the preceding methods are unavailable or unsuitable;
   use recursive transfer when uploading directories.

Follow the site's Cloudflare short-lived-certificate SSH setup from
https://hackmd.io/-avT02tsQxK3HDr3CnNuvQ. Use current client help for exact flags.
Explain the reason when falling back. Authentication, permission, quota and
host-key failures must be resolved, not treated as reasons to blindly retry
the same failing connection through another protocol. Inspect partial results after failures
instead of blindly restarting large transfers or claiming success. Do not
silently change symlink/metadata behavior between methods. Do not use delete
flags or overwrite conflicting destination data without resolving that conflict
with the user. Windows/NTFS may expose synthetic ownership/permissions; do not
blindly propagate those as overly permissive modes on a multi-user cluster.
File uploads do not authorize job submission or training.

## Optional Hugging Face staging

After the several-TB staging choice is approved, collect the repository owner
and name, repository type, and visibility. Prefer a private dataset repository;
public visibility needs the user's explicit selection. Verify the actual account,
repository owner and visibility even for an existing repository before writing.
Approval to stage does not authorize making an existing private repo public.
Check current Hugging
Face storage limits/account quota and the TP-1 destination quota before starting.
Keep credentials in credential stores, outside logs and shared instructions.
Private-repo access must work separately on TP-1; never put tokens in repository
URLs, job scripts, shell history or copied command lines. Account for download
cache/temporary space as well as final payload space before pulling several TB.

Upload the selected dataset, record the resulting revision and file manifest,
then pull/download that pinned revision at TP-1 into the chosen destination.
Ensure actual payload files arrive, not just Git/LFS/Xet pointers. Do not install
download dependencies into base Python; use an existing client or isolated
tool environment. Report both legs separately: uploaded to Hugging Face and
downloaded to TP-1. Do not delete the staging repository unless requested.
If site policy requires a transfer node/allocation for heavy downloads, hashing
or preprocessing, arrange the permitted workflow; an upload request alone does
not authorize GPU jobs or CPU-heavy preprocessing on the login node.

## Verify and report

Check transfer exit status, destination file counts and sizes, and integrity.
Use source/destination SHA-256 checks where practical. For several TB, explain
the I/O cost of full hashing and agree on a full or sampled verification plan;
report sampled verification as sampled. Record the resolved destination, method,
size, elapsed time, verification evidence, and incomplete files. Keep task logs
under the project's dated history folder and credentials outside those artifacts.
Do not report completion based solely on an opened connection or started copy.
