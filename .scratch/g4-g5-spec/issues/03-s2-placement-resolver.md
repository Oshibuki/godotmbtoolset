# 03 (GitHub #71): S2 placement resolver — Edit request operations in MapCore transactions

**What to build:** MapCore supports bounded Edit request operations (place, line, move, orient, duplicate, remove, entry, passage, reindex) inside one transaction with expected revision, savepoints, and LIFO undo. Unedited round trip stays byte-identical. Risky unknown-byte edits block export. This is the S2 capability track core.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] MapCore SceneModel supports versioned Edit request operations: place, line, move, orient, duplicate, remove, entry, passage, reindex
- [ ] Each operation uses expected scene revision, savepoints, and durable journal
- [ ] LIFO undo restores prior state for each operation type
- [ ] Unedited parse-and-write round trip is byte-identical across all 20 Native multiplayer scenes
- [ ] Edits that may invalidate unknown bytes block export with an explicit error
- [ ] MCP exposes the new operations as domain tools with bounded object references
- [ ] Transaction replay tests cover each operation type with expected-revision conflicts and undo restoration

> AI生成
