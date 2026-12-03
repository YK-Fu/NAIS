"""Optional terminal menus; text input remains available in basic terminals."""
import os
import sys


def menu_backend():
    if (os.environ.get('NAIS_PLAIN_PROMPTS') == '1' or
            (os.name != 'nt' and os.environ.get('TERM') == 'dumb') or
            not sys.stdin.isatty() or not sys.stdout.isatty()):
        return None
    try:
        import questionary
    except ImportError:
        return None
    return questionary


def select(label, default, choices, labels, multiple=False):
    """Return None only when a plain-text prompt should be used instead."""
    backend = menu_backend()
    if backend is None:
        return None
    if multiple:
        defaults = set(default.split(','))
        items = [backend.Choice(labels.get(value, value), value=value,
                                checked=value in defaults) for value in choices]
        while True:
            selected = backend.checkbox(label, choices=items,
                instruction='Use arrows to move, Space to toggle, Enter to confirm.').unsafe_ask()
            if selected is None:
                raise KeyboardInterrupt
            if selected:
                return ','.join(selected)
            print('Select at least one option.')
    items = [backend.Choice(labels.get(value, value), value=value) for value in choices]
    selected = backend.select(label, choices=items,
        default=default if default in choices else choices[0],
        instruction='Use arrows to move, Enter to confirm.').unsafe_ask()
    if selected is None:
        raise KeyboardInterrupt
    return selected
