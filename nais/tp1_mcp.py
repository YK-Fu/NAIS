"""MCP 2025-06-18 newline-delimited stdio tools, also callable from the CLI."""
import inspect
import json
import sys

from . import tp1
from .environment import inspect as inspect_environment


def field(description, *, enum=None, kind='string', default=None):
    value = {'type': kind, 'description': description}
    if enum:
        value['enum'] = enum
    if default is not None:
        value['default'] = default
    return value


CONNECTION = {'host': field('Native SSH-config alias or TP-1 hostname; no user@ or options. Configuration is checked/repaired before connecting.'),
              'username': field('User-supplied Linux account; updates the target SSH entry and is verified on the actual connection.'),
              'email': field('Optional registered email for browser handoff if authentication has expired. Never persisted. No codes/MFA in API arguments.')}
TOOLS = {
    'nais_environment': (inspect_environment, 'Read-only discovery of the current agent host: OS, WSL, installed client paths, GUI hints, scheduler environment hints, configured compute target and TP-1 login-node candidate. No SSH, browser, installation or configuration changes. Authentication/allocation/GUI readiness remain unverified; use tp1_preflight for actual TP-1 checks.', {}),
    'tp1_preflight': (tp1.preflight, 'Check/repair settings and verify login for a TP-1 operation. Report missing software/extensions without installing. '
                      'Authentication failures return user_action_required. With email, opens the preferred browser; cloudflared may also initiate SSO during SSH checks. '
                      'Does not upload, open editors or submit jobs.', {
        **CONNECTION, 'operation': field('Operation whose prerequisites to check.', enum=['login', 'upload', 'editor', 'submit'], default='login'),
        'backend': field('Submission checks default to native Slurm; OpenResearch only when explicitly selected.', enum=['native', 'openresearch']),
        'application': field('Editor to check for operation=editor.', enum=['vscode', 'cursor'], default='vscode')}),
    'tp1_login': (tp1.login, 'Ensure native TP-1 SSH configuration matches the requested account, then check SSH or open Edge/Chrome for user-entered email/code/MFA. '
                  'WSL always uses the Windows default browser, including cloudflared prompts. '
                  'Creates/updates only target entries with a backup. Requires installed SSH/cloudflared; does not automate email forms or collect OTPs.', {
        **CONNECTION, 'action': field('configure only ensures local SSH config; check also verifies remote identity; browser opens login. These actions may repair SSH config.', enum=['check', 'configure', 'browser'], default='check'),
        'hostname': field('configure only: explicit TP-1 DNS hostname for an alias or intentional remapping.'),
        'email': field('Registered email: required for browser action, optional automatic browser handoff on check. Never persisted.')}),
    'tp1_upload': (tp1.upload, 'Upload a local file/directory directly to TP-1 using native rsync, otherwise SFTP. '
                   'Checks identity, reserves a new destination, preserves partial data, verifies SHA-256 and logs evidence. '
                   'Never overwrites existing paths. For TB-scale data first agree on hashing cost; this tool fully hashes.', {
        **CONNECTION, 'source': field('Absolute source path on the tool host, without symlinks.'),
        'destination': field('home, or an existing absolute remote shared/custom directory. Creates source basename inside it.')}),
    'tp1_editor': (tp1.editor, 'Verify SSH and the editor Remote-SSH extension, then open a new native VS Code/Cursor window. '
                   'Reports launch separately from UI/terminal verification; first-time terminal setup may require the manual reference. '
                   'Use a login host or an already-authorized allocated node; never creates allocations.', {
        **CONNECTION, 'folder': field('home or an existing absolute remote directory.', default='home'),
        'application': field('Requested native editor.', enum=['vscode', 'cursor'], default='vscode')}),
    'tp1_submit': (tp1.submit, 'Preferred tool for TP-1 jobs: native Slurm over SSH by default, with no OpenResearch dependency or external adapter. '
                   'Prepare snapshots a Bash script, verifies assignment/capacity/limits and runs sbatch --test-only without submitting. '
                   'Show its summary/warnings before authorized submit. Submission is at most once, --no-requeue; inspect status after disconnects. '
                   'Existing requests retain their original backend; OpenResearch is an explicit optional path.', {
        **CONNECTION, 'action': field('prepare, submit, status; native also supports cancel and logs. Logs return up to 64 KiB per output with truncation metadata.', enum=['prepare', 'submit', 'status', 'cancel', 'logs']),
        'backend': field('Defaults to native for NEW requests. Omit for existing requests to preserve their recorded owner; select openresearch explicitly for that workflow.', enum=['native', 'openresearch']),
        'request_id': field('Stable unique ID for this job, 1-80 letters/digits/_/-. Reuse for status.'),
        'job': field('prepare only: nodes, gpus PER NODE, wall_time_minutes, total_budget_minutes; native needs exactly one of script (absolute LOCAL Bash file) or workload (absolute REMOTE Bash file). Optional partition (auto/assigned/shared), cpus per task, memory_mb per node, working_directory, account, qos. No embedded #SBATCH directives. OpenResearch uses its configured workload reference.', kind='object')}),
}


