# 06 (GitHub #74): S3 deterministic height generation with terrain-code confirmation

**What to build:** Deterministic height generation produces a numeric baseline from terrain-code data with explicit terrain-code confirmation. The baseline is advisory — it does not enter canonical SCO state. This is the S3 capability track core.

**Blocked by:** #71 (S2 placement resolver — Edit request operations)

**Status:** ready-for-agent

- [x] Terrain-code data is decoded from scenes.txt and produces a numeric height baseline
- [x] The baseline is deterministic — same input produces same output
- [x] Explicit terrain-code confirmation is required before the baseline is used
- [x] The baseline is advisory only — it does not enter SCO object numbering, placement, navmesh, or collision
- [x] Advisory layer is clearly labeled as estimated in the GUI and MCP output
- [x] Tests verify deterministic output matches expected values and advisory isolation from canonical state

> AI生成
