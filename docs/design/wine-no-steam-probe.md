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

## Battle spawn diagnostics for #9

The 1024×768 WSE2 action file assumes the original host defaults. It disables
public listing, selects Ruins and Battle, and sets 32 slots with 15 Swadian
bots and 16 Vaegir bots. Check the host screenshot before interpreting a run.
The script attempts Swadia, the first troop, and default equipment. It captures
the field and holds Tab for the roster.

```bash
bash tools/compatibility/wine_no_steam.sh wse2 \
  --timeout 240 --shot-interval 0 --wined3d --software \
  --actions tools/compatibility/battle_spawn.json
```

Four diagnostic runs ended without proof of either spawn. The last run
confirmed the slot and bot settings, Battle start, UDP 7240, and the faction
menu. After KWin started inside Xvfb, the game had focus but the captures
were black. The engine recorded no spawn lines. The action file omits KWin.
The troop and equipment clicks remain unverified. The last diagnostic
manifest has SHA-256
`7e5c8e96d4b52a0adb5240687c7df1ee00eaab99aaafa1416d554607783f70c4`.

### Replay a reviewed capture

Ordinary replay checks probe integrity only. For a scene with a known
revision, add `--scene-revision "$revision"` at capture time. Leave it unset
for an unversioned stock scene. Never assign a revision after capture.

An observer must see a player or bot in the world for each team. Record
how the frame identifies the team and its spawned actor. A menu, roster,
bot count, or join message alone cannot establish spawn. Keep the review
outside the immutable evidence directory. Use a JSON object with these fields.

- `manifest_sha256` hashes the exact bytes of `evidence/manifest.json`.
- `scene_revision` and `scene_sha256` identify the reviewed scene.
- `teams` maps keys `"1"` and `"2"` to separate observations. Each contains
  `actor` (`player` or `bot`), `observation` (visual details), `shot` (PNG
  basename), and `sha256` (PNG digest).

```bash
python3 -B tools/compatibility/wine_no_steam.py "$run" wse2 \
  --require-spawns "$revision" --spawn-review "$review"
```

Replay checks the review against the requested revision and the capture.
Only shots marked `spawn_candidate` after the observed Battle start qualify.
Replay trusts the observer's interpretation of the pixels. It reports
`probe.reviewed_spawns` separately and cannot promote a stock no-steam run
to an exported-scene gate.
