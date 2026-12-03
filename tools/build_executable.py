"""Build a native single-file NAIS binary on the current OS/architecture."""
from pathlib import Path
import hashlib
import platform
import subprocess
import sys
import zipfile


def main():
    root = Path(__file__).resolve().parents[1]
    # Build on each target OS; PyInstaller does not cross-compile.
    command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
               '--onefile', '--console', '--name', 'nais', '--paths', str(root),
               '--distpath', str(root / 'dist'), '--workpath', str(root / 'build'),
               '--specpath', str(root / 'build'), '--collect-all', 'questionary',
               '--collect-data', 'prompt_toolkit',
               '--add-data', f'{root / "nais/agent-policy.md"}:nais',
               '--add-data', f'{root / "nais/tp1_remote.py"}:nais',
               '--add-data', f'{root / "nais/tp1_slurm_remote.py"}:nais',
               '--add-data', f'{root / "skills"}:skills',
               '--add-data', f'{root / "nais/config"}:nais/config',
               '--add-data', f'{root / "assets"}:assets',
               '--add-data', f'{root / "compatibility.json"}:.',
               str(root / 'tools/executable_entry.py')]
    if sys.platform == 'win32':
        command[3:3] = ['--icon', str(root / 'assets/nais.ico')]
        # A venv created from Conda keeps its standard-library extensions in
        # the Conda prefix. Their DLL dependencies are in Library/bin, which
        # PyInstaller does not discover as a Conda environment from this venv.
        library = Path(sys.base_prefix) / 'Library/bin'
        required = {'libcrypto-3-x64.dll', 'libssl-3-x64.dll', 'liblzma.dll',
                    'libbz2.dll', 'libexpat.dll', 'ffi.dll', 'ffi-7.dll', 'ffi-8.dll'}
        if library.is_dir():
            for dll in sorted(library.iterdir()):
                if dll.is_file() and dll.name.lower() in required:
                    command[3:3] = ['--add-binary', f'{dll}:.']
    elif sys.platform == 'darwin':
        command[3:3] = ['--icon', str(root / 'assets/nais.icns')]
    subprocess.run(command, cwd=root, check=True)
    executable = root / 'dist' / ('nais.exe' if sys.platform == 'win32' else 'nais')
    subprocess.run([str(executable), '--help'], check=True)
    subprocess.run([str(executable), '--verify-runtime'], check=True)
    artifact = root / 'dist' / f'nais-{platform.system().lower()}-{platform.machine().lower()}.zip'
    with zipfile.ZipFile(artifact, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.write(executable, executable.name)
        archive.write(root / 'README.md', 'README.md')
        archive.write(root / 'THIRD_PARTY_NOTICES.md', 'THIRD_PARTY_NOTICES.md')
    artifact.with_suffix('.zip.sha256').write_text(hashlib.sha256(artifact.read_bytes()).hexdigest() + '  ' + artifact.name + '\n')
    print(artifact)


if __name__ == '__main__':
    main()
