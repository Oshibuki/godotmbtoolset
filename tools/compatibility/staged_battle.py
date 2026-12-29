"""Select a published MCP export and check its isolated game mount."""

import argparse
import hashlib
import json
import math
import os
import re
import socket
import subprocess
import sys
import uuid
from pathlib import Path

SCENE = 'Modules/Native/SceneObj/scn_multi_scene_1.sco'
NATIVE_SOURCE = '75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f'
NO_STEAM_DLLS = ('steam_api.dll', 'steam_api64.dll', 'steam_api_wse2.dll')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select_export(args):
    run_id = str(uuid.UUID(args.export_run))
    request = [
        {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {
            'protocolVersion': '2025-06-18', 'capabilities': {},
            'clientInfo': {'name': 'staged-battle', 'version': '1'}}},
        {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
        {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {
            'name': 'validate', 'arguments': {
                'expected_revision': args.scene_revision, 'run_id': run_id}}},
    ]
    result = subprocess.run(
        [args.dotnet, args.mcp_dll, '--headless', str(args.project)],
        input=''.join(json.dumps(r) + '\n' for r in request),
        text=True, capture_output=True, timeout=30,
    )
    if result.returncode:
        raise ValueError('MCP project validation unavailable')
    responses = [json.loads(line) for line in result.stdout.splitlines()]
    if len(responses) != 2 or responses[1].get('id') != 2:
        raise ValueError('invalid MCP validation response')
    response = responses[1].get('result', {})
    if response.get('isError') is not False:
        raise ValueError('MCP export validation failed')
    report = response['structuredContent']
    if (report['project_sha256'] != args.project_sha256
            or report['run_id'] != run_id or report['revision'] != args.scene_revision
            or report['source_sha256'] != NATIVE_SOURCE
            or report['artifact'] != Path(SCENE).name
            or report['staged_sha256'] == NATIVE_SOURCE
            or report['gates']['G1'] != 'PASS'):
        raise ValueError('expected selected edited Native Battle export')
    source = args.project / ('staging-' + run_id) / report['artifact']
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != report['staged_sha256']:
        raise ValueError('staged bytes changed after MCP validation')
    with (args.output / 'scene.sco').open('xb') as file:
        file.write(data)
    with (args.output / 'selection.json').open('x') as file:
        json.dump(report, file)


def check_mount(selection, mounted):
    report = json.loads(selection.read_text())
    interfaces = [name for _, name in socket.if_nameindex()]
    readonly = bool(os.statvfs(mounted).f_flag & os.ST_RDONLY)
    actual = digest(mounted)
    if not readonly or interfaces != ['lo'] or actual != report['staged_sha256']:
        raise ValueError('incorrect mounted SCO bytes or isolation')
    return {'export': report, 'mounted_sha256': actual, 'read_only': readonly,
            'interfaces': interfaces, 'gates': {f'G{i}': 'NOT VERIFIED' for i in range(2, 6)}}


def replay_load(out, run):
    mounted = run['staged_export']
    report = mounted['export']
    identity = run.get('runtime_identity', {})
    hashes = [report.get('project_sha256'), report.get('staged_sha256'),
              identity.get('proton_sha256'), identity.get('runtime_sha256')]
    dlls = identity.get('dlls', {})
    if (run.get('profile') != 'wse2'
            or run.get('capture_kind') not in ('live', 'synthetic')
            or identity.get('no_steam') is not True
            or not set(NO_STEAM_DLLS) <= dlls.keys()
            or any(not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value)
                   for value in hashes + list(dlls.values()))
            or report.get('source_sha256') != NATIVE_SOURCE
            or report.get('artifact') != Path(SCENE).name
            or report.get('gates', {}).get('G1') != 'PASS'
            or report.get('staged_sha256') == NATIVE_SOURCE
            or type(report.get('revision')) is not int
            or report['revision'] != run.get('scene_revision')
            or mounted.get('mounted_sha256') != report['staged_sha256']
            or run.get('scene_sha256') != report['staged_sha256']
            or mounted.get('read_only') is not True
            or mounted.get('checked_before_launch') is not True
            or mounted.get('interfaces') != ['lo']):
        raise ValueError('invalid staged load identity or mount')
    uuid.UUID(report['run_id'])
    uuid.UUID(run['run_id'])
    result = {'status': 'INCOMPLETE', 'export': report, 'run_id': run['run_id'],
              'mounted_sha256': mounted['mounted_sha256'], 'runtime': identity,
              'map': None, 'mode': None, 'views': [], 'g2': 'NOT VERIFIED',
              'capture_kind': run.get('capture_kind')}
    maps = run['probe']['map_lines']
    battle = maps[0].rsplit(' - ', 1)[-1] if len(maps) == 1 else ''
    match = re.fullmatch(r'Starting map (multi_scene_1) in mode (multiplayer_bt|multiplayer_battle)', battle)
    if not match or 'launch_error' in run or not run.get('processes'):
        return result
    result.update(map=match[1], mode=match[2])
    if 'load_views.json' not in run['files']:
        return result
    views = json.loads((out / 'load_views.json').read_text())
    if views.get('run_id') != run['run_id']:
        raise ValueError('load view belongs to another run')
    if 'actions.json' not in run['files']:
        return result
    plan = json.loads((out / 'actions.json').read_text())
    actions = run.get('actions', [])
    events = run.get('executed_actions', [])
    starts = [event.get('elapsed') for event in events
              if event['step'].get('wait_log') == battle and event.get('result') == 'log-observed']
    if len(starts) > 1:
        raise ValueError('duplicate load start')
    started = starts[0] if starts else None
    eligible = {}
    excluded = set()
    previous_elapsed = 0
    for i, event in enumerate(events):
        step = event['step']
        if (i >= len(plan) or i >= len(actions)
                or json.dumps(step, sort_keys=True) != json.dumps(plan[i], sort_keys=True)
                or json.dumps(step, sort_keys=True) != json.dumps(actions[i], sort_keys=True)):
            raise ValueError('load action plan mismatch')
        elapsed = event.get('elapsed')
        if type(elapsed) not in (float, int) or not previous_elapsed <= elapsed < math.inf:
            raise ValueError('invalid load event time')
        previous_elapsed = elapsed
        if 'shot' in step:
            name = 'shot_' + re.sub(r'[^A-Za-z0-9_.-]', '_', str(step['shot'])) + '.png'
            if event.get('result') != name or name not in run['files']:
                raise ValueError('invalid load shot')
            if started is not None and elapsed > started and step.get('load_candidate') is True:
                eligible[name] = elapsed
            elif started is not None and elapsed <= started:
                excluded.add(run['files'][name])
    for view in views.get('views', []):
        name = view.get('shot')
        if (name not in eligible or view.get('elapsed') != eligible[name]
                or view.get('sha256') != run['files'][name]
                or view['sha256'] in excluded):
            continue
        result['views'].append(view)
    if result['views']:
        result['status'] = 'READY FOR REVIEW'
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    select = sub.add_parser('select')
    select.add_argument('--project', type=Path, required=True)
    select.add_argument('--project-sha256', required=True)
    select.add_argument('--export-run', required=True)
    select.add_argument('--scene-revision', type=int, required=True)
    select.add_argument('--mcp-dll', required=True)
    select.add_argument('--dotnet', required=True)
    select.add_argument('--output', type=Path, required=True)
    mount = sub.add_parser('check-mount')
    mount.add_argument('selection', type=Path)
    mount.add_argument('mounted', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'select':
            select_export(args)
        else:
            print(json.dumps(check_mount(args.selection, args.mounted)))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f'Staged Battle rejected: {exc}', file=sys.stderr)
        sys.exit(1)
