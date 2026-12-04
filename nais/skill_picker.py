"""Search catalog metadata from Git objects without scanning installed resources."""
import re
import subprocess

from .common import run


def catalog_entries(project, revision=None):
    repo = project / '.nais/upstream'
    if revision is None:
        from .skills import latest_catalog
        revision = latest_catalog(project)
    if not (repo / '.git').exists():
        raise RuntimeError('Local NVIDIA catalog is unavailable. Run nais configure to download it for selection.')
    output = run(['git', '-C', repo, 'ls-tree', '-r', '-z', revision, '--', 'skills'], encoding='utf-8')
    blobs = []
    for entry in filter(None, output.split('\0')):
        metadata, path = entry.split('\t', 1)
        mode, kind, identity = metadata.split()
        if kind == 'blob' and mode in {'100644', '100755'} and path.count('/') == 2 and path.endswith('/SKILL.md'):
            blobs.append((path.split('/')[1], identity))
    if not blobs:
        return []
    result = subprocess.run(['git', '-C', str(repo), 'cat-file', '--batch'],
                            input=('\n'.join(identity for _, identity in blobs) + '\n').encode(),
                            capture_output=True, timeout=30, check=True)
    cursor, entries = 0, []
    for name, _ in blobs:
        end = result.stdout.index(b'\n', cursor)
        header = result.stdout[cursor:end].split()
        if len(header) != 3 or header[1] != b'blob':
            raise RuntimeError('Catalog metadata is incomplete; repair the local catalog cache.')
        size = int(header[2]); cursor = end + 1
        text = result.stdout[cursor:cursor + size].decode('utf-8-sig')
        cursor += size + 1
        description = ''
        if text.startswith('---\n') or text.startswith('---\r\n'):
            front = text.split('---', 2)[1]
            match = re.search(r'^description:[ \t]*(.*?)(?=\n[^\s]|\Z)', front, re.M | re.S)
            if match:
                description = ' '.join(match[1].strip().removeprefix('>-').removeprefix('>').removeprefix('|-').removeprefix('|').strip().strip('\'"').split())
        entries.append({'name': name, 'description': description})
    return sorted(entries, key=lambda entry: entry['name'])


def search(entries, query):
    words = query.casefold().split()
    return [entry for entry in entries if all(word in (entry['name'] + ' ' + entry['description']).casefold() for word in words)]


def catalog_groups(entries, prefix=''):
    groups = {}
    for entry in entries:
        token = entry['name'][len(prefix):].split('-', 1)[0]
        groups.setdefault(prefix + token, []).append(entry)
    result = []
    for label, members in sorted(groups.items()):
        if len(members) == 1:
            label = members[0]['name']
        else:
            parts = [entry['name'].split('-') for entry in members]
            common = []
            for words in zip(*parts):
                if len(set(words)) != 1:
                    break
                common.append(words[0])
            label = '-'.join(common)
        result.append((label, members))
    return result


def browse(entries, selected, backend):
    from .navigation import current
    stack = [(entries, '')]
    while stack:
        members, prefix = stack[-1]
        groups = catalog_groups(members, prefix)
        choices = []
        for index, (label, group) in enumerate(groups):
            count = sum(entry['name'] in selected for entry in group)
            title = (f'> {label} ({count}/{len(group)} selected)' if len(group) > 1 else
                     f"{label} - {group[0]['description'][:70]}")
            choices.append((str(index + 1), title))
        navigation = current.get()
        parent = ('Return to search' if len(stack) == 1 else 'Parent category') if (
            navigation is not None and navigation.reviewing) else 'Back'
        choices += [('select', 'Select skills in this category'), ('back', parent)]
        if navigation is None or navigation.can_back:
            choices.append(('setup', 'Back to setup'))
        if backend:
            choice = backend.select('Catalog / ' + (prefix.rstrip('-') or 'NVIDIA'),
                erase_when_done=True,
                choices=[backend.Choice(title, value=value) for value, title in choices]).unsafe_ask()
            if choice is None:
                raise KeyboardInterrupt
        else:
            for value, title in choices:
                print(f'{value}. {title}')
            choice = input('Expand a category or choose a skill (number), select, back: ').strip()
        if choice == 'setup':
            from .navigation import Back
            raise Back
        if choice == 'back':
            stack.pop()
        elif choice == 'select':
            return members
        elif choice.isdigit() and 1 <= int(choice) <= len(groups):
            label, group = groups[int(choice) - 1]
            if len(group) == 1:
                return group
            stack.append((group, label + '-'))
        else:
            print('Choose a listed category, skill, select, or back.')
    return []


def pick(entries, previous):
    from .prompts import menu_backend
    from .navigation import current
    def read(label):
        navigation = current.get()
        if navigation is not None:
            from .setup import _ask
            return _ask(label, back=navigation.can_back)
        return input(label + ': ')
    names = {entry['name'] for entry in entries}
    if not names:
        raise RuntimeError('The local NVIDIA catalog contains no selectable skills.')
    selected = set(previous) & names
    backend = menu_backend()
    if backend:
        from .skill_tree import pick_tree
        return pick_tree(entries, previous)
    print(f'{len(entries)} NVIDIA skills. Search names/descriptions; blank opens the grouped catalog.')
    print('Commands: /all selects the entire catalog, /clear clears selections, /selected lists selections, /done confirms, /cancel cancels.')
    while True:
        label = f'Search skills ({len(selected)} selected)'
        query = read(label)
        if query is None or query.strip() == '/cancel':
            raise KeyboardInterrupt
        query = query.strip()
        if query == '/all':
            return ['*']
        if query == '/clear':
            selected.clear(); continue
        if query == '/selected':
            print('\n'.join(sorted(selected)) or 'No selections.'); continue
        if query == '/done':
            return ['*'] if selected == names else sorted(selected)
        matches = browse(entries, selected, backend) if query in ['', '/catalog'] else search(entries, query)
        if not matches:
            if query not in ['', '/catalog']:
                print('No matching skills.')
            continue
        match_names = {entry['name'] for entry in matches}
        if backend:
            choices = [backend.Choice(entry['name'] + ' — ' + entry['description'][:110], value=entry['name'],
                                      checked=entry['name'] in selected) for entry in matches]
            chosen = backend.checkbox(f'{len(matches)} matching skills', choices=choices,
                instruction='Arrows move; Space toggles; Enter keeps this selection.').unsafe_ask()
            if chosen is None:
                raise KeyboardInterrupt
        else:
            for index, entry in enumerate(matches, 1):
                print(f"{index}. {entry['name']} — {entry['description']}")
            answer = read('Choose numbers/names, all, none; blank keeps current matches').strip()
            if not answer:
                continue
            if answer == 'all':
                chosen = match_names
            elif answer == 'none':
                chosen = []
            else:
                chosen = []
                for value in answer.split(','):
                    value = value.strip()
                    if value.isdigit() and 1 <= int(value) <= len(matches):
                        value = matches[int(value)-1]['name']
                    chosen.append(value)
                if set(chosen) - match_names:
                    print('Choose only listed names or numbers.'); continue
        selected = (selected - match_names) | set(chosen)
