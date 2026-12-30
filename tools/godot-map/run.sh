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
source_explicit=0
project_target=""
fork_from=""
brief=""
brief_set=0
prepare_only=0
accept=0
no_write=""
plugin_accept=0
capture=""
auto_kind=""

usage() {
  cat <<'EOF'
Usage: bash tools/godot-map/run.sh [options]

Create, continue or fork a private Warband map prototype. Without --project,
starts a disposable demo from the read-only Native SCO. Mcp.dll is built offline in bubblewrap with the pinned
.NET SDK, and every edit goes through MapCore's stdio MCP tools.

Examples:
  bash tools/godot-map/run.sh --project "$PWD/maps/arena-v1" --source "/game/Modules/MyMod/SceneObj/scn_arena.sco" --brief "Open arena"
  bash tools/godot-map/run.sh --project "$PWD/maps/arena-v1"
  bash tools/godot-map/run.sh --project "$PWD/maps/arena-v2" --fork-from "$PWD/maps/arena-v1" --brief "Replace the central fight"

Options:
  --project DIR         Create or reopen this persistent MapCore project (never overwritten)
  --fork-from DIR       Copy committed geometry/history into a new --project; questions are reset
  --brief TEXT          Requirements for a fresh or forked prototype; not inherited from parent
  --prepare-only        Create/open the project and agent.mcp.json, print JSON, do not launch GUI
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
  --no-write            With --accept: keep captures under .temp/godot-map/accept-evidence
                        and leave tracked docs/evidence untouched (used by tools/check.sh --godot)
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
      source_sco=$2; source_explicit=1; shift 2 ;;
    --project)
      (( $# >= 2 )) || die_usage "--project requires a directory"
      project_target=$2; shift 2 ;;
    --fork-from)
      (( $# >= 2 )) || die_usage "--fork-from requires a project directory"
      fork_from=$2; shift 2 ;;
    --brief)
      (( $# >= 2 )) || die_usage "--brief requires text"
      brief=$2; brief_set=1; shift 2 ;;
    --prepare-only)
      prepare_only=1; shift ;;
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
    --no-write)
      no_write=1; shift ;;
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

if [[ -n "$fork_from" && -z "$project_target" ]]; then
  die_usage "--fork-from requires a new --project"
fi
if [[ -n "$fork_from" && $source_explicit -eq 1 ]]; then
  die_usage "choose --source for a fresh prototype or --fork-from to keep geometry"
fi
if (( accept || plugin_accept )) && { [[ -n "$project_target$fork_from" ]] || (( brief_set || prepare_only )); }; then
  die_usage "project/brief/prepare options are for normal use, not acceptance"
fi
if [[ -n "$no_write" && $accept -eq 0 ]]; then
  die_usage "--no-write is only valid with --accept"
fi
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

if [[ -z "$project_target" ]] || (( source_explicit )); then
  [[ -f "$source_sco" && -r "$source_sco" ]] || die_usage "source SCO missing or unreadable: $source_sco"
fi
[[ -d "$sdk" && -x "$sdk/dotnet" ]] || die_usage ".NET SDK missing dotnet executable: $sdk"
if (( ! prepare_only )) && [[ "$godot" != */* ]]; then
  resolved=$(command -v "$godot" || true)
  [[ -n "$resolved" ]] || die_usage "Godot executable not found on PATH: $godot"
  godot=$resolved
fi
if (( ! prepare_only )); then
  [[ -x "$godot" ]] || die_usage "Godot executable missing or not executable: $godot"
fi
[[ -f "$repo/src/Mcp/Mcp.csproj" ]] || die_usage "Mcp project not found under $repo/src/Mcp"

source_sco=$(abspath "$source_sco")
sdk=$(abspath "$sdk")
godot=$(abspath "$godot")

if (( accept || plugin_accept )); then
  command -v xvfb-run >/dev/null 2>&1 || die_usage "--accept/--plugin-accept require xvfb-run for hidden real-window rendering"
elif (( ! prepare_only )); then
  [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] || die_usage "no display available (set DISPLAY or WAYLAND_DISPLAY; use --prepare-only for headless setup)"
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
  accept_args=("--repo" "$repo" "--source" "$source_sco" "--sdk" "$sdk" --godot "$godot" "--mcp-dll" "$mcp_dll")
  [[ -n "$no_write" ]] && accept_args+=(--no-write)
  exec "$python_bin" -B "$accept_py" "${accept_args[@]}"
fi

if (( plugin_accept )); then
  exec "$python_bin" -B "$plugin_accept_py" \
    --source "$source_sco" --sdk "$sdk" --godot "$godot" --mcp-dll "$mcp_dll" \
    --backend "$backend_py" --work-dir "$work"
fi

mkdir -p "$work/projects" "$work/runs"
run_id=$("$python_bin" -c 'import secrets; print(secrets.token_hex(4))')
if [[ -n "$project_target" ]]; then
  project=$(abspath "$project_target")
else
  project="$work/projects/project.$run_id"
  while [[ -e "$project" ]]; do
    run_id=$("$python_bin" -c 'import secrets; print(secrets.token_hex(4))')
    project="$work/projects/project.$run_id"
  done
  echo "godot-map: temporary demo; use --project DIR for your own persistent prototype" >&2
fi
snapshot_file="$work/runs/snapshot.$run_id.json"
prepare_args=(--project "$project" --mcp-dll "$mcp_dll" --sdk "$sdk")
if [[ -z "$project_target" ]] || (( source_explicit )); then
  prepare_args+=(--source "$source_sco")
fi
prepare_args+=(prepare)
[[ -n "$fork_from" ]] && prepare_args+=(--fork-from "$(abspath "$fork_from")")
(( brief_set )) && prepare_args+=(--brief "$brief")

if ! "$python_bin" -B "$backend_py" "${prepare_args[@]}" >"$snapshot_file.tmp"; then
  echo "godot-map: could not prepare project" >&2
  cat "$snapshot_file.tmp" >&2
  rm -f -- "$snapshot_file.tmp"
  exit 1
fi
mv -- "$snapshot_file.tmp" "$snapshot_file"
source_sco=$("$python_bin" -c 'import json,sys; print(json.load(open(sys.argv[1]))["source_path"])' "$snapshot_file")
echo "godot-map: project=$project" >&2
echo "godot-map: agent config=$project/agent.mcp.json" >&2
if (( prepare_only )); then
  cat "$snapshot_file"
  exit 0
fi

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