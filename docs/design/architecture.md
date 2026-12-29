# Architecture overview

- Date: 2026-12-29
- Status: current design
- Scope: single domain context; see [GLOSSARY.md](../../GLOSSARY.md) for terms
  and [product scope](../product-scope.md) for capability priorities and gates.

## 1. Ownership boundary

One engine-independent C# map core owns canonical state. Every other surface
is either an entry point into that core or a derived projection of it.

~~~text
Agent (MCP client)
  │ stdio / JSON-RPC 2.0, domain tools only
  ▼
GodotMBToolset MCP server          [src/Mcp]
  │ read → side-effect-free; mutate → transaction
  ▼
Canonical map core                 [src/MapCore]
  ├─ Scene model, stable object IDs, scene revision, content hash
  ├─ Transaction: savepoints, durable journal, LIFO undo
  ├─ SCO parse/serialize with unknown-byte preservation [tools/sco/sco_format.cs]
  ├─ Capability layer (Section 3): queries, placement, brushes, checks
  └─ Validation and staged export  [src/Export]
       │
       ├──► Godot adapter [ADR 0002 / 0004] → derived projection, screenshots
       └──► Staged export → isolated Warband run → G1–G5 evidence
~~~

Decisions that fix this shape: [ADR 0001](../adr/0001-ai-first-warband-scene-editor.md),
[ADR 0002](../adr/0002-community-godot-mcp-adapter.md),
[ADR 0003](../adr/0003-wine-acceptance-environment.md),
[ADR 0004](../adr/0004-primary-community-godot-mcp-dependency.md),
[ADR 0005](../adr/0005-borrow-oh-my-scene-capabilities.md),
[ADR 0006](../adr/0006-keep-csharp-map-core.md).

## 2. Invariants

| Invariant | Enforcement |
| --- | --- |
| The map core is the only owner of canonical state | A Godot scene or community tool result enters only through a validated domain transaction (ADR 0002) |
| MCP reads have no scene side effects | Read tools never mutate the project or journal |
| Mutations are atomic and reversible | Expected scene revision, savepoints, durable journal, LIFO undo; content hash excludes revision |
| Unedited round trip is byte-identical; unknown bytes stay in place | Preserved fields listed in [SCO byte layout](sco-byte-layout.md); edits that may invalidate unknown data block export |
| Estimates never become truth or gates | Preview-only surfaces, estimated flora, approximate static collision, and offline route findings are advisory; G1–G5 require real Warband load and human checks |
| One published artifact path | Staged export is the only route to a MOD; no second draft store and no direct MOD writes |

## 3. Capability layer and borrowed semantics

[ADR 0005](../adr/0005-borrow-oh-my-scene-capabilities.md) admits domain
semantics from `oh-my-scene` v0.1.4 as independently implemented C# modules,
recorded factually in [Warband map-making notes](warband-map-making-notes.md)
and mapped in [the borrowing plan](oh-my-scene-borrowing.md). All capabilities
sit behind the invariant boundary above; none bypasses the transaction.

| Layer | Capability | Canonical / advisory |
| --- | --- | --- |
| Query | Scene and object inspection, resource catalog, height and surface probing | Advisory read; reports `preview_only` and `surface.available=false` when grids disagree |
| Placement | Edit request operations: `place`, `line`, `move`, `orient`, `duplicate`, `remove`, `entry`, `passage`, `reindex` | Canonical when committed inside a transaction |
| Terrain | Material and elevation brushes; explicit terrain-code generation with `scenes.txt` confirmation | Canonical when grid-compatible; incompatible grid blocks write |
| Navigation | AI mesh editing and offline entry connectivity / route checks | Canonical mesh edit inside transaction; route finding is advisory |
| Analysis | Offline spatial risk findings (`underwater`, `on_nav`, `steep`, `overlap`, `spawn_overlap`, `blocked_entry`, `outside`, `missing_bounds`) | Advisory export-time report keyed to revision and stable object IDs |
| Nature | Estimated flora layer from `flora_kinds.txt` | Advisory only; never enters SCO object numbering, placement, navmesh, or collision |
| Publication | Staged export, reparse validation, run identity | Canonical artifact for G1–G5 evidence |

The term **Edit request** (a bounded versioned op batch) is distinct from
**Layout plan** (a deterministic generated layout artifact). The reference
project's "draft / plan.json" corresponds to an Edit request, not a Layout
plan.

## 4. Acceptance flow

G1 through G5 are defined in [product scope](../product-scope.md) and tracked
in [the roadmap](../roadmap.md). Capability phases S0–S3 from the borrowing
plan form an independent track: they add offline capability and evidence
replays, grant no gate credit, and do not block or substitute for the live
Warband run required by G2–G5.
