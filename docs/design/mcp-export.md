# Headless MCP and staging export

The MCP server exposes thirty-two scene, resource, and advisory tools over one JSON-RPC 2.0 stdio connection.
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

Read-only tools return bounded results and never modify the scene or journal.
`read` summarizes the committed scene; it does not return an object list.
`read_objects` returns at most 200 object records, `read_delta` returns
current-state upserts keyed by scene revision and stable object IDs, and
`terrain` returns bounded pages of decoded SCO terrain cells with revision and
content-hash identity. A client synchronizes with one summary, bounded object
and terrain pages, and later deltas instead of repeatedly pulling a whole
scene or raw SCO bytes into the agent context.

| Tool | Required arguments | Result |
| --- | --- | --- |
| `read` | None | Session ID, revision, content hash, SCO version, terrain, AI mesh, validation, `object_count`, and `kind_counts`. No `objects` field is returned. |
| `read_objects` | None | A bounded page of objects with stable IDs, kinds, and native positions, plus revision, content hash, filtered total, paging state, and `next_offset`. Optional filters: `kind`, `region`, `object_ids`, `name`, `id_prefix`, `entry_no`, `menu_entry_no`. |
| `read_delta` | `since_revision` | Current revision metadata and a bounded page of current-state object upserts folded from `(since_revision, revision]`, plus an empty `deleted_object_ids` list. |
| `terrain` | None | Revision/content-hash identity, availability `status`/`diagnostic`, grid dimensions, layer metadata, elevation summary, and a bounded page of terrain cells (`elevation`, `leveling`, material layer weights), with paging state. Missing or incompatible terrain returns an explicit status, not fabricated data. |
| `resources` | `object_ids` | Revision/content-hash identity, read-only module status, and bounded resolution metadata for 1–200 object IDs: name, rotation, scale, resolved mesh group or machine-readable diagnostic. |
| `mesh` | `group` | One resolved BRF mesh group with bounded submesh geometry arrays and diffuse texture metadata, tied to revision/content-hash identity. |
| `inspect` | None | Committed objects with stable IDs, kinds, native IDs, resource names, entry numbers, and native positions. An optional `object_id` returns the full rotation and scale of that one object; an optional `expected_revision` rejects a stale read. |
| `catalog` | None | Advisory resource catalog of referenced kind counts, resource names, and native IDs, plus an explicit `missing_source` status for module references outside committed SCO state. An optional `expected_revision` rejects a stale read. |
| `decode_terrain` | `code` | Advisory Terrain-code decoding into six packed words and named fields, grid step, sampling range, physical range, and compatibility with the committed SCO ground grid. An optional `expected_revision` rejects a stale read. |
| `lookup_terrain_code` | `scene` | Read a scene's terrain code from the module `scenes.txt` row by scene name (or short name). Returns the normalized lookup, source, and advisory marker; missing module data or scene returns `scenes_txt_unavailable` / `scene_not_found`. An optional `expected_revision` rejects a stale read. |
| `height_baseline` | None | Advisory deterministic numeric height baseline. Requires `code` or `scene` plus explicit `confirmed_code` matching the normalized terrain code; missing or mismatched confirmation returns `confirmation_required` / `confirmation_mismatch` with no baseline. Returns `advisory: true`, `estimated: true`, `deterministic: true`, `canonical: false`, `isolated_from_canonical_state: true`, bounded `cells` pages (`limit` 1–256, default 64), summary with fingerprint, grid, and compatibility. Never mutates canonical state. |
| `probe` | `x`, `y`, `surface` (`ground`, `water`, `nav`, `model`) | Side-effect-free height probe of one surface at an XY coordinate. Optional `code`, `face`, and `expected_revision`. Returns the revision, content hash, normalized `request`, `surface` availability flags, `preview_only`, `terrain_code_compatibility`, and `advisory`. |
| `route_check` | None | Offline advisory connectivity findings keyed to the committed revision and stable object IDs. Optional `code` for terrain-code compatibility and `expected_revision` to reject a stale read. Emits `blocked_entry`, `outside_bounds`, and `unreachable_spawn` findings from committed AI mesh topology and terrain bounds, with explicit `advisory`/`estimated` flags; it never mutates canonical state. |
| `risk_report` | None | One offline advisory risk report covering all nine documented finding codes, plus a nested `route_check` advisory result. Optional `code` for terrain-code grid compatibility and `expected_revision` to reject a stale read. Returns the revision, content hash, `advisory`, `finding_codes`, `thresholds`, `sources`, `preview_only`, `terrain_code_compatibility`, `summary`, `findings`, `confirmed_intersections`, `suspected_intersections`, and `route_check`. |
| `preview` | `session_id`, `expected_revision`, `object_id`, `position` | A new `preview_id`, base revision, candidate content hash, prop position, and validation. A successful preview replaces the previous preview. |
| `commit` | `session_id`, `expected_revision`, `preview_id` | The new committed revision, content hash, and validation. |
| `undo` | `session_id`, `expected_revision` | The previous content and hash at a new revision. Undo consumes the latest remaining commit and expires any preview. |
| `validate` | `expected_revision` | Current content hash and validation. An optional `run_id` requests a fresh disk check of that run against the current revision. |
| `export` | `session_id`, `expected_revision` | A new run ID and verified report for committed content. Pending edits stay private. |

