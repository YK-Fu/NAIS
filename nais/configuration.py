"""Apply configuration changes without reinstalling unrelated components."""
from copy import deepcopy
from .common import config, save_config, load

def normalize(cfg):
    result = deepcopy(cfg)
    result.pop('execution', None)
    result.pop('ssh', None)
    result.pop('remote_project', None)
    result.pop('cluster_configured', None)
    result.get('models', {}).pop('deployment', None)
    if not result.get('switchyard', {}).get('enabled'):
        result.pop('models', None)
    return result


def _apply(project, cfg, *, skills_revision=None):
    from . import skills
    from .infrastructure import generate
    from .shortcuts import sync
    try:
        old = config(project)
    except (RuntimeError, ValueError):
        old = {}
    installed = load(project / '.nais/skills.lock')
    from .common import digest
    custom_changed = any(digest(path.parent) != installed['managed'].get('.agents/skills/' + path.parent.name)
                         for path in (project / '.nais/custom-skills').glob('*/SKILL.md'))
    if (custom_changed or (old.get('hosts'), old.get('skills')) != (cfg.get('hosts'), cfg.get('skills')) or
            installed.get('selection') != cfg.get('skills') or
            skills_revision is not None and skills_revision != installed.get('revision')):
        installed = load(project / '.nais/skills.lock')
        revision = installed.get('revision')
        if cfg['skills']:
            if skills_revision or revision:
                revision = skills.exact_revision(skills_revision or revision)
                skills.checkout(project / '.nais/upstream', revision)
            else:
                _, revision = skills.fetch(project)
        skills.deploy(project, cfg, project / '.nais/upstream', revision)
    if any(old.get(key) != cfg.get(key) for key in ['models', 'relay', 'switchyard', 'observability']):
        generate(project, cfg)
    sync(project, cfg.get('desktop_shortcut', False))
    save_config(project, normalize(cfg))


def apply(project, cfg, *, skills_revision=None):
    from .common import lock, save
    with lock(project):
        path = project / '.nais/configuration-state.json'
        save(path, {'status': 'applying'})
        try:
            _apply(project, cfg, skills_revision=skills_revision)
        except BaseException:
            save(path, {'status': 'incomplete', 'next_step': 'Run nais configure to repair the affected section.'})
            raise
        save(path, {'status': 'applied'})
