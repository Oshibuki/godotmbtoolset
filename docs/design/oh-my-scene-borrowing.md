# Borrowing plan: capabilities from oh-my-scene

- Date: 2026-12-29
- Status: accepted via [ADR 0005](../adr/0005-borrow-oh-my-scene-capabilities.md)
  (design only; no code changes)
- Reference: `zhangzhao-gg/oh-my-scene` v0.1.4, `README.md`, `docs/guide.md`,
  `agent/SKILL.md`, `AGENTS.md`, and module header contracts. Pushed 2026-12-27.
- Related: [ADR 0001](../adr/0001-ai-first-warband-scene-editor.md),
  [ADR 0002](../adr/0002-community-godot-mcp-adapter.md),
  [product scope](../product-scope.md),
  [Warband map-making notes](warband-map-making-notes.md),
  [roadmap](../roadmap.md)

## 1. Decision

Borrow **design, domain semantics, and capability vocabulary**, and implement
them inside the existing pure C# map core and MCP domain tool layer. Do not
adopt `oh-my-scene` as the technical foundation, do not vendor its source, and
do not add a Rust/Tauri runtime dependency.

Three reasons decide this:

1. **Licensing.** The reference repository has no `LICENSE`, `COPYING`, or
   `NOTICE` file and GitHub reports `license: null`. All rights are reserved by
   default. Source-level reuse, porting, or linking is not permitted without
   explicit authorization from the author. Only factual format specifications,
   parameter ranges, and workflow semantics recorded in public documentation
   are imported, and they are re-implemented independently in C#.
2. **Architecture.** `oh-my-scene` is a Rust + Tauri 2 + Three.js/WebGL2
   desktop application whose truth center is a per-user draft/workbench store;
   an Agent coordinates through CLI commands, versioned request JSON, and
   confirmation tokens. This project's ADR 0001 and ADR 0002 put canonical
   state in the engine-independent C# map core, expose it over stdio MCP
   transactions, and treat Godot as a derived projection. Merging the two
   truth centers would violate those ADRs.
3. **Accumulated evidence.** The C# SCO parser/serializer round-trips the
   golden sample and all 20 Native multiplayer scenes byte-identically; G1
   passed on a staged export; the transaction, undo, visual evidence, and
   isolated Wine replay fixtures are already recorded. A language/runtime
   rewrite would discard those assets without a measured performance defect.

## 2. Compliance boundary

| Category | Action |
| --- | --- |
| Publicly documented Warband facts: SCO versions and section semantics, terrain-code bit fields and parameter ranges, placement anchors, offline check categories, write-boundary rules | Import as [Warband map-making notes](warband-map-making-notes.md); re-implement independently |
| `oh-my-scene` Rust/JS source, constants tables, and UI workflows | Do not copy, translate, or link; consult only as a behavioral reference |
| Upstream references cited by `oh-my-scene` | Verified 2026-12-29 in ADR 0005: `Swyter/mab-tools` is Unlicense (format facts free to use); `Swyter/warband-terraingen` (`PERM`/`GRAD` tables) has no license, so **do not copy numeric tables**; `Swyter/openbrf` carries GPL source-header declarations, so **do not port its BRF/DDS source**; `zhangzhao-gg/openbrf_studio` got MIT only on 2026-12-27 (`e00ec8e`) and the cited `ba8a062` commit is unreachable, so its license at extraction is unverified |
| `oh-my-scene` binary as a runtime process | Do not invoke as a canonical editor, importer, exporter, or acceptance gate |

## 3. Capability mapping

Each borrowed capability lands behind the existing domain transaction contract:
MCP reads stay side-effect-free; every mutation carries an expected scene
revision, a savepoint, a durable journal, and LIFO undo. No capability may
write directly to a MOD or to a Godot projection.

