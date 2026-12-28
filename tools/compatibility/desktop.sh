#!/usr/bin/env bash
# Build and launch in different namespaces. Only the export crosses into the second one.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
profile=${1:-plain}
case $profile in plain|np|sat|ivan|ivan-runtime) ;; *) echo 'Expected plain, np, sat, ivan or ivan-runtime' >&2; exit 2 ;; esac
cd "${GMBT_CACHE:-"$HOME/.cache/godotmbtoolset/spike-451"}"
dest=$(mktemp -d "$PWD/desktop.XXXXXXXX")
echo "$dest"
mkdir "$dest"/{project,release,evidence}
printf 'test:x:%s:%s::/home/test:/bin/bash\n' "$(id -u)" "$(id -g)" > "$dest/passwd"
sandbox=(bwrap --unshare-all --hostname spike --new-session --die-with-parent --clearenv
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64
    --ro-bind /etc/alternatives /etc/alternatives --ro-bind /etc/fonts /etc/fonts
    --ro-bind /etc/hosts /etc/hosts --ro-bind /etc/ld.so.cache /etc/ld.so.cache
    --ro-bind "$dest/passwd" /etc/passwd --ro-bind /sys/devices/system/cpu /sys/devices/system/cpu
    --dev /dev --proc /proc --perms 1777 --tmpfs /tmp --dir /home/test
    --setenv HOME /home/test --setenv LANG C.UTF-8 --setenv LIBGL_ALWAYS_SOFTWARE 1)
cp "$src"/fixture/{project.godot,Main.tscn,Main.cs,export_presets.cfg} "$dest/project/"
cp "$src/capture.gd" "$dest/project/"
printf '\n[autoload]\nCapture="*res://capture.gd"\n' >> "$dest/project/project.godot"
plugin=godot_mcp
build_mounts=()
runtime_mounts=()
case $profile in
    plain) plugin= ;;
    np)
        cp -r np/*/addons "$dest/project/"
        cp "$src/fixture/MCPToolkitSpikeExtension.gd" "$dest/project/"
        plugin=godot_mcp_toolkit ;;
    sat) cp -r sat/*/godot/addons "$dest/project/" ;;
    ivan|ivan-runtime)
        cp -r ivan/*/addons "$dest/project/"
        cp "$src"/{Spike.csproj,packages.lock.json,IvanProbe.cs} "$dest/project/"
        sandbox+=(--setenv GODOT_MCP_CONNECTION_MODE Custom --setenv GODOT_MCP_HOST http://127.0.0.1:8080
            --setenv GODOT_MCP_AUTH_OPTION none --setenv GODOT_MCP_USAGE_LOG 0)
        build_mounts+=(--ro-bind "$PWD/server/linux-x64" /server)
        printf 'IvanProbe="*res://IvanProbe.cs"\n' >> "$dest/project/project.godot"
        if [[ $profile = ivan-runtime ]]; then
            cp "$src/IvanRuntime.cs" "$dest/project/"
            printf 'IvanRuntime="*res://IvanRuntime.cs"\n' >> "$dest/project/project.godot"
            runtime_mounts+=("${build_mounts[@]}" --ro-bind "$src/client.py" /client.py
                --ro-bind "$src/ivan_runtime.py" /ivan_runtime.py)
        fi ;;
esac
if [[ ! -f "$dest/project/Spike.csproj" ]]; then
    sed '/<ItemGroup>/,/<\/ItemGroup>/d' "$src/Spike.csproj" > "$dest/project/Spike.csproj"
fi
printf '<configuration><packageSources><clear/></packageSources></configuration>\n' > "$dest/project/NuGet.Config"
timeout 150 "${sandbox[@]}" "${build_mounts[@]}" --bind "$dest/project" /project --bind "$dest/release" /release \
    --ro-bind "$PWD/desktop/templates" /home/test/.local/share/godot/export_templates/4.5.1.stable.mono \
    --ro-bind "$PWD/engine" /engine --ro-bind "$PWD/sdk" /sdk --ro-bind "$PWD/nuget/packages" /packages \
    --setenv PATH /sdk:/usr/bin --setenv DOTNET_ROOT /sdk --setenv NUGET_PACKAGES /packages \
    --setenv DOTNET_NOLOGO 1 --setenv DOTNET_CLI_TELEMETRY_OPTOUT 1 --chdir /project \
    xvfb-run -a -s "-screen 0 1280x900x24" bash -ec '
        godot=(/engine/*/Godot_v*)
        if [[ -x /server/gamedev-mcp-server ]]; then
            /server/gamedev-mcp-server port=8080 transport=streamableHttp auth=none > /tmp/server.log 2>&1 &
        fi
        dotnet new sln -n Spike
        dotnet sln Spike.sln add Spike.csproj
        dotnet build -p:NuGetAudit=false -p:UseSharedCompilation=false
        "${godot[0]}" --headless --import
        if [[ -n $1 ]]; then
            printf "\n[editor_plugins]\nenabled=PackedStringArray(\"res://addons/%s/plugin.cfg\")\n" "$1" >> project.godot
        fi
        "${godot[0]}" --audio-driver Dummy --export-release "Linux/X11" /release/Spike.x86_64
        test -x /release/Spike.x86_64
        test -s /release/Spike.pck
        test -s /release/data_Spike_linuxbsd_x86_64/Spike.dll
    ' bash "$plugin" > "$dest/export.log" 2>&1
timeout 65 "${sandbox[@]}" "${runtime_mounts[@]}" --ro-bind "$dest/release" /app --bind "$dest/evidence" /evidence \
    --ro-bind "$src/desktop.py" /driver.py --setenv PATH /usr/bin --chdir /app \
    xvfb-run -a -s "-screen 0 1280x900x24" bash -ec '
        if [[ -x /server/gamedev-mcp-server ]]; then
            /server/gamedev-mcp-server port=8080 transport=streamableHttp auth=none > /tmp/server.log 2>&1 &
        fi
        exec python3 -B /driver.py
    ' > "$dest/desktop.log" 2>&1
python3 "$src/desktop.py" "$dest" "$profile"
