# Godot map GUI prototype

- Date: 2026-12-29
- Status: working derived-projection prototype, not the production adapter
- Implementation: [tools/godot-map](../../tools/godot-map/)
- Evidence: [godot-map-gui.json](../evidence/godot-map-gui.json)

![Godot map GUI prototype screenshot](../evidence/godot-map-gui.png)

## Purpose

Give a human a visible Godot interface over the real Warband scene while
keeping the existing headless C# core as the only owner of canonical state.
The prototype proves that the agent-facing headless workflow can be projected
into a real Godot window without reimplementing SCO parsing or editing in
GDScript.

## Data and action flow

```text
read-only Native SCO
  -> existing Mcp.dll --headless project --import
  -> bounded read_objects pages (200 records each)
  -> JSON snapshot read by the Godot GUI
  -> 3D markers, selection details, revision and validation HUD

Godot action -> backend.py -> fresh stdio MCP session -> MapCore
  Commit Move: preview then commit in one session
  Undo: undo then refreshed snapshot
  Export: export, validate run_id on disk, then refreshed snapshot
```

Godot never parses, edits or writes SCO bytes. Each launch creates a new
random project under `.temp/godot-map/projects/`; the source file stays
read-only and exports remain in that project's `staging-<run_id>/` directory.

## Projection

The 3D view maps native X and Y to the ground axes and native Z to height,
using 0.1 world units per native unit. Props are warm vertical blocks, Plants
are green low blocks and Entries are cyan beacons. The camera supports
right-drag orbit, wheel zoom, click selection, `F` focus and `Home` overview.
The right panel shows stable ID, kind, native coordinates, revision, content
hash prefix and validation state.

This is an object-position/volume projection only. SCO terrain heightfields,
BRF meshes, textures and production coordinate/rotation mapping are not yet
projected. Marker sizes are presentation volumes, not game geometry.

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
render and inspect one real frame, then writes the evidence image and JSON.

## Verified scope

The acceptance replay imports a fresh private project, loads all 624 objects
through four bounded pages, and records Prop 212, Plant 323 and Entry 89.
It rejects a zero-offset move, commits a real Prop preview move as revision 1
with `ai_mesh_stale=true`, validates a staged SCO export for G1 on the fixed
Native sample, and undoes to revision 2 with the original position and content
hash restored. The source SCO hash stays unchanged.

A real `main.tscn` callback smoke run also exercises viewport picking,
Commit Move, Export, Undo, Focus, Overview, zero-change and empty-undo errors,
and quick Y +5/-5 moves against the real backend. The GUI capture is
1360x840 and records its image hash in the evidence JSON.

For a guided manual check, `manual-test-wizard.sh` launches its own fresh
Godot window and has eight stages: real overview counts, Prop selection and
camera controls, commit Y +5, undo, validated export, rejected Plant move, and
final recording. Each stage combines a human visual confirmation with an
independent fresh-MCP snapshot check of revision, content hash, positions and
staged files. It writes `.temp/godot-map/manual-acceptance-<timestamp>.json`
and never records unrecognized changes as a pass.

## Boundaries

- The GUI and its callbacks exercise MCP/MapCore only; they do not establish
  G3-G5. G2 PASS was recorded separately by the staged no-steam Battle run.
- Only Prop objects are movable by MapCore v1. Selecting a Plant or Entry
  shows details and returns a visible error if a move is attempted.
- A pending preview is not kept across GUI commands; `Commit Move` performs a
  real preview then commit in one MCP session.
- Next work: project SCO terrain heightfields and real BRF meshes, verify the
  coordinate and rotation mapping, connect the replaceable Godot MCP adapter
  for editor projection, and collect the separate live playtest gates.

> AI生成
