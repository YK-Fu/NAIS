import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
from .browser import open_url
from .common import run


CODEX_DISPLAY_ARGS = ['-c', 'tui.status_line=["model-name","current-dir","thread-name"]']


def validate_remote(cfg):
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.@-]*', cfg.get('ssh', '')):
        raise RuntimeError('Use an SSH config alias or user@host, without options.')
    if not cfg.get('remote_project', '').startswith('/') or '\n' in cfg['remote_project']:
        raise RuntimeError('Remote project directory must be an absolute Unix path. Windows remote paths are not yet supported.')


def available_uis(cfg, host):
    modes = ['cli']
    if cfg['relay']['enabled'] or cfg['switchyard']['enabled']:
        if cfg['manager'] == 'openresearch':
            modes.append('browser')
        return modes
    if cfg['agent_location'] != 'remote' and host in {'codex', 'claude'} and platform.system() in {'Windows', 'Darwin'}:
        modes.append('desktop')
    if host == 'openclaw' or cfg['manager'] == 'openresearch':
        modes.append('browser')
    return modes


def choose_ui(cfg, host, requested=None):
    modes = available_uis(cfg, host)
    if requested:
        if requested not in modes:
            raise RuntimeError(f'{requested} is not supported for this agent/platform. Choose: {", ".join(modes)}.')
        return requested
    import sys
    if not sys.stdin.isatty():
        raise RuntimeError('Select an interface with --ui ' + '|'.join(modes) + ' when launching non-interactively.')
    from .setup import ask
    return ask('Launch interface', 'cli', modes)


def launch(project, cfg, ui=None, host=None):
    if cfg['agent_location'] == 'remote':
        return _launch(project, cfg, ui, host)
    from .usage import usage_session
    with usage_session(project, cfg):
        return _launch(project, cfg, ui, host)


def _launch(project, cfg, ui=None, host=None):
    if cfg['agent_location'] == 'remote':
        validate_remote(cfg)
        import tomllib
        text = run(['ssh', cfg['ssh'], 'cat -- ' + shlex.quote(cfg['remote_project'] + '/.nais/project.toml')])
        server = tomllib.loads(text)
        cfg = {**server, 'agent_location': 'remote', 'ssh': cfg['ssh'], 'remote_project': cfg['remote_project']}
    from .connections import eligible_hosts
    eligible = eligible_hosts(cfg)
    if not eligible:
        raise RuntimeError('No configured agent supports this infrastructure. Run nais configure.')
    if host is None and len(eligible) > 1:
        import sys
        if not sys.stdin.isatty():
            raise RuntimeError('Select an agent with --host when launching non-interactively.')
        from .setup import ask
        host = ask('Agent host', eligible[0], eligible)
    host = host or eligible[0]
    if host not in eligible:
        raise RuntimeError('This agent does not support the configured infrastructure.')
    if host not in cfg['hosts']:
        raise RuntimeError('That agent is not configured for this project.')
    ui = choose_ui(cfg, host, ui)
    remote = cfg['agent_location'] == 'remote'
    if remote:
        validate_remote(cfg)
        if ui == 'cli' or (cfg['manager'] == 'openresearch' and ui == 'browser'):
            arguments = ' start --ui ' + ui + ' --host ' + shlex.quote(host)
            command = 'cd -- ' + shlex.quote(cfg['remote_project']) + ' && if [ -x .nais/bin/nais ]; then exec .nais/bin/nais' + arguments + '; elif [ -f nais.sh ]; then exec sh ./nais.sh' + arguments + '; else exec ./nais' + arguments + '; fi'
            if ui == 'browser':
                return tunnel(['ssh', '-t', '-o', 'ExitOnForwardFailure=yes', '-L', '127.0.0.1:4791:127.0.0.1:4791', cfg['ssh'], command], 'http://127.0.0.1:4791')
            return subprocess.call(['ssh', '-t', cfg['ssh'], command], cwd=project)
    if cfg['manager'] == 'openresearch' and ui == 'browser':
        if remote:
            port = 4791
            print('Start orx up on the server in the installed project. Opening an SSH tunnel; Ctrl+C closes it.')
            command = ['ssh', '-N', '-o', 'ExitOnForwardFailure=yes', '-L', f'127.0.0.1:{port}:127.0.0.1:{port}', cfg['ssh']]
            return tunnel(command, f'http://127.0.0.1:{port}')
        if cfg['relay']['enabled'] or cfg['switchyard']['enabled']:
            from .openresearch import launch_workspace
            return launch_workspace(project, cfg, host)
        return subprocess.call(['orx', 'up'], cwd=project)
    if ui == 'browser':
        if host != 'openclaw':
            raise RuntimeError('Use the vendor-supported desktop SSH connection for this host. Browser remote control is not enabled automatically with custom model gateways.')
        if remote:
            print('Ensure the remote OpenClaw Gateway is running. Complete its browser pairing after connecting.')
            return tunnel(['ssh', '-N', '-o', 'ExitOnForwardFailure=yes', '-L', '127.0.0.1:18789:127.0.0.1:18789', cfg['ssh']], 'http://127.0.0.1:18789')
        return subprocess.call(['openclaw', 'dashboard'], cwd=project)
    if ui == 'desktop':
        if remote:
            print(f"In the desktop application's SSH connections, choose {cfg['ssh']} and {cfg['remote_project']}. The server needs its own installed project and authenticated agent.")
        if host == 'codex':
            if platform.system() not in ['Windows', 'Darwin']:
                raise RuntimeError('Codex native desktop launch is supported on Windows/macOS; choose CLI on this platform.')
            from .codex_models import codex_command
            return subprocess.call(codex_command('app', str(project)), cwd=project)
        if host == 'claude':
            if platform.system() == 'Darwin':
                return subprocess.call(['open', '-a', 'Claude'], cwd=project)
            executable = cfg.get('desktop_executable', '')
            if executable and Path(executable).is_file():
                return subprocess.call([executable], cwd=project)
            import sys
            if sys.stdin.isatty():
                from .setup import ask
                executable = ask('Full path to installed Claude desktop executable')
                if Path(executable).is_file():
                    from .common import save_config
                    cfg['desktop_executable'] = executable
                    save_config(project, cfg)
                    return subprocess.call([executable], cwd=project)
            raise RuntimeError('Claude desktop executable is unavailable. Launch interactively to supply its path.')
        raise RuntimeError('Use the OpenClaw browser Control UI for a portable graphical interface.')
    if cfg['manager'] == 'openresearch':
        from .openresearch import launch_cli
        return launch_cli(project, cfg, host)
    return terminal_launch(project, cfg, host)


