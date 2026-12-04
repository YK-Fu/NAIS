from pathlib import Path
import shutil
import sys
from .common import config, save_config, atomic, load, lock, save
from .platforms import inspect, install_tool, remove_legacy_schedule
from . import skills
from .runtime import frozen, resources, resource_path, binary_path
from .navigation import Back, Navigation, current, step


RUNTIME_ENTRY = '''from pathlib import Path
import sys

checkout = Path(__file__).resolve().parents[2]
if (checkout / 'bootstrap.py').is_file() and (checkout / 'nais/cli.py').is_file():
    sys.path.insert(0, str(checkout))
from nais.cli import main
main()
'''


LABELS = {
    'codex': 'Codex', 'claude': 'Claude Code', 'openclaw': 'OpenClaw',
    'standalone': 'Standalone', 'openresearch': 'OpenResearch',
    'cli': 'Terminal (CLI)', 'desktop': 'Desktop application', 'browser': 'Web browser',
    'local': 'Local', 'remote': 'Remote server', 'cluster': 'Cluster (setup pending)',
    'existing': 'Existing deployment', 'disabled': 'Disabled',
    'otel': 'OpenTelemetry collector', 'both': 'Local files and OpenTelemetry',
    'openai_chat': 'OpenAI Chat Completions', 'openai_responses': 'OpenAI Responses',
    'anthropic_messages': 'Anthropic Messages', 'y': 'Yes', 'n': 'No',
    '*': 'Entire NVIDIA skill catalog', 'custom': 'Browse/search and select skills',
    'no_skills': 'No NVIDIA skills',
    'default': 'Agent default', 'custom_url': 'Custom URL',
    'retry_models': 'Retry discovery', 'manual_models': 'Enter model IDs manually',
    'cancel_models': 'Cancel setup',
    'codex_login': 'Codex web login (saved ChatGPT session)',
    'api_key': 'API key from environment variable', 'none': 'No authentication',
    'codex_signin': 'Sign in with Codex', 'install_codex': 'Install Codex CLI',
    'plan_worker': 'Plan/worker — stage_router (planner, then worker)',
    'stage': 'Adaptive stage — stage_router (efficient first)',
    'single_model': 'Single model — passthrough',
    'task_classifier': 'Task classifier — llm_classifier (capable, efficient, classifier)',
    'escalation': 'Escalation — llm_classifier (capable, efficient, judge)',
    'composite': 'Composite — classifier + stage (capable, efficient, classifier)',
    'advisor': 'Advisor gate — advisor (executor, advisor)',
    'custom_config': 'Custom TOML config file — enter path',
}


def ask(label, default='', choices=None, multiple=False, labels=None):
    navigation = current.get()
    key = ('prompt', label, tuple(choices) if choices else None, multiple)
    if navigation is not None:
        navigation.fields[key] = (label, LABELS if labels is None else labels)
    def answer(previous):
        if choices:
            values = previous.split(',') if multiple else [previous]
            if any(value not in choices for value in values):
                previous = default
                if not multiple and previous not in choices:
                    previous = choices[0]
        return _ask(label, previous, choices, multiple, labels,
                    back=navigation is not None and navigation.can_back)
    return step(key, answer, default, prompt=True)


def _ask(label, default='', choices=None, multiple=False, labels=None, *, back=False, show_history=True):
    from .prompts import select, text
    transient = current.get() is not None or back
    navigation = current.get()
    history = [line for _, line in navigation.settings()] if navigation is not None and show_history else []
    if navigation is not None and label == 'Apply this configuration?':
        history = [*history, '', *navigation.summary]
    labels = LABELS if labels is None else labels
    if back and choices:
        choices = [*choices, '__back__']
        labels = {**labels, '__back__': 'Back'}
    if not choices:
        if back:
            _ask(label, 'enter', ['enter', '__back__'],
                 labels={'enter': 'Enter value', '__back__': 'Back'})
        return text(label, default, transient=transient, history=history)
    if choices:
        selected = select(label, default, choices, labels, multiple, transient=transient, history=history)
        if selected is not None:
            if '__back__' in selected.split(','):
                raise Back
            return selected
        options = '/'.join(labels.get(choice, choice) for choice in choices)
        prompt = f'{label} ({options})'
        if multiple:
            prompt += ', comma-separated'
    while True:
        value = input(prompt + (f' [{default}]' if default else '') + ': ').strip() or default
        values = value.split(',') if multiple else [value]
        selected = []
        for item in values:
            item = item.strip()
            if item.isdigit() and 1 <= int(item) <= len(choices):
                item = choices[int(item) - 1]
            else:
                aliases = {alias.casefold(): choice for choice in choices
                           for alias in [choice, labels.get(choice, choice)]}
                aliases.update({alias: choice for alias, choice in
                                [('yes', 'y'), ('no', 'n')] if choice in choices})
                item = aliases.get(item.casefold(), item)
            if item not in choices:
                break
            selected.append(item)
        else:
            if '__back__' in selected:
                raise Back
            return ','.join(dict.fromkeys(selected)) if multiple else selected[0]
        print('Enter an option name or its position number.')


