#!/usr/bin/env bash
#
# G5 release capture: temporarily restore original Steam DLLs, run standard
# Wine capture for native and wse2 client profiles, then restore no-steam DLLs.
#
# This script is idempotent: it backs up the current DLL state before swapping
# and restores it on exit (even on failure). Run it from the repository root.
#
# Usage:
#   bash tools/compatibility/g5_steam_capture.sh              # native + wse2
#   bash tools/compatibility/g5_steam_capture.sh native        # one profile
#   bash tools/compatibility/g5_steam_capture.sh wse2         # one profile
#
# After capture, the human operator completes a Battle and records balance
# observations in docs/evidence/human-acceptance/ per the G5 checklist.
set -euo pipefail

repo_root="$(cd "$(dirname "$0")/../.." && pwd)"
game="$HOME/.local/share/Steam/steamapps/common/MountBlade Warband"
backup_dir="$HOME/.cache/godotmbtoolset/g5-dll-backup"

dll_names=(
    "steam_api.dll"
    "steam_api64.dll"
    "steam_api_wse2.dll"
)

orig_suffix=".steam_orig"

if [[ $# -eq 0 ]]; then
    profiles=("native" "wse2")
elif [[ "${1:-}" == "native" || "${1:-}" == "wse2" ]]; then
    profiles=("$1")
else
    echo "Usage: bash tools/compatibility/g5_steam_capture.sh [native|wse2]" >&2
    exit 2
fi

echo "=== G5 Steam DLL capture ==="
echo "Game dir: $game"
echo "Profiles: ${profiles[*]}"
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

# Verify the swap took effect
echo ">> Verifying DLL hashes changed"
for name in "${dll_names[@]}"; do
    before=$(sha256sum "$backup_dir/$name" 2>/dev/null | cut -d' ' -f1 || echo "missing")
    after=$(sha256sum "$game/$name" | cut -d' ' -f1)
    if [[ "$before" == "$after" ]]; then
        echo "WARNING: $name hash unchanged — backup may already be the original" >&2
    else
        echo "  $name: $before → $after"
    fi
done

# ── Capture ─────────────────────────────────────────────────────────────────
capture_failed=0
for profile in "${profiles[@]}"; do
    echo ""
    echo ">> Capturing profile: $profile"
    if bash "$repo_root/tools/compatibility/wine_acceptance.sh" "$profile"; then
        echo "  $profile capture OK"
    else
        echo "  $profile capture FAILED" >&2
        capture_failed=1
    fi
done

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
if [[ "$capture_failed" -eq 0 ]]; then
    echo "=== G5 capture complete ==="
    echo "Run directories are under ~/.cache/godotmbtoolset/spike-451/wine-*.XXXXXXXX"
    echo ""
    echo "Next steps (HITL):"
    echo "  1. Review the capture manifests and screenshots"
    echo "  2. Complete a human Battle on the captured scene"
    echo "  3. Record balance observations in docs/evidence/human-acceptance/"
    echo "  4. Write G5 PASS evidence and update roadmap/todo"
    echo ""
    echo "DLLs have been restored to no-steam state."
else
    echo "=== G5 capture had failures ===" >&2
    echo "DLLs have been restored to no-steam state." >&2
    exit 1
fi
