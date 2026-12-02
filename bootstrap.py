"""Prepare a user-local installer environment, then run the requested NAIS command."""
from pathlib import Path
import argparse
import os
import subprocess
import sys
import venv


def main():
    root = Path(__file__).resolve().parent
    environment = root / '.nais-installer'
    python = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not python.exists():
        print('Preparing NAIS setup environment...', flush=True)
        venv.EnvBuilder(with_pip=True).create(environment)
    probe = subprocess.run([str(python), '-c', 'import importlib.metadata; assert importlib.metadata.version("questionary") == "2.0.1"'],
                           capture_output=True)
    if probe.returncode:
        print('Installing terminal selection menus...', flush=True)
        installed = subprocess.run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check', 'questionary==2.0.1'])
        if installed.returncode:
            print('Selection menus could not be installed; using plain-text prompts.', flush=True)
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--project')
    args, rest = parser.parse_known_args()
    command = [str(python), '-m', 'nais.cli']
    if args.project:
        command += ['--project', args.project]
    return subprocess.call([*command, *rest], cwd=root)


if __name__ == '__main__':
    raise SystemExit(main())
