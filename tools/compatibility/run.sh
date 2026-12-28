#!/usr/bin/env bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
cd "${GMBT_CACHE:-"$HOME/.cache/godotmbtoolset/spike-451"}"
work=$PWD
case ${1:-} in np|sat|ivan) ;; *) echo 'Expected np, sat or ivan' >&2; exit 2 ;; esac
mode=()
case ${2:-} in --recovery) mode=(--recovery) ;; "") ;; *) echo 'Expected --recovery' >&2; exit 2 ;; esac
dest=$(mktemp -d "$work/$1.XXXXXXXX")
echo "$dest"
printf 'test:x:%s:%s::/home/test:/bin/bash\n' "$(id -u)" "$(id -g)" > "$dest/passwd"
mounts=()
for dir in sdk engine nuget/packages bridges/node_modules "$1"; do
    mounts+=(--ro-bind "$work/$dir" "/deps/$dir")
done
if [[ $1 = ivan ]]; then mounts+=(--ro-bind "$work/server" /deps/server); fi
timeout 180 bwrap --unshare-all --new-session --die-with-parent --clearenv \
 --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
 --ro-bind /etc/alternatives /etc/alternatives \
 --ro-bind /etc/fonts /etc/fonts --ro-bind /etc/hosts /etc/hosts --ro-bind /etc/ld.so.cache /etc/ld.so.cache \
 --ro-bind "$dest/passwd" /etc/passwd --ro-bind /sys/devices/system/cpu /sys/devices/system/cpu --dev /dev --proc /proc --perms 1777 --tmpfs /tmp --dir /home/test "${mounts[@]}" --ro-bind "$src" /test \
 --ro-bind "$(readlink -f "$(command -v node)")" /bin-local/node --bind "$dest" /out \
 --setenv PATH /bin-local:/deps/sdk:/usr/bin --setenv HOME /home/test --setenv LANG C.UTF-8 \
 --setenv DOTNET_ROOT /deps/sdk --setenv DOTNET_NOLOGO 1 --setenv DOTNET_CLI_TELEMETRY_OPTOUT 1 \
 --setenv NUGET_PACKAGES /deps/nuget/packages --setenv LIBGL_ALWAYS_SOFTWARE 1 \
 --setenv GODOT_MCP_USAGE_LOG 0 --setenv GODOT_MCP_HOST http://127.0.0.1:8080 \
 --setenv GODOT_MCP_AUTH_OPTION none --setenv GODOT_MCP_CONNECTION_MODE Custom \
 --setenv GODOT_MCP_EDITOR_PORT 6550 --setenv GODOT_MCP_TOKEN_PATH /tmp/mcp_token \
 --chdir /out /usr/bin/xvfb-run -a -s "-screen 0 1280x900x24" /bin/bash /test/inside.sh "$1" "${mode[@]}" > "$dest/run.log" 2>&1
python3 -B "$src/check.py" "$1" "$dest" "${mode[@]}"
