"""Session-scoped Relay configuration and supported launch combinations."""
from contextlib import contextmanager
from pathlib import Path
import tempfile
import tomllib
from .common import atomic, toml_text, run
from .platforms import RELAY_VERSION


def eligible_hosts(cfg):
    hosts = cfg['hosts']
    if cfg['relay']['enabled'] or cfg['switchyard']['enabled']:
        hosts = [host for host in hosts if host in ['codex', 'claude']]
    if cfg.get('models', {}).get('auth') == 'codex_login':
        hosts = [host for host in hosts if host == 'codex']
    return hosts


@contextmanager
def relay_command(project, cfg, argv, endpoint=None, agent=None):
    version = run(['nemo-relay', '--version'])
    if version not in [RELAY_VERSION, 'nemo-relay ' + RELAY_VERSION]:
        raise RuntimeError(f'Managed Relay sessions require Relay {RELAY_VERSION}; upgrade explicitly before launching.')
    from .infrastructure import generate
    generate(project, cfg)
    with tempfile.TemporaryDirectory(prefix='relay-', dir=project / '.nais') as directory:
        folder = Path(directory)
        document = {}
        if agent:
            document['agents'] = {agent: {'command': argv[0]}}
        override = endpoint or cfg.get('relay', {}).get('upstream', '')
        if override:
            key = 'anthropic_base_url' if (agent or argv[0]) == 'claude' else 'openai_base_url'
            document['upstream'] = {key: override}
        atomic(folder / 'config.toml', toml_text(document))
        source = project / '.nais/models/relay-observability.toml'
        plugins = tomllib.loads(source.read_text()) if source.exists() else {'version': 1}
        from .usage import relay_metering, collect_relay
        meter = None
        try:
            with relay_metering(plugins) as meter:
                atomic(folder / 'plugins.toml', toml_text(plugins))
                yield ['nemo-relay', '--config', str(folder / 'config.toml'), 'run',
                       *(['--agent', agent] if agent else []), '--', *(argv[1:] if agent else argv)]
        finally:
            collect_relay(meter)
