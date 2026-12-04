import os
import sys
import unittest
from unittest.mock import patch
from nais import prompts


class MenuDetectionTests(unittest.TestCase):
    def backend(self, system, term='dumb', plain='0', tty=True):
        with patch('nais.prompts.os.name', system), patch.dict(os.environ, {'TERM': term, 'NAIS_PLAIN_PROMPTS': plain}), \
                patch.object(sys.stdin, 'isatty', return_value=tty), patch.object(sys.stdout, 'isatty', return_value=tty), \
                patch.dict(sys.modules, {'questionary': 'fixture-backend'}):
            return prompts.menu_backend()

    def test_windows_native_console_ignores_inherited_dumb_term(self):
        self.assertEqual(self.backend('nt'), 'fixture-backend')

    def test_unix_dumb_terminal_keeps_text_fallback(self):
        self.assertIsNone(self.backend('posix'))

    def test_explicit_plain_mode_and_redirected_streams_remain_supported(self):
        self.assertIsNone(self.backend('nt', plain='1'))
        self.assertIsNone(self.backend('nt', tty=False))


if __name__ == '__main__':
    unittest.main()
