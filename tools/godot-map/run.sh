#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/../.." && pwd)
work="$repo/.temp/godot-map"
project_dir="$repo/tools/godot-map/project"
backend_py="$repo/tools/godot-map/backend.py"
accept_py="$repo/tools/godot-map/accept.py"
plugin_accept_py="$repo/tools/godot-map/plugin_accept.py"

sdk=${GMBT_DOTNET_SDK:-"$HOME/.cache/godotmbtoolset/spike-451/sdk"}
godot=${GMBT_GODOT:-"$HOME/.cache/godotmbtoolset/spike-451/engine/Godot_v4.5.1-stable_mono_linux_x86_64/Godot_v4.5.1-stable_mono_linux.x86_64"}
source_sco=${GMBT_SCENE:-"$HOME/.steam/steam/steamapps/common/MountBlade Warband/Modules/Native/SceneObj/scn_multi_scene_1.sco"}
accept=0
plugin_accept=0
capture=""
auto_kind=""

usage() {
  cat <<'EOF'
Usage: bash tools/godot-map/run.sh [options]

Starts the real Godot GUI map prototype on a fresh private MapCore project imported
from the read-only Native SCO. Mcp.dll is built offline in bubblewrap with the pinned
.NET SDK, and every edit goes through MapCore's stdio MCP tools.

Options:
  --source SCO          Source SCO (default: $GMBT_SCENE or the local Native scn_multi_scene_1.sco)
  --sdk SDK             .NET SDK root containing dotnet 8.0.428 (default: cached spike SDK)
  --godot BIN           Godot 4.5 executable (default: cached Godot mono build)
  --auto-select-kind K  Select the first visible K at startup (Prop, Plant or Entry) to
                        show its details; intended for --capture and not a simulated click
  --accept              Run the standalone automated acceptance in tools/godot-map/accept.py
                        (xvfb + software GL), write docs/evidence/godot-map-gui.{png,json}
                        plus godot-map-gui-missing-terrain.png and
                        godot-map-gui-missing-resource.png, and exit 0 only when all
                        checks pass. The missing-terrain fixture defaults to the sibling
                        Native interior scn_castle_10_prison.sco (override with GMBT_MISSING_SCENE)
  --plugin-accept       Run the production EditorPlugin end-to-end acceptance in
                        tools/godot-map/plugin_accept.py against the real Godot editor
                        (xvfb + software GL), write docs/evidence/m1-plugin-acceptance.json
                        and exit 0 only when all checks and negatives pass
  --capture PATH        Render one frame of the real GUI to PATH and exit (requires display)
  --help                Show this help and exit 0

Exit codes: 0 success/help; 1 build/backend/acceptance failure; 2 missing dependency,
missing display, or invalid arguments.

Prototype boundaries: MapCore remains the only canonical state; the source SCO and module
resources are never written. The Godot view projects real SCO terrain elevation/material
layers and resolved real BRF models with DDS diffuse textures through bounded MCP reads;
unresolved resources render explicit diagnostic placeholders. The terrain cell mapping,
BRF rotation convention and diffuse-only texture presentation are documented prototype
derivations. It is not a production adapter, and GUI output is not gate evidence.
EOF
}

die_usage() {
  echo "godot-map: $1" >&2
  exit 2
}

