"""Project-scoped OpenResearch backend connections and workspace lifecycle."""
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import platform
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
from urllib.request import urlopen
from .browser import open_url

from .common import atomic, lock, run, save, toml_text


@contextmanager
def cli_session(project, host):
    import shutil
    if host not in {'codex', 'claude'}:
        raise RuntimeError('OpenResearch terminal integration supports Codex and Claude Code. Select one of these hosts.')
    orx = shutil.which('orx')
    if not orx:
        raise RuntimeError('OpenResearch is not installed. Run nais configure to install it.')
    project = project.resolve()
    with lock(project, 'openresearch-cli.lock'), ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='orx-cli-', dir=project / '.nais')))
        # Export bundled documentation without changing the user's OpenResearch store.
        guide = run([orx, '--no-telemetry', 'skill'], cwd=project,
                    env=dict(os.environ, XDG_CONFIG_HOME=str(folder / 'config')), encoding='utf-8', timeout=30) + '\n'
        if not guide.startswith('---\n') or 'name: openresearch-cli\n' not in guide:
            raise RuntimeError('OpenResearch did not return its CLI skill. Run orx skill to diagnose; the agent was not launched.')
        roots = ['.agents/skills', *(['.claude/skills'] if host == 'claude' else [])]
        for root in roots:
            target = project / root / 'openresearch-cli' / 'SKILL.md'
            if any(path.is_symlink() for path in [target, *target.parents] if path != project and project in path.parents):
                raise RuntimeError(f'Refusing to install a session skill through a symlink: {target}')
            if target.exists():
                if target.read_text(encoding='utf-8') != guide:
                    raise RuntimeError(f'Existing OpenResearch skill differs from the installed CLI guide: {target}. Preserve or relocate it before retrying.')
                continue
            atomic(target, guide)
            stack.callback(_remove_session_skill, target, guide)
        block = ('\n\n<!-- NAIS OpenResearch CLI session -->\n'
                 'This is an OpenResearch-managed NAIS terminal research session. '
                 'Read .agents/skills/openresearch-cli/SKILL.md before research work. '
                 'Use the installed orx CLI and load the relevant modules with orx skill <name>. '
                 'OpenResearch owns project registration, experiment trees, runs, logs, and compute submission; '
                 'do not substitute an independent experiment runner for its experiments. '
                 'For new standalone TP-1 jobs, prefer tp1_submit with the native backend unless '
                 'OpenResearch ownership is explicitly requested. Existing jobs keep their recorded backend; '
                 'never submit the same work through both paths. Check orx projects and current CLI help '
                 'before selecting a project; do not invent IDs or create/submit experiments just at startup. '
                 'App-only MCP tools are not assumed available in this terminal session. '
                 'Follow all NAIS NVIDIA SDK, isolated environment, artifact location, approval, and finite-budget '
                 'requirements. Ask for missing research objectives and limits before execution.\n'
                 '<!-- /NAIS OpenResearch CLI session -->\n')
        for name in ['AGENTS.md', *(['CLAUDE.md'] if host == 'claude' else [])]:
            path = project / name
            if path.is_symlink():
                raise RuntimeError(f'Refusing to change linked session instructions: {path}')
            original = path.read_bytes() if path.exists() else None
            atomic(path, (original.decode('utf-8').replace('\r\n', '\n') if original is not None else '') + block)
            stack.callback(_remove_session_instructions, path, block, original)
        print(f'OpenResearch CLI: {host}, project-local research skill loaded; use orx for research lifecycle.', flush=True)
        yield


def _remove_session_skill(path, guide):
    if path.is_file() and path.read_text(encoding='utf-8') == guide:
        path.unlink()
        if not any(path.parent.iterdir()):
            path.parent.rmdir()


def _remove_session_instructions(path, block, original):
    if not path.is_file():
        return
    text = path.read_text(encoding='utf-8')
    if block not in text:
        return
    remaining = text.replace(block, '', 1)
    if not remaining and original is None:
        path.unlink()
    elif original is not None and remaining == original.decode('utf-8').replace('\r\n', '\n'):
        path.write_bytes(original)
    else:
        atomic(path, remaining)


