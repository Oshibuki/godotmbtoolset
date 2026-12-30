# 02 (GitHub #70): Object inspector expansion with bounded revision-aware reads

**What to build:** The Godot map editor's object inspector shows name, kind, stable ID, rotation (3x3 matrix), scale, native position, and Entry/Passage numbering for the selected object — all through bounded revision-aware MCP reads, not a full-scene dump. This completes the last remaining P1 feature.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Extend read_objects MCP tool to return name, rotation (3x3), scale, entry_no, menu_entry_no fields alongside existing position/kind/id
- [ ] Godot object inspector panel displays all fields for the selected object
- [ ] Reads use expected_revision and reject stale revisions
- [ ] No full-scene dump — reads stay bounded (200 records per page)
- [ ] Existing bounded page tests cover the new fields
- [ ] UI smoke test verifies inspector shows all fields without changing revision or content hash

> AI生成
