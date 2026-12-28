# ADR 0004: Select IvanMurzak Godot-MCP as the primary community dependency

- Status: accepted
- Date: 2026-12-28

## Context

ADR 0002 established a replaceable adapter over a community Godot MCP project
and required the primary dependency to be selected after the compatibility
spike. The Linux spike compared IvanMurzak/Godot-MCP, NPGameDev/godot-mcp-toolkit,
and satelliteoflove/godot-mcp against a disposable Godot fixture.

The observed capabilities differ. IvanMurzak exposes editor RQL reads and
saves, game-run output, and a release runtime that can be explicitly
initialized with a local loopback server and a read-only runtime state tool.
NPGameDev provides a project extension API with a read-only state tool in the
editor, but the release build did not load the extension. satelliteoflove
provides deterministic playtest freeze and frame stepping and runtime state in
the editor, but its release game bridge did not activate the debugger channel.

## Decision

Select IvanMurzak/Godot-MCP at version 0.49.0, commit
`fb1b1680b64a7e0cefaadcdc58a8b44abc2e0746`, as the primary community Godot MCP
dependency behind the replaceable adapter.

The adapter remains the only path from community results into the canonical
map model. The default MCP configuration exposes only GodotMBToolset domain
tools. Direct community tools remain available only in an explicit debugging
profile. The runtime profile uses Custom mode with a loopback-only local
server and explicit initialization.

## Consequences

- Adapter implementation targets the IvanMurzak editor bridge, runtime
  initialization, and read-only runtime state interface.
- The other candidates remain reference implementations and fallback options;
  replacing the primary dependency does not change the map format.
- Interactive editor input, MCP writes, and real Battle-scene runtime state
  remain verification items rather than assumed capabilities.
- Capability negotiation still reports missing capabilities explicitly and
  falls back to headless map operations.

## Rejected alternatives

### Keep the choice open until Windows acceptance

Rejected because the compatibility spike already distinguishes the candidates
on the capabilities needed for the adapter, and the primary dependency can be
replaced without changing the map model.

### Select satelliteoflove for deterministic playtest

Deferred because its release build did not activate the debugger channel; it
remains a fallback if deterministic playtest becomes a hard requirement.

### Select NPGameDev for its extension API

Deferred because the release build did not load the extension; its editor
extension remains a useful reference for future capability work.

## Verification required before implementation claims this contract

- Confirm projection updates, runtime state, logs, and failure recovery on a
  real fixture scene.
- Confirm interactive input and MCP write behavior, which the spike did not
  cover.
- Confirm the adapter works on the isolated Wine acceptance workflow where
  applicable.
- Re-run the compatibility matrix for every dependency upgrade.
