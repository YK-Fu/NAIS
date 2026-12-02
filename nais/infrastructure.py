"""Generate explicit, reviewable provider and observability settings."""
import json
import os
import shutil
from .common import atomic, run, toml_text
from .switchyard import config_path, deployment


def generate(project, cfg):
    folder = project / '.nais/models'
    if cfg['switchyard']['enabled'] and cfg['switchyard'].get('preset') != 'custom_config':
        atomic(folder / 'switchyard.toml', toml_text(deployment(cfg)))
    if cfg['relay']['enabled']:
        obs = cfg['observability']
        lines = ['version = 1', '[[components]]', 'kind = "observability"',
                 'enabled = ' + str(obs['mode'] != 'disabled').lower(),
                 '[components.config]', 'version = 4',
                 'enable_full_payloads = ' + str(obs['full_payloads']).lower()]
        if obs['mode'] in ['local', 'both']:
            lines += ['[components.config.atof]', 'enabled = true',
                      '[[components.config.atof.sinks]]', 'type = "file"',
                      'output_directory = ' + json.dumps(str(project / '.nais/traces')),
                      'filename = "events.jsonl"', 'mode = "append"']
        if obs['mode'] in ['otel', 'both']:
            lines += ['[components.config.opentelemetry]', 'enabled = true',
                      '[[components.config.opentelemetry.endpoints]]', 'type = "gen_ai"',
                      'endpoint = ' + json.dumps(obs['endpoint']), 'transport = "http_binary"',
                      'service_name = "nais"']
            if obs.get('credential_env'):
                lines += ['[components.config.opentelemetry.endpoints.header_env]',
                          'authorization = ' + json.dumps(obs['credential_env'])]
        if obs['mode'] != 'disabled' and not obs['full_payloads']:
            lines += ['[[components]]', 'kind = "pii_redaction"', 'enabled = true',
                      '[components.config]', 'version = 1', 'mode = "builtin"',
                      '[components.config.builtin]', 'preset = "trajectory_context"']
        atomic(folder / 'relay-observability.toml', '\n'.join(lines) + '\n')
    atomic(folder / 'CONNECTION.txt', 'Generated files are reviewable templates. They are not automatically activated in global agent settings.\n'
           'Relay: NAIS uses project-scoped exporters for each CLI session. Pre-existing global agent hooks are not modified.\n'
           'Relay + Switchyard: NAIS wraps CLI requests through Relay into the session-owned standalone Switchyard gateway. Native plugins are not installed.\n'
           'Standalone Switchyard: NAIS starts a loopback gateway for the CLI session and stops it on exit. Provider URLs identify upstream services.\n'
           'Run nais doctor afterward; live integrations remain unverified until a model request and trace are inspected.\n')


def diagnostics(project, cfg):
    result = {}
    models = cfg.get('models', {})
    for name in ['nemo-relay', 'switchyard-server']:
        if shutil.which(name):
            result[name] = run([name, '--version'])
    path = config_path(project, cfg)
    if cfg['switchyard']['enabled'] and path.exists() and shutil.which('switchyard-server'):
        env = models.get('credential_env', '')
        if env and cfg['switchyard'].get('preset') != 'custom_config' and models.get('auth', 'api_key') == 'api_key' and not os.environ.get(env):
            result['switchyard_config'] = f'credential required: {env}'
        else:
            result['switchyard_config'] = run(['switchyard-server', '--config', path, '--dry-run'])
    result['live_integration'] = 'unverified: validate the chosen GUI/CLI provider and trace path before research'
    return result


def activate_relay(project, cfg):
    """Prepare project-owned exporters without installing global agent hooks."""
    from .common import save
    generate(project, cfg)
    save(project / '.nais/infrastructure-state.json',
         {'configured': True, 'live_verified': False, 'integration': 'managed_proxy_chain',
          'global_integrations': 'unmanaged; pre-existing agent hooks are preserved'})
