from pathlib import Path
import unittest
from unittest.mock import patch
from nais import launch


class LaunchSelectionTests(unittest.TestCase):
    def config(self,manager='standalone',switchyard=True,relay=False):
        return {'agent_location':'local','hosts':['codex'],'manager':manager,
                'switchyard':{'enabled':switchyard},'relay':{'enabled':relay}}

    def test_switchyard_never_offers_gui_in_any_manager(self):
        for manager in ['standalone','openresearch']:
            for relay in [False,True]:
                self.assertEqual(launch.available_uis(self.config(manager,relay=relay),'codex'),['cli'])

    def test_single_interface_skips_prompt_even_without_tty(self):
        with patch('sys.stdin.isatty',return_value=False), \
                patch('nais.setup.ask') as ask:
            self.assertEqual(launch.choose_ui(self.config(),'codex'),'cli')
        ask.assert_not_called()

    def test_explicit_gui_is_rejected_rather_than_silently_changed(self):
        for ui in ['desktop','browser']:
            with self.subTest(ui=ui), self.assertRaises(RuntimeError):
                launch.choose_ui(self.config('openresearch'),'codex',ui)
            with self.assertRaises(RuntimeError):
                launch.launch_selected(Path.cwd(),self.config('openresearch'),ui,'codex')

    def test_one_agent_and_interface_dispatch_without_any_questions(self):
        with patch('nais.setup.ask') as ask, patch('nais.launch.launch_selected',return_value=0) as dispatch, \
                patch('nais.usage.usage_session'):
            self.assertEqual(launch.launch(Path.cwd(),self.config()),0)
        ask.assert_not_called()
        self.assertEqual(dispatch.call_args.args[2:],('cli','codex'))

    def test_multiple_interfaces_still_prompt(self):
        with patch('nais.launch.platform.system',return_value='Windows'), \
                patch('sys.stdin.isatty',return_value=True), patch('nais.setup.ask',return_value='desktop') as ask:
            self.assertEqual(launch.choose_ui(self.config(switchyard=False),'codex'),'desktop')
        ask.assert_called_once()

    def test_relay_only_openresearch_browser_remains_available(self):
        self.assertEqual(launch.available_uis(self.config('openresearch',switchyard=False,relay=True),'codex'),['cli','browser'])


if __name__=='__main__':unittest.main()
