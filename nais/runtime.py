"""Resource and command locations for source and standalone distributions."""
from pathlib import Path
import sys


def frozen():
    return bool(getattr(sys, 'frozen', False))


def resources():
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent.parent))


def resource_path(name):
    packaged = Path(__file__).resolve().parent / '_resources' / name
    return packaged if packaged.exists() else resources() / name


def binary_path(project):
    name = 'nais.exe' if sys.platform == 'win32' else 'nais'
    return project / '.nais/bin' / name


def project_command(project, *arguments):
    if frozen():
        command = [str(binary_path(project))]
    else:
        command = [sys.executable, str(project / '.nais/runtime/nais.py')]
    return [*command, '--project', str(project), *arguments]


def default_project():
    executable = Path(sys.executable).resolve()
    if frozen() and executable.parent.name == 'bin' and executable.parent.parent.name == '.nais':
        return executable.parents[2]
    return Path.cwd()
