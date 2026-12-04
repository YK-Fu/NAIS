import importlib.util
import io
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from nais import setup
from nais.navigation import Back


@unittest.skipUnless(importlib.util.find_spec('questionary'), 'questionary unavailable')
class CheckboxBackTests(unittest.TestCase):
    def backend(self, pipe):
        import questionary
        from prompt_toolkit.output import DummyOutput
        return SimpleNamespace(Choice=questionary.Choice, checkbox=lambda *args, **kwargs:
                               questionary.checkbox(*args, **kwargs, input=pipe, output=DummyOutput()))

    def test_highlight_back_and_enter_without_checking_it(self):
        from prompt_toolkit.input import create_pipe_input
        for default in ['codex', '']:
            with self.subTest(default=default), create_pipe_input() as pipe:
                pipe.send_text('\x1b[B\x1b[B\x1b[B\r')
                with patch('nais.prompts.menu_backend', return_value=self.backend(pipe)), self.assertRaises(Back):
                    setup._ask('Agent hosts', default, ['codex', 'claude', 'openclaw'], multiple=True, back=True)

    def test_back_returns_to_the_actual_previous_wizard_question(self):
        from prompt_toolkit.input import create_pipe_input
        original = setup._ask
        calls = []
        host_count = [0]
        with tempfile.TemporaryDirectory() as directory, create_pipe_input() as pipe:
            def answer(label, default='', choices=None, multiple=False, labels=None, **kwargs):
                calls.append(label)
                if label == 'Agent hosts':
                    host_count[0] += 1
                    if host_count[0] == 1:
                        with patch('nais.prompts.menu_backend', return_value=self.backend(pipe)):
                            return original(label, default, choices, multiple, labels, **kwargs)
                if label == 'NVIDIA skills':
                    return 'no_skills'
                if label == 'Apply this configuration?':
                    return 'y'
                return default
            pipe.send_text('\x1b[B\x1b[B\x1b[B\r')
            with patch('nais.setup._ask', side_effect=answer), patch('nais.setup.inspect', return_value={
                    'desktop': False, 'os': 'Windows', 'tools': {'codex': True}}), \
                    patch('nais.setup.install') as install, redirect_stdout(io.StringIO()):
                setup.wizard(Path(directory))
        self.assertEqual(calls.count('Job submission tool'), 2)
        self.assertEqual(calls.count('Agent hosts'), 2)
        self.assertEqual(install.call_args.args[1]['hosts'], ['codex'])

    def test_bulk_select_all_and_invert_do_not_activate_back(self):
        from prompt_toolkit.input import create_pipe_input
        for keys, expected in [('a\r', 'codex,claude,openclaw'), ('i\r', 'claude,openclaw')]:
            with self.subTest(keys=keys), create_pipe_input() as pipe:
                pipe.send_text(keys)
                with patch('nais.prompts.menu_backend', return_value=self.backend(pipe)):
                    result = setup._ask('Agent hosts', 'codex', ['codex', 'claude', 'openclaw'],
                                        multiple=True, back=True)
                self.assertEqual(result, expected)

    def test_normal_agent_checkbox_toggle_and_confirmation_still_work(self):
        from prompt_toolkit.input import create_pipe_input
        with create_pipe_input() as pipe:
            pipe.send_text('\x1b[B \r')
            with patch('nais.prompts.menu_backend', return_value=self.backend(pipe)):
                result = setup._ask('Agent hosts', 'codex', ['codex', 'claude', 'openclaw'],
                                    multiple=True, back=True)
        self.assertEqual(result, 'codex,claude')


if __name__ == '__main__':
    unittest.main()