### Bounded object pages

`read_objects` accepts optional `limit`, `offset`, `expected_revision`, `kind`,
`region`, `object_ids`, `name`, `id_prefix`, `entry_no`, and `menu_entry_no`.
The default limit is 100; valid limits are 1–200.
Offset defaults to zero and must be nonnegative. Results follow MapCore source
record order. `total` counts all records after filtering, not just the returned
page. `has_more` reports whether another page exists, and `next_offset` is the
following offset or `null` on the last or an empty page. An offset past the end
returns an empty page rather than an error.

An offset greater than zero requires the first page's `expected_revision`; a
mismatch returns `stale_revision` so pages from different revisions cannot be
combined. Supplying `expected_revision` on the first page applies the same
check. `kind` is one of `Prop`, `Entry`, `Item`, `Unused`, `Plant`, or
`Passage`. `object_ids` contains 1–200 unique, nonempty UUIDs. It only filters
and never reorders the source records. Unknown IDs simply do not match.

`region` is an inclusive native-coordinate AABB with `min` and `max` points.
Every `x`, `y`, and `z` must be finite and each minimum must not exceed its
maximum. Only the object's `Position` origin is tested. `kind`, `region`, and
`object_ids` combine with AND. Unknown fields, duplicate fields, invalid IDs,
and malformed nested points are invalid parameters.


### Bounded BRF resource and mesh reads

`resources` is a side-effect-free read over the read-only module resources
associated with the source scene. The MCP process receives the source module
directory (`--module-root`; the Godot backend derives it from the source SCO's
`SceneObj` parent), scans `CommonRes/*.brf` and any module `Resource/*.brf`,
and reads `scene_props.txt` without writing them. `object_ids` contains 1–200
unique, nonempty UUIDs; optional `expected_revision` applies the usual stale
revision check. Each returned item includes `id`, `kind`, `name`, `rotation`
(9 row-major floats), `scale` (3 floats), and `status`. Resolved items report
`mesh_group` and `submesh_count`. Unresolved items report a machine-readable
`diagnostic_code` and message: `module_unavailable`, `source_name_missing`,
`scene_prop_not_found`, `mesh_not_found`, `entry_point_no_mesh`,
`unsupported_kind`, `mesh_exceeds_bounds`, `material_not_found`,
`texture_not_found`, or `texture_invalid`. Entry points are invisible spawn
markers and intentionally have no BRF mesh.

`mesh` accepts one required `group` name (1–128 characters from
`A-Z, a-z, 0-9, _, ., -`) and optional `expected_revision`. It reads one
resolved mesh group from the module catalog, returning its submeshes with
mesh/material names, relative BRF path and SHA-256, diffuse texture metadata
(name, absolute read-only path, relative path), and geometry arrays
(`positions` unique triples, `vertex_position_indices`, normals, UVs, raw
vertex colors and triangle indices). Geometry is bounded to 65,536 positions
or vertices and 131,072 triangles per group; oversized or malformed meshes
fail with `mesh_exceeds_bounds`, `mesh_invalid`, `unknown_mesh_group`, or
`module_unavailable`. Godot never parses BRF files; it consumes only these
bounded results and derived PNG textures written outside the canonical project.

### Bounded terrain pages

`terrain` is a side-effect-free read of the SCO terrain section decoded by
MapCore. It accepts optional `expected_revision`, `limit`, and `offset`. The
default limit is 512 and valid limits are 1–2048. Offset defaults to zero,
must be nonnegative, and an offset greater than zero requires the first page's
`expected_revision`; a mismatch returns `stale_revision`, so pages from
different revisions cannot be combined. An offset past the end returns an empty
page rather than an error.

The result contains `revision`, `content_hash`, `available`, `status`,
`diagnostic`, `width`, `height`, `layers`, `elevation`, `total`, `offset`,
`limit`, `cells`, `has_more`, and `next_offset`. `layers` lists every terrain
layer in source order as `index`, `name`, `enabled`, and `kind`
(`material`, `elevation`, or `leveling`). `elevation` is
`{min, max, non_zero_count}` over the whole grid or `null` when unavailable.
`cells` is a row-major slice of the declared grid (`index = row * width + col`);
each cell contains `elevation`, raw `leveling` (`uint32`, zero when absent or
unpainted), and `materials` entries `{index, weight}` for enabled material
layers with a nonzero byte weight in source layer order. Zero-run cells are
represented as `elevation: 0`, `leveling: 0`, and no material entries rather
than a raw RLE dump. A page never returns more than the requested bounded cell
count.

Compatibility is explicit. A valid SCO without a terrain section returns
`available: false`, `status: "missing"`, a diagnostic string, null dimensions
and elevation, empty layers/cells, and `total: 0`. A terrain section that
exceeds the supported bounds (2–512 cells per axis, at most 262144 cells and 64
layers), has an unsupported enabled flag, lacks exactly one enabled
`ground_elevation` layer at index `-7793`, has a conflicting
`ground_leveling` layer, or contains non-finite elevation values returns
`available: false`, `status: "incompatible"`, a diagnostic, the parsed
dimensions/layer metadata for diagnosis, and no cells. Missing or incompatible
terrain never produces a fabricated grid.

