#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/../.." && pwd)
work=${GMBT_CACHE:-"$HOME/.cache/godotmbtoolset/spike-451"}
scene=${GMBT_SCENE:-"$HOME/.steam/steam/steamapps/common/MountBlade Warband/Modules/Native/SceneObj/scn_multi_scene_1.sco"}
if [[ ! -x "$work/sdk/dotnet" || ! -f "$scene" ]]; then
  echo "MapCore requires the cached SDK and the golden Native scene." >&2
  exit 2
fi
if (( $# > 1 )) || [[ ${1:-} != "" && $1 != "--evidence" ]]; then
  echo "Usage: bash tests/MapCore/run.sh [--evidence]" >&2
  exit 2
fi

evidence=$(bwrap --unshare-all --new-session --die-with-parent --clearenv \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --ro-bind /etc/alternatives /etc/alternatives --ro-bind /etc/hosts /etc/hosts \
  --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind-data 3 /etc/passwd \
  --ro-bind /sys/devices/system/cpu /sys/devices/system/cpu --dev /dev --proc /proc \
  --perms 1777 --tmpfs /tmp --dir /home/test --dir /input \
  --ro-bind "$work/sdk" /deps/sdk --ro-bind "$scene" /input/scene.sco \
  --ro-bind "$repo/src/MapCore" /repo/src/MapCore \
  --ro-bind "$repo/tools/sco/sco_format.cs" /repo/tools/sco/sco_format.cs \
  --ro-bind "$repo/tests/MapCore" /repo/tests/MapCore \
  --setenv PATH /deps/sdk:/usr/bin --setenv HOME /home/test --setenv LANG C.UTF-8 \
  --setenv DOTNET_ROOT /deps/sdk --setenv DOTNET_NOLOGO 1 --setenv DOTNET_CLI_TELEMETRY_OPTOUT 1 \
  --setenv NUGET_PACKAGES /tmp/nuget --chdir /tmp \
  /bin/bash -euc '
    echo "{\"sdk\":{\"version\":\"8.0.428\",\"rollForward\":\"disable\"}}" > global.json
    [[ $(dotnet --version) == 8.0.428 ]]
    dotnet build /repo/tests/MapCore/MapCore.Tests.csproj -c Release --nologo \
      --artifacts-path /tmp/artifacts -p:NuGetAudit=false -p:UseSharedCompilation=false \
      -p:RestoreSources=/tmp/nuget >build.log 2>&1 || {
        grep -E "error [A-Z]+[0-9]+:" build.log >&2 || echo "MapCore build failed." >&2
        exit 1
      }
    dotnet /tmp/artifacts/bin/MapCore.Tests/release/MapCore.Tests.dll /input/scene.sco
  ' 3<<<"test:x:$(id -u):$(id -g)::/home/test:/bin/bash")

if [[ ${1:-} == "--evidence" ]]; then
  printf '%s\n' "$evidence"
elif [[ "$evidence" != "$(cat "$repo/docs/evidence/map-core.json")" ]]; then
  echo "MapCore evidence mismatch. Inspect with --evidence." >&2
  exit 1
else
  echo "MapCore PASS: Native read, transactions, recovery, undo, byte guard and evidence replay."
fi
