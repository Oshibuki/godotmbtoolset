#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
mode=fast
usage() {
  echo "Usage: bash tools/check.sh [--fast|--native|--godot]"
  echo "  --fast    diff check, Python syntax, compatibility unittests"
  echo "  --native  fast + MapCore/MCP replays (cached SDK + Native scene)"
  echo "  --godot   native + full Godot GUI acceptance (xvfb + cached Godot)"
}
case ${1:-} in
  "") ;;
  --fast) mode=fast ;;
  --native) mode=native ;;
  --godot) mode=godot ;;
  -h|--help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac

cd "$repo"
step() { printf '==> %s\n' "$1"; }

step "git diff check"
git diff --check
git diff --cached --check

step "Python syntax check"
python3 -B - <<'PY'
from pathlib import Path
roots = [Path("tests"), Path("tools")]
files = []
for root in roots:
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        files.append(path)
for path in files:
    compile(path.read_text(encoding="utf-8"), str(path), "exec")
print(f"compiled {len(files)} Python files")
PY

step "MCP tool catalog sync check"
python3 -B - <<'PY'
import re
from pathlib import Path

tools_cs = Path("src/Mcp/Tools.cs").read_text(encoding="utf-8")
catalog_names = set(re.findall(r'new\("(\w+)"', tools_cs))

backend_py = Path("tools/godot-map/backend.py").read_text(encoding="utf-8")
if "MCP_TOOLS = sorted([" in backend_py:
    backend_marker = "MCP_TOOLS = sorted(["
    backend_close_marker = "\n])"
else:
    backend_marker = "MCP_TOOLS = ["
    backend_close_marker = "\n]"
backend_block = backend_py[backend_py.index(backend_marker):]
backend_block = backend_block[:backend_block.index(backend_close_marker) + len(backend_close_marker)]
backend_names = set(re.findall(r'"(\w+)"', backend_block))

client_py = Path("tests/Mcp/client.py").read_text(encoding="utf-8")
client_start = client_py.index('assert sorted(t["name"] for t in tools) == [')
client_block = client_py[client_start:]
client_close = client_block.index("\n        ]")
client_block = client_block[:client_close + len("\n        ]")]
client_names = set(re.findall(r'"(\w+)"', client_block))

missing_backend = catalog_names - backend_names
missing_client = catalog_names - client_names
if missing_backend:
    print(f"ERROR: backend.py MCP_TOOLS missing: {sorted(missing_backend)}")
    raise SystemExit(1)
if missing_client:
    print(f"ERROR: client.py tool assertion missing: {sorted(missing_client)}")
    raise SystemExit(1)
print(f"MCP tool catalog sync OK ({len(catalog_names)} tools)")
PY

step "GDScript parse check"
python3 -B - <<'PY'
import os, subprocess, sys
from pathlib import Path

godot = os.environ.get("GODOT_BINARY",
    os.path.expanduser("~/.cache/godotmbtoolset/spike-451/engine/"
                      "Godot_v4.5.1-stable_mono_linux_x86_64/"
                      "Godot_v4.5.1-stable_mono_linux.x86_64"))
gd_files = sorted(Path("tools/godot-map/project").rglob("*.gd"))
if not gd_files:
    print("no GDScript files")
    raise SystemExit(0)
if not os.path.isfile(godot):
    print(f"GDScript parse skipped (Godot not found at {godot})")
    raise SystemExit(0)
env = dict(os.environ)
env["DOTNET_ROOT"] = os.path.expanduser("~/.cache/godotmbtoolset/spike-451/sdk")
env["DOTNET_NOLOGO"] = "1"
result = subprocess.run(
    [godot, "--headless", "--path", "tools/godot-map/project", "--quit"],
    capture_output=True, text=True, timeout=120, env=env,
)
if result.returncode != 0:
    print(result.stderr[-2000:] if result.stderr else result.stdout[-2000:])
    raise SystemExit(1)
# Godot exits 0 even when a script has a parse error; scan stderr/stdout for the
# parse-failure markers so a broken main.gd cannot silently pass this check.
combined = (result.stderr or "") + (result.stdout or "")
for marker in ("Parse Error", "Failed to load script", "SCRIPT ERROR"):
    if marker in combined:
        print(combined[-2000:])
        raise SystemExit(1)
print(f"GDScript parse OK ({len(gd_files)} files)")
PY

step "compatibility unittests"
python3 -B -m unittest discover -s tools/compatibility -p 'test_*.py' -q

if [[ $mode == fast ]]; then
  echo "CHECK PASS (fast)"
  exit 0
fi

step "MapCore replay"
bash tests/MapCore/run.sh

step "MCP replay"
bash tests/Mcp/run.sh

step "MCP staged Battle replay"
bash tests/Mcp/run.sh --staged-battle

if [[ $mode == native ]]; then
  echo "CHECK PASS (native)"
  exit 0
fi

step "Coordinate mapping golden verification"
python3 -B tools/godot-map/coordinate_golden_verify.py --no-write
python3 -B tools/godot-map/coordinate_golden_verify.py --replay docs/evidence/m1-coordinate-mapping.json

step "Godot GUI acceptance"
evidence_before=$(git -C "$repo" status --porcelain -- docs/evidence)
bash tools/godot-map/run.sh --accept --no-write
python3 -B tools/godot-map/accept.py --replay docs/evidence/godot-map-gui.json
evidence_after=$(git -C "$repo" status --porcelain -- docs/evidence)
if [[ "$evidence_before" != "$evidence_after" ]]; then
  echo "Godot GUI acceptance changed tracked docs/evidence; keep check runs read-only (--no-write)." >&2
  exit 1
fi

step "Production EditorPlugin acceptance"
python3 -B tools/godot-map/plugin_accept.py --mcp-dll .temp/godot-map/mcp/Mcp.dll --no-write
python3 -B tools/godot-map/plugin_accept.py --mcp-dll .temp/godot-map/mcp/Mcp.dll --replay docs/evidence/m1-plugin-acceptance.json
echo "CHECK PASS (godot)"
