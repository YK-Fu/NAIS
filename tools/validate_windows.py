r"""Native Windows validation: python .\tools\validate_windows.py"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import venv


def main():
    if sys.platform != 'win32' or sys.version_info < (3, 11):
        print('Run with Windows Python 3.11+ in PowerShell, not WSL Python.')
        return 1
    if not shutil.which('git'):
        print('Git for Windows must be available on PATH.')
        return 1
    root = Path(__file__).resolve().parents[1]
    log_path = root / 'windows-validation.log'
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8', NAIS_PLAIN_PROMPTS='1')
    with log_path.open('w', encoding='utf-8') as log, tempfile.TemporaryDirectory(prefix='NAIS Windows validation ') as temporary:
        work = Path(temporary) / 'checkout with spaces'
        work.mkdir()
        # Only public source enters the temporary build: no credentials/state.
        for name in ['nais', 'skills', 'assets', 'tools']:
            shutil.copytree(root / name, work / name, ignore=shutil.ignore_patterns('__pycache__'))
        for name in ['pyproject.toml', 'README.md', 'THIRD_PARTY_NOTICES.md', 'compatibility.json', 'bootstrap.py', 'nais.cmd', 'nais.sh']:
            shutil.copy2(root / name, work / name)
        environment = Path(temporary) / 'test environment'
        print('Creating isolated Windows validation environment...', flush=True)
        venv.EnvBuilder(with_pip=True).create(environment)
        python = environment / 'Scripts/python.exe'

        def run(args):
            heading = '\n> ' + subprocess.list2cmdline([str(x) for x in args]) + '\n'
            print(heading, end='', flush=True)
            log.write(heading)
            log.flush()
            process = subprocess.Popen([str(x) for x in args], cwd=work, env=env,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding='utf-8', errors='replace')
            for line in process.stdout:
                print(line, end='', flush=True)
                log.write(line)
            code = process.wait()
            log.flush()
            if code:
                raise RuntimeError(f'Validation failed (exit {code}). See {log_path}')

        try:
            run([python, '-m', 'pip', 'install', '--disable-pip-version-check', '.[build]'])
            run([python, '-m', 'compileall', '-q', 'nais', 'tools'])
            run([python, 'bootstrap.py', '--help'])
            # Exercise the source launcher without changing PowerShell policy.
            run(['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive',
                 '-Command', '& "' + str(work / 'nais.cmd') + '" --help'])
            run([python, 'tools/build_executable.py'])
            run([python, 'tools/smoke_executable.py'])
            destination = root / 'dist/windows-validated'
            destination.mkdir(parents=True, exist_ok=True)
            for artifact in (work / 'dist').iterdir():
                if artifact.is_file():
                    shutil.copy2(artifact, destination / artifact.name)
            print(f'Windows validation passed. Executable/artifacts: {destination}')
        except (RuntimeError, OSError) as error:
            print(error)
            return 1
    print(f'Full log: {log_path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
