# Headless map core

Issue #11 implements the scene owner in [MapCore.csproj](../../src/MapCore/MapCore.csproj).
It targets .NET 8 and links the [existing SCO reader and writer](../../tools/sco/sco_format.cs).
The public editing API lives in `GodotMBToolset.MapCore`. It requires no engine,
MCP server, or module source files.

## Headless API

```csharp
using GodotMBToolset.MapCore;

var project = MapProject.Import(newProjectDirectory, readOnlyScoPath);
var original = project.Read();
var prop = original.Objects.First(o => o.Kind == ObjectKind.Prop);
using var edit = project.Begin(original.Revision);
var preview = edit.PreviewMove(prop.Id, prop.Position with { X = prop.Position.X + 0.125 });
var saved = edit.Savepoint();
var committed = edit.Commit();

var reopened = MapProject.Open(newProjectDirectory);
var validation = reopened.Validate(committed.Revision);
if (validation.CanExport)
{
    byte[] sco = reopened.Serialize(committed.Revision);
}
var restored = reopened.Undo(committed.Revision);
```

| Operation | Contract |
| --- | --- |
| `Import(directory, sourcePath)` | Creates a new project at revision 0. Checks an exact unedited round trip. An existing project cannot be replaced. |
| `Open(directory)`, `Read()`, `ReadJournal()` | Replay committed entries. Return immutable snapshots or journal entries. Reads and previews do not write files. |
| `Begin(expectedRevision)` | Binds a transaction to the revision and base content hash. Each preview and commit rechecks both against the published journal. |
| `PreviewMove(objectId, position)` | Sets one prop's absolute position in native coordinates. Returns the updated `Candidate` at the base revision. Repeated moves accumulate in one transaction. |
| `Savepoint()`, `RollbackTo(id)` | Persist the candidate under a new GUID or restore it and expire later savepoints of the same transaction. |
| `Resume(id, expectedRevision)` | Restores a saved candidate after interruption. Transfers its retained savepoints to the new handle. The former handle cannot commit. |
| `Rollback()`, `Dispose()` | Close an uncommitted handle and discard its savepoints. Preserve the committed revision, content hash, and undo stack. |
| `Commit()` | Publish all moves at once. Empty or net unchanged edits fail. A successful close advances one revision and expires all old savepoints. |
| `Undo(expectedRevision)` | Restore the most recent remaining commit's prior content and hash. Append an undo entry at the next revision. Undo entries never become undo targets. |
| `Validate(expectedRevision)`, `Serialize(expectedRevision)` | Return the current `SceneValidation` or a fresh array of checked SCO bytes. Serialization enforces the export guard itself. |

Callers of #12 can use `Read().Revision` as the expected revision for both
validation and serialization. A stale request raises `StaleRevisionException`
with `Expected` and `Actual`. Reread the scene before preparing another edit.
An expired savepoint or missing object raises `KeyNotFoundException`. A
non-prop move, empty undo, or closed transaction raises `InvalidOperationException`
or its subclass. Invalid coordinates raise `ArgumentOutOfRangeException`.

## Terrain and AI mesh transactions (#72, #75)

`SceneTransaction` also accepts bounded terrain and AI mesh previews inside the
same revision, savepoint, durable journal, and LIFO undo contract:

| Operation | Contract |
| --- | --- |
| `PreviewTerrain(TerrainBrushRequest)` | Requires the scenes.txt terrain code and checks the decoded sample count against the committed SCO grid before any write; a mismatched grid throws `TerrainBrushException` (`grid_incompatible`) and leaves the journal untouched. Compatible grids edit enabled elevation (`float32`), leveling (`uint32`), or material (`byte`) layers. Cell edits patch the existing element bytes inside the original RLE blocks and split a zero run only where a nonzero value requires it; untouched blocks are written verbatim (never recompressed or normalized). An explicit layer/value/bounds error throws its `TerrainBrushException` code. |
| `PreviewNavMesh(NavMeshEdit)` | Updates one AI mesh vertex, edge endpoint pair, or face vertex/edge index list. Unknown edge fields and face flags stay verbatim. Missing AI mesh throws `NavMeshException("navmesh_missing")`. Any navmesh edit marks the AI mesh stale; an original layout with unknown bytes sets `UnknownBytesAtRisk` and blocks export until undone. |

