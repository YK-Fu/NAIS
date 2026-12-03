"""Native Slurm control executed on the verified TP-1 account, without orx."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile


class Failure(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def run(arguments, *, input=None, check=True):
    # Clear sbatch environment overrides after the login profile has run.
    shell = 'module load slurm >&2 || exit; for key in ${!SBATCH_@}; do unset "$key"; done; exec "$@"'
    result = subprocess.run(['/bin/bash', '-lc', shell, 'nais-slurm', *map(str, arguments)],
                            input=input, text=True, encoding='utf-8', capture_output=True, timeout=30)
    if check and result.returncode:
        detail = re.sub(r'https?://\S+', '[URL withheld]', result.stderr.strip())[:2000]
        raise Failure('slurm_command_failed', f'{arguments[0]} failed: {detail}')
    return result


def fields(line):
    return dict(word.split('=', 1) for word in shlex.split(line) if '=' in word)


def tres(value):
    return dict(item.split('=', 1) for item in value.split(',') if '=' in item)


def minutes(value):
    if value in {'UNLIMITED', 'INFINITE'}:
        return None
    days, clock = value.split('-', 1) if '-' in value else ('0', value)
    parts = list(map(int, clock.split(':')))
    if len(parts) != 3:
        raise Failure('invalid_site_limits', 'Cannot determine the partition wall-time limit.')
    return int(days) * 1440 + parts[0] * 60 + parts[1] + parts[2] / 60


def inspect_site():
    import grp
    partitions = [fields(line) for line in run(['scontrol', 'show', 'partition', '--oneliner']).stdout.splitlines()]
    nodes = [fields(line) for line in run(['scontrol', 'show', 'nodes', '--oneliner']).stdout.splitlines()]
    groups = {grp.getgrgid(gid).gr_name for gid in {*os.getgroups(), os.getgid()}}
    result = []
    for partition in partitions:
        name = partition['PartitionName']
        allow = set(partition.get('AllowGroups', '').split(','))
        allowed = 'ALL' in allow or bool(groups & allow)
        assigned = name != 'shared' and name in groups and allowed
        members = []
        for node in nodes:
            if name not in node.get('Partitions', '').split(','):
                continue
            configured, allocated = tres(node.get('CfgTRES', '')), tres(node.get('AllocTRES', ''))
            state = node.get('State', '')
            members.append({'name': node['NodeName'], 'state': state,
                            'usable': state in {'IDLE', 'MIXED'},
                            'gpus': int(configured.get('gres/gpu', 0)),
                            'free_gpus': int(configured.get('gres/gpu', 0)) - int(allocated.get('gres/gpu', 0)),
                            'h100': 'gpu:h100:' in node.get('Gres', ''),
                            'free_cpus': int(node.get('CPUEfctv', node.get('CPUTot', 0))) - int(node.get('CPUAlloc', 0)),
                            'free_memory_mb': int(node.get('RealMemory', 0)) - int(node.get('AllocMem', 0))})
        result.append({'name': name, 'assigned': assigned, 'allowed': allowed,
                       'up': partition.get('State') == 'UP' and partition.get('RootOnly') == 'NO',
                       'exclusive': partition.get('Exclusive') == 'NODE',
                       'max_time_minutes': minutes(partition['MaxTime']),
                       'preempt_mode': partition.get('PreemptMode'),
                       'grace_seconds': int(partition.get('GraceTime', 0)), 'nodes': members})
    return {'slurm_version': run(['sbatch', '--version']).stdout.strip(),
            'groups': sorted(groups), 'partitions': result}


def select_partition(job, site):
    def usable(partition):
        limit = partition['max_time_minutes']
        if not partition['allowed'] or not partition['up'] or (limit is not None and job['wall_time_minutes'] > limit):
            return False
        suitable = [node for node in partition['nodes'] if node['usable']
                    and (not job['gpus'] or node['h100']) and node['free_gpus'] >= job['gpus']
                    and node['free_cpus'] >= job['cpus'] and node['free_memory_mb'] >= job['memory_mb']]
        return len(suitable) >= job['nodes']
    requested = job['partition']
    assigned = [part for part in site['partitions'] if part['assigned']]
    if requested not in {'auto', 'assigned'}:
        choices = [part for part in site['partitions'] if part['name'] == requested]
        if not choices or (requested != 'shared' and not choices[0]['assigned']):
            raise Failure('partition_not_assigned', 'Partition is not assigned to this account.')
    else:
        choices = sorted(assigned, key=lambda part: part['name'])
    chosen = next((part for part in choices if usable(part)), None)
    fallback = False
    if chosen is None and requested == 'auto' and assigned:
        chosen = next((part for part in site['partitions'] if part['name'] == 'shared' and usable(part)), None)
        fallback = chosen is not None
    if chosen is None:
        raise Failure('capacity_unavailable', 'No eligible partition currently fits the requested resources and wall time; queueing or resource changes require an explicit decision.')
    warnings = []
    if chosen['name'] == 'shared':
        sizes = {node['gpus'] for node in chosen['nodes'] if node['usable']}
        if sizes != {job['gpus']}:
            raise Failure('shared_requires_full_node', 'Shared allocates a whole node. The requested GPU count does not cover the full node; do not expand the budget silently.')
        warnings.append(f"Shared is preemptible and whole-node/exclusive; effective limit {chosen['max_time_minutes']} minutes, "
                        f"requested {job['wall_time_minutes']} minutes, checkpoint grace {chosen['grace_seconds']} seconds. Requeue is disabled.")
    return chosen, warnings, 'Assigned capacity cannot currently satisfy the request.' if fallback else None


def write_json(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='utf-8', delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(value, stream)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def locked(folder):
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / '.lock'
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise Failure('request_busy', 'Another request operation is running; inspect a stale lock rather than repeating submission.') from None
    os.close(descriptor)
    try:
        yield
    finally:
        path.unlink()


def submission_args(plan, folder):
    job = plan['job']
    arguments = ['sbatch', '--parsable', '--no-requeue', '--job-name=' + plan['job_name'],
                 '--comment=nais:' + plan['token'], '--open-mode=append',
                 '--output=' + str(folder / 'slurm.out'), '--error=' + str(folder / 'slurm.err'),
                 '--partition=' + plan['partition'], '--nodes=' + str(job['nodes']), '--ntasks-per-node=1',
                 '--cpus-per-task=' + str(job['cpus']), '--mem=' + str(job['memory_mb']) + 'M',
                 '--time=' + str(job['wall_time_minutes']), '--chdir=' + plan['working_directory']]
    if job['gpus']:
        arguments.append('--gres=gpu:h100:' + str(job['gpus']))
    for key in ['account', 'qos']:
        if job.get(key):
            arguments.append('--' + key + '=' + job[key])
    return [*arguments, str(folder / 'payload.sh')]


def reconcile(state):
    plan = state['plan']
    job_id = state.get('job_id')
    if not job_id:
        queued = run(['squeue', '--noheader', '--user=' + str(os.getuid()), '--name=' + plan['job_name'],
                      '--format=%i|%j|%T']).stdout
        candidates = {row.split('|')[0] for row in queued.splitlines() if len(row.split('|')) == 3
                      and row.split('|')[1] == plan['job_name']}
        start = (datetime.fromisoformat(state['created_at']) - timedelta(days=1)).strftime('%Y-%m-%d')
        history = run(['sacct', '-X', '-nP', '--user=' + str(os.getuid()), '--name=' + plan['job_name'],
                       '--starttime=' + start, '--format=JobIDRaw,JobName%128'], check=False)
        if history.returncode == 0:
            candidates.update(row.split('|')[0] for row in history.stdout.splitlines() if len(row.split('|')) >= 2
                              and row.split('|')[1] == plan['job_name'] and row.split('|')[0].isdigit())
        if len(candidates) > 1:
            raise Failure('ambiguous_submission', 'Multiple jobs match this request token; inspect them before any further action.')
        job_id = next(iter(candidates), None)
    if not job_id:
        return {'job_id': None, 'state': 'UNKNOWN' if state['phase'] in {'attempting', 'ambiguous', 'cancel_requested'} else state['phase'].upper(),
                'next_step': 'No job is currently visible. This does not prove an interrupted submission created no job; never blindly resubmit.'}
    if not str(job_id).isdigit():
        raise Failure('invalid_job_id', 'Expected a numeric Slurm job identifier.')
    current = run(['scontrol', 'show', 'job', str(job_id), '--oneliner'], check=False)
    if current.returncode == 0:
        record = fields(current.stdout)
        uid = record.get('UserId', '').rsplit('(', 1)[-1].rstrip(')')
        if uid != str(os.getuid()) or record.get('JobName') != plan['job_name']:
            raise Failure('job_identity_mismatch', 'Scheduler job owner/name differs from this recorded request.')
        state['job_id'] = str(job_id)
        return {'job_id': str(job_id), 'state': record['JobState'], 'exit_code': record.get('ExitCode'),
                'elapsed': record.get('RunTime'), 'time_limit': record.get('TimeLimit'),
                'allocation': record.get('AllocTRES'), 'nodes': record.get('NodeList'),
                'restarts': record.get('Restarts'), 'requeue': record.get('Requeue')}
    history = run(['sacct', '-X', '-nP', '--user=' + str(os.getuid()), '--jobs=' + str(job_id),
                   '--format=JobIDRaw,JobName%128,State,ExitCode,Elapsed,Timelimit,AllocTRES'], check=False)
    if history.returncode == 0:
        for line in history.stdout.splitlines():
            row = line.split('|')
            if len(row) >= 7 and row[0] == str(job_id) and row[1] == plan['job_name']:
                state['job_id'] = str(job_id)
                return dict(zip(['job_id', 'job_name', 'state', 'exit_code', 'elapsed', 'time_limit', 'allocation'], row))
    return {'job_id': str(job_id), 'state': 'UNKNOWN', 'next_step': 'Controller/accounting evidence is unavailable; do not infer completion or retry.'}


def operate(data):
    import pwd
    account = pwd.getpwuid(os.getuid())
    if account.pw_name != data['username']:
        raise Failure('account_mismatch', 'Remote account differs from the requested username.')
    if data['action'] == 'info':
        return inspect_site()
    token = data['token']
    if not re.fullmatch(r'[0-9a-f]{64}', token):
        raise ValueError('Invalid request token.')
    folder = Path(account.pw_dir) / '.local/state/nais/tp1-jobs' / token
    with locked(folder):
        state_path = folder / 'request.json'
        state = json.loads(state_path.read_text()) if state_path.exists() else None
        action = data['action']
        if action == 'prepare':
            fingerprint = hashlib.sha256(json.dumps(data['job'], sort_keys=True).encode()).hexdigest()
            if state:
                if state['fingerprint'] != fingerprint or state['phase'] != 'prepared':
                    raise Failure('request_exists', 'This request already exists with another plan or attempt; inspect status.')
                return state['plan']
            job = data['job']
            if 'script_text' in job:
                script = job['script_text']
            else:
                source = Path(job['workload'])
                if not source.is_absolute() or source.stat().st_size > 1048576:
                    raise ValueError('Expected a readable absolute remote Bash script of at most 1 MiB.')
                script = source.read_text(encoding='utf-8-sig')
            script = script.replace('\r\n', '\n')
            if not script.splitlines() or script.splitlines()[0].strip() not in {'#!/bin/bash', '#!/usr/bin/bash', '#!/usr/bin/env bash'}:
                raise ValueError('Payload must have a Bash shebang.')
            if '\0' in script or re.search(r'^\s*#SBATCH', script, re.M | re.I):
                raise ValueError('Payload must not contain NUL or #SBATCH directives; express scheduler requests in job fields.')
            chosen, warnings, fallback = select_partition(job, inspect_site())
            working = Path(job.get('working_directory', account.pw_dir))
            if not working.is_absolute() or not working.is_dir():
                raise ValueError('working_directory must be an existing absolute remote directory.')
            run(['/bin/bash', '-n'], input=script)
            payload = folder / 'payload.sh'
            payload.write_bytes(script.encode('utf-8'))
            payload.chmod(0o600)
            public_job = {key: value for key, value in job.items() if key != 'script_text'}
            plan = {'ready': True, 'backend': 'native', 'token': token, 'job_name': 'nais-' + token[:32],
                    'job': public_job, 'partition': chosen['name'], 'working_directory': str(working),
                    'script_sha256': hashlib.sha256(script.encode()).hexdigest(),
                    'remote_directory': str(folder), 'warnings': warnings, 'fallback_reason': fallback,
                    'partition_policy': {key: chosen[key] for key in ['exclusive', 'max_time_minutes', 'preempt_mode', 'grace_seconds']},
                    'effective_limit_minutes': chosen['max_time_minutes'],
                    'total_gpus': job['nodes'] * job['gpus'],
                    'summary': f"Native TP-1 Slurm: {chosen['name']}, {job['nodes']} node(s), {job['gpus']} H100 GPU(s) per node, "
                               f"{job['wall_time_minutes']} minute wall limit, {job['total_budget_minutes']} minute total budget, no requeue/retry."}
            plan['plan_sha256'] = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
            run([*submission_args(plan, folder)[:-1], '--test-only', str(payload)])
            state = {'phase': 'prepared', 'fingerprint': fingerprint, 'plan': plan,
                     'created_at': datetime.now().astimezone().isoformat()}
            write_json(state_path, state)
            return plan
        if not state:
            raise Failure('unknown_request', 'No native request exists on this account.')
        plan = state['plan']
        if data.get('plan_sha256') != plan['plan_sha256']:
            raise Failure('plan_changed', 'The recorded native plan differs from this request.')
        if action == 'submit':
            if state['phase'] != 'prepared':
                return reconcile(state)
            if hashlib.sha256((folder / 'payload.sh').read_bytes()).hexdigest() != plan['script_sha256']:
                raise Failure('script_changed', 'The prepared script changed; do not submit it.')
            chosen, _, _ = select_partition(dict(plan['job'], partition=plan['partition']), inspect_site())
            if any(chosen[key] != value for key, value in plan['partition_policy'].items()):
                raise Failure('partition_policy_changed', 'Partition limits or preemption policy changed; review a new plan before submission.')
            run([*submission_args(plan, folder)[:-1], '--test-only', str(folder / 'payload.sh')])
            state['phase'] = 'attempting'
            write_json(state_path, state)
            submitted = run(submission_args(plan, folder), check=False)
            match = re.fullmatch(r'([0-9]+)(?:;[^\s]+)?', submitted.stdout.strip()) if submitted.returncode == 0 else None
            if match:
                state.update(job_id=match[1], phase='submitted')
            else:
                state['phase'] = 'ambiguous'
            write_json(state_path, state)
            result = reconcile(state)
            write_json(state_path, state)
            return result
        if action == 'logs':
            output = {'remote_directory': str(folder)}
            for name in ['slurm.out', 'slurm.err']:
                path = folder / name
                size = path.stat().st_size if path.exists() else 0
                with (path.open('rb') if path.exists() else open(os.devnull, 'rb')) as stream:
                    stream.seek(max(0, size - 65536))
                    content = stream.read(65536).decode('utf-8', errors='replace')
                output[name] = {'path': str(path), 'bytes': size, 'truncated': size > 65536, 'tail': content}
            return output
        result = reconcile(state)
        if action == 'cancel':
            terminal = {'COMPLETED', 'FAILED', 'CANCELLED', 'TIMEOUT', 'NODE_FAIL', 'OUT_OF_MEMORY', 'PREEMPTED', 'BOOT_FAIL', 'DEADLINE'}
            if state['phase'] == 'prepared':
                state['phase'] = 'cancelled'
                result = {'job_id': None, 'state': 'CANCELLED', 'submitted': False}
            elif result['state'].split()[0] not in terminal:
                if not result.get('job_id') or result['state'] == 'UNKNOWN':
                    raise Failure('job_state_unknown', 'Cannot safely cancel an unverified job; inspect scheduler evidence first.')
                state['phase'] = 'cancel_requested'
                write_json(state_path, state)
                run(['scancel', result['job_id']])
                result['cancel_requested'] = True
        elif action != 'status':
            raise ValueError('Unknown native action.')
        write_json(state_path, state)
        return result


if __name__ == '__main__':
    try:
        response = {'ok': True, 'result': operate(json.loads(base64.b64decode(sys.argv[1])))}
    except (Failure, ValueError, OSError, KeyError, subprocess.TimeoutExpired) as error:
        response = {'ok': False, 'error': str(error), 'error_code': getattr(error, 'code', 'native_slurm_error')}
    print('NAIS_TP1_JSON=' + json.dumps(response))
