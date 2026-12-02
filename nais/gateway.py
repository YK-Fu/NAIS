"""Own a session-local Switchyard process and its cleanup."""
from contextlib import contextmanager
import os
import signal
import socket
import subprocess
import time
import tomllib
from urllib.request import urlopen

from .switchyard import config_path


def _free_port():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        return listener.getsockname()[1]


def _exit(signum, frame):
    raise SystemExit(128 + signum)


@contextmanager
def managed_gateway(project, cfg):
    process = None
    ready = False
    handlers = {number: signal.getsignal(number) for number in
                [signal.SIGTERM, *([signal.SIGHUP] if hasattr(signal, 'SIGHUP') else [])]}
    try:
        for number in handlers:
            signal.signal(number, _exit)
        port = _free_port()
        endpoint = f'http://127.0.0.1:{port}'
        from .usage import _current
        model_ids = {}
        if _current.get() is not None:
            document = tomllib.loads(config_path(project, cfg).read_text(encoding='utf-8'))
            model_ids = {name: target['id'] for name, target in document.get('targets', {}).items()}
        process = subprocess.Popen(
            ['switchyard-server', '--config', str(config_path(project, cfg)),
             '--host', '127.0.0.1', '--port', str(port)], cwd=project,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=os.name != 'nt',
            creationflags=(subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == 'nt' else 0)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError('Switchyard exited before becoming ready. Run nais doctor to check its configuration.')
            try:
                with urlopen(endpoint + '/health', timeout=1):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError('Switchyard did not become ready within 30 seconds. Run nais doctor.')
        print(f'Switchyard started at {endpoint} (managed by NAIS).')
        ready = True
        yield endpoint + '/v1'
    finally:
        try:
            if process is not None and process.poll() is None:
                if ready:
                    from .usage import collect_gateway
                    collect_gateway(endpoint, model_ids)
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        finally:
            for number, previous in handlers.items():
                signal.signal(number, previous)
