"""Offline wheel/sdist smoke test; no agents, providers or cluster calls."""
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
from zipfile import ZipFile


def main():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='nais-wheel-') as directory:
        folder = Path(directory)
        source = folder / 'source'
        source.mkdir()
        for name in ['nais', 'skills', 'assets']:
            shutil.copytree(root / name, source / name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for name in ['pyproject.toml', 'build_support.py', 'MANIFEST.in', 'README.md',
                     'THIRD_PARTY_NOTICES.md', 'bootstrap.py', 'nais.sh', 'nais.cmd']:
            shutil.copy2(root / name, source / name)
        output = folder / 'dist'
        output.mkdir()
        program = ('import setuptools.build_meta as b; '
                   f'b.build_wheel({str(output)!r}); b.build_sdist({str(output)!r})')
        subprocess.run([sys.executable, '-c', program], cwd=source, check=True)
        site = folder / 'site'
        with ZipFile(next(output.glob('*.whl'))) as archive:
            assert 'nais/_resources/skills/nais-research/SKILL.md' in archive.namelist()
            assert 'nais/_resources/assets/nais.ico' in archive.namelist()
            archive.extractall(site)
        with tarfile.open(next(output.glob('*.tar.gz'))) as archive:
            assert any(name.endswith('/build_support.py') for name in archive.getnames())
            assert any(name.endswith('/skills/nais-review/SKILL.md') for name in archive.getnames())
        project = folder / 'project'
        project.mkdir()
        smoke = f'''
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, {str(site)!r})
from nais import setup
from nais.runtime import resource_path
assert Path(setup.__file__).is_relative_to(Path({str(site)!r}))
cfg = {{'schema_version':1, 'hosts':['codex'], 'manager':'standalone', 'agent_location':'local',
       'skills':[], 'daily_check':False, 'desktop_shortcut':False, 'relay':{{'enabled':False}},
       'switchyard':{{'enabled':False}}, 'observability':{{'mode':'disabled','full_payloads':False}}}}
project=Path({str(project)!r})
with patch('nais.shortcuts.sync'), patch('nais.setup.remove_legacy_schedule'):
    setup.install(project,cfg)
    setup.install(project,cfg)
assert (project/'.agents/skills/nais-research/SKILL.md').is_file()
assert (project/'.agents/skills/nais-review/SKILL.md').is_file()
assert (project/'.nais/runtime/nais/_resources/assets/nais.png').is_file()
assert resource_path('assets').is_dir()
'''
        subprocess.run([sys.executable, '-c', smoke], cwd=project, check=True)
        subprocess.run([sys.executable, str(project / '.nais/runtime/nais.py'),
                        '--project', str(project), 'tp1', 'tools'], cwd=project,
                       stdout=subprocess.DEVNULL, check=True)
    print('Wheel/sdist resources and installed-runtime smoke checks passed.')


if __name__ == '__main__':
    main()
