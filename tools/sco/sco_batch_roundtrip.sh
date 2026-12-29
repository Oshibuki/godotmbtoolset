#!/usr/bin/env bash
set -euo pipefail

src=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$src/../.." && pwd)
work=${GMBT_CACHE:-"$HOME/.cache/godotmbtoolset/spike-451"}
sceneobj=${1:-"$HOME/.steam/steam/steamapps/common/MountBlade Warband/Modules/Native/SceneObj"}
expected_summary=${2:-"$repo/docs/evidence/sco-native-multiplayer-batch.json"}
if [ ! -d "$sceneobj" ]; then
  echo "SceneObj directory not found: $sceneobj" >&2
  exit 2
fi
mkdir -p "$work"
dest=$(mktemp -d "$work/sco-batch.XXXXXXXX")
echo "$dest"
printf 'test:x:%s:%s::/home/test:/bin/bash\n' "$(id -u)" "$(id -g)" > "$dest/passwd"

bwrap --unshare-all --new-session --die-with-parent --clearenv \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --ro-bind /etc/alternatives /etc/alternatives --ro-bind /etc/hosts /etc/hosts \
  --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind "$dest/passwd" /etc/passwd \
  --ro-bind /sys/devices/system/cpu /sys/devices/system/cpu --dev /dev --proc /proc \
  --perms 1777 --tmpfs /tmp --dir /home/test \
  --ro-bind "$work/sdk" /deps/sdk --ro-bind "$src" /test --bind "$dest" /out \
  --setenv PATH /deps/sdk:/usr/bin --setenv HOME /home/test --setenv LANG C.UTF-8 \
  --setenv DOTNET_ROOT /deps/sdk --setenv DOTNET_NOLOGO 1 --setenv DOTNET_CLI_TELEMETRY_OPTOUT 1 \
  --setenv NUGET_PACKAGES /tmp/nuget --chdir /out \
  /bin/bash -c '/deps/sdk/dotnet restore /test/sco-batch-probe.csproj --ignore-failed-sources --nologo -p:NuGetAudit=false -p:BaseIntermediateOutputPath=/tmp/obj/ -p:RestorePackagesPath=/tmp/nuget && /deps/sdk/dotnet build /test/sco-batch-probe.csproj --configuration Release --nologo --no-restore -p:NuGetAudit=false -p:UseSharedCompilation=false -p:BaseIntermediateOutputPath=/tmp/obj/ -p:OutputPath=/out/build/' \
  > "$dest/build.log" 2>&1

bwrap --unshare-all --new-session --die-with-parent --clearenv \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --ro-bind /etc/alternatives /etc/alternatives --ro-bind /etc/hosts /etc/hosts \
  --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind "$dest/passwd" /etc/passwd \
  --ro-bind /sys/devices/system/cpu /sys/devices/system/cpu --dev /dev --proc /proc \
  --perms 1777 --tmpfs /tmp --dir /home/test --dir /input \
  --ro-bind "$work/sdk" /deps/sdk --ro-bind "$dest/build" /deps/build \
  --ro-bind "$sceneobj" /input --bind "$dest" /out \
  --setenv PATH /deps/sdk:/usr/bin --setenv HOME /home/test --setenv LANG C.UTF-8 \
  --setenv DOTNET_ROOT /deps/sdk --setenv DOTNET_NOLOGO 1 --setenv DOTNET_CLI_TELEMETRY_OPTOUT 1 \
  --chdir /out /deps/sdk/dotnet /deps/build/ScoBatchProbe.dll \
  --input-dir /input --output-dir /out/roundtrip --summary /out/batch-evidence.json \
  > "$dest/run.log" 2>&1

GMBT_SCENEOBJ="$sceneobj" bash "$repo/tests/Mcp/run.sh" --read-replay > "$dest/read-replay-evidence.json"

python3 -B "$src/sco_batch_check.py" "$dest" ${expected_summary:+"$expected_summary"} \
  --read-replay "$dest/read-replay-evidence.json" \
  --expected-read-replay "$repo/docs/evidence/sco-native-multiplayer-read-replay.json"
