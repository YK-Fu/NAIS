from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from nais import configuration, skills
from nais.common import load


class SkillSelectionSyncTests(unittest.TestCase):
    def test_unchanged_skill_directories_are_not_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, cfg = self.fixture(root)
            with patch.object(Path, 'rename', side_effect=AssertionError('Unchanged skill replaced')):
                skills.deploy(root, cfg, repo, 'a' * 40)

    def fixture(self, root):
        repo = root / '.nais/upstream'
        for name in ['cudf', 'cugraph']:
            p = repo / 'skills' / name / 'SKILL.md'
            p.parent.mkdir(parents=True)
            p.write_text(name)
        p = root / '.nais/custom-skills/local-helper/SKILL.md'
        p.parent.mkdir(parents=True)
        p.write_text('custom')
        cfg = {'hosts': ['codex', 'claude', 'openclaw'], 'skills': ['*']}
        skills.deploy(root, cfg, repo, 'a' * 40)
        return repo, cfg

    def test_subset_removes_unselected_from_every_agent_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, cfg = self.fixture(root)
            for name in skills.roots(cfg):
                p = root / name / 'unmanaged/SKILL.md'
                p.parent.mkdir(parents=True)
                p.write_text('user')
            cfg['skills'] = ['cudf']
            skills.deploy(root, cfg, repo, 'a' * 40)
            for name in skills.roots(cfg):
                self.assertFalse((root / name / 'cugraph').exists())
                for kept in ['cudf', 'local-helper', 'unmanaged']:
                    self.assertTrue((root / name / kept / 'SKILL.md').is_file())
            lock = load(root / '.nais/skills.lock')
            self.assertEqual(lock['selection'], ['cudf'])
            self.assertFalse(any(p.endswith('/cugraph') for p in lock['managed']))

    def test_locally_edited_unselected_skill_stops_before_removal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, cfg = self.fixture(root)
            edited = root / '.agents/skills/cugraph/SKILL.md'
            edited.write_text('local edit')
            before = load(root / '.nais/skills.lock')
            with self.assertRaisesRegex(RuntimeError, 'Locally modified skill'):
                skills.deploy(root, dict(cfg, skills=['cudf']), repo, 'a' * 40)
            self.assertEqual(edited.read_text(), 'local edit')
            self.assertTrue((root / '.claude/skills/cugraph').exists())
            self.assertEqual(load(root / '.nais/skills.lock'), before)

    def test_reconfigure_repairs_selection_despite_matching_saved_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, cfg = self.fixture(root)
            cfg['skills'] = ['cudf']
            with patch('nais.configuration.config', return_value=cfg), patch('nais.skills.checkout'), \
                    patch('nais.shortcuts.sync'), patch('nais.configuration.save_config'):
                configuration._apply(root, cfg)
            self.assertFalse((root / '.agents/skills/cugraph').exists())
            self.assertEqual(load(root / '.nais/skills.lock')['selection'], ['cudf'])
