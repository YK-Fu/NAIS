"""Exercise frozen installation using a local catalog; no provider calls."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile


def run(args, **kwargs):
    subprocess.run([str(x) for x in args], check=True, **kwargs)


def main():
    root = Path(__file__).resolve().parents[1]
    executable = root / 'dist' / ('nais.exe' if sys.platform == 'win32' else 'nais')
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        upstream = base / 'catalog'
        skill = upstream / 'skills/fixture'
        skill.mkdir(parents=True)
        (skill / 'SKILL.md').write_text('---\nname: fixture\ndescription: Smoke fixture\n---\n', encoding='utf-8')
        for command in [['init'], ['config', 'user.email', 'smoke@example.invalid'],
                        ['config', 'user.name', 'Smoke'], ['add', '.'], ['commit', '-m', 'fixture']]:
            run(['git', '-C', upstream, *command])
        project = base / 'research project'
        schemas = subprocess.run([str(executable), '--project', str(project), 'tp1', 'tools'],
                                 capture_output=True, text=True, encoding='utf-8', timeout=30, check=True)
        assert {item['name'] for item in json.loads(schemas.stdout)} == {
            'nais_environment', 'tp1_preflight', 'tp1_login', 'tp1_upload', 'tp1_editor', 'tp1_submit'}
        messages = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize'},
                    {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                    {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}]
        session = subprocess.run([str(executable), '--project', str(project), 'tp1', 'serve'],
                                 input='\n'.join(map(json.dumps, messages)) + '\n',
                                 capture_output=True, text=True, encoding='utf-8', timeout=30, check=True)
        assert len(json.loads(session.stdout.splitlines()[-1])['result']['tools']) == 6
        cfg = {'schema_version': 1, 'hosts': ['codex'], 'manager': 'standalone',
               'agent_location': 'local', 'execution': 'local', 'skills': ['*'],
               'daily_check': False, 'desktop_shortcut': False,
               'relay': {'enabled': False}, 'switchyard': {'enabled': False},
               'observability': {'mode': 'disabled', 'full_payloads': False}}
        config = base / 'input.json'
        config.write_text(json.dumps(cfg), encoding='utf-8')
        env = dict(os.environ, GIT_CONFIG_COUNT='1',
                   GIT_CONFIG_KEY_0=f'url.{upstream.as_uri()}.insteadOf',
                   GIT_CONFIG_VALUE_0='https://github.com/NVIDIA/skills.git')
        run([executable, '--project', project, 'configure', '--non-interactive', config], env=env)
        installed = project / '.nais/bin' / executable.name
        run([installed, '--verify-runtime'], cwd=base)
        run([installed, 'doctor'], cwd=base)
        assert (project / '.agents/skills/fixture/SKILL.md').exists()
        assert (project / '.agents/skills/nais-research/SKILL.md').exists()
        assert (project / '.nais/runtime/nais/config/switchyard/stage.toml').is_file()
        assert not (project / 'nais.cmd').exists()
        run([installed, '--project', project, 'configure', '--non-interactive', config], env=env)


if __name__ == '__main__':
    main()
