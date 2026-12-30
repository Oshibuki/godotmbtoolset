# 01 (GitHub #69): G4 dedicated server environment verification (32-bit + x64)

**What to build:** The isolated 32-bit and x64 WSE2 dedicated servers start, bind UDP 7240 on loopback, load the intended Native map, and record a replayable manifest with executable hash, scene hash, config hashes, bind observation, and engine log. This is the technical prerequisite for G4 human playtesting.

**Blocked by:** None (can start immediately)

**Status:** done (verified 2026-12-30; evidence `docs/evidence/wine-dedicated-capture.json`)

- [x] Run wine_acceptance.py with the `dedicated` profile (32-bit) and record process launch, UDP 7240 bind, engine log map-load line, and manifest replayability
- [x] Run wine_acceptance.py with the `dedicated_x64` profile and record the same evidence
- [x] Both profiles generate server.ini and Native.txt automatically with loopback isolation (bLoopbackServer=true, sServerAddress=127.0.0.1, iServerPort=7240)
- [x] Each run records executable SHA-256, scene SHA-256, config SHA-256, and engine log in the manifest
- [x] wine_acceptance.py replay passes for both profiles (manifest is replayable from the host)
- [x] All G1-G5 gates remain NOT VERIFIED — this is technical prerequisite, not gate evidence

> AI生成
