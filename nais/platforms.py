import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
from .common import run, load

RELAY_VERSION = '0.11.2'
SWITCHYARD_VERSION = '0.4.0'
SWITCHYARD_RUST_VERSION = '1.96.1'

TOOLS = {'codex': ['npm', 'install', '--global', '@openai/codex'],
         'claude': ['npm', 'install', '--global', '@anthropic-ai/claude-code'],
         'openclaw': ['npm', 'install', '--global', 'openclaw']}


def refresh_windows_path():
    if platform.system() == 'Windows':
        directory = str(Path(os.environ.get('CARGO_HOME', Path.home() / '.cargo')) / 'bin')
        entries = os.environ.get('PATH', '').split(os.pathsep)
        if Path(directory).is_dir() and directory.casefold() not in [entry.casefold() for entry in entries]:
            os.environ['PATH'] = directory + os.pathsep + os.environ.get('PATH', '')


def inspect():
    refresh_windows_path()
    names = ['git', 'ssh', 'sftp', 'npm', 'uv', 'codex', 'claude', 'openclaw', 'orx', 'nemo-relay', 'switchyard-server', 'nvidia-smi', 'sbatch', 'qsub', 'bsub']
    allocation = next((os.environ[x] for x in ['SLURM_JOB_ID', 'PBS_JOBID', 'LSB_JOBID'] if os.environ.get(x)), '')
    return {'os': platform.system(), 'architecture': platform.machine(),
            'desktop': ((platform.system() in ['Windows', 'Darwin'] and not
                         (os.environ.get('SSH_CONNECTION') or os.environ.get('SSH_TTY') or
                          os.environ.get('SESSIONNAME', '').lower() == 'services')) or
                        bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))),
            'allocation': allocation, 'tools': {x: shutil.which(x) or '' for x in names}}


def install_tool(name):
    if name in {'orx', 'nemo-relay'}:
        import tempfile
        import urllib.request
        import urllib.error
        windows = platform.system() == 'Windows'
        urls = {
            'orx': ('https://github.com/alphaXiv/OpenResearch/releases/latest/download/openresearch-cli-installer.sh', 'https://github.com/alphaXiv/OpenResearch/releases/latest/download/openresearch-cli-installer.ps1'),
            'nemo-relay': ('https://raw.githubusercontent.com/NVIDIA/NeMo-Relay/main/install.sh', 'https://raw.githubusercontent.com/NVIDIA/NeMo-Relay/main/install.ps1')}
        url = urls[name][int(windows)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ('installer.ps1' if windows else 'installer.sh')
            request = urllib.request.Request(url, headers={'User-Agent': 'NAIS/0.1'})
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    path.write_bytes(response.read())
            except urllib.error.HTTPError as error:
                raise RuntimeError(f'Cannot download {name} installer from {url} (HTTP {error.code}).') from None
            env = dict(os.environ)
            if name == 'nemo-relay':
                env['NEMO_RELAY_VERSION'] = RELAY_VERSION
            command = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(path)] if windows else ['sh', str(path)]
            subprocess.run(command, env=env, check=True)
        print('Refresh PATH or reopen the terminal if the application is not discoverable yet.')
        return
    if name == 'switchyard-server':
        if platform.system() == 'Windows':
            from .runtime import resources
            script = resources() / 'nais/config/windows/install-switchyard.ps1'
            try:
                subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script),
                                '-SwitchyardVersion', SWITCHYARD_VERSION, '-RustVersion', SWITCHYARD_RUST_VERSION], check=True)
            except subprocess.CalledProcessError:
                raise RuntimeError('Windows Switchyard setup did not complete. Check the installer output above, then rerun nais configure.') from None
            refresh_windows_path()
            return
        if not shutil.which('cargo'):
            raise RuntimeError(f'Switchyard needs Rust {SWITCHYARD_RUST_VERSION}+ and Cargo. Install them from https://rustup.rs and rerun nais configure.')
        subprocess.run(['cargo', 'install', '--locked', 'switchyard-server', '--version', SWITCHYARD_VERSION], check=True)
        return
    argv = TOOLS[name]
    executable = shutil.which(argv[0])
    if not executable:
        raise RuntimeError(f'{argv[0]} is required to install {name}; install Node.js LTS first.')
    # Resolve the package once, then install that exact version.
    command = [executable, 'view', argv[-1], 'version']
    def native(arguments):
        if os.name == 'nt' and executable.lower().endswith('.cmd'):
            return [os.environ.get('COMSPEC', 'cmd.exe'), '/c', *arguments]
        return arguments
    version = run(native(command)).strip()
    if not __import__('re').fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?', version):
        raise RuntimeError('Unexpected package version from npm.')
    subprocess.run(native([executable, 'install', '--global', argv[-1] + '@' + version]), check=True)


def remove_legacy_schedule(project):
    record = project / '.nais/schedule.json'
    if not load(record, {}).get('registered'):
        return False
    key = 'nais-' + hashlib.sha256(str(project).encode()).hexdigest()[:12]
    system = platform.system()
    if system == 'Windows':
        run(['schtasks', '/Delete', '/TN', key, '/F'])
    elif system == 'Darwin':
        path = Path.home() / 'Library/LaunchAgents' / (key + '.plist')
        run(['launchctl', 'bootout', f'gui/{os.getuid()}', path])
        path.unlink(missing_ok=True)
    else:
        result = subprocess.run(['crontab', '-l'], text=True, capture_output=True)
        if result.returncode and 'no crontab for' not in result.stderr.lower():
            raise RuntimeError(result.stderr.strip())
        marker = ' # ' + key
        lines = [x for x in result.stdout.splitlines() if not x.endswith(marker)]
        if result.returncode == 0:
            run(['crontab', '-'], input='\n'.join(lines) + '\n')
    record.unlink()
    return True
