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

step "Godot GUI acceptance"
bash tools/godot-map/run.sh --accept
echo "CHECK PASS (godot)"
