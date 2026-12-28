#!/usr/bin/env bash
# Run the no-steam Warband build through the local wrapper in an isolated namespace.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
profile=${1:-wse2}
case "$profile" in
    wse2|native) ;;
    *) echo 'Expected wse2 or native' >&2; exit 2 ;;
esac
shift || true
actions=
scene_revision=
timeout_s=120
shot_interval=15
control=0
wined3d=0
software=0
debug_log=0
while [ "$#" -gt 0 ]; do
    case "$1" in
        --scene-revision) scene_revision=${2:?missing revision}; shift 2 ;;
        --actions) actions=${2:?missing actions path}; shift 2 ;;
        --timeout) timeout_s=${2:?missing timeout}; shift 2 ;;
        --shot-interval) shot_interval=${2:?missing interval}; shift 2 ;;
        --control) control=1; shift ;;
        --wined3d) wined3d=1; shift ;;
        --software) software=1; shift ;;
        --debug-log) debug_log=1; shift ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
done
host_home=$HOME
steam_root="$host_home/.local/share/Steam"
game_dir="$steam_root/steamapps/common/MountBlade Warband"
wrapper="$host_home/.local/bin/warband-no-steam.sh"
runtime="$steam_root/steamapps/common/SteamLinuxRuntime_sniper"
proton="$steam_root/steamapps/common/Proton 8.0"
compatdata="$steam_root/steamapps/compatdata/48700"
for path in "$wrapper" "$game_dir" "$runtime" "$proton" "$compatdata"; do
    if [ ! -e "$path" ]; then
        echo "Missing required path: $path" >&2
        exit 1
    fi
done
cache="$host_home/.cache/godotmbtoolset/spike-451"
umask 077
mkdir -p "$cache"
run=$(mktemp -d "$cache/wine-no-steam-$profile.XXXXXXXX")
echo "$run"
mkdir -p "$run"/{home/.local/share,home/.local/bin,home/.xdg,evidence,work/Logs,rt,compatdata}
touch "$run/work/rgl_log.txt" "$run/work/Logs/.keep"
touch "$run/work/mb_warband_wse2.dxvk-cache" "$run/work/mb_warband.dxvk-cache"
touch "$run/work/proton-dist.lock"
printf '%s:x:%s:%s::%s:/bin/bash\n' "$(id -un)" "$(id -u)" "$(id -g)" "$host_home" > "$run/passwd"
printf '127.0.0.1 localhost battle\n' > "$run/hosts"
cp -al "$runtime/." "$run/rt/" 2>/dev/null || cp -a "$runtime/." "$run/rt/"
rm -rf "$run/rt/var"
mkdir -p "$run/rt/var"
while IFS= read -r -d '' ref; do
    rm -f "$ref"
    : > "$ref"
done < <(find "$run/rt" -name '.ref' -type f -print0)
cp -a "$compatdata" "$run/compatdata-48700"
driver_args=(--capture "$profile" --timeout "$timeout_s" --shot-interval "$shot_interval")
if [ -n "$scene_revision" ]; then
    driver_args+=(--scene-revision "$scene_revision")
fi
if [ "$control" = 1 ]; then
    driver_args+=(--control)
fi
if [ -n "$actions" ]; then
    cp "$actions" "$run/work/actions.json"
    driver_args+=(--actions /work/actions.json)
fi
env_args=(--setenv HOME "$host_home" --setenv USER "$(id -un)" --setenv LOGNAME "$(id -un)"
    --setenv LANG C.UTF-8 --setenv PATH /usr/bin:/bin --setenv XDG_RUNTIME_DIR "$host_home/.xdg")
if [ "$wined3d" = 1 ]; then
    env_args+=(--setenv PROTON_USE_WINED3D 1)
fi
if [ "$software" = 1 ]; then
    env_args+=(--setenv LIBGL_ALWAYS_SOFTWARE 1)
fi
if [ "$debug_log" = 1 ]; then
    env_args+=(--setenv PROTON_LOG 1 --setenv PROTON_LOG_DIR /work
        --setenv DXVK_LOG_LEVEL debug --setenv DXVK_LOG_PATH /work)
fi
timeout -k 5 "$((timeout_s + 60))" bwrap --unshare-all --hostname battle --new-session --die-with-parent --clearenv \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --ro-bind /etc /etc --ro-bind /sys /sys --dev /dev --dev-bind /dev/dri /dev/dri \
    --proc /proc --perms 1777 --tmpfs /tmp --perms 1777 --tmpfs /dev/shm \
    --ro-bind "$run/passwd" /etc/passwd --ro-bind "$run/hosts" /etc/hosts \
    --bind "$run/home" "$host_home" --bind "$run/evidence" /evidence --bind "$run/work" /work \
    --ro-bind "$steam_root" "$steam_root" \
    --bind "$run/compatdata-48700" "$compatdata" \
    --bind "$run/rt" "$runtime" \
    --bind "$run/work/proton-dist.lock" "$proton/dist.lock" \
    --ro-bind "$wrapper" "$wrapper" \
    --bind "$run/work/rgl_log.txt" "$game_dir/rgl_log.txt" \
    --bind "$run/work/Logs" "$game_dir/Logs" \
    --bind "$run/work/mb_warband_wse2.dxvk-cache" "$game_dir/mb_warband_wse2.dxvk-cache" \
    --bind "$run/work/mb_warband.dxvk-cache" "$game_dir/mb_warband.dxvk-cache" \
    --ro-bind "$src/wine_no_steam.py" /driver.py \
    "${env_args[@]}" \
    --chdir /work \
    /usr/bin/xvfb-run -a -s '-screen 0 1024x768x24 -nolisten tcp' /usr/bin/python3 -B /driver.py "${driver_args[@]}" \
    > "$run/driver.log" 2>&1 || { tail -30 "$run/driver.log" >&2; exit 1; }
python3 -B "$src/wine_no_steam.py" "$run" "$profile"
