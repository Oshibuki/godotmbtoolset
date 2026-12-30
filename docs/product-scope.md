# Product scope

## Goal

GodotMBToolset will provide an MCP toolset that lets an AI agent inspect,
design, edit, validate, and export Mount & Blade: Warband scene maps. The first
maps target multiplayer Battle. The project will also provide a Godot visual
editor and a headless workflow that share the same map model and editing
operations.

## Confirmed product decisions

### Runtime modes

- Headless mode is required for agent-driven automation and CI-style checks.
- Godot editor mode is required for visual inspection and human takeover.
- Both modes share the map model, validation rules, transaction journal, and
  export pipeline.

### Agent workflow

- An agent may generate a complete playable map from a design brief.
- An agent may also make narrow edits such as moving a wall, changing terrain,
  or adjusting spawn points.
- The agent workflow includes spatial inspection, validation, undo, and
  iterative correction.

### Multiplayer priority

1. Battle
2. Team Deathmatch
3. Siege

The first multiplayer workflow must account for team spawn areas, routes to
the fight, cover, mounted movement, and infantry movement.

### Input modules

The importer must support a compiled module without Module System Python
sources. Native is the initial reference module. A custom module is selected
by its local directory and supplies the available scenes, resources, and
objects.

### UnityMBToolset relationship

The Godot implementation will reuse the proven MCP vocabulary, transaction
semantics, tests, and map workflow from the local Warband MCP agent kit where
those contracts are engine-independent. It will not require Unity at runtime.

Unity-specific coordinate and export assumptions remain provisional until the
Godot implementation and a target Warband build verify them.

### Capability borrowing and runtime language

The project borrows domain semantics and factual Warband format specifications
from `oh-my-scene` v0.1.4 and re-implements them in the pure C# map core,
without vendoring its source or adopting a Rust/Tauri runtime. See
[ADR 0005](adr/0005-borrow-oh-my-scene-capabilities.md),
[ADR 0006](adr/0006-keep-csharp-map-core.md),
[the architecture overview](design/architecture.md),
[the borrowing plan](design/oh-my-scene-borrowing.md), and
[Warband map-making notes](design/warband-map-making-notes.md). The S0–S3
capability track in [the roadmap](roadmap.md) is independent of G1–G5 and
grants no gate credit.

### Community Godot MCP integration

The project may reuse a community Godot MCP project through a replaceable
adapter. The community project can provide Godot editor connection, projection
updates, screenshots, camera control, runtime input, runtime state, and logs.

The engine-independent map core remains the owner of the canonical map project,
Warband .sco data, scene revisions, transactions, validation, export, and
acceptance evidence. The default MCP configuration exposes only GodotMBToolset
domain tools. Direct community tools are available only in a debugging profile.

Community results enter the canonical map only through a validated domain
transaction. The adapter negotiates capabilities and returns explicit
unsupported results for missing features. The project selects a primary
community dependency after the compatibility spike described in
[the community Godot MCP adapter design](design/community-godot-mcp-adapter.md).

### Capability priority

| Priority | Capability |
| --- | --- |
| P0 | Module discovery, resource loading, SCO read and write, terrain, scene objects, entry points, and in-game validation hooks. |
| P1 | Agent spatial inspection, screenshots or equivalent visual evidence, batch editing, collision checks, undo, and map quality checks. |
| P2 | Deterministic map generation, AI mesh editing, procedural flora, terrain erosion, and automatic decoration. |
| P3 | Particle effects, shader parity, lighting bake, and broader module editing. |

The first milestone is one multiplayer map that an agent can edit, export, and
prove playable in Warband. The [roadmap](roadmap.md) tracks the steps from the
current G1 evidence to that milestone at G4.

## Existing evidence

- The [headless MCP server](design/mcp-export.md) exposes sixteen scene, resource,
  and advisory tools: a bounded summary, filtered object pages, revision-keyed
  deltas, bounded terrain pages, BRF resource and mesh reads, session-free
  inspection and catalog, terrain-code decoding, surface probing, an offline
  advisory risk report, preview, commit, undo, validation, and export.
  The [read-only replay](evidence/sco-native-multiplayer-read-replay.json)
  covers all 20 Native scenes with no exported byte change.
  The [staged Native export](evidence/mcp-export.json) passed G1 at revision 1
  after a prop move. The server reparsed the file and checked its structure
  and hash against the committed scene. The AI mesh is stale.
