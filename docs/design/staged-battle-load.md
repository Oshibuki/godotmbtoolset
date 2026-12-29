# Staged Native Battle load

Specification [#17](https://github.com/Oshibuki/godotmbtoolset/issues/17)
uses the existing public MCP export and validation operations. The isolated
no-steam WSE2 launcher accepts a project directory, its `project.json` SHA-256,
a published export run ID and the committed scene revision.

```bash
bash tools/compatibility/wine_no_steam.sh wse2 \
  --project "$PROJECT" --project-sha256 "$PROJECT_SHA256" \
  --export-run "$EXPORT_RUN" --scene-revision "$REVISION" \
  --mcp-dll "$MCP_DLL" --dotnet "$DOTNET" \
  --check-export-only --run-directory "$NEW_RUN_DIRECTORY"
```

Close the editing MCP process before selecting the export. Selection opens
a fresh MCP session and calls `validate` with the run ID and revision. The
validated project hash must match the independently selected project identity.
Only an edited export of the pinned Native sample with G1 PASS is supported.
The validation report, including the stale AI mesh warning, is preserved.

The launcher copies the verified bytes into its private run directory and
checks that copy against the returned report. Bubblewrap exposes the snapshot
read-only at `Modules/Native/SceneObj/scn_multi_scene_1.sco`. The check inside
the network namespace requires only loopback, a read-only mount and the exact
staged hash. The installation, source scene and published export stay intact.
`--game-dir` overrides the installed directory only with `--check-export-only`,
so offline tests can use a disposable game fixture.

For an authorized live run, omit `--check-export-only`, supply a reviewed
action plan, and add `--wined3d --software`. The capture driver repeats the
mount check before starting the wrapper. Existing private prefix, log and
cache copies and loopback restrictions still apply.

## Offline verification

```bash
timeout 180s bash tests/Mcp/run.sh --staged-battle
```

This uses real Native bytes and the real public MCP transport, commits a
bounded fixture prop move, publishes and validates an export, then invokes
the actual isolated shell entry point. It verifies the mounted hash and
read-only flag, preserves input hashes, and rejects a wrong project, revision,
run ID, changed staged bytes and stock-file replacement. The fixture edit is
not a visually selected live acceptance prop. No game is launched.

Offline checks alone leave G2 through G5 NOT VERIFIED. G2 requires an
authorized run with the pre-launch mount check, matching Battle log and an
in-game view showing the chosen edited prop at its expected position. The
[live G2 result](#live-g2-result) below records that separate run.

## Load evidence replay

For #19, staged captures record a fresh run UUID, capture kind, validated
export report, read-only mount result checked before launch, Proton and
runtime identity hashes, and the no-steam DLL identities. Planned screenshots
with `"load_candidate": true` are written into a hashed `load_views.json`
with that run UUID, capture time and image digest.

Ordinary replay adds `staged_load` for staged captures. It checks the export
and mount identity, expected Native Battle map and mode, captured action plan,
and candidate image provenance after the successful Battle log wait. A view
from another run is invalid. The export report must retain G1 PASS, and
executed action times must not go backwards. Missing observations produce `INCOMPLETE`.
The capture kind must be `live` or `synthetic`; missing or unknown kinds are rejected.
Complete records produce `READY FOR REVIEW`; replay itself leaves G2 `NOT VERIFIED`.
An observer must inspect the view for the chosen prop and expected position;
the presence of a post-start image does not establish its visual contents.

```bash
timeout 60s python3 -B -m unittest discover -s tools/compatibility -p test_staged_battle.py
python3 -B tools/compatibility/wine_no_steam.py "$RUN_DIRECTORY" wse2
```

The synthetic fixture asserts identity, mount, map, mode and cross-run view
rejections. It supplies no live evidence and cannot satisfy G2.

## Live G2 result

For #20, one visible castle ruin prop (`spr_destroy_castle_b`, mission object
index 1) was moved +6 m in Y through the public MCP `preview` and `commit`
tools, away from the nearest entry point and main travel routes. Revision 1 of
export run `a73e04d4-363a-4997-b0f6-1581e29c50da` passed G1 with the stale AI
mesh warning preserved.

The isolated no-steam WSE2 launcher mounted that staged SCO read-only, checked
its hash before launch, and recorded
`Starting map multi_scene_1 in mode multiplayer_bt` plus a post-load view in
run `eec6558c-2d9b-4aa2-8103-515a764887d6`. Replay returned
`READY FOR REVIEW` for `capture_kind: live`. Visual inspection of
`shot_08-map-after.png` against a stock baseline under the same action plan
showed the single tall ruin pillar shifted to the right, consistent with the
+6 m Y move. The
[G2 evidence record](../evidence/g2-staged-battle-load.json) ties the export
identity, scene revision, staged and mounted hashes, runtime identities, and
view digest to that run. G2 is PASS for this export; G3 is recorded separately
for a later staged export, and G4 and G5 remain
NOT VERIFIED.

> AI生成
