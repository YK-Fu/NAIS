"""Revisit setup prompts while retaining answers and completed discovery."""
from contextlib import contextmanager
from contextvars import ContextVar


current = ContextVar('nais_setup_navigation', default=None)


class Back(Exception):
    pass


class Navigation:
    def __init__(self):
        self.history = []
        self.answers = {}
        self.cursor = 0
        self.fields = {}
        self.resume = {}
        self.editing = None
        self.snapshot = None
        self.reviewing = False
        self.draft = None
        self.draft_project = None
        self.summary = []

    def settings(self):
        result = []
        for key, value, prompt, _ in self.history[:self.cursor]:
            if not prompt or key[0] == 'prompt' and key[1] == 'Apply this configuration?':
                continue
            label, labels = self.fields.get(key, ('Selected NVIDIA skills', {}))
            values = value if isinstance(value, list) else str(value).split(',')
            display = ', '.join(labels.get(item, item) for item in values) or 'None'
            if len(display) > 100:
                display = display[:97] + '...'
            result.append((key, f'{label}: {display}'))
        return result

    def edit(self, key):
        self.snapshot = list(self.history)
        index = next(i for i, item in enumerate(self.history) if item[0] == key)
        self.resume = {item[0]: item for item in self.history[index + 1:]
                       if not (item[0][0] == 'prompt' and item[0][1] == 'Apply this configuration?')}
        del self.history[index:]
        self.editing = key
        self.reviewing = True
        raise Back

    def restore_edit(self):
        self.history = self.snapshot
        self.snapshot = None
        self.resume = {}
        self.editing = None

    def accept_edit(self):
        self.snapshot = None
        self.resume = {}

    @property
    def can_back(self):
        return not self.reviewing and any(item[2] for item in self.history[:self.cursor])

    def step(self, key, action, default=None, *, prompt=False):
        if self.cursor < len(self.history):
            saved_key, value, _, error = self.history[self.cursor]
            if saved_key == key:
                self.cursor += 1
                if error is not None:
                    raise error
                return value
            del self.history[self.cursor:]
        if key != self.editing and key in self.resume:
            item = self.resume.pop(key)
            self.history.append(item)
            self.cursor += 1
            if item[3] is not None:
                raise item[3]
            return item[1]
        error = None
        while True:
            try:
                value = action(self.answers.get(key, default) if prompt else default)
                break
            except Back:
                if self.editing == key:
                    self.restore_edit()
                    raise
                self.resume = {}
                previous = next((i for i in range(self.cursor - 1, -1, -1)
                                 if self.history[i][2]), None)
                if previous is None:
                    print('This is the first setting.')
                    continue
                del self.history[previous:]
                raise
            except Exception as failure:
                if prompt:
                    raise
                value, error = None, failure
                break
        self.history.append((key, value, prompt, error))
        self.cursor += 1
        if prompt:
            self.answers[key] = value
        if self.editing == key:
            self.editing = None
        if error is not None:
            raise error
        return value

    @contextmanager
    def active(self):
        token = current.set(self)
        try:
            yield
        finally:
            current.reset(token)


def step(key, action, default=None, *, prompt=False):
    navigation = current.get()
    return navigation.step(key, action, default, prompt=prompt) if navigation else action(default)
