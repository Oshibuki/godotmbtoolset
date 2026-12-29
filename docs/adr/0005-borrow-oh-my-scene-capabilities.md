# ADR 0005: Borrow oh-my-scene capabilities as domain semantics only

- Status: accepted
- Date: 2026-12-29
- Related: [borrowing plan](../design/oh-my-scene-borrowing.md),
  [Warband map-making notes](../design/warband-map-making-notes.md),
  [ADR 0001](0001-ai-first-warband-scene-editor.md),
  [ADR 0002](0002-community-godot-mcp-adapter.md)

## Context

`zhangzhao-gg/oh-my-scene` v0.1.4 implements a broad Warband scene-editing
capability set: spatial probing, placement anchors, bounded batch edits,
terrain and material brushes, deterministic terrain-code generation, AI mesh
editing and connectivity checks, offline spatial risk reports, flora
estimation, and conflict-safe confirmed writes. These capabilities overlap
the P1 and P2 priorities in [product scope](../product-scope.md). The
repository has no `LICENSE`, `COPYING`, or `NOTICE` file (GitHub reports
`license: null`), so all rights are reserved by default.

## Decision

Borrow the **domain semantics, capability vocabulary, and factual format
specifications** from `oh-my-scene`'s public documentation and re-implement
them independently inside the engine-independent C# map core and MCP domain
tool layer. Do not vendor, translate, or link its Rust/JS source. Do not add a
Rust/Tauri runtime dependency, a second draft store, or a second truth center.
Do not invoke its binary as a canonical editor, importer, exporter, or
acceptance gate.

The imported facts are recorded in
[Warband map-making notes](../design/warband-map-making-notes.md); the
capability mapping and S0–S3 phasing are recorded in
[the borrowing plan](../design/oh-my-scene-borrowing.md).

### Verified upstream licenses (2026-12-29, GitHub API)

| Repository | Role | License | Consequence |
| --- | --- | --- | --- |
| `zhangzhao-gg/oh-my-scene` | Reference project | None (`license: null`) | No source reuse, porting, or linking |
| `Swyter/mab-tools` | `mab_sco_file.bt`, `terrain.html` | Unlicense (public domain) | SCO and terrain format facts may be used freely |
| `Swyter/warband-terraingen` | `cmpxchg8b` TerrainGen, `PERM`/`GRAD` tables | None (`license: null`) | Numeric constant tables must **not** be copied; derive height fields independently from published references or seek authorization |
| `Swyter/openbrf` | Original OpenBRF BRF/DDS source | GPL per source-file headers (version unspecified in this mirror; related `openbrf-redux` is GPL-2.0); no standalone `LICENSE` file | GPL copyleft risk; do not port BRF/DDS parsing code into the C# core |
| `zhangzhao-gg/openbrf_studio` | OpenBRF Studio refactor, source of the cited `ba8a062` | MIT, added 2026-12-27 (commit `e00ec8e`); `ba8a062` itself is unreachable in public history, so its license at that commit is unverified | Do not assume the `ba8a062` BRF/DDS code was MIT when extracted; no source reuse until that commit's grant is established |

The reference `cmpxchg8b/warband-terraingen` URL returns 404; the recoverable
mirror is `Swyter/warband-terraingen` at commit `41e2218`. Because the terrain
`PERM`/`GRAD` tables carry no license grant (and may derive from TaleWorlds
game binaries), implementing deterministic terrain generation requires a
clean-room independent derivation validated against published numeric
baseline observations rather than a table copy. Pure numeric constants are
often not treated as copyrightable expression, but copying them without
authorization is avoided here as a deliberate compliance boundary.

## Considered options

| Option | Reason not chosen |
| --- | --- |
| Adopt `oh-my-scene` as the technical foundation | No license grant; Rust/Tauri/Three.js truth center contradicts ADR 0001 and ADR 0002; discards verified byte-identical SCO round trips, G1 evidence, and the isolated C# toolchain |
| Run the `oh-my-scene` CLI alongside the core | Two truth centers; no official Linux package; estimates could be mistaken for acceptance evidence |
| Seek explicit source authorization from the author | Possible future path, but unnecessary for factual format specifications and blocks progress on an undetermined external dependency |

## Consequences

- New capabilities enter through the existing domain transaction: MCP reads
  have no side effects; mutations require an expected scene revision,
  savepoints, a durable journal, and LIFO undo.
- Unknown `.sco` bytes stay preserved in place; any edit that could
  invalidate them blocks export.
- Preview-only surfaces, estimated flora, approximate collision bodies, and
  offline route findings remain strictly separate from canonical state and
  from G1–G5 acceptance evidence.
- Read-only MCP tools return bounded results (capped, filtered, or summarized
  output) and clients synchronize incrementally by scene revision and stable
  object IDs. A whole-scene object dump must not re-enter the agent context.
  This borrows the interaction discipline of the reference CLI (bounded
  queries, versioned incremental requests) without adopting its protocol or
  draft store.
- The S0–S3 capability track in [the roadmap](../roadmap.md) is independent of
  the G1–G5 gate sequence and grants no gate credit.
