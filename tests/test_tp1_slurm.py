import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from nais import tp1, tp1_slurm as local, tp1_slurm_remote as remote
from nais.common import load, save


def job(**values):
    return dict({'partition': 'auto', 'nodes': 1, 'gpus': 1, 'cpus': 1, 'memory_mb': 1024,
                 'wall_time_minutes': 1, 'total_budget_minutes': 1, 'script_text': '#!/bin/bash\necho test\n'}, **values)


def site():
    node = {'name': 'compute', 'usable': True, 'state': 'MIXED', 'gpus': 8,
            'free_gpus': 7, 'h100': True, 'free_cpus': 8, 'free_memory_mb': 8192}
    part = {'name': 'p04', 'assigned': True, 'allowed': True, 'up': True,
            'exclusive': False, 'max_time_minutes': 1440, 'preempt_mode': 'OFF',
            'grace_seconds': 0, 'nodes': [node]}
    shared = dict(copy.deepcopy(part), name='shared', assigned=False, exclusive=True,
                  max_time_minutes=240, preempt_mode='REQUEUE', grace_seconds=300)
    shared['nodes'][0]['free_gpus'] = 8
    return {'partitions': [part, shared]}


class NativeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.script = self.root / 'job.sh'
        self.script.write_text('#!/bin/bash\necho test\n')
        self.job = {key: value for key, value in job().items() if key != 'script_text'}
        self.job['script'] = str(self.script)
        pwd = SimpleNamespace(getpwuid=lambda _: SimpleNamespace(pw_name='ifu', pw_dir=str(self.root)))
        for context in [patch.dict(sys.modules, {'pwd': pwd}), patch('os.getuid', return_value=7, create=True),
                        patch('nais.tp1_slurm_remote.inspect_site', side_effect=site)]:
            context.start()
            self.addCleanup(context.stop)
        self.token = 'a' * 64
        self.base = {'username': 'ifu', 'token': self.token}
        self.folder = self.root / '.local/state/nais/tp1-jobs' / self.token

    def prepare(self):
        plan = remote.operate(dict(self.base, action='prepare', job=job()))
        self.base['plan_sha256'] = plan['plan_sha256']
        return plan

    def result(self, args, **kwargs):
        if args[0] == 'sbatch' and '--test-only' not in args and '--version' not in args:
            return subprocess.CompletedProcess(args, 0, '123;cluster\n', '')
        if args[0] == 'scontrol':
            return subprocess.CompletedProcess(args, 0,
                f'JobId=123 JobName=nais-{self.token[:32]} UserId=ifu(7) JobState=RUNNING Requeue=0 Restarts=0', '')
        return subprocess.CompletedProcess(args, 0, '', '')

    def test_prepare_is_nonallocating_and_submit_is_once(self):
        with patch.object(remote, 'run', side_effect=self.result) as run:
            plan = self.prepare()
            self.assertEqual(plan['total_gpus'], 1)
            self.assertFalse(any(args[0][0] == 'sbatch' and '--test-only' not in args[0] for args, _ in run.call_args_list))
            first = remote.operate(dict(self.base, action='submit'))
            second = remote.operate(dict(self.base, action='submit'))
            self.assertEqual(first['job_id'], second['job_id'])
            actual = [args[0] for args, _ in run.call_args_list if args[0][0] == 'sbatch' and '--test-only' not in args[0]]
            self.assertEqual(len(actual), 1)
            self.assertIn('--no-requeue', actual[0])
            self.assertIn('--ntasks-per-node=1', actual[0])
            self.assertIn('--time=1', actual[0])
            self.assertIn('--gres=gpu:h100:1', actual[0])

    def test_timeout_leaves_durable_attempt_and_no_second_submit(self):
        def run(args, **kwargs):
            if args[0] == 'sbatch' and '--test-only' not in args:
                raise subprocess.TimeoutExpired(args, 30)
            return self.result(args, **kwargs)
        with patch.object(remote, 'run', side_effect=run):
            self.prepare()
            with self.assertRaises(subprocess.TimeoutExpired):
                remote.operate(dict(self.base, action='submit'))
        self.assertEqual(load(self.folder / 'request.json')['phase'], 'attempting')
        with patch.object(remote, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')) as run:
            self.assertEqual(remote.operate(dict(self.base, action='submit'))['state'], 'UNKNOWN')
            self.assertFalse(any(args[0][0] == 'sbatch' for args, _ in run.call_args_list))

    def test_ambiguous_submit_recovers_by_unique_name(self):
        with patch.object(remote, 'run', side_effect=self.result):
            self.prepare()
        state = load(self.folder / 'request.json')
        state['phase'] = 'ambiguous'
        save(self.folder / 'request.json', state)
        def run(args, **kwargs):
            if args[0] == 'squeue':
                return subprocess.CompletedProcess(args, 0, f'123|nais-{self.token[:32]}|RUNNING\n', '')
            return self.result(args, **kwargs)
        with patch.object(remote, 'run', side_effect=run):
            self.assertEqual(remote.operate(dict(self.base, action='status'))['job_id'], '123')
        self.assertEqual(load(self.folder / 'request.json')['job_id'], '123')

    def test_snapshot_and_plan_cannot_change(self):
        with patch.object(remote, 'run', side_effect=self.result):
            self.prepare()
            with self.assertRaisesRegex(remote.Failure, 'differs'):
                remote.operate(dict(self.base, action='submit', plan_sha256='changed'))
            (self.folder / 'payload.sh').write_text('#!/bin/bash\necho changed')
            with self.assertRaisesRegex(remote.Failure, 'script changed'):
                remote.operate(dict(self.base, action='submit'))

    def test_scheduler_directives_and_non_bash_are_rejected(self):
        for script in ['#!/bin/bash\n#SBATCH --array=1-9\n', '#!/usr/bin/python3\nprint(1)']:
            with self.subTest(script=script), self.assertRaises(ValueError):
                remote.operate(dict(self.base, action='prepare', job=job(script_text=script)))

    def test_partition_policy_change_prevents_submission(self):
        with patch.object(remote, 'run', side_effect=self.result) as run:
            self.prepare()
            changed = site()
            changed['partitions'][0]['grace_seconds'] = 10
            with patch.object(remote, 'inspect_site', return_value=changed), self.assertRaisesRegex(remote.Failure, 'policy changed'):
                remote.operate(dict(self.base, action='submit'))
            self.assertFalse(any(args[0][0] == 'sbatch' and '--test-only' not in args[0] for args, _ in run.call_args_list))

    def test_cancel_checks_identity_and_targets_one_job(self):
        with patch.object(remote, 'run', side_effect=self.result) as run:
            self.prepare()
            remote.operate(dict(self.base, action='submit'))
            remote.operate(dict(self.base, action='cancel'))
            self.assertIn(unittest.mock.call(['scancel', '123']), run.call_args_list)
        with patch.object(remote, 'run', return_value=subprocess.CompletedProcess([], 0,
                          'UserId=other(8) JobName=other JobState=RUNNING', '')) as run:
            with self.assertRaisesRegex(remote.Failure, 'owner/name'):
                remote.operate(dict(self.base, action='cancel'))
            self.assertFalse(any(args[0][0] == 'scancel' for args, _ in run.call_args_list))

    def test_prepared_cancel_and_bounded_logs(self):
        with patch.object(remote, 'run', side_effect=self.result) as run:
            self.prepare()
            result = remote.operate(dict(self.base, action='cancel'))
            self.assertEqual(result['submitted'], False)
            self.assertFalse(any(args[0][0] == 'scancel' for args, _ in run.call_args_list))
        (self.folder / 'slurm.out').write_bytes(b'x' * 70000)
        logs = remote.operate(dict(self.base, action='logs'))
        self.assertTrue(logs['slurm.out']['truncated'])
        self.assertEqual(len(logs['slurm.out']['tail']), 65536)
        self.assertEqual(logs['slurm.err']['bytes'], 0)

    def test_partition_assignment_capacity_shared_and_limits(self):
        self.assertEqual(remote.select_partition(job(), site())[0]['name'], 'p04')
        for field, value in [('free_gpus', 0), ('usable', False), ('free_memory_mb', 0)]:
            data = site()
            data['partitions'][0]['nodes'][0][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(remote.Failure, 'whole node'):
                remote.select_partition(job(), data)
            with self.assertRaises(remote.Failure):
                remote.select_partition(job(partition='assigned'), data)
        partition, warnings, reason = remote.select_partition(job(gpus=8), site())
        self.assertEqual(partition['name'], 'shared')
        self.assertTrue(warnings and reason)
        with self.assertRaises(remote.Failure):
            remote.select_partition(job(partition='p99'), site())
        with self.assertRaises(remote.Failure):
            remote.select_partition(job(partition='shared', gpus=8, wall_time_minutes=241), site())

    def test_validation_at_local_boundary(self):
        self.assertIn('script_text', local.job_specification(self.job))
        for extra in [{'nodes': True}, {'gpus': -1}, {'wall_time_minutes': 2}, {'array': '1-9'},
                      {'workload': '/remote.sh'}, {'working_directory': 'relative'}, {'qos': '--evil'}]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                local.job_specification(dict(self.job, **extra))

    def test_native_default_without_openresearch_or_site_adapter(self):
        save(self.root / '.nais/tp1.json', {'submission': {'owner': 'openresearch', 'command': ['missing-orx']}})
        (self.root / '.nais/openresearch-cli.lock').write_text('active')
        with patch('nais.tp1_slurm.submit', return_value={'backend': 'native'}) as submit:
            result = tp1.submit(self.root, 'tp1', 'ifu', 'prepare', 'new', self.job)
        self.assertEqual(result['backend'], 'native')
        submit.assert_called_once()

    def test_old_adapter_requests_keep_owner_and_cannot_switch(self):
        save(self.root / '.nais/tp1-submissions/old.json', {'adapter': {'owner': 'openresearch'}})
        with patch('nais.tp1._submit_adapter', return_value={}) as submit:
            tp1.submit(self.root, 'tp1', 'ifu', 'status', 'old')
        submit.assert_called_once()
        with self.assertRaisesRegex(tp1.ToolError, 'another backend'):
            tp1.submit(self.root, 'tp1', 'ifu', 'status', 'old', backend='native')

    def test_local_ambiguous_and_auth_pending_do_not_resubmit(self):
        readiness = {'status': 'ready', 'ssh_config': {}}
        with patch('nais.tp1.preflight', return_value=readiness), patch.object(local, 'call_remote', return_value={'plan_sha256': 'hash'}):
            local.submit(self.root, 'tp1', 'ifu', 'prepare', 'new', self.job)
        path = self.root / '.nais/tp1-submissions/new.json'
        state = load(path)
        with patch('nais.tp1.preflight', return_value={'status': 'user_action_required'}), patch.object(local, 'call_remote') as run:
            local.submit(self.root, 'tp1', 'ifu', 'submit', 'new')
            run.assert_not_called()
            self.assertEqual(load(path), state)
        with patch('nais.tp1.preflight', return_value=readiness), patch.object(local, 'call_remote', side_effect=tp1.ToolError('timeout', 'timeout')):
            with self.assertRaises(tp1.ToolError):
                local.submit(self.root, 'tp1', 'ifu', 'submit', 'new')
        self.assertEqual(load(path)['status'], 'ambiguous')
        with patch('nais.tp1.preflight') as check, self.assertRaises(tp1.ToolError):
            local.submit(self.root, 'tp1', 'ifu', 'submit', 'new')
        check.assert_not_called()

    def test_remote_payload_uses_stdin_and_clears_sbatch_overrides(self):
        with patch('nais.tp1_ssh.ensure_config', return_value={}), patch('nais.tp1.executable', return_value='ssh'), \
                patch('nais.tp1.execute', return_value='NAIS_TP1_JSON={"ok":true,"result":{}}') as execute:
            tp1.remote('tp1', 'ifu', 'prepare', _implementation='tp1_slurm_remote.py', script_text='x' * 100000)
        self.assertEqual(execute.call_args.args[0][-1], 'python3 -')
        self.assertGreater(len(execute.call_args.kwargs['input']), 100000)
        with patch.object(remote.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')) as run:
            remote.run(['sbatch', '--version'])
        self.assertIn('unset "$key"', run.call_args.args[0][2])


if __name__ == '__main__':
    unittest.main()
