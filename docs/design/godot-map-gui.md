# Godot map GUI prototype

- Date: 2026-12-29
- Status: working derived-projection prototype with real terrain and BRF model/texture projection, not the production adapter
- Implementation: [tools/godot-map](../../tools/godot-map/)
- Evidence: [godot-map-gui.json](../evidence/godot-map-gui.json),
  [missing-terrain capture](../evidence/godot-map-gui-missing-terrain.png),
  [missing-resource capture](../evidence/godot-map-gui-missing-resource.png)

![Godot map GUI prototype screenshot](../evidence/godot-map-gui.png)

## Purpose

Give a human a visible Godot interface over the real Warband scene while
keeping the existing headless C# core as the only owner of canonical state.
The prototype proves that the agent-facing headless workflow can be projected
into a real Godot window without reimplementing SCO parsing or editing in
GDScript. The 3D view includes the real SCO terrain heightfield with its
elevation shape and surface material colors, resolves read-only module BRF
meshes and DDS diffuse textures for Prop/Plant objects, renders explicit
diagnostic placeholders for unresolved resources or Entry points, and commits
edits through MapCore.

## Data and action flow

```text
read-only Native SCO
  -> existing Mcp.dll --headless project --import
  -> MapCore decodes the SCO terrain section
  -> bounded read_objects pages (200 records each)
  -> bounded terrain pages (up to 2048 cells each) with revision/hash identity
  -> bounded resources pages (up to 200 object IDs) resolving module BRF groups
  -> bounded mesh reads (one group at a time; capped positions/vertices/triangles)
  -> read-only DDS diffuse textures decoded to derived PNG cache outside the project
  -> JSON snapshot read by the Godot GUI
  -> 3D terrain mesh + real BRF meshes/textures + diagnostic placeholders + HUD

Godot action -> backend.py -> fresh stdio MCP session -> MapCore
  Commit Move: preview then commit in one session
  Undo: undo then refreshed snapshot
  Export: export, validate run_id on disk, then refreshed snapshot
```

Godot never parses, edits or writes SCO or BRF bytes. The backend fetches
terrain only through the public MCP `terrain` tool and resources/models through
the bounded `resources` and `mesh` tools, verifying every page's revision and
content hash against the summary before writing the derived snapshot. DDS
diffuse textures are read from the module's read-only texture directories and
converted with Pillow to derived PNG files in an OS temporary cache keyed by
the private project; the canonical project and game files are never modified. Resource resolution and
model snapshots are cached in that derived cache keyed by the project's source
copy and the module resource signature, then reused across snapshot/commit/undo
commands while the source and module files stay unchanged.
Each launch creates a new random project under `.temp/godot-map/projects/`; the
source file stays read-only and exports remain in that project's
`staging-<run_id>/` directory.

## Projection

The 3D view maps native X and Y to the ground axes and native Z / terrain
elevation to height, using 0.1 world units per native unit. Resolved Prop and
Plant objects render real BRF mesh groups with their diffuse textures;
unresolved resources render magenta placeholders and Entry points remain cyan
beacons with `entry_point_no_mesh` diagnostics. The camera supports right-drag
orbit, wheel zoom, click selection, `F` focus and `Home` overview. The right
panel shows stable ID, kind, native coordinates, resource status/diagnostics,
terrain state, revision, content hash prefix and validation state.

### Terrain mesh

The terrain mesh is built from the bounded MCP `terrain` pages: the fixed
Native sample has a 101x101 grid with 10201 vertices and 20000 triangles. The
mesh uses the stored `ground_elevation` values for height, the emitted layer
metadata and per-cell material weights for surface colors, and raw
`ground_leveling` values as an RGB tint. Enabled material layers in the sample
are `gray_stone`, `turf`, `steppe`, `forest`, `village` and `path`; only
materials with nonzero weights appear painted in the cells (`gray_stone`,
`turf`, `forest`, `village`, `path`). Layer colors are a documented
presentation palette keyed by the real layer names; cells with no material
weight use a neutral base color. No elevation or material data is fabricated.

