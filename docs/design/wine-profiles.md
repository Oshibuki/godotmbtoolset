# Standard Wine profile capture

- Date: 2026-12-29 (updated 2026-12-30 with #69 dedicated captures)
- Issue: #3, #69
- Status: dedicated 32-bit and x64 captures pass live under isolated Wine 11.0
  (process, UDP 7240 loopback bind, map load, replay). Every G1 to G5 gate
  still stays `NOT VERIFIED`; the capture is a technical prerequisite.

## Purpose

Define one configuration table that drives the launch, the working directory,
the generated server configs, and the manifest for all four Wine profiles:
`native`, `wse2`, `dedicated`, and `dedicated_x64`. Before this change the
32-bit dedicated profile started from `/game` with no generated configs, so
the manifest did not match what actually ran, and a short-lived process could
be lost when a later poll returned an empty list.

## One table drives the run

`tools/compatibility/wine_acceptance.py` defines a frozen `Profile` per name
in `PROFILES`. Each entry fixes the executable, the argument vector, the
working directory, and the configs the driver generates before launch:

- `native`: `mb_warband.exe -m Native`, runs from `/game`.
- `wse2`: `mb_warband_wse2.exe --module Native --no-intro`, runs from
  `/game`.
- `dedicated` and `dedicated_x64`: `command` keeps the portable relative
  contract `--config-path server.ini -r Native.txt --module Native`, run from
  `/work`. At launch the Wine runtime adapter resolves the two config names to
  Windows-absolute `Z:\work\server.ini` and `Z:\work\Native.txt` in `argv`.
  The dedicated server resolves relative config paths against its executable
  directory (`/game`, read-only), so relative names yield `Specified file does
  not exist` and drop to an interactive `Input:` prompt while the engine log
  stops at `Initializing lua...`. Keeping the drive-letter mapping in the
  runtime adapter (not in `PROFILES`) leaves the profile table portable for a
  future Windows runner, which would pass native paths instead.

The driver creates `server.ini` and `Native.txt` in `/work` with exclusive
opens, so a stale file from an earlier run aborts the capture instead of
being reused. `Native.txt` is byte-identical to
`tools/compatibility/warband_battle.txt` and uses the dedicated console
vocabulary this build accepts: `set_mission multiplayer_bt`,
`set_factions fac_kingdom_1 fac_kingdom_2`, and `set_bot_count <team>
<amount>`. The older `set_game_type` and `set_num_bots_team_*` commands are
rejected with `Unrecognized command`, and `start` without factions fails
with `Invalid factions`. `server.ini` forces loopback isolation
(`bLoopbackServer=true`, `sServerAddress=127.0.0.1`, `iServerPort=7240`)
and redirects the engine log. The driver marks both generated configs
read-only (mode 0444) before launch: the dedicated server normalizes and
rewrites `server.ini` on startup, which would otherwise change the bytes
recorded in the manifest and fail replay. The driver records each
generated config path and its SHA-256 in the manifest. `wine_acceptance.sh`
no longer pre-copies or edits these files; it only prepares empty log mounts.

The poll loop keeps every observed process in a keyed set, so an empty poll
after a brief process no longer erases the observation.

## Manifest structure

`capture` writes `evidence/manifest.json` with these top-level keys:

- `runner`, `schema_version` (`"wine_acceptance"`, `1`).
- `profile`, `command` (logical profile table with relative config names),
  `argv` (with the wine loader, game-mount executable path, and Wine-adapter
  translated guest config paths), `cwd`.
- `wine_sha256`, `wine` (`wine --version` output).
- `prefix`: `source: fresh-wineboot`, `path`, `arch`, `command`.
- `interfaces`, `isolation` (`network`, `game_dir`, `logs`,
  `libgl_always_software`, `xvfb`).
- `executable`, `executable_sha256`, `scene`, `scene_sha256`.
- `config`: per generated config, `{path, sha256}`. Present for the two
  dedicated profiles, `{}` for the clients.
- `steam_dlls`: `{sha256: {name: hash}, no_steam}`. The driver hashes
  `steam_api(64).dll` and any `.bak`, `.backup`, `.orig`, `.original`,
  `.old`, or `.steam` sibling in the game root and sets `no_steam` to
  `possible` when a backup differs from the live DLL, else `unknown`. It
  never modifies or replaces a DLL.
- `udp_7240`, `launcher_exit`, `processes` (`{pid, image}` list, accumulated
  across polls).
- `files`: SHA-256 of every file in the evidence directory except
  `manifest.json`.
- `probe`: process, window, map, battle, spawn, server, and UDP 7240
  summary from the engine log.
- `gates`: all five gates as `NOT VERIFIED`.

Evidence files beside the manifest: `screen.png`, `windows.txt`, `udp.txt`,
`engine.txt`, `wine.txt`, and `stored_engine.txt` when a stored engine log
exists.

## Validation boundaries

`verify` replays the evidence from the host and checks exactly these
boundaries, nothing more:

- profile, `command`, `interfaces == ["lo"]`, `scene`, and the
  `wine-` version prefix must match the profile table;
- `executable_sha256` and `scene_sha256` must be 64 lowercase hex digits;
- each evidence file must exist and match its `files` digest, so any
  post-capture edit is rejected;
- the screenshot must be 1024x768; a blank screen is reported as
  `blank_screen` but does not reject the run;
- every recorded process must have `pid > 1` and an image basename equal to
  the profile executable;
- for the dedicated profiles, `work/server.ini` must contain the loopback
  options and `work/Native.txt` must equal `BATTLE` byte for byte;
- UDP 7240 bindings are re-parsed from `udp.txt`, not copied from the
  manifest.

The runner never claims a gate. G1 to G5 evidence needs a real run under the
accepted environment and stays outside this tool's scope. W04 owns strict
replay and the tamper matrix; this runner only guarantees that its own
manifest is replayable.

## No-steam source marker

The game directory still contains no-steam replacement DLLs. This capture
reuses the recorded WSE2 conclusion in
[`wine-no-steam-probe.md`](wine-no-steam-probe.md) instead of re-testing it,
and records DLL identities through `steam_dlls` only. The structured
preparation record is in
[`docs/evidence/wine-profiles.json`](../evidence/wine-profiles.json).

> AI生成
