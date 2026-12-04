from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from nais.common import run,save
from nais import skill_picker


class SkillPickerTests(unittest.TestCase):
    def entries(self):
        return [{'name':'cudf','description':'GPU dataframe processing'},
                {'name':'cugraph','description':'GPU graph analytics'},
                {'name':'nemo','description':'Language models'}]

    def test_case_insensitive_searches_name_and_description(self):
        self.assertEqual([x['name'] for x in skill_picker.search(self.entries(),'GPU GRAPH')],['cugraph'])
        self.assertEqual(len(skill_picker.search(self.entries(),'')),3)

    def test_groups_use_word_prefixes_and_compress_shared_paths(self):
        entries = [{'name': name, 'description': ''} for name in
                   ['nemo-relay-install', 'nemo-relay-debug', 'nemo-gym-run', 'cuda-python', 'cudaq-guide']]
        groups = skill_picker.catalog_groups(entries)
        self.assertEqual([name for name, _ in groups], ['cuda-python', 'cudaq-guide', 'nemo'])
        nested = skill_picker.catalog_groups(groups[-1][1], 'nemo-')
        self.assertEqual([name for name, _ in nested], ['nemo-gym-run', 'nemo-relay'])
        self.assertEqual(skill_picker.catalog_groups(nested[-1][1])[0][0], 'nemo-relay')

    def test_catalog_expand_back_and_select_category(self):
        entries = [{'name': name, 'description': ''} for name in
                   ['nemo-relay-debug', 'nemo-relay-install', 'nemo-gym-run']]
        with patch('builtins.input', side_effect=['1', 'back', '1', '2', 'select']):
            self.assertEqual([e['name'] for e in skill_picker.browse(entries, set(), None)],
                             ['nemo-relay-debug', 'nemo-relay-install'])

    def test_catalog_selections_persist_with_search(self):
        entries = [{'name': name, 'description': ''} for name in ['cuda-python', 'nemo-relay-install', 'nemo-relay-debug']]
        with patch('nais.prompts.menu_backend', return_value=None), patch('builtins.input',
                side_effect=['', '2', 'select', 'all', 'cuda', 'all', '/done']):
            self.assertEqual(skill_picker.pick(entries, []), ['*'])

    def test_catalog_root_back_returns_to_search(self):
        with patch('builtins.input', return_value='back'):
            self.assertEqual(skill_picker.browse(self.entries(), set(), None), [])

    def test_search_selections_accumulate_across_queries(self):
        with patch('nais.prompts.menu_backend',return_value=None), \
                patch('builtins.input',side_effect=['dataframe','1','graph','1','/done']):
            self.assertEqual(skill_picker.pick(self.entries(),[]),['cudf','cugraph'])

    def test_all_clear_cancel_and_empty_selection(self):
        with patch('nais.prompts.menu_backend',return_value=None),patch('builtins.input',return_value='/all'):
            self.assertEqual(skill_picker.pick(self.entries(),[]),['*'])
        with patch('nais.prompts.menu_backend',return_value=None), \
                patch('builtins.input',side_effect=['/clear','/done']):
            self.assertEqual(skill_picker.pick(self.entries(),['cudf']),[])
        with patch('nais.prompts.menu_backend',return_value=None),patch('builtins.input',return_value='/cancel'):
            with self.assertRaises(KeyboardInterrupt):skill_picker.pick(self.entries(),[])

    def test_catalog_reads_pinned_git_blobs_not_worktree(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);repo=root/'.nais/upstream';repo.mkdir(parents=True)
            p=repo/'skills/cudf/SKILL.md';p.parent.mkdir(parents=True)
            p.write_bytes(b'---\nname: cudf\ndescription: >\n  GPU dataframe\n  processing\n---\nBody ignored\n')
            for args in [['init','-q'],['config','user.name','Fixture'],['config','user.email','fixture@example.invalid'],['add','.'],['-c','commit.gpgsign=false','commit','-qm','fixture']]:
                run(['git','-C',repo,*args])
            revision=run(['git','-C',repo,'rev-parse','HEAD'])
            save(root/'.nais/skills.lock',{'revision':revision})
            p.write_text('changed worktree')
            result=skill_picker.catalog_entries(root, revision)
            self.assertEqual(result,[{'name':'cudf','description':'GPU dataframe processing'}])

    def test_latest_catalog_includes_additions_and_deletions_without_installing(self):
        from nais import skills
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary); upstream=root/'remote'; upstream.mkdir()
            for args in [['init','-q'],['config','user.name','Fixture'],['config','user.email','fixture@example.invalid']]:
                run(['git','-C',upstream,*args])
            old=upstream/'skills/removed/SKILL.md';old.parent.mkdir(parents=True);old.write_text('old')
            run(['git','-C',upstream,'add','.']);run(['git','-C',upstream,'-c','commit.gpgsign=false','commit','-qm','old'])
            project=root/'project';(project/'.nais').mkdir(parents=True)
            with patch.object(skills,'SOURCE',str(upstream)):
                first=skills.latest_catalog(project)
                save(project/'.nais/skills.lock',{'revision':first})
                old.unlink()
                new=upstream/'skills/added/SKILL.md';new.parent.mkdir(parents=True);new.write_text('---\ndescription: New GPU skill\n---\n')
                run(['git','-C',upstream,'add','-A']);run(['git','-C',upstream,'-c','commit.gpgsign=false','commit','-qm','new'])
                self.assertEqual(skill_picker.catalog_entries(project),[{'name':'added','description':'New GPU skill'}])
            from nais.common import load
            self.assertEqual(load(project/'.nais/skills.lock')['revision'],first)
            self.assertFalse((project/'.agents').exists())

    def test_network_failure_is_not_a_stale_catalog_success(self):
        with patch('nais.skills.network_git',side_effect=RuntimeError('offline')):
            with self.assertRaisesRegex(RuntimeError,'offline'):
                skill_picker.catalog_entries(Path('.'))


if __name__=='__main__':unittest.main()