def yes(label, default=False):
    return ask(label, 'y' if default else 'n', ['y', 'n']) == 'y'


def discover_models(endpoint, protocol, credential_env):
    from .providers import list_models
    while True:
        try:
            models = step(('models', endpoint, protocol, credential_env),
                          lambda _: list_models(endpoint, protocol, credential_env))
            print(f'Endpoint advertises {len(models)} model(s). Choose a model below.')
            return models
        except (RuntimeError, ValueError) as error:
            print(f'Model discovery unavailable: {error}')
            action = ask('Model discovery', 'retry_models',
                         ['retry_models', 'manual_models', 'cancel_models'])
            if action == 'manual_models':
                return None
            if action == 'cancel_models':
                raise KeyboardInterrupt


def discover_codex_models():
    from .codex_models import list_models
    while True:
        try:
            return step(('codex-models',), lambda _: list_models())
        except RuntimeError as error:
            print(error)
            actions = ['codex_signin', 'retry_models', 'manual_models', 'cancel_models']
            if not shutil.which('codex'):
                actions.insert(0, 'install_codex')
            action = ask('Model discovery', 'retry_models',
                         actions)
            if action == 'install_codex':
                step(('install', 'codex'), lambda _: install_tool('codex'))
            if action == 'codex_signin':
                import subprocess
                from .codex_models import codex_command
                command = codex_command('login')
                step(('codex-login',), lambda _: subprocess.call(command))
            if action == 'manual_models':
                return None
            if action == 'cancel_models':
                raise KeyboardInterrupt


def configure_custom_switchyard(project, cfg, old):
    from .switchyard import config_path, read_config, uses_codex_login
    previous = old.get('models', {})
    cfg['switchyard']['config_file'] = ask('Custom Switchyard config path', old.get('switchyard', {}).get('config_file', ''))
    path = config_path(project, cfg).resolve()
    document, routes = read_config(path)
    route_labels = {route['id']: f"{route['id']} ({route.get('type', 'unknown')})"
                    for route in document['routes'].values()}
    cfg['switchyard']['config_file'] = str(path)
    print('Using custom routing and model definitions unchanged. Select a public route from the file.')
    deployment = 'local'
    native = uses_codex_login(document)
    if native and cfg['hosts'] != ['codex']:
        raise ValueError('This file uses Codex login forwarding; select Codex-only standalone Switchyard.')
    choices = ['codex_login'] if native else ['none']
    auth = choices[0]
    endpoint = ''
    cfg['models'] = {'deployment': deployment, 'endpoint': endpoint, 'agent_defaults': False,
                     'protocol': 'anthropic_messages' if cfg['hosts'][0] == 'claude' else 'openai_responses',
                     'auth': auth, 'model': ask('Custom Switchyard route', previous.get('model', ''), routes, labels=route_labels),
                     'credential_env': ''}


