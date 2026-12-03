"""Small SSH-side host operations; no workload execution or dependencies."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys


def manifest(path):
    result = {}
    entries = sorted(path.rglob('*')) if path.is_dir() else [path]
    for entry in entries:
        if entry.is_symlink():
            raise ValueError('Symlinks are not supported by this upload tool.')
        if entry.is_file():
            with entry.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            result[entry.relative_to(path).as_posix() if path.is_dir() else '.'] = {
                'bytes': entry.stat().st_size, 'sha256': digest}
        elif not entry.is_dir():
            raise ValueError('Only regular files and directories are supported.')
    return result


def operate(data):
    import pwd
    account = pwd.getpwuid(os.getuid())
    identity = {'username': account.pw_name, 'hostname': os.uname().nodename,
                'home': account.pw_dir, 'shell': account.pw_shell}
    if account.pw_name != data['username']:
        raise ValueError('Remote account differs from the requested username.')
    action = data['action']
    if action == 'identity':
        return identity
    if action == 'inspect_folder':
        folder = Path(account.pw_dir if data['folder'] == 'home' else data['folder'])
        if not folder.is_absolute() or not folder.is_dir():
            raise ValueError('Expected an existing absolute remote directory.')
        return {**identity, 'folder': str(folder.resolve())}
    if action == 'reserve_upload':
        folder = Path(account.pw_dir if data['destination'] == 'home' else data['destination'])
        if not folder.is_absolute() or not folder.is_dir() or not os.access(folder, os.W_OK):
            raise ValueError('Upload destination must be an existing writable absolute directory.')
        if shutil.disk_usage(folder).free < data['bytes']:
            raise ValueError('Insufficient filesystem free space.')
        # Exclusive reservation protects pre-existing files, including dangling symlinks.
        target = folder / data['name']
        if data['directory']:
            target.mkdir(mode=0o700)
        else:
            descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(descriptor)
        return {**identity, 'destination': str(target), 'quota': 'not independently verified'}
    if action == 'verify_upload':
        path = Path(data['path'])
        observed = manifest(path)
        return {'destination': str(path), 'manifest': observed,
                'files': len(observed), 'bytes': sum(item['bytes'] for item in observed.values())}
    raise ValueError('Unknown remote operation.')


if __name__ == '__main__':
    try:
        response = {'ok': True, 'result': operate(json.loads(base64.b64decode(sys.argv[1])))}
    except (OSError, ValueError, KeyError) as error:
        response = {'ok': False, 'error': str(error)}
    print('NAIS_TP1_JSON=' + json.dumps(response))