def launch_cli(project, cfg, host):
    from .launch import terminal_launch
    with cli_session(project, host):
        return terminal_launch(project, cfg, host)


def merge_config(destination, source):
    for key, value in source.items():
        if isinstance(value, dict):
            merge_config(destination.setdefault(key, {}), value)
        else:
            destination[key] = value


def backend_environment(spec, overrides):
    project = Path(spec['project'])
    state = project / '.nais/openresearch'
    env = dict(os.environ, ORX_DATA_DIR=str(state / 'workspace'))
    host, cfg = spec['host'], spec['cfg']
    models = cfg.get('models', {})
    if host == 'codex':
        home = state / 'codex'
        home.mkdir(parents=True, exist_ok=True, mode=0o700)
        document = {}
        path = home / 'config.toml'
        if spec['endpoint']:
            provider = {'name': 'NAIS', 'base_url': spec['endpoint'], 'wire_api': 'responses'}
            if models.get('auth') == 'codex_login':
                provider['requires_openai_auth'] = True
                env.pop('OPENAI_API_KEY', None)
                env.pop('CODEX_API_KEY', None)
            elif models.get('credential_env'):
                provider['env_key'] = models['credential_env']
            merge_config(document, {'model_provider': 'nais', 'model': models['model'],
                                    'model_providers': {'nais': provider}})
        for override in overrides:
            merge_config(document, tomllib.loads(override))
        if cfg['switchyard']['enabled'] and models.get('auth') != 'codex_login':
            document['model_providers'][document['model_provider']]['requires_openai_auth'] = False
        elif not cfg['switchyard']['enabled'] and env.get('OPENAI_API_KEY'):
            provider = document['model_providers'][document['model_provider']]
            provider.update(requires_openai_auth=False, env_key='OPENAI_API_KEY')
        atomic(path, toml_text(document))
        env['CODEX_HOME'] = str(home)
    else:
        home = state / 'claude'
        home.mkdir(parents=True, exist_ok=True, mode=0o700)
        env['CLAUDE_CONFIG_DIR'] = str(home)
        env['CLAUDE_SECURESTORAGE_CONFIG_DIR'] = str(home)
        settings = spec.get('claude_settings', {})
        atomic(home / 'settings.json', json.dumps(settings, indent=2) + '\n')
        env.update(settings.get('env', {}))
        if spec['endpoint']:
            env['ANTHROPIC_BASE_URL'] = spec['endpoint'].removesuffix('/v1')
            if models.get('credential_env') in env:
                env['ANTHROPIC_API_KEY'] = env[models['credential_env']]
            elif cfg['switchyard']['enabled']:
                env.pop('ANTHROPIC_AUTH_TOKEN', None)
                env['ANTHROPIC_API_KEY'] = 'nais-local-gateway'
        if cfg['switchyard']['enabled']:
            if not env.get('ANTHROPIC_API_KEY') and not env.get('ANTHROPIC_AUTH_TOKEN'):
                env['ANTHROPIC_API_KEY'] = 'nais-local-gateway'
            for key in ['ANTHROPIC_MODEL', 'ANTHROPIC_DEFAULT_OPUS_MODEL',
                        'ANTHROPIC_DEFAULT_SONNET_MODEL', 'ANTHROPIC_DEFAULT_HAIKU_MODEL']:
                env[key] = models['model']
    return env