def configuration_summary(project, cfg, entries=None, revision=None):
    print('\nConfiguration summary')
    print('Agents: ' + ', '.join(cfg['hosts']))
    print(f"Workspace: {cfg['manager']} | Compute: {cfg.get('compute', {}).get('target', 'local')}")
    print('Relay: ' + ('on' if cfg['relay']['enabled'] else 'off') +
          ' | Switchyard: ' + ('on' if cfg['switchyard']['enabled'] else 'off'))
    print(f"Observability: {cfg['observability']['mode']} | Desktop shortcut: " +
          ('yes' if cfg.get('desktop_shortcut') else 'no'))
    if entries is None:
        print('NVIDIA skills: unchanged')
        return
    desired = {entry['name'] for entry in entries} if cfg['skills'] == ['*'] else set(cfg['skills'])
    installed = load(project / '.nais/skills.lock', {})
    custom = {p.parent.name for p in (project / '.nais/custom-skills').glob('*/SKILL.md')}
    previous = {Path(p).name for p in installed.get('managed', {}) if p.startswith('.agents/skills/')} - custom
    updated = set()
    if desired and installed.get('revision') and revision != installed['revision']:
        skills.ensure_commit(project / '.nais/upstream', installed['revision'])
        updated = set(skills.changed_files(project / '.nais/upstream', installed['revision'], revision)) & desired & previous
    print(f'NVIDIA skills: {len(desired)} selected | {len(desired - previous)} install | '
          f'{len(updated)} update | {len(previous - desired)} remove')
    return {'install': sorted(desired - previous), 'update': sorted(updated), 'remove': sorted(previous - desired)}


def wizard(project):
    print('Welcome to NAIS setup.')
    print('Select Back to revisit a setting before Apply. Ctrl+C cancels.')
    navigation = Navigation()
    with navigation.active():
        while True:
            navigation.cursor = 0
            try:
                result = collect_configuration(project)
                break
            except Back:
                continue
            except (RuntimeError, ValueError) as error:
                if navigation.snapshot is None:
                    raise
                print(f'Change not applied: {error}')
                navigation.restore_edit()
    if result is None:
        return
    project, cfg, old, invalid_config, environment, skills_revision = result
    if invalid_config and (project / '.nais/project.toml').is_file():
        from datetime import datetime
        backup = project / '.nais/backups' / datetime.now().strftime('%Y%m%d-%H%M%S-%f-project.toml')
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(project / '.nais/project.toml', backup)
    if old.get('models') and not cfg['switchyard']['enabled']:
        print('Retiring saved NAIS model overrides; Relay uses the native agent model and login.')
    missing = [h for h in cfg['hosts'] if not environment['tools'][h]]
    if cfg['manager'] == 'openresearch' and not environment['tools']['orx']:
        missing.append('orx')
    if cfg['relay']['enabled'] and not environment['tools']['nemo-relay']:
        missing.append('nemo-relay')
    if cfg['switchyard']['enabled'] and not environment['tools']['switchyard-server']:
        missing.append('switchyard-server')
    for tool in missing:
        label = 'the OpenResearch CLI (orx)' if tool == 'orx' else tool
        if tool == 'switchyard-server' and environment.get('os') == 'Windows':
            label = 'Switchyard, including missing Rust/C++ build tools'
        if yes(f'Install {label} now?'):
            install_tool(tool)
    install(project, cfg, skills_revision=skills_revision)
    if not old and cfg['relay']['enabled'] and cfg['agent_location'] == 'local' and shutil.which('nemo-relay'):
        from .infrastructure import activate_relay
        activate_relay(project, cfg)