def tool_list():
    result = []
    for name, (function, description, properties) in TOOLS.items():
        required = [key for key, parameter in inspect.signature(function).parameters.items()
                    if key != 'project' and parameter.default is inspect.Parameter.empty]
        result.append({'name': name, 'description': description,
                       'inputSchema': {'type': 'object', 'properties': properties,
                                       'required': required, 'additionalProperties': False},
                       'annotations': {'readOnlyHint': name == 'nais_environment', 'destructiveHint': name == 'tp1_submit',
                                       'idempotentHint': name == 'nais_environment', 'openWorldHint': name != 'nais_environment'}})
    return result


def call(project, name, arguments):
    if name not in TOOLS:
        raise ValueError('Unknown TP-1 tool: ' + str(name))
    function, _, properties = TOOLS[name]
    if not isinstance(arguments, dict) or arguments.keys() - properties.keys():
        raise ValueError('Expected an argument object containing only the advertised properties.')
    for key, value in arguments.items():
        definition = properties[key]
        expected = dict if definition['type'] == 'object' else str
        if not isinstance(value, expected) or (expected is str and (not value or any(c in value for c in '\0\r\n'))):
            raise ValueError(f'Invalid {key}: expected a nonempty {definition["type"]} without control characters.')
        if 'enum' in definition and value not in definition['enum']:
            raise ValueError('Unsupported value for ' + key)
    try:
        inspect.signature(function).bind(project, **arguments)
    except TypeError as error:
        raise ValueError(str(error)) from None
    return function(project, **arguments)


def serve(project, incoming=None, outgoing=None):
    incoming, outgoing = incoming or sys.stdin, outgoing or sys.stdout
    initialized = False
    ready = False
    for line in incoming:
        identifier = None
        try:
            message = json.loads(line)
            if not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or not isinstance(message.get('method'), str):
                raise ValueError('Invalid JSON-RPC request.')
            identifier = message.get('id')
            method, params = message['method'], message.get('params', {})
            if not isinstance(params, dict):
                raise ValueError('params must be an object.')
            if 'id' not in message:
                if method == 'notifications/initialized' and initialized:
                    ready = True
                continue
            if method == 'initialize':
                result = {'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}},
                          'serverInfo': {'name': 'nais-tp1', 'version': '0.1.0'},
                          'instructions': 'Prefer tp1_submit with its default native backend for new TP-1 jobs. OpenResearch is optional; never switch existing requests between backends. TP-1 actions require relevant user authorization. Tool launch results do not prove GUI or Slurm terminal readiness.'}
                initialized = True
            elif method == 'ping':
                result = {}
            elif not ready:
                raise ValueError('Initialize and send notifications/initialized before using tools.')
            elif method == 'tools/list':
                result = {'tools': tool_list()}
            elif method == 'tools/call':
                try:
                    value = call(project, params.get('name'), params.get('arguments', {}))
                    result = {'content': [{'type': 'text', 'text': json.dumps(value)}],
                              'structuredContent': value, 'isError': False}
                except (tp1.ToolError, OSError, ValueError) as error:
                    value = {'error': getattr(error, 'code', 'invalid_arguments'), 'message': str(error),
                             **getattr(error, 'details', {})}
                    result = {'content': [{'type': 'text', 'text': json.dumps(value)}],
                              'structuredContent': value, 'isError': True}
            else:
                outgoing.write(json.dumps({'jsonrpc': '2.0', 'id': identifier,
                                           'error': {'code': -32601, 'message': 'Method not found'}}) + '\n')
                outgoing.flush()
                continue
            response = {'jsonrpc': '2.0', 'id': identifier, 'result': result}
        except json.JSONDecodeError:
            response = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}}
        except ValueError as error:
            response = {'jsonrpc': '2.0', 'id': identifier, 'error': {'code': -32600, 'message': str(error)}}
        outgoing.write(json.dumps(response) + '\n')
        outgoing.flush()
