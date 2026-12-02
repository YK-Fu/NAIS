"""Session-local token accounting; persist counters, never conversation payloads."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import signal
from threading import Thread
from uuid import uuid4
from urllib.request import urlopen

from .common import save


_current = ContextVar('nais_usage', default=None)
FIELDS = ('calls', 'input', 'output', 'cached', 'cache_write', 'reasoning', 'routing_calls')


def merge(destination, source):
    for model, counts in source.items():
        row = destination.setdefault(model, dict.fromkeys(FIELDS, 0))
        for key in FIELDS:
            row[key] += counts.get(key, 0)


def switchyard_counts(snapshot, model_ids=None):
    result = {}
    for section, routing in [(snapshot, False), (snapshot.get('classifier', {}), True)]:
        for model, row in section.get('models', {}).items():
            model = (model_ids or {}).get(model, model)
            merge(result, {model: {
                'calls': row['calls'], 'input': row['prompt_tokens'],
                'output': row['completion_tokens'], 'cached': row['cached_tokens'],
                'cache_write': row['cache_creation_tokens'], 'reasoning': row['reasoning_tokens'],
                'routing_calls': row['calls'] if routing else 0}})
    return result


def relay_event(event, result, seen):
    if event.get('scope_category') != 'end' or event.get('name') not in {
            'openai.responses', 'openai.chat_completions', 'anthropic.messages'}:
        return 0
    identifier = event.get('uuid')
    if identifier and identifier in seen:
        return 0
    if identifier:
        seen.add(identifier)
    data = event.get('data') or {}
    usage = data.get('usage')
    if not isinstance(usage, dict) or not any(key in usage for key in ('input_tokens', 'prompt_tokens')) \
            or not any(key in usage for key in ('output_tokens', 'completion_tokens')):
        return 1
    model = data.get('model') or event.get('category_profile', {}).get('model_name') or '(unknown model)'
    inputs = usage.get('input_tokens', usage.get('prompt_tokens', 0))
    outputs = usage.get('output_tokens', usage.get('completion_tokens', 0))
    details = usage.get('input_tokens_details') or usage.get('prompt_tokens_details') or {}
    cached = usage.get('cache_read_input_tokens', details.get('cached_tokens', 0))
    writes = usage.get('cache_creation_input_tokens', details.get('cache_write_tokens', 0))
    if event['name'] == 'anthropic.messages':
        inputs += cached + writes
    output_details = usage.get('output_tokens_details') or usage.get('completion_tokens_details') or {}
    merge(result, {model: {'calls': 1, 'input': inputs, 'output': outputs,
                         'cached': cached, 'cache_write': writes,
                         'reasoning': output_details.get('reasoning_tokens', 0)}})
    return 0


def collect_gateway(endpoint, model_ids):
    session = _current.get()
    if session is None:
        return
    session['source'] = 'switchyard'
    try:
        with urlopen(endpoint + '/v1/stats', timeout=3) as response:
            snapshot = json.load(response)
        session['models'] = switchyard_counts(snapshot, model_ids)
        session['notes'] = ['Provider-reported tokens; missing provider usage cannot be reconstructed.']
        if snapshot.get('total_errors') or snapshot.get('classifier', {}).get('total_errors'):
            session['partial'] = True
            session['notes'].append('Requests failed; their unreported token usage is unknown.')
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        session['notes'] = ['Switchyard usage unavailable (' + type(error).__name__ + ').']
        session['available'] = False
    else:
        session['available'] = True


@contextmanager
def relay_metering(document):
    """Consume Relay events in memory; retain only token counters."""
    session = _current.get()
    if session is None or session['expects_gateway']:
        yield None
        return
    meter = {'models': {}, 'missing': 0, 'seen': set()}
    route = '/' + uuid4().hex
    class Collector(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path != route:
                self.send_error(404)
                return
            try:
                length = int(self.headers.get('Content-Length', 0))
                if not 0 < length <= 64 * 1024 * 1024:
                    raise ValueError('Invalid event size')
                event = json.loads(self.rfile.read(length))
                meter['missing'] += relay_event(event, meter['models'], meter['seen'])
            except (ValueError, TypeError, AttributeError):
                meter['missing'] += 1
            self.send_response(200)
            self.send_header('Content-Length', '0')
            self.end_headers()

        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def log_message(self, *args):
            pass

    components = document['components']
    observer = next(component for component in components if component['kind'] == 'observability')
    if not observer.get('enabled'):
        observer['config']['enable_full_payloads'] = False
    observer['enabled'] = True
    config = observer['config']
    atof = config.setdefault('atof', {})
    atof['enabled'] = True
    if not config.get('enable_full_payloads') and not any(c['kind'] == 'pii_redaction' for c in components):
        components.append({'kind': 'pii_redaction', 'enabled': True, 'config': {
            'version': 1, 'mode': 'builtin', 'builtin': {'preset': 'trajectory_context'}}})
    with HTTPServer(('127.0.0.1', 0), Collector) as server:
        port = server.server_address[1]
        atof.setdefault('sinks', []).append({'type': 'stream', 'transport': 'http_post',
                                           'url': f'http://127.0.0.1:{port}{route}'})
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': .05}, daemon=True)
        thread.start()
        try:
            yield meter
        finally:
            server.shutdown()
            thread.join()


def collect_relay(meter):
    session = _current.get()
    if session is None or meter is None:
        return
    session['source'] = 'relay'
    session['models'] = meter['models']
    session['available'] = bool(meter['models'])
    session['notes'] = ['Provider-reported outer requests only; upstream internal routing is not visible.']
    if not session['models']:
        session['notes'].append('No completed model calls with reported usage were observed.')
    if meter['missing']:
        session['partial'] = True
        session['notes'].append(f"{meter['missing']} events had missing or unreadable usage; totals are partial.")


def table(title, models):
    print(title)
    tokens, details = [], []
    for model, row in sorted(models.items()):
        tokens.append([model, row['input'], row['output'], row['input'] + row['output'], row['calls']])
        details.append([model, row['cached'], row['cache_write'], row['reasoning'], row['routing_calls']])

    def render(headers, rows):
        formatted = [[str(row[0]), *(f'{value:,}' for value in row[1:])] for row in rows]
        widths = [max(len(row[index]) for row in [headers, *formatted]) for index in range(len(headers))]
        def line(row):
            return '  ' + '  '.join(value.ljust(width) if index == 0 else value.rjust(width)
                                   for index, (value, width) in enumerate(zip(row, widths)))
        print(line(headers))
        print('  ' + '  '.join('-' * width for width in widths))
        for row in formatted:
            print(line(row))

    render(['Model', 'Input', 'Output', 'Total', 'Calls'], tokens)
    print('\n  Breakdown (included above):')
    render(['Model', 'Cache read', 'Cache write', 'Reasoning', 'Internal calls'], details)
    inputs = sum(row['input'] for row in models.values())
    outputs = sum(row['output'] for row in models.values())
    print(f'\n  Total: {inputs + outputs:,} tokens ({inputs:,} input + {outputs:,} output)\n')


def finish(project, record):
    folder = project / '.nais/usage/sessions'
    record['ended'] = datetime.now().astimezone().isoformat()
    print('\nNAIS token usage (reported tokens)')
    if record['available']:
        table('This session:', record['models'])
    else:
        print('This session: unavailable.')
    for note in record['notes']:
        print('  ' + note)
    save(folder / (record['id'] + '.json'), record)
    totals, unavailable, partial, unreadable, first = {}, 0, 0, 0, record['started']
    for path in folder.glob('*.json'):
        try:
            previous = json.loads(path.read_text(encoding='utf-8'))
            merge(totals, previous['models'])
            unavailable += not previous['available']
            partial += previous.get('partial', False)
            first = min(first, previous['started'])
        except (OSError, ValueError, KeyError, TypeError):
            unreadable += 1
    table(f'Project tracked total (since {first[:10]}):', totals)
    if unavailable or partial or unreadable:
        print(f'  Partial: {unavailable} sessions without usage; {partial} incomplete sessions; {unreadable} unreadable records.')
    print('Cache counts are included in input; reasoning is included in output. Earlier sessions are not backfilled.')
    print('Details omitted by the provider/Relay appear as 0 reported; actual usage may be higher.')
    print('Counters: ' + str(folder))


@contextmanager
def usage_session(project, cfg):
    record = {'id': uuid4().hex, 'started': datetime.now().astimezone().isoformat(),
              'expects_gateway': cfg['switchyard']['enabled'], 'source': 'unavailable',
              'available': False, 'partial': False, 'models': {},
              'notes': ['Usage requires a managed Relay/Switchyard CLI session that reports tokens.']}
    token = _current.set(record)
    handlers = {number: signal.getsignal(number) for number in
                [signal.SIGTERM, *([signal.SIGHUP] if hasattr(signal, 'SIGHUP') else [])]}
    def stop(number, frame):
        raise SystemExit(128 + number)
    for number in handlers:
        signal.signal(number, stop)
    try:
        yield record
    finally:
        _current.reset(token)
        for number, handler in handlers.items():
            signal.signal(number, handler)
        try:
            finish(project, record)
        except (OSError, ValueError, TypeError) as error:
            print('\nNAIS: token summary could not be saved (' + type(error).__name__ + ').')
