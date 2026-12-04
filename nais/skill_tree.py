"""Persistent terminal tree for selecting catalog skills."""
from .skill_picker import catalog_groups, search

LABELS = {'nemo': 'NeMo', 'bionemo': 'BioNeMo', 'cuda': 'CUDA', 'cudaq': 'CUDA-Q',
          'cudnn': 'cuDNN', 'nccl': 'NCCL', 'nvshmem': 'NVSHMEM', 'nim': 'NIM',
          'doca': 'DOCA', 'deepstream': 'DeepStream', 'trtllm': 'TensorRT-LLM',
          'cudf': 'cuDF', 'cugraph': 'cuGraph', 'cuml': 'cuML', 'cccl': 'CCCL'}


def friendly(name, prefix=''):
    return ' '.join(LABELS.get(word, word.capitalize()) for word in name.removeprefix(prefix).split('-'))


class Tree:
    def __init__(self, entries, previous):
        self.entries = entries
        self.names = {entry['name'] for entry in entries}
        self.selected = set(previous) & self.names
        self.expanded = set()
        self.query = ''
        self.review = False
        self.cursor = 0

    def rows(self):
        matches = search(self.entries, self.query)
        if self.review:
            return [(entry['name'], [entry], 0, '', False) for entry in matches if entry['name'] in self.selected]
        rows = []
        matching = {entry['name'] for entry in matches}

        def visit(entries, prefix='', depth=0):
            for label, members in catalog_groups(entries, prefix):
                visible = [entry for entry in members if entry['name'] in matching]
                if not visible:
                    continue
                group = len(members) > 1
                rows.append((label, visible, depth, prefix, group))
                if group and (self.query or label in self.expanded):
                    visit(members, label + '-', depth + 1)
        visit(self.entries)
        return rows

    def current(self):
        rows = self.rows()
        self.cursor = min(self.cursor, max(0, len(rows) - 1))
        return rows[self.cursor] if rows else None

    def move(self, delta):
        self.cursor = max(0, min(self.cursor + delta, len(self.rows()) - 1))

    def toggle(self):
        row = self.current()
        if row:
            names = {entry['name'] for entry in row[1]}
            if names <= self.selected:
                self.selected -= names
            else:
                self.selected |= names

    def branch(self, expand):
        row = self.current()
        if not row:
            return
        label, _, depth, _, group = row
        if expand:
            if group:
                if label in self.expanded or self.query:
                    self.move(1)
                else:
                    self.expanded.add(label)
        elif label in self.expanded and not self.query:
            self.expanded.remove(label)
        else:
            rows = self.rows()
            for index in range(self.cursor - 1, -1, -1):
                if rows[index][2] < depth:
                    self.cursor = index
                    break

    def result(self):
        return ['*'] if self.selected == self.names else sorted(self.selected)


