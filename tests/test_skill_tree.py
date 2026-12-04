import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from nais.skill_tree import Tree, friendly, tree_application
from nais.common import save
from nais.setup import configuration_summary


class SkillTreeTests(unittest.TestCase):
    def entries(self):
        return [{'name': name, 'description': description} for name, description in
                [('cuda-python', 'GPU programming'), ('nemo-relay-debug', 'Inspect runtime'),
                 ('nemo-relay-install', 'Install runtime'), ('nemo-gym-run', 'Train model')]]

    def test_collapsed_tree_expands_and_returns_to_parent(self):
        tree = Tree(self.entries(), [])
        self.assertEqual(len(tree.rows()), 2)
        tree.move(1); tree.branch(True)
        self.assertEqual(len(tree.rows()), 4)
        tree.move(2); tree.branch(True)
        self.assertEqual(len(tree.rows()), 6)
        tree.move(1); tree.branch(False)
        self.assertEqual(tree.current()[0], 'nemo-relay')
        tree.branch(False)
        self.assertEqual(len(tree.rows()), 4)

    def test_category_toggle_and_partial_selection(self):
        tree = Tree(self.entries(), ['nemo-relay-debug'])
        tree.move(1)
        self.assertEqual(len(tree.selected), 1)
        tree.toggle()
        self.assertEqual(len(tree.selected), 3)
        tree.toggle()
        self.assertEqual(tree.selected, set())

    def test_search_expands_matches_and_toggles_only_matches(self):
        tree = Tree(self.entries(), ['cuda-python'])
        tree.query = 'inspect runtime'
        self.assertEqual([row[0] for row in tree.rows()], ['nemo', 'nemo-relay', 'nemo-relay-debug'])
        tree.toggle()
        tree.query = ''
        self.assertEqual(tree.result(), ['cuda-python', 'nemo-relay-debug'])
        self.assertEqual(len(tree.rows()), 2)

    def test_custom_starts_empty_when_previous_selection_was_all(self):
        tree = Tree(self.entries(), ['*'])
        self.assertEqual(tree.selected, set())
        tree.selected = tree.names.copy()
        self.assertEqual(tree.result(), ['*'])
        tree.review = True
        tree.toggle()
        self.assertEqual(len(tree.rows()), 3)
        tree.selected.clear()
        tree.cursor = 99
        self.assertIsNone(tree.current())

    def test_friendly_labels(self):
        self.assertEqual(friendly('nemo-relay'), 'NeMo Relay')
        self.assertEqual(friendly('nemo-relay-install', 'nemo-relay-'), 'Install')

    @unittest.skipUnless(importlib.util.find_spec('prompt_toolkit'), 'prompt_toolkit unavailable')
    def test_actual_application_search_space_select_and_done(self):
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput
        tree = Tree(self.entries(), [])
        with create_pipe_input() as pipe:
            app = tree_application(tree, input=pipe, output=DummyOutput())
            result = app.run(pre_run=lambda: pipe.send_text('inspect runtime\r \x04'))
        self.assertEqual(result, ['nemo-relay-debug'])

    @unittest.skipUnless(importlib.util.find_spec('prompt_toolkit'), 'prompt_toolkit unavailable')
    def test_empty_selection_can_finish_and_back_returns_to_setup(self):
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput
        from nais.navigation import Back
        with create_pipe_input() as pipe:
            app = tree_application(Tree(self.entries(), []), input=pipe, output=DummyOutput())
            self.assertEqual(app.run(pre_run=lambda: pipe.send_text('\x04')), [])
        with create_pipe_input() as pipe:
            app = tree_application(Tree(self.entries(), []), input=pipe, output=DummyOutput())
            with self.assertRaises(Back):
                app.run(pre_run=lambda: pipe.send_text('\x02'))
        with create_pipe_input() as pipe:
            app = tree_application(Tree(self.entries(), []), input=pipe, output=DummyOutput())
            with self.assertRaises(Back):
                app.run(pre_run=lambda: pipe.send_text('\t\t\t\t\r'))

    @unittest.skipUnless(importlib.util.find_spec('prompt_toolkit'), 'prompt_toolkit unavailable')
    def test_review_edit_tree_does_not_offer_back(self):
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput
        from nais.navigation import Navigation
        from nais.skill_tree import pick_tree
        navigation = Navigation()
        navigation.reviewing = True
        with navigation.active(), patch('nais.skill_tree.tree_application') as create:
            create.return_value.run.return_value = []
            self.assertEqual(pick_tree(self.entries(), []), [])
            self.assertFalse(create.call_args.kwargs['allow_back'])
        with create_pipe_input() as pipe:
            app = tree_application(Tree(self.entries(), []), allow_back=False, input=pipe, output=DummyOutput())
            self.assertEqual(app.run(pre_run=lambda: pipe.send_text('\x02\x04')), [])

    @unittest.skipUnless(importlib.util.find_spec('prompt_toolkit'), 'prompt_toolkit unavailable')
    def test_done_button_and_cancellation(self):
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput
        with create_pipe_input() as pipe:
            app = tree_application(Tree(self.entries(), ['cuda-python']), input=pipe, output=DummyOutput())
            result = app.run(pre_run=lambda: pipe.send_text('\t\t\t\r'))
        self.assertEqual(result, ['cuda-python'])
        with create_pipe_input() as pipe:
            app = tree_application(Tree(self.entries(), []), input=pipe, output=DummyOutput())
            with self.assertRaises(KeyboardInterrupt):
                app.run(pre_run=lambda: pipe.send_text('\x03'))

    @unittest.skipUnless(importlib.util.find_spec('prompt_toolkit'), 'prompt_toolkit unavailable')
    def test_pasted_search(self):
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput
        tree = Tree(self.entries(), [])
        with create_pipe_input() as pipe:
            app = tree_application(tree, input=pipe, output=DummyOutput())
            result = app.run(pre_run=lambda: pipe.send_text('\x1b[200~inspect runtime\n\x1b[201~\r \x04'))
        self.assertEqual(result, ['nemo-relay-debug'])

    def test_compact_summary_counts_changes_without_full_skill_list(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            save(root / '.nais/skills.lock', {'revision': 'a' * 40,
                 'managed': {'.agents/skills/nemo-relay-debug': '', '.agents/skills/removed': ''}})
            cfg = {'hosts': ['codex'], 'manager': 'standalone', 'skills': ['nemo-relay-debug', 'cuda-python'],
                   'relay': {'enabled': False}, 'switchyard': {'enabled': True}, 'observability': {'mode': 'disabled'}}
            output = io.StringIO()
            with redirect_stdout(output), patch('nais.skills.ensure_commit'), patch('nais.skills.changed_files', return_value={'nemo-relay-debug': []}):
                configuration_summary(root, cfg, self.entries(), 'b' * 40)
            self.assertIn('2 selected | 1 install | 1 update | 1 remove', output.getvalue())
            self.assertNotIn('nemo-relay-debug', output.getvalue())
