import json
from pathlib import Path
import shutil
import sys
from .common import config, save_config, atomic, load, lock
from .platforms import inspect, install_tool, remove_legacy_schedule
from . import skills
from .runtime import frozen, resources, binary_path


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
    labels = LABELS if labels is None else labels
    if choices:
        from .prompts import select
        selected = select(label, default, choices, labels, multiple)
        if selected is not None:
            return selected
        options = '/'.join(labels.get(choice, choice) for choice in choices)
        prompt = f'{label} ({options})'
        if multiple:
            prompt += ', comma-separated'
    else:
        prompt = label
    while True:
        value = input(prompt + (f' [{default}]' if default else '') + ': ').strip() or default
        if choices is None:
            return value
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
            return ','.join(dict.fromkeys(selected)) if multiple else selected[0]
        print('Enter an option name or its position number.')


def yes(label, default=False):
    return ask(label, 'y' if default else 'n', ['y', 'n']) == 'y'


def discover_models(endpoint, protocol, credential_env):
    from .providers import list_models
    while True:
        try:
            models = list_models(endpoint, protocol, credential_env)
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


def discover_codex_models(ssh=''):
    from .codex_models import list_models
    while True:
        try:
            return list_models(ssh)
        except RuntimeError as error:
            print(error)
            actions = ['codex_signin', 'retry_models', 'manual_models', 'cancel_models']
            if not ssh and not shutil.which('codex'):
                actions.insert(0, 'install_codex')
            action = ask('Model discovery', 'retry_models',
                         actions)
            if action == 'install_codex':
                install_tool('codex')
            if action == 'codex_signin':
                import subprocess
                from .codex_models import codex_command
                command = ['ssh', '-t', ssh, 'codex login --device-auth'] if ssh else codex_command('login')
                subprocess.call(command)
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
    if installed.get('revision') and revision != installed['revision']:
        skills.ensure_commit(project / '.nais/upstream', installed['revision'])
        updated = set(skills.changed_files(project / '.nais/upstream', installed['revision'], revision)) & desired & previous
    print(f'NVIDIA skills: {len(desired)} selected | {len(desired - previous)} install | '
          f'{len(updated)} update | {len(previous - desired)} remove')
    return {'install': sorted(desired - previous), 'update': sorted(updated), 'remove': sorted(previous - desired)}


