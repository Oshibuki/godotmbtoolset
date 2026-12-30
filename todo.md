# Figure-it-out checklist

## Phase A: Frame
- Ground first, then commit.
- State the definition of done as a falsifiable predicate.
- Quantify scope, blockers, and rigor.

## Phase B: Design the workflow
- Decompose into atomic, independently-landable units.
- Sequence riskiest-unknown-first.
- Build the verification harness before the work, with the baseline captured from the pre-change state.
- Decide what fans out and give each worker its own worktree or branch.
- Write the designed phase list down.

## Phase C: Run the loop
- State the hypothesis for each unit.
- Make the smallest change.
- Measure against the predicate on the real artifact.
- Keep it if it advanced and revert it if it did not.
- Verify each unit before starting the next.

## Phase D: Keep the audit trail
- Log the run via the show-me-your-work skill.
- Keep the trail and diff readable for a reviewer.

## Phase E: Verify and hand back
- Check the whole against the Phase A predicate on the real product.
- Encode recurring corrections as a gate, lint rule, check, or script.
- Report what is verified and what remains open.

## Concrete units for this repository
1. Verify the public repository and main ruleset.
2. Capture the local tool and platform baseline.
3. Fetch candidate metadata and immutable refs.
4. Build a rerunnable metadata and hash probe.
5. Run local offline checks and record missing environments as NOT VERIFIED.
6. Update the candidate evaluation matrix and follow-up ADR only when evidence supports a choice.
7. Recheck the real files, GitHub state, and git diff.

## Session pickup and compatibility run

- [x] Read the handoff and project documents. Reuse the existing baseline and probe.
- [x] Remove GitHub CLI dependencies from project rules and tooling.
- [x] Verify pinned dependencies and runtime isolation.
- [x] Run each available bridge with one fixture and capture observations.
- [x] Record the matrix, remaining gates, and rerun instructions.

## Linux fixture follow-up

- [x] Locate the prior trail. Reconstruct operational state. Diff done vs pending.
- [x] Route the remaining work to the matching playbook and pick the verdict.
- [x] Trace the affected subsystem.
- [x] Use architect for the shape. Keep numbered tool responses as the replay format.
- [x] Blocking first steps. Locate the missing client and the three saved runs.
- [x] Independent workstreams. Separate offline response checks from live transport and export.
- [x] Shared mutable state. Each run owns a new directory and loopback namespace.
- [x] Smallest safe decomposition. One checker owner. Keep runner and fixture changes together.
- [x] Delegate code-writing for response checks. Replay and corrupt saved responses.
- [x] Verify on the matching surface. Exercise readiness, extension and direct calls.
- [x] Export the fixture and drive the desktop executable in isolation.
- [x] Verify the inherited claims against the original goal on the real artifact.
- [x] Update observations and handoff. Leave the existing branch and uncommitted work intact.

## Unsaved projection and standalone release checks

- [x] Locate the prior trail. Reconstruct operational state. Diff done vs pending.
- [x] Route the remaining work to the matching playbook and pick the verdict.
- [x] Trace the affected subsystem. Use architect for the shape.
- [x] Blocking first steps. Read the saved runs and check the pinned cache.
- [x] Independent workstreams. Keep editor recovery separate from desktop exports.
- [x] Shared mutable state. Each process gets a private project and namespace.
- [x] Smallest safe decomposition. One owner per runner and its replay checks.
- [x] Delegate code-writing for the two desktop profiles and the Ivan runtime probe.
- [x] Verify on the matching surface. Capture an unsaved move, a disconnect,
      a headless control and the restarted editor for each bridge.
- [x] Verify the inherited claims against the original goal on the real artifact.
- [x] Replay positive and negative cases. Update the evidence and handoff.

## Pure C# transaction boundary

- [x] Model canonical content, revision, projection, journal, commit, interruption, and undo in an engine-independent fixture.
- [x] Run the fixture in a separate Bubblewrap namespace with the pinned SDK.
- [x] Replay the event sequence and reject a tampered content position.
- [x] Record the result and its boundary with the formal map core in the design and evidence files.

## Grouped visual evidence