| # | Borrowed capability | oh-my-scene form | Target in this project | Non-negotiable constraint | Verification |
| --- | --- | --- | --- | --- | --- |
| 1 | Spatial queries and height probing | `inspect`, `probe`, `catalog`, `check` | C# query layer + read-only MCP tools | Must report `preview_only` and `surface.available=false` when SCO grid and terrain-code grid disagree; never return estimated height as ground truth | Read-only replay on the 20 Native scenes; tamper-negative checks |
| 2 | Unified placement semantics | `at` as ground, water, nav face, or model face; `anchor` base/origin | Pure C# placement resolver used inside transactions | Explicit XYZ wins over auto-grounding; underwater auto-placement rejected; no unknown height treated as zero | Unit tests per anchor form + support-relation replay |
| 3 | Bounded batch edit vocabulary | `place`, `line`, `move`, `orient`, `duplicate`, `remove`, `entry`, `passage`, `reindex` | MapCore transaction operations behind MCP | One change per original record per batch; batch cap on expanded operations; entry numbers unique in 0..255; stale numeric IDs resolved only by unique name; `passage`/`item` move-only | Extend MapCore transaction and undo fixtures |
| 4 | Terrain and material brushes | `terrain.flatten/raise/lower/smooth/paint` by center or path, radius, feather | C# terrain layer editor, re-encoding only affected RLE runs | Preserve RLE split points and unedited bytes; block export when an edit could invalidate an unknown field | Byte-identical unedited round trip plus edited-structure reparse |
| 5 | Deterministic terrain-code generation | Six 32-bit fields decoded to height field; `terrain.generate` with `code`/`set` | C# deterministic generator, invoked only on explicit request | Reject when existing SCO terrain grid size or step is incompatible; terrain code change is a separate, explicitly confirmed `scenes.txt` edit; Module System source is never written | Independent numeric baseline plus G1 reparse |
| 6 | AI mesh editing and entry connectivity | `navmesh.*` ops, `navigation.validate`, `mesh --from-entry --to-entries` | C# navmesh operations and offline route analyzer | Only v4 SCO with a complete nav section is editable; estimated routes are advisory evidence, never a substitute for G3/G4 | Positive and disconnected negative route fixtures |
| 7 | Offline spatial risk report | `underwater`, `on_nav`, `steep`, `overlap`, `spawn_overlap`, `blocked_entry`, `outside`, `missing_bounds` | Export-time analyzer in C#, emitted as structured evidence | Findings are keyed to scene revision and stable object IDs; cannot satisfy G2–G5 in place of Warband load or human review | Synthetic positive and corrupted-evidence negative checks |
| 8 | Nature-layer estimation | `flora_kinds.txt` sampling by biome, density, seed | Read-only preview layer in C# | Estimated grass/shrub/tree/rock never enter SCO object numbering, placement anchors, navmesh, or collision; report `flora_source` and `flora_issue` | Source/priority and determinism tests |
| 9 | Concurrent draft and confirmed write-back | Draft ID + version, conflict detection, lock, reread, backup, confirmation token | Reuse this project's revision, journal, savepoint, and staged export | Token binds target path, source revision, target code, and content hash; staged export remains the only publish path; no direct MOD mutation | Extend existing interruption, conflict, and tamper-negative fixtures |
| 10 | Screenshot-based localization | Raw PNG with selection point, camera, revision | Extension to the existing evidence group schema | PNG metadata is an untrusted hint; must be cross-checked against scene revision, object IDs, and `inspect`/`probe` before any edit | Replay with stale revision, missing IDs, and compressed/re-encoded PNG |
| 11 | Bounded queries and incremental draft sync | `inspect --limit`, `probe --points` (cap 4096), ≤1000 expanded ops per batch; draft ID + `version` incremental requests; PNG carries metadata, not full state | Output contract of the MCP read tool layer and its clients | Read tools cap, filter, or summarize output; clients sync deltas keyed to scene revision and stable object IDs; a whole-scene object dump never re-enters the agent context | Response-size cap tests plus a stale-revision delta replay |

## 4. Sequencing

Riskiest unknown first, each phase independently landable and falsifiable:

| Phase | Scope | Completion predicate | Gate impact |
| --- | --- | --- | --- |
| S0 | Import domain notes and this borrowing plan; verify upstream license questions | Both documents committed; no code or G-state change | None |
| S1 | Read-only queries, height probing, terrain-code decoding, offline risk report | Replays on all 20 Native scenes; `preview_only` and missing-source cases explicit; no exported byte changes | None |
| S2 | Placement resolver, bounded batch ops, terrain/material brushes | All edits pass through revision/journal/undo; byte-identical unedited round trip holds; risky unknown-byte edits blocked | Preserves G1 |
| S3 | Deterministic height generation, navmesh editing and route checks, nature-layer estimation | Deterministic numeric baseline, explicit terrain-code confirmation, estimated layers isolated from canonical state | Advisory only; G2–G5 unchanged |

## 5. Boundaries that cannot be traded away

1. The C# map core owns canonical state; Godot and any preview are derived
   projections (ADR 0001, ADR 0002).
2. MCP reads have no scene side effects; mutations are transactional with
   expected revision, savepoints, durable journal, and LIFO undo.
3. Unknown bytes are preserved in place; any edit that may invalidate them
   blocks export rather than rewriting them silently
   ([SCO byte layout](sco-byte-layout.md)).
4. Preview-only terrain, estimated flora, and approximate static collision are
   strictly separated from canonical data and from acceptance evidence.
5. G1 through G5 remain defined by [product scope](../product-scope.md).
   Environment probes and offline estimates satisfy no gate.
6. Runtime language stays C# unless profiling on real P2 compute workloads
   demonstrates a blocking CPU hotspot; if that occurs, introduce a local
   native compute module behind the existing core contract rather than
   replacing the core.
7. Read-only MCP tools return bounded results and clients synchronize
   incrementally by scene revision and stable object IDs; replacing the
   orchestration paradigm is never the fix for context bloat — the tool
   output contract is.

## 6. Open verification items

- Derive terrain height generation independently: the `PERM`/`GRAD` constant
  tables in `Swyter/warband-terraingen` have no license grant, so copying them
  into the C# core is prohibited; validate any independent derivation against
  published numeric baselines, and seek authorization if table reuse is ever
  desired (see ADR 0005).
- Confirm Godot-to-Warband coordinate, rotation, and unit conversion (ADR 0001).
- Confirm actual water level per target scene; the reference project's river
  surface estimate (-0.30 m from one macOS observation) is not a game fact.
- Calibrate infantry/cavalry route width, slope, and clearance thresholds at
  G4; reference values are offline estimates only.
- Confirm whether the target Warband build reproduces the same terrain-code
  height field; numeric parity with a reference implementation is not
  in-game acceptance.
