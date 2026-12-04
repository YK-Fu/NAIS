import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from nais import tp1, tp1_mcp, tp1_remote
from nais.common import save, load


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        configuration = patch('nais.tp1_ssh.ensure_config', return_value={
            'status': 'matching', 'hostname': 'trdc01.taipei-1.dev'})
        configuration.start()
        self.addCleanup(configuration.stop)

    def test_mcp_lifecycle_schema_and_errors(self):
        messages = [
            {'id': 0, 'method': 'tools/list'},
            {'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}},
            {'method': 'notifications/initialized'},
            {'id': 2, 'method': 'tools/list'},
            {'id': 3, 'method': 'tools/call', 'params': {'name': 'tp1_login', 'arguments': {'host': '-evil', 'username': 'ifu'}}},
            {'id': 4, 'method': 'tools/call', 'params': {'name': 'tp1_submit', 'arguments': {
                'host': 'tp1', 'username': 'ifu', 'action': 'prepare', 'request_id': 'one', 'job': {}}}},
            {'id': 5, 'method': 'unknown'},
        ]
        incoming = io.StringIO('\n'.join(json.dumps(dict(message, jsonrpc='2.0')) for message in messages))
        outgoing = io.StringIO()
        tp1_mcp.serve(self.root, incoming, outgoing)
        responses = [json.loads(line) for line in outgoing.getvalue().splitlines()]
        self.assertEqual(len(responses), 6)
        self.assertIn('error', responses[0])
        self.assertEqual(responses[1]['result']['protocolVersion'], '2025-06-18')
        self.assertEqual({tool['name'] for tool in responses[2]['result']['tools']}, set(tp1_mcp.TOOLS))
        self.assertTrue(responses[3]['result']['isError'])
        self.assertEqual(responses[4]['result']['structuredContent']['error'], 'invalid_arguments')
        self.assertEqual(responses[5]['error']['code'], -32601)

    def test_actual_stdio_entrypoint(self):
        command = tp1.server_config(self.root)
        messages = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize'},
                    {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                    {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}]
        process = subprocess.run([command['command'], *command['args']], cwd=self.root,
                                 input='\n'.join(map(json.dumps, messages)) + '\n',
                                 capture_output=True, text=True, timeout=15)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(len([json.loads(line) for line in process.stdout.splitlines()]), 2)

    def test_argument_injection_rejected_before_connection(self):
        for host in ['-oProxyCommand=bad', 'x;evil', 'user@host', 'x\nHost evil']:
            with self.subTest(host=host), self.assertRaises(ValueError):
                tp1.target(host, 'ifu')
        with self.assertRaises(ValueError):
            tp1_mcp.call(self.root, 'tp1_editor', {'host': 'tp1', 'username': 'ifu', 'application': 'evil'})
        with self.assertRaises(ValueError):
            tp1_mcp.call(self.root, 'tp1_login', {'host': 'tp1', 'username': 'ifu', 'token': 'secret'})

    def test_launch_preserves_existing_agent_options_and_registers_tools(self):
        from nais.launch import terminal_launch
        cfg = {'switchyard': {'enabled': False}, 'relay': {'enabled': False}}
        with patch('nais.launch.subprocess.call', return_value=0) as launch:
            terminal_launch(self.root, cfg, 'claude')
            argv = launch.call_args.args[0]
            self.assertEqual(argv[:2], ['claude', '--mcp-config'])
            document = json.loads(argv[2])
            self.assertIn('nais_tp1', document['mcpServers'])
            self.assertNotIn('--strict-mcp-config', argv)
        args = tp1.agent_arguments(self.root, 'codex')
        self.assertIn('mcp_servers.nais_tp1.command=', args[1])
        self.assertEqual(tp1.agent_arguments(self.root, 'openclaw'), [])

    def test_failed_process_does_not_return_authentication_url(self):
        fake = subprocess.CompletedProcess(['ssh'], 1, '', 'Visit https://access.example?token=secret')
        with patch('nais.tp1.subprocess.run', return_value=fake), self.assertRaises(tp1.ToolError) as error:
            tp1.execute(['ssh'])
        self.assertNotIn('secret', str(error.exception))

    def identity(self):
        return {'username': 'ifu', 'hostname': 'TP1', 'home': str(self.root), 'shell': '/bin/bash'}

    def test_remote_reservation_never_overwrites(self):
        pwd = SimpleNamespace(getpwuid=lambda _: SimpleNamespace(pw_name='ifu', pw_dir=str(self.root), pw_shell='/bin/bash'))
        data = {'username': 'ifu', 'action': 'reserve_upload', 'destination': 'home',
                'name': 'sample.txt', 'directory': False, 'bytes': 10}
        with patch.dict(sys.modules, {'pwd': pwd}), patch('os.getuid', return_value=1, create=True), \
                patch('os.uname', return_value=SimpleNamespace(nodename='TP1'), create=True):
            result = tp1_remote.operate(data)
            Path(result['destination']).write_text('preserve me')
            with self.assertRaises(FileExistsError):
                tp1_remote.operate(data)
            self.assertEqual(Path(result['destination']).read_text(), 'preserve me')
            with self.assertRaises(ValueError):
                tp1_remote.operate(dict(data, username='other'))

    def test_verified_file_upload_and_incomplete_retry_record(self):
        source = self.root / 'sample.txt'
        source.write_bytes(b'hello\n')
        destination = '/remote/sample.txt'
        def remote(host, username, action, **values):
            if action == 'identity':
                return self.identity()
            if action == 'reserve_upload':
                return {'destination': destination, 'quota': 'unverified'}
            return {'manifest': tp1.manifest(source)}
        with patch('nais.tp1.remote', side_effect=remote), patch('nais.tp1.executable', return_value='sftp'), \
                patch('nais.tp1.shutil.which', return_value=None), patch('nais.tp1.execute') as execute:
            result = tp1.upload(self.root, 'tp1', 'ifu', str(source), 'home')
            self.assertEqual(result['status'], 'verified')
            self.assertEqual(result['files'], 1)
            self.assertEqual(result['bytes'], 6)
            self.assertIn('put ', execute.call_args.kwargs['input'])
            self.assertEqual(load(Path(result['record']))['status'], 'verified')
            self.assertEqual(load(Path(result['record']).with_name('manifest.json')), tp1.manifest(source))
            execute.side_effect = tp1.ToolError('timeout', 'timeout')
            with self.assertRaises(tp1.ToolError) as error:
                tp1.upload(self.root, 'tp1', 'ifu', str(source), 'home')
            self.assertEqual(error.exception.code, 'upload_incomplete')
            self.assertEqual(load(Path(error.exception.details['record']))['status'], 'incomplete')

    def test_upload_rejects_hash_mismatch(self):
        source = self.root / 'sample.txt'
        source.write_text('test')
        def remote(host, username, action, **values):
            return {'destination': '/remote/sample.txt', 'quota': 'unknown', 'manifest': {}}
        with patch('nais.tp1.remote', side_effect=remote), patch('nais.tp1.executable', return_value='sftp'), \
                patch('nais.tp1.shutil.which', return_value=None), patch('nais.tp1.execute'), self.assertRaises(tp1.ToolError):
            tp1.upload(self.root, 'tp1', 'ifu', str(source), 'home')

    def test_editor_launch_encodes_shell_characters_and_reports_limits(self):
        folder = '/home/ifu/my folder & $(command)'
        with patch('nais.tp1.platform.release', return_value='native-test-host'), \
                patch.dict(os.environ, {'DISPLAY': ':fixture'}), \
                patch('nais.tp1.executable', return_value='code'), \
                patch('nais.tp1.remote', return_value=dict(self.identity(), folder=folder)), \
                patch('nais.tp1.execute', side_effect=['ms-vscode-remote.remote-ssh\n', '']) as execute:
            result = tp1.editor(self.root, 'tp1', 'ifu')
            self.assertEqual(result['folder'], folder)
            self.assertFalse(result['editor_ui_verified'])
            uri = execute.call_args.args[0][-1]
            self.assertNotIn(' ', uri)
            self.assertNotIn('&', uri)
            self.assertNotIn('$', uri)

    def test_wsl_editor_requires_windows_ui_handoff(self):
        with patch('nais.tp1.platform.release', return_value='5.15-microsoft-standard-WSL2'), \
                self.assertRaises(tp1.ToolError) as error:
            tp1.editor(self.root, 'tp1', 'ifu')
        self.assertEqual(error.exception.code, 'ui_handoff_required')

    def adapter(self):
        save(self.root / '.nais/tp1.json', {'submission': {'owner': 'openresearch', 'command': ['site-adapter']}})
        return {'partition': 'assigned', 'nodes': 1, 'gpus': 1, 'wall_time_minutes': 10,
                'total_budget_minutes': 10, 'workload': 'owner-supplied-workload'}

    def test_submission_ambiguous_outcome_cannot_duplicate(self):
        job = self.adapter()
        with patch('nais.tp1.remote', return_value=self.identity()), patch('nais.tp1.execute') as execute:
            execute.return_value = json.dumps({'ready': True, 'summary': 'assigned plan, 10 minute total budget'})
            tp1.submit(self.root, 'tp1', 'ifu', 'prepare', 'one', job, backend='openresearch')
            execute.side_effect = tp1.ToolError('timeout', 'timeout')
            with self.assertRaises(tp1.ToolError):
                tp1.submit(self.root, 'tp1', 'ifu', 'submit', 'one')
            self.assertEqual(load(self.root / '.nais/tp1-submissions/one.json')['status'], 'ambiguous')
            execute.reset_mock()
            with self.assertRaises(tp1.ToolError):
                tp1.submit(self.root, 'tp1', 'ifu', 'submit', 'one')
            execute.assert_not_called()
            execute.side_effect = None
            execute.return_value = json.dumps({'job_id': '123', 'scheduler_state': 'PENDING'})
            self.assertEqual(tp1.submit(self.root, 'tp1', 'ifu', 'status', 'one')['result']['job_id'], '123')

    def test_status_does_not_replace_the_reviewed_submission_plan(self):
        job = self.adapter()
        plan = {'ready': True, 'summary': 'assigned 10-minute job', 'plan_reference': 'approved-plan'}
        with patch('nais.tp1.remote', return_value=self.identity()), patch('nais.tp1.execute') as execute:
            execute.return_value = json.dumps(plan)
            tp1.submit(self.root, 'tp1', 'ifu', 'prepare', 'one', job, backend='openresearch')
            execute.return_value = json.dumps({'scheduler_state': 'NOT_SUBMITTED'})
            tp1.submit(self.root, 'tp1', 'ifu', 'status', 'one')
            execute.return_value = json.dumps({'job_id': '123', 'scheduler_state': 'PENDING'})
            tp1.submit(self.root, 'tp1', 'ifu', 'submit', 'one')
            payload = json.loads(execute.call_args.kwargs['input'])
            self.assertEqual(payload['previous'], plan)

    def test_submission_finite_budget_and_workflow_owner(self):
        job = self.adapter()
        with self.assertRaises(ValueError):
            tp1.submit(self.root, 'tp1', 'ifu', 'prepare', 'one', dict(job, wall_time_minutes=20), backend='openresearch')
        save(self.root / '.nais/tp1.json', {'submission': {'owner': 'slurm', 'command': ['site-adapter']}})
        (self.root / '.nais/openresearch-cli.lock').write_text('123')
        with self.assertRaises(tp1.ToolError) as error:
            tp1.submit(self.root, 'tp1', 'ifu', 'prepare', 'one', job, backend='openresearch')
        self.assertEqual(error.exception.code, 'workflow_owner')

    def test_symlink_source_is_rejected_without_following_external_data(self):
        source = self.root / 'directory'
        source.mkdir()
        external = self.root / 'external.txt'
        external.write_text('outside the selected source')
        try:
            (source / 'link').symlink_to(external)
        except OSError:
            self.skipTest('This Windows account cannot create symlinks.')
        with self.assertRaises(ValueError):
            tp1.manifest(source)


if __name__ == '__main__':
    unittest.main()
