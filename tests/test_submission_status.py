from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from nais import tp1, tp1_slurm
from nais.common import save


class SubmissionStatusTests(unittest.TestCase):
    def test_scheduler_state_is_separate_from_submission_phase(self):
        for scheduler in ['RUNNING', 'PENDING', 'COMPLETED', 'CANCELLED', 'FAILED']:
            with self.subTest(scheduler=scheduler), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                save(root / '.nais/tp1-submissions/job.json', {
                    'backend': 'native', 'host': 'fixture', 'username': 'fixture',
                    'token': 'token', 'status': 'submitted', 'job_id': '123',
                    'plan': {'plan_sha256': 'a' * 64}})
                with patch('nais.tp1.preflight', return_value={'status': 'ready', 'ssh_config': {}}), \
                        patch('nais.tp1_slurm.call_remote', return_value={'job_id': '123', 'state': scheduler}), \
                        patch('nais.tp1.audit', return_value='fixture'):
                    result = tp1_slurm.submit(root, 'fixture', 'fixture', 'status', 'job')
                    self.assertEqual(result['job_state'], scheduler)
                    self.assertEqual(result['status'], scheduler.lower())
                    self.assertEqual(result['submission_phase'], 'submitted')
                    with self.assertRaises(tp1.ToolError):
                        tp1_slurm.submit(root, 'fixture', 'fixture', 'submit', 'job')
