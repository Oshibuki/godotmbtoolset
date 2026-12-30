# 05 (GitHub #73): G4 human playtesting — staged export Battle with human checklist

**What to build:** A human playtester launches a staged export in the isolated no-steam WSE2 client, reaches a Battle map load, and checks both team spawns, infantry and cavalry routes, terrain and collision, and bots filling slots. All observations are recorded in the human acceptance checklist per immutable run. This is the G4 first milestone gate — HITL, cannot be automated.

**Blocked by:** #69 (G4 dedicated server environment verification)

**Status:** ready-for-human

- [ ] Staged export is mounted read-only in the isolated no-steam WSE2 runner
- [ ] Human playtester reaches `Starting map multi_scene_1 in mode multiplayer_bt` on the staged export
- [ ] Team A spawn checked in the world (player or bot visible, not just menu or roster)
- [ ] Team B spawn checked in the world (player or bot visible, not just menu or roster)
- [ ] Infantry routes from both spawns to the fight area checked
- [ ] Cavalry routes from both spawns checked
- [ ] Terrain and collision near spawns and along routes checked
- [ ] Bots fill slots where supported (32-slot Battle observed)
- [ ] Blocking defects or anomalies recorded in the human acceptance checklist
- [ ] Human acceptance checklist completed and recorded separately from automated probe evidence
- [ ] G4 gate marked PASS only after all human checks complete

> AI生成
