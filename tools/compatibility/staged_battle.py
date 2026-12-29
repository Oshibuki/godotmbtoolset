"""Select a published MCP export and check its isolated game mount."""

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import uuid
from pathlib import Path

SCENE = 'Modules/Native/SceneObj/scn_multi_scene_1.sco'
NATIVE_SOURCE = '75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f'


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