- The [Godot map GUI prototype](design/godot-map-gui.md) renders the real
  Native scene from bounded MCP pages and drives select, preview-to-commit,
  undo and validated export through MapCore. Its
  [screenshot and replay](evidence/godot-map-gui.json) cover 624 objects, the
  bounded SCO terrain heightfield, 69 resolved BRF model groups with real DDS
  diffuse textures, explicit diagnostic placeholders for 122 unresolved
  objects, and revisions 0 to 2. Terrain and BRF presentation remains prototype
  projection; normal maps/shader effects/animation are not included, and the
  prototype window remains a derived projection.
- Production milestone M1 automated evidence is recorded: the production
  EditorPlugin addon docks the projection, inspector and export panels inside
  the pinned Godot 4.5.1 Mono editor and completes the real select → preview →
  commit → staged export → undo loop through MapCore over MCP
  ([plugin acceptance](evidence/m1-plugin-acceptance.json)). Coordinates,
  rotation, unit scale and terrain-cell mapping are verified in the Godot
  runtime against a committed Native golden sample with tamper-negative replay
  ([coordinate golden](evidence/m1-coordinate-mapping.json)). These are
  automated evidence only: the M1 human checklist remains pending operator
  sign-off and does not change G1–G5 or promote a gate.
- An edited revision 1 Native export ([run `a73e04d4…`](evidence/g2-staged-battle-load.json))
  passed G1 and loaded in an isolated no-steam WSE2 client for G2. The launcher
  mounted the verified staged bytes read-only before launch and recorded the
  expected Battle map-start line and a post-load view. The AI mesh stayed
  stale. The MCP export report itself leaves G2 through G5 NOT VERIFIED;
  separate live records establish G2 and, for one staged export, G3. G4 human
  playtesting passed on staged export run `f0bc6094`; G5 release **PASS** with
  original Steam DLLs, standard Wine captures (native + wse2), and human-completed
  Battle with no blocking defects.
