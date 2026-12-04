from pathlib import Path
import json
import base64
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from nais import tp1, tp1_ssh


class SSHConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.path = self.root / '.ssh/config'
        self.client = patch('nais.tp1_ssh.cloudflared_path', return_value='/usr/bin/cloudflared')
        self.client.start()
        self.addCleanup(self.client.stop)
        native = patch('nais.tp1_ssh.is_wsl', return_value=False)
        native.start()
        self.addCleanup(native.stop)

    def ensure(self, username='ifu', host=tp1_ssh.DEFAULT_HOST, hostname=None):
        return tp1_ssh.ensure_config(host, username, hostname, path=self.path)

    def write(self, content):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(content.encode())

    def test_clean_machine_creates_idempotent_native_config(self):
        result = self.ensure()
        first = self.path.read_bytes()
        first_time = self.path.stat().st_mtime_ns
        self.assertEqual(result['status'], 'created')
        self.assertIn(b'User ifu\n', first)
        self.assertIn(b'IdentityFile ~/.cloudflared/%h-cf_key', first)
        self.assertEqual(self.ensure()['status'], 'matching')
        self.assertEqual(self.path.read_bytes(), first)
        self.assertEqual(self.path.stat().st_mtime_ns, first_time)
        self.assertEqual(list(self.path.parent.glob('*backup*')), [])
        if os.name != 'nt':
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_updates_wrong_host_and_account_backs_up_original_bytes(self):
        unrelated = '# Keep this exactly\r\nHost work\r\n  User developer\r\n  Port 2200\r\n'
        original = unrelated + '\r\nHost trdc01.taipei-1.dev\r\n  HostName wrong.invalid\r\n  User old\r\n'
        self.write(original)
        result = self.ensure()
        updated = self.path.read_bytes().decode()
        self.assertIn(unrelated, updated)
        self.assertNotIn('wrong.invalid', updated)
        self.assertNotIn('User old', updated)
        self.assertEqual(Path(result['backup']).read_bytes(), original.encode())
        self.ensure('newuser')
        self.assertIn('User newuser', self.path.read_text())
        self.assertNotIn('User ifu', self.path.read_text())
        self.assertEqual(self.path.read_text().count('# NAIS TP-1 BEGIN'), 1)

    def test_shared_host_and_match_entries_preserve_other_targets(self):
        self.write('Host trdc01.taipei-1.dev other\n  User old\n  Port 2222\n'
                   'Match host trdc01.taipei-1.dev,other exec "echo old"\n  ProxyCommand old-proxy\n'
                   'Match all\n  ServerAliveInterval 30\n')
        self.ensure()
        updated = self.path.read_text()
        self.assertIn('Host other\n  User old\n  Port 2222\n', updated)
        self.assertIn('Match host other exec "echo old"\n  ProxyCommand old-proxy\n', updated)
        self.assertIn('Match all\n  ServerAliveInterval 30\n', updated)
        self.assertEqual(self.ensure()['status'], 'matching')

    def test_unrelated_alias_is_not_silently_remapped(self):
        original = 'Host work\n HostName work.example.org\n User developer\n'
        self.write(original)
        with self.assertRaises(tp1.ToolError) as error:
            self.ensure(host='work')
        self.assertEqual(error.exception.code, 'host_conflict')
        self.assertEqual(self.path.read_text(), original)
        self.ensure(host='work', hostname=tp1_ssh.DEFAULT_HOST)
        self.assertIn('HostName trdc01.taipei-1.dev', self.path.read_text())

    def test_new_alias_defaults_to_documented_cluster(self):
        self.assertEqual(self.ensure(host='tp1')['hostname'], tp1_ssh.DEFAULT_HOST)
        self.assertEqual(self.ensure(host='tp1')['status'], 'matching')

    def test_invalid_hostname_cannot_change_the_existing_file(self):
        self.write('Host personal\n  User personal\n')
        original = self.path.read_bytes()
        for hostname in ['https://example.com', '-oProxyCommand=evil', 'host;command', 'host\nUser other']:
            with self.subTest(hostname=hostname), self.assertRaises(ValueError):
                self.ensure(hostname=hostname)
            self.assertEqual(self.path.read_bytes(), original)

    def test_missing_client_and_busy_config_leave_file_unchanged(self):
        self.write('Host personal\n User personal\n')
        original = self.path.read_bytes()
        with patch('nais.tp1_ssh.cloudflared_path', side_effect=tp1.ToolError('missing_client', 'missing')):
            with self.assertRaises(tp1.ToolError):
                self.ensure()
        self.assertEqual(self.path.read_bytes(), original)
        self.path.with_name('config.nais-lock').touch()
        with self.assertRaises(tp1.ToolError) as error:
            self.ensure()
        self.assertEqual(error.exception.code, 'config_busy')
        self.assertEqual(self.path.read_bytes(), original)

    def test_public_configure_action_needs_no_cluster_connection(self):
        with patch('nais.tp1_ssh.Path.home', return_value=self.root), patch('nais.tp1.remote') as remote:
            result = tp1.login(self.root, 'tp1', 'ifu', action='configure')
        remote.assert_not_called()
        self.assertEqual(result['ssh_config']['status'], 'created')

    def test_remote_operations_ensure_config_before_connecting(self):
        response = 'NAIS_TP1_JSON=' + json.dumps({'ok': True, 'result': {'username': 'ifu'}})
        events = []
        with patch('nais.tp1_ssh.ensure_config', side_effect=lambda *args: events.append('config') or {'status':'matching'}), \
                patch('nais.tp1.execute', side_effect=lambda *args, **kwargs: events.append('ssh') or response):
            result = tp1.remote('trdc01.taipei-1.dev', 'ifu', 'identity')
        self.assertEqual(events, ['config', 'ssh'])
        self.assertEqual(result['ssh_config']['status'], 'matching')

    def test_generated_block_has_correct_effective_openssh_values(self):
        # Substitute a local no-op for certificate generation; ssh -G never connects.
        ssh = shutil.which('ssh')
        if not ssh:
            self.skipTest('OpenSSH unavailable')
        self.ensure()
        text = self.path.read_text()
        import re
        text = re.sub(r'exec ".*"', 'exec "' + ('exit /b 0' if os.name == 'nt' else 'true') + '"', text)
        self.path.write_text(text)
        result = subprocess.run([ssh, '-G', '-F', str(self.path), tp1_ssh.DEFAULT_HOST],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        effective = result.stdout
        self.assertIn('user ifu\n', effective)
        self.assertIn('hostname trdc01.taipei-1.dev\n', effective)
        self.assertIn('proxycommand ', effective)
        self.assertIn('access ssh --hostname %h', effective)
        self.assertIn('certificatefile ', effective)

    def test_windows_spaced_cloudflared_path_avoids_nested_match_quotes(self):
        client = 'C:/Program Files (x86)/cloudflared/cloudflared.exe'
        with patch('nais.tp1_ssh.os.name', 'nt'), \
                patch('nais.tp1_ssh.executable', return_value='C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'):
            block = tp1_ssh.stanza('tp1', 'ifu', tp1_ssh.DEFAULT_HOST, client)
        match_line = next(line for line in block.splitlines() if line.startswith('Match '))
        self.assertNotIn('\\"', match_line)
        encoded = match_line.split('-EncodedCommand ', 1)[1].rstrip('"')
        script = base64.b64decode(encoded).decode('utf-16-le')
        self.assertIn(client, script)
        self.assertIn(tp1_ssh.DEFAULT_HOST, script)
        self.assertIn('ProxyCommand "' + client + '" access ssh', block)


if __name__ == '__main__':
    unittest.main()
