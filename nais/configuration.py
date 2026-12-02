"""Apply configuration changes without reinstalling unrelated components."""
from copy import deepcopy
from .common import config, save_config, load

SECTIONS = ['agents', 'models', 'skills', 'observability', 'shortcuts', 'all']


def normalize(cfg):
    result = deepcopy(cfg)
    result.pop('execution', None)
    result.pop('cluster_configured', None)
    result.get('models', {}).pop('deployment', None)
    if not result.get('switchyard', {}).get('enabled'):
        result.pop('models', None)
    return result


def _apply(project, cfg):
    from . import skills
    from .infrastructure import generate
    from .shortcuts import create, remove
    try:
        old = config(project)
    except (RuntimeError, ValueError):
        old = {}
    installed = load(project / '.nais/skills.lock')
    from .common import digest
    custom_changed = any(digest(path.parent) != installed['managed'].get('.agents/skills/' + path.parent.name)
                         for path in (project / '.nais/custom-skills').glob('*/SKILL.md'))
    if custom_changed or (old.get('hosts'), old.get('skills')) != (cfg.get('hosts'), cfg.get('skills')):
        installed = load(project / '.nais/skills.lock')
        skills.checkout(project / '.nais/upstream', installed['revision'])
        skills.deploy(project, cfg, project / '.nais/upstream', installed['revision'])
    if any(old.get(key) != cfg.get(key) for key in ['models', 'relay', 'switchyard', 'observability']):
        generate(project, cfg)
    if cfg.get('desktop_shortcut'):
        if not (project / '.nais/shortcut.json').exists():
            create(project)
    elif old.get('desktop_shortcut'):
        remove(project)
    save_config(project, normalize(cfg))


def apply(project, cfg):
    from .common import lock, save
    with lock(project):
        path = project / '.nais/configuration-state.json'
        save(path, {'status': 'applying'})
        try:
            _apply(project, cfg)
        except BaseException:
            save(path, {'status': 'incomplete', 'next_step': 'Run nais configure to repair the affected section.'})
            raise
        save(path, {'status': 'applied'})
