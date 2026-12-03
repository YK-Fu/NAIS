"""Read the signed-in Codex model picker through its app-server protocol."""
import json
import os
from pathlib import Path
import queue
import shlex
import shutil
import subprocess
import threading

CHATGPT_BACKEND = 'https://chatgpt.com/backend-api/codex'


def windows_desktop_command(project):
    powershell = shutil.which('powershell.exe') or shutil.which('powershell')
    if not powershell:
        raise RuntimeError('Windows PowerShell is required to locate the installed Codex desktop app.')
    script = ("[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
              "$p = Get-AppxPackage -Name OpenAI.Codex; if (!$p) { exit 3 }; "
              "$m = Get-AppxPackageManifest $p; "
              "$a = $m.Package.Applications.Application | Where-Object { $_.Id -eq 'App' } | Select-Object -First 1; "
              "if (!$a) { exit 4 }; Join-Path $p.InstallLocation $a.Executable | ConvertTo-Json -Compress")
    result = subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-Command', script],
                            capture_output=True, text=True, encoding='utf-8', timeout=20)
    if result.returncode:
        raise RuntimeError('Codex desktop is not available through its Windows app registration. Open the installed app from Start to check it.')
    executable = json.loads(result.stdout.lstrip('\ufeff'))
    if not isinstance(executable, str) or not Path(executable).is_file():
        raise RuntimeError('The registered Codex desktop executable is unavailable.')
    return [executable, '--open-project', str(project)]


def codex_command(*arguments):
    executable = shutil.which('codex') or 'codex'
    if os.name == 'nt' and executable.lower().endswith('.cmd'):
        folder = Path(executable).parent
        script = folder / 'node_modules/@openai/codex/bin/codex.js'
        node = str(folder / 'node.exe') if (folder / 'node.exe').is_file() else shutil.which('node')
        if not node or not script.is_file():
            raise RuntimeError('Use codex.exe or the npm Codex installation with Node.js available.')
        return [node, str(script), *arguments]
    return [executable, *arguments]


def list_models(ssh=''):
    arguments = ['-c', 'model_provider="openai"', 'app-server']
    command = (['ssh', ssh, shlex.join(['env', '-u', 'OPENAI_API_KEY', '-u', 'CODEX_API_KEY', 'codex', *arguments])]
               if ssh else codex_command(*arguments))
    env = dict(os.environ)
    env.pop('OPENAI_API_KEY', None)
    env.pop('CODEX_API_KEY', None)
    try:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, encoding='utf-8', env=env)
    except OSError:
        raise RuntimeError('Codex is required for web-login model discovery. Install Codex and run codex login.') from None
    messages = queue.Queue()

    def read():
        for line in process.stdout:
            try:
                messages.put(json.loads(line))
            except ValueError:
                continue
        messages.put(None)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()

    def send(value):
        process.stdin.write(json.dumps(value) + '\n')
        process.stdin.flush()

    def request(method, params, number):
        send({'id': number, 'method': method, 'params': params})
        while True:
            message = messages.get(timeout=30)
            if message is None:
                raise RuntimeError('Codex model discovery exited. Check codex login and your Codex version.')
            if message.get('id') == number:
                if 'error' in message:
                    raise RuntimeError('Codex could not complete model discovery. Check codex login and your Codex version.')
                return message['result']

    try:
        request('initialize', {'clientInfo': {'name': 'nais', 'version': '0.1.0'}}, 0)
        send({'method': 'initialized', 'params': {}})
        account = request('account/read', {'refreshToken': False}, 1).get('account')
        if not account or account.get('type') != 'chatgpt':
            raise RuntimeError('Sign in with ChatGPT using codex login on the agent host, then retry discovery.')
        models, cursor, seen = [], None, set()
        while True:
            result = request('model/list', {'includeHidden': False, 'cursor': cursor}, 2)
            models.extend(item['model'] for item in result['data'] if item.get('model'))
            cursor = result.get('nextCursor')
            if not cursor:
                break
            if cursor in seen:
                raise RuntimeError('Codex returned a repeated model-list cursor.')
            seen.add(cursor)
        if not models:
            raise RuntimeError('Codex returned no visible models for this login.')
        return list(dict.fromkeys(models))
    except (queue.Empty, BrokenPipeError):
        raise RuntimeError('Codex model discovery did not complete. Check codex login and retry.') from None
    finally:
        process.kill()
        process.wait()
        reader.join(timeout=2)
        process.stdin.close()
        process.stdout.close()
