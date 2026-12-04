"""Include NAIS workflow skills and icons in wheels and source distributions."""
from pathlib import Path
import shutil
from setuptools.command.build_py import build_py


class BuildPy(build_py):
    def run(self):
        super().run()
        root = Path(__file__).resolve().parent
        target = Path(self.build_lib) / 'nais/_resources'
        shutil.copytree(root / 'skills', target / 'skills', dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for name in ['nais.png', 'nais.ico', 'nais.icns']:
            (target / 'assets').mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / 'assets' / name, target / 'assets' / name)
