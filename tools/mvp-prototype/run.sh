#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/../.." && pwd -P)
usage() {
  echo "Usage: bash tools/mvp-prototype/run.sh [--sdk SDK_DIR] [--source SOURCE.sco]" >&2
  echo "       bash tools/mvp-prototype/run.sh --accept --sdk SDK_DIR --source SOURCE.sco" >&2
}

accept=0
sdk=
source=
explicit_sdk=0
explicit_source=0
while (( $# )); do
  case "$1" in
    --accept)
      accept=1
      shift
      ;;
    --sdk)
      (( $# >= 2 )) || { usage; exit 2; }
      sdk=$2
      explicit_sdk=1
      shift 2
      ;;
    --source)
      (( $# >= 2 )) || { usage; exit 2; }
      source=$2
      explicit_source=1
      shift 2
      ;;
    *)
      usage
      exit 2
      ;;
  esac
done

if (( accept )); then
  if (( ! explicit_sdk || ! explicit_source )) || [[ -z $sdk || -z $source ]]; then
    echo "MVP ACCEPT NOT RUN: explicit --sdk and --source are required." >&2
    usage
    exit 2
  fi
  exec python3 -B "$repo/tools/mvp-prototype/accept.py" --sdk "$sdk" --source "$source"
fi

if [[ -z $source ]]; then
  source=${GMBT_SCENE:-}
fi
if [[ -z $source ]]; then
  echo "MVP NOT RUN: provide --source SOURCE.sco or set GMBT_SCENE." >&2
  usage
  exit 2
fi
if [[ -z $sdk ]]; then
  sdk=${GMBT_CACHE:-"$HOME/.cache/godotmbtoolset/spike-451"}/sdk
fi
if [[ ! -f $source || ! -r $source ]]; then
  echo "MVP NOT RUN: source SCO is missing or unreadable: $source" >&2
  exit 2
fi
if [[ ! -x $sdk/dotnet ]]; then
  echo "MVP NOT RUN: pinned .NET SDK not found: $sdk" >&2
  exit 2
fi
if ! command -v bwrap >/dev/null 2>&1; then
  echo "MVP NOT RUN: bwrap is required." >&2
  exit 2
fi
source=$(readlink -f -- "$source")
sdk=$(readlink -f -- "$sdk")

umask 077
for directory in "$repo/.temp" "$repo/.temp/mvp-prototype" "$repo/.temp/mvp-prototype/projects" "$repo/.temp/mvp-prototype/nuget"; do
  if [[ -L $directory ]]; then
    echo "MVP NOT RUN: symlink output directory is forbidden: $directory" >&2
    exit 2
  fi
  mkdir -p -- "$directory"
  if [[ ! -d $directory || -L $directory ]]; then
    echo "MVP NOT RUN: invalid output directory: $directory" >&2
    exit 2
  fi
done
base="$repo/.temp/mvp-prototype"
projects="$base/projects"
[[ $(readlink -f -- "$base") == "$base" && $(readlink -f -- "$projects") == "$projects" ]] || {
  echo "MVP NOT RUN: output paths must not contain symlinks." >&2
  exit 2
}
build=$(mktemp -d "$base/build.XXXXXXXX")
project=$(mktemp -d "$projects/project.XXXXXXXX")
rmdir -- "$project"
[[ $project == "$projects"/project.* && $project != "$repo" && $project != / ]] || {
  echo "MVP NOT RUN: unsafe project path." >&2
  exit 2
}
printf '%s\n' '{"sdk":{"version":"8.0.428","rollForward":"disable"}}' > "$build/global.json"

bwrap --unshare-all --new-session --die-with-parent --clearenv \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --ro-bind /etc/alternatives /etc/alternatives --ro-bind /etc/hosts /etc/hosts \
  --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind-data 3 /etc/passwd \
  --ro-bind /sys/devices/system/cpu /sys/devices/system/cpu --dev /dev --proc /proc \
  --perms 1777 --tmpfs /tmp --dir /tmp/home --dir /input \
  --ro-bind "$sdk" /deps/sdk --ro-bind "$source" /input/scene.sco \
  --ro-bind "$repo/src/MapCore" "$repo/src/MapCore" \
  --ro-bind "$repo/src/Export" "$repo/src/Export" \
  --ro-bind "$repo/src/Mcp" "$repo/src/Mcp" \
  --ro-bind "$repo/tools/sco/sco_format.cs" "$repo/tools/sco/sco_format.cs" \
  --ro-bind "$repo/tools/mvp-prototype" "$repo/tools/mvp-prototype" \
  --bind "$base" "$base" \
  --setenv PATH /deps/sdk:/usr/bin --setenv HOME /tmp/home --setenv LANG C.UTF-8 \
  --setenv DOTNET_ROOT /deps/sdk --setenv DOTNET_NOLOGO 1 --setenv DOTNET_CLI_TELEMETRY_OPTOUT 1 \
  --setenv NUGET_PACKAGES "$base/nuget" --chdir "$build" \
  /bin/bash -euc '
    [[ $(dotnet --version) == 8.0.428 ]] || { echo "MVP requires .NET SDK 8.0.428." >&2; exit 1; }
    dotnet build "$1" -c Release --nologo \
      --artifacts-path "$2" -p:NuGetAudit=false -p:UseSharedCompilation=false \
      -p:RestoreSources="$3" >"$2/build.log" 2>&1 || {
        grep -E "error [A-Z]+[0-9]+:" "$2/build.log" >&2 || echo "MVP build failed; see $2/build.log." >&2
        exit 1
      }
    exec python3 -B "$4/mvp.py" --dll "$2/bin/Mcp/release/Mcp.dll" --project "$5" --source /input/scene.sco
  ' run "$repo/src/Mcp/Mcp.csproj" "$build" "$base/nuget" "$repo/tools/mvp-prototype" "$project" \
  3<<<"mvp:x:$(id -u):$(id -g)::/tmp/home:/bin/bash"
