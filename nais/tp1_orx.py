"""OpenResearch submission adapter for a configured, bounded TP-1 diagnostic."""
import hashlib
import json
from pathlib import Path
import re
import shlex

from .common import load, save, lock
from .tp1 import ToolError, executable, execute, target


def status(config):
    return json.loads(execute([executable('orx'), 'exp', 'status', config['experiment_id'], '--json']))


def site(request, config):
    partition = config['partition']
    if not re.fullmatch(r'p[0-9]+', partition):
        raise ValueError('This adapter requires an assigned TP-1 partition, not shared whole-node allocation.')
    script = ('module load slurm; id -nG; sinfo --noheader --partition=' + partition
              + " --format='%a|%t|%G'; scontrol show partition " + partition)
    output = execute([*target(request['host'], request['username']), 'bash -lc ' + shlex.quote(script)])
    lines = output.splitlines()
    if not lines or partition not in lines[0].split():
        raise ValueError('The requested partition is not one of the remote user groups.')
    if not any(line.startswith('up|idle|') and 'gpu:h100:' in line for line in lines):
        raise ValueError('The assigned partition currently has no idle H100 capacity; no fallback or job was submitted.')
    if 'RootOnly=YES' in output:
        raise ValueError('Partition is restricted to root.')
    return {'partition': partition, 'available': True, 'gpu_type': 'h100', 'requeue': False}


def validate(request, config):
    job = request['job']
    expected = {'nodes': 1, 'gpus': 1, 'wall_time_minutes': 1, 'total_budget_minutes': 1,
                'partition': config['partition'], 'workload': config['experiment_id']}
    if job.keys() - expected.keys():
        raise ValueError('Unsupported diagnostic fields; resource and placement changes require an explicit configuration.')
    if any(job.get(key) != value for key, value in expected.items()):
        raise ValueError('This configured diagnostic permits exactly one H100, one node and a one-minute total budget on its assigned partition.')
    if request['host'] != config['host'] or request['username'] != config['username']:
        raise ValueError('Connection differs from the configured diagnostic account.')
    source = Path(config['source'])
    if execute(['git', '-C', source, 'status', '--porcelain']).strip():
        raise ValueError('Commit the diagnostic source before preparing or submitting.')
    commit = execute(['git', '-C', source, 'rev-parse', 'HEAD']).strip()
    if commit != config['commit']:
        raise ValueError('The diagnostic commit changed; inspect and explicitly update the adapter configuration.')
    return commit


def operate(project, config_path, request):
    config = load(config_path)
    if not isinstance(config, dict):
        raise ValueError('Missing OpenResearch diagnostic configuration.')
    request_id = request['request_id']
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}', request_id):
        raise ValueError('Invalid request ID.')
    action = request['action']
    if action not in {'prepare', 'submit', 'status'}:
        raise ValueError('Invalid adapter action.')
    state_path = project / '.nais/tp1-orx-requests' / (request_id + '.json')
    digest = hashlib.sha256(config_path.read_bytes()).hexdigest()
    with lock(project, 'tp1-orx-adapter.lock'):
        state = load(state_path, {})
        if state and state['configuration_sha256'] != digest:
            raise ValueError('Configuration changed after this request was prepared.')
        if action == 'status':
            observed = status(config)
            return {'job_id': observed.get('runId'), 'id_type': 'openresearch_run', 'owner': 'openresearch',
                    'experiment_id': config['experiment_id'], 'status': observed}
        commit = validate(request, config)
        availability = site(request, config)
        observed = status(config)
        if action == 'prepare':
            if state or observed.get('runId'):
                raise ValueError('This diagnostic already has an intent/run. Inspect it; never create a duplicate.')
            plan = {'ready': True, 'summary': 'OpenResearch: assigned ' + config['partition']
                    + ', one node, one H100, one CPU, 1 GiB RAM, 60-second hard wall limit. '
                    'NVIDIA nvidia-smi/NVML diagnostic, no training or dependency installation. '
                    'OpenResearch submits with --no-requeue; no automatic retry.',
                    'experiment_id': config['experiment_id'], 'commit': commit,
                    'configuration_sha256': digest, 'site': availability}
            save(state_path, {'configuration_sha256': digest, 'phase': 'prepared', 'plan': plan})
            return plan
        if state.get('phase') != 'prepared' or request.get('previous') != state.get('plan'):
            raise ValueError('The exact prepared plan is required; inspect any previous attempt.')
        if observed.get('runId'):
            raise ValueError('An OpenResearch run already exists. Inspect it rather than resubmitting.')
        state['phase'] = 'attempting'
        save(state_path, state)
        command = [executable('orx'), 'exp', 'run', config['experiment_id'], '--backend', 'slurm',
                   '--host', config['host'], '--partition', config['partition'], '--flavor', 'h100:1',
                   '--cpus', '1', '--mem', '1G', '--timeout', '60s']
        execute(command)
        observed = status(config)
        run_id = observed.get('runId')
        if not run_id:
            raise ToolError('ambiguous_submission', 'OpenResearch returned no run ID; inspect its experiment before retrying.')
        state.update(phase='submitted', run_id=run_id)
        save(state_path, state)
        return {'job_id': run_id, 'id_type': 'openresearch_run', 'owner': 'openresearch',
                'experiment_id': config['experiment_id'], 'status': observed}


def main(project, config_path):
    import sys
    result = operate(project, config_path, json.load(sys.stdin))
    print(json.dumps(result))
