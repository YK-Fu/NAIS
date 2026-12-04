#!/usr/bin/env sh
set -eu
bundle=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$bundle"
if [ -x "$bundle/.nais-installer/bin/python" ] && "$bundle/.nais-installer/bin/python" -c 'import sys; assert sys.version_info >= (3,11); assert sys.prefix != sys.base_prefix' 2>/dev/null; then
  exec "$bundle/.nais-installer/bin/python" "$bundle/bootstrap.py" "$@"
fi
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import sys; sys.exit(sys.version_info < (3,11))'; then
  printf 'Python 3.11+ is required. Install a user-local Python with uv? [y/N] '
  read -r answer
  case "$answer" in y|Y|yes)
    command -v uv >/dev/null 2>&1 || { echo 'Install uv from https://docs.astral.sh/uv/getting-started/installation/ and rerun.'; exit 1; }
    uv python install 3.11
    python_path=$(uv python find 3.11)
    ;; *) exit 1;; esac
else
  python_path=$(command -v python3)
fi
exec "$python_path" "$bundle/bootstrap.py" "$@"
