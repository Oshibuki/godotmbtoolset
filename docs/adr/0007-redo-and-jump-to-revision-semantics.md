# ADR 0007: redo and jump-to-revision history semantics

- Status: accepted
- Date: 2026-12-29
- Related: [Godot editor usability backlog](../specs/godot-gui-usability-backlog.md) tickets
  #36 (decision), #37 (history navigation), #35 (change list)

## Context

The Godot map editor usability backlog asks for Undo **and redo-style** history
navigation plus a history panel that shows which operation is being undone or
redone, and a change list per revision. MapCore today already records a monotonic
journal: every commit appends one `JournalEntry` with a strictly increasing
revision, a `BeforeHash`/`AfterHash` pair, the `Moves` it applied, and an
optional `UndoOf` target. Undo is itself a new commit that reverts content to the
undone revision's `Before` state and records `UndoOf = target`; the undo stack is
recomputed on load by popping entries that carry `UndoOf`.

That model has no redo. A naive redo that rewinds the revision number would
break monotonicity and content-hash consistency, and would invalidate the journal
replay contract that the recovery/undo tests already rely on. The decision in
this ADR is therefore about how to add redo and revision inspection **without**
changing the invariants MapCore already guarantees.

## Decision

### Redo is a new commit, never a rewind

Redo re-applies the moves of the most recently undone entry as a **new**
`JournalEntry` with a fresh, monotonic revision and a fresh content hash. It
does not decrement the revision, does not remove or rewrite any existing entry,
and does not alter any earlier `BeforeHash`/`AfterHash` chain. The redone entry
records `RedoOf = target` (the revision it re-applies), mirroring how undo
records `UndoOf`.

Undo and redo therefore remain symmetric, append-only operations:

- Undo revision N: append entry U with `UndoOf = N`, content reverts to N's
  `Before` state, revision becomes `N+1`.
- Redo after U: append entry R with `RedoOf = N`, content reverts to N's
  `After` state (re-applying N's `Moves`), revision becomes `N+2`.

A redo is only offered when the current head is exactly an undo entry whose
`UndoOf` target is still the immediate undone revision; any intervening commit
clears the redo opportunity (classic undo/redo stack semantics, expressed in the
journal rather than in a UI cache).

### Jump-to-revision is a bounded read, never a mutation

"Jump to revision" in the history panel means *inspect* a past revision's
snapshot and change list. It is served by a bounded, revision-aware read that
replays the journal forward from the last savepoint (or from the initial scene)
up to the requested revision and returns that revision's snapshot, content hash,
and per-revision change list. It never mutates the journal, never moves the
canonical head, and never changes the current `revision`/`content_hash` the
editor treats as authoritative. The camera/selection may follow the inspected
revision for review, but the editor's committed state pointer does not move.

### Invariants preserved

- Revisions stay strictly monotonic; no entry is ever removed or rewritten.
- Content hashes stay consistent: every entry's `AfterHash` equals the snapshot
  produced by applying its `Moves` to its `BeforeHash` snapshot.
- The existing journal replay contract (including the out-of-order-undo
  rejection and the broken-chain rejection in `MapProject.Load`) is unchanged;
  redo entries are validated exactly like commit entries, with an extra
  `RedoOf` target check.
- A preview, canceled drag, rejected proposal, or jump-to-revision never mutates
  the project.

### Stale and conflict rules

- Redo and jump reads take `expected_revision`; a mismatch raises
  `stale_revision` exactly like every other bounded read.
- A redo requested against a head that is not a fresh undo entry, or whose undo
  target was already redone or superseded, is rejected with `invalid_operation`
  and leaves state untouched.
- An undo requested when the undo stack is empty is rejected with
  `invalid_operation` ("Nothing to undo."), as today.

### Savepoint interaction

- Savepoints are independent checkpoints owned by a transaction; redo/jump do
  not create, move, or delete savepoints.
- A savepoint taken after an undo captures the post-undo content; a later redo
  does not invalidate that savepoint, but restoring it returns to the post-undo
  state, not the pre-undo state. Savepoint restore/rollback semantics from
  `MapProject` are unchanged.

### MCP exposure

- Redo is exposed as a bounded session tool (`redo`) mirroring `undo`, requiring
  `session_id` and `expected_revision`, and returning the new snapshot plus the
  redone entry identity. Jump-to-revision is exposed as a bounded read tool
  (`history` / `read_revision`) returning the selected revision's snapshot and
  change list, never mutating. The change-list read is shared with the
  pending-change/revision-diff ticket.

## Consequences

- History navigation keeps the append-only journal; no rewrite, no GC, no
  revision rewind. This is the cheapest way to keep content-hash consistency and
  the replay contract intact.
- The undo/redo stack is derived from the journal on load, so process reopen and
  interrupted-work replay exercise the same state the UI sees; no in-memory-only
  redo cache is trusted.
- Jump-to-revision is read-only, so it cannot be mistaken for a state change and
  cannot claim G3-G5 credit; it only supports review.
- Redo entries add one journal field (`RedoOf`) and one validation branch; the
  existing single-Prop move contract and staged-export guard are unaffected.

## Rejected alternatives

### Rewind the revision number on undo/redo

Rejected because it breaks monotonic revisions, invalidates content hashes of
later entries, and breaks the replay/recovery tests; the journal would need
rewrite/GC, which the ownership boundary forbids.

### Keep redo in a UI-only cache

Rejected because the spec requires process-reopen and interrupted-work replay to
exercise real MapCore state; a UI cache would diverge from canonical state and
could not be trusted after restart.

### Treat jump-to-revision as a restore/rollback

Rejected because restore/rollback are destructive savepoint operations; using
them for inspection would let a review view silently move the canonical head.
Jump stays a bounded read.

## Verification required before implementation claims this contract

- Journal replay exercises commit, undo, redo, and a redo-then-undo cycle with
  monotonic revisions and consistent hashes; a redone entry validates like a
  commit.
- Process-reopen replay rebuilds the undo/redo stack from the journal alone.
- Jump-to-revision returns the exact recorded snapshot/hash for a past revision
  and rejects a stale `expected_revision`; it never mutates the journal.
- Staged export reparse still passes after a redo cycle; the source SCO hash is
  unchanged and no G3-G5 credit is claimed.

> AI生成
