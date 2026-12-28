set -euo pipefail
ip -brief link
mkdir -p /tmp/.dotnet/shm /tmp/.dotnet/lock; chmod 1777 /tmp/.dotnet /tmp/.dotnet/shm /tmp/.dotnet/lock
dotnet --version
node --version
godot=(/deps/engine/*/Godot_v*)
export GODOT="${godot[0]}"
"$GODOT" --version
mkdir project
cd project
cp /test/fixture/{Main.cs,Main.tscn,project.godot} .
case $1 in
  ivan) cp -r /deps/ivan/*/addons .; cp /test/{Spike.csproj,packages.lock.json} .; plugin=godot_mcp ;;
  np) cp -r /deps/np/*/addons .; plugin=godot_mcp_toolkit ;;
  sat) cp -r /deps/sat/*/godot/addons .; plugin=godot_mcp ;;
esac
if [[ $1 = np && ${2:-} != --recovery ]]; then cp /test/fixture/MCPToolkitSpikeExtension.gd .; fi
if [[ $1 != ivan ]]; then sed '/<ItemGroup>/,/<\/ItemGroup>/d' /test/Spike.csproj > Spike.csproj; fi
echo '<configuration><packageSources><clear/></packageSources></configuration>' > NuGet.Config
dotnet build -p:NuGetAudit=false -p:UseSharedCompilation=false > ../build.log 2>&1 || { tail -10 ../build.log; exit 1; }
"$GODOT" --headless --path . --import > ../import.log 2>&1
"$GODOT" --headless --path . --quit-after 3 > ../game.log 2>&1
grep -F "SPIKE ready 7 wall-17 (0, 0, 0)" ../game.log
plugins="\"res://addons/$plugin/plugin.cfg\""
if [[ ${2:-} = --recovery ]]; then
    mkdir -p addons/spike_recovery ../control/.godot
    cp /test/recovery.gd addons/spike_recovery/
    printf '[plugin]\nname="Recovery"\nauthor="Spike"\nversion="1"\ndescription="Fixture only"\nscript="recovery.gd"\n' > addons/spike_recovery/plugin.cfg
    plugins+=', "res://addons/spike_recovery/plugin.cfg"'
    cp /test/fixture/{project.godot,Main.cs} ../control/
    cp -r .godot/mono ../control/.godot/
fi
printf '\n[editor_plugins]\nenabled=PackedStringArray(%s)\n' "$plugins" >> project.godot
if [[ $1 = ivan ]]; then
 /deps/server/linux-x64/gamedev-mcp-server port=8080 transport=streamableHttp auth=none > ../server.log 2>&1 &
fi
python3 -u /test/client.py "$@"