def collect_configuration(project):
    environment = inspect()
    project = Path(ask('Project directory', str(project))).expanduser().resolve()
    invalid_config = False
    try:
        old = config(project) if (project / '.nais/project.toml').exists() else {}
    except (RuntimeError, ValueError) as error:
        print(f'Existing configuration is invalid: {error}. Review replacement settings below.')
        old = {}
        invalid_config = True
    for key in ['models', 'relay', 'switchyard', 'observability']:
        if key in old and not isinstance(old[key], dict):
            old[key] = {}
    installed = old
    navigation = current.get()
    if navigation is not None and navigation.draft_project == project:
        old = navigation.draft
    def confirm(label, default=False):
        return ask(label, 'y' if default else 'n', ['y', 'n']) == 'y'
    location = 'local'
    compute = dict(old.get('compute', {}))
    compute['target'] = ask('Compute cluster', compute.get('target', 'local'), ['local', 'Taipei-1', 'other cluster'])
    if compute['target'] == 'other cluster':
        compute['connection'] = ask('Cluster connection information (SSH alias/user@host or site access instructions)', compute.get('connection', ''))
        if not compute['connection'].strip():
            raise RuntimeError('Cluster connection information is required.')
    else:
        compute.pop('connection', None)
    if compute['target'] != 'Taipei-1':
        compute['submission'] = ask('Job submission tool', compute.get('submission', 'python/bash'), ['python/bash', 'slurm', 'other'])
        if compute['submission'] == 'other':
            compute['instructions'] = ask('Submission tool and site instructions', compute.get('instructions', ''))
            if not compute['instructions'].strip():
                raise RuntimeError('Submission instructions are required.')
        else:
            compute.pop('instructions', None)
    else:
        compute['submission'] = 'tp1-native'
        compute.pop('instructions', None)
    hosts = ask('Agent hosts', ','.join(old.get('hosts', ['codex'])),
                ['codex', 'claude', 'openclaw'], multiple=True).split(',')
    hosts = list(dict.fromkeys(x.strip() for x in hosts))
    if not hosts or set(hosts) - {'codex', 'claude', 'openclaw'}:
        raise RuntimeError('Unknown agent host.')
    cfg = {'schema_version': 1, 'hosts': hosts,
           'manager': ask('Research workspace', old.get('manager', 'standalone'), ['standalone', 'openresearch']),
           'agent_location': location,
           'compute': compute}
    if old.get('desktop_executable'):
        cfg['desktop_executable'] = old['desktop_executable']
    previous_skills = old.get('skills', ['*'])
    skills_revision = None
    entries = None
    skill_default = '*' if previous_skills == ['*'] else ('custom' if previous_skills else 'no_skills')
    skill_mode = ask('NVIDIA skills', skill_default, ['*', 'custom', 'no_skills'])
    if skill_mode != 'no_skills':
        from .skill_picker import catalog_entries
        print('Checking the current NVIDIA/skills catalog on GitHub...')
        skills_revision = step(('catalog-revision', str(project)), lambda _: skills.latest_catalog(project))
        entries = step(('catalog', str(project), skills_revision), lambda _: catalog_entries(project, skills_revision))
        print(f'{len(entries)} skills available at {skills_revision}.')
    if skill_mode == 'no_skills':
        cfg['skills'] = []
        entries = []
    elif skill_mode == '*':
        cfg['skills'] = ['*']
    else:
        from .skill_picker import pick
        cfg['skills'] = step(('skill-selection', str(project), skills_revision),
                             lambda previous: pick(entries, previous), previous_skills, prompt=True)
    cfg['daily_check'] = bool(cfg['skills']) and confirm(
        'Check skill updates on launch (cached for 24 hours)?', old.get('daily_check', True))
    cfg['relay'] = {'enabled': confirm('Enable NeMo Relay?', old.get('relay', {}).get('enabled', False))}
    cfg['switchyard'] = {'enabled': confirm('Enable NeMo Switchyard?', old.get('switchyard', {}).get('enabled', False))}
    if cfg['switchyard']['enabled']:
        print('NAIS manages Switchyard for the CLI session. Endpoint URLs below identify upstream model services.')
        from .switchyard import PRESETS, RECIPE_NOTES
        cfg['switchyard']['preset'] = ask('Switchyard configuration', old.get('switchyard', {}).get('preset', 'stage'), PRESETS)
        if cfg['switchyard']['preset'] in RECIPE_NOTES:
            print(RECIPE_NOTES[cfg['switchyard']['preset']])
    if cfg['switchyard'].get('preset') == 'custom_config':
        configure_custom_switchyard(project, cfg, old)
    elif cfg['switchyard']['enabled']:
        from .providers import DEFAULTS
        providers = [host for host in hosts if host in DEFAULTS]
        provider = providers[0] if len(providers) == 1 else None
        if provider is None:
            provider = ask('Default upstream provider', 'codex', ['codex', 'claude'])
        defaults = DEFAULTS[provider]
        previous = old.get('models', {})
        deployment = 'local'
        web_login = hosts == ['codex']
        auth_choices = ['codex_login', 'api_key', 'none'] if web_login else ['api_key', 'none']
        auth_default = previous.get('auth', 'api_key' if previous or not web_login else 'codex_login')
        auth = ask('Model authentication', auth_default, auth_choices)
        mode = 'default' if auth == 'codex_login' else ask('Model gateway base URL',
                   'custom_url' if previous.get('endpoint') and not previous.get('agent_defaults', False) and previous.get('auth') != 'codex_login' else 'default',
                   ['default', 'custom_url'])
        if auth == 'codex_login':
            from .codex_models import CHATGPT_BACKEND
            endpoint = CHATGPT_BACKEND
            protocol = 'openai_responses'
            credential_env = ''
            available = discover_codex_models()
        elif mode == 'default':
            endpoint = defaults['endpoint']
            protocol = defaults['protocol']
            print(f'Using {LABELS[provider]} default: {endpoint}')
        else:
            endpoint = ask('Custom gateway base URL', previous.get('endpoint', defaults['endpoint']))
            protocol = ask('Upstream API protocol', previous.get('protocol', defaults['protocol']),
                           ['openai_chat', 'openai_responses', 'anthropic_messages'])
        if auth != 'codex_login':
            credential_env = ((ask('Credential environment variable name', previous.get('credential_env') or defaults['credential_env']) if mode == 'custom_url' else defaults['credential_env'])
                              if auth == 'api_key' else '')
            available = discover_models(endpoint, protocol, credential_env)
        local_route = cfg['switchyard']['enabled'] and (deployment == 'local' or cfg['relay']['enabled'] or auth == 'codex_login')
        model = (ask('Switchyard public route ID', previous.get('model', 'nais/research')) if local_route else
                 ask('Model or public route ID', previous.get('model', ''), available, labels={}))
        cfg['models'] = {'deployment': deployment,
                         'endpoint': endpoint,
                         'agent_defaults': mode == 'default' and auth != 'codex_login',
                         'auth': auth,
                         'protocol': protocol,
                         'model': model,
                         'credential_env': credential_env}
        if cfg['switchyard']['enabled']:
            preset = cfg['switchyard']['preset']
            from .switchyard import REASONING_EFFORTS, model_roles
            for role, label in model_roles(preset):
                cfg['models'][f'{role}_model'] = ask(label, previous.get(f'{role}_model', ''), available, labels={})
                if protocol in ['openai_chat', 'openai_responses', 'anthropic_messages']:
                    effort_key = f'{role}_reasoning_effort'
                    effort_label = label.replace(' model ID', '').replace(' model', '') + ' reasoning effort'
                    previous_effort = previous.get(effort_key, 'default')
                    cfg['models'][effort_key] = ask(effort_label, previous_effort, REASONING_EFFORTS, labels={})
    if cfg['relay']['enabled'] and not cfg['switchyard']['enabled']:
        override = ask('Relay upstream', 'custom_url' if old.get('relay', {}).get('upstream') else 'native', ['native', 'custom_url'])
        if override == 'custom_url':
            cfg['relay']['upstream'] = ask('Custom upstream base URL', old.get('relay', {}).get('upstream', ''))
    previous_obs = old.get('observability', {})
    cfg['observability'] = {'mode': 'disabled', 'full_payloads': False}
    if cfg['relay']['enabled']:
        cfg['observability']['mode'] = ask('Relay observability', previous_obs.get('mode', 'disabled'), ['disabled', 'local', 'otel', 'both'])
        if cfg['observability']['mode'] in ['otel', 'both']:
            cfg['observability']['endpoint'] = ask('OpenTelemetry collector endpoint', previous_obs.get('endpoint', ''))
            cfg['observability']['credential_env'] = ask('Collector credential variable (optional)', previous_obs.get('credential_env', ''))
        if cfg['observability']['mode'] != 'disabled':
            cfg['observability']['full_payloads'] = confirm('Capture full prompt/response payloads?', previous_obs.get('full_payloads', False))
    cfg['desktop_shortcut'] = bool(environment.get('desktop')) and confirm(
        'Add a NAIS desktop shortcut?', old.get('desktop_shortcut', False))
    cfg = {**old, **cfg}
    if not environment.get('desktop'):
        cfg['desktop_shortcut'] = False
    from .configuration import normalize
    cfg = normalize(cfg)
    validate(cfg)
    if navigation is not None:
        navigation.accept_edit()
        navigation.draft = cfg
        navigation.draft_project = project
    from .prompts import menu_backend
    if navigation is not None and menu_backend() is not None:
        import io
        from contextlib import redirect_stdout
        with redirect_stdout(io.StringIO()) as output:
            configuration_summary(project, cfg, entries, skills_revision)
        navigation.summary = output.getvalue().strip().splitlines()
    else:
        configuration_summary(project, cfg, entries, skills_revision)
    if skills_revision and cfg['skills']:
        print(f'Applying will install the selected NVIDIA skills at revision {skills_revision}.')
    if navigation is not None and navigation.reviewing:
        review_configuration(navigation)
    while True:
        action = ask('Apply this configuration?', 'n', ['y', 'details', 'n'],
                     labels={'y': 'Apply', 'details': 'Review details', 'n': 'Cancel'})
        if action != 'details':
            break
        review_configuration(navigation)
    if action != 'y':
        print('Cancelled before applying configuration.')
        return
    return project, cfg, installed, invalid_config, environment, skills_revision