def wait_workspace(spec, overrides):
    with socket.socket() as listener:
        listener.settimeout(.2)
        if listener.connect_ex(('127.0.0.1', 4791)) == 0:
            raise RuntimeError('Port 4791 is already in use. Close the other OpenResearch dashboard/service before launching this workspace.')
    env = backend_environment(spec, overrides)
    command = [spec['orx'], 'up', '--port', '4791', '--no-browser', '--no-agent']
    process = subprocess.Popen(command, cwd=spec['project'], env=env)
    url = 'http://127.0.0.1:4791'
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError('OpenResearch exited before starting the NAIS workspace. Close an existing dashboard for this project and retry.')
            try:
                with urlopen(url, timeout=1):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError('OpenResearch did not become ready within 60 seconds.')
        print(f'OpenResearch: {url}. Select {spec["host"]} for the NAIS-managed connection.', flush=True)
        if spec['cfg']['switchyard']['enabled']:
            print('Use model/route: ' + spec['cfg']['models']['model'], flush=True)
        if spec['host'] == 'codex':
            print('This project has its own Codex account store; sign in through OpenResearch if needed.', flush=True)
        if spec['open_browser']:
            open_url(url)
        return process.wait()
    finally:
        if process.poll() is None:
            if os.name == 'nt':
                process.terminate()
            else:
                process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def bridge_main(spec_path, arguments):
    spec = json.loads(Path(spec_path).read_text(encoding='utf-8'))
    if '--version' in arguments or '-V' in arguments:
        print(spec['agent_version'])
        return 0
    overrides = []
    index = 0
    while index < len(arguments):
        arg = arguments[index]
        if arg in ['-c', '--config']:
            overrides.append(arguments[index + 1])
            index += 2
        elif arg.startswith('--config='):
            overrides.append(arg.split('=', 1)[1])
            index += 1
        elif arg == '--plugin-dir' and spec['host'] == 'claude':
            # OpenResearch owns Claude's plugin setup; Relay observes proxy calls.
            index += 2
        elif arg == '--settings' and spec['host'] == 'claude':
            value = arguments[index + 1]
            settings = json.loads(value if value.lstrip().startswith('{') else Path(value).read_text(encoding='utf-8'))
            merge_config(spec.setdefault('claude_settings', {}), settings)
            index += 2
        else:
            raise RuntimeError(f'Unexpected Relay bridge argument: {arg.split("=", 1)[0]}')
    # Relay already supplies Claude's endpoint in the environment.
    if spec['host'] == 'claude':
        spec['endpoint'] = ''
        print('Relay observes model requests; OpenResearch manages backend tools and plugins.', flush=True)
    return wait_workspace(spec, overrides)


def launch_workspace(project, cfg, host):
    import shutil
    from .gateway import managed_gateway
    from .connections import relay_command
    from .codex_models import codex_command
    from .runtime import frozen
    orx = shutil.which('orx')
    if not orx:
        raise RuntimeError('OpenResearch is not installed. Run nais configure to install it.')
    with lock(project, 'openresearch.lock'), ExitStack() as stack:
        endpoint = stack.enter_context(managed_gateway(project, cfg)) if cfg['switchyard']['enabled'] else ''
        spec = {'project': str(project.resolve()), 'host': host, 'cfg': cfg, 'endpoint': endpoint,
                'orx': orx, 'open_browser': platform.system() in ['Windows', 'Darwin'] or bool(os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY'))}
        if not cfg['relay']['enabled']:
            return wait_workspace(spec, [])
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='orx-', dir=project / '.nais')))
        agent = codex_command('--version') if host == 'codex' else [shutil.which(host) or host, '--version']
        spec['agent_version'] = run(agent)
        save(folder / 'bridge.json', spec)
        if frozen():
            command = [sys.executable, '__openresearch_bridge', str(folder / 'bridge.json')]
        else:
            script = folder / 'bridge.py'
            atomic(script, 'import sys\nsys.path.insert(0, ' + repr(str(Path(__file__).resolve().parent.parent))
                   + ')\nfrom nais.openresearch import bridge_main\nraise SystemExit(bridge_main('
                   + repr(str(folder / 'bridge.json')) + ', sys.argv[1:]))\n')
            command = [sys.executable, str(script)]
        wrapper = folder / ('backend.cmd' if os.name == 'nt' else 'backend')
        atomic(wrapper, ('@echo off\r\n' + ' '.join('"' + part.replace('%', '%%') + '"' for part in command) + ' %*\r\n')
               if os.name == 'nt' else '#!/bin/sh\nexec ' + shlex.join(command) + ' "$@"\n')
        wrapper.chmod(0o700)
        with relay_command(project, cfg, [str(wrapper)], endpoint or None, agent=host) as argv:
            return subprocess.call(argv, cwd=project)