Both edits are carried in `JournalEntry` (`TerrainEdits` / `NavMeshEdits`) and
in savepoint checkpoints, so replay, resume, rollback, undo, and redo restore
prior section state and content hash deterministically. When a section is
unchanged it is compared to the original fingerprint and the override is
dropped, restoring the original content hash and byte-identical serialization.
`ReadTerrain` and `GeometryAt` reflect the current committed overrides.

`HeightBaseline` and `RouteCheck` in MapCore are pure advisory helpers: a
deterministic terrain-code baseline requiring explicit confirmation and offline
route findings keyed to revision/stable IDs. Neither enters canonical SCO
state, object numbering, placement, navmesh, or collision.

## Canonical scene and persistence

`SceneSnapshot` includes the format version, objects, terrain dimensions, AI mesh
counts, revision, content hash, and validation. Object transforms use doubles.
Rotation keeps the native row order. Each instance gets an independent GUID at
import, including duplicate objects. The native resource ID and the source
record's ordinal are never edit keys. Reopening preserves GUIDs. A separate
import creates a new project identity.

Version 1 uses three persistent files in a private scene directory.

| File | Contents |
| --- | --- |
| `source.sco` | Read-only source copy. The project never writes to the input file or stores its path. |
| `project.json` | Schema version, source SHA-256, and the GUID for each immutable source record in file order. |
| `journal.json` | SHA-256 of the metadata, committed entries, and active savepoints. Each entry records the new revision, before and after hashes, ordered moves, and an optional undo target. |

The content hash starts with the binary SHA-256 digest of the SCO with prop
positions zeroed. Append each prop's X, Y, and Z in source order as little-endian
binary64 values. SHA-256 of that sequence identifies the scene content.
Revision, GUIDs, savepoints, and history do not enter this hash. The source and
serialized file hashes cover the exact bytes and have a separate purpose.

Each writer opens `.writer` exclusively, rereads the journal, checks the
revision and transaction ownership, then flushes `journal.next` to disk.
A same-directory replacement of `journal.json` publishes the change.
Contending writers can receive `IOException`. A failed write before replacement
leaves the previous journal authoritative. Reopen ignores an abandoned
`journal.next`. The next writer removes it. Unsaved previews disappear on
process exit. Keep the savepoint GUID to resume saved work.

Replay checks the source and metadata on open, then verifies the revision
sequence, hash chain, and LIFO targets. This first implementation replays
history on each read and rewrites the journal on publication. It assumes
local file locking and atomic replacement. The tests cover process interruption
and write failure. They do not simulate a power loss or network filesystems.

## Serialization boundary

Only prop positions can change. Serialization rounds each coordinate to a
finite SCO float32. A sub-float32 change can affect the double-precision
content hash without changing the output bytes. The core reparses the result
and checks the digest of all fixed data, including non-prop positions, raw
names, unknown object fields, AI data, and terrain runs.

An edited file with an unknown object kind, nonstandard AI edge sentinels,
unrecognized face flags or mesh IDs, or a nonbinary terrain enable flag sets
`UnknownBytesAtRisk`. See the [observed layout](sco-byte-layout.md).
`Serialize` raises `ExportBlockedException` for this risk or a fixed-data
mismatch. Undo to unedited content restores exact serialization. A prop move
marks any existing AI mesh stale. This warning does not certify traversability
or prevent byte serialization.

## Reproducible evidence

`bash tests/MapCore/run.sh` builds with cached SDK 8.0.428 in Bubblewrap with
network isolation. The SDK, sources, and Native `scn_multi_scene_1.sco` mount
read-only. Set `GMBT_CACHE` to the cache containing `sdk` and `GMBT_SCENE` to
the golden scene file to override local defaults. All projects and build
products live in temporary memory inside the sandbox.

The runner compares its deterministic output with
[map-core.json](../evidence/map-core.json). The `--evidence` option prints
the measured summary. The replay covers process exit after a savepoint,
failed publication, competing writers, corrupt history, stable IDs, and
two commits followed by two undos. The last revision is 4 and the original
file hash is restored. A modified AI sentinel exercises the export block.
A separate version 2 fixture covers duplicate props and raw name bytes.

The core returns bytes only. Staging, in-game acceptance, and Godot coordinate
conversion remain separate work. G1 through G5 remain unverified.

> AI生成