while (( $# > 0 )); do
  case "$1" in
    --source)
      (( $# >= 2 )) || die_usage "--source requires a path"
      source_sco=$2; shift 2 ;;
    --sdk)
      (( $# >= 2 )) || die_usage "--sdk requires a directory"
      sdk=$2; shift 2 ;;
    --godot)
      (( $# >= 2 )) || die_usage "--godot requires an executable"
      godot=$2; shift 2 ;;
    --auto-select-kind)
      (( $# >= 2 )) || die_usage "--auto-select-kind requires Prop, Plant or Entry"
      auto_kind=$2; shift 2 ;;
    --accept)
      accept=1; shift ;;
    --plugin-accept)
      plugin_accept=1; shift ;;
    --capture)
      (( $# >= 2 )) || die_usage "--capture requires a path"
      capture=$2; shift 2 ;;
    --help|-h)
      usage; exit 0 ;;
    *)
      usage >&2
      die_usage "unknown option: $1" ;;
  esac
done

if (( accept || plugin_accept )) && [[ -n "$capture" ]]; then
  die_usage "--accept/--plugin-accept write their own evidence capture; do not combine them with --capture"
fi
case "$auto_kind" in
  ""|Prop|Plant|Entry) ;;
  *) die_usage "--auto-select-kind must be Prop, Plant or Entry" ;;
esac

python_bin=$(command -v python3 || true)
[[ -n "$python_bin" ]] || die_usage "python3 is required"
command -v bwrap >/dev/null 2>&1 || die_usage "bwrap is required for the offline MCP build"
abspath() { "$python_bin" -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "$1"; }

[[ -f "$source_sco" && -r "$source_sco" ]] || die_usage "source SCO missing or unreadable: $source_sco"
[[ -d "$sdk" && -x "$sdk/dotnet" ]] || die_usage ".NET SDK missing dotnet executable: $sdk"
if [[ "$godot" != */* ]]; then
  resolved=$(command -v "$godot" || true)
  [[ -n "$resolved" ]] || die_usage "Godot executable not found on PATH: $godot"
  godot=$resolved
fi
[[ -x "$godot" ]] || die_usage "Godot executable missing or not executable: $godot"
[[ -f "$repo/src/Mcp/Mcp.csproj" ]] || die_usage "Mcp project not found under $repo/src/Mcp"

source_sco=$(abspath "$source_sco")
sdk=$(abspath "$sdk")
godot=$(abspath "$godot")

if (( accept || plugin_accept )); then
  command -v xvfb-run >/dev/null 2>&1 || die_usage "--accept/--plugin-accept require xvfb-run for hidden real-window rendering"
else
  [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] || die_usage "no display available (set DISPLAY or WAYLAND_DISPLAY)"
fi

mkdir -p "$work"
build_tmp=""
cleanup_build() {
  if [[ -n "$build_tmp" && -d "$build_tmp" ]]; then
    rm -rf -- "$build_tmp"
  fi
}
trap cleanup_build EXIT

build_tmp=$(mktemp -d "$work/build.XXXXXX")
mkdir -p "$build_tmp/artifacts"

# Same fixed-SDK, network-less bwrap recipe as tests/Mcp/run.sh. Only the MCP build inputs
# and one private output directory are visible to the sandbox.
if ! bwrap --unshare-all --new-session --die-with-parent --clearenv \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --ro-bind /etc/alternatives /etc/alternatives --ro-bind /etc/hosts /etc/hosts \
    --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind-data 3 /etc/passwd \
    --ro-bind /sys/devices/system/cpu /sys/devices/system/cpu --dev /dev --proc /proc \
    --perms 1777 --tmpfs /tmp --dir /tmp/home \
    --ro-bind "$sdk" /deps/sdk \
    --ro-bind "$repo/src/MapCore" /repo/src/MapCore \
    --ro-bind "$repo/src/Export" /repo/src/Export \
    --ro-bind "$repo/src/Mcp" /repo/src/Mcp \
    --ro-bind "$repo/tools/sco/sco_format.cs" /repo/tools/sco/sco_format.cs \
    --bind "$build_tmp" /out \
    --setenv PATH /deps/sdk:/usr/bin --setenv HOME /tmp/home --setenv LANG C.UTF-8 \
    --setenv DOTNET_ROOT /deps/sdk --setenv DOTNET_NOLOGO 1 --setenv DOTNET_CLI_TELEMETRY_OPTOUT 1 \
    --setenv NUGET_PACKAGES /tmp/nuget --chdir /tmp \
    /bin/bash -euc '
      echo "{\"sdk\":{\"version\":\"8.0.428\",\"rollForward\":\"disable\"}}" > global.json
      [[ $(dotnet --version) == 8.0.428 ]]
      dotnet build /repo/src/Mcp/Mcp.csproj -c Release --nologo \
        --artifacts-path /out/artifacts -p:NuGetAudit=false -p:UseSharedCompilation=false \
        -p:RestoreSources=/tmp/nuget >/out/build.log 2>&1 || {
          grep -E "error [A-Z]+[0-9]+:" /out/build.log >&2 || cat /out/build.log >&2
          exit 1
        }
      test -f /out/artifacts/bin/Mcp/release/Mcp.dll
    ' build 3<<<"test:x:$(id -u):$(id -g)::/tmp/home:/bin/bash"; then
  if [[ -f "$build_tmp/build.log" ]]; then
    tail -30 "$build_tmp/build.log" >&2 || true
  fi
  echo "godot-map: offline MCP build failed" >&2
  exit 1
fi

rm -rf -- "$work/mcp"
mkdir -p "$work/mcp"
cp -a "$build_tmp/artifacts/bin/Mcp/release/." "$work/mcp/"
chmod 755 "$work/mcp/Mcp" 2>/dev/null || true
mcp_dll="$work/mcp/Mcp.dll"
[[ -f "$mcp_dll" ]] || { echo "godot-map: MCP build produced no Mcp.dll" >&2; exit 1; }
rm -rf -- "$build_tmp"
build_tmp=""

if (( accept )); then
  exec "$python_bin" -B "$accept_py" \
    --repo "$repo" --source "$source_sco" --sdk "$sdk" --godot "$godot" --mcp-dll "$mcp_dll"
fi

if (( plugin_accept )); then
  exec "$python_bin" -B "$plugin_accept_py" \
    --source "$source_sco" --sdk "$sdk" --godot "$godot" --mcp-dll "$mcp_dll" \
    --backend "$backend_py" --work-dir "$work"
fi

mkdir -p "$work/projects" "$work/runs"
run_id=$("$python_bin" -c 'import secrets; print(secrets.token_hex(4))')
project="$work/projects/project.$run_id"
while [[ -e "$project" ]]; do
  run_id=$("$python_bin" -c 'import secrets; print(secrets.token_hex(4))')
  project="$work/projects/project.$run_id"
done
snapshot_file="$work/runs/snapshot.$run_id.json"

if ! "$python_bin" -B "$backend_py" --project "$project" --mcp-dll "$mcp_dll" --sdk "$sdk" \
    --source "$source_sco" init >"$snapshot_file.tmp"; then
  echo "godot-map: failed to initialize a fresh MapCore project" >&2
  if [[ -s "$snapshot_file.tmp" ]]; then
    "$python_bin" - "$snapshot_file.tmp" <<'PY' >&2 || cat "$snapshot_file.tmp" >&2
import json, sys
try:
    error = json.load(open(sys.argv[1], encoding="utf-8"))["error"]
    print(f"{error['code']}: {error['message']}")
except Exception:
    raise SystemExit(1)
PY
  fi
  rm -f -- "$snapshot_file.tmp"
  exit 1
fi
mv -- "$snapshot_file.tmp" "$snapshot_file"

godot_args=(--path "$project_dir" --audio-driver Dummy -- --project "$project" --mcp-dll "$mcp_dll"
  --sdk "$sdk" --backend "$backend_py" --python "$python_bin" --snapshot "$snapshot_file" --source "$source_sco")
if [[ -n "$capture" ]]; then
  mkdir -p "$(dirname "$capture")"
  capture=$(abspath "$capture")
  godot_args+=(--capture "$capture")
fi
if [[ -n "$auto_kind" ]]; then
  godot_args+=(--auto-select-kind "$auto_kind")
fi

echo "godot-map: project=$project" >&2
echo "godot-map: source=$source_sco (read-only)" >&2
if [[ -z "$capture" ]]; then
  echo "godot-map: opening Godot GUI; close the window or press Ctrl+C to stop" >&2
fi
# The cached editor is a .NET (mono) build; point it at the same pinned SDK so hostfxr loads.
export DOTNET_ROOT="$sdk"
export PATH="$sdk:$PATH"
export DOTNET_NOLOGO=1
export DOTNET_CLI_TELEMETRY_OPTOUT=1
exec "$godot" "${godot_args[@]}"