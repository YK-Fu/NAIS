"""Maintain the native client's TP-1 entries without evaluating Match exec."""
from datetime import datetime
import base64
import os
from pathlib import Path
import re
import shlex
import stat
import tempfile

from .tp1 import ToolError, executable, target
from .browser import BrowserError, ensure_wsl_opener, is_wsl

DEFAULT_HOST = 'trdc01.taipei-1.dev'
HEADER = re.compile(r'^\s*(Host|Match)\s+(.*?)\s*$', re.I)


def sections(text):
    result = []
    for line in text.splitlines(keepends=True):
        match = HEADER.match(line.rstrip('\r\n'))
        if match or not result:
            result.append([match, []])
        result[-1][1].append(line)
    return result


def words(value):
    return shlex.split(value, comments=True, posix=True)


def configured_hostname(text, host):
    for header, lines in sections(text):
        if header and header[1].lower() == 'host' and host.lower() in [word.lower() for word in words(header[2])]:
            for line in lines[1:]:
                match = re.match(r'^\s*HostName(?:\s+|\s*=\s*)(\S+)', line, re.I)
                if match:
                    return match[1].strip('"')
    return None


def remove_entries(text, names):
    result = []
    for header, lines in sections(text):
        if not header:
            result.extend(lines)
            continue
        kind, condition = header[1].lower(), words(header[2])
        if kind == 'host':
            remaining = [name for name in condition if name.lower() not in names]
            if len(remaining) == len(condition):
                result.extend(lines)
            elif remaining:
                # Split shared Host entries so other aliases retain all their options.
                result.append('Host ' + ' '.join(remaining) + '\n')
                result.extend(lines[1:])
            else:
                result.extend(line for line in lines[1:] if not line.strip() or line.lstrip().startswith('#'))
        elif condition and condition[0].lower() in {'host', 'originalhost'} and len(condition) > 1:
            patterns = condition[1].split(',')
            remaining = [name for name in patterns if name.lower() not in names]
            if len(remaining) == len(patterns):
                result.extend(lines)
            elif remaining:
                # Preserve the rest of a shared Match expression byte-for-byte.
                line = re.sub(r'(^\s*Match\s+(?:originalhost|host)\s+)\S+',
                              lambda match: match[1] + ','.join(remaining), lines[0], count=1, flags=re.I)
                result.extend([line, *lines[1:]])
            else:
                result.extend(line for line in lines[1:] if not line.strip() or line.lstrip().startswith('#'))
        else:
            result.extend(lines)
    return ''.join(result)


def cloudflared_path():
    path = executable('cloudflared')
    if os.name == 'nt':
        import ctypes
        buffer = ctypes.create_unicode_buffer(32768)
        count = ctypes.windll.kernel32.GetShortPathNameW(path, buffer, len(buffer))
        if count and count < len(buffer):
            path = buffer.value
        path = path.replace('\\', '/')
    if any(char in path for char in '\r\n\0%'):
        raise ToolError('invalid_client_path', 'cloudflared path contains unsupported SSH tokens/control characters.')
    return path