def tree_application(tree, *, allow_back=True, **kwargs):
    from prompt_toolkit.application import Application
    from prompt_toolkit.data_structures import Point
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.keys import Keys
    from prompt_toolkit.layout import HSplit, Layout, Window
    from prompt_toolkit.layout.controls import FormattedTextControl
    from prompt_toolkit.styles import Style
    from prompt_toolkit.widgets import Button, Label

    keys = KeyBindings()
    editing = [False]

    def finish(event=None):
        app.exit(result=tree.result())

    @keys.add('c-b', filter=allow_back)
    def previous(event=None):
        from .navigation import Back
        app.exit(exception=Back())

    def review():
        tree.review = not tree.review
        tree.cursor = 0

    def all_skills():
        tree.selected = tree.names.copy()

    @keys.add('up')
    def up(event):
        tree.move(-1)

    @keys.add('down')
    def down(event):
        tree.move(1)

    @keys.add('pageup')
    def pageup(event):
        tree.move(-10)

    @keys.add('pagedown')
    def pagedown(event):
        tree.move(10)

    @keys.add('right')
    def right(event):
        tree.branch(True)

    @keys.add('left')
    def left(event):
        tree.branch(False)

    @keys.add(' ')
    def toggle(event):
        if editing[0]:
            tree.query += ' '
            tree.cursor = 0
        else:
            tree.toggle()

    @keys.add('enter')
    def enter(event):
        if editing[0]:
            editing[0] = False
            return
        row = tree.current()
        if row and row[4]:
            if row[0] in tree.expanded and not tree.query:
                tree.expanded.remove(row[0])
            else:
                tree.branch(True)
        else:
            tree.toggle()

    @keys.add('c-d')
    def done(event):
        finish()

    @keys.add('c-a')
    def select_all(event):
        all_skills()

    @keys.add('c-r')
    def review_selected(event):
        review()

    @keys.add('c-x')
    def clear(event):
        tree.selected.clear()

    @keys.add('escape')
    def escape(event):
        editing[0] = False
        tree.query = ''
        tree.review = False
        tree.cursor = 0

    @keys.add('backspace')
    def backspace(event):
        editing[0] = True
        tree.query = tree.query[:-1]
        tree.cursor = 0

    @keys.add('<any>')
    @keys.add(Keys.BracketedPaste)
    def text(event):
        value = ''.join(char for char in event.data if char.isprintable())
        if value:
            editing[0] = True
            tree.query += value
            tree.cursor = 0

    @keys.add('c-c')
    def cancel(event):
        event.app.exit(exception=KeyboardInterrupt())

    @keys.add('tab')
    def tab(event):
        event.app.layout.focus_next()

    @keys.add('s-tab')
    def backtab(event):
        event.app.layout.focus_previous()

    def lines():
        tree.current()
        output = []
        for index, (label, members, depth, prefix, group) in enumerate(tree.rows()):
            count = sum(entry['name'] in tree.selected for entry in members)
            mark = '[x]' if count == len(members) else '[-]' if count else '[ ]'
            arrow = ('v' if tree.query or label in tree.expanded else '>') if group else ' '
            suffix = f'  ({count}/{len(members)})' if group else ''
            output.append(('class:current' if index == tree.cursor else '',
                           '  ' * depth + f'{arrow} {mark} {friendly(label, prefix)}{suffix}\n'))
        return output or [('', 'No matching skills.\n')]

    def detail():
        row = tree.current()
        if not row:
            return ''
        label, members, _, _, group = row
        return label + '\n' + (f'{len(members)} matching skills. Space selects or clears this group.' if group
                                 else members[0]['description'])

    control = FormattedTextControl(lines, focusable=True,
                                  get_cursor_position=lambda: Point(x=0, y=tree.cursor))
    body = Window(control, wrap_lines=False)
    from prompt_toolkit.layout import VSplit
    actions = [Button('Select all', all_skills), Button('Review selected', review, width=20),
               Button('Done', finish)]
    if allow_back:
        actions.append(Button('Back', previous))
    buttons = VSplit(actions, padding=2, height=1)
    root = HSplit([Label(lambda: f'NVIDIA skills   {len(tree.selected)}/{len(tree.names)} selected' +
                        ('   | Review selected' if tree.review else '')),
                   Label(lambda: 'Search (type, Enter applies, Esc clears): ' + tree.query + ('_' if editing[0] else '')), body,
                   Window(height=1, char='─'), Window(FormattedTextControl(detail), height=4, wrap_lines=True),
                   Label('Arrows: move/expand/collapse | Space: select | Ctrl-R: review | Ctrl-D: done'),
                   Label('Type to search | Ctrl-A: all | Ctrl-X: clear | ' +
                         ('Ctrl-B: back | ' if allow_back else '') + 'Tab: buttons | Ctrl-C: cancel'), buttons])
    app = Application(layout=Layout(root, focused_element=body), key_bindings=keys, full_screen=True,
                      style=Style.from_dict({'current': 'reverse', 'button.focused': 'reverse'}), **kwargs)
    return app


def pick_tree(entries, previous):
    from .navigation import current
    navigation = current.get()
    return tree_application(Tree(entries, previous),
                            allow_back=navigation is None or navigation.can_back).run()
