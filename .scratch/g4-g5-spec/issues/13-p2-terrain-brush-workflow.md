# 13: P2 terrain brush workflow with preview, validation, and rollback

**What to build:** The Godot editor exposes terrain elevation and material brush workflows with preview, validation, and rollback. Brushes write only where the SCO grid is compatible (ticket 04). The workflow is integrated into the production editor plugin (ticket 12).

**Blocked by:** 04 (S2 terrain and material brushes), 12 (P2 production Godot Editor plugin)

**Status:** ready-for-agent

- [ ] Godot editor exposes terrain elevation brush with adjustable radius and strength
- [ ] Godot editor exposes material brush with layer selection and paint mode
- [ ] Brush operations show a preview (no commit) until the user confirms
- [ ] Brush validation checks SCO grid compatibility before commit
- [ ] Incompatible grids produce an explicit error and block the commit
- [ ] Rollback (undo to savepoint) restores prior terrain state
- [ ] Brush edits commit through MapCore MCP transactions (not direct SCO writes)
- [ ] Preview does not alter the journal; commit advances revision once
- [ ] Tests verify preview-only state, compatible-grid commit, incompatible-grid block, and rollback restoration

> AI生成
