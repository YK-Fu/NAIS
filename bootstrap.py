"""Prepare a user-local installer environment, then run the requested NAIS command."""
from pathlib import Path
import argparse
import os
import subprocess
import sys
import venv


def usable_python(python):
    if not python.is_file():
        return False
    try:
        result = subprocess.run([str(python), '-c',
            'import sys; assert sys.version_info >= (3, 11); assert sys.prefix != sys.base_prefix'],
            capture_output=True, timeout=15)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def main():
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--project')
    args, rest = parser.parse_known_args()
    if '-h' in rest or '--help' in rest:
        return subprocess.call([sys.executable, '-m', 'nais.cli', *sys.argv[1:]], cwd=root)
    environment = root / '.nais-installer'
    python = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not usable_python(python):
        print('Preparing or repairing NAIS setup environment...', flush=True)
        # Recreate interpreter links/configuration while retaining installed packages.
        venv.EnvBuilder(with_pip=True).create(environment)
    if not usable_python(python):
        raise RuntimeError('The isolated NAIS setup interpreter could not be prepared.')
    probe = subprocess.run([str(python), '-c', 'import questionary, importlib.metadata; assert importlib.metadata.version("questionary") == "2.0.1"'],
                           capture_output=True)
    if probe.returncode:
        print('Installing terminal selection menus...', flush=True)
        installed = subprocess.run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check', 'questionary==2.0.1'])
        if installed.returncode:
            print('Selection menus could not be installed; using plain-text prompts.', flush=True)
            os.environ['NAIS_PLAIN_PROMPTS'] = '1'
    command = [str(python), '-m', 'nais.cli']
    if args.project:
        command += ['--project', args.project]
    return subprocess.call([*command, *rest], cwd=root)


if __name__ == '__main__':
    raise SystemExit(main())
