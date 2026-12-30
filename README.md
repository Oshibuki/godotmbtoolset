<img src="assets/icon.svg" width="64" height="64" alt="">

# GodotMBToolset

An AI-agent MCP toolset for editing Mount & Blade: Warband scene maps in
Godot. Multiplayer Battle is the first end-to-end target.

## 用它做自己的地图原型

新用户先读[快速上手与原型迭代](docs/getting-started.md)。本项目目前编辑
Warband 模组地图，Godot 提供界面；普通 Godot 游戏项目尚不支持。

```bash
# 创建自己的持久原型
bash tools/godot-map/run.sh --project "$PWD/maps/arena-v1" --source "/path/to/SceneObj/scn_arena.sco" --brief "先试中央开阔交战区"
# 继续同一个原型
bash tools/godot-map/run.sh --project "$PWD/maps/arena-v1"
# 保留已提交几何，换一个方向，旧原型不变
bash tools/godot-map/run.sh --project "$PWD/maps/arena-v2" --fork-from "$PWD/maps/arena-v1" --brief "推翻中央布局，试两条侧翼路线"
```

若要完全从源地图重来，为新目录使用 `--source`。每个原型生成自己的
`AGENT_BRIEF.md` 与 `agent.mcp.json`，把新任务书交给 agent 后再开始编辑。
关闭场景写连接后才能分叉；已有目标目录不会被覆盖。

## Project status

