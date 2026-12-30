# Human Battle acceptance checklist

This checklist records the human checks required by G4 and G5. Automated
probes, screenshots, and manifests are recorded separately; a human completes
this checklist per immutable run. See
[ADR 0003](../adr/0003-wine-acceptance-environment.md) and the
[product scope](../product-scope.md) for the gate definitions.

## Interactive G4 wizard (#73)

The repeatable G4 human playtesting wizard prepares a validated staged export,
runs the isolated no-steam WSE2 Battle capture, generates review contact
sheets, asks the operator each human checklist question, and writes the
per-run checklist separately from automated probe evidence:

```bash
bash tools/compatibility/g4_human_acceptance_wizard.sh
```

It writes wizard state under `$HOME/.cache/godotmbtoolset/g4-human-acceptance/`
and records the completed checklist in `docs/evidence/human-acceptance/`.
A G4 PASS evidence record is written only when every human check is confirmed.
The wizard never treats screenshots, probes, or bot counts as human spawn
evidence on their own.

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

> AI生成