def review_configuration(navigation):
    navigation.history = [item for item in navigation.history[:navigation.cursor]
                          if not (item[0][0] == 'prompt' and item[0][1] == 'Apply this configuration?')]
    navigation.cursor = len(navigation.history)
    fields = {f'field-{index}': key for index, (key, _) in enumerate(navigation.settings())}
    labels = {f'field-{index}': line for index, (_, line) in enumerate(navigation.settings())}
    choice = _ask('Review details — select a setting to change', 'done', [*fields, 'done'],
                  labels={**labels, 'done': 'Done'}, show_history=False)
    if choice == 'done':
        navigation.reviewing = False
        return
    navigation.edit(fields[choice])


def install(project, cfg, offline=False, *, skills_revision=None):
    validate(cfg)
    project = project.resolve()
    if cfg['switchyard']['enabled'] and cfg['switchyard'].get('preset') == 'custom_config':
        from .switchyard import config_path, read_config
        _, routes = read_config(config_path(project, cfg))
        if cfg.get('models', {}).get('model') not in routes:
            raise ValueError('The selected public route is not present in the custom Switchyard file.')
    from .configuration import normalize
    with lock(project):
        state = project / '.nais/configuration-state.json'
        save(state, {'status': 'applying'})
        try:
            shell_launcher = _install(project, cfg, offline, skills_revision=skills_revision)
            save_config(project, normalize(cfg))
        except BaseException:
            save(state, {'status': 'incomplete', 'next_step': 'Run nais configure to repair installation.'})
            raise
        save(state, {'status': 'applied'})
    if frozen():
        print(f'Installed project toolkit in {project}. Launch {binary_path(project)} start')
    else:
        print(f'Installed project toolkit in {project}. Run ./{shell_launcher} start, or .\nais.cmd start on Windows.')


