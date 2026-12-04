import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from nais import tp1_orx
from nais.common import load, save


class OpenResearchAdapterTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config_path = self.root / 'config.json'
        self.config = {'host': 'tp1', 'username': 'ifu', 'partition': 'p04',
                       'experiment_id': 'exp-one', 'source': str(self.root), 'commit': 'abc'}
        save(self.config_path, self.config)
        self.job = {'nodes': 1, 'gpus': 1, 'wall_time_minutes': 1, 'total_budget_minutes': 1,
                    'partition': 'p04', 'workload': 'exp-one'}
        self.request = {'host': 'tp1', 'username': 'ifu', 'job': self.job, 'request_id': 'minute-one'}

    def test_budget_and_commit_are_bound_before_submission(self):
        with self.assertRaises(ValueError):
            tp1_orx.validate(dict(self.request, job=dict(self.job, gpus=2)), self.config)
        with self.assertRaises(ValueError):
            tp1_orx.validate(dict(self.request, job=dict(self.job, gpu_type='a100')), self.config)
        with patch('nais.tp1_orx.execute', side_effect=['', 'different-commit']), self.assertRaises(ValueError):
            tp1_orx.validate(self.request, self.config)

    def test_site_requires_assigned_group_and_idle_capacity(self):
        with patch('nais.tp1_orx.target', return_value=['ssh']), \
                patch('nais.tp1_orx.execute', return_value='ifu p03\nup|idle|gpu:h100:8\n'):
            with self.assertRaises(ValueError):
                tp1_orx.site(self.request, self.config)
        with patch('nais.tp1_orx.target', return_value=['ssh']), \
                patch('nais.tp1_orx.execute', return_value='ifu p04\nup|alloc|gpu:h100:8\n'):
            with self.assertRaises(ValueError):
                tp1_orx.site(self.request, self.config)

    def test_prepared_plan_is_required_and_only_one_orx_launch_is_permitted(self):
        with patch('nais.tp1_orx.validate', return_value='abc'), patch('nais.tp1_orx.site', return_value={'available': True}), \
                patch('nais.tp1_orx.status', return_value={'runId': None}) as status, \
                patch('nais.tp1_orx.executable', return_value='orx'), patch('nais.tp1_orx.execute') as execute:
            plan = tp1_orx.operate(self.root, self.config_path, dict(self.request, action='prepare'))
            execute.assert_not_called()
            status.side_effect = [{'runId': None}, {'runId': 'run-one', 'status': 'queued'}]
            result = tp1_orx.operate(self.root, self.config_path, dict(self.request, action='submit', previous=plan))
            self.assertEqual(result['job_id'], 'run-one')
            command = execute.call_args.args[0]
            self.assertIn('60s', command)
            self.assertIn('h100:1', command)
            self.assertNotIn('--force', command)
            status.side_effect = None
            status.return_value = {'runId': 'run-one'}
            with self.assertRaises(ValueError):
                tp1_orx.operate(self.root, self.config_path, dict(self.request, action='submit', previous=plan))
            execute.assert_called_once()

    def test_attempt_survives_an_unknown_launch_outcome(self):
        with patch('nais.tp1_orx.validate', return_value='abc'), patch('nais.tp1_orx.site', return_value={}), \
                patch('nais.tp1_orx.status', return_value={'runId': None}), \
                patch('nais.tp1_orx.executable', return_value='orx'), patch('nais.tp1_orx.execute', side_effect=RuntimeError('disconnected')):
            plan = tp1_orx.operate(self.root, self.config_path, dict(self.request, action='prepare'))
            with self.assertRaises(RuntimeError):
                tp1_orx.operate(self.root, self.config_path, dict(self.request, action='submit', previous=plan))
        state = load(self.root / '.nais/tp1-orx-requests/minute-one.json')
        self.assertEqual(state['phase'], 'attempting')


if __name__ == '__main__':
    unittest.main()
