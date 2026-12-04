import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import sys
from .common import config, load, lock, save, atomic
from . import skills
from .setup import wizard, install, yes, validate
from .platforms import inspect, remove_legacy_schedule, refresh_windows_path
from .launch import launch
from .infrastructure import generate, diagnostics


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '__open_browser':
        from .browser import main as browser_main
        raise SystemExit(browser_main(sys.argv[2:]))
    refresh_windows_path()
    if len(sys.argv) > 2 and sys.argv[1] == '__openresearch_bridge':
        from .openresearch import bridge_main
        raise SystemExit(bridge_main(sys.argv[2], sys.argv[3:]))
    from .runtime import default_project
    parser = argparse.ArgumentParser(prog='nais')
    parser.add_argument('--project', type=Path, default=default_project())
    commands = parser.add_subparsers(dest='command')
    setup = commands.add_parser('configure')
    setup.add_argument('--non-interactive', type=Path, metavar='CONFIG_JSON')
    commands.add_parser('doctor')
    commands.add_parser('environment', help='Read-only local environment discovery')
    start = commands.add_parser('start')
    start.add_argument('--ui', choices=['cli', 'desktop', 'browser'])
    start.add_argument('--host', choices=['codex', 'claude', 'openclaw'])
    sc = commands.add_parser('skills')
    sc.add_argument('action', choices=['list', 'check', 'upgrade', 'rollback'])
    sc.add_argument('--search', default='', help='Filter skill names/descriptions for skills list')
    sc.add_argument('--force', action='store_true')
    sc.add_argument('--revision')
    sc.add_argument('--yes', action='store_true')
    study = commands.add_parser('study')
    study.add_argument('action', choices=['init'])
    study.add_argument('name')
    review = commands.add_parser('review')
    review_actions = review.add_subparsers(dest='action', required=True)
    review_init = review_actions.add_parser('init')
    review_init.add_argument('topic')
    review_init.add_argument('--files', nargs='+', required=True)
    review_check = review_actions.add_parser('check')
    review_check.add_argument('record', type=Path)
    tp1 = commands.add_parser('tp1', help='TP-1 MCP tools and JSON API')
    tp1_actions = tp1.add_subparsers(dest='action', required=True)
    tp1_actions.add_parser('serve', help='Serve MCP over stdio')
    tp1_actions.add_parser('tools', help='Print tool input schemas as JSON')
    tp1_actions.add_parser('config', help='Print MCP client registration JSON')
    tp1_orx = tp1_actions.add_parser('orx-adapter', help='Owner-configured OpenResearch diagnostic adapter')
    tp1_orx.add_argument('--config', required=True, type=Path)
    tp1_call = tp1_actions.add_parser('call', help='Call a tool with a JSON argument object')
    tp1_call.add_argument('name')
    tp1_call.add_argument('--arguments', required=True, help='JSON object, or @path/to/arguments.json')
    commands.add_parser('uninstall')
    parser.set_defaults(ui=None, host=None)
    args = parser.parse_args()
    args.command = args.command or 'start'
    project = args.project.expanduser().resolve()
    try:
        if args.command == 'skills' and args.action == 'list':
            from .skill_picker import catalog_entries, search
            entries = search(catalog_entries(project), args.search)
            for entry in entries:
                print(entry['name'] + ' - ' + entry['description'])
            print(f'{len(entries)} skills')
            return
        if args.command == 'environment':
            from .environment import inspect as inspect_environment
            print(json.dumps(inspect_environment(project), indent=2))
            return
        if args.command == 'tp1':
            from .tp1_mcp import call, serve, tool_list
            from .tp1 import server_config
            if args.action == 'orx-adapter':
                from .tp1_orx import main as adapter_main
                adapter_main(project, args.config)
            elif args.action == 'serve':
                if hasattr(sys.stdin, 'reconfigure'):
                    sys.stdin.reconfigure(encoding='utf-8')
                    sys.stdout.reconfigure(encoding='utf-8')
                serve(project)
            elif args.action == 'tools':
                print(json.dumps(tool_list(), indent=2))
            elif args.action == 'config':
                print(json.dumps({'mcpServers': {'nais_tp1': server_config(project)}}, indent=2))
            else:
                text = Path(args.arguments[1:]).read_text(encoding='utf-8') if args.arguments.startswith('@') else args.arguments
                try:
                    print(json.dumps(call(project, args.name, json.loads(text)), indent=2))
                except RuntimeError as error:
                    print(json.dumps({'error': getattr(error, 'code', 'operation_failed'),
                                      'message': str(error), **getattr(error, 'details', {})}, indent=2))
                    raise SystemExit(1)
            return
        if args.command == 'review':
            from .review import create, check
            if args.action == 'init':
                print(create(project, args.topic, args.files))
                return
            outcome, issues = check(project, args.record)
            print(json.dumps({'outcome': outcome, 'issues': issues}, indent=2))
            raise SystemExit(0 if outcome == 'reviewed' else 1 if outcome == 'failed' else 2)
        if args.command == 'configure':
            if args.non_interactive:
                install(project, load(args.non_interactive))
            else:
                wizard(project)
            return
        try:
            cfg = config(project)
            if args.command == 'start':
                validate(cfg)
                state = load(project / '.nais/configuration-state.json', {})
                if state.get('status') in ['applying', 'incomplete']:
                    raise RuntimeError('Configuration application is incomplete; run nais configure.')
        except (RuntimeError, ValueError) as error:
            if args.command != 'start':
                raise
            print(f'NAIS setup is missing or invalid: {error}')
            if not sys.stdin.isatty():
                raise RuntimeError('Run nais configure in an interactive terminal to complete setup.') from None
            wizard(project)
            return
        if args.command == 'doctor':
            print(json.dumps({'environment': inspect(), 'configuration': cfg,
                              'cluster': 'unconfigured — awaiting site procedures',
                              'infrastructure': diagnostics(project, cfg)}, indent=2))
        elif args.command == 'skills':
            with lock(project):
                if args.action == 'check':
                    print(json.dumps(skills.check(project, cfg, args.force), indent=2))
                elif args.action == 'upgrade':
                    if not cfg['skills']:
                        raise RuntimeError('No NVIDIA skills selected. Run nais configure to enable them.')
                    pending = load(project / '.nais/updates.json', {})
                    if not args.revision or args.revision != pending.get('available'):
                        raise RuntimeError('Check updates and specify the exact approved --revision.')
                    if not args.yes and not yes(f'Upgrade to {args.revision}?'):
                        return
                    skills.checkout(project / '.nais/upstream', args.revision)
                    skills.deploy(project, cfg, project / '.nais/upstream', args.revision)
                else:
                    previous = load(project / '.nais/previous-skills.json')
                    if not previous:
                        raise RuntimeError('No previous revision is available.')
                    if not args.yes and not yes(f"Roll back to {previous['revision']}?"):
                        return
                    restored = dict(cfg, skills=previous['selection'])
                    if previous['selection']:
                        skills.checkout(project / '.nais/upstream', previous['revision'])
                    skills.deploy(project, restored, project / '.nais/upstream', previous['revision'])
                    from .common import save_config
                    save_config(project, restored)
        elif args.command == 'start':
            try:
                remove_legacy_schedule(project)
            except (RuntimeError, OSError) as error:
                print(f'Legacy background updater removal incomplete: {error}')
            if cfg['skills'] and cfg.get('daily_check', True):
                try:
                    with lock(project):
                        pending = skills.check(project, cfg)
                    if pending['changes']:
                        print(json.dumps(pending, indent=2))
                        if sys.stdin.isatty() and yes('Upgrade these NVIDIA skills before starting?'):
                            with lock(project):
                                skills.checkout(project / '.nais/upstream', pending['available'])
                                skills.deploy(project, cfg, project / '.nais/upstream', pending['available'])
                    else:
                        print('NVIDIA skills are up to date.')
                except (RuntimeError, OSError) as error:
                    print(f'Update availability unknown: {error}')
            inspect()
            raise SystemExit(launch(project, cfg, args.ui, args.host))
        elif args.command == 'study':
            if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]*', args.name):
                raise RuntimeError('Use letters, digits, underscores or hyphens for study names.')
            now = datetime.now().astimezone()
            folder = project / 'history' / now.date().isoformat() / args.name / now.strftime('%H%M%S-%f')
            folder.mkdir(parents=True, exist_ok=False)
            atomic(folder / 'plan.md', '# Research study\n\n## Question and hypothesis\n\n## Primary literature\n\n## Baseline and metrics\n\n## Datasets and splits\n\n## Environment and seeds\n\nUse a feasible signature-verified NVIDIA NGC container first, pinned by digest.\nRecord candidate feasibility, verification evidence and launch command.\nIf no feasible verified image can be used, document why and use a dedicated\nuv/other virtual environment; record its interpreter and dependency lock.\nNever run experiments or install their dependencies in the host/base or NAIS\ninstaller environment. Stop if no isolated environment is usable.\n\n## Compute and iteration budgets\n\n## Authorized experiments\n\n## Results and limitations\n')
            save(folder / 'study.json', {'schema_version': 1, 'name': args.name, 'autonomous': False,
                 'iteration_limit': 0, 'time_limit_minutes': 0, 'experiments': []})
            print(folder)
        elif args.command == 'uninstall':
            if not yes('Remove NAIS-managed skills and launchers, preserving .nais and studies?'):
                return
            with lock(project):
                installed = load(project / '.nais/skills.lock', {'managed': {}})
                from .common import digest
                for name, expected in installed['managed'].items():
                    path = project / name
                    if path.exists() and digest(path) != expected:
                        raise RuntimeError(f'Locally modified skill preserved: {path}')
                remove_legacy_schedule(project)
                from .shortcuts import remove
                remove(project)
                for name in installed['managed']:
                    path = project / name
                    if path.exists():
                        shutil.rmtree(path)
                for name in ['AGENTS.md', 'CLAUDE.md']:
                    path = project / name
                    if path.exists():
                        atomic(path, re.sub(r'\n?<!-- NAIS -->.*?<!-- /NAIS -->\n?', '', path.read_text(encoding='utf-8'), flags=re.S))
                for name in ['nais', 'nais.sh', 'nais.cmd']:
                    path = project / name
                    if name in {'nais.sh', 'nais.cmd'} and (project / 'bootstrap.py').is_file() and (project / 'nais/cli.py').is_file():
                        continue
                    if path.is_file() and '.nais' in path.read_text(encoding='utf-8'):
                        path.unlink()
            print('Managed launchers and skills removed. Configuration, studies and results preserved.')
    except (RuntimeError, OSError, ValueError, EOFError) as error:
        parser.exit(1, f'NAIS: {error}\n')
    except KeyboardInterrupt:
        parser.exit(130, 'NAIS: cancelled.\n')


if __name__ == '__main__':
    main()
