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

Offline checks leave G2 through G5 NOT VERIFIED. G2 still needs one authorized
run with the pre-launch mount check, matching Battle log and an in-game view
showing the chosen edited prop at its expected position.
