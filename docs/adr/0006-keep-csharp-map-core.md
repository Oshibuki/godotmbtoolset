# ADR 0006: Keep the C# map core and gate any native compute on profiling

- Status: accepted
- Date: 2026-12-29
- Related: [ADR 0001](0001-ai-first-warband-scene-editor.md),
  [ADR 0005](0005-borrow-oh-my-scene-capabilities.md),
  [borrowing plan](../design/oh-my-scene-borrowing.md),
  [architecture overview](../design/architecture.md)

## Context

The reference project `oh-my-scene` uses Rust, which can invite the assumption
that this project's pure C# core is a performance liability. The actual
workload is bounded `.sco` parsing and serialization (largest Native sample
927 KB), file I/O, hashing, and JSON-RPC session handling. P2 compute
capabilities such as deterministic terrain-code height generation and navmesh
rebuilding are not implemented yet, so no CPU hotspot has been measured. The
project already pins a Godot .NET build and a C# community MCP dependency
(ADR 0004), and shares one pure C# core between headless and Godot modes.

## Decision

Keep the engine-independent map core in C# (.NET 8). Do not perform a
language rewrite to Rust or C++. Introduce a local native compute module
behind the existing core contract only if profiling on real P2 workloads
demonstrates one of these blocking thresholds:

1. A full terrain-code height regeneration (up to a 250×250 grid) takes
   hundreds of milliseconds and blocks interaction.
2. Navmesh rebuilding or batch scene processing reaches seconds and enters
   the agent loop.
3. GC pauses violate MCP response limits.

If a native module becomes justified, prefer Rust over C++ for binary-format
parsing safety, and keep canonical state, transactions, revision, content
hash, and export in the C# core.

## Considered options

| Option | Reason not chosen |
| --- | --- |
| Full rewrite to Rust | Discards verified byte-identical SCO round trips, G1 evidence, and isolated toolchain; breaks the shared pure C# core with Godot .NET (ADR 0001, ADR 0004); no measured defect to justify the cost |
| Full rewrite to C++ | Same rewrite cost plus memory-safety risk when parsing SCO files with preserved unknown bytes |
| Premature local native module | Adds a second build and evidence-consistency boundary before any hot path exists |

## Consequences

- Performance claims require measurement on the real artifact, not language
  intuition; language substitution is treated as a reversible local boundary
  rather than a foundation change.
