"""TP-1 tool implementations using the caller's native SSH client."""
from datetime import datetime
import base64
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time

from .common import load, save, lock
from .tp1_remote import manifest
from .browser import BrowserError, is_wsl, open_url


class ToolError(RuntimeError):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code, self.details = code, details


def connection_failure(message):
    message = message.lower()
    cases = [
        ('host_key_changed', ['remote host identification has changed', 'offending '],
         'The SSH host key changed. Verify its fingerprint with the site owner before changing trust.'),
        ('host_key_required', ['host key verification failed', 'no ed25519 host key is known', 'no rsa host key is known', 'no ecdsa host key is known'],
         'Verify and trust the site host key through the native SSH client, then retry.'),
        ('connection_failed', ['could not resolve hostname', 'connection refused', 'connection timed out', 'no route to host'],
         'Check the hostname and network connection; authentication repair will not fix this error.'),
        ('authentication_required', ['permission denied (publickey', 'certificate invalid', 'certificate has expired',
                                     'access token has expired', 'failed to get token', 'failed to generate token',
                                     'cloudflareaccess.com', 'please open the following url'],
         'Complete TP-1 browser authentication, then verify this native SSH connection again.'),
    ]
    return next(((code, instruction) for code, patterns, instruction in cases if any(pattern in message for pattern in patterns)), None)


