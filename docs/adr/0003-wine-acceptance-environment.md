# ADR 0003: Use isolated Wine for Warband acceptance

- Status: accepted
- Date: 2026-12-28

## Context

The product scope originally required an isolated 64-bit Windows guest for the
G4 dedicated-server acceptance and Native/WSE2 release acceptance. No running
Windows guest is available on the development host, and the user updated the
acceptance direction to the locally installed Steam Warband and WSE2 builds
launched through Wine on this Linux host.

The host has the Steam installation with `mb_warband.exe`, the WSE2 clients,
the 32-bit and x64 WSE2 dedicated servers, and Wine 11.0. The Steam log
directory contains an earlier WSE2 client run that reached `Starting game...`
and `Starting map multi_the_hall in mode multiplayer_duel`.

The acceptance environment must still keep the game installation read-only,
run each attempt in a private prefix and evidence directory, expose only
loopback networking, and never include credentials or private data.

## Decision

Use the locally installed Steam Warband and WSE2 Windows x64 binaries launched
through Wine as the G4 and G5 acceptance environment in place of a Windows
guest. Run Wine, the virtual display, and evidence capture inside an isolated
namespace with read-only access to the game installation and loopback-only
networking.

The tested artifact remains the Windows Warband binaries. Dedicated-server
acceptance covers both the 32-bit and x64 WSE2 dedicated executables.

All existing gate requirements remain unchanged. G1 still requires reparsing
exported files. Process launch, window presence, a stock scene hash, log
keywords, or a server port observation are environment probe observations, not
G1 through G5 evidence. Environment probes must be reported separately from
acceptance gates.

## Consequences

- `docs/product-scope.md` describes G4 and G5 under the isolated Wine
  environment.
- `tools/compatibility/wine_acceptance.py` records probe observations and
  leaves G1 through G5 unverified until real export, map, spawn, and human
  evidence exists.
- Wine behavior may differ from native Windows. Results prove the documented
  Wine environment only and must state that boundary.
- Human checks of spawns, routes, terrain, collision, and Battle balance remain
  required for G4 and G5.

## Rejected alternatives

### Keep waiting for an isolated Windows guest

Rejected because no guest is available and the user changed the acceptance
direction to the local Wine environment.

### Run a native Linux server instead of the Windows binaries

Rejected because Warband ships Windows executables and the acceptance target is
the Windows build under Wine.

### Treat environment probe output as gate evidence

Rejected because a stock scene hash and process launch do not prove export
reparse, map load, spawn, dedicated bind, or human playability.

## Verification required before implementation claims this contract

- Confirm the isolated Wine profiles reach a real Battle map load and bind the
  loopback server port with replayable evidence.
- Confirm probe tampering and stale evidence are rejected by the replay
  checker.
- Confirm Native and WSE2 client and dedicated profiles record the exact tested
  executable, scene, and configuration hashes.
- Confirm human G4 and G5 checks are recorded separately from automated probes.
