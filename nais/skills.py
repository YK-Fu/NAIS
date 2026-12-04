"""Pinned full-catalog installs, read-only checks, and transactional upgrades."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import os
import re
import shutil
import subprocess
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
    exact_revision(revision)
    run(['git', '-C', repo, '-c', 'core.hooksPath=/dev/null', 'checkout', '--detach', '--force', revision])


def exact_revision(revision):
    if not isinstance(revision, str) or not re.fullmatch('[0-9a-f]{40,64}', revision):
        raise RuntimeError('An exact source commit is required.')
    return revision


def ensure_commit(repo, revision):
    exact_revision(revision)
    if not (repo / '.git').exists():
        network_git(['clone', '--depth=1', '--no-checkout', SOURCE, repo], timeout=60)
    try:
        run(['git', '-C', repo, 'cat-file', '-e', revision + '^{commit}'])
    except RuntimeError:
        network_git(['-C', repo, 'fetch', '--depth=1', 'origin', revision], timeout=60)


def network_git(arguments, *, timeout):
    try:
        return run(['git', *arguments], timeout=timeout, encoding='utf-8', env=dict(os.environ, GIT_TERMINAL_PROMPT='0'))
    except subprocess.TimeoutExpired:
        raise RuntimeError('Git update check timed out; update availability is unknown.') from None


def latest_catalog(project):
    advertised = network_git(['ls-remote', '--exit-code', SOURCE, 'HEAD'], timeout=30)
    heads = [line.split()[0] for line in advertised.splitlines()
             if len(line.split()) == 2 and line.split()[1] == 'HEAD']
    if len(heads) != 1:
        raise RuntimeError('Cannot determine upstream HEAD; catalog freshness is unknown.')
    revision = exact_revision(heads[0])
    ensure_commit(project / '.nais/upstream', revision)
    return revision


def skills_tree(repo, revision):
    entry = run(['git', '-C', repo, 'ls-tree', '-z', revision, '--', 'skills'], encoding='utf-8')
    if not entry:
        return None
    metadata, _ = entry.rstrip('\0').split('\t', 1)
    _, kind, identity = metadata.split()
    if kind != 'tree':
        raise RuntimeError('Upstream skills path must be a Git tree.')
    return identity


def catalog_trees(repo, tree):
    if tree is None:
        return {}
    entries = run(['git', '-C', repo, 'ls-tree', '-z', tree], encoding='utf-8').split('\0')
    paths = run(['git', '-C', repo, 'ls-tree', '-r', '-z', '--name-only', tree], encoding='utf-8').split('\0')
    names = {path.split('/')[0] for path in paths if path.count('/') == 1 and path.endswith('/SKILL.md')}
    result = {}
    for entry in filter(None, entries):
        metadata, name = entry.split('\t', 1)
        _, kind, identity = metadata.split()
        if kind == 'tree' and name in names:
            result[name] = identity
    return result


def changed_files(repo, installed, available):
    output = run(['git', '-C', repo, 'diff', '--name-status', '--no-renames', '--no-ext-diff',
                  '--no-textconv', '-z', installed, available, '--', 'skills'], encoding='utf-8')
    fields = output.rstrip('\0').split('\0') if output else []
    result = {}
    for status, path in zip(fields[::2], fields[1::2]):
        parts = path.split('/')
        if len(parts) >= 3:
            result.setdefault(parts[1], []).append({'status': status, 'path': path})
    return result


def commit_history(repo, installed, available):
    output = run(['git', '-C', repo, 'log', '--no-show-signature', '--left-right', '--max-count=21',
                  '--format=%m%x00%H%x00%s', installed + '...' + available, '--', 'skills'], encoding='utf-8')
    commits = []
    for line in output.splitlines():
        side, revision, subject = line.split('\0', 2)
        commits.append({'side': 'installed' if side == '<' else 'upstream', 'revision': revision, 'subject': subject})
    shallow = run(['git', '-C', repo, 'rev-parse', '--is-shallow-repository']) == 'true'
    return {'commits': commits[:20], 'complete': not shallow and len(commits) <= 20,
            'shallow': shallow, 'truncated': len(commits) > 20}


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
    sources = catalog(repo) if cfg['skills'] else {}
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
    managed = {relative: digest(source) for relative, source in desired.items()}
    changed = [relative for relative in dict.fromkeys([*desired, *old['managed']])
               if relative not in managed or old['managed'].get(relative) != managed[relative]
               or not (project / relative).exists()]
    with tempfile.TemporaryDirectory(dir=project / '.nais') as temporary:
        temp = Path(temporary)
        for index, relative in enumerate(changed):
            if relative in desired:
                shutil.copytree(desired[relative], temp / str(index))
        changes = []
        try:
            for index, relative in enumerate(changed):
                dest = project / relative
                backup = temp / f'backup-{index}'
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    dest.rename(backup)
                changes.append((dest, backup))
                if relative in desired:
                    (temp / str(index)).rename(dest)
            if record_history and 'selection' in old and (
                    old.get('revision') != revision or old['selection'] != cfg['skills']
                    or old['managed'] != managed):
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
    if not cfg['skills']:
        return {'changes': [], 'up_to_date': True, 'selection': [],
                'message': 'No NVIDIA skills selected; update check skipped.'}
    installed = load(project / '.nais/skills.lock')
    if not installed:
        raise RuntimeError('NVIDIA skills have not been installed yet.')
    cache = load(project / '.nais/updates.json', {})
    now = datetime.now(timezone.utc)
    if (not force and cache.get('comparison') == 'git-tree-v1' and cache.get('installed') == installed['revision'] and
            cache.get('selection') == cfg['skills'] and cache.get('checked_at') and
            timedelta(0) <= now - datetime.fromisoformat(cache['checked_at']) < timedelta(days=1)):
        return cache
    baseline = exact_revision(installed['revision'])
    advertised = network_git(['ls-remote', '--exit-code', SOURCE, 'HEAD'], timeout=30)
    heads = [line.split()[0] for line in advertised.splitlines() if len(line.split()) == 2 and line.split()[1] == 'HEAD']
    if len(heads) != 1:
        raise RuntimeError('Cannot determine upstream HEAD; update availability is unknown.')
    revision = exact_revision(heads[0])
    changes = []
    history = {'commits': [], 'complete': True, 'shallow': False, 'truncated': False}
    if revision != baseline or cfg['skills'] != installed.get('selection'):
        repo = project / '.nais/upstream'
        for identity in dict.fromkeys([baseline, revision]):
            ensure_commit(repo, identity)
        old_tree, new_tree = skills_tree(repo, baseline), skills_tree(repo, revision)
        if old_tree != new_tree or cfg['skills'] != installed.get('selection'):
            previous_trees = catalog_trees(repo, old_tree)
            available = catalog_trees(repo, new_tree) if old_tree != new_tree else previous_trees
            names = set(available) if cfg['skills'] == ['*'] else set(cfg['skills'])
            custom = {path.parent.name for path in (project / '.nais/custom-skills').glob('*/SKILL.md')}
            previous = {Path(key).name for key in installed['managed']
                        if key.startswith('.agents/skills/') and Path(key).name not in custom}
            files = changed_files(repo, baseline, revision)
            for name in sorted(names | previous):
                before = previous_trees.get(name) if name in previous else None
                after = available.get(name) if name in names else None
                if before != after:
                    changes.append({'skill': name, 'change': 'removed' if after is None else 'added' if before is None else 'updated',
                                    'installed_tree': before, 'available_tree': after, 'files': files.get(name, [])})
            if changes and revision != baseline:
                history = commit_history(repo, baseline, revision)
    value = {'checked_at': now.isoformat(), 'installed': installed['revision'], 'available': revision,
             'selection': cfg['skills'], 'changes': changes, 'history': history,
             'comparison': 'git-tree-v1', 'up_to_date': not changes}
    save(project / '.nais/updates.json', value)
    return value
