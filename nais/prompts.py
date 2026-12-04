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


def run_question(question, history):
    if history:
        from prompt_toolkit.layout import HSplit, Layout, Window
        from prompt_toolkit.layout.controls import FormattedTextControl
        layout = question.application.layout
        header = Window(FormattedTextControl('\n'.join(history) + '\n'),
                        wrap_lines=True, dont_extend_height=True)
        question.application.layout = Layout(HSplit([header, layout.container]),
                                             focused_element=layout.current_control)
    return question.unsafe_ask()


def checkbox_actions(question):
    from prompt_toolkit.filters import Condition
    from prompt_toolkit.key_binding import KeyBindings, merge_key_bindings
    from questionary.prompts.common import InquirerControl
    control = next(control for control in question.application.layout.find_all_controls()
                   if isinstance(control, InquirerControl))
    bindings = KeyBindings()
    on_back = Condition(lambda: control.get_pointed_at().value == '__back__')

    @bindings.add('enter', filter=on_back, eager=True)
    @bindings.add(' ', filter=on_back, eager=True)
    def go_back(event):
        event.app.exit(result=['__back__'])

    @bindings.add('a', eager=True)
    @bindings.add('i', eager=True)
    def bulk_selection(event):
        values = [choice.value for choice in control.choices if choice.value != '__back__']
        selected = set(control.selected_options)
        if event.data == 'a':
            control.selected_options = [] if set(values) <= selected else values
        else:
            control.selected_options = [value for value in values if value not in selected]

    question.application.key_bindings = merge_key_bindings([question.application.key_bindings, bindings])


def select(label, default, choices, labels, multiple=False, *, transient=False, history=()):
    """Return None only when a plain-text prompt should be used instead."""
    backend = menu_backend()
    if backend is None:
        return None
    if multiple:
        defaults = set(default.split(','))
        items = [backend.Choice(labels.get(value, value), value=value,
                                checked=value in defaults) for value in choices]
        while True:
            question = backend.checkbox(label, choices=items,
                erase_when_done=transient,
                instruction='Use arrows to move, Space to toggle, Enter to ' +
                            ('confirm or go Back.' if '__back__' in choices else 'confirm.'))
            if '__back__' in choices:
                checkbox_actions(question)
            selected = run_question(question, history)
            if selected is None:
                raise KeyboardInterrupt
            if selected:
                return ','.join(selected)
            print('Select at least one option.')
    items = [backend.Choice(labels.get(value, value), value=value) for value in choices]
    question = backend.select(label, choices=items,
        erase_when_done=transient,
        default=default if default in choices else choices[0],
        instruction='Use arrows to move, Enter to confirm.')
    selected = run_question(question, history)
    if selected is None:
        raise KeyboardInterrupt
    return selected


def text(label, default='', *, transient=False, history=()):
    backend = menu_backend()
    if backend is None:
        return input(label + (f' [{default}]' if default else '') + ': ').strip() or default
    question = backend.text(label, default=default, erase_when_done=transient)
    value = run_question(question, history)
    if value is None:
        raise KeyboardInterrupt
    return value.strip() or default
