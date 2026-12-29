# Headless MCP and staging export

Issue #12, issue #24, issue #25, issue #26 and issue #27 expose eleven tools over one JSON-RPC 2.0 stdio connection.
[MapProject](map-core.md) owns the scene, journal, validation, and SCO bytes.
This host runs in explicit headless mode. It has no Godot connection or
community tools.

## Start a session

Run a disposable server with the pinned .NET SDK 8.0.428, Bubblewrap, and the
Native sample. Set `GMBT_CACHE` to a cache containing `sdk` and `GMBT_SCENE`
to the golden SCO to override the [runner's defaults](../../tests/Mcp/run.sh).

```bash
bash tests/Mcp/run.sh --stdio
```

The runner mounts the source and SDK read-only and disables networking.
The project and exports live in a private temporary filesystem until EOF.
Send one UTF-8 JSON object per line on stdin. Only responses go to stdout.

```jsonl
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"local-client","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"read","arguments":{}}}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"validate","arguments":{"expected_revision":0}}}
```

The server advertises protocol version `2025-06-18`. A client that supports
this version sends the initialized notification before any tools request.
Notifications receive no response and cannot invoke tools.

For a persistent project, the trusted host supplies the built
[Mcp.dll](../../src/Mcp/Mcp.csproj) and a private local project directory.
Use the import form only for a new directory. Use the second form to reopen it.

```bash
dotnet "$MCP_DLL" --headless "$PROJECT_DIR" --import "$GMBT_SCENE"
dotnet "$MCP_DLL" --headless "$PROJECT_DIR"
```

## Tool contract

Send `params.name` and `params.arguments` to `tools/call`. Tool results contain
the same JSON in `structuredContent` and in the text content. Check `isError`
before reading the payload. Input schemas reject unknown fields, duplicate
fields, and paths. Tool arguments never choose the project, source, or destination.

| Tool | Required arguments | Result |
| --- | --- | --- |
| `read` | None | Session ID, revision, content hash, SCO version, terrain, AI mesh, validation, and objects with stable IDs, kinds, and native positions. |
| `inspect` | None | Committed objects with stable IDs, kinds, native IDs, resource names, entry numbers, and native positions. An optional `object_id` returns the full rotation and scale of that one object; an optional `expected_revision` rejects a stale read. |
| `catalog` | None | Advisory resource catalog of referenced kind counts, resource names, and native IDs, plus an explicit `missing_source` status for module references outside committed SCO state. An optional `expected_revision` rejects a stale read. |
| `decode_terrain` | `code` | Advisory Terrain-code decoding into six packed words and named fields, grid step, sampling range, physical range, and compatibility with the committed SCO ground grid. An optional `expected_revision` rejects a stale read. |
| `probe` | `x`, `y`, `surface` (`ground`, `water`, `nav`, `model`) | Side-effect-free height probe of one surface at an XY coordinate. Optional `code`, `face`, and `expected_revision`. Returns the revision, content hash, normalized `request`, `surface` availability flags, `preview_only`, `terrain_code_compatibility`, and `advisory`. |
| `risk_report` | None | One offline advisory risk report covering all nine documented finding codes. Optional `code` for terrain-code grid compatibility and `expected_revision` to reject a stale read. Returns the revision, content hash, `advisory`, `finding_codes`, `thresholds`, `sources`, `preview_only`, `terrain_code_compatibility`, `summary`, `findings`, `confirmed_intersections`, and `suspected_intersections`. |
| `preview` | `session_id`, `expected_revision`, `object_id`, `position` | A new `preview_id`, base revision, candidate content hash, prop position, and validation. A successful preview replaces the previous preview. |
| `commit` | `session_id`, `expected_revision`, `preview_id` | The new committed revision, content hash, and validation. |
| `undo` | `session_id`, `expected_revision` | The previous content and hash at a new revision. Undo consumes the latest remaining commit and expires any preview. |
| `validate` | `expected_revision` | Current content hash and validation. An optional `run_id` requests a fresh disk check of that run against the current revision. |
| `export` | `session_id`, `expected_revision` | A new run ID and verified report for committed content. Pending edits stay private. |

`risk_report` builds one advisory report over the committed revision through the
same `HeightProbe` surface seam. Its `finding_codes` and `summary` always declare
all nine documented codes from `warband-map-making-notes.md` section 7:
`underwater`, `on_nav`, `steep`, `outside`, `missing_bounds`, `overlap`,
`possible_overlap`, `spawn_overlap`, and `blocked_entry`. Every finding carries
`revision`, `content_hash`, a stable `object_id`, `code`, `category`, `status`,
`advisory: true`, `reason`, and `evidence` (including the bound offline
`threshold` record where a numeric threshold applies). Confirmed static
intersections (`overlap`, identical committed origins) are returned separately
in `confirmed_intersections` from suspected intersections (`possible_overlap`,
origin proximity with unknown BRF bounds) in `suspected_intersections`; the
`findings` array contains all of them. `thresholds` records the 0.05 m water
tolerance and 25-degree slope limit (from `warband-map-making-notes.md` section
7), the -0.30 m water estimate (from section 5), and the 0.5 m
`possible_overlap_radius_m`, 2.0 m `spawn_overlap_radius_m` and 0.8 m
`entry_clearance_m` as offline proximity/clearance proxies defined in
`src/MapCore/RiskReport.cs` (the 0.8 m value reuses the section 7
`navigation.validate` infantry passage width estimate solely as an offline
entry-clearance proxy; section 7 does not document the 0.5 m or 2.0 m radii or
an entry clearance). All entries are `offline_estimate` with their provenance
and the G4 calibration caveat that they are not game facts. `sources` reports
ground, water, nav, model, and scene bounds availability; scene bounds are the
union of the available committed ground elevation grid bounds and AI mesh vertex
bounds (`bounds_source` names the contributing sources), while slope sampling
stays inside the ground elevation grid. Missing BRF bounds produce
`missing_bounds`, missing ground or AI mesh sections produce `missing_source`,
and no zero height or zero bounds is substituted. An optional `code` runs the
`TerrainCode.Decode` compatibility check: a disagreeing grid sets
`preview_only=true` and suppresses ground-derived `steep` and `underwater`
findings. Findings are advisory evidence only and cannot satisfy G2–G5 in place
of a live Warband load or human review.

`read`, `inspect`, `catalog`, `decode_terrain`, `probe`, and `risk_report` share one side-effect-free
dispatch seam in the C# map core. They require no session ownership and leave
canonical state, the journal, savepoints, previews, staged exports, and any MOD
untouched. Each response carries the committed revision and content hash. A
purely observational call needs no `expected_revision`; supplying one enforces
the same stale-revision check as mutations. An unknown `object_id` returns
`unknown_object`. `decode_terrain` accepts a 40–48 hex-digit Terrain code
(optional `0x` prefix, split into six 32-bit words from the right) and decodes
the documented bit fields and grid derivation without generating heights.
Malformed codes return `invalid_terrain_code`; unsupported region types or zero
dimensions return `unsupported_terrain_code`. Grid agreement compares decoded
sample counts against the SCO ground section dimensions; the SCO section does
not record a step, so `step_agreement` is `unverified` and a dimension mismatch
sets `preview_only` to true.

`probe` resolves a requested surface from committed SCO geometry only. Its
`surface` object carries `kind`, `available`, `preview_only`, `estimated`,
`status`, `source`, `missing_source`, `reason`, and `sampling`; `height` is
present only when a height is actually resolved and is never substituted as
zero. Ground samples the committed `ground_elevation` layer by bilinear
interpolation on origin-aligned 1 m cells (the SCO section does not record a
step); out-of-grid coordinates return `out_of_range` with `bounds`. When a
valid `code` is supplied, grid agreement reuses `TerrainCode.Decode`: with a
committed SCO ground grid of at least 2x2, a decoded grid disagreement sets
`preview_only=true`, `surface.available=false`, and omits any ground height.
Water returns the documented offline `-0.30 m` river-surface estimate with
`estimated=true`; it is not a confirmed game fact and `scenes.txt` water level
is outside committed SCO state. Nav interpolates committed AI mesh faces by
barycentric coordinates and returns `multiple_faces` with `face_candidates`
when layers overlap, or accepts an explicit `face`. Model probing returns
`missing_bounds` (`missing_source="brf_model_bounds"`) because BRF bounding
boxes and model faces are outside committed SCO state. A missing terrain or AI
mesh section returns `missing_source` rather than a zero height. An invalid or
unsupported `code` returns `invalid_terrain_code` or
`unsupported_terrain_code`.

Copy `session_id` and `revision` from `read`. Choose the `id` of an object with
`kind` equal to `Prop`. Set `position` to an absolute object with numeric
`x`, `y`, and `z` in native coordinates. Each value must fit a finite SCO
float32. MapCore retains doubles until serialization. Commit the returned
`preview_id` with the same `expected_revision`. A new read after a successful
commit or undo returns the advanced revision.

The process holds an exclusive handle on `.mcp-owner` for its lifetime.
A second server for the same directory fails at startup. A restart creates a
new session ID. The session checks ownership for each write, including
preview and commit. On Linux it uses `/proc/self/fd` to detect a displaced
lock even if another process has replaced the file at the same path.
MapCore rechecks the durable revision and base hash
when it publishes the transaction. Reads and previews leave the journal
untouched. Unsaved previews expire on exit. After interruption, reopen the
project and read the committed revision before retrying.

Invalid requests receive JSON-RPC errors. Domain failures return
`isError: true` and a machine-readable `code`. Examples include `not_owner`,
`unknown_preview`, `unknown_object`, `stale_preview`, `stale_revision`, `invalid_position`, `invalid_terrain_code`,
`unsupported_terrain_code`, `export_blocked`, `staged_parse_failed`, `invalid_data`, and
`io_error`. A stale revision includes
the requested and actual revisions. Failures carry no gate result.

## Publication and evidence

The [exporter](../../src/Export/StagingExporter.cs) reopens the project,
validates the requested revision, and uses MapCore's guarded serializer.
`unknown_bytes_at_risk` blocks export. `ai_mesh_stale` warns that a move
may affect navigation.

Each attempt uses a new private `.pending-<run_id>` directory under the
project. The exporter creates the SCO exclusively, flushes it, closes it,
and reads it back from disk. It reparses the structure and compares the
version, object identities in source order, float32 positions, terrain,
and mesh counts with the intended scene. It checks all bytes against the
serializer's SHA-256 and requires a byte-identical parse and write.

The exporter records the project metadata hash, source hash, revision,
content hash, staged file hash, validation, and gates in `validation.json`.
It rechecks the project, manifest, and staged file hash before publishing the directory as
`staging-<run_id>` by a same-directory rename. Existing runs stay intact.
An interrupted process can leave a hidden pending directory. Only published
runs can be verified by ID. The host requires a private local filesystem
with file locking and atomic directory rename.

Use `validate` with the returned `run_id` and `expected_revision` to reparse
the file again. The server reconstructs the report and compares it with the
saved manifest. Changed bytes, links, extra files, a different project, or
a different revision fail verification. The revision check applies even when
undo restores an identical hash.

Only a checked export of the [pinned Native source](../evidence/sco-golden-sample.json)
can receive G1 PASS. Its artifact is `scn_multi_scene_1.sco`. Other sources
produce `scene.sco` and leave all gates NOT VERIFIED. G2 through G5 remain
NOT VERIFIED for every run. This test does not launch Warband or assess playability.

## Replay the Native checks

```bash
bash tests/Mcp/run.sh
bash tests/Mcp/run.sh --evidence
```

The first command compares measured results with
[mcp-export.json](../evidence/mcp-export.json). The second prints the sanitized
measurements. Both use the same isolated build and Python stdio client.
The replay forces a partial journal write with a Linux file size limit,
reopens the project, commits twice, and undoes both edits. It checks the
edited bytes independently and tests damaged files, manifest changes,
cross-project replay, and unknown AI mesh data. The checked-in summary
omits random IDs, project-specific fingerprints, local paths, and scene records.