def wizard(project):
    environment = inspect()
    print('Welcome to NAIS setup.')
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
    from .configuration import SECTIONS
    sections = SECTIONS if environment.get('desktop') else [item for item in SECTIONS if item != 'shortcuts']
    section = ask('Configuration section', 'all', sections) if old else 'all'
    def prompt(label, default='', choices=None, multiple=False, labels=None):
        groups = {'agents': ['Agent hosts', 'Research workspace', 'Compute cluster', 'Job submission tool', 'Cluster connection information (SSH alias/user@host or site access instructions)', 'Submission tool and site instructions', 'Agent location', 'Existing SSH config alias or user@host', 'Absolute project directory on server'],
                  'skills': ['NVIDIA skills', 'Skill names, comma separated', 'Check skill updates on launch (cached for 24 hours)?'],
                  'shortcuts': ['Add a NAIS desktop shortcut?']}
        group = next((name for name, names in groups.items() if label in names),
                     'observability' if label.startswith(('Relay observability', 'OpenTelemetry', 'Collector', 'Capture full')) else 'models')
        if section not in ['all', group]:
            return default
        return ask(label, default, choices, multiple, labels)
    def confirm(label, default=False):
        return prompt(label, 'y' if default else 'n', ['y', 'n']) == 'y'
    location = 'local'
    compute = dict(old.get('compute', {}))
    compute['target'] = prompt('Compute cluster', compute.get('target', 'local'), ['local', 'Taipei-1', 'other cluster'])
    if compute['target'] == 'other cluster':
        compute['connection'] = prompt('Cluster connection information (SSH alias/user@host or site access instructions)', compute.get('connection', ''))
        if not compute['connection'].strip():
            raise RuntimeError('Cluster connection information is required.')
    else:
        compute.pop('connection', None)
    if compute['target'] != 'Taipei-1':
        compute['submission'] = prompt('Job submission tool', compute.get('submission', 'python/bash'), ['python/bash', 'slurm', 'other'])
        if compute['submission'] == 'other':
            compute['instructions'] = prompt('Submission tool and site instructions', compute.get('instructions', ''))
            if not compute['instructions'].strip():
                raise RuntimeError('Submission instructions are required.')
        else:
            compute.pop('instructions', None)
    else:
        compute['submission'] = 'tp1-native'
        compute.pop('instructions', None)
    hosts = prompt('Agent hosts', ','.join(old.get('hosts', ['codex'])),
                ['codex', 'claude', 'openclaw'], multiple=True).split(',')
    hosts = list(dict.fromkeys(x.strip() for x in hosts))
    if not hosts or set(hosts) - {'codex', 'claude', 'openclaw'}:
        raise RuntimeError('Unknown agent host.')
    cfg = {'schema_version': 1, 'hosts': hosts,
           'manager': prompt('Research workspace', old.get('manager', 'standalone'), ['standalone', 'openresearch']),
           'agent_location': location,
           'compute': compute}
    if old.get('desktop_executable'):
        cfg['desktop_executable'] = old['desktop_executable']
    if cfg['agent_location'] == 'remote':
        cfg['ssh'] = prompt('Existing SSH config alias or user@host', old.get('ssh', ''))
        cfg['remote_project'] = prompt('Absolute project directory on server', old.get('remote_project', ''))
        from .launch import validate_remote
        validate_remote(cfg)
    previous_skills = old.get('skills', ['*'])
    skills_revision = None
    entries = None
    if section in ['all', 'skills']:
        from .skill_picker import catalog_entries
        print('Checking the current NVIDIA/skills catalog on GitHub...')
        skills_revision = skills.latest_catalog(project)
        entries = catalog_entries(project, skills_revision)
        print(f'{len(entries)} skills available at {skills_revision}.')
    skill_mode = prompt('NVIDIA skills', '*' if previous_skills == ['*'] else 'custom', ['*', 'custom'])
    if section not in ['all', 'skills']:
        cfg['skills'] = previous_skills
    elif skill_mode == '*':
        cfg['skills'] = ['*']
    else:
        from .skill_picker import pick
        cfg['skills'] = pick(entries, previous_skills)
    if not cfg['skills']:
        raise RuntimeError('Choose skills or * for the full catalog.')
    cfg['daily_check'] = confirm('Check skill updates on launch (cached for 24 hours)?', old.get('daily_check', True))
    cfg['relay'] = {'enabled': confirm('Enable NeMo Relay?', old.get('relay', {}).get('enabled', False))}
    cfg['switchyard'] = {'enabled': confirm('Enable NeMo Switchyard?', old.get('switchyard', {}).get('enabled', False))}
    if section not in ['all', 'models']:
        cfg['models'] = old.get('models', {})
    elif cfg['switchyard']['enabled']:
        print('NAIS manages Switchyard for the CLI session. Endpoint URLs below identify upstream model services.')
        from .switchyard import PRESETS, RECIPE_NOTES
        cfg['switchyard']['preset'] = prompt('Switchyard configuration', old.get('switchyard', {}).get('preset', 'stage'), PRESETS)
        if cfg['switchyard']['preset'] in RECIPE_NOTES:
            print(RECIPE_NOTES[cfg['switchyard']['preset']])
    if section not in ['all', 'models']:
        cfg['switchyard'] = old.get('switchyard', cfg['switchyard'])
    elif cfg['switchyard'].get('preset') == 'custom_config':
        configure_custom_switchyard(project, cfg, old)
    elif cfg['switchyard']['enabled']:
        from .providers import DEFAULTS
        providers = [host for host in hosts if host in DEFAULTS]
        provider = providers[0] if len(providers) == 1 else None
        if provider is None:
            provider = prompt('Default upstream provider', 'codex', ['codex', 'claude'])
        defaults = DEFAULTS[provider]
        previous = old.get('models', {})
        deployment = 'local'
        web_login = hosts == ['codex']
        auth_choices = ['codex_login', 'api_key', 'none'] if web_login else ['api_key', 'none']
        auth_default = previous.get('auth', 'api_key' if previous or not web_login else 'codex_login')
        auth = prompt('Model authentication', auth_default, auth_choices)
        mode = 'default' if auth == 'codex_login' else prompt('Model gateway base URL',
                   'custom_url' if previous.get('endpoint') and not previous.get('agent_defaults', False) and previous.get('auth') != 'codex_login' else 'default',
                   ['default', 'custom_url'])
        if auth == 'codex_login':
            from .codex_models import CHATGPT_BACKEND
            endpoint = CHATGPT_BACKEND
            protocol = 'openai_responses'
            credential_env = ''
            available = discover_codex_models(cfg.get('ssh', ''))
        elif mode == 'default':
            endpoint = defaults['endpoint']
            protocol = defaults['protocol']
            print(f'Using {LABELS[provider]} default: {endpoint}')
        else:
            endpoint = prompt('Custom gateway base URL', previous.get('endpoint', defaults['endpoint']))
            protocol = prompt('Upstream API protocol', previous.get('protocol', defaults['protocol']),
                           ['openai_chat', 'openai_responses', 'anthropic_messages'])
        if auth != 'codex_login':
            credential_env = ((prompt('Credential environment variable name', previous.get('credential_env') or defaults['credential_env']) if mode == 'custom_url' else defaults['credential_env'])
                              if auth == 'api_key' else '')
            available = discover_models(endpoint, protocol, credential_env)
        local_route = cfg['switchyard']['enabled'] and (deployment == 'local' or cfg['relay']['enabled'] or auth == 'codex_login')
        model = (prompt('Switchyard public route ID', previous.get('model', 'nais/research')) if local_route else
                 prompt('Model or public route ID', previous.get('model', ''), available, labels={}))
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
                cfg['models'][f'{role}_model'] = prompt(label, previous.get(f'{role}_model', ''), available, labels={})
                if protocol in ['openai_chat', 'openai_responses', 'anthropic_messages']:
                    effort_key = f'{role}_reasoning_effort'
                    effort_label = label.replace(' model ID', '').replace(' model', '') + ' reasoning effort'
                    previous_effort = previous.get(effort_key, 'default')
                    cfg['models'][effort_key] = prompt(effort_label, previous_effort, REASONING_EFFORTS, labels={})
    if cfg['relay']['enabled'] and not cfg['switchyard']['enabled']:
        override = prompt('Relay upstream', 'native', ['native', 'custom_url'])
        if override == 'custom_url':
            cfg['relay']['upstream'] = prompt('Custom upstream base URL', old.get('relay', {}).get('upstream', ''))
    previous_obs = old.get('observability', {})
    cfg['observability'] = {'mode': 'disabled', 'full_payloads': False}
    if cfg['relay']['enabled']:
        cfg['observability']['mode'] = prompt('Relay observability', previous_obs.get('mode', 'disabled'), ['disabled', 'local', 'otel', 'both'])
        if cfg['observability']['mode'] in ['otel', 'both']:
            cfg['observability']['endpoint'] = prompt('OpenTelemetry collector endpoint', previous_obs.get('endpoint', ''))
            cfg['observability']['credential_env'] = prompt('Collector credential variable (optional)', previous_obs.get('credential_env', ''))
        if cfg['observability']['mode'] != 'disabled':
            cfg['observability']['full_payloads'] = confirm('Capture full prompt/response payloads?', previous_obs.get('full_payloads', False))
    cfg['desktop_shortcut'] = bool(environment.get('desktop')) and confirm(
        'Add a NAIS desktop shortcut?', old.get('desktop_shortcut', False))
    if section != 'all':
        fields = {'agents': ['hosts', 'manager', 'agent_location', 'compute', 'ssh', 'remote_project'], 'models': ['models', 'relay', 'switchyard'], 'skills': ['skills', 'daily_check'], 'observability': ['observability'], 'shortcuts': ['desktop_shortcut']}
        cfg = {**old, **{key: value for key, value in cfg.items() if key in fields[section]}}
    else:
        cfg = {**old, **cfg}
    if not environment.get('desktop'):
        cfg['desktop_shortcut'] = False
    from .configuration import normalize
    cfg = normalize(cfg)
    validate(cfg)
    skill_changes = configuration_summary(project, cfg, entries, skills_revision)
    if skills_revision:
        print(f'Applying will install the selected NVIDIA skills at revision {skills_revision}.')
    while True:
        action = ask('Apply this configuration?', 'n', ['y', 'details', 'n'],
                     labels={'y': 'Apply', 'details': 'Review details', 'n': 'Cancel'})
        if action != 'details':
            break
        details = {key: value for key, value in cfg.items() if key != 'skills'}
        print(json.dumps(details, indent=2))
        if skill_changes is not None:
            for kind, names in skill_changes.items():
                print(f'{kind.capitalize()} ({len(names)}): ' + (', '.join(names) or 'none'))
    if action != 'y':
        print('Cancelled before applying configuration.')
        return
    if invalid_config and (project / '.nais/project.toml').is_file():
        from datetime import datetime
        backup = project / '.nais/backups' / datetime.now().strftime('%Y%m%d-%H%M%S-%f-project.toml')
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(project / '.nais/project.toml', backup)
    if old.get('models') and not cfg['switchyard']['enabled']:
        print('Retiring saved NAIS model overrides; Relay uses the native agent model and login.')
    if section not in ['all', 'agents', 'models']:
        install(project, cfg, skills_revision=skills_revision)
        return
    missing = [h for h in hosts if not environment['tools'][h]] if section in ['all', 'agents'] else []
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
        if confirm(f'Install {label} now?'):
            install_tool(tool)
    install(project, cfg, skills_revision=skills_revision)
    if cfg['agent_location'] == 'remote' and confirm('Install/configure the toolkit on the SSH server now?'):
        provision_remote(Path(__file__).resolve().parent.parent, cfg)
    if not old and cfg['relay']['enabled'] and cfg['agent_location'] == 'local' and shutil.which('nemo-relay'):
        from .infrastructure import activate_relay
        activate_relay(project, cfg)


def install(project, cfg, offline=False, *, skills_revision=None):
    validate(cfg)
    project = project.resolve()
    if cfg['switchyard']['enabled'] and cfg['switchyard'].get('preset') == 'custom_config':
        from .switchyard import config_path, read_config
        _, routes = read_config(config_path(project, cfg))
        if cfg.get('models', {}).get('model') not in routes:
            raise ValueError('The selected public route is not present in the custom Switchyard file.')
    if (project / '.nais/skills.lock').exists() and (project / '.nais/runtime/nais.py').exists():
        from .configuration import apply
        apply(project, cfg, skills_revision=skills_revision)
        return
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
    with lock(project):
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
        for source in (bundle / 'skills').glob('*/SKILL.md'):
            target = project / '.nais/custom-skills' / source.parent.name
            if not target.exists():
                shutil.copytree(source.parent, target)
        old = load(project / '.nais/skills.lock')
        if offline:
            raise RuntimeError('Initial full-catalog installation requires the upstream checkout. Use an existing installed project offline.')
        repo = project / '.nais/upstream'
        if skills_revision:
            revision = skills.exact_revision(skills_revision)
            skills.checkout(repo, revision)
        elif old:
            skills.checkout(repo, old['revision'])
            revision = old['revision']
        else:
            repo, revision = skills.fetch(project)
        skills.deploy(project, cfg, repo, revision)
        save_config(project, cfg)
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
    if frozen():
        print(f'Installed project toolkit in {project}. Launch {binary_path(project)} start')
    else:
        print(f'Installed project toolkit in {project}. Run ./{shell_launcher} start, or .\\nais.cmd start on Windows.')


