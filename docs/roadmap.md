# Roadmap to a playable Battle map

The first playable milestone is G4 for a multiplayer Battle map that an agent
edits through MCP and Warband loads from a staged export. The
[product scope](product-scope.md) defines the acceptance gates, and the
[architecture overview](design/architecture.md) shows how the capability layer
feeds canonical state and staged exports.

## Current position

| Area | Evidence and remaining work |
| --- | --- |
| Native SCO | All 20 stock multiplayer scenes round-trip byte for byte without edits. [Batch evidence](evidence/sco-native-multiplayer-batch.json) |
| Headless editing | MapCore supports prop moves, savepoints, recovery and persistent undo. MCP exposes editing and staged export. [MapCore](design/map-core.md) · [MCP export](design/mcp-export.md) |
| G1 | The staged Native revision 1 export passed reparse and hash checks. Its AI mesh is stale. [Export evidence](evidence/mcp-export.json) |
| G2 | PASS for edited export run `a73e04d4…`: the isolated no-steam WSE2 client mounted the verified staged bytes read-only and recorded the expected Battle map load plus a reviewed post-load view. [G2 evidence](evidence/g2-staged-battle-load.json) |
| G3 | PASS for staged no-steam WSE2 export run `797f6f61…`, revision 1: strict replay accepted the human observer's team 1 (Swadia player, `shot_spawn.png`) and team 2 (opposing bot on distant hillside, `shot_advance4.png`) observations. G2 for this specific export remains NOT VERIFIED; the separate G2 PASS is for an earlier export. [G3 evidence](evidence/g3-battle-and-both-teams.json) |
| G4 through G5 | G4 human playtesting **PASS** for staged export run `f0bc6094` (revision 1, G1 PASS): the isolated no-steam WSE2 client loaded `multi_scene_1` in `multiplayer_bt` mode, and the operator checked both-team spawns (player vs bot), infantry and cavalry routes, terrain/collision and 32-slot bot fill with no blocking defects; strict spawn replay valid. G4 dedicated-server prerequisite verified for both 32-bit and x64 WSE2 dedicated servers under isolated Wine 11.0: loopback UDP 7240 bound (`0100007F:1C48`), map loaded, replay passed. G5 release **PASS**: original Steam DLLs installed, standard Wine captured native (process observed, launcher exit 0) and wse2 (window observed, 398 engine lines) client profiles; human operator `oshibuki` completed a 3-minute multiplayer_bt Battle on `scn_multi_scene_1` with both-team spawns, infantry/cavalry routes, terrain/collision, 32-slot bot fill and no blocking defects; DLLs restored to no-steam. [G4 evidence](evidence/g4-human-playtesting.json) · [Human checklist](evidence/human-acceptance/g4-human-acceptance-f0bc6094-4c7dcc0c.md) · [Stock probe](evidence/wine-no-steam-probe.json) · [Dedicated capture](evidence/wine-dedicated-capture.json) · [G5 captures](evidence/g5-steam-captures.json). |
| Standard Wine replay | Synthetic records for all four profiles passed offline checks; live dedicated captures for both architectures pass replay. [Replay evidence](evidence/wine-acceptance-replay.json) · [Dedicated capture](evidence/wine-dedicated-capture.json) |
| Godot editor | A [real Native map GUI prototype](design/godot-map-gui.md) renders the SCO terrain heightfield, 624 objects and resolved real BRF meshes with DDS diffuse textures, selects an object, commits a preview move, undoes it and validates a staged export through MapCore over MCP. [GUI evidence](evidence/godot-map-gui.json) · The production EditorPlugin addon (`tools/godot-map/project/addons/godot_mb_toolset`) now docks that projection/inspector/export UI inside Godot 4.5.1 and drives the real edit → preview → commit → staged export → undo loop; [plugin acceptance](evidence/m1-plugin-acceptance.json) and [coordinate golden verification](evidence/m1-coordinate-mapping.json) record automated M1 evidence, with the M1 human checklist pending operator sign-off. Community adapter integration, normal-map/shader/animation fidelity and remaining backlog slices are pending. [Bridge design](design/community-godot-mcp-adapter.md) · [Visual evidence](evidence/grouped-visual-evidence.json) |
| S1 read-only capability | Done. `inspect`, `catalog`, `decode_terrain`, `lookup_terrain_code`, `height_baseline`, `probe`, `route_check`, and `risk_report` replay over all 20 Native scenes with no exported byte change; preview-only and missing-source cases stay explicit. [Read-only replay evidence](evidence/sco-native-multiplayer-read-replay.json) |
| S2 capability | Done. Placement resolver and bounded Edit request operations (#71), plus compatible-grid terrain elevation/material/leveling brushes (#72) inside MapCore transactions with expected revision, savepoints, durable journal, LIFO undo, preserved RLE structure, byte-identical unedited round trip, and export block for risky unknown-byte edits. |
| S3 capability | Done at the offline advisory layer. Deterministic terrain-code height baseline with explicit confirmation (#74), transactional AI mesh vertex/edge/face editing with stale marking and unknown-byte export block (#75), and offline advisory route findings keyed to revision and stable object IDs (#76). Advisory results never enter canonical SCO state or claim G2-G5 credit. |
| Production milestones | Defined in [Production milestones](#production-milestones): M1 Linux production editor loop and M2 Windows portable release. M1 automated evidence is recorded; the M1 human checklist and M2 remain **pending**; G1–G5 stay closed and are not reopened. |

Agent clarification now uses a [persistent question inbox](design/agent-clarification.md).
An agent can ask, yield, and read an answer while retaining its scene connection;
the editor answers through a separate question-only connection. Answers do not
approve edits. The agent host schedules resumption. Automated MCP concurrency,
GUI response, and unchanged scene revision/hash checks pass; this adds no G-gate
or M1 human acceptance credit.

New users can [create, continue, or fork a map prototype](getting-started.md).
A fork preserves committed geometry and history, uses a new brief, and excludes
the parent question inbox and exports. The launcher generates project-specific
agent configuration and a task brief. Real create/fork/reopen and Godot workspace
checks pass; agent scheduling and requested human approval stay in the host.

## Production milestones

Decision recorded on ticket [#88](https://github.com/Oshibuki/godotmbtoolset/issues/88)
「生产化阶段的完成谓词与下一里程碑」. Production milestones replace the vague
"production phase" with falsifiable predicates. They are not new G gates:
G1–G5 stay closed, and milestone status is derived only from committed
evidence, never from UI state or logs.

| Milestone | Falsifiable completion predicate | Evidence | State |
| --- | --- | --- | --- |
| M1 — Linux production editor loop | Production Godot Editor plugin (EditorPlugin dock: projection, inspector, export) loads under Godot 4.5.1 + .NET 8 and completes one real edit → preview → commit → staged export; native coordinate, rotation and unit mapping verified against a golden sample in-engine and captured as tests. | `tools/check.sh --fast/--native/--godot` pass; an M1 acceptance script produces replayable evidence JSON (extending `tools/godot-map/accept.py` or a new checker) with tamper rejection; a human checklist records plugin load, dock availability and the edit-export loop in a real Godot window; roadmap/todo/product-scope/README synced in the same delivery. Automated evidence: [coordinate golden](evidence/m1-coordinate-mapping.json) · [plugin acceptance](evidence/m1-plugin-acceptance.json). | Automated evidence recorded; human checklist pending operator sign-off (next milestone) |
| M2 — Windows portable release | Portable Windows package starts on a real Windows host and completes the same edit-to-export loop. | Windows operator checklist and evidence record; automated portions replayed; unexecuted platform items explicitly recorded NOT VERIFIED. | Pending (after M1; #94 waits on #93) |

Sequence and judgment:

- **M1 is the next deliverable.** Coordinate/rotation mapping verification
  (#92) starts in parallel with the production plugin shape decision (#93);
  plugin implementation starts after #93 settles.
- Document reconciliation (#89) and the issue #4 Wine closeout (#91) may run
  in parallel at any time and do not block M1.
- Windows packaging (#94) follows M1; design may start after #93, but not
  implementation before M1.
- The executing session produces automated evidence and replay verification;
  the operator signs human checklist items. Milestone status changes only
  through evidence records.
- M1 implementation was delivered through spec [#95](https://github.com/Oshibuki/godotmbtoolset/issues/95)
  and tickets [#96](https://github.com/Oshibuki/godotmbtoolset/issues/96)–[#98](https://github.com/Oshibuki/godotmbtoolset/issues/98):
  automated evidence is recorded, and M1 stays open pending the operator's
  human checklist signature.

## Proposed sequence

| Step | Depends on | Completion evidence | State |
| --- | --- | --- | --- |
| 1. Repair the standard Wine launch contract | Existing four-profile capture | An offline check at the shell entry point verifies the private home and prefix, explicit Wine executable and isolation arguments. The former launcher supplied `/home/test` while the driver expected `/probe-home` and the cleared environment lacked `WINE`; `addb4dd` repairs this. A real positive capture in the standard format remains tracked by [issue #4](https://github.com/Oshibuki/godotmbtoolset/issues/4). [Wine startup issue](https://github.com/Oshibuki/godotmbtoolset/issues/3) | Done for offline contract |
| 2. Prepare an isolated run from a verified staged export | Existing G1 reparse and the no-steam WSE2 launcher | Verify the selected export and expose its SCO read-only at the intended scene path. Check the mounted file against the verified staged hash. Reject a wrong project or revision, changed bytes and stock-file substitution before launch. | Done ([#18](https://github.com/Oshibuki/godotmbtoolset/issues/18)) |
| 3. Collect G2 on the exported scene | Step 2 and an authorized isolated run | Tie the project, export run ID, scene revision, staged SCO hash and tested profile to runtime evidence showing that Warband loaded the intended scene. Verify that the installation and source module remain intact. | Done: G2 PASS ([#20](https://github.com/Oshibuki/godotmbtoolset/issues/20)) |
| 4. Verify G3 and record G4 | G2 and authorized playtesting | Independent in-world observations of both teams established G3 for the staged no-steam export run. G4 human playtesting passed on staged export run `f0bc6094`: both-team spawns, routes, terrain and collision checks recorded with no blocking defects. [G3 evidence](evidence/g3-battle-and-both-teams.json) · [Both-team spawn issue](https://github.com/Oshibuki/godotmbtoolset/issues/9) · [Human checklist](design/human-acceptance-checklist.md) | G3 PASS; G4 PASS |
| 5. Verify G5 | G4 evidence and release playtesting | G5 **PASS**: original Steam DLLs, standard Wine captures (native + wse2), human operator completed 3-minute multiplayer_bt Battle with no blocking defects. [G5 captures](evidence/g5-steam-captures.json) | G5 PASS |
| 6. Production milestone M1 | Coordinate mapping verification ([#92](https://github.com/Oshibuki/godotmbtoolset/issues/92)), plugin shape decision ([#93](https://github.com/Oshibuki/godotmbtoolset/issues/93)) | Godot 4.5.1 + .NET 8 production EditorPlugin completes the real edit → preview → commit → staged export loop with engine-verified mapping and replayable evidence. See [Production milestones](#production-milestones). | Automated evidence recorded ([coordinate golden](evidence/m1-coordinate-mapping.json), [plugin acceptance](evidence/m1-plugin-acceptance.json)); human checklist pending |
| 7. Production milestone M2 | M1 and #93 | Portable Windows package completes the same loop on a real Windows host, with unexecuted platform items recorded NOT VERIFIED. See [Production milestones](#production-milestones). | Pending |

The standard Wine launch offline contract is repaired; a real positive capture
in the standard format remains open. Check the recorded inputs against
independent expected values when the replay lacks the original files.
[Wine evidence replay issue](https://github.com/Oshibuki/godotmbtoolset/issues/4)

The Godot editor track can proceed independently. The
[GUI prototype](design/godot-map-gui.md) now projects one real Native scene,
selects objects and moves a prop through MapCore over MCP. The prioritized
usability feature pool is specified in the
[Godot editor usability backlog](specs/godot-gui-usability-backlog.md) and
mirrored in the project checklist. Story counts are P0 22/22, P1 16/16 and P2 8/9
(wayfinder #90 reconciliation); implemented slices include Chinese UI with language toggle (#52), AI sidebar with edit plan,
full-axis diff ghosts, stale revision guard and history trace (#53), camera
presets/bookmarks/screenshot export (#43), multi-select/batch transform (#44),
duplicate/delete/array placement (#45), savepoint browser (#46), command
palette/shortcuts (#47), export-entry test launcher (#49), evidence dashboard
(#50), error translation/onboarding (#51), Entry/Passage/AI mesh overlays
(#58), connectivity/route/advisory findings (#55), layout plan generator (#56),
comparison views (#57), test/performance panel (#59), local HTTP adapter
(#60), object inspector expansion (#70), terrain brush workflow (#72) and the
production Godot Editor plugin (#97; M1 human checklist sign-off pending).
Remaining: portable Windows packaging (P2) and M1 human sign-off. Still verify
coordinate and rotation mapping against the production adapter and discover
module and BRF resources; the prototype now projects the SCO terrain
heightfield, real object markers and resolved real BRF meshes with DDS diffuse
textures plus explicit placeholders for unresolved resources; production asset
fidelity and engine-verified mapping remain pending.
[Adapter ADR](adr/0002-community-godot-mcp-adapter.md) · [Dependency ADR](adr/0004-primary-community-godot-mcp-dependency.md)

## Parallel capability track: borrowing oh-my-scene semantics

[ADR 0005](adr/0005-borrow-oh-my-scene-capabilities.md) admits domain
semantics from `oh-my-scene` v0.1.4 as independently implemented C# modules;
[ADR 0006](adr/0006-keep-csharp-map-core.md) keeps the C# core and gates any
native compute on measured P2 hotspots. This track builds offline capability
and grants **no G1–G5 credit**. It does not replace the live Warband run and
can advance while G5 release playtesting remains pending.

| Phase | Scope | Completion predicate | Gate impact |
| --- | --- | --- | --- |
| S0 | Import [Warband map-making notes](design/warband-map-making-notes.md), [borrowing plan](design/oh-my-scene-borrowing.md), ADR 0005/0006, and the architecture overview | Documents committed; no code or G-state change | None |
| S1 | Read-only queries, height probing, terrain-code decoding, offline risk findings | Replays on all 20 Native scenes; `preview_only` and missing-source cases explicit; no exported byte changes | None |
| S2 | Placement resolver, bounded Edit request operations, terrain and material brushes | All edits use revision, journal, savepoints, and undo; unedited round trip stays byte-identical; risky unknown-byte edits blocked | Preserves G1 |
| S3 | Deterministic height generation, navmesh editing and route checks, estimated nature layer | Deterministic numeric baseline, explicit terrain-code confirmation, advisory layers isolated from canonical state | Advisory only; G2–G5 unchanged |

## Confirmed decisions for the first specification

1. **Scope.** End the first specification at G2 for one staged
   Native Battle export. G3 and G4 remain steps toward the first milestone.
2. **Sample.** Use the existing pinned Native scene and one bounded prop
   move selected away from spawns and main travel routes. Preserve and report
   the stale AI mesh warning. Reserve route and collision assessment for G4.
3. **Testing boundary.** Use the public MCP export and validation
   commands and the isolated launcher entry point. Offline tests cover a valid
   export, wrong project or revision, changed SCO and stock-file substitution.
   G2 requires a live load with a record tied to the verified export.

4. **First runtime profile.** Start with the isolated no-steam WSE2 client
   using the recorded Proton and wined3d software rendering path. This is the
   profile with a recorded stock Battle startup. Record the tested runtime
   and DLL identities. The standard Wine launcher and its replay remain
   separate work. G5 captures complete with original Steam DLLs; human
   Battle and balance assessment remain pending.
5. **G2 load evidence.** Verify the mounted SCO against the staged export
   before launch. In the same run, record the expected Battle map and mode
   from the engine log and capture an in-game view that shows the edited prop
   at its expected position. A process, a port binding or a map-start log
   alone leaves G2 pending. Both-team spawn
   evidence belongs to G3.

## Inputs for to-spec

An agent can export a verified edit, while the existing runtime probe opens
the installed stock scene. The proposed workflow lets the operator select a
verified staged export and lets a reviewer establish which scene revision and
SCO bytes the game loaded. The users are the map-editing agent, playtest
operator and evidence reviewer.

Use the existing staging verification and Wine replay tests as prior art.
The specification should define observable success and rejection conditions
at the two public entry points. A reparse, matching staged hash or process
observation alone leaves G2 pending. The live record must identify the intended
loaded scene. Use the confirmed profile and evidence criteria above as the
acceptance criteria for the first specification.

> AI生成
