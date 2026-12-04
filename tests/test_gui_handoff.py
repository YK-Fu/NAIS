import io
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from nais import gui, launch


class GuiHandoffTests(unittest.TestCase):
    def test_claude_uses_supported_desktop_flag_and_project_cwd(self):
        with patch('nais.gui.shutil.which',return_value='claude'), \
                patch('nais.gui.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout='--desktop')), \
                patch('nais.gui.subprocess.call',return_value=0) as call:
            self.assertEqual(gui.claude_desktop(Path.cwd()),0)
        call.assert_called_once_with(['claude','--desktop'],cwd=Path.cwd())

    def test_missing_apps_are_reported_without_subprocesses(self):
        with patch('nais.gui.shutil.which',return_value=None), patch('nais.gui.subprocess.run') as run:
            for operation in [gui.claude_desktop,gui.openclaw_dashboard]:
                with self.assertRaises(RuntimeError): operation(Path.cwd())
        run.assert_not_called()

    def test_old_claude_does_not_start_terminal_instead(self):
        with patch('nais.gui.shutil.which',return_value='claude'), \
                patch('nais.gui.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout='old help')), \
                patch('nais.gui.subprocess.call') as call:
            with self.assertRaises(RuntimeError): gui.claude_desktop(Path.cwd())
        call.assert_not_called()

    def test_dashboard_checks_readiness_then_uses_native_private_handoff(self):
        output=io.StringIO()
        with patch('nais.gui.shutil.which',return_value='openclaw'), \
                patch('nais.gui.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout='{"browserUrl":"http://localhost/#secret"}')), \
                patch('nais.gui.subprocess.call',return_value=0) as call, redirect_stdout(output):
            self.assertEqual(gui.openclaw_dashboard(Path.cwd()),0)
        call.assert_called_once_with(['openclaw','dashboard'],cwd=Path.cwd())
        self.assertNotIn('secret',output.getvalue())

    def test_gateway_failure_does_not_open_browser_or_echo_credentials(self):
        with patch('nais.gui.shutil.which',return_value='openclaw'), \
                patch('nais.gui.subprocess.run',return_value=SimpleNamespace(returncode=1,stdout='secret',stderr='secret')), \
                patch('nais.gui.subprocess.call') as call:
            with self.assertRaises(RuntimeError) as error: gui.openclaw_dashboard(Path.cwd())
        self.assertNotIn('secret',str(error.exception))
        call.assert_not_called()

    def test_dashboard_does_not_record_a_terminal_session(self):
        cfg={'hosts':['openclaw'],'agent_location':'local','manager':'standalone',
             'relay':{'enabled':False},'switchyard':{'enabled':False}}
        with patch('nais.launch.choose_ui',return_value='browser'), \
                patch('nais.launch.launch_selected',return_value=0), patch('nais.usage.usage_session') as usage:
            launch.launch(Path.cwd(),cfg,host='openclaw')
        usage.assert_not_called()


if __name__=='__main__': unittest.main()
