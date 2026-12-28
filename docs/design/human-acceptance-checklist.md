# Human Battle acceptance checklist

This checklist records the human checks required by G4 and G5. Automated
probes, screenshots, and manifests are recorded separately; a human completes
this checklist per immutable run. See
[ADR 0003](../adr/0003-wine-acceptance-environment.md) and the
[product scope](../product-scope.md) for the gate definitions.

## Run identity

- Date and operator:
- Gate: G4 first milestone or G5 release
- Run directory (under the private cache):
- Tested executable and SHA-256:
- Native scene and SHA-256:
- Replacement DLL SHA-256 values and whether the build is no-steam:
- Module and game type: `Native`, `multiplayer_battle`
- Map, slots, bots, and fixed seed:
- Isolated environment and Wine/Proton version:

## G4: dedicated server and first milestone

- Dedicated profile and bind observation (loopback port):
- Server loaded the intended map:
- Team A spawn checked:
- Team B spawn checked:
- Infantry route checked:
- Cavalry route checked:
- Terrain and collision checked:
- Bots filled slots where supported:
- Blocking defects or anomalies:

## G5: release and balance

- Native build completes a Battle:
- WSE2 build completes a Battle:
- Original Steam DLLs re-tested for release:
- Battle completed by a human:
- Balance observations (duration, kills, spawn distance, routes, cover):
- Technical errors or warnings:
- Release verdict: VERIFIED / NOT VERIFIED / INCONCLUSIVE

## Evidence references

- Automated manifest and probe files:
- Screenshots or grouped views:
- Server or engine logs:
- Open issues or follow-up work:
