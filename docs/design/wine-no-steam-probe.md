# Isolated no-steam Warband probe

- Date: 2026-12-28
- Issue: #3
- Status: environment probe verified for the WSE2 client only; G1 to G5 remain
  unverified.

## Purpose

Record the first isolated Wine/Proton run that reached a multiplayer Battle map
load and bound the loopback server port using the local no-steam Warband build.
This is an environment probe, not acceptance evidence for an exported map.

## Launch path

The host game directory is a Steam-independent build. The local wrapper
`warband-no-steam.sh` reuses `SteamLinuxRuntime_sniper` and `Proton 8.0` with
`compatdata/48700`. The wrapper and all game files stay read-only during the
run.

`tools/compatibility/wine_no_steam.sh` wraps that launch in `bwrap` and `Xvfb`:

- loopback-only network namespace;
- read-only game and Steam roots;
- private hardlink copy of the runtime tree and private copy of
  `compatdata/48700` per run;
- writable log and DXVK cache paths redirected to the private run directory;
- evidence and manifest written under the private cache.

`tools/compatibility/wine_no_steam.py` records hashes, process and window
observations, engine log lines, UDP 7240 state, screenshots, and a manifest,
and replays the evidence from the host.

## Reproduce

```bash
bash tools/compatibility/wine_no_steam.sh wse2 \
  --timeout 220 --shot-interval 0 --wined3d --software \
  --actions "$HOME/.cache/godotmbtoolset/spike-451/actions-exp3.json"

python3 -B tools/compatibility/wine_no_steam.py \
  "$HOME/.cache/godotmbtoolset/spike-451/<run-dir>" wse2
```

The measured run used the actions recorded in the manifest to navigate
Multiplayer, Host a Game, Battle, and Start Map.

## Measured result

- Environment: `wine-8.0`, `Proton 8.0`, `PROTON_USE_WINED3D=1`,
  `LIBGL_ALWAYS_SOFTWARE=1`, Xvfb `1024x768x24 -nolisten tcp`.
- Process and window `Mount&Blade Warband WSE2` observed.
- Engine log reached `Starting map multi_scene_1 in mode multiplayer_bt`.
- UDP 7240 bound: `00000000:1C48`.
- No leftover processes after cleanup.
- No spawn lines were observed; G3 both-team spawn is still unverified.

The structured summary is in
[`docs/evidence/wine-no-steam-probe.json`](../evidence/wine-no-steam-probe.json).

## Diagnosis

The default hardware/DXVK path stalled at `Initializing device...` and exited
silently because Xvfb does not provide DRI3 or Vulkan presentation. Switching
to `PROTON_USE_WINED3D=1` with software rendering allowed the menu-driven
Battle launch path to complete.

## Boundary

- This probe covers the `wse2` client profile only. The `native` profile full
  replay and both dedicated server profiles remain unverified.
- The scene is the installed stock Native scene, not an exported map. No G1 to
  G5 gate is satisfied, and all gates remain `NOT VERIFIED`.
- The game directory contains no-steam replacement DLLs. G5 release evidence
  must re-test the original Steam DLLs.
- Human G4 and G5 checks remain separate and are recorded with
  [the human acceptance checklist](human-acceptance-checklist.md).
