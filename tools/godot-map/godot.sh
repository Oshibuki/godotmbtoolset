#!/usr/bin/env bash
# Launch Godot 4.5 mono with the cached .NET SDK on PATH.
# Usage: bash tools/godot-map/godot.sh [godot args...]
# Or symlink this to ~/.local/bin/godot-mb for one-command launching.
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
sdk=${GMBT_DOTNET_SDK:-"$HOME/.cache/godotmbtoolset/spike-451/sdk"}
godot=${GMBT_GODOT:-"$HOME/.cache/godotmbtoolset/spike-451/engine/Godot_v4.5.1-stable_mono_linux_x86_64/Godot_v4.5.1-stable_mono_linux.x86_64"}

export DOTNET_ROOT="$sdk"
export DOTNET_NOLOGO=1
export PATH="$sdk:$PATH"

if [[ ! -x "$godot" ]]; then
  echo "Godot executable not found: $godot" >&2
  echo "Set GMBT_GODOT or install Godot 4.5 mono to the default cache path." >&2
  exit 1
fi

exec "$godot" "$@"