### Terrain coordinate mapping and evidence boundary

The SCO terrain section stores grid dimensions and cell values but no native
cell spacing. For the fixed Native sample this prototype derives the mapping
`native X = col * 3.0`, `native Y = row * 3.0`, origin `(0, 0)` from observed
data:

- The local `scn_multi_scene_1` terrain code in `scenes.txt` decodes to
  `size_x = 234`, `size_y = 233`, step `3` (79 x 78 samples); the SCO
  `ground_elevation` nonzero bounding box is exactly rows `0..77`, columns
  `0..78`.
- Across the 20 Native multiplayer SCO files, the terrain grid dimensions
  match the terrain-code sample counts, while the step varies by scene; the
  step is not stored in the SCO.
- Fitting elevation against AI mesh vertices and recorded object positions
  peaks at spacing 3.0 with origin 0 (correlation about 0.92). Those positions
  sit roughly 1-2 units above the stored elevation on average, so the true
  in-game ground height may include a terrain-code base contribution that is
  not in the SCO. The prototype renders the stored SCO elevation as-is.

This is a documented prototype derivation, not an engine-verified production
coordinate or rotation mapping. Object markers still align to their recorded
native positions with the existing 0.1 scale; production coordinate/rotation
mapping remains future work.

### Object search, filtering and focus synchronization

The side panel includes a bounded-snapshot search/filter panel for object name,
stable ID prefix/substring or kind, with independent kind, Entry/Passage
status (`Entry`, `Passage`, `entry_no`, `menu_entry_no`) and native-coordinate
region filters. Results are shown as stable-ID rows with a paging label and
20 rows per page; empty results and invalid regions show an honest zero state.
Selecting a row selects and focuses the 3D object; selecting an object in the
3D view highlights the matching row (and moves to its page when necessary).
The panel works over the bounded snapshot loaded through MCP; it never mutates
the project. MCP `read_objects` exposes the matching server-side filters for
bounded callers and denies stale revisions, invalid filter values and
revision-blind page mixing. Acceptance and the real-backend `ui_smoke.gd`
callback harness cover name matches, combined filters, empty results, paging
boundaries, list-to-3D focus and 3D-to-list highlight synchronization without
changing revision or content hash.

### BRF model and texture projection

The backend derives the source module root from the source SCO's `SceneObj`
parent and passes `--module-root` to the MCP server. MapCore scans the module's
read-only `CommonRes/*.brf` and `Resource/*.brf` files, `scene_props.txt`,
`Textures/` and `TexturesHD/`. The fixed Native sample resolves 220 BRF files
(one unrelated physics chunk is skipped), 2939 mesh groups and 633 materials.
Scene props are mapped through `scene_props.txt`; plants resolve by mesh family
name with deterministic first-variant selection; Entry points intentionally
have no BRF mesh. Mesh entries sharing a base name before the first `.` are
treated as submeshes of one model group.

For `scn_multi_scene_1`, 502 of 624 objects resolve to real BRF geometry: all
212 Props and 290 Plants, covering 69 model groups, 134 submeshes and 32139
triangles. Their 34 unique diffuse DDS textures are real game files, verified by
source SHA-256 and rendered by Godot with zero texture load failures. The
remaining 122 objects render diagnostic placeholders: 33 `small_rock` Plants
(`mesh_not_found`) and 89 Entry points (`entry_point_no_mesh`). A placeholder is
never represented as real model geometry.

Geometry is read from a single bounded MCP `mesh` group at a time. Position
arrays are expanded through per-vertex position indices; normals, UVs, raw
vertex colors and triangle indices are preserved. The prototype applies the
BRF diffuse texture as albedo with alpha scissor rendering; normal maps,
shader techniques, vertex animation frames, skeletal animation and material
blending modes are not yet projected.

