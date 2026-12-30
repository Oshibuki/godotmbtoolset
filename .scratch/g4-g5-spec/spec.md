# Spec: G4/G5 milestone — three waves from G3 to release

- Status: ready-for-agent
- Date: 2026-12-30
- Depends on: D1-D5 decision points (complete)
- Tracker: GitHub Issues (pending gh auth; local copy in .scratch/g4-g5-spec/)

## Problem Statement

The project has completed G1-G3 acceptance gates and resolved all five decision points (D1-D5): the IvanMurzak Godot MCP adapter is implemented and coordinate/rotation mapping is verified, standard Wine wse2 capture succeeded, battle balance baseline thresholds are defined, and documentation is synced. The remaining work to reach the first playable milestone (G4) and the release milestone (G5) spans three parallel tracks: live Warband acceptance (dedicated server + human playtesting), Godot editor productionization (remaining P1/P2 slices), and the offline capability track (S2/S3). Without a unified spec, these tracks can drift, duplicate effort, or report UI progress as gate evidence.

## Solution

Execute three waves of work in dependency order:

**Wave 1 (parallel, no blocking)**: Verify the G4 dedicated server environment (32-bit and x64 WSE2 dedicated servers on loopback), complete the remaining P1 editor feature (object inspector expansion), and implement the S2 offline capability track (placement resolver + bounded Edit request operations). These are all AFK tasks that can run concurrently.

**Wave 2 (depends on Wave 1)**: Run G4 human playtesting on a staged export — a human playtester checks both spawns, infantry and cavalry routes, terrain and collision, and bots filling slots. Also implement S3 (deterministic height generation, navmesh editing, route checks). G4 human playtesting is HITL and cannot be automated.

**Wave 3 (depends on G4)**: Run G5 release acceptance — Native and WSE2 builds with original Steam DLLs, at least one human completes a Battle and evaluates balance against the temporary thresholds defined in the battle balance baseline. Also complete P2 production editor work (Godot Editor plugin, terrain brush, Windows packaging).

Every item stays behind the existing ownership boundary: MapCore is the only owner of canonical state, Godot is a derived projection, and no UI progress claims G3-G5 credit.

## User Stories

### Wave 1: G4 technical prerequisites, P1 completion, S2 capability

1. As a playtest operator, I want the isolated 32-bit WSE2 dedicated server to start, bind UDP 7240 on loopback, and load the intended map, so that G4 dedicated server evidence can be collected.
2. As a playtest operator, I want the isolated x64 WSE2 dedicated server to start, bind UDP 7240 on loopback, and load the intended map, so that G4 covers both dedicated server architectures.
3. As a playtest operator, I want each dedicated server run to record its executable hash, module, config, bind observation, and engine log in a replayable manifest, so that the evidence is auditable.
4. As a map author, I want the object inspector to show name, rotation, scale, native position, and Entry/Passage fields via bounded revision-aware reads, so that I can understand and edit all fields exposed by the domain core.
5. As a capability developer, I want the placement resolver to compute bounded Edit request operations (place, line, move, orient, duplicate, remove, entry, passage, reindex) inside one transaction with expected revision, savepoints, and undo, so that offline placement work feeds the same safe edit path.
6. As a capability developer, I want terrain and material brushes to write only where the SCO grid is compatible, so that incompatible grids block the write rather than corrupting the scene.

### Wave 2: G4 human playtesting, S3 capability

7. As a human playtester, I want to launch a staged export in the isolated no-steam WSE2 client and reach a Battle map load, so that I can verify the exported scene loads correctly.
8. As a human playtester, I want to check both team spawns in the world (not just menu or roster), so that G3 spawn evidence is confirmed for the staged export.
9. As a human playtester, I want to check infantry routes from both spawns to the fight area, so that route reachability is verified.
10. As a human playtester, I want to check cavalry routes from both spawns, so that mounted movement is verified.
11. As a human playtester, I want to check terrain and collision near spawns and along routes, so that playability is confirmed.
12. As a human playtester, I want bots to fill slots where supported, so that a full 32-slot Battle can be observed.
13. As a human playtester, I want blocking defects or anomalies recorded in the human acceptance checklist, so that issues are traceable.
14. As a capability developer, I want deterministic height generation to produce a numeric baseline with explicit terrain-code confirmation, so that terrain editing is grounded in verified data.
15. As a capability developer, I want navmesh editing inside a transaction, so that AI mesh changes are reversible and tracked.
16. As a capability developer, I want offline route checks as advisory findings keyed to revision and stable object IDs, so that connectivity problems are visible without claiming canonical truth.

### Wave 3: G5 release acceptance, P2 production editor

