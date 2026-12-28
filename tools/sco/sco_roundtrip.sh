#!/usr/bin/env bash
set -euo pipefail

src=$(cd "$(dirname "$0")" && pwd)
work=${GMBT_CACHE:-"$HOME/.cache/godotmbtoolset/spike-451"}
scene=${1:-"$HOME/.local/share/Steam/steamapps/common/MountBlade Warband/Modules/Native/SceneObj/scn_multi_scene_1.sco"}
scene_name=$(basename "$scene")
expected_sha256=${2:-}
mkdir -p "$work"
dest=$(mktemp -d "$work/sco.XXXXXXXX")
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
  /bin/bash -c '/deps/sdk/dotnet restore /test/sco-probe.csproj --ignore-failed-sources --nologo -p:NuGetAudit=false -p:BaseIntermediateOutputPath=/tmp/obj/ -p:RestorePackagesPath=/tmp/nuget && /deps/sdk/dotnet build /test/sco-probe.csproj --configuration Release --nologo --no-restore -p:NuGetAudit=false -p:UseSharedCompilation=false -p:BaseIntermediateOutputPath=/tmp/obj/ -p:OutputPath=/out/build/' \
  > "$dest/build.log" 2>&1

bwrap --unshare-all --new-session --die-with-parent --clearenv \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --ro-bind /etc/alternatives /etc/alternatives --ro-bind /etc/hosts /etc/hosts \
  --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind "$dest/passwd" /etc/passwd \
  --ro-bind /sys/devices/system/cpu /sys/devices/system/cpu --dev /dev --proc /proc \
  --perms 1777 --tmpfs /tmp --dir /home/test --dir /input \
  --ro-bind "$work/sdk" /deps/sdk --ro-bind "$dest/build" /deps/build \
  --ro-bind "$scene" "/input/$scene_name" --bind "$dest" /out \
  --setenv PATH /deps/sdk:/usr/bin --setenv HOME /home/test --setenv LANG C.UTF-8 \
  --setenv DOTNET_ROOT /deps/sdk --setenv DOTNET_NOLOGO 1 --setenv DOTNET_CLI_TELEMETRY_OPTOUT 1 \
  --chdir /out /deps/sdk/dotnet /deps/build/ScoProbe.dll \
  --input "/input/$scene_name" --output /out/roundtrip.sco --summary /out/sco-evidence.json \
  > "$dest/run.log" 2>&1

python3 -B "$src/sco_check.py" "$dest" ${expected_sha256:+"$expected_sha256"}
