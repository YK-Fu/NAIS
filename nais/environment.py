"""Read-only discovery of the current agent host; no remote connections."""
import getpass
import os
from pathlib import Path
import platform
import shutil
import socket
import sys
import tomllib

from .browser import is_wsl
from .tp1 import on_tp1_login_node


def inspect(project):
    project = Path(project).resolve()
    target = {}
    configuration = project / '.nais/project.toml'
    config_status = 'absent'
    if configuration.is_file():
        try:
            config = tomllib.loads(configuration.read_text(encoding='utf-8'))
            compute = config.get('compute', {})
            target = {key: compute[key] for key in ['target', 'submission'] if key in compute}
            config_status = 'loaded'
        except (OSError, ValueError, TypeError):
            config_status = 'invalid'
    system = platform.system()
    wsl = is_wsl()
    local_tp1 = on_tp1_login_node()
    names = ['git', 'ssh', 'sftp', 'rsync', 'cloudflared', 'powershell.exe', 'uv',
             'codex', 'claude', 'openclaw', 'orx', 'nemo-relay', 'switchyard-server',
             'nvidia-smi', 'sbatch', 'squeue', 'qsub', 'bsub']
    return {
        'host': {'os': system, 'architecture': platform.machine(), 'kernel': platform.release(),
                 'hostname': socket.gethostname(), 'username': getpass.getuser(),
                 'wsl': wsl, 'python': sys.executable, 'frozen': bool(getattr(sys, 'frozen', False))},
        'project': {'path': str(project), 'configuration': config_status, 'compute': target},
        'tools': {name: shutil.which(name) or None for name in names},
        'gui': {'available_hint': system in {'Windows', 'Darwin'} or bool(os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY')),
                'verified': False, 'browser_route': 'windows_default' if wsl else 'native',
                'editor_route': 'windows_native_server' if wsl else 'native'},
        'scheduler': {'allocation_hints': {name: os.environ[name] for name in ['SLURM_JOB_ID', 'PBS_JOBID', 'LSB_JOBID'] if os.getenv(name)},
                      'allocation_verified': False},
        'tp1': {'login_node_candidate': local_tp1, 'submission_route': 'local' if local_tp1 else 'ssh',
                'detection': 'Linux + TRDC-01 hostname + module initializer + /mnt/home',
                'authentication_verified': False, 'slurm_verified': False},
        'limitations': ['GUI and scheduler values are hints, not readiness checks.',
                       'TP-1 candidate detection uses a site-specific hostname/layout heuristic.',
                       'Local username is informational; SSH requires the user-supplied account.',
                       'Use tp1_preflight for actual TP-1 identity and Slurm checks.'],
    }
