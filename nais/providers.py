"""Public API defaults; ordinary agent launches retain their native login flow."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

DEFAULTS = {
    'codex': {'endpoint': 'https://api.openai.com/v1',
              'protocol': 'openai_responses', 'credential_env': 'OPENAI_API_KEY'},
    'claude': {'endpoint': 'https://api.anthropic.com',
               'protocol': 'anthropic_messages', 'credential_env': 'ANTHROPIC_API_KEY'},
}


def endpoint_for(cfg, host):
    models = cfg['models']
    if models.get('agent_defaults') and models.get('auth') != 'codex_login' and host in DEFAULTS:
        return DEFAULTS[host]['endpoint']
    return models['endpoint']


class _NoModelRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def list_models(endpoint, protocol, credential_env):
    """List advertised IDs without sending inference requests or following redirects."""
    base = urlsplit(endpoint)
    if base.scheme not in {'http', 'https'} or not base.hostname or base.username or base.password:
        raise ValueError('Use an HTTP(S) API base URL without embedded credentials.')
    anthropic = protocol == 'anthropic_messages'
    path = base.path.rstrip('/')
    if anthropic and not path.endswith('/v1'):
        path += '/v1'
    url = urlunsplit((base.scheme, base.netloc, path + '/models', base.query, ''))
    headers = {'Accept': 'application/json'}
    key = os.environ.get(credential_env)
    if anthropic:
        headers['anthropic-version'] = '2023-06-01'
        if key:
            headers['x-api-key'] = key
    elif key:
        headers['Authorization'] = 'Bearer ' + key
    opener = build_opener(_NoModelRedirect())
    ids, cursors = [], set()
    while True:
        try:
            with opener.open(Request(url, headers=headers), timeout=15) as response:
                page = json.load(response)
        except HTTPError as error:
            raise RuntimeError(f'Model listing returned HTTP {error.code}; check the endpoint and credential variable.') from None
        except (URLError, OSError):
            raise RuntimeError('Cannot reach the model-list endpoint; check its URL and network connection.') from None
        except (ValueError, UnicodeError):
            raise RuntimeError('The model-list endpoint did not return valid JSON.') from None
        if not isinstance(page, dict) or not isinstance(page.get('data'), list):
            raise RuntimeError('The endpoint did not return a models data list.')
        current = [item['id'] for item in page['data']
                   if isinstance(item, dict) and isinstance(item.get('id'), str) and item['id'].strip()]
        ids.extend(current)
        if not page.get('has_more'):
            break
        cursor = page.get('last_id') or (current[-1] if current else None)
        if not cursor or cursor in cursors:
            raise RuntimeError('The model-list endpoint returned an invalid pagination cursor.')
        cursors.add(cursor)
        url = urlunsplit((base.scheme, base.netloc, path + '/models',
                         '&'.join(filter(None, [base.query, urlencode({'after_id' if anthropic else 'after': cursor})])), ''))
    if not ids:
        raise RuntimeError('The endpoint returned no model IDs for this credential.')
    return list(dict.fromkeys(ids))