def _install(project, cfg, offline=False, *, skills_revision=None):
    bundle = resources()
    # Installing into the checkout must not replace the Python package directory.
    shell_launcher = 'nais.sh' if (project / 'nais').is_dir() else 'nais'
    launchers = [] if frozen() else [shell_launcher, 'nais.cmd']
    if (project / 'bootstrap.py').is_file() and (project / 'nais/cli.py').is_file():
        launchers = [name for name in launchers if not (project / name).is_file()]
    for name in launchers:
        existing = project / name
        if existing.is_dir() or (existing.exists() and
                                 '.nais' not in existing.read_text(encoding='utf-8')):
            raise RuntimeError(f'Refusing to overwrite unrelated launcher: {existing}')
    runtime = project / '.nais/runtime'
    runtime.mkdir(parents=True, exist_ok=True)
    for source in (bundle / 'nais').iterdir():
        if not source.is_file() or source.suffix not in {'.py', '.md'}:
            continue
        target = runtime / 'nais' / source.name
        target.parent.mkdir(exist_ok=True)
        if source.resolve() != target.resolve():
            shutil.copy2(source, target)
    if (bundle / 'nais/config').resolve() != (runtime / 'nais/config').resolve():
        shutil.copytree(bundle / 'nais/config', runtime / 'nais/config', dirs_exist_ok=True)
    atomic(runtime / 'nais.py', RUNTIME_ENTRY)
    for name in ['skills', 'assets']:
        source = resource_path(name)
        target = runtime / 'nais/_resources' / name
        if source.resolve() != target.resolve():
            shutil.copytree(source, target, dirs_exist_ok=True)
    sync_workflow_skills(project)
    old = load(project / '.nais/skills.lock', {})
    if offline and cfg['skills']:
        raise RuntimeError('Initial catalog installation requires the upstream checkout. Choose no NVIDIA skills to install offline.')
    repo = project / '.nais/upstream'
    if not cfg['skills']:
        revision = old.get('revision')
    elif skills_revision:
        revision = skills.exact_revision(skills_revision)
        skills.checkout(repo, revision)
    elif old.get('revision'):
        skills.checkout(repo, old['revision'])
        revision = old['revision']
    else:
        repo, revision = skills.fetch(project)
    skills.deploy(project, cfg, repo, revision)
    from .infrastructure import generate
    generate(project, cfg)
    if frozen():
        from .common import load as load_state, save
        executable = binary_path(project)
        previous = load_state(project / '.nais/executable.json')
        if executable.resolve() != Path(sys.executable).resolve():
            import hashlib
            if executable.exists() and (not previous or hashlib.sha256(executable.read_bytes()).hexdigest() != previous['sha256']):
                raise RuntimeError(f'Refusing to replace an unmanaged or modified executable: {executable}')
            executable.parent.mkdir(parents=True, exist_ok=True)
            staged = executable.with_suffix('.new')
            shutil.copy2(sys.executable, staged)
            staged.replace(executable)
        executable.chmod(0o755)
        save(project / '.nais/executable.json', {'sha256': __import__('hashlib').sha256(executable.read_bytes()).hexdigest()})
    else:
        python = sys.executable
        if 'nais.cmd' in launchers:
            atomic(project / 'nais.cmd', f'@echo off\r\n"{python}" "%~dp0.nais\\runtime\\nais.py" --project "%~dp0." %*\r\n')
        if shell_launcher in launchers:
            atomic(project / shell_launcher, '#!/bin/sh\nexec ' + __import__('shlex').quote(python) + ' "$(dirname "$0")/.nais/runtime/nais.py" --project "$(dirname "$0")" "$@"\n')
            (project / shell_launcher).chmod(0o755)
    for name in ['AGENTS.md', *(['CLAUDE.md'] if 'claude' in cfg['hosts'] else [])]:
        path = project / name
        text = path.read_text(encoding='utf-8') if path.exists() else ''
        policy = (runtime / 'nais/agent-policy.md').read_text(encoding='utf-8')
        block = '<!-- NAIS -->\n' + policy.rstrip() + '\n<!-- /NAIS -->'
        import re
        pattern = r'<!-- NAIS -->.*?<!-- /NAIS -->'
        if re.search(pattern, text, flags=re.S):
            text = re.sub(pattern, lambda match: block, text, flags=re.S)
        else:
            text = text.rstrip() + '\n\n' + block + '\n'
        atomic(path, text)
    try:
        remove_legacy_schedule(project)
    except (RuntimeError, OSError) as error:
        print(f'Legacy background updater removal incomplete: {error}')
    from .shortcuts import sync
    try:
        sync(project, cfg.get('desktop_shortcut', False))
    except (RuntimeError, OSError) as error:
        print(f'Desktop shortcut setup incomplete: {error}')
    return shell_launcher


