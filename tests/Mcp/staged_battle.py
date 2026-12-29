"""Real MCP export and isolated launcher checks; never start Warband."""

import hashlib
import json
import os
import subprocess
from pathlib import Path

from client import Client, DLL, SOURCE

project = Path('/tmp/battle-project')
with Client(project, SOURCE) as client:
    scene = client.initialize()
    prop = client.call('read_objects', kind='Prop', limit=1)['objects'][0]
    client.commit(0, client.preview(0, prop, 0.125))
    report = client.write('export', 1)
    assert client.verify(report) == report

artifact = project / ('staging-' + report['run_id']) / report['artifact']
original = artifact.read_bytes()
stock = Path(SOURCE).read_bytes()
game = Path('/tmp/battle-game')
target = game / 'Modules/Native/SceneObj/scn_multi_scene_1.sco'
target.parent.mkdir(parents=True)
target.write_bytes(stock)

def snapshot():
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for root in (project, game) for p in root.rglob('*') if p.is_file()}

baseline = snapshot()
base = ['bash', '/repo/tools/compatibility/wine_no_steam.sh', 'wse2',
        '--project', str(project), '--project-sha256', report['project_sha256'],
        '--export-run', report['run_id'], '--scene-revision', '1',
        '--mcp-dll', DLL, '--dotnet', '/deps/sdk/dotnet',
        '--game-dir', str(game), '--check-export-only']

def launch(name, changes=None, ok=False):
    args = base.copy()
    for option, value in (changes or {}).items():
        args[args.index(option) + 1] = value
    args += ['--run-directory', '/tmp/battle-run-' + name]
    result = subprocess.run(args, text=True, capture_output=True, timeout=30)
    if ok:
        assert result.returncode == 0, result.stderr
        data = json.loads(result.stdout)
        assert data['mounted_sha256'] == report['staged_sha256']
        assert data['read_only'] is True and data['interfaces'] == ['lo']
        assert data['export'] == report
        assert data['gates']['G2'] == 'NOT VERIFIED'
        assert Path('/tmp/battle-run-' + name, 'evidence').is_dir()
    else:
        assert result.returncode != 0 and not result.stdout, result

launch('valid', ok=True)
assert snapshot() == baseline
launch('wrong-project', {'--project-sha256': '0' * 64})
launch('wrong-revision', {'--scene-revision': '0'})
launch('wrong-run', {'--export-run': '00000000-0000-0000-0000-000000000000'})
artifact.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
launch('changed')
artifact.write_bytes(stock)
launch('stock')
artifact.write_bytes(original)
assert snapshot() == baseline
print('Staged Battle PASS: public MCP validation, isolated read-only mount, identity and byte rejection. G2 NOT VERIFIED.')