The headless workflow edits and exports a Native Battle scene. A staged
revision 1 export passed G1 and then loaded in an isolated no-steam WSE2
client for [G2](docs/design/staged-battle-load.md#live-g2-result).
G3 is verified for one staged no-steam WSE2 Battle export by separate human observer review
([G3 evidence](docs/evidence/g3-battle-and-both-teams.json)); G4 human playtesting
passed on staged export run `f0bc6094` ([G4 evidence](docs/evidence/g4-human-playtesting.json));
G5 release **PASS** with original Steam DLLs and human-completed Battle. See the [roadmap](docs/roadmap.md) for the full G1–G5 status.
needed to reach the release milestone at G5.
A [Godot map GUI prototype](docs/design/godot-map-gui.md) now projects the
actual Native scene objects, SCO terrain heightfield and resolved real BRF
meshes with their DDS diffuse textures, and commits, undoes and exports edits
through MapCore over MCP. It is a derived projection prototype; unresolved
resources use diagnostic placeholders.
The production EditorPlugin addon now docks that projection, inspector and
export UI inside Godot 4.5.1 and runs the real edit → preview → commit → staged
export → undo loop over MapCore MCP. M1 automated evidence is recorded
([plugin acceptance](docs/evidence/m1-plugin-acceptance.json),
[coordinate golden](docs/evidence/m1-coordinate-mapping.json)); it verifies the
documented coordinate/rotation/unit mapping in the Godot runtime against a
Native golden sample, and the M1 human checklist remains pending operator
sign-off. See [Production milestones](docs/roadmap.md#production-milestones).

The [Linux compatibility fixture](docs/design/community-godot-mcp-adapter.md#reproduce-the-linux-run)
checks three community MCP bridges, including recovery after an unsaved
move. It compares standalone exports and reads the IvanMurzak release over
local MCP when the fixture explicitly enables its runtime. You can replay the
saved responses offline.
The fixture also includes a pure C# transaction-boundary probe. It checks that
an interrupted connected projection leaves the canonical state unchanged and
that Headless commits and LIFO undo follow the revision and content-hash
contract.
The grouped visual evidence fixture captures an overview, a team view, and a
route view with revision metadata, stable object IDs, camera bounds, sampled
pixels, and center-ray occlusion witnesses. Its replay checker rejects stale
frames, missing IDs, inconsistent occlusion, and corrupted PNGs.
The Wine acceptance probe launches the installed Warband builds in an
isolated prefix and records environment observations. An isolated no-steam
WSE2 run reached `Starting map multi_scene_1 in mode multiplayer_bt` and bound
UDP 7240 under wined3d software rendering; see
[the no-steam probe record](docs/design/wine-no-steam-probe.md). Its current
runs are environment probes. The [standard Wine replay](docs/design/wine-acceptance-replay.md)
passed offline checks for all four profiles with synthetic records. A real
positive record in that format is pending. ADR 0004 selects
IvanMurzak/Godot-MCP as the primary community dependency. The standalone editor remains in design.

The SCO golden-sample probe parses and serializes the Native
`scn_multi_scene_1.sco` file with pure C# and verifies a byte-identical
unedited round trip. A batch run validates all 20 Native multiplayer scenes
(`scn_multi_scene_1.sco` through `scn_multi_scene_20.sco`) with byte-identical
round trips; the committed batch summary is
[docs/evidence/sco-native-multiplayer-batch.json](docs/evidence/sco-native-multiplayer-batch.json).
The observed byte layout, coordinate/rotation notes, and
unknown-byte preservation policy are in
[the SCO byte-layout record](docs/design/sco-byte-layout.md); the committed
golden-sample summary is
[docs/evidence/sco-golden-sample.json](docs/evidence/sco-golden-sample.json).

Read the [product scope](docs/product-scope.md),
[architecture overview](docs/design/architecture.md),
[glossary](GLOSSARY.md), and [ADR 0001](docs/adr/0001-ai-first-warband-scene-editor.md)
before making implementation decisions.

The [borrowing plan](docs/design/oh-my-scene-borrowing.md) and
[Warband map-making notes](docs/design/warband-map-making-notes.md) record
which domain semantics are borrowed from `oh-my-scene` and how they map into
the C# core. [ADR 0005](docs/adr/0005-borrow-oh-my-scene-capabilities.md)
fixes the borrowing boundary and
[ADR 0006](docs/adr/0006-keep-csharp-map-core.md) keeps the C# core unless
profiling proves a native hotspot. The parallel S0–S3 capability track in
[the roadmap](docs/roadmap.md) grants no G1–G5 credit.

## Edit a scene without Godot

The [C# map core](docs/design/map-core.md) imports a read-only SCO file into a
new project. Preview a prop move by stable object ID, commit it against the
expected revision, and undo it after reopening the project. Savepoints let
you resume an interrupted edit. Serialization blocks changes that could
invalidate unknown data.

Run `bash tests/MapCore/run.sh` with the cached .NET 8.0.428 SDK, Bubblewrap,
and the Native sample. The test compares its output with the
[recorded transaction evidence](docs/evidence/map-core.json).

## Edit and export over MCP

Run `bash tests/Mcp/run.sh --stdio` with the same prerequisites to open a
disposable headless session. Follow the [JSON-RPC example](docs/design/mcp-export.md#start-a-session)
to initialize the connection. Use `read` to get the session ID, revision, and
bounded scene counts. Use `read_objects` to page or filter stable object IDs,
and `read_delta` to synchronize committed changes by revision. `inspect` and
`catalog` give session-free object details and resource counts bound to the
committed revision. `decode_terrain`, `probe`, and `risk_report` answer
spatial questions read-only; they never fabricate heights or bounds and grant
no gate credit. Preview a prop move, commit it, then export the committed
revision.
Pass the returned run ID to `validate` to recheck the files on disk.
The disposable session discards its project and exports at EOF.

Run `bash tests/Mcp/run.sh` for the end-to-end replay. The
[Native export at revision 1](docs/evidence/mcp-export.json) passed G1.
The server reparsed the staged SCO and checked its structure and hash.
The edit marked the AI mesh stale. The MCP export report leaves G2 through G5
NOT VERIFIED; the separate live G2 result is recorded under
[staged Battle load](docs/design/staged-battle-load.md#live-g2-result). A
separate staged-export live run with an observer-reviewed both-team spawn
record established [G3](docs/evidence/g3-battle-and-both-teams.json); G4 human
playtesting passed on staged export run `f0bc6094`
([G4 evidence](docs/evidence/g4-human-playtesting.json)); G5 release checks
remain open.

## Open the map in the Godot GUI prototype

![Godot map GUI prototype showing the real Native scene](docs/evidence/godot-map-gui.png)

Run the visible Godot map interface on a fresh private project:

```bash
bash tools/godot-map/run.sh
```

`--source /path/to/scene.sco` selects another SCO; `--sdk` and `--godot`
override the cached toolchains. The prototype loads all 624 real Native
objects through bounded MCP pages, colors Props, Plants and Entries, and
supports left-click selection, right-drag orbit, wheel zoom, `F` focus,
`Home` overview, offset moves with preview-to-commit, undo and validated
staged export. The 3D view also renders the SCO terrain heightfield through
bounded, revision-aware MCP terrain pages, and shows an explicit diagnostic
when a scene has no compatible terrain section. Prop and Plant objects resolve
read-only module BRF meshes and DDS diffuse textures through bounded MCP
`resources`/`mesh` reads; unresolved objects render magenta diagnostic
placeholders instead of fabricated model geometry. See the
[GUI design record](docs/design/godot-map-gui.md) and
[JSON evidence](docs/evidence/godot-map-gui.json) (including the
[missing-resource placeholder capture](docs/evidence/godot-map-gui-missing-resource.png)).
Agents can ask persistent clarification questions and read the operator's answers.
The editor provides a manual-refresh inbox alongside the rule-based plan helper.
See the [clarification workflow](docs/design/agent-clarification.md). Answers do
not approve or execute edits.

The terrain cell mapping and BRF rotation convention are documented prototype
derivations, normal maps/shader effects/animation are not yet projected, and
the GUI grants no G3-G5 credit.

```bash
bash tools/godot-map/run.sh --accept --source /path/to/scn_multi_scene_1.sco
```

For a guided human acceptance, run the wizard:

```bash
bash tools/godot-map/manual-test-wizard.sh
```

It opens a fresh Godot window and walks through the visual overview, Prop
selection and camera controls, a real `Y +5` preview-to-commit, Undo, validated
staged Export and the rejected Plant move error path. At each stage it confirms
what you see and independently reads MapCore state through a fresh MCP session.
The final report is written to `.temp/godot-map/manual-acceptance-<timestamp>.json`.

For G4 human Battle playtesting (#73), the repeatable wizard prepares and
validates a staged export, runs the isolated no-steam WSE2 capture, generates
review contact sheets, and walks through the per-run human checklist:

```bash
bash tools/compatibility/g4_human_acceptance_wizard.sh
```

It writes the human checklist to `docs/evidence/human-acceptance/` and only
records a G4 PASS evidence record after every human check is confirmed.

## THROWAWAY headless MVP prototype

With Python 3, Bubblewrap, the cached .NET 8.0.428 SDK, and an existing SCO,
start the line-oriented CLI with:

```bash
bash tools/mvp-prototype/run.sh --source /path/to/scn_multi_scene_1.sco
```

Use `--sdk /path/to/sdk` to select the pinned SDK explicitly; otherwise the
usual cache is used. `GMBT_SCENE` can supply the normal-mode source default.
Commands are `summary`, `props [limit]`, `next`, `offset N`,
`move PAGE_NUMBER DX DY DZ`, `commit`, `undo`, `export`, `help`, and `quit`.
A move previews an absolute candidate derived from the relative offset; only
`commit` publishes it. Export validates the committed revision immediately.

Each run creates a new random project under `.temp/mvp-prototype/projects/`.
The source is read-only and staged SCOs plus `validation.json` stay there for
inspection. The CLI cannot select a game or MOD destination. For noninteractive
acceptance with explicit inputs, run:

```bash
bash tools/mvp-prototype/run.sh --accept --sdk /path/to/sdk --source /path/to/scn_multi_scene_1.sco
```

This is a **THROWAWAY MVP**, headless only, not production UI or an installer.
It launches neither Godot nor Warband. G2 and G3 are **NOT VERIFIED**.

## Check Battle spawn reviews offline

Run the synthetic replay suite with Python 3 and Pillow. It creates temporary
captures and needs no game installation.

```bash
python3 -B -m unittest discover -s tools/compatibility -p test_wine_no_steam.py -v
```

For an existing capture, generate labeled review aids with
`python3 -B tools/compatibility/spawn_contact_sheet.py "$run"` and follow the
[observer review instructions](docs/design/wine-no-steam-probe.md#replay-a-reviewed-capture).
Ordinary replay omits `reviewed_spawns`. Strict replay requires the expected
game process, no recorded launch error, and two independent observations.
It checks the recorded actions against the captured plan through the last
referenced shot. Each shot must follow Battle start in execution order and
time. A copied menu frame invalidates the review.

If either observation fails, the command exits with an error and writes no
partial report. The observer still has to identify both teams in the world.
Synthetic replay leaves G1 through G5 unverified.

## Repository checks

Run the fast local gate before committing (also wired as the repository
pre-commit hook via `git config core.hooksPath .githooks`):

```bash
bash tools/check.sh --fast
```

Use `--native` to add MapCore/MCP replays and `--godot` to add the full Godot
GUI acceptance. The GitHub Actions workflow runs the fast gate.

## Engineering setup

Matt Pocock's engineering skill conventions are configured in
`docs/agents/`. GitHub Issues is the issue tracker, and the repository uses a
single domain context.

Created in [T3 Code](https://t3.codes).

> AI生成
