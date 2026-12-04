import io
import importlib.util
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

from nais import setup, skills
from nais.common import config, load
from nais.navigation import Back, Navigation, current, step


def settings():
    return {'schema_version': 1, 'hosts': ['codex'], 'manager': 'standalone',
            'agent_location': 'local', 'compute': {'target': 'local', 'submission': 'python/bash'},
            'skills': [], 'daily_check': False, 'desktop_shortcut': False,
            'relay': {'enabled': False}, 'switchyard': {'enabled': False},
            'observability': {'mode': 'disabled', 'full_payloads': False}}


class OptionalSkillsTests(unittest.TestCase):
    def test_empty_is_valid_but_invalid_names_and_types_are_rejected(self):
        setup.validate(settings())
        for selection in [None, '', ['*', 'cudf'], [17], ['bad/name']]:
            with self.subTest(selection=selection), self.assertRaises(RuntimeError):
                setup.validate(dict(settings(), skills=selection))

    def test_install_without_catalog_and_later_enable_or_disable_skills(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg = settings()
            with patch('nais.skills.fetch', side_effect=AssertionError('unexpected fetch')), \
                    patch('nais.skills.checkout', side_effect=AssertionError('unexpected checkout')), \
                    patch('nais.shortcuts.sync'), patch('nais.setup.remove_legacy_schedule'), \
                    redirect_stdout(io.StringIO()):
                setup.install(root, cfg, offline=True)
                setup.install(root, cfg)
            self.assertEqual(config(root)['skills'], [])
            self.assertIsNone(load(root / '.nais/skills.lock')['revision'])
            self.assertFalse((root / '.nais/upstream').exists())
            self.assertTrue((root / '.agents/skills/nais-research/SKILL.md').is_file())
            self.assertTrue((root / '.nais/runtime/nais/navigation.py').is_file())
            repo = root / '.nais/upstream'
            skill = repo / 'skills/cudf/SKILL.md'
            skill.parent.mkdir(parents=True)
            skill.write_text('fixture')
            with patch('nais.skills.fetch', return_value=(repo, 'a' * 40)) as fetch, \
                    patch('nais.shortcuts.sync'):
                setup.install(root, dict(cfg, skills=['cudf']))
                fetch.assert_called_once_with(root)
            self.assertTrue((root / '.agents/skills/cudf/SKILL.md').is_file())
            self.assertEqual(load(root / '.nais/previous-skills.json')['selection'], [])
            from nais import cli
            with patch('sys.argv', ['nais', '--project', str(root), 'skills', 'rollback', '--yes']), \
                    patch('nais.cli.refresh_windows_path'), \
                    patch('nais.skills.checkout', side_effect=AssertionError('unexpected checkout')):
                cli.main()
            self.assertEqual(config(root)['skills'], [])
            self.assertIsNone(load(root / '.nais/skills.lock')['revision'])
            with patch('nais.skills.checkout'), patch('nais.shortcuts.sync'):
                setup.install(root, dict(cfg, skills=['cudf']), skills_revision='a' * 40)
            unmanaged = root / '.agents/skills/unmanaged/SKILL.md'
            unmanaged.parent.mkdir(parents=True)
            unmanaged.write_text('user')
            with patch('nais.skills.checkout', side_effect=AssertionError('unexpected checkout')), \
                    patch('nais.skills.fetch', side_effect=AssertionError('unexpected fetch')), \
                    patch('nais.shortcuts.sync'):
                setup.install(root, cfg)
            self.assertFalse((root / '.agents/skills/cudf').exists())
            self.assertTrue(unmanaged.is_file())
            self.assertTrue((root / '.agents/skills/nais-research/SKILL.md').is_file())
            self.assertEqual(load(root / '.nais/skills.lock')['selection'], [])

    def test_disable_preserves_modified_skills_and_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / '.nais/upstream'
            source = repo / 'skills/cudf/SKILL.md'
            source.parent.mkdir(parents=True)
            source.write_text('original')
            cfg = dict(settings(), skills=['cudf'])
            skills.deploy(root, cfg, repo, 'a' * 40)
            edited = root / '.agents/skills/cudf/SKILL.md'
            edited.write_text('local changes')
            before = load(root / '.nais/skills.lock')
            with self.assertRaisesRegex(RuntimeError, 'Locally modified'):
                skills.deploy(root, settings(), repo, 'a' * 40)
            self.assertEqual(edited.read_text(), 'local changes')
            self.assertEqual(load(root / '.nais/skills.lock'), before)

    def test_empty_update_check_needs_no_lock_or_network(self):
        with patch('nais.skills.network_git', side_effect=AssertionError('network')):
            result = skills.check(Path('nonexistent-project'), settings(), force=True)
        self.assertEqual(result['changes'], [])
        self.assertIn('skipped', result['message'])


class WizardNavigationTests(unittest.TestCase):
    def environment(self):
        return {'desktop': False, 'os': 'Windows', 'tools': {'codex': True}}

    def run_wizard(self, root, answers):
        with patch('nais.setup.inspect', return_value=self.environment()), \
                patch('nais.prompts.menu_backend', return_value=None), \
                patch('builtins.input', side_effect=answers), \
                patch('nais.setup.install') as install, \
                patch('nais.skills.latest_catalog', side_effect=AssertionError('catalog')), \
                redirect_stdout(io.StringIO()):
            setup.wizard(root)
        self.assertIsNone(current.get())
        return install

    def test_no_skills_can_apply_without_catalog_or_picker(self):
        with tempfile.TemporaryDirectory() as directory:
            install = self.run_wizard(Path(directory), ['', '', '', '', '', 'no_skills', 'n', 'n', 'y'])
        self.assertEqual(install.call_count, 1)
        self.assertEqual(install.call_args.args[1]['skills'], [])
        self.assertFalse(install.call_args.args[1]['daily_check'])

    def test_back_revisits_previous_answer_and_recomputes_branch(self):
        with tempfile.TemporaryDirectory() as directory:
            # From submission return to compute and change local to Taipei-1.
            install = self.run_wizard(Path(directory), ['', 'local', 'Back', 'Taipei-1',
                                                      '', '', 'no_skills', 'n', 'n', 'y'])
        self.assertEqual(install.call_args.args[1]['compute'],
                         {'target': 'Taipei-1', 'submission': 'tp1-native'})

    def test_multiple_backs_from_apply_preserve_answers_and_do_not_install(self):
        with tempfile.TemporaryDirectory() as directory:
            install = self.run_wizard(Path(directory), ['', '', '', '', '', 'no_skills', 'n', 'n',
                                                      'Back', 'Back', 'n', '', 'n'])
        install.assert_not_called()

    def test_back_is_offered_only_after_the_first_setting(self):
        flags = []
        def raw(label, default='', *args, **kwargs):
            flags.append((label, kwargs['back']))
            return 'no_skills' if label == 'NVIDIA skills' else default
        with tempfile.TemporaryDirectory() as directory, \
                patch('nais.setup.inspect', return_value=self.environment()), \
                patch('nais.setup._ask', side_effect=raw), \
                patch('nais.setup.install') as install, redirect_stdout(io.StringIO()):
            setup.wizard(Path(directory))
        self.assertEqual(flags[0], ('Project directory', False))
        self.assertTrue(all(back for _, back in flags[1:]))
        install.assert_not_called()

    def test_discovery_is_not_repeated_and_revisited_answer_is_default(self):
        navigation = Navigation()
        discover = Mock(return_value=['model-a'])
        answers = iter(['original', '/back', 'updated', 'done'])
        defaults = []
        def raw(label, default='', *args, **kwargs):
            defaults.append((label, default))
            value = next(answers)
            if value == '/back':
                raise Back
            return value
        with navigation.active(), patch('nais.setup._ask', side_effect=raw):
            while True:
                navigation.cursor = 0
                try:
                    models = step(('discovery',), lambda _: discover())
                    first = setup.ask('First')
                    last = setup.ask('Last')
                    break
                except Back:
                    pass
        self.assertEqual((models, first, last), (['model-a'], 'updated', 'done'))
        discover.assert_called_once()
        self.assertIn(('First', 'original'), defaults)

    def test_back_after_failed_discovery_does_not_repeat_login(self):
        navigation = Navigation()
        discover = Mock(side_effect=[RuntimeError('sign in'), ['model-a']])
        login = Mock()
        answers = iter(['signed-in', '/back', 'signed-in', 'done'])
        def raw(label, *args, **kwargs):
            value = next(answers)
            if value == '/back':
                raise Back
            return value
        with navigation.active(), patch('nais.setup._ask', side_effect=raw):
            while True:
                navigation.cursor = 0
                try:
                    for attempt in range(2):
                        try:
                            result = step(('discover',), lambda _: discover())
                            break
                        except RuntimeError:
                            step(('login',), lambda _: login())
                    setup.ask('First')
                    setup.ask('Last')
                    break
                except Back:
                    pass
        self.assertEqual(result, ['model-a'])
        self.assertEqual(discover.call_count, 2)
        login.assert_called_once()

    def test_menu_and_text_inputs_offer_back_and_keep_cancellation(self):
        with patch('nais.prompts.select', return_value='__back__') as select:
            with self.assertRaises(Back):
                setup._ask('Pick', 'a', ['a', 'b'], back=True)
        self.assertIn('__back__', select.call_args.args[2])
        self.assertEqual(select.call_args.args[3]['__back__'], 'Back')
        self.assertTrue(select.call_args.kwargs['transient'])
        with patch('nais.prompts.select', return_value=None), patch('builtins.input', return_value='3'):
            with self.assertRaises(Back):
                setup._ask('Pick', 'a', ['a', 'b'], back=True)
        with patch('builtins.input', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                setup._ask('Text', back=True)

    def test_text_field_back_is_selected_without_entering_a_value(self):
        navigation = Navigation()
        with navigation.active(), patch('nais.prompts.select', return_value='__back__') as select, \
                patch('nais.prompts.text') as text:
            with self.assertRaises(Back):
                setup._ask('Collector endpoint', 'https://saved.invalid', back=True)
        self.assertEqual(select.call_args.args[2], ['enter', '__back__'])
        self.assertEqual(select.call_args.args[3], {'enter': 'Enter value', '__back__': 'Back'})
        self.assertTrue(select.call_args.kwargs['transient'])
        text.assert_not_called()

    def test_replaying_settings_does_not_render_them_again(self):
        navigation = Navigation()
        calls = []
        answers = iter(['standalone', 'Back', 'standalone', 'Taipei-1'])
        def raw(label, *args, **kwargs):
            calls.append(label)
            answer = next(answers)
            if answer == 'Back':
                raise Back
            return answer
        with navigation.active(), patch('nais.setup._ask', side_effect=raw):
            while True:
                navigation.cursor = 0
                try:
                    step(('project',), lambda _: 'project', prompt=True)
                    setup.ask('Research workspace', 'standalone', ['standalone'])
                    target = setup.ask('Compute cluster', 'local', ['local', 'Taipei-1'])
                    break
                except Back:
                    pass
        self.assertEqual(target, 'Taipei-1')
        self.assertEqual(calls, ['Research workspace', 'Compute cluster',
                                 'Research workspace', 'Compute cluster'])

    @unittest.skipUnless(importlib.util.find_spec('questionary'), 'questionary unavailable')
    def test_actual_text_prompt_erases_completed_setting(self):
        import questionary
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput
        from nais import prompts
        with create_pipe_input() as pipe:
            def text(*args, **kwargs):
                question = questionary.text(*args, **kwargs, input=pipe, output=DummyOutput())
                self.assertTrue(question.application.erase_when_done)
                return question
            pipe.send_text('value\r')
            with patch('nais.prompts.menu_backend', return_value=SimpleNamespace(text=text)):
                self.assertEqual(prompts.text('Name', transient=True), 'value')

    @unittest.skipUnless(importlib.util.find_spec('questionary'), 'questionary unavailable')
    def test_actual_arrow_menu_and_checkbox_can_go_back(self):
        import questionary
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput
        for multiple, keys in [(False, '\x1b[B\x1b[B\r'), (True, '\x1b[B\x1b[B \r')]:
            with self.subTest(multiple=multiple), create_pipe_input() as pipe:
                def menu(*args, **kwargs):
                    factory = questionary.checkbox if multiple else questionary.select
                    self.assertTrue(kwargs['erase_when_done'])
                    return factory(*args, **kwargs, input=pipe, output=DummyOutput())
                backend = SimpleNamespace(Choice=questionary.Choice, select=menu, checkbox=menu)
                pipe.send_text(keys)
                with patch('nais.prompts.menu_backend', return_value=backend), self.assertRaises(Back):
                    setup._ask('Pick', 'a', ['a', 'b'], multiple=multiple, back=True)


if __name__ == '__main__':
    unittest.main()
