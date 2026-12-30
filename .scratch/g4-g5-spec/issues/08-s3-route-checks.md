# 08 (GitHub #76): S3 offline route checks as advisory findings

**What to build:** Offline route checks produce advisory connectivity findings keyed to scene revision and stable object IDs. Findings are advisory only — they do not claim canonical truth or gate acceptance. This enables connectivity problem visibility without confusing estimates with canonical objects.

**Blocked by:** #71 (S2 placement resolver), #75 (S3 navmesh editing)

**Status:** ready-for-agent

- [x] Offline route checker computes connectivity between entry points using AI mesh and terrain data
- [x] Findings are keyed to scene revision and stable object IDs
- [x] Findings are advisory only — labeled as estimates in MCP output and GUI
- [x] Findings include blocked_entry, outside_bounds, and unreachable_spawn categories
- [x] Advisory layer is isolated from canonical state — findings never enter SCO object numbering or placement
- [x] Risk report tool emits findings as an offline advisory report
- [x] Tests verify findings are advisory and do not mutate canonical state

> AI生成
