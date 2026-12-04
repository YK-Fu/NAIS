"""Opt-in native desktop launchers for the project launch menu."""
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
from .common import atomic, load, run, save
from .runtime import project_command, resource_path


def _ps(value):
    return "'" + str(value).replace("'", "''") + "'"


def shortcut_path():
    system = platform.system()
    if system == 'Windows':
        return Path(run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                         "[Environment]::GetFolderPath('Desktop')"])) / 'NAIS.lnk'
    desktop = Path.home() / 'Desktop'
    if system == 'Linux' and shutil.which('xdg-user-dir'):
        resolved = run(['xdg-user-dir', 'DESKTOP'])
        if resolved:
            desktop = Path(resolved)
    return desktop / ('NAIS.app' if system == 'Darwin' else 'NAIS.desktop')


def sync(project, enabled):
    if not enabled:
        remove(project)
        return
    from .platforms import inspect
    if not inspect()['desktop']:
        raise RuntimeError('Desktop shortcuts require a graphical desktop session.')
    record = load(project / '.nais/shortcut.json', {})
    path = Path(record['path']) if record.get('path') else shortcut_path()
    if not path.exists():
        return create(project)
    if not record:
        save(project / '.nais/shortcut.json', {'path': str(path)})
    return path


def create(project):
    argv = project_command(project, 'start')
    system = platform.system()
    title = 'NAIS'
    if any('\n' in str(value) or '\r' in str(value) for value in [project, *argv]):
        raise RuntimeError('Desktop shortcuts do not support paths containing newlines.')
    if load(project / '.nais/shortcut.json'):
        remove(project)
    icons = project / '.nais/icons'
    for name in ['nais.png', 'nais.ico', 'nais.icns']:
        source = resource_path('assets') / name
        if source.is_file():
            icons.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, icons / name)
    if system == 'Windows':
        # Resolve the actual Windows desktop, including OneDrive redirection.
        script = ("$ErrorActionPreference='Stop'; $desktop=[Environment]::GetFolderPath('Desktop'); "
                  '$path=Join-Path $desktop ' + _ps(title + '.lnk') + '; '
                  "$link=(New-Object -ComObject WScript.Shell).CreateShortcut($path); "
                  '$link.TargetPath=' + _ps(argv[0]) + '; '
                  '$link.Arguments=' + _ps(subprocess.list2cmdline(argv[1:])) + '; '
                  '$link.WorkingDirectory=' + _ps(project) + '; ' +
                  ('$link.IconLocation=' + _ps(str(icons / 'nais.ico') + ',0') + '; '
                   if (icons / 'nais.ico').exists() else '') +
                  '$link.Save(); Write-Output $path')
        encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
        path = Path(run(['powershell', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded]))
    else:
        desktop = Path.home() / 'Desktop'
        if system == 'Linux' and shutil.which('xdg-user-dir'):
            resolved = run(['xdg-user-dir', 'DESKTOP'])
            if resolved:
                desktop = Path(resolved)
        desktop.mkdir(parents=True, exist_ok=True)
        if system == 'Darwin':
            path = desktop / (title + '.app')
            if path.exists():
                shutil.rmtree(path)
            command = shlex.join(argv)
            script = 'tell application "Terminal"\nactivate\ndo script ' + json.dumps(command, ensure_ascii=False) + '\nend tell\n'
            run(['osacompile', '-o', path, '-e', script])
            if (icons / 'nais.icns').is_file():
                import plistlib
                destination = path / 'Contents/Resources/nais.icns'
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(icons / 'nais.icns', destination)
                info = path / 'Contents/Info.plist'
                metadata = plistlib.loads(info.read_bytes())
                metadata['CFBundleIconFile'] = 'nais.icns'
                info.write_bytes(plistlib.dumps(metadata))
        else:
            path = desktop / (title + '.desktop')
            def quote(value):
                value = str(value).replace('%', '%%')
                for char in ['\\', '"', '`', '$']:
                    value = value.replace(char, '\\' + char)
                return '"' + value + '"'
            atomic(path, '[Desktop Entry]\nType=Application\nName=NAIS\nComment=Open the NAIS launch menu\nExec=' +
                   ' '.join(quote(value) for value in argv) + '\nTerminal=true\nCategories=Development;Science;\n' +
                   ('Icon=' + str(icons / 'nais.png') + '\n' if (icons / 'nais.png').exists() else ''))
            path.chmod(0o755)
    save(project / '.nais/shortcut.json', {'path': str(path)})
    return path


def remove(project):
    record = load(project / '.nais/shortcut.json')
    path = Path(record['path']) if record else shortcut_path()
    # Accept the former project-specific name when migrating existing shortcuts.
    key = hashlib.sha256(str(project).encode()).hexdigest()[:8]
    if path.stem not in {'NAIS', f'NAIS - {project.name} - {key}'}:
        raise RuntimeError('Shortcut record does not match this project; preserving it.')
    if path.is_dir() and path.suffix == '.app':
        shutil.rmtree(path)
    elif path.is_file():
        path.unlink()
    (project / '.nais/shortcut.json').unlink(missing_ok=True)
