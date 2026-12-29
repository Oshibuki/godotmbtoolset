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
- No spawn lines were observed in the stock probe; G3 spawn evidence comes from
  the separate staged-export observer review below.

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
It selects Swadia, enters Battle through the class and equipment screens, and
collects `spawn_candidate` frames at spawn, during a forward walk and during a
look sweep.

WSE2's threaded renderer drops synthetic X11 clicks under Xvfb. The capture
driver disables those threads only in the sandbox's private `compatdata` copy,
after `bwrap` has bound it; the overridden keys are recorded in the manifest
under `private_config.wse2_rgl_overrides`. The host prefix and read-only game
directory stay unchanged.

```bash
bash tools/compatibility/wine_no_steam.sh wse2 \
  --timeout 260 --shot-interval 0 --wined3d --software \
  --actions tools/compatibility/battle_spawn.json
```

Earlier stock-scene diagnostic runs confirmed host settings, Battle start,
UDP 7240 and the faction menu, but synthetic clicks did not leave the menu.
They produced no spawn proof. Their last diagnostic manifest has SHA-256
`7e5c8e96d4b52a0adb5240687c7df1ee00eaab99aaafa1416d554607783f70c4`.

For the 2026-12-29 staged-export live run
`22a56bed-1325-4545-b741-be392087e85b`, the private thread overrides made the
planned clicks work and the run entered `Starting map multi_scene_1 in mode
multiplayer_bt` on export run `797f6f61-7c9d-4919-aaee-b6440944e199`,
revision 1. The human observer identified the team 1 player as Swadia from the
troop's distinctive clothing and equipment in `shot_spawn.png`, and a team 2
bot on the distant hillside in `shot_advance4.png`; friendly team bots carried
overhead faction flag markers while the enemy bot did not. Strict replay
accepted the review JSON and reported `probe.reviewed_spawns` for both teams.
The probe replay still keeps all gate fields `NOT VERIFIED` by design; the
separate [G3 evidence record](../evidence/g3-battle-and-both-teams.json) marks
G3 PASS for this staged export, with G1 PASS, G2 NOT VERIFIED for this export,
and G4/G5 NOT VERIFIED. The earlier partial
[diagnostic record](../evidence/g3-battle-spawn-diagnostic.json) is historical
and marked superseded.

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

Build labeled candidate contact sheets, `candidate-shots.json` and a
`review.template.json` from a capture before filling the review:

```bash
python3 -B tools/compatibility/spawn_contact_sheet.py "$run" --out-dir "$review_dir"
```

```bash
python3 -B tools/compatibility/wine_no_steam.py "$run" wse2 \
  --require-spawns "$revision" --spawn-review "$review"
```

Replay checks the review against the requested revision and the capture.
Only shots marked `spawn_candidate` after the observed Battle start qualify.
Replay trusts the observer's interpretation of the pixels. It reports
`probe.reviewed_spawns` separately and cannot promote a stock no-steam run
to an exported-scene gate.
