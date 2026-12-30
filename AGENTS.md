# Agent instructions

## GitHub access

The GitHub CLI (`gh`) is allowed for GitHub operations in this project.
Use `gh`, the available GitHub integration, or the HTTPS API.
Use Git for local version control.

If `gh auth status` reports not logged in while running inside the sandbox,
the git credential helper may still hold a GitHub token:
`export GH_TOKEN="$(printf 'protocol=https\nhost=github.com\n\n' | git credential fill | sed -n 's/^password=//p')"`.
Never print the token or place it in files/logs; unset it when finished.

## Agent skills

### Issue tracker

GitHub Issues is the source of truth for work in this repository. See
`docs/agents/issue-tracker.md`.

### Triage labels

Use the five canonical labels `needs-triage`, `needs-info`, `ready-for-agent`,
`ready-for-human`, and `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

This is a single-context repository. Read `GLOSSARY.md` and relevant ADRs in
`docs/adr/` before exploring or changing the domain. See `docs/agents/domain.md`.

## Working state and verification

Start with `docs/roadmap.md` and `todo.md`; check `git branch -vv` before editing
progress docs so work on feature branches is not duplicated or left unintegrated.
Run `bash tools/check.sh --fast` for routine changes, `--native` when touching
MapCore/MCP/Wine compatibility, and `--godot` for Godot projection/acceptance.
For multi-line GitHub issue bodies or comments, pass a file (`--body-file` or
`gh api --input`) instead of an inline shell string.

### Godot .NET runtime

Godot's mono module needs the .NET SDK 8.0+ on PATH or via `DOTNET_ROOT`.
The cached SDK at `~/.cache/godotmbtoolset/spike-451/sdk` is symlinked to
`~/.local/bin/dotnet` so Godot finds it automatically. Use
`bash tools/godot-map/godot.sh` (or `godot-mb` on PATH) to launch Godot with
`DOTNET_ROOT` set explicitly. If the "Failed to load .NET runtime" popup
appears, the symlink is missing — recreate it with
`ln -sf ~/.cache/godotmbtoolset/spike-451/sdk/dotnet ~/.local/bin/dotnet`.

### GDScript API notes

- `@tool` is required on every GDScript transitively instantiated inside the
  editor dock (`main.gd`, `minimap.gd`, `map_dock.gd`). The embedded UI keeps
  `embedded_in_editor` false by default so opening `main.tscn` in the editor
  scene view does nothing, skips editor window title changes, and ignores
  global keyboard `_input` under `Engine.is_editor_hint()`.
- Launch editor acceptance against a **copy** of the project; the Godot editor
  rewrites `project.godot` on open (drops defaults, adds `[dotnet]`) and writes
  `*.uid` sidecars (`*.uid` is gitignored). `tools/godot-map/plugin_accept.py`
  copies the project into `.temp/` and replays evidence with
  `--replay docs/evidence/m1-plugin-acceptance.json`.
- `DirAccess.make_dir()` and `DirAccess.dir_exists()` are **instance** methods, not
  static. Use `var da := DirAccess.open(parent)` then `da.make_dir(name)`.
- `JSON.stringify(data, "", 2)` — the indent argument must be a `String`, not `null`.
- `OS.execute(executable, args, blocking)` returns `int` (exit code), not an object;
  there is no `.exit_code`. The `args` parameter is `PackedStringArray`, and the
  blocking flag is the third argument. To capture output, redirect to a file and
  read it with `FileAccess`.
- Godot 4.5 rejects mixed tab/space indentation and `:=` type-inference in
  some contexts; the `check.sh --fast` GDScript parse step catches these.

### MapCore hash and section state

The legacy position-only content hash (`HashFixedContent` + `Hash`) is frozen so
all recorded evidence hashes for prop-position edits stay reproducible. States
with modeled non-position changes (orient/field/reindex/add/remove, terrain
brush, AI mesh edit) fold a deterministic state digest through `HashState`;
those digests are only appended when the state actually differs from the parsed
source, so undo to original content restores the exact legacy hash. `Serialize`
checks the reparsed bytes against the state-built expected file (with prop
positions cleared), which lets modeled rotation/scale/entry fields export while
still rejecting serializer changes to unmodeled bytes or risky unknown-byte
layouts. Every new editable section must be carried in both `JournalEntry` and
`Checkpoint` and replayed by `Load`, `Restore`, and `Redo` together with the
existing edit types; do not leave a public transaction preview operation that
is missing from journal/checkpoint tracking (that was a real wave-1 bug).

MapCore's `SceneModel.Apply` only handles **Prop position moves**; that is the
preview/commit transaction path. Structural add/remove is a separate path:
`MapProject` exposes `AddObject`/`AddObjects`/`RemoveObject`/`DuplicateObject`/
`DeleteObject`, backed by `SceneModel.ApplyObjects`, recorded as
`Additions`/`Removals` in `JournalEntry` and replayed by `Load`/`Restore`/`Redo`.
`ScoFormat` already serializes an arbitrary object list
(`SceneModel.SerializeObjects`), so no format extension is outstanding. Boundary
verified in wayfinder #90: `DeleteObject` only allows Prop deletion (Entry/Plant
rejection is tested); the MCP `duplicate`/`delete` tools wrap these calls.
`DeleteObject` validates and removes under a single writer lock, so Prop delete
works through MapCore and the MCP `delete` tool (Entry/Plant rejection is
tested). Staging export supports structural states: `Serialize` keeps the
slot-indexed `BuildStateFile` + `HashFixedContent` guard when the state object
list matches the original SCO slots (kind and native ID per slot), and switches
to a full-object structural path when the list differs. The structural path
preserves original `NameBytes`/`Garbage` for retained objects, re-parses the
serialized bytes, verifies version, count and every object's kind/native ID/
name/position/rotation/scale/EntryNo/MenuEntryNo plus byte-identical canonical
re-serialization, and stays blocked when `unknown_bytes_at_risk` is set.
`SerializeObjects` shares that builder and guard. `StagingExporter` needs no
shape change. Extend those field checks if a new modeled object field is added.

**Content hash is frozen**: `HashFixedContent` and `Hash` are frozen — new edit
operations (orient, entry, passage, reindex, place, line) must NOT alter the
legacy hash path for position-only states. Only `Serialize` may write modeled
fields (rotation, scale, entryNo, menuEntryNo) and section overrides for
round-trip fidelity. Changing legacy hash logic breaks MapCore evidence replay
(`tests/MapCore/run.sh`).

### MCP tool 3-file sync

Every new MCP tool requires syncing three files: `src/Mcp/Tools.cs` (catalog),
`tools/godot-map/backend.py` (MCP_TOOLS list), and `tests/Mcp/client.py`
(assertion list). Read-only tools additionally need `src/Mcp/ReadTools.cs`
handles/dispatch and `SceneSession` to pass `moduleRoot` they depend on;
reopened test sessions in `tests/Mcp/client.py` pass `--module-root` so module
`scenes.txt`/resource reads work without `--import`. Each mutating tool needs a
real success path and a rejection path in `tests/Mcp/replay.py` (a comment
claiming delete coverage once masked a dead `DeleteObject`). Evidence stdout
must stay byte-deterministic: never put random IDs, random project paths or
hashes derived from them into the printed JSON; regenerate with
`tests/MapCore/run.sh --evidence > docs/evidence/map-core.json` /
`tests/Mcp/run.sh --evidence > docs/evidence/mcp-export.json`, then re-run the
plain command to confirm replay equality. `tools/check.sh` validates catalog
sync and that `--godot` leaves `docs/evidence` untouched — run it before
committing.

### HTTP adapter MCP invocation

`tools/godot-map/http_adapter.py` spawns one MCP stdio process per HTTP
request. The command must be `dotnet Mcp.dll --headless <project>`
(optionally `--import <source>` only when the project has no `project.json`),
the initialize `protocolVersion` is `2025-06-18`, and write tools need the
`session_id` from the initialize response injected into their arguments.

### Auto-refresh pitfall

GUI panels that call `_run_backend` must **not** auto-refresh on build —
each call opens a fresh MCP session (~2s). Auto-calling advisory/performance
panels in `_build_*_section` exceeds the 150s xvfb acceptance timeout. Make
these panels manual-refresh only.

### Smoke test batch size

GUI smoke tests (`ui_smoke.gd`) must use **small batches** (1-3 objects).
Serial commit of 200+ objects exceeds the 150s xvfb acceptance timeout. Use
a single named object for AI/batch smoke assertions.

### Bilingual UI localization (#52)

The GUI uses a `_t(zh, en)` helper for bilingual text. When adding or
changing UI strings, always wrap them in `_t()`. Key consequences:

- **Filter comparisons**: `kind_filter.get_item_text()` returns the bilingual
  label (e.g. "全部类型" or "All kinds"). Code that compares against a
  hardcoded English string like `"All kinds"` must also check the Chinese
  variant, or use `_t("全部类型", "All kinds")` for the comparison.
- **accept.py string checks**: `accept.py` asserts on English substrings in
  status text (e.g. `"revision 1"`, `"G1 PASS"`). Bilingual `_t()` strings
  must keep these English phrases in the English variant so accept.py
  passes. The Chinese variant can differ freely.
- **Smoke test data drift**: `ui_smoke.gd` must not hardcode exact object
  counts (e.g. `== 7`, `== 103`). The fixture data drifts between runs.
  Use `> 0` or `contains()` checks that verify the mechanism works without
  pinning exact counts.

## Project direction

Read `docs/product-scope.md` before making product or architecture decisions.
The initial end-to-end target is an AI-editable multiplayer Battle scene for
Mount & Blade: Warband, with headless and Godot editor workflows sharing one
scene model.

## Privacy

Keep credentials, private keys, personal data, and private source content
out of project notes and handoff files.

> AI生成
