"""Offline host checks; browser/editor/cluster actions use mocks, not live services."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nais import browser, gui, skills, tp1, tp1_mcp, tp1_slurm, tp1_ssh
from nais import launch
from nais.skill_picker import search as search_skills
from types import SimpleNamespace
from nais.common import load, run, save


class PortabilityChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='NAIS portability ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.identity = {'username': 'fixture', 'home': '/remote/home/fixture', 'hostname': 'fixture-host'}

    def test_readonly_environment_tool(self):
        project = self.root / 'unconfigured'
        result = tp1_mcp.call(project, 'nais_environment', {})
        self.assertFalse(project.exists())
        self.assertIn('os', result['host'])
        self.assertFalse(result['gui']['verified'])
        self.assertFalse(result['scheduler']['allocation_verified'])

    def test_switchyard_auto_selects_cli_without_prompt(self):
        cfg = {'manager': 'openresearch', 'agent_location': 'local',
               'relay': {'enabled': True}, 'switchyard': {'enabled': True}}
        with patch('nais.setup.ask') as ask, patch('sys.stdin.isatty', return_value=False):
            self.assertEqual(launch.choose_ui(cfg, 'codex'), 'cli')
        ask.assert_not_called()
        with self.assertRaises(RuntimeError):
            launch.choose_ui(cfg, 'codex', 'browser')

    def test_skill_catalog_keyword_search(self):
        entries = [{'name': 'cudf', 'description': 'GPU dataframe processing'},
                   {'name': 'cugraph', 'description': 'GPU graph analytics'}]
        self.assertEqual(search_skills(entries, 'DATAFRAME gpu'), [entries[0]])
        self.assertEqual(search_skills(entries, ''), entries)

    def test_json_cli_and_native_mcp_stdio(self):
        configuration = tp1.server_config(self.root)
        command = [configuration['command'], *configuration['args']]
        messages = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize'},
                    {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                    {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}]
        result = subprocess.run(command, cwd=self.root, input='\n'.join(map(json.dumps, messages)) + '\n',
                                text=True, encoding='utf-8', capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        tools = json.loads(result.stdout.splitlines()[-1])['result']['tools']
        self.assertEqual({tool['name'] for tool in tools}, set(tp1_mcp.TOOLS))
        result = subprocess.run([sys.executable, str(ROOT / 'nais/tp1_server.py'), '--project', str(self.root), 'tp1', 'tools'],
                                capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({tool['name'] for tool in json.loads(result.stdout)}, set(tp1_mcp.TOOLS))

    def test_native_ssh_config_and_backups(self):
        config = self.root / '.ssh/config'
        with patch('nais.tp1_ssh.cloudflared_path', return_value='/fixture/cloudflared'), \
                patch('nais.tp1_ssh.is_wsl', return_value=False), \
                patch('nais.tp1.executable', return_value='ssh'):
            first = tp1_ssh.ensure_config('tp1', 'fixture', path=config)
            original = config.read_bytes()
            self.assertEqual(first['status'], 'created')
            self.assertEqual(tp1_ssh.ensure_config('tp1', 'fixture', path=config)['status'], 'matching')
            result = tp1_ssh.ensure_config('tp1', 'other', path=config)
        self.assertEqual(Path(result['backup']).read_bytes(), original)
        if os.name != 'nt':
            self.assertEqual(config.stat().st_mode & 0o777, 0o600)

    def test_macos_application_bundles_without_path_cli(self):
        for name, application in [('code', 'Visual Studio Code.app'), ('cursor', 'Cursor.app')]:
            for root in [Path('/Applications'), Path.home() / 'Applications']:
                candidate = root / application / 'Contents/Resources/app/bin' / name
                with self.subTest(name=name, root=str(root)), patch('nais.tp1.platform.system', return_value='Darwin'), \
                        patch('nais.tp1.shutil.which', return_value=None), \
                        patch.object(Path, 'is_file', autospec=True, side_effect=lambda path: path == candidate):
                    self.assertEqual(tp1.executable(name), str(candidate))

    def test_browser_handoff_dispatch(self):
        for system in ['Windows', 'Darwin', 'Linux']:
            with self.subTest(system=system), ExitStack() as stack:
                stack.enter_context(patch('nais.tp1.platform.system', return_value=system))
                stack.enter_context(patch('nais.tp1.is_wsl', return_value=False))
                stack.enter_context(patch('nais.tp1_ssh.ensure_config', return_value={'hostname': tp1_ssh.DEFAULT_HOST}))
                stack.enter_context(patch('nais.tp1.executable', return_value='ssh'))
                stack.enter_context(patch.object(Path, 'is_file', return_value=True))
                stack.enter_context(patch.object(Path, 'is_dir', return_value=True))
                stack.enter_context(patch('nais.tp1.shutil.which', return_value='/fixture/google-chrome'))
                stack.enter_context(patch.dict(os.environ, {'DISPLAY': ':fixture'}))
                execute = stack.enter_context(patch('nais.tp1.execute'))
                popen = stack.enter_context(patch('nais.tp1.subprocess.Popen'))
                result = tp1.login(self.root, 'tp1', 'fixture', action='browser', email='fixture@example.invalid')
                self.assertEqual(result['status'], 'user_action_required')
                arguments = execute.call_args.args[0] if system == 'Darwin' else popen.call_args.args[0]
                self.assertEqual(arguments[-1], 'https://trdc01.taipei-1.dev')
                self.assertNotIn('fixture@example.invalid', str(arguments))

    def test_headless_browser_requires_ui_handoff(self):
        with patch('nais.tp1.platform.system', return_value='Linux'), \
                patch('nais.tp1.is_wsl', return_value=False), \
                patch('nais.tp1_ssh.ensure_config', return_value={'hostname': tp1_ssh.DEFAULT_HOST}), \
                patch('nais.tp1.executable', return_value='ssh'), \
                patch('nais.tp1.shutil.which', return_value='/fixture/google-chrome'), \
                patch.dict(os.environ, {}, clear=True), self.assertRaises(tp1.ToolError) as error:
            tp1.login(self.root, 'tp1', 'fixture', action='browser', email='fixture@example.invalid')
        self.assertEqual(error.exception.code, 'ui_handoff_required')

    def test_editor_uses_new_window_and_preserves_remote_path(self):
        for application in ['vscode', 'cursor']:
            with self.subTest(application=application), patch('nais.tp1.preflight', return_value={
                    'status': 'ready', 'tools': {'editor': '/fixture/editor'}, 'ssh_config': {}}), \
                    patch.dict(os.environ, {'DISPLAY': ':fixture'}), \
                    patch('nais.tp1.remote', return_value={'folder': '/remote/a folder & [file]'}), \
                    patch('nais.tp1.execute') as execute:
                result = tp1.editor(self.root, 'tp1', 'fixture', application=application)
                argv = execute.call_args.args[0]
                self.assertIn('--new-window', argv)
                self.assertIn('%20', argv[-1])
                self.assertFalse(result['editor_ui_verified'])

    def test_headless_editor_reports_handoff_without_launching(self):
        with patch('nais.tp1.preflight', return_value={'status': 'ready'}), \
                patch('nais.tp1.platform.system', return_value='Linux'), \
                patch.dict(os.environ, {}, clear=True), patch('nais.tp1.execute') as execute, \
                self.assertRaises(tp1.ToolError) as error:
            tp1.editor(self.root, 'tp1', 'fixture')
        self.assertEqual(error.exception.code, 'ui_handoff_required')
        execute.assert_not_called()

    def test_wsl_editor_requires_native_ui(self):
        with patch('nais.tp1.platform.release', return_value='6.6-microsoft-standard-WSL2'), \
                self.assertRaises(tp1.ToolError) as error:
            tp1.preflight(self.root, 'tp1', 'fixture', operation='editor')
        self.assertEqual(error.exception.code, 'ui_handoff_required')

    def test_wsl_browser_uses_windows_default_not_linux_gui(self):
        with patch('nais.browser.is_wsl', return_value=True), \
                patch('nais.browser.windows_powershell', return_value='/windows/powershell.exe'), \
                patch('nais.browser.subprocess.run') as run, patch('nais.browser.webbrowser.open') as linux:
            self.assertTrue(browser.open_url('https://example.invalid/?a=1&b=2'))
        self.assertIn('-EncodedCommand', run.call_args.args[0])
        linux.assert_not_called()

    def test_wsl_cloudflared_routes_both_browser_prompts(self):
        with patch('nais.tp1_ssh.is_wsl', return_value=True), \
                patch('nais.tp1_ssh.ensure_wsl_opener', return_value=Path('/fixture/browser/xdg-open')):
            text = tp1_ssh.stanza('tp1', 'fixture', tp1_ssh.DEFAULT_HOST, '/usr/bin/cloudflared')
        self.assertEqual(text.count('env PATH='), 2)
        self.assertEqual(text.count(' BROWSER='), 2)
        self.assertNotIn('\\"$PATH', text)

    def test_rsync_capabilities_and_sftp_fallback(self):
        for system, help_text, method, flag in [
                ('Windows', '--secluded-args', 'sftp', None),
                ('Darwin', 'old rsync without protected arguments', 'sftp', None),
                ('Darwin', '--protect-args', 'rsync', '--protect-args'),
                ('Linux', '--secluded-args', 'rsync', '--secluded-args')]:
            with self.subTest(system=system, help=help_text), \
                    patch('nais.tp1.platform.system', return_value=system), \
                    patch('nais.tp1_ssh.ensure_config', return_value={}), \
                    patch('nais.tp1.shutil.which', return_value='/fixture/rsync'), \
                    patch('nais.tp1.executable', side_effect=lambda name: '/fixture/' + name), \
                    patch('nais.tp1.execute', return_value=help_text), \
                    patch('nais.tp1.remote', return_value=self.identity):
                result = tp1.preflight(self.root, 'tp1', 'fixture', operation='upload')
                self.assertEqual(list(result['tools']), [method])
                self.assertEqual(result.get('rsync_arguments'), [flag] if flag else None)

    def test_sftp_literal_file_name_and_remote_directory(self):
        source = self.root / 'sample [1] ü.txt'
        source.write_bytes(b'portable transfer\n')
        expected = tp1.manifest(source)
        with patch('nais.tp1.preflight', return_value={'status': 'ready', 'tools': {'sftp': 'sftp'}, 'ssh_config': {}}), \
                patch('nais.tp1.remote', side_effect=[{'destination': '/remote/sample [1] ü.txt', 'quota': 'unknown'}, {'manifest': expected}]), \
                patch('nais.tp1.execute') as execute:
            self.assertEqual(tp1.upload(self.root, 'tp1', 'fixture', str(source), 'home')['status'], 'verified')
            escaped = '\\\\[1\\\\]' if os.name != 'nt' else '[1]'
            self.assertIn(escaped, execute.call_args.kwargs['input'])
        directory = self.root / 'directory'
        directory.mkdir()
        with patch('nais.tp1.preflight', return_value={'status': 'ready', 'tools': {'sftp': 'sftp'}, 'ssh_config': {}}), \
                patch('nais.tp1.remote', side_effect=[{'destination': '/remote/parent/directory', 'quota': 'unknown'}, {'manifest': {}}]), \
                patch('nais.tp1.execute') as execute:
            tp1.upload(self.root, 'tp1', 'fixture', str(directory), 'home')
            self.assertTrue(execute.call_args.kwargs['input'].endswith('"/remote/parent"\n'))

    def test_native_submission_client_lifecycle(self):
        source = self.root / 'diagnostic.sh'
        source.write_bytes(b'#!/bin/bash\nprintf "diagnostic\\n"\n')
        request = {'project': self.root, 'host': 'tp1', 'username': 'fixture', 'request_id': 'portable-native'}
        job = {'script': str(source), 'nodes': 1, 'gpus': 0, 'wall_time_minutes': 1, 'total_budget_minutes': 1}
        def remote(host, username, action, **values):
            if action == 'prepare':
                return {'plan_sha256': 'fixture-plan'}
            if action == 'logs':
                return {'remote_directory': '/remote/request', 'slurm.out': {'tail': 'diagnostic'}}
            return {'job_id': '123', 'state': 'RUNNING', 'cancel_requested': action == 'cancel'}
        with patch('nais.tp1.executable', return_value='ssh'), \
                patch('nais.tp1.preflight', return_value={'status': 'ready', 'ssh_config': {}}), \
                patch('nais.tp1_slurm.call_remote', side_effect=remote):
            tp1.submit(**request, action='prepare', job=job)
            self.assertEqual(tp1.submit(**request, action='submit')['backend'], 'native')
            self.assertEqual(tp1.submit(**request, action='status')['result']['job_id'], '123')
            self.assertEqual(tp1.submit(**request, action='logs')['result']['slurm.out']['tail'], 'diagnostic')
            self.assertTrue(tp1.submit(**request, action='cancel')['result']['cancel_requested'])
            with self.assertRaises(tp1.ToolError):
                tp1.submit(**request, action='submit')

    def test_terminal_agent_registration(self):
        self.assertIn('mcp_servers.nais_tp1.command=', tp1.agent_arguments(self.root, 'codex')[1])
        self.assertIn('nais_tp1', json.loads(tp1.agent_arguments(self.root, 'claude')[1])['mcpServers'])
        self.assertEqual(tp1.agent_arguments(self.root, 'openclaw'), [])

    def test_claude_desktop_project_handoff(self):
        with patch('nais.gui.shutil.which', return_value='claude'), \
                patch('nais.gui.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout='--desktop')), \
                patch('nais.gui.subprocess.call', return_value=0) as call:
            gui.claude_desktop(self.root)
        call.assert_called_once_with(['claude', '--desktop'], cwd=self.root)

    def test_openclaw_preserves_native_private_browser_handoff(self):
        with patch('nais.gui.shutil.which', return_value='openclaw'), \
                patch('nais.gui.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout='{"browserUrl":"http://127.0.0.1/#fixture"}')), \
                patch('nais.gui.subprocess.call', return_value=0) as call:
            gui.openclaw_dashboard(self.root)
        call.assert_called_once_with(['openclaw', 'dashboard'], cwd=self.root)

    def test_git_update_check_without_worktree_hashing(self):
        if not shutil.which('git'):
            self.skipTest('Git unavailable')
        source = self.root / 'catalog'
        skill = source / 'skills/fixture/SKILL.md'
        skill.parent.mkdir(parents=True)
        skill.write_text('initial', encoding='utf-8')
        def git(*args):
            return run(['git', '-C', source, *args])
        git('init', '-q')
        git('config', 'user.email', 'fixture@example.invalid')
        git('config', 'user.name', 'Portability')
        git('add', '.')
        git('-c', 'commit.gpgsign=false', 'commit', '-qm', 'Initial fixture')
        installed = {'revision': git('rev-parse', 'HEAD'), 'selection': ['*'],
                     'managed': {'.agents/skills/fixture': 'fixture-digest'}}
        save(self.root / '.nais/skills.lock', installed)
        with patch('nais.skills.SOURCE', str(source)), \
                patch('nais.skills.digest', side_effect=AssertionError('No hashing on check')), \
                patch('nais.skills.checkout', side_effect=AssertionError('No checkout on check')):
            self.assertTrue(skills.check(self.root, {'skills': ['*']}, force=True)['up_to_date'])
            skill.write_text('updated', encoding='utf-8')
            git('add', '.')
            git('-c', 'commit.gpgsign=false', 'commit', '-qm', 'Update fixture')
            result = skills.check(self.root, {'skills': ['*']}, force=True)
        self.assertEqual(result['changes'][0]['change'], 'updated')
        self.assertEqual(load(self.root / '.nais/skills.lock'), installed)


if __name__ == '__main__':
    print('Native runner:', sys.platform, sys.version.split()[0], flush=True)
    print('External browser/editor/cluster actions are mocked; this does not prove live service readiness.', flush=True)
    unittest.main(verbosity=2)
