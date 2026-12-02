"""Evidence records for agent implementation reviews, without running workloads."""
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import re

from .common import atomic, load, save

CRITERIA = {
    'requirements': 'Map the request to implemented behavior and outstanding work.',
    'sdk': 'Identify the SDK/version and the API performing the core operation, or the authorized exception.',
    'compatibility': 'Record the actual target, dependencies, and compatibility checks.',
    'isolation': 'Record verified container evidence or the dedicated experiment environment.',
    'correctness': 'Link relevant test commands, results, and baseline comparisons.',
    'claims': 'Check that completion, quality, and speed claims match observed evidence.',
    'reproducibility': 'Record inputs, dependency versions, commands, and artifact locations.',
    'code_quality': 'Keep comments purposeful and validation proportionate to concrete failure risks.',
}
STATUSES = {'passed', 'failed', 'unverified', 'not_applicable'}


def project_file(project, name):
    path = (project / name).resolve()
    if not path.is_relative_to(project.resolve()) or not path.is_file():
        raise ValueError(f'Expected a file inside the project: {name}')
    return path


def create(project, topic, files):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', topic):
        raise ValueError('Use letters, digits, underscores or hyphens for review topics.')
    snapshots = {}
    for name in files:
        path = project_file(project, name)
        snapshots[path.relative_to(project.resolve()).as_posix()] = sha256(path.read_bytes()).hexdigest()
    now = datetime.now().astimezone()
    folder = project / 'history' / now.date().isoformat() / topic / now.strftime('%H%M%S-%f')
    folder.mkdir(parents=True)
    record = {
        'schema_version': 1, 'topic': topic, 'created_at': now.isoformat(),
        'request': '', 'reviewer': '', 'files': snapshots,
        'checks': {key: {'status': 'unverified', 'finding': '', 'evidence': []}
                   for key in CRITERIA},
    }
    path = folder / 'review.json'
    save(path, record)
    check(project, path)
    return path


def check(project, path):
    path = project_file(project, path)
    record = load(path)
    if record.get('schema_version') != 1 or set(record.get('checks', {})) != set(CRITERIA):
        raise ValueError('Unsupported or incomplete review record.')
    issues = []
    failed = False
    if not record.get('request', '').strip() or not record.get('reviewer', '').strip():
        issues.append('Record the request and reviewer.')
    if not record.get('files'):
        issues.append('No implementation files are recorded.')
    for name, expected in record.get('files', {}).items():
        try:
            if sha256(project_file(project, name).read_bytes()).hexdigest() != expected:
                issues.append(f'Implementation changed since review initialization: {name}')
        except ValueError as error:
            issues.append(str(error))
    for key, item in record['checks'].items():
        status = item.get('status')
        if status not in STATUSES:
            raise ValueError(f'Unknown status for {key}: {status}')
        failed |= status == 'failed'
        if status == 'unverified':
            issues.append(f'{key}: unverified')
        elif not item.get('finding', '').strip():
            issues.append(f'{key}: explain the finding or why it does not apply')
        evidence = item.get('evidence', [])
        if not isinstance(evidence, list) or not all(isinstance(name, str) for name in evidence):
            raise ValueError(f'{key}: evidence must be a list of project-relative file paths')
        if status == 'passed' and not evidence:
            issues.append(f'{key}: passed requires evidence files')
        for name in evidence:
            try:
                project_file(project, name)
            except ValueError as error:
                issues.append(f'{key}: {error}')
    outcome = 'failed' if failed else 'unverified' if issues else 'reviewed'
    lines = [f'# Implementation review: {record["topic"]}', '', f'Outcome: **{outcome}**', '',
             'Statuses are supplied by the reviewer. NAIS checks record completeness,',
             'evidence-file existence, and implementation hashes; it does not establish',
             'SDK execution, test success, or the truth of the findings.', '',
             f'Request: {record.get("request", "")}', f'Reviewer: {record.get("reviewer", "")}', '',
             '## Implementation files', '']
    lines += [f'- `{name}` — SHA-256 `{sha}`' for name, sha in record['files'].items()]
    for key, description in CRITERIA.items():
        item = record['checks'][key]
        lines += ['', f'## {key}: {item["status"]}', '', description, '', item.get('finding', '')]
        lines += [f'- Evidence: `{name}`' for name in item.get('evidence', [])]
    if issues:
        lines += ['', '## Outstanding checks', ''] + ['- ' + issue for issue in issues]
    atomic(path.with_suffix('.md'), '\n'.join(lines) + '\n')
    return outcome, issues
