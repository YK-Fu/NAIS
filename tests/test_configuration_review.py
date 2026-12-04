import io
import importlib.util
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from nais import setup
from nais.navigation import Back, Navigation, current
from nais.common import save_config


class EditableReviewTests(unittest.TestCase):
    def run_wizard(self, changes):
        calls = []
        reviews = []
        changes = iter(changes)
        pending = [None]
        apply_count = [0]

        def answer(label, default='', choices=None, multiple=False, labels=None, **kwargs):
            calls.append(label)
            if current.get().reviewing:
                self.assertFalse(kwargs.get('back', False), label)
            if label.startswith('Review details'):
                self.assertEqual(labels['done'], 'Done')
                self.assertNotIn('section', choices)
                reviews.append(dict(labels))
                try:
                    field, value = next(changes)
                except StopIteration:
                    return 'done'
                pending[0] = (field, value)
                return next(key for key, text in labels.items() if text.startswith(field + ':'))
            if pending[0] is not None and label == pending[0][0]:
                _, value = pending[0]
                pending[0] = None
                return value
            if label == 'Apply this configuration?':
                apply_count[0] += 1
                return 'details' if apply_count[0] == 1 else 'y'
            if label == 'NVIDIA skills':
                return 'no_skills'
            if label.startswith('Cluster connection information'):
                return 'owner-provided-host'
            return default

        with tempfile.TemporaryDirectory() as directory, \
                patch('nais.setup.inspect', return_value={'desktop': False, 'os': 'Windows',
                                                         'tools': {'codex': True, 'claude': True, 'nemo-relay': True}}), \
                patch('nais.setup._ask', side_effect=answer), patch('nais.setup.install') as install, \
                patch('nais.skills.latest_catalog', side_effect=AssertionError('unexpected network')), \
                redirect_stdout(io.StringIO()) as output:
            setup.wizard(Path(directory))
        self.assertEqual(install.call_count, 1)
        return install.call_args.args[1], calls, reviews, output.getvalue()

    def test_edit_returns_to_updated_details_without_reasking_other_settings(self):
        cfg, calls, reviews, _ = self.run_wizard([('Compute cluster', 'Taipei-1')])
        self.assertEqual(cfg['compute'], {'target': 'Taipei-1', 'submission': 'tp1-native'})
        self.assertEqual(calls.count('Compute cluster'), 2)
        self.assertEqual(calls.count('Agent hosts'), 1)
        self.assertEqual(calls.count('NVIDIA skills'), 1)
        self.assertTrue(any('Compute cluster: Taipei-1' == line for line in reviews[-1].values()))
        self.assertFalse(any(line.startswith('Job submission tool:') for line in reviews[-1].values()))

    def test_new_dependent_fields_are_prompted_once(self):
        cfg, calls, _, _ = self.run_wizard([('Compute cluster', 'other cluster')])
        self.assertEqual(cfg['compute']['connection'], 'owner-provided-host')
        self.assertEqual(calls.count('Job submission tool'), 1)
        self.assertEqual(sum(label.startswith('Cluster connection information') for label in calls), 1)

    def test_multiple_edits_preserve_previous_edits(self):
        cfg, calls, _, _ = self.run_wizard([('Compute cluster', 'Taipei-1'),
                                          ('Enable NeMo Relay?', 'y')])
        self.assertEqual(cfg['compute']['target'], 'Taipei-1')
        self.assertTrue(cfg['relay']['enabled'])
        self.assertEqual(calls.count('Relay observability'), 1)
        self.assertEqual(calls.count('Agent hosts'), 1)

    def test_edit_prompts_have_no_back_and_return_to_details(self):
        cfg, _, reviews, _ = self.run_wizard([('Agent hosts', 'codex,claude')])
        self.assertEqual(cfg['hosts'], ['codex', 'claude'])
        self.assertTrue(any(line == 'Agent hosts: Codex, Claude Code' for line in reviews[-1].values()))

    def test_invalid_edit_restores_valid_configuration(self):
        cfg, _, reviews, output = self.run_wizard([('Job submission tool', 'other')])
        self.assertEqual(cfg['compute']['submission'], 'python/bash')
        self.assertIn('Change not applied:', output)
        self.assertTrue(any(line == 'Job submission tool: python/bash' for line in reviews[-1].values()))

    def test_existing_project_has_no_section_chooser_and_saved_values_are_defaults(self):
        from test_setup_navigation import settings
        calls = []
        def answer(label, default='', choices=None, multiple=False, labels=None, **kwargs):
            calls.append((label, default))
            if label == 'Configuration section':
                self.fail('Removed configuration section chooser was shown')
            return 'y' if label == 'Apply this configuration?' else default
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            saved = settings()
            saved['compute'] = {'target': 'Taipei-1', 'submission': 'tp1-native'}
            saved['relay'] = {'enabled': True, 'upstream': 'https://saved.invalid'}
            save_config(root, saved)
            with patch('nais.setup.inspect', return_value={'desktop': False, 'os': 'Windows',
                                                          'tools': {'codex': True, 'nemo-relay': True}}), \
                    patch('nais.setup._ask', side_effect=answer), patch('nais.setup.install') as install, \
                    redirect_stdout(io.StringIO()):
                setup.wizard(root)
        self.assertEqual(calls[1], ('Compute cluster', 'Taipei-1'))
        self.assertEqual(install.call_args.args[1]['compute']['target'], 'Taipei-1')
        self.assertEqual(install.call_args.args[1]['relay']['upstream'], 'https://saved.invalid')


