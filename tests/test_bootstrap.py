from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import bootstrap


class BootstrapTests(unittest.TestCase):
    def test_help_does_not_require_or_modify_installer_environment(self):
        with patch('sys.argv', ['bootstrap.py', '--help']), patch('bootstrap.subprocess.call', return_value=0), \
                patch('bootstrap.venv.EnvBuilder') as builder:
            self.assertEqual(bootstrap.main(), 0)
        builder.assert_not_called()

    def test_broken_interpreter_is_detected_even_when_file_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / 'python'
            executable.write_text('broken')
            with patch('bootstrap.subprocess.run', return_value=SimpleNamespace(returncode=103)):
                self.assertFalse(bootstrap.usable_python(executable))

    def test_broken_environment_is_repaired_then_rechecked(self):
        with patch('sys.argv', ['bootstrap.py', 'environment']), \
                patch('bootstrap.usable_python', side_effect=[False, True]), \
                patch('bootstrap.venv.EnvBuilder') as builder, \
                patch('bootstrap.subprocess.run', return_value=SimpleNamespace(returncode=0)), \
                patch('bootstrap.subprocess.call', return_value=0):
            self.assertEqual(bootstrap.main(), 0)
        builder.assert_called_once_with(with_pip=True)
        builder.return_value.create.assert_called_once()
