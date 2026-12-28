#!/usr/bin/env bash
# Run one Windows executable with only the Steam Native assets and a fresh prefix.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
game="$HOME/.steam/steam/steamapps/common/MountBlade Warband"
cache="$HOME/.cache/godotmbtoolset/spike-451"
wine=/opt/deepin-wine11-stable
case ${1:-} in
    native) exe=mb_warband.exe ;;
    wse2) exe=mb_warband_wse2.exe ;;
    dedicated) exe=mb_warband_wse2_dedicated.exe ;;
    dedicated_x64) exe=mb_warband_wse2_dedicated_x64.exe ;;
    *) echo 'Expected native, wse2, dedicated or dedicated_x64' >&2; exit 2 ;;
esac
umask 077
mkdir -p "$cache"
run=$(mktemp -d "$cache/wine-$1.XXXXXXXX")
echo "$run"
mkdir -p "$run"/{home,evidence,work/Logs}
touch "$run/work/rgl_log.txt"
touch "$run/work/Logs/.keep"
cp "$game/server_config.ini" "$run/work/server.ini"
sed -i \
    -e 's/^bLoopbackServer=.*/bLoopbackServer=true/' \
    -e 's/^sServerAddress=.*/sServerAddress=127.0.0.1/' \
    -e 's/^iServerPort=.*/iServerPort=7240/' \
    -e 's/^sLogPath=.*/sLogPath=rgl_log.txt/' \
    "$run/work/server.ini"
cp "$src/warband_battle.txt" "$run/work/Native.txt"
printf 'test:x:%s:%s::/home/test:/bin/bash\n' "$(id -u)" "$(id -g)" > "$run/passwd"
printf '127.0.0.1 localhost battle\n' > "$run/hosts"
timeout -k 5 180 bwrap --unshare-all --hostname battle --new-session --die-with-parent --clearenv \
    --ro-bind /usr /usr --ro-bind "$wine" "$wine" --symlink usr/bin /bin \
    --symlink usr/lib /lib --symlink usr/lib64 /lib64 --dev /dev --proc /proc --perms 1777 --tmpfs /tmp \
    --ro-bind /etc/alternatives /etc/alternatives --ro-bind /etc/fonts /etc/fonts \
    --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind /sys/devices/system/cpu /sys/devices/system/cpu \
    --ro-bind "$run/passwd" /etc/passwd --ro-bind "$run/hosts" /etc/hosts \
    --bind "$run/home" /home/test --bind "$run/evidence" /evidence \
    --bind "$run/work" /work --ro-bind "$game" /game \
    --bind "$run/work/rgl_log.txt" /game/rgl_log.txt --bind "$run/work/Logs" /game/Logs \
    --ro-bind "$src/wine_acceptance.py" /driver.py \
    --setenv HOME /home/test --setenv USER test --setenv LANG C.UTF-8 --setenv PATH "$wine/bin:/usr/bin" \
    --setenv WINEPREFIX /home/test/prefix --setenv WINEARCH win64 --setenv WINEDEBUG -all \
    --setenv XDG_RUNTIME_DIR /home/test --setenv LIBGL_ALWAYS_SOFTWARE 1 --chdir /work \
    xvfb-run -a -s '-screen 0 1024x768x24 -nolisten tcp' python3 -B /driver.py --capture "$1" \
    > "$run/driver.log" 2>&1 || { tail -12 "$run/driver.log" >&2; exit 1; }
python3 -B "$src/wine_acceptance.py" "$run" "$1"
