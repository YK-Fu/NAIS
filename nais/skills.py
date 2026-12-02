"""Pinned full-catalog installs, read-only checks, and transactional upgrades."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import shutil
import tempfile
from .common import run, load, save, digest

SOURCE = 'https://github.com/NVIDIA/skills.git'


def fetch(project):
    repo = project / '.nais/upstream'
    if not (repo / '.git').exists():
        run(['git', 'clone', '--depth=1', '--no-checkout', SOURCE, repo], timeout=600)
    run(['git', '-C', repo, 'fetch', '--depth=1', 'origin', 'HEAD'], timeout=600)
    revision = run(['git', '-C', repo, 'rev-parse', 'FETCH_HEAD'])
    checkout(repo, revision)
    return repo, revision


def checkout(repo, revision):
    import re
    if not re.fullmatch('[0-9a-f]{40,64}', revision):
        raise RuntimeError('An exact source commit is required.')
    run(['git', '-C', repo, '-c', 'core.hooksPath=/dev/null', 'checkout', '--detach', '--force', revision])


def catalog(repo):
    return {p.parent.name: p.parent for p in (repo / 'skills').glob('*/SKILL.md')}


def roots(cfg):
    result = ['.agents/skills']
    if 'claude' in cfg['hosts']:
        result.append('.claude/skills')
    if 'openclaw' in cfg['hosts']:
        result.append('skills')
    return result


def deploy(project, cfg, repo, revision, *, record_history=True):
    old = load(project / '.nais/skills.lock', {'managed': {}})
    sources = catalog(repo)
    if cfg['skills'] != ['*']:
        missing = set(cfg['skills']) - sources.keys()
        if missing:
            raise RuntimeError(f'Missing upstream skills: {sorted(missing)}')
        sources = {k: sources[k] for k in cfg['skills']}
    custom = {p.parent.name: p.parent for p in (project / '.nais/custom-skills').glob('*/SKILL.md')}
    if sources.keys() & custom.keys():
        raise RuntimeError('Custom skill names conflict with upstream.')
    desired = {f'{root}/{name}': source for root in roots(cfg) for name, source in (sources | custom).items()}
    for relative in set(desired) | set(old['managed']):
        dest = project / relative
        for parent in [dest, *dest.parents]:
            if parent == project:
                break
            if parent.is_symlink():
                raise RuntimeError(f'Managed path is a symlink: {parent}')
        if dest.exists():
            actual = digest(dest)
            if relative in old['managed']:
                if actual != old['managed'][relative]:
                    raise RuntimeError(f'Locally modified skill: {dest}')
            elif actual != digest(desired[relative]):
                raise RuntimeError(f'Unmanaged skill conflict: {dest}')
    managed = {}
    with tempfile.TemporaryDirectory(dir=project / '.nais') as temporary:
        temp = Path(temporary)
        for index, (relative, source) in enumerate(desired.items()):
            digest(source)
            shutil.copytree(source, temp / str(index))
            managed[relative] = digest(temp / str(index))
        changes = []
        try:
            for index, relative in enumerate(dict.fromkeys([*desired, *old['managed']])):
                dest = project / relative
                backup = temp / f'backup-{index}'
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    dest.rename(backup)
                changes.append((dest, backup))
                if relative in desired:
                    (temp / str(list(desired).index(relative))).rename(dest)
            if record_history and old.get('revision'):
                save(project / '.nais/previous-skills.json', old)
            save(project / '.nais/skills.lock', {'revision': revision, 'source': SOURCE,
                 'selection': cfg['skills'], 'managed': managed})
        except BaseException:
            for dest, backup in reversed(changes):
                if dest.exists():
                    shutil.rmtree(dest)
                if backup.exists():
                    backup.rename(dest)
            raise


def check(project, cfg, force=False):
    installed = load(project / '.nais/skills.lock')
    if not installed:
        raise RuntimeError('NVIDIA skills have not been installed yet.')
    cache = load(project / '.nais/updates.json', {})
    now = datetime.now(timezone.utc)
    if (not force and cache.get('installed') == installed['revision'] and
            cache.get('selection') == cfg['skills'] and cache.get('checked_at') and
            timedelta(0) <= now - datetime.fromisoformat(cache['checked_at']) < timedelta(days=1)):
        return cache
    repo, revision = fetch(project)
    available = catalog(repo)
    names = set(available) if cfg['skills'] == ['*'] else set(cfg['skills'])
    custom = {path.parent.name for path in (project / '.nais/custom-skills').glob('*/SKILL.md')}
    previous = {Path(k).name: v for k, v in installed['managed'].items()
                if k.startswith('.agents/skills/') and Path(k).name not in custom}
    changes = []
    for name in sorted(names | previous.keys()):
        new = digest(available[name]) if name in names and name in available else None
        if new != previous.get(name):
            changes.append({'skill': name, 'change': 'removed' if new is None else 'added' if name not in previous else 'updated'})
    value = {'checked_at': now.isoformat(), 'installed': installed['revision'], 'available': revision,
             'selection': cfg['skills'], 'changes': changes}
    save(project / '.nais/updates.json', value)
    return value
