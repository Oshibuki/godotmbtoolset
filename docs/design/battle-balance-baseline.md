# Battle balance baseline: Native multi_scene_1

- Date: 2026-12-30
- Source: MapCore snapshot of `scn_multi_scene_1.sco` (SHA-256 `75c0e449…`)
- Purpose: Define temporary balance thresholds for G4/G5 human assessment.
  These are **temporary** thresholds calibrated from the stock Native scene.
  Final thresholds require G4 playtesting with a human playtester.

## Measured baseline (stock scene)

| Metric | Team A | Team B | Notes |
| --- | --- | --- | --- |
| Entry points | 17 (entry_no 0–15 + 1 extra) | 16 (entry_no 16–31) | 89 total entries, 32 are spawn entries |
| Centroid (native X, Y, Z) | (82.2, 144.1, 2.0) | (161.6, 156.3, 2.2) | |
| Distance to scene center | 40.2 | 40.2 | Ratio 1.00 — perfectly symmetric |
| Spawn-to-spawn distance | 80.4 native units | | |
| Spawn height variance | 9.1 | 8.4 | Elevation spread within spawn area |
| Props within 20 units of spawn | 101 | 41 | Ratio 2.46 — A has more cover |
| Terrain elevation range | −1.0 .. 18.9 | | Full scene range |

## Temporary thresholds for G4/G5

These thresholds define what a human playtester checks during G4 and G5.
They are **not** automated gates — G4 requires human confirmation of
playability, and G5 requires a completed Battle with balance observations.

| Metric | Threshold | Rationale |
| --- | --- | --- |
| Spawn center ratio (A dist / B dist to center) | 0.8 – 1.2 | Both teams should have roughly equal distance to the fight center |
| Spawn height variance | < 10.0 native units | Spawns should not span extreme elevation differences (stock scene is 8–9, acceptable) |
| Prop density ratio near spawn (A / B) | 0.3 – 3.0 | Allow some asymmetry in cover density, but not 10× imbalance |
| Terrain elevation near spawns | < 10.0 native units | Spawns should not be on cliffs or deep pits |
| Route connectivity | Both teams have ≥ 2 reachable routes | Verified during G4 human check, not automated |

## What these thresholds do NOT cover

- **Battle duration and kills**: Require actual playtesting; cannot be
  predicted from scene data
- **Mounted vs infantry route quality**: Requires human observation
- **Cover effectiveness**: Requires human observation of line-of-sight
- **Bot behavior**: Depends on Warband AI, not scene data

## Calibration plan

1. **G4 playtesting**: Human playtester runs a Battle on the staged export,
   records duration, kills, route experience, and cover observations
2. **G5 release**: Human completes a full Battle, evaluates balance against
   these temporary thresholds, and adjusts them if needed
3. **Final thresholds**: Locked after G5, recorded in this document

## How to measure during G4/G5

The human acceptance checklist
([human-acceptance-checklist.md](../design/human-acceptance-checklist.md))
already records the fields needed:

- `duration`: Battle duration in minutes
- `kills`: Total kills (both teams)
- `spawn distance`: Observed spawn-to-fight distance
- `routes`: Route reachability and quality notes
- `cover`: Cover distribution notes

The temporary thresholds above supplement the checklist with quantitative
bounds where scene data can predict them. Human observation fills the rest.

> AI生成
