from contextlib import ExitStack, redirect_stdout
import io
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from nais import skills
from nais.common import digest, load, run, save


class GitUpdateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.origin = self.root / 'origin'
        self.project = self.root / 'project'
        self.project.mkdir()
        self.origin.mkdir()
        self.git('init', '-q')
        self.git('config', 'user.name', 'Skill tests')
        self.git('config', 'user.email', 'skills@example.invalid')
        self.git('config', 'core.autocrlf', 'false')
        self.write('skills/alpha/SKILL.md', '# Alpha\n')
        self.write('skills/alpha/references/api.txt', 'original\n')
        self.write('skills/beta/SKILL.md', '# Beta\n')
        self.baseline = self.commit('Initial catalog')
        self.repo = self.project / '.nais/upstream'
        self.repo.parent.mkdir()
        run(['git', 'clone', '-q', '--no-hardlinks', self.origin, self.repo])
        self.cfg = {'skills': ['*'], 'hosts': ['codex']}
        self.installed = {'revision': self.baseline, 'selection': ['*'], 'source': str(self.origin),
                          'managed': {'.agents/skills/alpha': 'installed-alpha', '.agents/skills/beta': 'installed-beta'}}
        save(self.project / '.nais/skills.lock', self.installed)
        source = patch('nais.skills.SOURCE', str(self.origin))
        source.start()
        self.addCleanup(source.stop)
        # Checks must compare Git objects, never enumerate/hash skill worktrees.
        for target in ['nais.skills.digest', 'nais.skills.catalog', 'nais.skills.checkout', 'nais.skills.deploy']:
            guard = patch(target, side_effect=AssertionError('Update checks must only inspect Git metadata.'))
            guard.start()
            self.addCleanup(guard.stop)

    def git(self, *arguments):
        return run(['git', '-C', self.origin, *arguments])

    def write(self, relative, value):
        path = self.origin / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value.encode())

    def commit(self, message):
        self.git('add', '-A')
        self.git('-c', 'core.hooksPath=/dev/null', 'commit', '-qm', message)
        return self.git('rev-parse', 'HEAD')

    def check(self, cfg=None, force=True):
        return skills.check(self.project, cfg or self.cfg, force=force)

    def test_same_revision_needs_only_remote_head_and_no_local_repository(self):
        shutil.rmtree(self.repo)
        with patch('nais.skills.run', wraps=run) as commands:
            result = self.check()
        self.assertTrue(result['up_to_date'])
        self.assertEqual(result['changes'], [])
        self.assertEqual(len(commands.call_args_list), 1)
        self.assertIn('ls-remote', commands.call_args.args[0])
        self.assertEqual(load(self.project / '.nais/skills.lock'), self.installed)

    def test_cache_and_force(self):
        first = self.check()
        with patch('nais.skills.run', side_effect=AssertionError('Valid cache must avoid Git.')):
            self.assertEqual(self.check(force=False), first)
        with patch('nais.skills.run', wraps=run) as commands:
            self.check(force=True)
        self.assertEqual(len(commands.call_args_list), 1)

    def test_legacy_cache_is_replaced_by_git_comparison(self):
        first = self.check()
        first.pop('comparison')
        save(self.project / '.nais/updates.json', first)
        with patch('nais.skills.run', wraps=run) as commands:
            result = self.check(force=False)
        self.assertEqual(result['comparison'], 'git-tree-v1')
        self.assertEqual(len(commands.call_args_list), 1)

    def test_changed_references_additions_and_removals_are_reported(self):
        self.write('skills/alpha/references/api.txt', 'updated\n')
        (self.origin / 'skills/beta/SKILL.md').unlink()
        self.write('skills/gamma/SKILL.md', '# Gamma\n')
        revision = self.commit('Update alpha API; replace beta with gamma')
        before_head = run(['git', '-C', self.repo, 'rev-parse', 'HEAD'])
        (self.repo / 'keep-local.txt').write_text('preserve worktree')
        result = self.check()
        self.assertEqual(result['available'], revision)
        self.assertFalse(result['up_to_date'])
        self.assertEqual([(item['skill'], item['change']) for item in result['changes']],
                         [('alpha', 'updated'), ('beta', 'removed'), ('gamma', 'added')])
        alpha = result['changes'][0]
        self.assertNotEqual(alpha['installed_tree'], alpha['available_tree'])
        self.assertEqual(alpha['files'], [{'status': 'M', 'path': 'skills/alpha/references/api.txt'}])
        self.assertIn(revision, [item['revision'] for item in result['history']['commits']])
        self.assertEqual(run(['git', '-C', self.repo, 'rev-parse', 'HEAD']), before_head)
        self.assertEqual((self.repo / 'skills/alpha/references/api.txt').read_text(), 'original\n')
        self.assertEqual((self.repo / 'keep-local.txt').read_text(), 'preserve worktree')
        self.assertEqual(load(self.project / '.nais/skills.lock'), self.installed)

    def test_unrelated_repository_commit_does_not_require_skill_update(self):
        self.write('README.md', 'unrelated documentation\n')
        revision = self.commit('Update root README')
        result = self.check()
        self.assertEqual(result['available'], revision)
        self.assertTrue(result['up_to_date'])
        self.assertEqual(result['changes'], [])

    def test_content_reverted_to_same_tree_needs_no_update(self):
        self.write('skills/alpha/SKILL.md', '# Temporary\n')
        self.commit('Temporary change')
        self.write('skills/alpha/SKILL.md', '# Alpha\n')
        self.commit('Revert temporary change')
        self.assertEqual(self.check()['changes'], [])

    def test_subset_filters_unselected_changes(self):
        self.installed['selection'] = ['alpha']
        self.installed['managed'] = {'.agents/skills/alpha': 'installed-alpha'}
        save(self.project / '.nais/skills.lock', self.installed)
        self.write('skills/beta/SKILL.md', '# Changed Beta\n')
        self.commit('Only beta changed')
        self.assertEqual(self.check({'skills': ['alpha']})['changes'], [])

    def test_selection_change_is_reported_even_at_same_revision(self):
        self.assertEqual([(item['skill'], item['change']) for item in self.check({'skills': ['alpha']})['changes']],
                         [('beta', 'removed')])

    def test_local_custom_skills_are_excluded_from_upstream_removals(self):
        custom = self.project / '.nais/custom-skills/local-tool/SKILL.md'
        custom.parent.mkdir(parents=True)
        custom.write_text('local')
        self.installed['managed']['.agents/skills/local-tool'] = 'local-hash'
        save(self.project / '.nais/skills.lock', self.installed)
        self.write('skills/alpha/SKILL.md', '# Changed Alpha\n')
        self.commit('Change upstream alpha')
        self.assertEqual([item['skill'] for item in self.check()['changes']], ['alpha'])

    def test_failure_does_not_replace_successful_cache_or_claim_no_updates(self):
        first = self.check()
        with patch('nais.skills.run', side_effect=subprocess.TimeoutExpired(['git'], 30)):
            with self.assertRaisesRegex(RuntimeError, 'availability is unknown'):
                self.check()
        self.assertEqual(load(self.project / '.nais/updates.json'), first)
        with patch('nais.skills.run', return_value=''):
            with self.assertRaisesRegex(RuntimeError, 'upstream HEAD'):
                self.check()

    def test_entire_skill_catalog_removed(self):
        shutil.rmtree(self.origin / 'skills')
        self.write('README.md', 'catalog removed\n')
        self.commit('Remove catalog')
        self.assertEqual([item['change'] for item in self.check()['changes']], ['removed', 'removed'])

    def test_file_names_with_spaces_and_unicode_are_reported(self):
        self.write('skills/alpha/references/a file ü.txt', 'new reference\n')
        self.commit('Add reference with whitespace')
        self.assertEqual(self.check()['changes'][0]['files'][0]['path'], 'skills/alpha/references/a file ü.txt')

    def test_rewound_upstream_reports_removed_changes_in_history(self):
        self.write('skills/alpha/SKILL.md', '# New alpha\n')
        installed_revision = self.commit('Previously installed alpha update')
        run(['git', '-C', self.repo, 'fetch', '-q', 'origin'])
        self.installed['revision'] = installed_revision
        save(self.project / '.nais/skills.lock', self.installed)
        self.git('update-ref', 'HEAD', self.baseline)
        result = self.check()
        self.assertEqual(result['changes'][0]['skill'], 'alpha')
        self.assertIn({'side': 'installed', 'revision': installed_revision, 'subject': 'Previously installed alpha update'},
                      result['history']['commits'])

    def test_shallow_history_is_explicitly_partial(self):
        self.write('skills/alpha/SKILL.md', '# Updated\n')
        self.commit('Newest alpha')
        shallow = self.project / '.nais/shallow'
        run(['git', 'clone', '-q', '--depth=1', self.origin.as_uri(), shallow])
        run(['git', '-C', shallow, 'fetch', '-q', '--depth=1', 'origin', self.baseline])
        result = skills.commit_history(shallow, self.baseline, self.git('rev-parse', 'HEAD'))
        self.assertFalse(result['complete'])
        self.assertTrue(result['shallow'])
        self.assertTrue(result['commits'])