def sync_workflow_skills(project):
    import tempfile
    from .common import digest
    manifest = project / '.nais/bundled-skills.json'
    previous = load(manifest, {})
    updated = dict(previous)
    for skill in resource_path('skills').glob('*/SKILL.md'):
        source = skill.parent
        target = project / '.nais/custom-skills' / source.name
        expected = digest(source)
        actual = digest(target) if target.exists() else None
        if actual == expected:
            updated[source.name] = expected
            continue
        if actual is not None and previous.get(source.name) != actual:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=project / '.nais') as directory:
            stage, backup = Path(directory) / 'skill', Path(directory) / 'previous'
            shutil.copytree(source, stage)
            if target.exists():
                target.rename(backup)
            try:
                stage.rename(target)
            except BaseException:
                if backup.exists():
                    backup.rename(target)
                raise
        updated[source.name] = expected
    save(manifest, updated)


def validate(cfg):
    import re
    from urllib.parse import urlparse
    from .connections import eligible_hosts
    required = {'schema_version', 'hosts', 'manager', 'agent_location', 'skills', 'daily_check', 'relay', 'switchyard', 'observability'}
    if not isinstance(cfg, dict) or required - cfg.keys() or cfg['schema_version'] != 1:
        raise RuntimeError('Incomplete or unsupported installer configuration.')
    if not isinstance(cfg['hosts'], list) or not cfg['hosts'] or any(host not in ['codex', 'claude', 'openclaw'] for host in cfg['hosts']):
        raise RuntimeError('Unknown agent host.')
    for key, allowed in {'manager': ['standalone', 'openresearch'], 'agent_location': ['local']}.items():
        if cfg[key] not in allowed:
            raise RuntimeError(f'Invalid {key}.')
    for key in ['relay', 'switchyard']:
        if not isinstance(cfg[key], dict) or not isinstance(cfg[key].get('enabled'), bool):
            raise RuntimeError(f'Invalid {key} configuration.')
    if (not isinstance(cfg['observability'], dict) or
            cfg['observability'].get('mode') not in ['disabled', 'local', 'otel', 'both'] or
            not isinstance(cfg['observability'].get('full_payloads'), bool)):
        raise RuntimeError('Invalid observability configuration.')
    if not isinstance(cfg.get('models', {}), dict):
        raise RuntimeError('Invalid model configuration.')
    if not isinstance(cfg['skills'], list) or (cfg['skills'] != ['*'] and any(not isinstance(x, str) or not re.fullmatch('[a-z0-9][a-z0-9-]*', x) for x in cfg['skills'])):
        raise RuntimeError('Choose no skills, * or valid upstream skill names.')
    for key in ['models', 'observability']:
        settings = cfg.get(key, {})
        if any(name in settings and not isinstance(settings[name], str) for name in ['endpoint', 'credential_env']):
            raise RuntimeError(f'Invalid {key} endpoint or credential variable.')
        if settings.get('endpoint'):
            parsed = urlparse(settings['endpoint'])
            if parsed.scheme not in ['https', 'http'] or not parsed.hostname or parsed.username or parsed.password:
                raise RuntimeError('Endpoints must be HTTP(S) URLs without embedded credentials.')
        if settings.get('credential_env') and not re.fullmatch('[A-Za-z_][A-Za-z0-9_]*', settings['credential_env']):
            raise RuntimeError('Expected a credential environment variable name, not a credential value.')
    models = cfg.get('models', {})
    if cfg['switchyard']['enabled']:
        if not {'protocol', 'model', 'credential_env'} <= models.keys() or not models['model']:
            raise RuntimeError('Incomplete model configuration.')
        if models['protocol'] not in ['openai_chat', 'openai_responses', 'anthropic_messages']:
            raise RuntimeError('Unknown upstream API protocol.')
    if cfg['switchyard']['enabled']:
        from .switchyard import PRESETS, validate_reasoning
        if cfg['switchyard'].get('preset', 'stage') not in PRESETS:
            raise RuntimeError('Unknown Switchyard configuration preset.')
        if cfg['switchyard'].get('preset') == 'custom_config' and not cfg['switchyard'].get('config_file'):
            raise RuntimeError('Select a custom Switchyard config file.')
        if cfg['switchyard'].get('preset') != 'custom_config':
            if not models.get('endpoint'):
                raise RuntimeError('Incomplete Switchyard model configuration.')
            validate_reasoning(cfg)
    if not eligible_hosts(cfg):
        raise RuntimeError('No selected agent supports the configured infrastructure.')
    if models.get('auth', 'api_key') not in {'api_key', 'none', 'codex_login'}:
        raise RuntimeError('Unknown model authentication method.')
    if models.get('auth') == 'codex_login':
        if cfg['hosts'] != ['codex'] or not cfg['switchyard']['enabled'] :
            raise RuntimeError('Codex web login requires a Codex-only Switchyard configuration.')
        if models.get('protocol') != 'openai_responses':
            raise RuntimeError('Codex web login requires the Responses protocol.')
