"""Switchyard presets and user-owned deployment files."""
from pathlib import Path
import tomllib

from .codex_models import CHATGPT_BACKEND

TIER_ROLES = [('capable', 'Capable model ID'), ('efficient', 'Efficient model ID')]
RECIPE_ROLES = {
    'plan_worker': [('capable', 'Planner model'), ('efficient', 'Worker model')],
    'stage': TIER_ROLES,
    'single_model': [('target', 'Target model')],
    'task_classifier': [*TIER_ROLES, ('judge', 'Classifier model')],
    'escalation': [*TIER_ROLES, ('judge', 'Escalation judge model')],
    'composite': [*TIER_ROLES, ('judge', 'Tier classifier model')],
    'advisor': [('executor', 'Executor model'), ('advisor', 'Advisor model')],
}
PRESETS = [*RECIPE_ROLES, 'custom_config']
RECIPE_NOTES = {
    'task_classifier': 'The classifier adds judge calls and requires structured JSON verdicts.',
    'escalation': 'The judge adds calls; consecutive-failure escalation needs a stable session ID.',
    'composite': 'The classifier picks a tier per user turn; stable session IDs retain routing state.',
    'advisor': 'The advisor adds review calls and must follow the approval/revision verdict format. Advisor failures stop the request.',
}
REASONING_EFFORTS = ['default', 'low', 'medium', 'high', 'xhigh']


def config_path(project, cfg):
    if cfg['switchyard']['enabled'] and cfg['switchyard'].get('preset') == 'custom_config':
        path = Path(cfg['switchyard']['config_file']).expanduser()
        return path if path.is_absolute() else project / path
    return project / '.nais/models/switchyard.toml'


def read_config(path):
    if not path.is_file():
        raise ValueError(f'Custom Switchyard config file not found: {path}')
    try:
        with path.open('rb') as file:
            document = tomllib.load(file)
    except tomllib.TOMLDecodeError:
        raise ValueError('Custom Switchyard file is not valid TOML.') from None
    routes = document.get('routes', {})
    if document.get('schema_version') != 1 or not isinstance(document.get('targets'), dict) or not isinstance(routes, dict) or not routes:
        raise ValueError('Use a standalone Switchyard schema-1 deployment with targets and routes.')
    ids = [route.get('id') for route in routes.values() if isinstance(route, dict)]
    if len(ids) != len(routes) or any(not isinstance(value, str) or not value.strip() for value in ids):
        raise ValueError('Each custom route needs a nonempty public id.')
    return document, list(dict.fromkeys(ids))


def uses_codex_login(document):
    clients = document.get('llm_clients', {})
    return isinstance(clients, dict) and bool(clients) and all(
        isinstance(client, dict) and client.get('forward_auth') is True and client.get('format') == 'openai_responses'
        and client.get('base_url', '').rstrip('/') == CHATGPT_BACKEND
        for client in clients.values())


def model_roles(preset):
    if preset not in RECIPE_ROLES:
        raise ValueError(f'Unknown built-in Switchyard recipe: {preset}')
    return RECIPE_ROLES[preset]


def validate_reasoning(cfg):
    models = cfg.get('models', {})
    preset = cfg['switchyard'].get('preset', 'stage')
    for role, label in model_roles(preset):
        model = models.get(f'{role}_model', '')
        if not isinstance(model, str) or not model.strip():
            raise ValueError(f'{label} is required for the {preset} recipe.')
        effort = models.get(f'{role}_reasoning_effort', 'default')
        if effort not in REASONING_EFFORTS:
            raise ValueError(f'Unknown {role} reasoning effort: {effort}')
        if effort != 'default' and models.get('protocol') not in ['openai_chat', 'openai_responses', 'anthropic_messages']:
            raise ValueError('Switchyard reasoning effort overrides require a supported upstream protocol.')


def deployment(cfg):
    validate_reasoning(cfg)
    models = cfg['models']
    login = models.get('auth') == 'codex_login'
    provider = {'format': models['protocol'], 'base_url': CHATGPT_BACKEND if login else models['endpoint']}
    if login:
        provider['forward_auth'] = True
    elif models.get('credential_env'):
        provider['api_key_env'] = models['credential_env']
    preset = cfg['switchyard'].get('preset', 'stage')
    names = {'target': 'model'} if preset == 'single_model' else (
        {'capable': 'planner', 'efficient': 'worker'} if preset == 'plan_worker' else {})
    targets = {}
    for role, _ in model_roles(preset):
        target = {'id': models.get(f'{role}_model', ''), 'llm_client': 'provider'}
        effort = models.get(f'{role}_reasoning_effort', 'default')
        if effort != 'default':
            target['reasoning_effort'] = effort
        targets[names.get(role, role)] = target
    route = {'id': models['model']}
    if preset == 'single_model':
        route.update(type='passthrough', target='model')
    elif preset == 'advisor':
        route.update(type='advisor', executor_target='executor', advisor_target='advisor', fail_open=False)
    elif preset in ['task_classifier', 'escalation']:
        route.update(type='llm_classifier', mode='capability' if preset == 'task_classifier' else 'escalation',
                     classifier_target='judge', strong_target='capable', weak_target='efficient')
        if preset == 'task_classifier':
            route.update(base_threshold=0.5, fail_open=False)
        else:
            route['escalation'] = {'confirmations': 2}
    elif preset == 'composite':
        route.update(type='composite', classifier={'target': 'judge', 'base_threshold': 0.5,
                     'classify_trigger': 'user_turn', 'fail_open': False},
                     stage={'capable_target': 'capable', 'efficient_target': 'efficient'})
    else:
        route.update(type='stage_router',
                     capable_target=names.get('capable', 'capable'), efficient_target=names.get('efficient', 'efficient'))
        if preset == 'plan_worker':
            route.update(picker='capable_first', confidence_threshold=0.0, capable_hold_turns=0,
                         efficient_hold_turns=-1, capable_system_prompt='Inspect the task and plan before modifying files.')
        elif preset == 'stage':
            route.update(picker='efficient_first', confidence_threshold=0.5)
    if login:
        for target in targets.values():
            target['extra_body'] = {'store': False, 'stream': True}
    return {'schema_version': 1, 'llm_clients': {'provider': provider},
            'targets': targets, 'routes': {'research': route}}
