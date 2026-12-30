#!/usr/bin/env bash
#
# G5 release wizard: swap to original Steam DLLs, capture evidence via standard
# Wine, then launch an interactive WSE2 Battle for the human to play, record
# observations, and restore no-steam DLLs.
#
# Usage:
#   bash tools/compatibility/g5_steam_capture.sh              # full wizard
#   bash tools/compatibility/g5_steam_capture.sh --capture-only  # evidence only
#   bash tools/compatibility/g5_steam_capture.sh --battle-only  # skip capture
set -euo pipefail

repo_root="$(cd "$(dirname "$0")/../.." && pwd)"
game="$HOME/.local/share/Steam/steamapps/common/MountBlade Warband"
backup_dir="$HOME/.cache/godotmbtoolset/g5-dll-backup"
wine="/opt/deepin-wine11-stable"
capture_only=0
battle_only=0
for arg in "$@"; do
    case "$arg" in
        --capture-only) capture_only=1 ;;
        --battle-only) battle_only=1 ;;
        *) echo "Usage: bash tools/compatibility/g5_steam_capture.sh [--capture-only|--battle-only]" >&2; exit 2 ;;
    esac
done

dll_names=(
    "steam_api.dll"
    "steam_api64.dll"
    "steam_api_wse2.dll"
)
orig_suffix=".steam_orig"

echo "=== G5 Release Wizard ==="
echo "Game dir: $game"
echo ""

# ── Safety pre-checks ──────────────────────────────────────────────────────
for name in "${dll_names[@]}"; do
    orig="$game/$name$orig_suffix"
    if [[ ! -f "$orig" ]]; then
        echo "ERROR: Original Steam DLL backup not found: $orig" >&2
        exit 2
    fi
done

# ── Swap DLLs: save current no-steam, install original Steam ────────────────
echo ">> Backing up current (no-steam) DLLs to $backup_dir"
mkdir -p "$backup_dir"
for name in "${dll_names[@]}"; do
    if [[ -f "$game/$name" ]]; then
        cp -p "$game/$name" "$backup_dir/$name"
    fi
done

echo ">> Installing original Steam DLLs (from .steam_orig)"
for name in "${dll_names[@]}"; do
    cp -p "$game/$name$orig_suffix" "$game/$name"
done

echo ">> Verifying DLL hashes changed"
for name in "${dll_names[@]}"; do
    before=$(sha256sum "$backup_dir/$name" 2>/dev/null | cut -d' ' -f1 || echo "missing")
    after=$(sha256sum "$game/$name" | cut -d' ' -f1)
    if [[ "$before" == "$after" ]]; then
        echo "  WARNING: $name hash unchanged" >&2
    else
        echo "  $name: $before → $after"
    fi
done

# ── Phase 2: Standard Wine capture (evidence) ───────────────────────────────
if [[ "$battle_only" -eq 0 ]]; then
    echo ""
    echo ">> Phase 2: Standard Wine capture (native + wse2)"
    capture_failed=0
    for profile in native wse2; do
        echo ""
        echo ">> Capturing profile: $profile"
        if bash "$repo_root/tools/compatibility/wine_acceptance.sh" "$profile"; then
            echo "  $profile capture OK"
        else
            echo "  $profile capture FAILED" >&2
            capture_failed=1
        fi
    done

    if [[ "$capture_only" -eq 1 ]]; then
        echo ""
        echo "=== G5 capture complete (--capture-only) ==="
        echo "Run directories under ~/.cache/godotmbtoolset/spike-451/wine-*.XXXXXXXX"
        echo ""
        echo ">> Restoring no-steam DLLs from $backup_dir"
        for name in "${dll_names[@]}"; do
            if [[ -f "$backup_dir/$name" ]]; then
                cp -p "$backup_dir/$name" "$game/$name"
                echo "  restored: $name"
            fi
        done
        echo "DLLs restored. Run --battle-only for human Battle phase."
        exit 0
    fi
fi

# ── Phase 3: Interactive human Battle (WSE2, visible window) ─────────────────
echo ""
echo "============================================================"
echo ">> Phase 3: Interactive human Battle"
echo "============================================================"
echo ""
echo "Original Steam DLLs are now active."
echo ""
echo "  • Launch the game yourself (via Steam or:"
echo "    WINEPREFIX=~/.wine $wine/bin/wine $game/mb_warband_wse2.exe --module Native --no-intro)"
echo "  • The game window should appear on your desktop."
echo "  • Complete a Battle on scn_multi_scene_1 in multiplayer_bt mode."
echo "  • Observe: both-team spawns, infantry/cavalry routes,"
echo "    terrain/collision, 32-slot bot fill, and balance."
echo ""
echo "Press Enter when the Battle is complete and you're ready to record..."
read -r

# Record human observations
echo ""
echo ">> Recording human Battle observations..."
state_dir="$HOME/.cache/godotmbtoolset/g5-human-battle"
mkdir -p "$state_dir"

cat > "$state_dir/human-observations.md" << 'OBS'
# G5 Human Battle Observations

## Operator
_(fill in)_

## Battle Summary
- Map: scn_multi_scene_1
- Mode: multiplayer_bt
- Duration: _(fill in)_
- Result: _(fill in)_

## Checks
- [ ] Both-team spawns (player vs bot)
- [ ] Infantry routes
- [ ] Cavalry routes
- [ ] Terrain/collision
- [ ] 32-slot bot fill

## Balance Observations
_(record: spawn distance, route viability, cover, combat flow, etc.)_

## Blocking Defects
_(none / describe)_

OBS

echo "  observations template written to $state_dir/human-observations.md"
echo "  edit it with your observations, then re-run with --battle-only to restore DLLs."

# ── Restore no-steam DLLs ──────────────────────────────────────────────────
echo ""
echo ">> Restoring no-steam DLLs from $backup_dir"
for name in "${dll_names[@]}"; do
    if [[ -f "$backup_dir/$name" ]]; then
        cp -p "$backup_dir/$name" "$game/$name"
        echo "  restored: $name"
    else
        echo "  no backup for $name — leaving current state" >&2
    fi
done

# ── Summary ────────────────────────────────────────────────────────────────
echo ""
echo "=== G5 wizard complete ==="
echo "Capture runs: ~/.cache/godotmbtoolset/spike-451/wine-*.XXXXXXXX"
echo "Human observations: $state_dir/human-observations.md"
echo "DLLs restored to no-steam state."
echo ""
echo "Next: edit human-observations.md, then update docs/evidence/ and roadmap/todo."
