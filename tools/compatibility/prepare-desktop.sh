#!/usr/bin/env bash
# After prepare.sh, add only the release template and .NET runtime packs.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
cd "${GMBT_CACHE:-"$HOME/.cache/godotmbtoolset/spike-451"}"
test -x sdk/dotnet && test -f nuget/NuGet.Config || { echo 'Run prepare.sh first' >&2; exit 1; }
mkdir -p desktop/restore
name=Godot_v4.5.1-stable_mono_export_templates.tpz
if [[ ! -f desktop/$name ]]; then
    curl --fail --silent --show-error --location --retry 2 --max-time 900 \
        "https://github.com/godotengine/godot-builds/releases/download/4.5.1-stable/$name" -o "desktop/$name.part"
    mv "desktop/$name.part" "desktop/$name"
fi
printf '%s  %s\n' 5f4379634ca1cfc176a30da1ca5cee4407cdce0da18e1f60de12a3e7bf497f91b7e525479d90a8c13feaa4bee6a592b4ea332c81ac31501bf76f01804afe76ba "desktop/$name" | sha512sum --check -
unzip -qo "desktop/$name" templates/linux_release.x86_64 templates/version.txt -d desktop
grep -Fx '4.5.1.stable.mono' desktop/templates/version.txt
sed '/<ItemGroup>/,/<\/ItemGroup>/d' "$src/Spike.csproj" > desktop/restore/Spike.csproj
export DOTNET_ROOT="$PWD/sdk" DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
export DOTNET_CLI_HOME="$PWD/nuget" NUGET_PACKAGES="$PWD/nuget/packages"
sdk/dotnet restore desktop/restore/Spike.csproj --configfile nuget/NuGet.Config -r linux-x64 \
    -p:Configuration=ExportRelease -p:SelfContained=true -p:NuGetAudit=false
sha256sum --check - <<'HASHES'
e4cce27e014a363d954f8a9c04de31dd494e1f882ec2862410b844582c88ffb4  nuget/packages/microsoft.aspnetcore.app.runtime.linux-x64/8.0.34/microsoft.aspnetcore.app.runtime.linux-x64.8.0.34.nupkg
81824147c1108dadc4f848a297c495119c5142ab7143f436ae8ed8e0092227d5  nuget/packages/microsoft.netcore.app.runtime.linux-x64/8.0.34/microsoft.netcore.app.runtime.linux-x64.8.0.34.nupkg
HASHES
