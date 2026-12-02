import contextlib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib


def run(args, **kwargs):
    result = subprocess.run([str(x) for x in args], text=True, capture_output=True,
                            timeout=kwargs.pop('timeout', 120), **kwargs)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
        f.write(content)
        name = f.name
    try:
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def save(path, data):
    atomic(path, json.dumps(data, indent=2) + '\n')


def load(path, default=None):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def save_config(project, data):
    lines = []
    def table(value, prefix=()):
        if prefix:
            lines.append('[' + '.'.join(json.dumps(x) for x in prefix) + ']')
        for key, item in value.items():
            if not isinstance(item, dict):
                lines.append(json.dumps(key) + ' = ' + json.dumps(item, ensure_ascii=False))
        lines.append('')
        for key, item in value.items():
            if isinstance(item, dict):
                table(item, prefix + (key,))
    table(data)
    atomic(project / '.nais/project.toml', '\n'.join(lines))


def config(project):
    path = project / '.nais/project.toml'
    if not path.exists():
        raise RuntimeError('Run nais configure to complete setup.')
    value = tomllib.loads(path.read_text(encoding='utf-8'))
    if value.get('schema_version') != 1:
        raise RuntimeError('Unsupported configuration version; explicit migration is required.')
    return value


@contextlib.contextmanager
def lock(project, name='operation.lock'):
    state = project / '.nais'
    state.mkdir(parents=True, exist_ok=True)
    path = state / name
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise RuntimeError(f'Another operation is running. After a crash, verify it stopped before removing .nais/{name}.') from None
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        path.unlink(missing_ok=True)


def digest(path):
    if path.is_symlink():
        raise RuntimeError(f'Symlink in managed skills: {path}')
    h = hashlib.sha256()
    for entry in sorted(path.rglob('*')):
        if entry.is_symlink():
            raise RuntimeError(f'Symlink in managed skills: {entry}')
        if entry.is_file():
            h.update(entry.relative_to(path).as_posix().encode() + b'\0' + entry.read_bytes() + b'\0')
    return h.hexdigest()


def toml_text(data):
    """Serialize config data, including arrays of tables, preserving semantics."""
    def scalar(value):
        if isinstance(value, bool):
            return str(value).lower()
        if isinstance(value, list):
            return '[' + ', '.join(scalar(x) for x in value) + ']'
        return json.dumps(value, ensure_ascii=False)
    lines = []
    def table(value, prefix=(), header=True, array=False):
        if prefix and header:
            name = '.'.join(json.dumps(x) for x in prefix)
            lines.append(('[' if not array else '[[') + name + (']' if not array else ']]'))
        for key, item in value.items():
            if not isinstance(item, dict) and not (isinstance(item, list) and item and isinstance(item[0], dict)):
                lines.append(json.dumps(key) + ' = ' + scalar(item))
        lines.append('')
        for key, item in value.items():
            if isinstance(item, dict):
                table(item, prefix + (key,))
            elif isinstance(item, list) and item and isinstance(item[0], dict):
                for entry in item:
                    table(entry, prefix + (key,), array=True)
    table(data)
    return '\n'.join(lines)
