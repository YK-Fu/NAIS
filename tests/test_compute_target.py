import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from nais import tp1


class LoginNodeDetectionTests(unittest.TestCase):
    def test_only_known_linux_login_node_with_site_layout_is_local(self):
        for system, host, expected in [('Linux','TRDC-01',True), ('Linux','cnode3-013',False),
                                       ('Windows','TRDC-01',False), ('Linux','desktop',False)]:
            with self.subTest(host=host,system=system), patch('nais.tp1.platform.system',return_value=system), \
                    patch('socket.gethostname',return_value=host), patch.object(Path,'is_file',return_value=True), \
                    patch.object(Path,'is_dir',return_value=True):
                self.assertEqual(tp1.on_tp1_login_node(),expected)

    def test_local_helper_does_not_require_ssh_or_cloudflared(self):
        response='NAIS_TP1_JSON='+json.dumps({'ok':True,'result':{'username':'fixture'}})
        with patch('nais.tp1.on_tp1_login_node',return_value=True), \
                patch('nais.tp1_ssh.ensure_config') as config, patch('nais.tp1.executable') as client, \
                patch('nais.tp1.execute',return_value=response) as execute:
            result=tp1.remote('trdc01.taipei-1.dev','fixture','identity')
        config.assert_not_called()
        client.assert_not_called()
        self.assertEqual(execute.call_args.args[0][-1],'-')
        self.assertEqual(result['ssh_config']['status'],'local_login_node')

    def test_pc_keeps_actual_ssh_connection(self):
        response='NAIS_TP1_JSON='+json.dumps({'ok':True,'result':{'username':'fixture'}})
        with patch('nais.tp1.on_tp1_login_node',return_value=False), \
                patch('nais.tp1_ssh.ensure_config',return_value={}) as config, \
                patch('nais.tp1.executable',return_value='ssh'), patch('nais.tp1.execute',return_value=response) as execute:
            tp1.remote('trdc01.taipei-1.dev','fixture','identity')
        config.assert_called_once()
        self.assertEqual(execute.call_args.args[0][0],'ssh')


if __name__=='__main__':
    unittest.main()
