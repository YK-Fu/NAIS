import base64
from contextlib import redirect_stderr
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from nais import browser, tp1, tp1_ssh


class WSLBrowserTests(unittest.TestCase):
    def test_wsl_detection_requires_linux_and_microsoft_kernel(self):
        for system, release, expected in [('Linux', '6.6-microsoft-standard-WSL2', True),
                                         ('Linux', '4.4-Microsoft', True), ('Linux', '6.8-generic', False),
                                         ('Windows', 'microsoft', False), ('Darwin', '24.0', False)]:
            with self.subTest(system=system, release=release), \
                    patch('nais.browser.platform.system', return_value=system), \
                    patch('nais.browser.platform.release', return_value=release):
                self.assertEqual(browser.is_wsl(), expected)

    def test_wsl_uses_windows_default_browser_with_literal_url(self):
        url = "https://example.invalid/login?a=x&value='quoted';%20"
        with patch('nais.browser.is_wsl', return_value=True), \
                patch('nais.browser.shutil.which', return_value='/windows/powershell.exe'), \
                patch('nais.browser.subprocess.run') as run, patch('nais.browser.webbrowser.open') as linux:
            self.assertTrue(browser.open_url(url))
        linux.assert_not_called()
        argv = run.call_args.args[0]
        script = base64.b64decode(argv[-1]).decode('utf-16-le')
        self.assertIn('Start-Process -FilePath', script)
        self.assertIn(url.replace("'", "''"), script)
        self.assertIn('-WindowStyle', argv)
        self.assertNotIn('msedge', script)
        self.assertNotIn('chrome', script)

    def test_missing_interop_never_falls_back_to_linux_browser(self):
        with patch('nais.browser.is_wsl', return_value=True), \
                patch('nais.browser.shutil.which', return_value=None), patch('nais.browser.webbrowser.open') as linux:
            with self.assertRaisesRegex(browser.BrowserError, 'interoperability'):
                browser.open_url('https://example.invalid')
        linux.assert_not_called()

    def test_native_default_browser_behavior_is_preserved(self):
        with patch('nais.browser.is_wsl', return_value=False), patch('nais.browser.webbrowser.open', return_value=True) as native:
            self.assertTrue(browser.open_url('http://127.0.0.1:4791'))
        native.assert_called_once_with('http://127.0.0.1:4791')

    def test_rejects_non_web_urls_and_hides_failed_authentication_urls(self):
        for url in ['file:///tmp/command', 'javascript:alert(1)', 'https://example.invalid\nsecret']:
            with self.subTest(url=url), self.assertRaises(browser.BrowserError):
                browser.open_url(url)
        output = io.StringIO()
        with patch('nais.browser.is_wsl', return_value=True), \
                patch('nais.browser.shutil.which', return_value='/windows/powershell.exe'), \
                patch('nais.browser.subprocess.run', side_effect=subprocess.CalledProcessError(1, ['secret-url'])), redirect_stderr(output):
            self.assertEqual(browser.main(['https://example.invalid/?token=secret']), 1)
        self.assertNotIn('secret', output.getvalue())

    def test_private_opener_is_idempotent_and_preserves_modified_previous_copy(self):
        with tempfile.TemporaryDirectory() as temporary, patch('nais.browser.Path.home', return_value=Path(temporary)), \
                patch('nais.browser.windows_powershell', return_value='/windows/powershell.exe'):
            path = browser.ensure_wsl_opener()
            contents = path.read_bytes()
            self.assertTrue(contents.startswith(b'#!/bin/sh\n'))
            self.assertNotIn(b'\r\n', contents)
            self.assertIn(b'"$@"', contents)
            before = path.stat().st_mtime_ns
            browser.ensure_wsl_opener()
            self.assertEqual(path.stat().st_mtime_ns, before)
            path.write_bytes(b'modified previous opener')
            browser.ensure_wsl_opener()
            backups = list(path.parent.glob('*.backup-*'))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_bytes(), b'modified previous opener')
        with tempfile.TemporaryDirectory() as temporary, patch('nais.browser.Path.home', return_value=Path(temporary)), \
                patch('nais.browser.windows_powershell'), patch.object(sys, 'frozen', True, create=True):
            self.assertIn('__open_browser', browser.ensure_wsl_opener().read_text())

    def test_tp1_browser_handoff_does_not_require_a_linux_gui(self):
        with tempfile.TemporaryDirectory() as temporary, patch('nais.tp1.is_wsl', return_value=True), \
                patch('nais.tp1_ssh.ensure_config', return_value={'hostname': tp1_ssh.DEFAULT_HOST}), \
                patch('nais.tp1.executable', return_value='ssh'), patch('nais.tp1.open_url', return_value=True) as open_url, \
                patch('nais.tp1.subprocess.Popen') as linux:
            result = tp1.login(Path(temporary), 'tp1', 'fixture', action='browser', email='fixture@example.invalid')
        self.assertEqual(result['status'], 'user_action_required')
        open_url.assert_called_once_with('https://trdc01.taipei-1.dev')
        linux.assert_not_called()

    def test_cloudflared_commands_override_xdg_open_for_certificate_and_proxy(self):
        with patch('nais.tp1_ssh.is_wsl', return_value=True), \
                patch('nais.tp1_ssh.ensure_wsl_opener', return_value=Path('/home/a user/nais/browser/xdg-open')):
            block = tp1_ssh.stanza('tp1', 'fixture', tp1_ssh.DEFAULT_HOST, '/usr/bin/cloudflared')
        self.assertEqual(block.count('env PATH='), 2)
        self.assertEqual(block.count(' BROWSER='), 2)
        self.assertIn('access ssh-gen --hostname %h', block)
        self.assertIn('access ssh --hostname %h', block)
        self.assertIn('IdentityFile ~/.cloudflared/', block)
        self.assertNotIn('\\"$PATH', block)


if __name__ == '__main__':
    unittest.main()
