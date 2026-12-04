from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from nais import environment, tp1_mcp


class EnvironmentToolTests(unittest.TestCase):
    def test_empty_project_discovery_creates_nothing_and_connects_nowhere(self):
        with tempfile.TemporaryDirectory() as temporary, patch('nais.tp1.execute') as execute:
            project=Path(temporary)/'not-created'
            result=tp1_mcp.call(project,'nais_environment',{})
            self.assertFalse(project.exists())
        execute.assert_not_called()
        self.assertFalse(result['tp1']['authentication_verified'])
        self.assertFalse(result['scheduler']['allocation_verified'])
        self.assertFalse(result['gui']['verified'])

    def test_wsl_and_scheduler_are_labelled_as_hints(self):
        with tempfile.TemporaryDirectory() as temporary, patch('nais.environment.is_wsl',return_value=True), \
                patch.dict('os.environ',{'SLURM_JOB_ID':'fixture-job'}), \
                patch('nais.environment.on_tp1_login_node',return_value=False):
            result=environment.inspect(Path(temporary))
        self.assertEqual(result['gui']['browser_route'],'windows_default')
        self.assertEqual(result['scheduler']['allocation_hints']['SLURM_JOB_ID'],'fixture-job')
        self.assertEqual(result['tp1']['submission_route'],'ssh')

    def test_returns_only_compute_preferences_not_connection_secrets(self):
        with tempfile.TemporaryDirectory() as temporary:
            project=Path(temporary);(project/'.nais').mkdir()
            (project/'.nais/project.toml').write_text('[compute]\ntarget="other cluster"\nsubmission="slurm"\nconnection="private fixture"\n')
            result=environment.inspect(project)
        self.assertEqual(result['project']['compute'],{'target':'other cluster','submission':'slurm'})
        self.assertNotIn('private fixture',str(result))

    def test_schema_readonly_and_rejects_unadvertised_arguments(self):
        schema=next(tool for tool in tp1_mcp.tool_list() if tool['name']=='nais_environment')
        self.assertTrue(schema['annotations']['readOnlyHint'])
        self.assertEqual(schema['inputSchema']['required'],[])
        with self.assertRaises(ValueError):tp1_mcp.call(Path.cwd(),'nais_environment',{'host':'remote'})


if __name__=='__main__':unittest.main()