- The [headless C# map core](design/map-core.md) imports a scene, previews
  and commits prop moves, resumes saved edits, and persists LIFO undo.
  The [Native sample replay](evidence/map-core.json) restored the original
  bytes and content hash after two commits and two undos. Godot integration
  still uses a disposable fixture.
- A local UnityMBToolset reference documents module import, BRF synchronization,
  scene editing, terrain tools, AI mesh export, and Warband export.
- A local Warband MCP agent kit defines scene summary, entity queries, terrain
  edits, prop edits, entry points, map generation, validation, export, and undo
  tool shapes.
- The local Native module contains twenty multiplayer scene files and the
  Warband executable and dedicated-server binaries. An isolated no-steam WSE2
  probe reached `Starting map multi_scene_1 in mode multiplayer_bt` and bound
  UDP 7240 under wined3d software rendering. This probe used a stock map
  and satisfies no acceptance gate. G4 human playtesting passed on staged
  export run `f0bc6094`; G5 release **PASS** with original Steam DLLs and
  human-completed Battle; no blocking defects.
  G3 is separately recorded for one staged no-steam WSE2 export with both-team
  observer review.
- The [standard Wine replay](evidence/wine-acceptance-replay.json) passed
  offline checks on synthetic captures for all four profiles. A real
  positive record in the standard format remains pending. The stock WSE2
  probe used a separate capture format and a different SCO hash from the
  revision 1 staged export.
- A pure C# `.sco` parser/serializer round-trips the golden Native scene and
  all twenty Native multiplayer scenes byte-identically at file level. Godot
  conversion and in-game load remain unverified.
- The Linux compatibility fixture uses a pinned Godot .NET build outside the system PATH.

## Provisional contracts to preserve

The existing agent kit provides useful candidate contracts, but they are not
accepted as Godot engine facts until verified.

- MCP transport uses stdio and JSON-RPC 2.0 for the agent-facing server.
- Reads have no scene side effects.
- Read-only MCP tools return bounded results. The scene `read` contains counts
  rather than an object dump. `read_objects` caps each page at 200 records,
  preserves source order, and supports expected-revision, kind, inclusive
  native-region, and stable-ID filters.
- Clients synchronize incrementally: after the first bounded summary and object
  pages, `read_delta` folds journal-touched stable IDs into current-state
  upserts keyed by scene revision. It does not emit previews or infer deletion
  from unknown IDs.
- Mutations use transactions, expected scene revisions, savepoints, durable
  journals, and LIFO undo.
- Layout plans are deterministic JSON artifacts. Export is a separate step.
- The `.sco` byte layout is observed and round-trip verified for Native scenes;
  Godot-to-Warband coordinate, unit, and rotation semantics still require
  engine-side and target-build verification.
- Screenshot and camera sensing use an evidence contract with a scene revision,
  camera data, world bounds, and object IDs. The selected community adapter must
  provide the required data before the evidence can satisfy an acceptance gate.

## Acceptance boundary

The first acceptance path must prove all of the following on a real Native
multiplayer scene or an equivalent test module:

1. A module can be discovered and loaded without Module System sources.
2. An agent can inspect the scene and make a bounded edit.
3. The edit can be undone and the scene state returns to its prior hash.
4. Export writes a Warband-consumable scene artifact with validation output.
5. The target Warband build can load the exported scene and start the intended
   multiplayer mode.

File-level round trips and mock bridge tests do not replace the final in-game
acceptance.

## Empirical verification items

The design choices are accepted. These items require tests against real tools
and target game files.

- Which Godot major and minor version will be pinned?
- Which community Godot MCP project and release will be the primary adapter?
- Which adapter mechanism will pass the compatibility spike?
- Which Warband build and WSE or dedicated-server path define acceptance?
- What exact coordinate mapping and unit scale does the Godot scene use?
- What multiplayer map metrics define acceptable balance for the first Battle
  benchmark?

## Project storage and acceptance contract

Use a versioned directory per scene. Keep the read-only source snapshot,
normalized JSON, checksummed terrain and navigation binaries, history and
derived caches separate. Publish JSON schemas and reversible migrations.
Store module IDs and fingerprints in the project. Keep machine paths local.

The standalone Godot application and headless workflow share a pure C# core.
Compute in double precision in native coordinates. Verify axis, unit,
rotation and byte layout against golden samples. Require a byte-identical
unedited round trip. Keep object IDs independent of native indices. Preserve
unknown bytes in place and block export if an edit may invalidate them.
Read BRF resources without writing them. Edit height and basic ground layers.
Preserve and validate the AI mesh and mark it stale after significant edits.

Use an existing Native Battle map with 32 slots, two fixed spawn areas and
a fixed seed. Write only to isolated staging copies. Never include test
markers in a release or connect to production servers.

| Gate | Required evidence |
| --- | --- |
| G1 | Reparse the exported files. |
| G2 | Load the map in Warband. |
| G3 | Start Battle and verify both teams spawn. |
| G4, first milestone | Run a local dedicated server in an isolated Wine prefix on loopback. At least one human checks both spawns, infantry and cavalry routes, terrain and collision. Fill slots with bots where supported. |
| G5, release | Pass Native and WSE2 under isolated Wine. At least one human completes a Battle and evaluates balance. |

Technical errors block release. Report balance metrics until thresholds are
calibrated. Preserve project and scene versions, resource fingerprints,
exports, hashes, validation, views, logs, routes and results per immutable run.
Human G4 and G5 checks use the
[human acceptance checklist](design/human-acceptance-checklist.md) and are
recorded separately from automated probe evidence.
See [ADR 0003](adr/0003-wine-acceptance-environment.md) for the Wine acceptance
environment. Environment probes do not satisfy a gate. See the
[Linux fixture results](design/community-godot-mcp-adapter.md#linux-compatibility-run-on-2026-12-28)
for the limits of the current evidence.

> AI生成
