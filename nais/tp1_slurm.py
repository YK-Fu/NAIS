"""Native TP-1 submission plans and durable local request ownership."""
import hashlib
import json
from pathlib import Path
import re

from .common import load, lock, save
from . import tp1


def job_specification(job):
    if not isinstance(job, dict):
        raise ValueError('prepare needs a job object.')
    allowed = {'partition', 'nodes', 'gpus', 'wall_time_minutes', 'total_budget_minutes',
               'script', 'workload', 'working_directory', 'cpus', 'memory_mb', 'account', 'qos'}
    required = {'nodes', 'gpus', 'wall_time_minutes', 'total_budget_minutes'}
    if job.keys() - allowed or required - job.keys():
        raise ValueError('Use documented native job fields: nodes, gpus, wall_time_minutes, total_budget_minutes and exactly one of script/workload.')
    if ('script' in job) == ('workload' in job):
        raise ValueError('Choose exactly one absolute local script or absolute remote workload path.')
    result = dict(partition='auto', cpus=1, memory_mb=1024, **{key: value for key, value in job.items()
                                                           if key not in {'partition', 'cpus', 'memory_mb'}})
    for key in ['partition', 'cpus', 'memory_mb']:
        if key in job:
            result[key] = job[key]
    for key in ['nodes', 'cpus', 'memory_mb', 'wall_time_minutes', 'total_budget_minutes']:
        if type(result[key]) is not int or result[key] <= 0:
            raise ValueError(key + ' must be a positive integer.')
    if type(result['gpus']) is not int or result['gpus'] < 0:
        raise ValueError('gpus must be a nonnegative integer per node.')
    if result['wall_time_minutes'] > result['total_budget_minutes']:
        raise ValueError('Per-job wall time exceeds the total authorized budget.')
    for key in ['partition', 'account', 'qos']:
        if key in result and (not isinstance(result[key], str) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', result[key])):
            raise ValueError('Invalid ' + key)
    for key in ['workload', 'working_directory']:
        if key in result and (not isinstance(result[key], str) or not result[key].startswith('/') or any(char in result[key] for char in '\r\n\0')):
            raise ValueError(key + ' must be an absolute remote Unix path.')
    if 'script' in result:
        if not isinstance(result['script'], str):
            raise ValueError('script must be an absolute local Bash file path.')
        source = Path(result.pop('script')).expanduser()
        if not source.is_absolute() or not source.is_file() or source.stat().st_size > 1048576:
            raise ValueError('script must be an absolute local Bash file of at most 1 MiB.')
        result['script_text'] = source.read_text(encoding='utf-8-sig')
    return result


def request_token(project, host, username, request_id):
    identity = '\0'.join([str(project.resolve()), host, username, request_id])
    return hashlib.sha256(identity.encode()).hexdigest()


def call_remote(host, username, action, **values):
    return tp1.remote(host, username, action, _implementation='tp1_slurm_remote.py', **values)


def submit(project, host, username, action, request_id, job=None, email=None):
    if action not in {'prepare', 'submit', 'status', 'cancel', 'logs'}:
        raise ValueError('Use prepare, submit, status, cancel or logs.')
    if action != 'prepare' and job is not None:
        raise ValueError('Only prepare accepts a job; later actions use its immutable plan.')
    specification = job_specification(job) if action == 'prepare' else None
    token = request_token(project, host, username, request_id)
    state_path = project / '.nais/tp1-submissions' / (request_id + '.json')
    with lock(project, 'tp1-submit.lock'):
        state = load(state_path, {})
        if state and (state.get('backend'), state['host'], state['username']) != ('native', host, username):
            raise ValueError('Request belongs to a different backend or connection.')
        if action == 'prepare' and state:
            raise tp1.ToolError('request_exists', 'Use status for this request ID; preserve its existing plan.')
        if action != 'prepare' and not state:
            raise tp1.ToolError('unknown_request', 'No native plan has this request ID.')
        if action == 'submit' and state.get('status') != 'prepared':
            raise tp1.ToolError('inspect_before_retry', 'This request was attempted or cancelled. Inspect status; never blindly resubmit.')
        readiness = tp1.preflight(project, host, username, operation='submit', email=email, backend='native')
        if readiness['status'] != 'ready':
            return dict(readiness, backend='native', request_id=request_id)
        if action == 'submit':
            state['status'] = 'attempting'
            save(state_path, state)
        try:
            if action == 'prepare':
                result = call_remote(host, username, action, token=token, job=specification)
                state = {'backend': 'native', 'host': host, 'username': username, 'token': token,
                         'status': 'prepared', 'plan': result}
            else:
                result = call_remote(host, username, action, token=state['token'], plan_sha256=state['plan']['plan_sha256'])
                if action == 'submit':
                    state['status'] = 'submitted' if result.get('job_id') else 'ambiguous'
                if action == 'cancel' and result.get('state') == 'CANCELLED' and not result.get('job_id'):
                    state['status'] = 'cancelled'
                if result.get('job_id'):
                    state['job_id'] = result['job_id']
                    state['status'] = 'submitted'
            if action != 'logs':
                state['result'] = result
            save(state_path, state)
        except (tp1.ToolError, OSError, ValueError) as error:
            if action == 'submit':
                state['status'] = 'ambiguous'
                save(state_path, state)
                tp1.audit(project, 'submit', {'backend': 'native', 'request_id': request_id,
                                             'status': 'ambiguous', 'message': str(error)})
            raise
        job_state = result.get('state')
        response = {'backend': 'native', 'request_id': request_id,
                    'status': job_state.lower() if job_state else state['status'],
                    'submission_phase': state['status'], 'job_state': job_state,
                    'result': result, 'ssh_config': readiness['ssh_config']}
        # Avoid automatically copying arbitrary workload log contents into history.
        evidence = response if action != 'logs' else {'backend': 'native', 'request_id': request_id,
                    'action': 'logs', 'remote_directory': result['remote_directory']}
        response['record'] = tp1.audit(project, 'submit', evidence)
        return response