class SettingsDisplayTests(unittest.TestCase):
    def test_completed_settings_are_visible_but_target_answer_is_removed(self):
        navigation = Navigation()
        answers = iter(['local', 'codex', 'Back', 'claude', 'n'])
        headers = []

        def select(label, default, choices, labels, multiple=False, **kwargs):
            headers.append((label, list(kwargs['history'])))
            answer = next(answers)
            return '__back__' if answer == 'Back' else answer

        with navigation.active(), patch('nais.prompts.select', side_effect=select):
            while True:
                navigation.cursor = 0
                try:
                    setup.ask('Compute cluster', 'local', ['local', 'Taipei-1'])
                    setup.ask('Agent hosts', 'codex', ['codex', 'claude'])
                    setup.ask('Enable Relay?', 'n', ['y', 'n'])
                    break
                except Back:
                    pass
        self.assertIn('Compute cluster: Local', headers[1][1])
        self.assertIn('Agent hosts: Codex', headers[2][1])
        self.assertEqual(headers[3], ('Agent hosts', ['Compute cluster: Local']))
        self.assertIn('Agent hosts: Claude Code', headers[4][1])
        self.assertNotIn('Agent hosts: Codex', headers[4][1])

    @unittest.skipUnless(importlib.util.find_spec('questionary'), 'questionary unavailable')
    def test_native_prompts_render_completed_settings_in_header(self):
        import questionary
        from types import SimpleNamespace
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput
        from nais import prompts
        for kind in ['select', 'text']:
            with self.subTest(kind=kind), create_pipe_input() as pipe:
                questions = []
                def factory(*args, **kwargs):
                    question = getattr(questionary, kind)(*args, **kwargs, input=pipe, output=DummyOutput())
                    questions.append(question)
                    return question
                pipe.send_text('\r' if kind == 'select' else 'updated\r')
                with patch('nais.prompts.menu_backend', return_value=SimpleNamespace(
                        Choice=questionary.Choice, **{kind: factory})):
                    if kind == 'select':
                        self.assertEqual(prompts.select('Current', 'a', ['a'], {}, transient=True,
                                                        history=['Earlier setting: saved']), 'a')
                    else:
                        self.assertEqual(prompts.text('Current', transient=True,
                                                      history=['Earlier setting: saved']), 'updated')
                header = questions[0].application.layout.container.children[0]
                self.assertEqual(header.content.text, 'Earlier setting: saved\n')
                self.assertTrue(questions[0].application.erase_when_done)


if __name__ == '__main__':
    unittest.main()
