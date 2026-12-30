# 12 (GitHub #80): P2 production Godot Editor plugin with docked projection

**What to build:** A production Godot Editor plugin that docks the map projection, object inspector, and export panel inside the Godot editor. The plugin uses the IvanMurzak adapter (ADR 0004) as the editor bridge. This replaces the standalone prototype window with an editor-integrated workflow.

**Blocked by:** #70 (Object inspector expansion)

**Status:** ready-for-agent

- [ ] Godot Editor plugin loads the IvanMurzak addon (ADR 0004) as the editor bridge
- [ ] Plugin docks the map projection in the Godot editor viewport
- [ ] Plugin docks the object inspector panel alongside the projection
- [ ] Plugin docks the export panel with staged runs, validation, and gate status
- [ ] Projection loads MapCore snapshot through bounded MCP reads (same as prototype)
- [ ] Inspector shows all fields from ticket 02 (name, rotation, scale, position, Entry/Passage)
- [ ] Export panel launches isolated Warband test flow and inspects G2 evidence
- [ ] Plugin does not parse or write SCO directly — all edits go through MapCore MCP transactions
- [ ] Plugin works on the pinned Godot 4.5.1 Mono build
- [ ] Editor smoke test verifies docked panels load and exercise selection, commit, undo, export

> AI生成
