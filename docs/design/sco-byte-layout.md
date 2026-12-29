# Warband `.sco` byte layout and golden-sample round trip

- Date: 2026-12-28
- Issues: #5, #10
- Status: golden-sample and all 20 Native multiplayer scene files verified for
  parse/write; in-game export and Godot coordinate conversion remain
  unverified.

## Golden sample

| Field | Value |
| --- | --- |
| Source (read-only) | `MountBlade Warband/Modules/Native/SceneObj/scn_multi_scene_1.sco` |
| Size | 182716 bytes |
| SHA-256 | `75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f` |
| Format | `.sco` magic `0xFFFFFD33`, version `4` |

The raw `.sco` bytes and the serialized round-trip copy are **not** committed.
Raw run evidence stays under `~/.cache/godotmbtoolset/spike-451/sco.*`. The
repository records only the hash, structure summary, parser/serializer code,
checker, and reproducible commands.

## Reproduce

Toolchain: pinned .NET SDK `8.0.428` from the existing cache
(`~/.cache/godotmbtoolset/spike-451/sdk`), built and run inside Bubblewrap with
read-only mounts for the SDK and input scene. No network or system `dotnet` is
used.

```bash
bash tools/sco/sco_roundtrip.sh \
  "$HOME/.local/share/Steam/steamapps/common/MountBlade Warband/Modules/Native/SceneObj/scn_multi_scene_1.sco" \
  75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f

python3 -B tools/sco/sco_check.py <run-directory> \
  75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f
```

The run directory contains `build.log`, `run.log`, `sco-evidence.json`, and
`roundtrip.sco`. The committed summary is
[`docs/evidence/sco-golden-sample.json`](../evidence/sco-golden-sample.json).

## Observed byte layout

All integers and floats are little-endian. Strings are an `rgltag`:
`uint32 byteLength` followed by that many raw bytes; length `0` is an empty
string.

### 1. Header (12 bytes)

| Offset | Type | Meaning |
| --- | --- | --- |
| `0x00` | `uint32` | magic `0xFFFFFD33` |
| `0x04` | `uint32` | version (`4` in the golden sample; parser accepts 2-4) |
| `0x08` | `uint32` | mission object count (`624` in the golden sample) |

### 2. Mission objects (`missionObjectCount` variable records)

| Type | Meaning |
| --- | --- |
| `uint32` | object type: `0` prop, `1` entry, `2` item, `3` unused, `4` plant, `5` passage |
| `uint32` | object id (scene prop index in Native `scene_props.txt` ordering) |
| `uint32` | `garbage` unknown field (preserved verbatim) |
| `float32[9]` | rotation matrix, stored as three row triples (row-major 3x3) |
| `float32[3]` | position `(x, y, z)` |
| `rgltag` | raw name bytes |
| `uint32` | `entryNo` |
| `uint32` | `menuEntryNo` |
| `float32[3]` | scale `(sx, sy, sz)` — present only for version >= 3 |

Entry points are not a separate section. They are mission objects with type
`1` (`entry`), usually with `id = 0` and an empty name.

Golden sample:

- 624 mission objects: 212 `prop`, 89 `entry`, 323 `plant`.
- 72 unique non-empty names; the 89 empty names are the entry points.
- 89 entry points: `entryNo` range `0..87`, 88 unique values, `0` duplicated,
  no gaps.
- 222 of 624 objects have non-unit scale (26 props, 196 plants).
- Position bounds: x `9.6899..205.1530`, y `12.2376..215.6702`,
  z `-9.4305..21.0849`.
- All 624 rotation matrices are orthonormal (max row-dot error `1.24e-5`) with
  positive determinant near `+1` (max error `1.57e-5`).
- `garbage` is constant `51639000` across all 624 objects in this sample; the
  parser/serializer preserves each value independently.

### 3. AI mesh section (optional; present in version 4 scenes)

Starts immediately after mission objects when the file is not at EOF. The
first `uint32` is the section size in bytes **after** the size field itself.

| Type | Meaning |
| --- | --- |
| `uint32` | `sectionSize` |
| `uint32` | `vertexCount`, then `vertexCount` x `float32[3]` vertices |
| `uint32` | `edgeCount`, then `edgeCount` x 5 `int32` fields |
| `uint32` | `faceCount`, then per face: `uint32 cornerCount`, `uint32[cornerCount] vertexIndices`, `uint32[cornerCount] edgeIndices`, `uint32 hasMore`, and `uint32 aiMeshId` only if `hasMore != 0` |

