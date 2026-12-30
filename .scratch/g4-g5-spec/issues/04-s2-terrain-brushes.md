# 04 (GitHub #72): S2 terrain and material brushes with grid compatibility guard

**What to build:** Terrain elevation and material brushes write only where the SCO grid is compatible with the terrain-code sample count. Incompatible grids produce an explicit error and block the write. Brush operations use preview, validation, and rollback through MapCore transactions.

**Blocked by:** #71 (S2 placement resolver — Edit request operations)

**Status:** ready-for-agent

- [x] Terrain brush checks SCO grid dimensions against terrain-code sample count before writing
- [x] Compatible grids allow elevation and material layer edits inside a MapCore transaction
- [x] Incompatible grids return an explicit error and block the write
- [x] Brush operations support preview (no commit) and rollback (undo to savepoint)
- [x] Material brush writes only enabled layers with correct element width (float32 for elevation, uint32 for leveling, byte for materials)
- [x] RLE block structure is preserved — serializer never recompresses or normalizes runs
- [x] Tests verify compatible-grid write succeeds, incompatible-grid write blocks, and rollback restores prior state

> AI生成
