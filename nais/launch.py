import os
import platform
import subprocess


CODEX_DISPLAY_ARGS = ['-c', 'tui.status_line=["model-name","current-dir","thread-name"]']


def available_uis(cfg, host):
    modes = ['cli']
    if cfg['switchyard']['enabled']:
        return modes
    if cfg['relay']['enabled']:
        if cfg['manager'] == 'openresearch':
            modes.append('browser')
        return modes
    if host in {'codex', 'claude'} and platform.system() in {'Windows', 'Darwin'}:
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
    if len(modes) == 1:
        return modes[0]
    import sys
    if not sys.stdin.isatty():
        raise RuntimeError('Select an interface with --ui ' + '|'.join(modes) + ' when launching non-interactively.')
    from .setup import ask
    return ask('Launch interface', 'cli', modes)


def launch(project, cfg, ui=None, host=None):
    return _launch(project, cfg, ui, host)


def _launch(project, cfg, ui=None, host=None):
    if cfg.get('agent_location', 'local') != 'local':
        raise RuntimeError('Remote agents are no longer supported. Run nais configure on the agent host.')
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
    if ui != 'desktop' and not (ui == 'browser' and host == 'openclaw'):
        from .usage import usage_session
        with usage_session(project, cfg):
            return launch_selected(project, cfg, ui, host)
    return launch_selected(project, cfg, ui, host)


def launch_selected(project, cfg, ui, host):
    if cfg['switchyard']['enabled'] and ui != 'cli':
        raise RuntimeError('Switchyard supports CLI launch only. Disable Switchyard before selecting a GUI.')
    if cfg['manager'] == 'openresearch' and ui == 'browser':
        if cfg['relay']['enabled'] or cfg['switchyard']['enabled']:
            from .openresearch import launch_workspace
            return launch_workspace(project, cfg, host)
        return subprocess.call(['orx', 'up'], cwd=project)
    if ui == 'browser':
        if host != 'openclaw':
            raise RuntimeError('Browser mode requires OpenClaw or an OpenResearch workspace.')
        from .gui import openclaw_dashboard
        return openclaw_dashboard(project)
    if ui == 'desktop':
        if host == 'codex':
            if platform.system() not in ['Windows', 'Darwin']:
                raise RuntimeError('Codex native desktop launch is supported on Windows/macOS; choose CLI on this platform.')
            from .codex_models import codex_command, windows_desktop_command
            command = windows_desktop_command(project) if platform.system() == 'Windows' else codex_command('app', str(project))
            result = subprocess.call(command, cwd=project)
            if result == 0:
                print('Desktop launch request sent. Confirm any folder-trust prompt in the app. Desktop settings and token tracking are managed by the app.')
            return result
        if host == 'claude':
            from .gui import claude_desktop
            return claude_desktop(project)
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
