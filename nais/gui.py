"""Vendor-supported project and dashboard GUI handoffs."""
import json
import shutil
import subprocess


def claude_desktop(project):
    client = shutil.which('claude')
    if not client:
        raise RuntimeError('Claude Code CLI is missing. Install it and Claude Desktop before using desktop mode; no software was installed.')
    help_result = subprocess.run([client, '--help'], capture_output=True, text=True, encoding='utf-8', timeout=20)
    if help_result.returncode or '--desktop' not in help_result.stdout:
        raise RuntimeError('This Claude Code CLI does not advertise --desktop. Update it explicitly before using desktop mode.')
    result = subprocess.call([client, '--desktop'], cwd=project)
    if result == 0:
        print('Claude desktop handoff sent for this project. Complete any sign-in or folder confirmation in the app; NAIS does not track desktop tokens.')
    return result


def openclaw_dashboard(project):
    client = shutil.which('openclaw')
    if not client:
        raise RuntimeError('OpenClaw is not installed. Install/configure it before using browser mode; no software was installed.')
    # JSON may contain administrator pairing credentials; never print or persist it.
    result = subprocess.run([client, 'dashboard', '--json'], cwd=project,
                            capture_output=True, text=True, encoding='utf-8', timeout=30)
    if result.returncode:
        raise RuntimeError('OpenClaw dashboard is not ready. Run openclaw gateway status --deep and resolve its connection/setup before retrying.')
    try:
        state = json.loads(result.stdout)
    except ValueError:
        raise RuntimeError('OpenClaw did not return dashboard JSON. Check that its installed CLI supports dashboard --json.') from None
    if not isinstance(state, dict) or state.get('ok') is False or not state.get('browserUrl'):
        raise RuntimeError('OpenClaw could not issue a browser handoff. Run openclaw gateway status --deep before retrying.')
    # Delegate the private local-file browser handoff to OpenClaw; no --yes installs.
    code = subprocess.call([client, 'dashboard'], cwd=project)
    if code == 0:
        print('OpenClaw browser handoff sent. Complete browser pairing; Gateway connection is not confirmed by launch alone. NAIS does not track dashboard tokens.')
    return code