17. As a release tester, I want the Native build to complete a Battle under isolated Wine with original Steam DLLs, so that G5 Native release evidence is collected.
18. As a release tester, I want the WSE2 build to complete a Battle under isolated Wine with original Steam DLLs, so that G5 WSE2 release evidence is collected.
19. As a human playtester, I want to complete a full Battle and evaluate balance against the temporary thresholds (spawn center ratio 0.8-1.2, height variance <10, prop density ratio 0.3-3.0), so that G5 balance assessment is recorded.
20. As a map author, I want a production Godot Editor plugin with docked projection, inspector, and export panel, so that the workflow lives inside the editor I already use.
21. As a map author, I want compatible-grid terrain elevation and material brush workflows with preview, validation, and rollback, so that terrain changes are possible only where the SCO grid is compatible.
22. As a Windows user, I want a portable packaged app with clear runtime/cache requirements and path handling, so that the editor behaves consistently across supported desktop platforms.

## Implementation Decisions

- G4 dedicated server evidence uses the standard Wine profile capture (wine_acceptance.py) with the dedicated and dedicated_x64 profiles, generating server.ini and Native.txt automatically. The manifest records executable hash, scene hash, config hashes, UDP 7240 bind, and engine log.
- G4 human playtesting uses the existing isolated no-steam WSE2 runner (wine_no_steam.sh) with the staged export mounted read-only. The human acceptance checklist records spawn, route, terrain, collision, and bot observations separately from automated probe evidence.
- G5 release acceptance re-tests with original Steam DLLs. The no-steam DLL replacement is recorded but not used for G5. Both Native and WSE2 builds must complete a Battle.
- Object inspector expansion uses bounded revision-aware reads (read_objects with expected_revision) — no full-scene dump. Fields are name, kind, stable ID, rotation (3x3), scale, native position, Entry/Passage numbering.
- S2 placement resolver implements versioned Edit request operations inside one MapCore transaction with expected revision, savepoints, and LIFO undo. Unedited round trip stays byte-identical. Risky unknown-byte edits block export.
- S3 deterministic height generation produces a numeric baseline from terrain-code data with explicit confirmation. Navmesh editing is canonical inside a transaction. Route checks are advisory only.
- Terrain brushes write only where the SCO grid is compatible (grid dimensions match terrain-code sample count). Incompatible grids produce an explicit error and block the write.
- Production Godot Editor plugin uses the IvanMurzak adapter (ADR 0004) as the editor bridge. The plugin docks the map projection, inspector, and export panel inside the Godot editor.
- Windows packaging produces a portable app bundle with clear runtime/cache requirements and cross-platform path handling. No cloud deployment.
- All three waves maintain the ownership boundary: MapCore owns canonical state, Godot is a derived projection, no UI progress claims G3-G5 credit.

## Testing Decisions

- G4 dedicated server tests verify process launch, UDP 7240 bind, engine log map-load line, and manifest replayability. Prior art: wine_acceptance.py replay and wine_no_steam.py replay.
- G4 human playtesting uses the human acceptance checklist (design/human-acceptance-checklist.md). Automated probes record separately; human observations are recorded per immutable run.
- G5 release tests verify both Native and WSE2 complete a Battle with original Steam DLLs. Prior art: G3 evidence record (g3-battle-and-both-teams.json).
- Object inspector tests verify bounded reads return name, rotation, scale, position, and Entry/Passage fields without a full-scene dump. Prior art: existing read_objects bounded page tests.
- S2 tests verify Edit request operations use expected revision, savepoints, undo restoration, and byte-identical unedited round trip. Prior art: MapCore transaction replay tests.
- S3 tests verify deterministic height produces a numeric baseline, navmesh edits are reversible, and route findings are advisory. Prior art: S1 read-only replay over 20 scenes.
- Terrain brush tests verify compatible-grid writes succeed, incompatible grids block, and rollback restores prior state. Prior art: SCO byte layout validation.
- Production plugin tests verify docked projection, inspector, and export panel load in the Godot editor. Prior art: Godot map GUI prototype acceptance.
- All tests assert externally visible behavior: selected object identity, native position, revision, content hash, validation, staged bytes, and closed error paths.

## Out of Scope

- Cloud accounts, hosted collaboration, multi-user live co-editing, or public scene-sharing.
- Free-form 3D sculpting, arbitrary polygon modeling, or editing beyond the SCO data model.
- Mobile and VR viewers, elaborate themes/skins, or cosmetic animation systems.
- Automatic promotion of G3-G5 from screenshots, logs, UI state, or automated scripts. Live playtesting and human acceptance remain required.
- Packaging/distribution beyond the listed Windows packaging feature or cloud deployment.
- Replacing the C# map core with Godot-owned state or rewriting MapCore outside the ownership boundary.

## Further Notes

- D1-D5 are complete: IvanMurzak adapter implemented, coordinate mapping verified, Wine wse2 capture succeeded, balance baseline defined, docs synced. This spec covers the remaining work after D1-D5.
- The three waves execute in dependency order but Wave 1 items are parallel. Wave 2 depends on Wave 1's dedicated server verification. Wave 3 depends on G4 PASS.
- G4 is the first milestone (playable Battle map). G5 is the release milestone (Steam DLL acceptance + human balance evaluation).
- The battle balance baseline (docs/design/battle-balance-baseline.md) defines temporary thresholds for G4/G5 human assessment. Final thresholds lock after G5.

> AI生成
