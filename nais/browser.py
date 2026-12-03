"""Browser handoff to the Windows default application when running under WSL."""
import base64
from datetime import datetime
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
import webbrowser


class BrowserError(RuntimeError):
    pass


def is_wsl():
    return platform.system() == 'Linux' and 'microsoft' in platform.release().lower()


def windows_powershell():
    command = shutil.which('powershell.exe')
    if not command:
        raise BrowserError('Windows PowerShell interoperability is unavailable; enable WSL Windows interop to open the Windows default browser.')
    return command


def open_url(url):
    parsed = urlsplit(url)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or any(char in url for char in '\r\n\0'):
        raise BrowserError('Expected an HTTP(S) browser URL.')
    if not is_wsl():
        return webbrowser.open(url)
    command = windows_powershell()
    script = "$ErrorActionPreference='Stop'; Start-Process -FilePath '" + url.replace("'", "''") + "'"
    encoded = base64.b64encode(script.encode('utf-16-le')).decode()
    try:
        subprocess.run([command, '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-EncodedCommand', encoded],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=True)
    except (OSError, subprocess.SubprocessError):
        raise BrowserError('Windows default-browser handoff failed; check WSL Windows interoperability.') from None
    return True


def ensure_wsl_opener():
    windows_powershell()
    folder = Path.home() / '.local/share/nais/browser'
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / 'xdg-open'
    arguments = [sys.executable, '__open_browser'] if getattr(sys, 'frozen', False) else [sys.executable, str(Path(__file__).resolve())]
    text = '#!/bin/sh\nexec ' + shlex.join(arguments) + ' "$@"\n'
    if not path.exists() or path.read_bytes() != text.encode():
        if path.exists():
            backup = path.with_name('xdg-open.backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
            backup.write_bytes(path.read_bytes())
            backup.chmod(0o600)
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(text.encode('utf-8'))
        try:
            temporary.chmod(0o700)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    path.chmod(0o700)
    return path


def main(arguments):
    try:
        if len(arguments) != 1:
            raise BrowserError('Expected one browser URL.')
        return 0 if open_url(arguments[0]) else 1
    except (BrowserError, ValueError):
        # Authentication URLs may contain bearer values; never print arguments.
        print('NAIS browser handoff failed; check Windows interoperability and the default browser.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
