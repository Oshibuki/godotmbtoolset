# 07 (GitHub #75): S3 navmesh editing inside MapCore transactions

**What to build:** AI mesh (navmesh) editing is supported inside a MapCore transaction with expected revision, savepoints, and LIFO undo. Navmesh edits are canonical when committed. This enables AI mesh editing through the same safe edit path as other operations.

**Blocked by:** #71 (S2 placement resolver — Edit request operations)

**Status:** ready-for-agent

- [x] MapCore supports AI mesh section editing (vertices, edges, faces) inside a transaction
- [x] Navmesh edits use expected scene revision, savepoints, and durable journal
- [x] LIFO undo restores prior navmesh state
- [x] Navmesh edits are canonical when committed — they enter the SCO AI mesh section
- [x] Significant edits mark the AI mesh as stale (ai_mesh_stale=true in validation)
- [x] Export is blocked if navmesh edits may invalidate unknown bytes
- [x] Transaction replay tests cover navmesh edit, undo restoration, and stale marking

> AI生成
