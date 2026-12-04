from contextlib import redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from nais import cli, setup
from nais.common import config, load
from test_setup_navigation import settings


class InstallationLifecycleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for context in [patch('nais.shortcuts.sync'), patch('nais.shortcuts.remove'),
                        patch('nais.setup.remove_legacy_schedule'), patch('nais.cli.remove_legacy_schedule'),
                        patch('nais.skills.fetch', side_effect=AssertionError('unexpected network')),
                        redirect_stdout(io.StringIO())]:
            self.enterContext(context)

    def test_uninstall_then_reinstall_restores_complete_project(self):
        setup.install(self.root, settings())
        with patch('sys.argv', ['nais', '--project', str(self.root), 'uninstall']), \
                patch('nais.cli.yes', return_value=True):
            cli.main()
        self.assertFalse((self.root / 'nais.cmd').exists())
        setup.install(self.root, settings())
        self.assertTrue((self.root / 'nais.cmd').is_file())
        self.assertIn('<!-- NAIS -->', (self.root / 'AGENTS.md').read_text(encoding='utf-8'))
        self.assertTrue((self.root / '.agents/skills/nais-research/SKILL.md').is_file())
        self.assertEqual(load(self.root / '.nais/configuration-state.json')['status'], 'applied')

    def test_failed_first_install_is_incomplete_and_retry_repairs_it(self):
        with patch('nais.infrastructure.generate', side_effect=RuntimeError('synthetic failure')):
            with self.assertRaisesRegex(RuntimeError, 'synthetic failure'):
                setup.install(self.root, settings())
        self.assertFalse((self.root / '.nais/project.toml').exists())
        self.assertEqual(load(self.root / '.nais/configuration-state.json')['status'], 'incomplete')
        setup.install(self.root, settings())
        self.assertTrue((self.root / 'nais.cmd').is_file())
        self.assertTrue((self.root / '.nais/models/CONNECTION.txt').is_file())
        self.assertIn('<!-- NAIS -->', (self.root / 'AGENTS.md').read_text(encoding='utf-8'))

    def test_failed_reconfiguration_keeps_saved_configuration(self):
        setup.install(self.root, settings())
        before = config(self.root)
        with patch('nais.infrastructure.generate', side_effect=RuntimeError('synthetic failure')):
            with self.assertRaises(RuntimeError):
                setup.install(self.root, dict(settings(), hosts=['codex', 'claude']))
        self.assertEqual(config(self.root), before)
        self.assertEqual(load(self.root / '.nais/configuration-state.json')['status'], 'incomplete')
        setup.install(self.root, settings())
        self.assertEqual(load(self.root / '.nais/configuration-state.json')['status'], 'applied')

    def test_reinstall_refreshes_runtime_and_preserves_custom_skill(self):
        setup.install(self.root, settings())
        module = self.root / '.nais/runtime/nais/__init__.py'
        module.write_text('STALE_RUNTIME = True\n')
        custom = self.root / '.nais/custom-skills/user-helper/SKILL.md'
        custom.parent.mkdir()
        custom.write_text('User helper')
        setup.install(self.root, settings())
        self.assertNotIn('STALE_RUNTIME', module.read_text())
        self.assertEqual(custom.read_text(), 'User helper')
        self.assertEqual((self.root / '.agents/skills/user-helper/SKILL.md').read_text(), 'User helper')

    def test_local_edits_to_projected_skills_are_not_overwritten(self):
        setup.install(self.root, settings())
        path = self.root / '.agents/skills/nais-research/SKILL.md'
        path.write_text('local changes')
        with self.assertRaisesRegex(RuntimeError, 'Locally modified'):
            setup.install(self.root, settings())
        self.assertEqual(path.read_text(), 'local changes')

    def test_remote_agent_config_is_rejected_before_installation(self):
        with self.assertRaises(RuntimeError):
            setup.install(self.root, dict(settings(), agent_location='remote'))
        self.assertFalse((self.root / '.nais').exists())
        self.assertFalse(hasattr(setup, 'provision_remote'))

    def test_shipped_skill_updates_preserve_canonical_user_edits(self):
        source = self.root / 'bundle/skills/helper/SKILL.md'
        source.parent.mkdir(parents=True)
        source.write_text('version 1')
        project = self.root / 'project'
        (project / '.nais').mkdir(parents=True)
        with patch('nais.setup.resource_path', return_value=source.parent.parent):
            setup.sync_workflow_skills(project)
            target = project / '.nais/custom-skills/helper/SKILL.md'
            source.write_text('version 2')
            setup.sync_workflow_skills(project)
            self.assertEqual(target.read_text(), 'version 2')
            target.write_text('user changes')
            source.write_text('version 3')
            setup.sync_workflow_skills(project)
            self.assertEqual(target.read_text(), 'user changes')
