from contextlib import contextmanager
from pathlib import Path
import unittest
from unittest.mock import patch
from nais import launch


class LaunchUsageTests(unittest.TestCase):
    def config(self):
        return {'agent_location':'local','hosts':['codex'],'manager':'standalone',
                'relay':{'enabled':False},'switchyard':{'enabled':False}}

    def test_interactively_selected_desktop_does_not_record_a_terminal_session(self):
        with patch('nais.launch.choose_ui',return_value='desktop') as choose, \
                patch('nais.launch.launch_selected',return_value=0) as dispatch, \
                patch('nais.usage.usage_session') as usage:
            self.assertEqual(launch.launch(Path.cwd(),self.config()),0)
        choose.assert_called_once()
        dispatch.assert_called_once()
        usage.assert_not_called()

    def test_cli_still_has_usage_tracking(self):
        with patch('nais.launch.choose_ui',return_value='cli'), \
                patch('nais.launch.launch_selected',return_value=0), \
                patch('nais.usage.usage_session') as usage:
            launch.launch(Path.cwd(),self.config())
        usage.assert_called_once()

    def test_desktop_failure_is_returned_without_success_message(self):
        with patch('nais.launch.platform.system',return_value='Windows'), \
                patch('nais.codex_models.windows_desktop_command',return_value=['desktop','--open-project','fixture']), \
                patch('nais.launch.subprocess.call',return_value=1), patch('builtins.print') as output:
            self.assertEqual(launch.launch_selected(Path.cwd(),self.config(),'desktop','codex'),1)
        output.assert_not_called()


if __name__=='__main__':
    unittest.main()
