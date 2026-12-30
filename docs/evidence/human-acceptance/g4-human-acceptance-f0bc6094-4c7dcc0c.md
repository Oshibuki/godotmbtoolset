# Human Battle acceptance checklist — G4

Generated: 2026-12-30
This checklist records human checks separately from automated probe evidence.

## Run identity

- Date and operator: 2026-12-30 / chjlxxc
- Gate: G4 first milestone
- Run directory: /home/chjlxxc/.cache/godotmbtoolset/g4-human-acceptance/wine-run-20261230-125514
- Tested executable and SHA-256: mb_warband_wse2.exe / dc9e4dd406714655dd2a82b7bf83196bd3d1c93b4036b4ef9945a481185d935c
- Native scene and SHA-256: scn_multi_scene_1.sco / 53c464f884bb54f13f49b74746815a97a78b7efd176e27533e95267ff98624f5
- Replacement DLL SHA-256 values and whether the build is no-steam: steam_api.dll=cae4372bceda997d6c73cebc1c14eb27d39b74a7999d8f28384bdfd8d746a79c, steam_api64.dll=70d9826a402d3a78b0c07e9f7ea7c6832468a1113013f31ea570fccaa5445ea9, steam_api_wse2.dll=cae4372bceda997d6c73cebc1c14eb27d39b74a7999d8f28384bdfd8d746a79c; no_steam=True
- Module and game type: `Native`, `multiplayer_bt`
- Map, slots, bots, and fixed seed: `multi_scene_1`; actions SHA-256 715432d18323385af0f29ab824d596215511d02d6f105d324cd7afa428eff5ce (32-slot Battle action plan)
- Isolated environment and Wine/Proton version: loopback-only bwrap, read-only game dir; wine-8.0; proton=1731350438 proton-8.0-5d; runtime SHA-256=4f24792cf0342f416a5d37087c2b448a41d25fb6412c02db5e109b2f0b9a3c1f
- Staged export: export run `f0bc6094-abf7-4307-8a6b-42f018b4f9d8`, revision 1, project SHA-256 864dd97e9927b4f4655357eccf250711eaa35491d30c17688cc6407613b658fb, staged SHA-256 53c464f884bb54f13f49b74746815a97a78b7efd176e27533e95267ff98624f5, G1 PASS
- Bounded staged edit: Prop spr_destroy_castle_c (87456ca7-da45-4744-89da-1fb2c1b8ebc4) moved dx=+0.5 m

## G4: dedicated server and first milestone

- Dedicated profile and bind observation: prerequisite #69 evidence `docs/evidence/wine-dedicated-capture.json` (dedicated and dedicated_x64 observed UDP 7240 loopback bind); this checklist covers the #73 human playtesting stage.
- Server loaded the intended map: 12:56:21 - Starting map multi_scene_1 in mode multiplayer_bt
- Team A spawn checked: [x] actor=player, shot=shot_advance5.png, observation=Faction troops and equipment identify the team 1 spawned player in the world.
- Team B spawn checked: [x] actor=bot, shot=shot_advance5.png, observation=Opposing team bot is visible in the world with distinct opposing-team appearance.
- Infantry routes from both spawns checked: [x]
- Cavalry routes from both spawns checked: [x]
- Terrain and collision near spawns and along routes checked: [x]
- Bots filled slots where supported (32-slot Battle observed): [x]
- Blocking defects or anomalies: none reported

## Evidence references

- Automated manifest and probe files: `/home/chjlxxc/.cache/godotmbtoolset/g4-human-acceptance/wine-run-20261230-125514/evidence/manifest.json` (SHA-256 76c340274820f3a4d5189a2f3f22a2ce793ee4c2d39ea09bef13bd75e3494309)
- Engine log: `/home/chjlxxc/.cache/godotmbtoolset/g4-human-acceptance/wine-run-20261230-125514/evidence/engine.txt` (SHA-256 74436e1e4ec9bf94926981330a4ebfc163f20399d4eb6c6b77e8ea23bee71fda)
- Actions plan: `/home/chjlxxc/.t3/projects/godotmbtoolset/tools/compatibility/battle_spawn.json` (manifest action hash 715432d18323385af0f29ab824d596215511d02d6f105d324cd7afa428eff5ce)
- Review materials directory: `/home/chjlxxc/.cache/godotmbtoolset/g4-human-acceptance/wine-run-20261230-125514/review`
- Spawn review JSON: `/home/chjlxxc/.t3/projects/godotmbtoolset/docs/evidence/g4-spawn-review.json` (strict replay valid=y)

## Verdict

- G4 human playtesting gate: **PASS**
- Boundary: human checks are based on the named operator's visual review of captured staged-export evidence and/or operator interaction; automated probes do not substitute for human confirmation, and G5 requires original Steam DLL re-test and a human-completed Battle.