- [x] Define the evidence-group schema and the stale or occluded failure predicates.
- [x] Capture an overview, team spawn, and route view from an isolated Godot scene.
- [x] Prove target visibility and wall occlusion from both metadata and rendered pixels.
- [x] Replay positive evidence and reject stale revision, missing IDs, and occlusion tampering.
- [x] Update the design, README, evidence record, and handoff with the measured result.

## Native and WSE2 Wine acceptance

See the [roadmap](docs/roadmap.md) for the ordered work and decisions before
the next specification.

### Phase A and B
- [x] Restore the missing handoff from the latest T3 checkpoint and record the Wine acceptance plan.
- [x] Verify the local Wine runtime, read-only game assets, and existing runner boundary.
- [x] Define and implement a manifest that distinguishes process launch, map-load logs, server bind, and Battle spawn evidence.
- [x] Read the handoff and confirm the local Steam, Wine, and isolation constraints.
- [x] State the falsifiable G1 to G5 predicate and keep Windows guest paths out of the plan.
- [x] Choose one rerunnable Wine runner with read-only game input and private per-run output.
- [x] Define the run manifest and evidence schema before launching Warband.
- [x] Record the isolated Wine acceptance decision in ADR 0003 and separate environment probes from G1 to G5 gates.

### Phase C
- [ ] Verify Wine can start the native executable in a private prefix and capture a real process window.
- [x] Verify the WSE2 launcher or WSE2 executable in a private prefix and record the selected path.
- [x] Verify the standard launcher's prefix environment and Wine executable in an offline test.
- [ ] Start the isolated 32-bit and x64 WSE2 dedicated servers and record each bind, module, and log state.
- [x] Drive a Battle client through module selection, scene load, and both-team spawn evidence.
- [x] Run synthetic positive and tamper-negative replay checks for the four standard Wine profiles.
- [ ] Replay a real positive capture in the standard Wine format and verify its expected inputs.

### Phase D and E
- [ ] Update the design, README, evidence record, and handoff with measured Wine results.
- [x] G5 release verification: original Steam DLLs, standard Wine captures (native + wse2), human operator completed 3-minute multiplayer_bt Battle on `scn_multi_scene_1` with both-team spawns, infantry/cavalry routes, terrain/collision, 32-slot bot fill and no blocking defects. [G5 captures](docs/evidence/g5-steam-captures.json)

## Production milestones M1–M2 (ticket #88)

