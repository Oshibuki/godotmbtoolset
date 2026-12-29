#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/../.." && pwd)
work=${GMBT_CACHE:-"$HOME/.cache/godotmbtoolset/spike-451"}
scene=${GMBT_SCENE:-"$HOME/.steam/steam/steamapps/common/MountBlade Warband/Modules/Native/SceneObj/scn_multi_scene_1.sco"}
sceneobj=${GMBT_SCENEOBJ:-"$HOME/.steam/steam/steamapps/common/MountBlade Warband/Modules/Native/SceneObj"}
if (( $# > 1 )) || [[ ${1:-} != "" && $1 != "--evidence" && $1 != "--stdio" && $1 != "--staged-battle" && $1 != "--read-replay" ]]; then
  echo "Usage: bash tests/Mcp/run.sh [--evidence|--stdio|--staged-battle|--read-replay]" >&2
  exit 2
fi
if [[ ! -x "$work/sdk/dotnet" ]]; then
  echo "MCP tests require the cached SDK." >&2
  exit 2
fi
if [[ ${1:-} == "--read-replay" ]]; then
  if [[ ! -d "$sceneobj" || ! -f "$repo/docs/evidence/sco-native-multiplayer-batch.json" ]]; then
    echo "MCP read replay requires the Native SceneObj directory and the recorded batch baseline." >&2
    exit 2
  fi
elif [[ ! -f "$scene" ]]; then
  echo "MCP tests require the golden Native scene." >&2
  exit 2
fi
scene_dir=$(cd "$(dirname "$scene")" && pwd)
module_root=$(cd "$scene_dir/.." && pwd)
game_root=$(cd "$module_root/../.." && pwd)
sandbox_scene=/game/Modules/Native/SceneObj/scn_multi_scene_1.sco
if [[ "$(basename "$scene_dir")" != "SceneObj" || ! -d "$game_root/CommonRes" || ! -d "$game_root/Textures" ]]; then
  echo "MCP tests require the Native SceneObj layout plus CommonRes and Textures." >&2
  exit 2
fi

sandbox() {
  local binds=(
    --ro-bind "$work/sdk" /deps/sdk
    --ro-bind "$module_root" /game/Modules/Native
    --ro-bind "$game_root/CommonRes" /game/CommonRes
    --ro-bind "$game_root/Textures" /game/Textures
    --ro-bind "$repo/src/MapCore" /repo/src/MapCore
    --ro-bind "$repo/src/Export" /repo/src/Export --ro-bind "$repo/src/Mcp" /repo/src/Mcp
    --ro-bind "$repo/tools/sco/sco_format.cs" /repo/tools/sco/sco_format.cs
    --ro-bind "$repo/tests/Mcp" /repo/tests/Mcp
    --ro-bind "$repo/tools/compatibility" /repo/tools/compatibility
    --ro-bind "$repo/docs/evidence" /repo/docs/evidence
  )
  if [[ "$1" == "--read-replay" ]]; then
    binds+=(--ro-bind "$sceneobj" /input)
  else
    binds+=(--ro-bind "$scene" /input/scene.sco)
  fi
  bwrap --unshare-all --new-session --die-with-parent --clearenv \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --ro-bind /etc/alternatives /etc/alternatives --ro-bind /etc/hosts /etc/hosts \
    --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind-data 3 /etc/passwd \
    --ro-bind /sys/devices/system/cpu /sys/devices/system/cpu --dev /dev --proc /proc \
--perms 1777 --tmpfs /tmp --dir /tmp/home --dir /input --dir /game --dir /game/Modules \
    "${binds[@]}" \
    --setenv PATH /deps/sdk:/usr/bin --setenv HOME /tmp/home --setenv LANG C.UTF-8 \
    --setenv DOTNET_ROOT /deps/sdk --setenv DOTNET_NOLOGO 1 --setenv DOTNET_CLI_TELEMETRY_OPTOUT 1 \
    --setenv NUGET_PACKAGES /tmp/nuget --chdir /tmp \
    /bin/bash -euc '
      echo "{\"sdk\":{\"version\":\"8.0.428\",\"rollForward\":\"disable\"}}" > global.json
      [[ $(dotnet --version) == 8.0.428 ]]
      dotnet build /repo/src/Mcp/Mcp.csproj -c Release --nologo \
        --artifacts-path /tmp/artifacts -p:NuGetAudit=false -p:UseSharedCompilation=false \
        -p:RestoreSources=/tmp/nuget >build.log 2>&1 || {
          grep -E "error [A-Z]+[0-9]+:" build.log >&2 || echo "MCP build failed." >&2
          exit 1
        }
      dll=/tmp/artifacts/bin/Mcp/release/Mcp.dll
      if [[ "$1" == "--staged-battle" ]]; then
        exec python3 -B /repo/tests/Mcp/staged_battle.py "$dll" "$2"
      fi
      if [[ "$1" == "--stdio" ]]; then
        exec dotnet "$dll" --headless project --import "$2"
      fi
if [[ "$1" == "--read-replay" ]]; then
        exec python3 -B /repo/tests/Mcp/replay.py "$dll" /input \
          /repo/docs/evidence/sco-native-multiplayer-batch.json --read-replay
      fi
      exec python3 -B /repo/tests/Mcp/replay.py "$dll" "$2"
    ' run "$1" "$sandbox_scene" 3<<<"test:x:$(id -u):$(id -g)::/tmp/home:/bin/bash"
}

if [[ ${1:-} == "--stdio" || ${1:-} == "--staged-battle" || ${1:-} == "--read-replay" ]]; then
  sandbox "$1"
  exit
fi
evidence=$(sandbox test)
if [[ ${1:-} == "--evidence" ]]; then
  printf '%s\n' "$evidence"
elif [[ "$evidence" != "$(cat "$repo/docs/evidence/mcp-export.json")" ]]; then
  echo "MCP evidence mismatch. Inspect with --evidence." >&2
  exit 1
else
  echo "MCP PASS: stdio, write ownership, recovery, undo, export guard and Native G1 disk replay. G2-G5 NOT VERIFIED."
fi
