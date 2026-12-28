# ADR 0002: Reuse community Godot MCP through an adapter

- Status: accepted
- Date: 2026-12-28

## Context

Community projects already provide Godot editor bridges, screenshots, runtime
input, logs, and playtest control. Rebuilding those features would delay the
Warband map workflow. Those projects use Godot scene and node concepts that do
not define the Warband map model.

GodotMBToolset needs one canonical map model for .sco data, transactions, scene
revisions, validation, and export. An agent must not bypass that model by
editing a Godot projection directly.

## Decision

Reuse a community Godot MCP project through a replaceable adapter.

The system has these ownership boundaries:

~~~text
Agent
  │
GodotMBToolset Warband MCP
  │
Engine-independent map core
  │
Godot adapter
  │
Community Godot MCP addon or local bridge
  │
Godot editor and runtime
~~~

GodotMBToolset owns:

- The map project and canonical scene data.
- Warband .sco import and export.
- Native coordinate and rotation conversion.
- Scene objects, terrain, entry points, and AI Mesh semantics.
- Transactions, revisions, durable journals, undo, and scene hashes.
- Validation, layout plans, staging exports, and acceptance evidence.

The community adapter may provide:

- Godot editor connection and viewport state.
- Godot projection updates.
- Screenshots and camera control.
- Runtime input and playtest control.
- Godot logs and runtime state.

The default MCP configuration exposes only GodotMBToolset's domain tools to the
agent. Direct community tools are available only in an explicit debugging
profile.

The canonical map model generates the Godot projection. A community tool result
can enter the canonical model only through a validated domain transaction.
Screenshots and runtime results are converted into the project's evidence
format with the scene revision, object IDs, camera data, world bounds, logs,
and warnings.

The adapter negotiates capabilities at startup. Missing screenshots, runtime
input, or runtime state produce an explicit unsupported result. Headless map
operations remain available when the adapter is absent.

## Candidate evaluation

The first evaluation set includes:

- [IvanMurzak/Godot-MCP](https://github.com/IvanMurzak/Godot-MCP), whose README
  states Apache-2.0 licensing, Godot 4.3+ .NET support, C# editor integration,
  screenshots, atomic edits, and local operation.
- [NPGameDev/godot-mcp-toolkit](https://github.com/NPGameDev/godot-mcp-toolkit),
  whose README states MIT licensing, Godot 4.2+ support, a local bridge, and a
  project extension API.
- [satelliteoflove/godot-mcp](https://github.com/satelliteoflove/godot-mcp),
  whose README states MIT licensing, Godot 4.5+ support, deterministic
  playtesting, runtime state, input, and screenshots.

The project will select a primary dependency only after a compatibility spike.
The spike must test the pinned Godot .NET build, local operation, the adapter
boundary, evidence metadata, failure recovery, and both Linux development and
Windows acceptance workflows.

## Consequences

- The project avoids rebuilding general Godot editor automation.
- Warband semantics remain independent of a community project's node model.
- The primary community dependency can change without changing the map format.
- The adapter needs a compatibility test suite for every dependency upgrade.
- A community MCP project cannot be treated as a source of truth for .sco data
  or Warband validation.
- The exact adapter mechanism remains an implementation choice until the
  compatibility spike compares an extension API, a local bridge, and an
  internal MCP client.

## Rejected alternatives

### Expose two unrestricted MCP servers

Rejected because an agent could choose a generic Godot edit instead of a
transaction against the Warband map model. The two servers would also expose
overlapping scene operations.

### Make a community Godot scene the canonical map

Rejected because a Godot scene does not preserve the required Warband source
records, unknown .sco data, or export semantics.

### Fork a community project before testing an adapter

Rejected because a fork creates maintenance work before the integration
boundary and required capabilities are known.

## Verification required before implementation claims this contract

- Compare the candidate licenses, releases, and local network behavior.
- Confirm the pinned Godot .NET version for each candidate.
- Confirm projection updates and revision metadata.
- Confirm screenshot and runtime evidence conversion.
- Confirm adapter failure leaves the headless map core usable.
- Confirm the selected adapter works on the Windows Native and WSE2 test
  environment.