Object transforms use a documented prototype convention: row-major SCO rotation
acts on scaled native local vectors (column-vector semantics), native X/Y map
to Godot X/Z, native Z maps to Godot Y, and 0.1 world units represent one native
unit. The acceptance records explicit rotation and non-unit scale samples and
verifies the Godot instance basis and position against the recorded native data
within tolerance. This convention is not engine-verified and remains
prototype evidence.

### Missing or unresolved BRF resources

Unresolved Prop/Plant objects use a distinct magenta placeholder material with
their machine-readable diagnostic in the selection panel and snapshot. The
fixed Native sample's `small_rock` Plant family has no matching BRF mesh group
and is used as the real missing-asset fixture; a focused capture
(`godot-map-gui-missing-resource.png`) selects it by `mesh_not_found` and
verifies placeholder pixels plus the diagnostic. A scene imported without
usable module resources instead reports `module_unavailable` for every BRF
lookup and renders only placeholders.

### Missing or incompatible terrain

When the bounded read returns `available: false`, Godot builds no terrain mesh
and shows an explicit diagnostic in the scene panel, viewport legend, status
line and capture metadata: `terrain_status` (`missing` or `incompatible`),
`terrain_diagnostic`, zero vertices/triangles, and `terrain_mesh_present:
false`. The prototype does not show a fallback flat plane or grid in either
case. The acceptance replay uses the real Native interior
`scn_castle_10_prison.sco` (a valid SCO with no terrain section) as the
missing-terrain fixture.

## Run and verify

```bash
bash tools/godot-map/run.sh
bash tools/godot-map/run.sh --source /path/to/scn_multi_scene_1.sco
bash tools/godot-map/run.sh --accept --source /path/to/scn_multi_scene_1.sco
bash tools/godot-map/manual-test-wizard.sh
```

Defaults use the cached fixed .NET SDK 8.0.428, Godot 4.5.1 Mono and the local
Native `scn_multi_scene_1.sco`; `--sdk` and `--godot` override local tool
locations. Missing dependencies or display exit with status 2. Normal launch
opens a visible Godot window; `--accept` uses Xvfb with software OpenGL to
render and inspect real frames, then writes the evidence images and JSON. Add
`--no-write` (as `tools/check.sh --godot` does) to run the same checks while
keeping captures under `.temp/godot-map/accept-evidence` and leaving tracked
`docs/evidence` untouched; `accept.py --replay docs/evidence/godot-map-gui.json`
then validates the recorded evidence and its capture hashes without launching
Godot. The missing-terrain fixture defaults to the sibling Native interior
`scn_castle_10_prison.sco`; set `GMBT_MISSING_SCENE` to override it.

## Verified scope

The acceptance replay imports a fresh private project, loads all 624 objects
through four bounded pages, and records Prop 212, Plant 323 and Entry 89. It
also reads the terrain through bounded revision-keyed MCP pages: five pages of
2048/2048/2048/2048/2009 cells cover 101x101 = 10201 cells, with 13 layers,
elevation range -1.03693..18.92207 and 5088 nonzero cells, 869 material cells
and 11 leveling cells. Every terrain page is checked against the revision and
content hash, and stale-revision, invalid-limit/offset and past-end paging
cases are rejected in the MCP replay. The replay rejects a zero-offset move,
commits a real Prop preview move as revision 1 with `ai_mesh_stale=true`,
validates a staged SCO export for G1 on the fixed Native sample, and undoes to
revision 2 with the original position and content hash restored. The source
SCO hash stays unchanged.

