import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nais import shortcuts
from nais.common import save


class ShortcutTests(unittest.TestCase):
    def test_missing_target_is_recreated_even_with_record(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            save(root / '.nais/shortcut.json', {'path': str(root / 'NAIS.desktop')})
            with patch('nais.platforms.inspect', return_value={'desktop': True}), patch.object(shortcuts, 'create') as create:
                shortcuts.sync(root, True)
                create.assert_called_once_with(root)

    def test_existing_shortcut_is_kept_and_adopted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'NAIS.desktop'
            path.write_text('existing')
            with patch('nais.platforms.inspect', return_value={'desktop': True}), patch.object(shortcuts, 'shortcut_path', return_value=path), patch.object(shortcuts, 'create') as create:
                shortcuts.sync(root, True)
                shortcuts.sync(root, True)
                create.assert_not_called()
                self.assertTrue((root / '.nais/shortcut.json').exists())

    def test_disable_removes_unrecorded_shortcut_and_is_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'NAIS.desktop'
            path.touch()
            with patch.object(shortcuts, 'shortcut_path', return_value=path):
                shortcuts.sync(root, False)
                shortcuts.sync(root, False)
            self.assertFalse(path.exists())

    def test_headless_cannot_create(self):
        with patch('nais.platforms.inspect', return_value={'desktop': False}), patch.object(shortcuts, 'create') as create:
            with self.assertRaises(RuntimeError):
                shortcuts.sync(Path('.'), True)
            create.assert_not_called()

    def test_gui_detection(self):
        from nais.platforms import inspect
        for system, env, expected in [('Linux', {}, False), ('Linux', {'WAYLAND_DISPLAY': 'wayland-0'}, True),
                                      ('Darwin', {'SSH_CONNECTION': 'remote'}, False), ('Windows', {}, True)]:
            with self.subTest(system=system, env=env), patch('nais.platforms.platform.system', return_value=system), patch('nais.platforms.refresh_windows_path'), patch.dict('os.environ', env, clear=True):
                self.assertEqual(inspect()['desktop'], expected)