def execute(argv, *, timeout=30, input=None, cwd=None, env=None):
    try:
        result = subprocess.run([str(value) for value in argv], input=input, cwd=cwd, env=env,
                                text=True, encoding='utf-8', capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        outputs = [error.stderr or '', error.stdout or '']
        diagnostic = '\n'.join(value.decode('utf-8', errors='replace') if isinstance(value, bytes) else value for value in outputs)
        reason = connection_failure(diagnostic)
        if reason and reason[0] == 'authentication_required':
            raise ToolError(*reason) from None
        raise ToolError('timeout', 'Operation timed out; inspect existing remote state before retrying.') from None
    if result.returncode:
        # Cloudflare authentication output can contain bearer URLs. Never return it.
        if Path(argv[0]).stem.lower() in {'ssh', 'sftp', 'rsync', 'cloudflared'}:
            reason = connection_failure(result.stderr + '\n' + result.stdout)
            if reason:
                raise ToolError(*reason, exit_code=result.returncode)
        raise ToolError('process_failed', f'{Path(argv[0]).name} exited with code {result.returncode}.',
                        exit_code=result.returncode)
    return result.stdout


def executable(name):
    path = shutil.which(name)
    if not path and platform.system() == 'Windows' and name in {'code', 'cursor'}:
        relative = 'Microsoft VS Code' if name == 'code' else 'cursor'
        for root in [Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs',
                     Path(os.environ.get('ProgramFiles', 'C:/Program Files'))]:
            candidate = root / relative / 'bin' / (name + '.cmd')
            if candidate.is_file():
                path = str(candidate)
                break
    if not path and platform.system() == 'Darwin' and name in {'code', 'cursor'}:
        application = 'Visual Studio Code.app' if name == 'code' else 'Cursor.app'
        for root in [Path('/Applications'), Path.home() / 'Applications']:
            candidate = root / application / 'Contents/Resources/app/bin' / name
            if candidate.is_file():
                path = str(candidate)
                break
    if not path:
        raise ToolError('missing_client', f'{name} is not installed or discoverable by this tool process.',
                        client=name, next_step=f'Install/configure {name} on this computer, then retry. No software was installed.')
    return path


def editor_command(path, args):
    if os.name == 'nt' and path.lower().endswith(('.cmd', '.bat')):
        # Bypass cmd.exe: its percent expansion corrupts percent-encoded URIs.
        text = Path(path).read_text(encoding='utf-8-sig')
        match = re.search(r'"%~dp0([^"\r\n]+\.exe)"\s+"%~dp0([^"\r\n]+cli\.js)"\s+%\*', text, re.I)
        if not match:
            raise ToolError('unsupported_launcher', 'Cannot resolve this editor batch launcher to its native Electron CLI.')
        binary, script = [(Path(path).parent / part).resolve() for part in match.groups()]
        if not binary.is_file() or not script.is_file():
            raise ToolError('unsupported_launcher', 'Editor launcher references unavailable CLI files.')
        return [str(binary), str(script), *args]
    return [path, *args]


def target(host, username):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', host):
        raise ValueError('host must be an SSH alias or hostname, without options or user@.')
    if not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_.-]*', username):
        raise ValueError('Expected a Linux username.')
    client = 'ssh' if on_tp1_login_node() and host in {'tp1', 'trdc01.taipei-1.dev', 'TRDC-01'} else executable('ssh')
    return [client, '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'ConnectTimeout=15', '-l', username, host]


def on_tp1_login_node():
    import socket
    return (platform.system() == 'Linux' and socket.gethostname().split('.')[0].upper() == 'TRDC-01'
            and Path('/etc/profile.d/modules.sh').is_file() and Path('/mnt/home').is_dir())


def remote(host, username, action, *, _implementation='tp1_remote.py', **values):
    from .tp1_ssh import ensure_config
    local = on_tp1_login_node() and host in {'tp1', 'trdc01.taipei-1.dev', 'TRDC-01'}
    configuration = {'status': 'local_login_node'} if local else ensure_config(host, username)
    payload = base64.b64encode(json.dumps(dict(values, username=username, action=action)).encode()).decode()
    if _implementation not in {'tp1_remote.py', 'tp1_slurm_remote.py'}:
        raise ValueError('Unknown remote helper.')
    source = Path(__file__).with_name(_implementation).read_text(encoding='utf-8')
    program = 'import sys\nsys.argv = [sys.argv[0], ' + repr(payload) + ']\n' + source
    command = [sys.executable, '-'] if local else [*target(host, username), 'python3 -']
    output = execute(command, input=program, timeout=45)
    lines = [line.removeprefix('NAIS_TP1_JSON=') for line in output.splitlines()
             if line.startswith('NAIS_TP1_JSON=')]
    if not lines:
        raise ToolError('invalid_remote_response', 'No structured response; verify SSH and remote Python 3.11+.')
    response = json.loads(lines[-1])
    if not response['ok']:
        raise ToolError(response.get('error_code', 'remote_error'), response['error'])
    return dict(response['result'], ssh_config=configuration)


def audit(project, operation, result):
    now = datetime.now().astimezone()
    folder = project / 'history' / now.date().isoformat() / ('tp1-' + operation) / (now.strftime('%H%M%S-%f'))
    save(folder / 'result.json', result)
    return str(folder / 'result.json')


def preflight(project, host, username, operation='login', email=None, application='vscode', backend=None):
    from .tp1_ssh import ensure_config
    if operation not in {'login', 'upload', 'editor', 'submit'}:
        raise ValueError('Unknown TP-1 operation.')
    if application not in {'vscode', 'cursor'}:
        raise ValueError('Use vscode or cursor.')
    if operation == 'editor' and 'microsoft' in platform.release().lower():
        raise ToolError('ui_handoff_required', 'Run the Windows-native TP-1 tool server to open the Windows editor from WSL.')
    configuration = ({'status': 'local_login_node'} if on_tp1_login_node() and host in {'tp1', 'trdc01.taipei-1.dev', 'TRDC-01'}
                     else ensure_config(host, username))
    tools = {}
    transfer = {}
    if operation == 'upload':
        method = 'sftp'
        client = shutil.which('rsync') if platform.system() != 'Windows' else None
        if client:
            help_text = execute([client, '--help'])
            flag = next((flag for flag in ['--secluded-args', '--protect-args'] if flag in help_text), None)
            if flag:
                method = 'rsync'
                transfer['rsync_arguments'] = [flag]
            else:
                transfer['transfer_reason'] = 'Installed rsync lacks protected remote arguments; using native SFTP.'
        else:
            transfer['transfer_reason'] = 'Native compatible rsync unavailable; using native SFTP.'
        tools[method] = executable(method)
    elif operation == 'editor':
        client = executable('code' if application == 'vscode' else 'cursor')
        env = dict(os.environ, ELECTRON_RUN_AS_NODE='1') if client.lower().endswith(('.cmd', '.bat')) else None
        extensions = execute(editor_command(client, ['--list-extensions']), env=env).lower().splitlines()
        extension = {'vscode': 'ms-vscode-remote.remote-ssh', 'cursor': 'anysphere.remote-ssh'}[application]
        if extension not in extensions:
            raise ToolError('extension_required', f'Install {extension} in {application}, then retry. No software was installed.',
                            extension=extension, ssh_config=configuration)
        tools['editor'] = client
    elif operation == 'submit':
        submission_configuration(project, backend or 'native')
    try:
        identity = remote(host, username, 'identity')
        if operation == 'submit' and (backend or 'native') == 'native':
            from .tp1_slurm import call_remote
            slurm = call_remote(host, username, 'info')
    except ToolError as error:
        if error.code != 'authentication_required':
            error.details.setdefault('ssh_config', configuration)
            raise
        handoff = login(project, host, username, action='browser', email=email) if email else {}
        next_step = 'Complete browser authentication with your registered email/code/MFA, then rerun the operation.'
        if not email:
            next_step = 'Call tp1_login(action="browser", email=...), complete browser verification, then rerun the operation.'
        return {**handoff, 'status': 'user_action_required', 'operation': operation,
                'reason': 'authentication_required', 'ssh_config': configuration,
                'next_step': next_step + ' This request has not proceeded past prerequisite checks.'}
    result = {'status': 'ready', 'operation': operation, 'identity': identity,
              'ssh_config': configuration, 'tools': tools, **transfer}
    if operation == 'submit' and (backend or 'native') == 'native':
        result['slurm'] = slurm
        result['backend'] = 'native'
    return result


def login(project, host, username, action='check', email=None, hostname=None):
    from .tp1_ssh import ensure_config
    if hostname is not None and action != 'configure':
        raise ValueError('hostname is accepted only with action=configure.')
    if action == 'configure':
        return {'status': 'configured', 'ssh_config': ensure_config(host, username, hostname)}
    if action == 'check':
        readiness = preflight(project, host, username, email=email)
        if readiness['status'] != 'ready':
            return readiness
        return {'status': 'authenticated', **readiness['identity'], 'ssh_config': readiness['ssh_config']}
    target(host, username)
    if action != 'browser':
        raise ValueError('Use check, configure or browser.')
    if not email or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        raise ValueError('Provide the user-supplied registered email for browser authentication.')
    # Browser authentication is deliberately a user handoff, never an OTP API.
    url = 'https://trdc01.taipei-1.dev'
    configuration = ensure_config(host, username)
    if configuration['hostname'] != 'trdc01.taipei-1.dev':
        raise ToolError('site_required', 'Browser login supports the documented TP-1 cluster; other clusters need their site procedure.')
    if is_wsl():
        try:
            open_url(url)
        except BrowserError as error:
            raise ToolError('ui_handoff_required', str(error)) from None
    elif platform.system() == 'Windows':
        candidates = [Path(os.environ.get(root, '')) / suffix for suffix in
                      ['Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe']
                      for root in ['ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA']]
        browser = next((path for path in candidates if path.is_file()), None)
        if not browser:
            raise ToolError('browser_required', 'Edge/Chrome is unavailable; ask which UI browser to use.')
        subprocess.Popen([str(browser), url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif platform.system() == 'Darwin':
        browser = next((root / (app + '.app') for app in ['Microsoft Edge', 'Google Chrome']
                        for root in [Path('/Applications'), Path.home() / 'Applications']
                        if (root / (app + '.app')).is_dir()), None)
        if not browser:
            raise ToolError('browser_required', 'Edge/Chrome is unavailable; ask which UI browser to use.')
        execute(['open', '-a', str(browser), url])
    else:
        browser = next((shutil.which(name) for name in ['microsoft-edge', 'google-chrome']
                        if shutil.which(name)), None)
        if not browser or not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
            raise ToolError('ui_handoff_required', 'Open the TP-1 URL in Edge/Chrome on the UI computer.')
        subprocess.Popen([browser, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {'status': 'user_action_required', 'url': url, 'ssh_config': configuration,
            'next_step': 'Enter your registered email, code and MFA in the browser. Then call tp1_login(check). '
                         'This tool does not claim a code was sent or that SSH certificates were renewed.'}


def upload(project, host, username, source, destination, email=None):
    path = Path(source).expanduser()
    if not path.is_absolute() or not path.exists() or path.is_symlink():
        raise ValueError('source must be an existing absolute local file/directory without symlinks.')
    path = path.resolve()
    readiness = preflight(project, host, username, operation='upload', email=email)
    if readiness['status'] != 'ready':
        return readiness
    expected = manifest(path)
    size = sum(item['bytes'] for item in expected.values())
    # WSL is a separate SSH/certificate environment; never silently switch clients.
    method, client = next(iter(readiness['tools'].items()))
    reserved = remote(host, username, 'reserve_upload', destination=destination, name=path.name,
                      directory=path.is_dir(), bytes=size)
    destination_path = reserved['destination']
    result = {'status': 'incomplete', 'host': host, 'username': username, 'source': str(path),
              'destination': destination_path, 'method': method, 'files': len(expected), 'bytes': size,
              'ssh_config': readiness['ssh_config'],
              'quota': reserved['quota'], 'reason': readiness.get('transfer_reason', '')}
    record = audit(project, 'upload', result)
    save(Path(record).with_name('manifest.json'), expected)
    started = time.monotonic()
    try:
        if method == 'rsync':
            transport = shlex.join(target(host, username)[:-1])
            # No owner/group/permission propagation from the local filesystem.
            execute([client, '-r', '--partial', *readiness.get('rsync_arguments', ['--protect-args']), '-e', transport,
                     str(path) + ('/' if path.is_dir() else ''),
                     host + ':' + destination_path + ('/' if path.is_dir() else '')], timeout=3600)
        else:
            def quote(value, *, source=False):
                if any(c in value for c in '\r\n\0'):
                    raise ValueError('SFTP paths cannot contain newlines or NUL.')
                if source and os.name != 'nt':
                    value = re.sub(r'([\\*?\[\]])', r'\\\1', value)
                return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'
            batch = 'put ' + ('-r ' if path.is_dir() else '') + quote(path.as_posix(), source=True) + ' ' + quote(destination_path) + '\n'
            if path.is_dir():
                # SFTP put -r copies the directory into its existing parent.
                batch = 'put -r ' + quote(path.as_posix(), source=True) + ' ' + quote(str(PurePosixPath(destination_path).parent)) + '\n'
            execute([client, '-b', '-', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                     '-o', 'ConnectTimeout=15', username + '@' + host], input=batch, timeout=3600)
        observed = remote(host, username, 'verify_upload', path=destination_path)
        if observed['manifest'] != expected:
            raise ToolError('integrity_failed', 'Destination manifest differs from the local source.')
        result.update(status='verified', sha256_verified=True, elapsed_seconds=time.monotonic() - started)
    except (ToolError, OSError, ValueError) as error:
        result.update(error=str(error), next_step='Inspect this destination before retrying; partial data is preserved.')
        save(Path(record), result)
        raise ToolError('upload_incomplete', str(error), destination=destination_path, record=record) from None
    save(Path(record), result)
    return dict(result, record=record)


def editor(project, host, username, folder='home', application='vscode', email=None):
    from urllib.parse import quote
    readiness = preflight(project, host, username, operation='editor', email=email, application=application)
    if readiness['status'] != 'ready':
        return readiness
    if platform.system() == 'Linux' and not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        raise ToolError('ui_handoff_required', 'Open the editor on a graphical UI computer; this Linux session has no display.')
    client = readiness['tools']['editor']
    env = dict(os.environ, ELECTRON_RUN_AS_NODE='1') if client.lower().endswith(('.cmd', '.bat')) else None
    identity = remote(host, username, 'inspect_folder', folder=folder)
    uri = 'vscode-remote://ssh-remote+' + host + quote(identity['folder'], safe='/')
    execute(editor_command(client, ['--new-window', '--folder-uri', uri]), env=env)
    return {'status': 'launched', 'host': host, 'username': username, 'folder': identity['folder'],
            'ssh_config': readiness['ssh_config'],
            'application': application, 'connection_verified': True, 'editor_ui_verified': False,
            'terminal_initialization': 'unverified',
            'next_step': 'Inspect the actual remote editor and fresh terminals. For first-time Slurm/profile setup use tp1-editor references/manual.md.'}


def submission_configuration(project, backend='native'):
    if backend == 'native':
        return {'owner': 'native'}
    if backend != 'openresearch':
        raise ValueError('Use native or openresearch.')
    settings = load(project / '.nais/tp1.json', {})
    adapter = settings.get('submission', {})
    command = adapter.get('command')
    if not isinstance(command, list) or not command or not all(isinstance(part, str) and part for part in command):
        raise ToolError('site_unconfigured', 'Configure the owner-supplied submission adapter in .nais/tp1.json. '
                        'No scheduler commands or OpenResearch experiment IDs are invented.')
    project_settings = project / '.nais/project.toml'
    if project_settings.exists():
        import tomllib
        manager = tomllib.loads(project_settings.read_text(encoding='utf-8')).get('manager')
        if manager == 'openresearch' and adapter.get('owner') != 'openresearch':
            raise ToolError('workflow_owner', 'OpenResearch must own submission for this project.')
    if (project / '.nais/openresearch-cli.lock').exists() and adapter.get('owner') != 'openresearch':
        raise ToolError('workflow_owner', 'This active OpenResearch session must use its OpenResearch adapter.')
    return adapter


def submit(project, host, username, action, request_id, job=None, email=None, backend=None):
    target(host, username)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}', request_id):
        raise ValueError('request_id must be 1-80 letters, digits, underscores or hyphens.')
    state = load(project / '.nais/tp1-submissions' / (request_id + '.json'), {})
    recorded_backend = state.get('backend', 'openresearch' if state.get('adapter') else None)
    if backend is not None and recorded_backend is not None and backend != recorded_backend:
        raise ToolError('workflow_owner', 'This request belongs to another backend; inspect it through its original owner.')
    selected = recorded_backend or backend or 'native'
    if selected == 'native':
        from .tp1_slurm import submit as native_submit
        return native_submit(project, host, username, action, request_id, job, email)
    if selected != 'openresearch':
        raise ValueError('Use native or openresearch.')
    return _submit_adapter(project, host, username, action, request_id, job, email)


def _submit_adapter(project, host, username, action, request_id, job=None, email=None):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}', request_id):
        raise ValueError('request_id must be 1-80 letters, digits, underscores or hyphens.')
    adapter = submission_configuration(project, 'openresearch')
    command = adapter['command']
    if action not in {'prepare', 'submit', 'status'}:
        raise ValueError('Use prepare, submit or status.')
    if action != 'prepare' and job is not None:
        raise ValueError('job is accepted only during prepare; later calls use that exact prepared job.')
    with lock(project, 'tp1-submit.lock'):
        state_file = project / '.nais/tp1-submissions' / (request_id + '.json')
        state = load(state_file, {})
        if state and (state['host'], state['username']) != (host, username):
            raise ValueError('request_id belongs to a different connection.')
        if action == 'submit' and state.get('status') != 'prepared':
            raise ToolError('inspect_before_retry', 'Prepare once before submission; after any attempt call status. Never retry an ambiguous submission automatically.')
        if action == 'prepare':
            if state:
                raise ToolError('request_exists', 'Use status for this request_id; do not overwrite a previous attempt.')
            required = {'partition', 'nodes', 'gpus', 'wall_time_minutes', 'total_budget_minutes', 'workload'}
            if not isinstance(job, dict) or required - job.keys():
                raise ValueError('job needs partition, nodes, gpus, wall_time_minutes, total_budget_minutes and workload.')
            if any(type(job[key]) is not int or job[key] <= 0 for key in ['nodes', 'wall_time_minutes', 'total_budget_minutes']):
                raise ValueError('Resource and finite budget values must be positive integers.')
            if type(job['gpus']) is not int or job['gpus'] < 0:
                raise ValueError('gpus must be a nonnegative integer.')
            if any(not isinstance(job[key], str) or not job[key].strip() for key in ['partition', 'workload']):
                raise ValueError('partition and workload must be nonempty strings supplied by the user/site workflow.')
            if job['wall_time_minutes'] > job['total_budget_minutes']:
                raise ValueError('Per-attempt wall time exceeds the total authorized budget.')
            state = {'host': host, 'username': username, 'job': job, 'adapter': adapter}
        elif not state:
            raise ToolError('unknown_request', 'No prepared or attempted submission has this request_id.')
        if state.get('adapter') != adapter:
            raise ToolError('adapter_changed', 'The adapter changed after preparation; inspect this request before continuing.')
        readiness = preflight(project, host, username, operation='submit', email=email, backend='openresearch')
        if readiness['status'] != 'ready':
            return dict(readiness, request_id=request_id)
        if action == 'submit':
            state['status'] = 'attempting'
            save(state_file, state)
        try:
            response = json.loads(execute(command, input=json.dumps({
                'action': action, 'request_id': request_id, 'host': host, 'username': username,
                'job': state['job'], 'previous': state.get('plan') if action == 'submit' else state.get('response')}), cwd=project, timeout=45))
            if not isinstance(response, dict):
                raise ValueError('Adapter must return a JSON object.')
            if action == 'prepare':
                # A site adapter owns live partition limits, isolation and finite requeues.
                if response.get('ready') is not True or not response.get('summary'):
                    raise ToolError('adapter_not_ready', 'Adapter did not provide a ready plan and reviewable summary.')
                state['status'] = 'prepared'
                state['plan'] = response
            elif action == 'submit':
                if not response.get('job_id'):
                    raise ToolError('ambiguous_submission', 'No job_id returned; inspect status before doing anything else.')
                state['status'] = 'submitted'
            elif response.get('job_id'):
                state['status'] = 'submitted'
            state['response'] = response
        except (ToolError, ValueError, OSError) as error:
            if action == 'submit':
                state['status'] = 'ambiguous'
                save(state_file, state)
                audit(project, 'submit', {'request_id': request_id, 'status': 'ambiguous',
                                         'message': str(error), 'next_step': 'Inspect status; do not resubmit.'})
            raise
        save(state_file, state)
        result = {'request_id': request_id, 'status': state['status'], 'result': response,
                  'ssh_config': readiness['ssh_config']}
        result['record'] = audit(project, 'submit', result)
        return result


def server_config(project):
    if getattr(sys, 'frozen', False):
        command, args = sys.executable, ['--project', str(project), 'tp1', 'serve']
    else:
        command, args = sys.executable, [str(Path(__file__).with_name('tp1_server.py')),
                                        '--project', str(project), 'tp1', 'serve']
    return {'command': command, 'args': args}


def agent_arguments(project, host):
    spec = server_config(project)
    if host == 'codex':
        return ['-c', 'mcp_servers.nais_tp1.command=' + json.dumps(spec['command']),
                '-c', 'mcp_servers.nais_tp1.args=' + json.dumps(spec['args'])]
    if host == 'claude':
        return ['--mcp-config', json.dumps({'mcpServers': {'nais_tp1': spec}})]
    return []