class UpgradeProtectionTests(unittest.TestCase):
    def test_approved_deploy_still_rejects_local_edits(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            repo = project / 'upstream'
            source = repo / 'skills/alpha/SKILL.md'
            source.parent.mkdir(parents=True)
            source.write_text('upstream')
            installed = project / '.agents/skills/alpha/SKILL.md'
            installed.parent.mkdir(parents=True)
            installed.write_text('original')
            save(project / '.nais/skills.lock', {'managed': {'.agents/skills/alpha': digest(installed.parent)}})
            installed.write_text('user changes')
            with self.assertRaisesRegex(RuntimeError, 'Locally modified skill'):
                skills.deploy(project, {'hosts': ['codex'], 'skills': ['*']}, repo, 'a' * 40)
            self.assertEqual(installed.read_text(), 'user changes')


class StartupApprovalTests(unittest.TestCase):
    def start(self, pending, selection=('*',)):
        from nais import cli
        with tempfile.TemporaryDirectory() as temporary, ExitStack() as stack:
            for name, value in [('refresh_windows_path', None), ('remove_legacy_schedule', None),
                                ('config', {'agent_location': 'local', 'daily_check': True, 'skills': list(selection)}),
                                ('validate', None), ('inspect', {}), ('launch', 0)]:
                stack.enter_context(patch('nais.cli.' + name, return_value=value))
            stack.enter_context(patch('sys.argv', ['nais', '--project', temporary, 'start']))
            stack.enter_context(patch('nais.cli.sys.stdin', SimpleNamespace(isatty=lambda: True)))
            check = stack.enter_context(patch('nais.skills.check', return_value=pending))
            question = stack.enter_context(patch('nais.cli.yes', return_value=False))
            deploy = stack.enter_context(patch('nais.skills.deploy'))
            output = io.StringIO()
            with redirect_stdout(output), self.assertRaises(SystemExit) as exit:
                cli.main()
            self.assertEqual(exit.exception.code, 0)
            deploy.assert_not_called()
            if not selection:
                check.assert_not_called()
            return output.getvalue(), question.call_count

    def test_empty_selection_skips_startup_update_checks(self):
        output, questions = self.start({}, selection=())
        self.assertNotIn('up to date', output)
        self.assertEqual(questions, 0)

    def test_unchanged_skills_are_reported_without_an_upgrade_prompt(self):
        output, questions = self.start({'changes': [], 'up_to_date': True})
        self.assertIn('NVIDIA skills are up to date.', output)
        self.assertEqual(questions, 0)

    def test_changed_files_and_revision_are_presented_before_asking(self):
        output, questions = self.start({'available': 'a' * 40,
            'changes': [{'skill': 'alpha', 'change': 'updated', 'files': [{'path': 'skills/alpha/api.txt'}]}]})
        self.assertIn('skills/alpha/api.txt', output)
        self.assertIn('a' * 40, output)
        self.assertEqual(questions, 1)


if __name__ == '__main__':
    unittest.main()