def stanza(host, username, hostname, client):
    command = (client if re.fullmatch(r'[A-Za-z0-9_./:+~-]+', client) else '"' + client + '"') if os.name == 'nt' else shlex.quote(client)
    if is_wsl():
        try:
            opener = ensure_wsl_opener()
        except BrowserError as error:
            raise ToolError('ui_handoff_required', str(error)) from None
        # cloudflared runs xdg-open directly, so BROWSER alone is insufficient.
        browser_path = str(opener.parent) + ':' + os.environ.get('PATH', os.defpath)
        command = ('env PATH=' + shlex.quote(browser_path).replace('%', '%%') + ' BROWSER='
                   + shlex.quote(str(opener)).replace('%', '%%') + ' ' + command)
    certificate = command + ' access ssh-gen --hostname %h'
    if os.name == 'nt' and command.startswith('"'):
        # Match exec cannot nest double quotes; encode only the certificate command.
        script = "& '" + client.replace("'", "''") + "' access ssh-gen --hostname '" + hostname + "'; exit $LASTEXITCODE"
        encoded = base64.b64encode(script.encode('utf-16-le')).decode()
        powershell = executable('powershell').replace('\\', '/')
        if not re.fullmatch(r'[A-Za-z0-9_./:+~-]+', powershell):
            raise ToolError('invalid_client_path', 'Windows PowerShell must have a shell-safe absolute path for Match exec.')
        certificate = powershell + ' -NoProfile -NonInteractive -WindowStyle Hidden -EncodedCommand ' + encoded
    certificate = certificate.replace('\\', '\\\\').replace('"', '\\"')
    return (f'# NAIS TP-1 BEGIN {host}\n'
            f'Host {host}\n'
            f'  HostName {hostname}\n'
            f'  User {username}\n'
            '  Port 22\n'
            '  IdentitiesOnly yes\n'
            '  ProxyJump none\n'
            f'Match originalhost {host} exec "{certificate}"\n'
            f'  ProxyCommand {command} access ssh --hostname %h\n'
            '  IdentityFile ~/.cloudflared/%h-cf_key\n'
            '  CertificateFile ~/.cloudflared/%h-cf_key-cert.pub\n'
            'Host *\n'
            f'# NAIS TP-1 END {host}\n')


def ensure_config(host, username, hostname=None, *, path=None):
    target(host, username)  # Validate before inspecting or changing any paths.
    client = cloudflared_path()
    path = (path or Path.home() / '.ssh/config').expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = path.with_name(path.name + '.nais-lock')
    try:
        descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ToolError('config_busy', 'Another SSH config update is running; inspect the lock before retrying.') from None
    os.close(descriptor)
    temporary = None
    try:
        original = path.read_bytes() if path.exists() else b''
        text = original.decode('utf-8-sig')
        existing = configured_hostname(text, host)
        managed = re.compile(r'(?mi)^# NAIS TP-1 BEGIN ' + re.escape(host) + r'\r?\n[\s\S]*?^# NAIS TP-1 END ' + re.escape(host) + r'\r?\n?')
        if hostname is None:
            if host.lower() == DEFAULT_HOST:
                hostname = DEFAULT_HOST
            elif existing and (managed.search(text) or existing.lower().endswith('.taipei-1.dev')):
                hostname = existing
            elif existing and existing.lower() != host.lower():
                raise ToolError('host_conflict', 'This alias points to another host. Use tp1_login(configure, hostname=...) to explicitly select its TP-1 destination.')
            elif host.lower().endswith('.taipei-1.dev'):
                hostname = host
            elif '.' not in host and not existing:
                hostname = DEFAULT_HOST
            else:
                raise ToolError('hostname_required', 'Use tp1_login(configure, hostname=...) to select the TP-1 hostname explicitly.')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]*', hostname):
            raise ValueError('hostname must be a DNS hostname, without options, ports or URL syntax.')
        block = stanza(host, username, hostname, client)
        # The first SSH value wins. Put the exact entry before wildcard/Include defaults.
        rest = managed.sub('', text)
        rest = remove_entries(rest, {host.lower()})
        updated = block + rest
        if updated.encode('utf-8') == original:
            return {'status': 'matching', 'path': str(path), 'host': host, 'hostname': hostname, 'username': username}
        backup = None
        if path.exists():
            from uuid import uuid4
            backup = path.with_name(path.name + '.nais-backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f')
                                    + '-' + uuid4().hex[:8])
            with backup.open('xb') as stream:
                stream.write(original)
            if os.name != 'nt':
                backup.chmod(0o600)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(updated.encode('utf-8'))
        if os.name != 'nt':
            temporary.chmod(stat.S_IMODE(path.stat().st_mode) & 0o600 if path.exists() else 0o600)
        if (path.read_bytes() if path.exists() else b'') != original:
            raise ToolError('config_changed', 'SSH config changed during the update; the new file was not installed.')
        os.replace(temporary, path)
        return {'status': 'updated' if original else 'created', 'path': str(path), 'backup': str(backup) if backup else None,
                'host': host, 'hostname': hostname, 'username': username}
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
        lock_path.unlink()
