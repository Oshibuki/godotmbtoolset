#!/usr/bin/env bash
# Download dependencies into a dedicated cache. No editor or bridge runs here.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
cache=${GMBT_CACHE:-"$HOME/.cache/godotmbtoolset/spike-451"}
mkdir -p "$cache"
cd "$cache"
fetch() {
    local file=$1 url=$2 digest=$3
    if [[ ! -f $file ]]; then
        curl --fail --location --silent --show-error --retry 2 --max-time 420 "$url" -o "$file.part"
        mv "$file.part" "$file"
    fi
    printf '%s  %s\n' "$digest" "$file" | sha256sum --check -
}
fetch godot.zip https://github.com/godotengine/godot-builds/releases/download/4.5.1-stable/Godot_v4.5.1-stable_mono_linux_x86_64.zip b61697dd6921da76e3d2358ab592263dfaae398d0ac1229e82eab7e4a7c36cbf
fetch sdk.tar.gz https://builds.dotnet.microsoft.com/dotnet/Sdk/8.0.428/dotnet-sdk-8.0.428-linux-x64.tar.gz 6f8b64ef9644b11bcab6748ebfec088d2ae4868df26204bb2354c3ada0f09cbe
fetch ivan.zip https://codeload.github.com/IvanMurzak/Godot-MCP/zip/fb1b1680b64a7e0cefaadcdc58a8b44abc2e0746 e2a19a16b469b27381f847bad2cc140fe561a3c47852d7b44eb748b68bba29ad
fetch np.zip https://codeload.github.com/NPGameDev/godot-mcp-toolkit/zip/3ae2d2d0c7ffca159bd1e67ffcb3e5d195018672 b72d2f13e0f266ef77fe44a9aac6f9f18bf6fc62efc7bd843f084e29632a6347
fetch sat.zip https://codeload.github.com/satelliteoflove/godot-mcp/zip/590017fb75e4bdc70e9508252bb90610c97ea9af 5e07aa29795d1daf6e00981436b64da3c3a199efdd6d0b1e0f14c49382b8f73b
fetch server.zip https://github.com/IvanMurzak/GameDev-MCP-Server/releases/download/v9.7.3/gamedev-mcp-server-linux-x64.zip be3bf54eac72862d261e6a2f54772544dbef322388450bbc70051feacabd44da
unzip -qo godot.zip -d engine
for name in ivan np sat server; do unzip -qo "$name.zip" -d "$name"; done
mkdir -p sdk nuget bridges
tar xzf sdk.tar.gz -C sdk
cp "$src"/{package.json,package-lock.json} bridges/
(cd bridges && npm ci --ignore-scripts --no-audit --no-fund)
cp "$src"/{Spike.csproj,packages.lock.json} nuget/
export DOTNET_ROOT="$PWD/sdk" PATH="$PWD/sdk:$PATH" DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
export DOTNET_CLI_HOME="$PWD/nuget" NUGET_PACKAGES="$PWD/nuget/packages"
cat > nuget/NuGet.Config <<CONFIG
<configuration><packageSources><clear/>
<add key="godot" value="../engine/Godot_v4.5.1-stable_mono_linux_x86_64/GodotSharp/Tools/nupkgs"/>
<add key="nuget" value="https://api.nuget.org/v3/index.json"/>
</packageSources></configuration>
CONFIG
dotnet restore nuget/Spike.csproj --locked-mode -p:NuGetAudit=false
