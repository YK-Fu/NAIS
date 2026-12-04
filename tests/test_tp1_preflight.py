import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from nais import tp1
from nais.common import save, load


class PreflightTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.configuration = {'status':'matching', 'hostname':'trdc01.taipei-1.dev'}
        self.config = patch('nais.tp1_ssh.ensure_config', return_value=self.configuration)
        self.config.start()
        self.addCleanup(self.config.stop)

    def test_failure_classification_does_not_expose_authentication_tokens(self):
        cases = [('Permission denied (publickey).', 'authentication_required'),
                 ('Host key verification failed.', 'host_key_required'),
                 ('REMOTE HOST IDENTIFICATION HAS CHANGED!', 'host_key_changed'),
                 ('Could not resolve hostname tp1', 'connection_failed'),
                 ('Connection timed out https://example.cloudflareaccess.com', 'connection_failed')]
        for diagnostic, code in cases:
            result = subprocess.CompletedProcess(['ssh'], 255, '', diagnostic + '\nsecret-url-token')
            with self.subTest(code=code), patch('nais.tp1.subprocess.run', return_value=result):
                with self.assertRaises(tp1.ToolError) as error:
                    tp1.execute(['ssh'])
                self.assertEqual(error.exception.code, code)
                self.assertNotIn('secret-url-token', str(error.exception))

    def test_authentication_timeout_does_not_leak_or_discard_the_handoff(self):
        timeout=subprocess.TimeoutExpired(['ssh'],10,output=b'https://example.cloudflareaccess.com?token=secret')
        with patch('nais.tp1.subprocess.run',side_effect=timeout), self.assertRaises(tp1.ToolError) as error:
            tp1.execute(['ssh'])
        self.assertEqual(error.exception.code,'authentication_required')
        self.assertNotIn('secret',str(error.exception))

    def test_expired_login_returns_a_browser_handoff_once_without_retrying(self):
        with patch('nais.tp1.remote', side_effect=tp1.ToolError('authentication_required','expired')) as remote, \
                patch('nais.tp1.login', return_value={'status':'user_action_required','url':'https://trdc01.taipei-1.dev'}) as browser:
            result = tp1.preflight(self.root,'trdc01.taipei-1.dev','ifu',email='ifu@example.com')
        self.assertEqual(result['status'],'user_action_required')
        remote.assert_called_once()
        browser.assert_called_once_with(self.root,'trdc01.taipei-1.dev','ifu',action='browser',email='ifu@example.com')

    def test_auth_without_email_and_network_errors_do_not_open_browser(self):
        with patch('nais.tp1.remote', side_effect=tp1.ToolError('authentication_required','expired')), \
                patch('nais.tp1.login') as browser:
            self.assertEqual(tp1.preflight(self.root,'tp1','ifu')['status'],'user_action_required')
            browser.assert_not_called()
        for code in ['host_key_changed','host_key_required','connection_failed']:
            with patch('nais.tp1.remote', side_effect=tp1.ToolError(code,'failure')), patch('nais.tp1.login') as browser:
                with self.assertRaises(tp1.ToolError) as error:
                    tp1.preflight(self.root,'tp1','ifu',email='ifu@example.com')
                self.assertEqual(error.exception.code,code)
                browser.assert_not_called()

    def test_login_check_uses_the_shared_preflight(self):
        with patch('nais.tp1.preflight',return_value={'status':'user_action_required'}) as readiness:
            self.assertEqual(tp1.login(self.root,'tp1','ifu',email='ifu@example.com')['status'],'user_action_required')
        readiness.assert_called_once()

    def test_browser_handoff_supports_an_alias_for_the_verified_cluster(self):
        with patch('nais.tp1.platform.system',return_value='Windows'), \
                patch('pathlib.Path.is_file',return_value=True), patch('nais.tp1.subprocess.Popen') as browser:
            result=tp1.login(self.root,'tp1','ifu',action='browser',email='ifu@example.com')
        self.assertEqual(result['status'],'user_action_required')
        self.assertEqual(browser.call_args.args[0][-1],'https://trdc01.taipei-1.dev')
        self.assertNotIn('ifu@example.com',str(browser.call_args))

    def test_upload_stops_before_reserving_a_destination_when_login_is_pending(self):
        source=self.root/'sample.txt'
        source.write_text('sample')
        with patch('nais.tp1.preflight',return_value={'status':'user_action_required'}), patch('nais.tp1.remote') as remote:
            result=tp1.upload(self.root,'tp1','ifu',str(source),'home')
        self.assertEqual(result['status'],'user_action_required')
        remote.assert_not_called()

    def test_editor_stops_before_launch_when_login_is_pending(self):
        with patch('nais.tp1.preflight',return_value={'status':'user_action_required'}), patch('nais.tp1.execute') as execute:
            result=tp1.editor(self.root,'tp1','ifu')
        self.assertEqual(result['status'],'user_action_required')
        execute.assert_not_called()

    def test_submission_does_not_mark_an_attempt_or_run_adapter_before_login(self):
        adapter={'owner':'openresearch','command':['site-adapter']}
        save(self.root/'.nais/tp1.json',{'submission':adapter})
        state={'host':'tp1','username':'ifu','job':{},'adapter':adapter,'status':'prepared'}
        path=self.root/'.nais/tp1-submissions/one.json'
        save(path,state)
        with patch('nais.tp1.preflight',return_value={'status':'user_action_required'}), patch('nais.tp1.execute') as execute:
            result=tp1.submit(self.root,'tp1','ifu','submit','one')
        self.assertEqual(result['status'],'user_action_required')
        self.assertEqual(load(path),state)
        execute.assert_not_called()

    def test_missing_editor_extension_is_reported_and_never_installed(self):
        with patch('nais.tp1.platform.release',return_value='native'), patch('nais.tp1.executable',return_value='code'), \
                patch('nais.tp1.execute',return_value='') as execute, patch('nais.tp1.remote') as remote:
            with self.assertRaises(tp1.ToolError) as error:
                tp1.preflight(self.root,'tp1','ifu',operation='editor')
        self.assertEqual(error.exception.code,'extension_required')
        self.assertEqual(execute.call_args.args[0],['code','--list-extensions'])
        remote.assert_not_called()


if __name__=='__main__':
    unittest.main()