Observed edge fields are `[unknown0, vertexA, vertexB, unknown3, unknown4]`.
In the golden sample fields `0`, `3`, and `4` are all `-1`; all five values are
preserved verbatim. Every face in the golden sample has `hasMore = 1` and
`aiMeshId = 0`.

Golden sample:

- Declared/computed section size `97544` bytes (total `97548` with size field).
- 1110 vertices, 2126 edges, 987 faces: 217 triangles and 770 quads.
- Referenced vertex indices range `0..1109`.

### 4. Terrain / ground section (optional; absent for interior scenes)

Starts with magic `0xFF4AD1A6` and a `uint32 sectionSize` covering bytes after
the size field.

| Type | Meaning |
| --- | --- |
| `uint32` | magic `0xFF4AD1A6` |
| `uint32` | `sectionSize` |
| `uint32` | `numLayers` |
| `uint32` | `width` |
| `uint32` | `height` |
| per layer | `int32 index`, `rgltag name`, `uint32 enabled`, optional RLE blocks |

Layer indices `0..10` are ground materials, `-7793` is `ground_elevation`, and
`-12565` is `ground_leveling` (vertex color tinting). Element width is chosen
by the layer name: `float32` for `ground_elevation`, `uint32` for
`ground_leveling`, and one `byte` for material layers.

When `enabled != 0`, RLE blocks repeat until `width * height` cells are
covered:

1. `uint32 zeroRunLength` (implicit zero cells; zero height for elevation,
   transparent/unpainted for other layers)
2. If cells are still remaining: `uint32 elementCount` followed by
   `elementCount` elements of the layer's element width.

Golden sample:

- Declared/computed section size `26101` bytes (total `26109` with magic and
  size field).
- 13 layers on a `101 x 101` grid (10201 cells):
  - enabled: `gray_stone` (0), `turf` (2), `steppe` (3, zero-run only),
    `forest` (7), `village` (9), `path` (10), `ground_elevation` (-7793),
    `ground_leveling` (-12565)
  - disabled: `brown_stone` (1), `snow` (4), `earth` (5), `desert` (6),
    `pebbles` (8)
- Stored elevation values: 5088 non-zero cells, range
  `-1.03693..18.92207`; 5113 zero-run cells represent zero height.
- `ground_leveling`: 12 stored `uint32` values, 9 distinct.
- RLE block counts and splits are preserved; the serializer never recompresses
  or normalizes runs.

### Golden sample section map

| Section | Offset | Total bytes | Declared payload size |
| --- | ---: | ---: | ---: |
| Header | 0 | 12 | — |
| Mission objects | 12 | 59047 | — |
| AI mesh | 59059 | 97548 | 97544 |
| Terrain / ground | 156607 | 26109 | 26101 |

## Terrain grid mapping observation

The terrain section stores only grid dimensions and cell values; the native
cell spacing is not in the SCO. Comparing the golden sample and the other 19
Native multiplayer SCO files with `scenes.txt` terrain codes shows that each
SCO terrain grid dimension equals the terrain-code sample count for that
scene (for `scn_multi_scene_1`: terrain code `size_x=234`, `size_y=233`,
step `3` gives 79 x 78 samples, and the stored `ground_elevation` nonzero
bounding box is rows `0..77`, columns `0..78` within the 101 x 101 grid).
Fitting stored elevation against AI mesh vertices and recorded object
positions peaks at spacing `3.0` native units per cell with origin `(0, 0)`;
those positions sit about 1-2 units above the stored elevation on average, so
the game's effective ground height may include a terrain-code base
contribution not present in the SCO. The 101 x 101 grid shape in this sample
is not universal: grid dimensions vary from 67 to 180 across the batch, and
the terrain-code step varies from 2 to 4. This is offline evidence for the
Godot prototype mapping, not an engine-verified production coordinate
conversion; per-scene mapping still requires engine verification.

## Coordinate system, units, and rotation

- Local project references (`UnityMBToolset` terrain documentation and the
  bundled `mab_sco_unpack` help) describe Warband terrain as **Z-up, XY
  horizontal**, with elevation stored as unnormalized world units (meters;
  negative values are below water). Observed golden positions and terrain
  heights are consistent with that Z-up convention.
- Positions and AI mesh vertices are float32 triples. Rotation is stored as a
  separate 3x3 float32 matrix of three row triples, plus a separate float32
  scale vector. All observed golden matrices are proper orthonormal rotations.
- The exact row-vector versus column-vector interpretation, Godot axis
  mapping, and unit scale conversion still require engine-side verification
  per ADR 0001. This document records the observed file representation only;
  it does not claim a verified Godot conversion or in-game acceptance.