The contract transports grid cell indices and values only. The SCO terrain
section does not store its native cell spacing; the Godot prototype documents
its derived mapping separately in
[the GUI design record](godot-map-gui.md#projection).

### Revision-keyed deltas

`read_delta` requires nonnegative `since_revision` and accepts optional
`limit`, `offset`, and `expected_revision`. Limit and offset use the same
bounds as object pages; a supplied expected revision must match the current
revision. Clients should carry that revision through continuation pages. The
result contains `since_revision`, current `revision`, `content_hash`,
`validation`, `total`, `offset`, `limit`, `objects`, `deleted_object_ids`,
`has_more`, and `next_offset`. A future `since_revision` returns
`stale_revision`; equality returns an empty delta. Equal content hashes at
different revisions do not suppress a delta.

The server folds all journal entries in `(since_revision, current]` into one
current-state upsert per touched stable ID, not an event stream. A normal
commit contributes its `Moves` IDs. An undo contributes the `Moves` IDs from
the original commit identified by `UndoOf`. Values and ordering come from the
current `SceneSnapshot`, so repeated moves collapse and an undo returns the
restored current value. Uncommitted previews never appear. MapCore currently
supports moves only, so `deleted_object_ids` is always empty; an unknown ID is
not a deletion tombstone. Delta v1 intentionally has no region or kind filter,
which could otherwise lose synchronization when an object leaves a region.

Each read verifies that the scene revision matches the journal entry count
and, for a noninitial scene, that the last journal `AfterHash` matches the
scene content hash. It makes up to three attempts to obtain a matching pair
and then returns `inconsistent_read`, avoiding a response assembled from
different revisions without changing MapCore.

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

`inspect`, `catalog`, `decode_terrain`, `lookup_terrain_code`, `height_baseline`,
`probe`, `route_check`, and `risk_report` share one side-effect-free dispatch seam
in the C# map core alongside the bounded reads.
They require no session ownership and leave canonical state, the journal,
savepoints, previews, staged exports, and any MOD untouched. Each response
carries the committed revision and content hash. A purely observational call
needs no `expected_revision`; supplying one enforces the same stale-revision
check as mutations. An unknown `object_id` returns `unknown_object`.
`decode_terrain` accepts a 40–48 hex-digit Terrain code (optional `0x` prefix,
split into six 32-bit words from the right) and decodes the documented bit
fields and grid derivation without generating heights; `height_baseline` is the
separate, explicitly confirmed deterministic advisory generator. Malformed codes return
`invalid_terrain_code`; unsupported region types or zero dimensions return
`unsupported_terrain_code`. Grid agreement compares decoded sample counts
against the SCO ground section dimensions; the SCO section does not record a
step, so `step_agreement` is `unverified` and a dimension mismatch sets
`preview_only` to true.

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

Copy `session_id` and `revision` from `read`. Choose an object `id` from
`read_objects` with `kind` equal to `Prop`. Set `position` to an absolute
object with numeric `x`, `y`, and `z` in native coordinates. Each value must
fit a finite SCO float32. MapCore retains doubles until serialization. Commit
the returned `preview_id` with the same `expected_revision`. A new read after
a successful commit or undo returns the advanced revision; `read_delta`
returns the intervening committed changes.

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
`unsupported_terrain_code`, `export_blocked`, `staged_parse_failed`, `inconsistent_read`, `invalid_data`, and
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
NOT VERIFIED in every MCP export report. This test does not launch Warband or
assess playability. A separate live run of an edited Native export established
G2; see [the staged Battle load record](staged-battle-load.md#live-g2-result).
A separate staged-export live run with observer-reviewed both-team spawns
established [G3](../evidence/g3-battle-and-both-teams.json). G4 and G5 remain
unverified.

## Replay the Native checks

```bash
bash tests/Mcp/run.sh
bash tests/Mcp/run.sh --evidence
bash tests/Mcp/run.sh --read-replay
```

The first command compares measured results with
[mcp-export.json](../evidence/mcp-export.json). The second prints the sanitized
measurements. Both use the same isolated build and Python stdio client.
The replay forces a partial journal write with a Linux file size limit,
reopens the project, commits twice, and undoes both edits. It checks bounded
summaries, maximum and stable pages, revision guards, combined filters, invalid
and duplicate inputs, folded commit and undo deltas, preview exclusion, bounded
terrain pages with real elevation and surface layers, missing and incompatible
terrain diagnostics, and read-only filesystem behavior. It checks the edited
bytes independently and tests damaged files, manifest changes, cross-project
replay, and unknown AI mesh data. The `--read-replay` command replays the
read-only tool set over all twenty Native scenes and records tamper-negative
evidence. The checked-in summary omits random IDs, project-specific
fingerprints, local paths, and scene records.

> AI生成