Decision: [issue #88](https://github.com/Oshibuki/godotmbtoolset/issues/88), recorded in
[roadmap](docs/roadmap.md#production-milestones). Production completion = M1 + M2;
no new G gates, G1–G5 stay closed, status derives only from evidence.

- [x] Decide production Godot Editor plugin shape and boundary (#93, decided in M1 spec #95: docked `@tool` EditorPlugin addon over the existing MapCore MCP seam, community adapter remains debug-only).
- [x] Verify engine-level coordinate/rotation/unit mapping with a golden sample and tests (#92, #96): [golden sample](tools/godot-map/golden/coordinate_mapping_golden.json) · [evidence](docs/evidence/m1-coordinate-mapping.json).
- [x] Build the production Godot Editor plugin (EditorPlugin dock: projection, inspector, export) (#97): `tools/godot-map/project/addons/godot_mb_toolset/`.
- [ ] Run M1 acceptance: automated evidence recorded ([coordinate golden](docs/evidence/m1-coordinate-mapping.json), [plugin acceptance](docs/evidence/m1-plugin-acceptance.json)); replayable with tamper rejection and `check.sh --fast` PASS; remaining: operator human checklist signature for the real Godot window before M1 PASS.
- [x] Record M1 automated evidence through a real Godot 4.5.1 editor under xvfb with the plugin missing negative case rejected (#98).
- [ ] Design Windows portable packaging (#94, after #93).
- [ ] Run M2 acceptance on a real Windows host; record evidence and any NOT VERIFIED items.

## Isolated no-steam WSE2 probe

- [x] Run the no-steam WSE2 client in an isolated bwrap/Xvfb/Proton 8.0 environment with a private prefix.
- [x] Record executable, scene, wrapper, Proton, runtime, and config hashes in the run manifest.
- [x] Reach `Starting map multi_scene_1 in mode multiplayer_bt` and observe UDP 7240 binding under wined3d software rendering.
- [x] Replay the manifest from the host and keep all G1-G5 gates NOT VERIFIED.
- [x] Update the design record, README, and evidence summary with the probe boundary.
- [x] Record in-world observations of both teams on the no-steam WSE2 client for G3.
- [ ] Verify the Native client and both dedicated-server profiles.

## Battle spawn reviews

- [x] Require a matching game process and reject recorded launch errors in strict replay.
- [x] Check planned actions, Battle start, screenshot times, and duplicate observations.
- [x] Verify both replay modes with synthetic evidence and require empty output on rejection.
- [x] Collect in-world observations of both teams on one captured scene revision.

## SCO golden-sample byte layout

- [x] Record the Native `scn_multi_scene_1.sco` size and SHA-256 without committing game bytes.
- [x] Document the observed header, mission objects, entry points, AI mesh, and terrain/RLE byte layout.
- [x] Implement a pure C# parser/serializer that preserves unknown fields and RLE splits.
- [x] Prove an unedited parse-and-write is byte-identical in an isolated pinned-SDK run.
- [x] Replay the evidence summary, check hashes, and reject a tampered output byte.
- [x] Record coordinate/rotation observations, open verification items, and reproducible commands.

## Native multiplayer SCO batch round trip

- [x] Identify the 20 Native multiplayer scene files from the local module data and files.
- [x] Run the isolated pure C# parse/serialize round trip across all 20 scenes and record hashes, sizes, versions, sections, and byte-identical results.
- [x] Confirm the golden sample remains byte-identical and no parser/serializer changes were required.
- [x] Add batch replay validation and reject tampered summary, hash, size, section, and roundtrip-byte cases.
- [x] Commit the structure summary, reproducible commands, and update the design record, README, and todo.

## Headless map core

- [x] Persist stable scene object IDs, prop moves, savepoints, revisions, and LIFO undo.
- [x] Replay interrupted and conflicting edits on a read-only Native scene.
- [x] Verify exact byte restoration and block serialization of risky edits.
- [x] Expose the core through domain MCP tools and reparse an isolated staging export.

## Headless MCP and export

- [x] Verify session ownership, stale revisions, interrupted publication, and LIFO undo over stdio.
- [x] Reparse the revision 1 Native export and check its structure, content, and file hash for G1.
- [x] Reject changed files, invalid manifests, and runs from another project or revision.
- [x] Replace the full-object `read` dump with bounded read tools (limit, region, kind, or stable-ID filters) and revision-keyed incremental deltas, per the [tool contract](docs/design/mcp-export.md#tool-contract).
- [x] Verify the staged export that Warband will load and carry its identity into the runtime record.
- [x] Load the verified export in Warband for G2.
- [x] Verify that both teams spawn in Battle on the exported map for G3.

## S1 read-only spatial capabilities

- [x] Establish one shared read-only MCP dispatch seam with scene inspection and resource catalog (#24).
- [x] Decode a Terrain code and report grid compatibility (#25).
- [x] Probe ground, water, nav, and model surfaces with availability and missing-source reporting (#26).
- [x] Emit an offline advisory Risk finding report (#27).
- [x] Replay the read-only tool set over all 20 Native scenes with tamper-negative evidence (#28).
- [x] Record the 20-scene read-only replay baseline with tamper-negative evidence (docs/evidence/sco-native-multiplayer-read-replay.json).

## S2/S3 capability track

- [x] Place placement resolver and bounded Edit request operations inside MapCore transactions (#71).
- [x] Add compatible-grid terrain elevation/material/leveling brushes with grid guard, preview, savepoint rollback and RLE preservation (#72).
- [x] Add deterministic advisory terrain-code height baseline with explicit confirmation and canonical-state isolation (#74).
- [x] Add transactional AI mesh vertex/edge/face editing with LIFO undo, stale marking and unknown-byte export block (#75).
- [x] Add offline advisory route checks keyed to revision and stable object IDs, including blocked_entry, outside_bounds and unreachable_spawn (#76).
- [x] Complete the G4 human playtesting staged-export Battle checklist (#73): staged export `f0bc6094` (revision 1) played live in the isolated no-steam WSE2 client; team A (player) and team B (bot) spawns, infantry/cavalry routes, terrain/collision and 32-slot bot fill all checked with no blocking defects. [Human checklist](docs/evidence/human-acceptance/g4-human-acceptance-f0bc6094-4c7dcc0c.md) · [G4 evidence](docs/evidence/g4-human-playtesting.json)

## Godot map GUI prototype

- [x] Project all 624 real Native scene objects into a visible Godot 3D map interface through bounded MCP pages.
- [x] Select objects with click/keyboard controls and display stable ID, kind and native coordinates.
- [x] Drive preview-to-commit prop moves, undo and validated staged export through MapCore over MCP.
- [x] Capture a real rendered GUI frame and record replayable evidence with source hash and gate boundaries.
- [x] Project the SCO terrain heightfield and BRF models/diffuse textures (integrated on `main` via merge `7febe0b`).
- [x] Verify the coordinate rotation/unit mapping against the Godot golden sample and record replayable evidence (#96).
- [ ] Connect the replaceable Godot MCP adapter (IvanMurzak bridge remains outside the M1 edit path).

## Godot editor usability backlog (P0–P2)

Specification: [Godot map editor usability backlog](docs/specs/godot-gui-usability-backlog.md) · [Issue #29](https://github.com/Oshibuki/godotmbtoolset/issues/29).
This is a prioritized feature pool, not an implementation claim. Check an item
only after its slice is implemented, verified through the real MapCore/MCP seam
and documented. P0 makes the map readable and the main edit loop convenient;
P1 adds advanced authoring, history, AI assistance and evidence access; P2
extends into production editor, broader domain capabilities and platform work.
No item grants G3–G5 credit.

### P0: readable map and trustworthy core workflow

- [x] Project the SCO terrain heightfield with surface colors/materials into the derived Godot view (`b0f52bf`).
- [x] Resolve real BRF models and textures, with explicit diagnosable placeholders when resources are missing (`5fe29e8`).
- [x] Search and filter objects by name, stable ID, kind, Entry/Passage status and native region, with focus synchronization.
- [x] Add independent terrain/Prop/Plant/Entry/AI-mesh/entry-point layer toggles and a clickable top-down mini-map (`6eb5398`).
- [x] Add ground-plane Prop drag with 0.5/1/5-unit snapping and preview-only state until commit (`6b952ba`).
- [x] Show pending-change and revision change diffs with origin ghost, movement arrow, displacement and moved-ID list (`205149e`).
- [x] Add Undo/Redo-style history navigation and a revision history panel, with a separate domain decision for redo/jump semantics (`c9c3af4`, ADR 0007).
- [x] Add an export center with staged runs, paths, validation/manifest viewer, revalidate action and gate status (`9b72814`).
- [x] Add SCO import picker, recent private projects, saved-edit/savepoint resume and owner-lock conflict guidance (`6725078`, `5c8c02a`).
- [x] Add a preflight panel for export eligibility, AI-mesh stale, unknown-byte risk and clickable issue localization (`9a28e30`).

### P1: advanced authoring, AI workflow and evidence access

- [x] Expand the object inspector to show name, rotation, scale, native position and Entry/Passage fields via bounded revision-aware reads. (#70)
- [x] Add camera presets/bookmarks for overview, top-down, Team A/B and entry points. (#43)
- [x] Add screenshot export with optional HUD hiding and revision/camera metadata. (#43)
- [x] Add additive/marquee multi-select and batch transform preview/confirmation. (#44)
- [x] Add object duplicate/delete and line/array placement through MapCore transactions. (#45)
- [x] Add a savepoint browser for restore, rollback and discard. (#46)
- [x] Add a command palette and complete keyboard shortcuts for selection, focus, layers, undo, export and save. (#47)
- [x] Add Chinese UI, error messages and shortcut/workflow help while preserving domain terms. (#52)
- [x] Add an AI sidebar that turns natural language into a bounded operation plan, visual diff, explicit approve/edit/reject review, committed history trace and rejection without mutation. (#53)
- [x] Add an export-entry launch into the existing isolated Warband test flow and inspect G2 evidence without auto-promoting G3/G4. (#49)
- [x] Add a G1–G5 evidence dashboard with status, evidence links, unresolved reasons and human checklist items. (#50)
- [x] Translate domain errors into actionable guidance and provide built-in onboarding/help. (#51)

Wayfinder #90 reconciliation (2026-12-30): story 23 is done (#70, inspector shows
name/kind/stable ID, native position, rotation, scale, EntryNo and MenuEntryNo),
so P1 is 16/16 and P2 is 8/9 (only portable Windows packaging open). MapCore
structural add/remove is implemented at state/journal level
(`MapProject.AddObject/AddObjects/RemoveObject/DuplicateObject/DeleteObject`,
`SceneModel.ApplyObjects`, `SerializeObjects`) — no ScoFormat extension is
missing. The two gaps found during the #90 check are fixed and covered by
evidence: `DeleteObject` now removes under one writer lock (`39acc22`), and
`Serialize` switches to a validated full-object structural path for add/remove
states (`6688680`). `check.sh --godot` runs GUI acceptance with `--no-write` and
replays `docs/evidence/godot-map-gui.json`, leaving the worktree clean.

### P2: production editor, domain depth and platform

- [x] Build the production Godot Editor plugin with docked projection, inspector and export panel (#97; M1 automated evidence recorded in [m1-plugin-acceptance.json](docs/evidence/m1-plugin-acceptance.json), human checklist pending).
- [x] Add compatible-grid terrain elevation/material brush workflows with preview, validation and rollback (#72).
- [x] Add Entry/Passage and AI mesh editing overlays with canonical/advisory distinctions (#58).
- [x] Add connectivity/route findings, spatial risk findings and estimated nature layer advisories (#55).
- [x] Add deterministic layout-plan generation for spawns, routes and cover with preview and reviewed batch application (#56).
- [x] Add revision/export/stock-vs-edited comparison views (#57).
- [ ] Add portable Windows packaging, runtime/cache handling and cross-platform path compatibility.
- [x] Add a test/performance panel for object counts, frame timing, MCP round-trip timing and acceptance status (#59).
- [x] Add a local HTTP adapter layer exposing the same bounded domain tools to other local clients (#60).

> AI生成

> AI生成

## Agent clarification workflow (current session)

- [x] Trace the affected subsystem.
- [x] Architect the shape.
- [x] Blocking first steps. Gates run before fan-out.
- [x] Independent workstreams. n/a: one coupled MCP/backend/GUI workflow has one implementation owner.
- [x] Shared mutable state. Project lease owns a separate durable clarification inbox; scene state stays in MapCore.
- [x] Smallest safe decomposition. One worker owns the coupled change; parent reviews and runs acceptance.
- [x] Delegate code-writing to a subagent with a named data shape and success criteria.
- [x] Verify on the matching surface. `tools/check.sh --godot` passed, including native/MCP, coordinate, real GUI and EditorPlugin acceptance. Real HTTP POST, concurrent agent answer, inbox capacity/paging and scene hash invariance passed.
- [x] Rebase into small, ordered commits. n/a: deliver reviewable working-tree changes without changing existing branch history.
- [x] If the design is contested, interrogate before shipping. n/a: no contested design.
- [x] Run Opening a PR. n/a: local implementation requested.

> AI生成

## Rapid prototype workflow (current session)

- [x] Trace the affected subsystem. Startup always created a random project; direction changes had no separate brief or lineage.
- [x] Architect the shape. Continue, fork committed state with a new brief, or start fresh from source; never reset the parent in place.
- [x] Blocking first steps. Identify canonical project files and source/module resolution.
- [x] Independent workstreams. Backend/launcher/docs owner and GUI/smoke owner edit disjoint files.
- [x] Shared mutable state. Each prototype owns its canonical state, brief, questions and exports.
- [x] Smallest safe decomposition. Two owners coordinate the prepare command and snapshot prototype metadata.
- [x] Delegate code-writing with named launch metadata shape and behavioral acceptance.
- [x] Verify on the matching surface. Real launcher create/fork/reopen and 4 backend workflow tests passed; full `tools/check.sh --godot` passed with 74 compatibility tests and real GUI/plugin acceptance. Source/parent canonical bytes unchanged.
- [x] Review and report the supported Warband scope and agent host responsibilities in docs/getting-started.md and generated AGENT_BRIEF.md.

> AI生成