def terminal_launch(project, cfg, host):
    from .tp1 import agent_arguments
    if cfg['switchyard']['enabled']:
        return routed_launch(project, cfg, host)
    argv = [host, *(CODEX_DISPLAY_ARGS if host == 'codex' else []), *agent_arguments(project, host)]
    if cfg['relay']['enabled']:
        from .connections import relay_command
        with relay_command(project, cfg, argv) as wrapped:
            return subprocess.call(wrapped, cwd=project)
    if host == 'codex':
        from .codex_models import codex_command
        argv = codex_command(*argv[1:])
    return subprocess.call(argv, cwd=project)


def tunnel(command, url):
    process = subprocess.Popen(command)
    try:
        import time
        time.sleep(0.5)
        if process.poll() is not None:
            raise RuntimeError('SSH tunnel did not start. Check authentication, host access, and local port availability.')
        print(url)
        open_url(url)
        return process.wait()
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def routed_launch(project, cfg, host):
    from .tp1 import agent_arguments
    from .gateway import managed_gateway
    models = cfg['models']
    if models.get('auth') == 'codex_login':
        from .codex_models import list_models
        list_models()
    with managed_gateway(project, cfg) as endpoint:
        env = dict(os.environ)
        if host == 'codex':
            import json
            argv = ['codex', '--model', models['model'], '-c', 'model_provider="nais"',
                *CODEX_DISPLAY_ARGS,
                '-c', 'model_providers.nais.name="NAIS"',
                '-c', 'model_providers.nais.base_url=' + json.dumps(endpoint),
                '-c', 'model_providers.nais.wire_api="responses"']
            if models.get('auth') == 'codex_login':
                env.pop('OPENAI_API_KEY', None)
                env.pop('CODEX_API_KEY', None)
                argv += ['-c', 'model_providers.nais.requires_openai_auth=true']
            elif models.get('credential_env'):
                argv += ['-c', 'model_providers.nais.env_key=' + json.dumps(models['credential_env'])]
        elif host == 'claude':
            env['ANTHROPIC_BASE_URL'] = endpoint.removesuffix('/v1')
            if models['credential_env'] in env:
                env['ANTHROPIC_API_KEY'] = env[models['credential_env']]
            argv = ['claude', '--model', models['model']]
        else:
            raise RuntimeError('Set the OpenClaw Gateway provider through its native configure wizard before browser launch.')
        argv += agent_arguments(project, host)
        if host == 'codex':
            from .codex_models import codex_command
            argv = codex_command(*argv[1:])
        if cfg['relay']['enabled']:
            from .connections import relay_command
            relay_argv = [host, '--model', models['model'], *agent_arguments(project, host)]
            if host == 'codex':
                relay_argv += CODEX_DISPLAY_ARGS
            env.pop('ANTHROPIC_BASE_URL', None)
            with relay_command(project, cfg, relay_argv, endpoint) as wrapped:
                return subprocess.call(wrapped, cwd=project, env=env)
        return subprocess.call(argv, cwd=project, env=env)