## Unknown-byte preservation policy

The parser models and the serializer writes back:

- per-object `garbage` (`uint32`);
- all five AI edge `int32` fields, including the observed `-1` sentinels;
- face `hasMore` and optional `aiMeshId`;
- terrain layer signed index, raw name bytes, and `enabled` flag;
- exact RLE zero-run splits, element counts, and raw element bytes;
- raw `rgltag` string bytes (UTF-8 is used for display only);
- section size fields are verified against declared values on parse and
  recomputed on write (equal for an unedited round trip).

An unedited parse-and-write is therefore byte-identical. Per the product
scope, any future edit that could invalidate an unknown field must block
export rather than silently rewriting it.

## Native multiplayer batch validation

The local Native module under `Modules/Native/SceneObj` contains 20 files,
`scn_multi_scene_1.sco` through `scn_multi_scene_20.sco`. `scenes.txt` lists a
21st `scn_multi_scene_21` row with no corresponding `.sco` file (its scene row
repeats `scn_multi_scene_14`'s packed hash fields), and the
`scn_random_multi_*` rows are generated random scenes; the actual Native
multiplayer scene file set is therefore the 20 `scn_multi_scene_*.sco` files.

Reproduce the isolated batch parse/serialize run and replay the committed
summary:

```bash
bash tools/sco/sco_batch_roundtrip.sh \
  "$HOME/.steam/steam/steamapps/common/MountBlade Warband/Modules/Native/SceneObj" \
  docs/evidence/sco-native-multiplayer-batch.json

python3 -B tools/sco/sco_batch_check.py <run-directory> \
  docs/evidence/sco-native-multiplayer-batch.json
```

The batch probe builds once in the same Bubblewrap/pinned-SDK setup, scans
`scn_multi_scene_*.sco` sorted by numeric suffix, writes per-scene round-trip
copies to the run directory, and emits `batch-evidence.json`. Raw `.sco` bytes
and run logs remain under `~/.cache/godotmbtoolset/spike-451/sco-batch.*`; only
[`docs/evidence/sco-native-multiplayer-batch.json`](../evidence/sco-native-multiplayer-batch.json)
is committed.

Results:

- 20/20 scenes passed with byte-identical parse/serialize output; no parser or
  serializer changes were required, and the golden sample remains
  byte-identical.
- All 20 scenes are version 4 and contain all four sections: header, mission
  objects, AI mesh, and terrain.
- Every scene contains a 13-layer terrain section with the same layer
  index/name set observed in the golden sample; enabled-layer subsets vary per
  scene (6 to 13 enabled layers).
- Mission object counts range `160..2535`, including `prop`, `entry`, `plant`,
  and `item` objects; AI mesh counts range from `0/0/0` (empty AI mesh sections
  in `scn_multi_scene_8`, `scn_multi_scene_9`, and `scn_multi_scene_15`) up to
  4061 vertices / 8175 edges / 4090 faces.
- Per-object `garbage` values vary across scenes (10 distinct values across the
  batch) and are preserved per object; non-empty AI edge fields remain `-1` and
  face `hasMore` remains `1` with `aiMeshId = 0`; empty AI meshes serialize the
  zero-count layout unchanged.
- Replay negative checks on copied run directories reject tampered
  `byteIdentical`/`passed` totals, a flipped roundtrip byte, tampered SHA-256,
  dropped scene entries, a tampered version, tampered section presence, and a
  structure-summary edit compared against the committed expected summary.

## Validation results

- Golden sample C# parse/serialize round trip: byte-identical, SHA-256 matches
  `75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f`.
- All 20 Native multiplayer scenes C# parse/serialize round trips:
  byte-identical, per-scene hashes and structure summaries in
  [`docs/evidence/sco-native-multiplayer-batch.json`](../evidence/sco-native-multiplayer-batch.json).
- Checker replay passes on the golden-sample run directory and on the batch
  run directory (including comparison against the committed batch summary).
- Compatibility spot checks with the same C# parser/serializer are
  byte-identical for a version 4 interior without terrain
  (`scn_castle_10_prison.sco`), a version 2 scene without an AI mesh section
  (`scn_salt_mine.sco`), and a version 3 scene with no AI mesh or terrain
  (`scn_zendar_merchant.sco`).
- Negative checks: flipping one byte in a copied `roundtrip.sco` makes
  `sco_check.py` fail with `sco check failed: roundtrip.sco sha256`; tampering a
  batch summary or round-trip output is rejected by `sco_batch_check.py`.