def validate(cfg):
    import re
    from urllib.parse import urlparse
    from .connections import eligible_hosts
    required = {'schema_version', 'hosts', 'manager', 'agent_location', 'skills', 'daily_check', 'relay', 'switchyard', 'observability'}
    if not isinstance(cfg, dict) or required - cfg.keys() or cfg['schema_version'] != 1:
        raise RuntimeError('Incomplete or unsupported installer configuration.')
    if not isinstance(cfg['hosts'], list) or not cfg['hosts'] or any(host not in ['codex', 'claude', 'openclaw'] for host in cfg['hosts']):
        raise RuntimeError('Unknown agent host.')
    for key, allowed in {'manager': ['standalone', 'openresearch'], 'agent_location': ['local', 'remote']}.items():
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
    if cfg['agent_location'] == 'remote':
        from .launch import validate_remote
        validate_remote(cfg)
    if not isinstance(cfg['skills'], list) or not cfg['skills'] or (cfg['skills'] != ['*'] and any(not isinstance(x, str) or not re.fullmatch('[a-z0-9][a-z0-9-]*', x) for x in cfg['skills'])):
        raise RuntimeError('Choose * or valid upstream skill names.')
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


def provision_remote(bundle, cfg):
    """Transfer only toolkit sources, then run the normal wizard on the server."""
    import base64
    import io
    import shlex
    import subprocess
    import zipfile
    from .launch import validate_remote
    from .common import run
    if frozen():
        raise RuntimeError('Install the standalone NAIS executable built for the server OS/architecture on the server, then run its configure command there. A local executable cannot bootstrap a different platform.')
    validate_remote(cfg)
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in ['nais.sh', 'bootstrap.py']:
            archive.write(bundle / name, name)
        for directory in ['nais', 'skills', 'reusable', 'assets']:
            for path in (bundle / directory).rglob('*'):
                if path.is_file() and '__pycache__' not in path.parts:
                    archive.write(path, path.relative_to(bundle).as_posix())
    # The payload contains only public toolkit source, never user project data.
    code = 'import base64,io,pathlib,zipfile; p=pathlib.Path(' + repr(cfg['remote_project'] + '/.nais-bootstrap') + '); p.mkdir(parents=True,exist_ok=True); zipfile.ZipFile(io.BytesIO(base64.b64decode(' + repr(base64.b64encode(memory.getvalue()).decode()) + '))).extractall(p)'
    run(['ssh', cfg['ssh'], 'python3 -c ' + shlex.quote(code)])
    command = 'cd -- ' + shlex.quote(cfg['remote_project']) + ' && cd .nais-bootstrap && sh ./nais.sh --project .. configure'
    subprocess.run(['ssh', '-t', cfg['ssh'], command], check=True)