A real Godot frame verifies the 10201-vertex/20000-triangle terrain mesh,
enabled/painted material layers, elevation range and terrain-colored surface
pixels; the capture is non-blank and records its image hash in the evidence
JSON. The same frame verifies 502 real BRF model nodes (69 groups, 134
submeshes, 32139 triangles), 134 textured surfaces from 34 real DDS textures,
zero texture load failures, 122 diagnostic placeholders, and rotation/non-unit
scale transform samples matching the recorded native transforms. A focused
missing-resource capture selects `small_rock`, records `mesh_not_found` and
renders magenta placeholder pixels only. A second real capture on the
missing-terrain Native interior fixture records status `missing`, an explicit
diagnostic, zero terrain geometry and no terrain-colored surface. A real
`main.tscn` callback smoke run also exercises viewport picking, Commit Move,
Export, Undo, Focus, Overview, zero-change and empty-undo errors, and quick
Y +5/-5 moves against the real backend with the terrain + BRF projection
present. The GUI capture is 1360x840 and records its image hash in the evidence
JSON. Module resource tree digests, source SCO hashes and every referenced
read-only BRF/DDS file hash are unchanged after acceptance.

For a guided manual check, `manual-test-wizard.sh` launches its own fresh
Godot window and has eight stages: real overview counts, Prop selection and
camera controls, commit Y +5, undo, validated export, rejected Plant move, and
final recording. Each stage combines a human visual confirmation with an
independent fresh-MCP snapshot check of revision, content hash, positions and
staged files. It writes `.temp/godot-map/manual-acceptance-<timestamp>.json`
and never records unrecognized changes as a pass.

### Bilingual Chinese/English UI (#52)

The GUI uses a `_t(zh, en)` helper for all user-visible strings. A language
toggle button in the banner switches between Chinese (default) and English.
Section headers, buttons, labels, status messages and error guidance are all
bilingual. Domain terms (Prop, Entry, Passage, MCP, SCO, BRF) remain in English
within Chinese text for clarity. The capture metadata records `ui_language:
"Chinese"`.

### AI sidebar with reviewable operation plans (#53)

The AI sidebar accepts natural-language descriptions and parses them into a
bounded operation plan (move/batch_move with dx/dy/dz params). The plan stores
`basis_revision` so stale-revision rejection is possible: if the current
revision no longer matches the plan's basis, approval is rejected with a clear
message. An Edit Plan button loads the current offsets into the input field
for regeneration. Diff ghosts render the full after-position (all three axes)
from the plan's predicted positions. Approved and rejected operations are
recorded in `_ai_history` with an ItemList display.

### Entry/Passage/AI mesh overlays (#58)

Entry objects render as cyan beacons in `entry_points_root`. Passage objects
render as yellow markers in an independent `passages_root` (previously invisible).
AI mesh geometry renders as a blue wireframe in `ai_mesh_root` from the
snapshot's `ai_mesh` summary (up to 200 sampled faces as line segments, with
a summary-label fallback when geometry arrays are absent). The overlay info
panel shows explicit `[canonical]` / `[advisory]` labels distinguishing MapCore
state from derived estimates. Layer toggles for entries, passages and AI mesh
each toggle their own root independently.

## Boundaries

- The GUI and its callbacks exercise MCP/MapCore only; they do not establish
  G3-G5. G2 PASS was recorded separately by the staged no-steam Battle run.
- The terrain mesh is a derived projection of SCO `ground_elevation`,
  enabled material byte weights and raw leveling tint through bounded MCP
  reads. Layer palette colors, the neutral unpainted base and the fixed cell
  step are presentation/prototype choices, not production game geometry or
  engine-verified coordinate mapping.
- BRF projection resolves real mesh geometry and diffuse DDS textures from
  read-only module resources; normal maps, shader techniques, animation frames,
  skeletal animation, alpha blending and engine-verified coordinate/rotation
  conventions remain unverified. Entry points and `small_rock` are explicit
  diagnostic placeholders rather than fabricated models.
- Only Prop objects are movable by MapCore v1. Selecting a Plant or Entry
  shows details and returns a visible error if a move is attempted.
- A pending preview is not kept across GUI commands; `Commit Move` performs a
  real preview then commit in one MCP session.
- Next work: production asset fidelity (normal maps/shaders/animation),
  engine-verified coordinate/rotation mapping, the replaceable Godot MCP
  adapter for editor projection, remaining P0–P2 usability slices, and the
  separate live playtest gates.

> AI生成