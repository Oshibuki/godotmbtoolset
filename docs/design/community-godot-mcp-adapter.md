# Community Godot MCP adapter design

This document defines how GodotMBToolset reuses community Godot MCP projects.
It records the evaluation boundary before implementation starts.

## Goal

Use existing Godot editor and playtest capabilities while keeping the Warband
map model, .sco files, transactions, and validation inside GodotMBToolset.

## Runtime shape

The agent connects to one public MCP surface.

~~~text
MCP host
  │
GodotMBToolset MCP server
  │
Map core
  │
Godot adapter
  │
Community Godot MCP bridge
  │
Godot
~~~

The public tools describe Warband concepts. The adapter translates those
operations into the selected community project's interface.

The adapter never makes a Godot node the identity of a Warband scene object.
The map core assigns stable object IDs and records the mapping to projected
nodes.

## Operation rules

Reads do not change the canonical map model.

A map edit follows this sequence:

1. The agent requests a domain operation with an expected scene revision.
2. The map core validates the operation and computes a projection update.
3. The adapter applies the projection update to Godot.
4. The map core commits the transaction and records the new revision.
5. The adapter reports editor state and any Godot errors.

If the projection update fails, the map core does not commit the transaction.
The adapter reports the failure and leaves the previous canonical revision
available for recovery.

Community tools may be called directly only from a debugging profile. Results
from that profile do not change the canonical map until a domain operation
validates them.

## Evidence rules

The adapter can reuse community screenshots, camera control, runtime input,
runtime state, and logs. It converts them into the project evidence shape.

~~~json
{
  "image": "artifact://...",
  "scene_revision": 0,
  "camera": {},
  "world_bounds": {},
  "visible_object_ids": [],
  "runtime_state": {},
  "logs": [],
  "warnings": []
}
~~~

Evidence without a scene revision or world coordinate context is an auxiliary
observation. It cannot satisfy a G4 or G5 gate by itself.

## Capability negotiation

The adapter reports these capabilities independently:

- editor_projection
- viewport_capture
- camera_control
- runtime_input
- runtime_state
- runtime_logs
- deterministic_playtest

The map core can run without any of these capabilities. A missing capability
returns unsupported with the capability name and the required fallback.

## Candidate evaluation

The first evaluation set is listed in [ADR 0002](../adr/0002-community-godot-mcp-adapter.md).
The evaluation records the following fields for every candidate:

| Field | Required result |
| --- | --- |
| License | Permissive license accepted by the project |
| Version | Fixed release or commit |
| Godot support | Pinned Godot .NET version passes |
| Local operation | No account or cloud service required |
| Bridge | Adapter can connect and detect failure |
| Projection | Object IDs and transforms round trip |
| Evidence | Screenshots include usable metadata |
| Playtest | Input, logs, and runtime state meet the needed gates |
| Recovery | Failed operations leave the prior revision intact |
| Platforms | Linux development and Windows acceptance pass |

The project chooses one primary dependency after this evaluation. The adapter
keeps the selected dependency replaceable.

## Planned validation order

1. Install a pinned Godot .NET build in an isolated test environment.
2. Run each candidate's local editor bridge against a minimal Godot project.
3. Test projection updates, screenshots, and failure recovery.
4. Test runtime input, state, and logs where the candidate provides them.
5. Connect the adapter to a fixture scene with stable object IDs.
6. Run the Native and WSE2 acceptance environments.
7. Record the selected dependency and adapter mechanism in a follow-up ADR.

## Linux compatibility run on 2026-12-28

The [observations](../evidence/community-godot-mcp-linux.json) cover a disposable
Godot fixture. The [earlier metadata](../evidence/community-godot-mcp-baseline.json)
supplied commit IDs. The GitHub API returned HTTP 403 on the repeat probe.
The test used archives of those commits. Branch tips can differ from release tags.

| Check | IvanMurzak | NPGameDev | satelliteoflove |
| --- | --- | --- | --- |
| Source and license | [0.49.0, Apache-2.0](https://github.com/IvanMurzak/Godot-MCP/blob/fb1b1680b64a7e0cefaadcdc58a8b44abc2e0746/LICENSE) | [1.1.2, MIT for code, branding excluded](https://github.com/NPGameDev/godot-mcp-toolkit/blob/3ae2d2d0c7ffca159bd1e67ffcb3e5d195018672/addons/godot_mcp_toolkit/LICENSE) | [4.4.0, MIT](https://github.com/satelliteoflove/godot-mcp/blob/590017fb75e4bdc70e9508252bb90610c97ea9af/LICENSE) |
| Local server | GameDev-MCP-Server 9.7.3, HTTP on loopback, Custom mode | @npgamedev/godot-mcp-server 1.1.2, stdio | @satelliteoflove/godot-mcp 4.4.0, stdio |
| Projection in the initial run | RQL read and save, ID confirmed by game output | Property read, write and ID readback | Node read, update and ID readback |
| PNG source | Editor 3D viewport | Running game | Running game |
| Input and state | Windowless game-run printed the saved position. Interactive input untested | Space moved Wall. Runtime node state and debugger log confirmed it | Space moved Wall. Digest confirmed it. Freeze, step two frames and thaw worked |
| Logs | game-run returned the fixture message | debugger_get_log returned the fixture message | Editor process printed the message. The MCP log returned X11 BadWindow diagnostics in the first run |
| Read while editor was down | Client timeout after 18 seconds | DISCONNECTED | Not connected to Godot |
| After editor restart | Saved position readable | Saved position readable | Saved position readable |
| Unsaved move at disconnect | Reopened x=1, revision 7 | Reopened x=1, revision 7 | Reopened x=1, revision 7 |
| Linux release with plugin enabled at export | Runtime API present. An explicit connection returned Wall state before and after Space | Extension and runtime node absent | Game bridge present, debugger inactive |
| Windows, Native and WSE2 | Untested | Untested | Untested |

The three runs used Godot 4.5.1 .NET, SDK 8.0.428 and Node 24.18.0.
The offline test used a fresh network namespace per editor. Only loopback
was available. This proves operation without Internet access after setup.
It cannot rule out attempted connections. IvanMurzak defaults to a cloud
relay. The test explicitly selects Custom mode. NPGameDev update checks are
disabled. No project data or credentials are required.

### Extension and direct WebSocket comparison

The NPGameDev editor discovered the fixture's read-only GDScript extension.
After the built-in MCP tool moved Wall, both the internal MCP client and a
direct WebSocket client called `spike_fixture_state` on the same editor.
Both rejected revision 6 with `STALE_REVISION`. Both returned revision 7,
`wall-17` and (1, 0, 0) on the next read. The extension implements that check.
The comparison covers reads only. The direct client does not handle writes,
restart recovery or runtime input. Prefer the internal client for further
editor tests. It already handles discovery and reconnects.

The three editor logs contained `Unreferenced static string` diagnostics.
Both Node runs also reported X11 `BadWindow` and `ERR_CANT_OPEN`. The NPGameDev
run reported progress dialog errors. The checks report these separately from
the observed scene and input results. Clean editor shutdown remains unverified.

### Recovery after an unsaved move

Each bridge moved `wall-17` to (1, 0, 0) and saved revision 7. The bridge
then moved the wall to (2, 0, 0) and read it back. A test-only editor plugin
marked that position with revision 8 in memory. The plugin recorded each
change and never reset the revision. The runner killed the editor before
a second save. The next read failed as shown in the table.

During the outage, a separate Godot process opened a copy of the saved scene
with `--headless`, no display, no editor plugins and no autoloads. An explicit
fixture flag moved Wall in memory from (1, 0, 0) at revision 7 to (2, 0, 0)
at revision 8. This control runs independently of the failed read.

A new editor process reopened (1, 0, 0) at revision 7 for all three bridges.
The saved scene, the file sampled during the pending move, the headless copy
and the reopened file matched byte for byte. These checks demonstrate
projection recovery. The fixture has no durable transaction journal or undo
record. A real domain rollback and an engine-independent headless edit remain
untested.

### Linux desktop release

The same C# fixture ran under five export profiles. The driver sent Space
through xdotool in Xvfb. All five produced the same pair of PNG hashes and
pixel bounds. Wall moved from (0, 0, 0) to (0, 1, 0).

| Profile | What the isolated release reported |
| --- | --- |
| `plain` | Baseline with no plugin. |
| `np` | The editor discovered the extension during export. The release had no loadable extension resource or `/root/MCPRuntimeServer`. |
| `sat` | The release contained the game bridge script and `/root/MCPGameBridge`. The debugger was inactive on both frames. |
| `ivan` | The release exposed the C# `Initialize` method. The main-thread dispatcher was absent on both frames. |
| `ivan-runtime` | The fixture initialized the runtime, connected to a local server and registered one read-only tool. The dispatcher was present on both frames. |

The pinned [satelliteoflove bridge](https://github.com/satelliteoflove/godot-mcp/blob/590017fb75e4bdc70e9508252bb90610c97ea9af/godot/addons/godot_mcp/game_bridge/mcp_game_bridge.gd)
returns before it registers its message handler when the debugger is inactive.
The release therefore had no active debugger channel for game commands.

The IvanMurzak export editor used Custom mode and a loopback server. Each
release ran in a new Bubblewrap namespace with a read-only release directory,
no build workspace, no editor and no SDK. Only `ivan-runtime` received a fresh
local server and an MCP client. Both MCP tool lists contained only
`spike-fixture-state`. Before and after Space, that tool returned revision 7,
`wall-17` and the position recorded in the corresponding frame. The tool
reads state. The desktop driver supplies input. MCP writes remain untested.

The graphics driver warned about V-Sync. IvanMurzak also warned about
`DisconnectImmediate` on disposal. One export reported `_EDITOR_GET` after
plugin unload. The checker rejects export errors even if a binary runs.
The passing releases recorded the camera, world bounds and one mesh. They
cannot establish occlusion or visible IDs for a Battle scene. IvanMurzak is
selected as the primary replaceable dependency in
[ADR 0004](../adr/0004-primary-community-godot-mcp-dependency.md); interactive
input and MCP writes remain verification items.

## Reproduce the Linux run

Use x86-64 Linux with Bash, Python 3, curl, tar, unzip, Node 24.18.0,
npm 11.16.0, Bubblewrap with user namespaces, iproute2, Xvfb, xauth, Mesa and
Python Pillow. Desktop checks also require xdotool and Pillow in system Python.
Run from the repository root. The preparation step downloads the pinned
archives and restores npm and NuGet lockfiles. The runner prints a new
directory per invocation under `~/.cache/godotmbtoolset/spike-451`.
Set `GMBT_CACHE` to a dedicated absolute directory to change the cache.

```bash
bash tools/compatibility/prepare.sh
bash tools/compatibility/run.sh np
bash tools/compatibility/run.sh sat
bash tools/compatibility/run.sh ivan
bash tools/compatibility/run.sh np --recovery
bash tools/compatibility/run.sh sat --recovery
bash tools/compatibility/run.sh ivan --recovery
bash tools/compatibility/prepare-desktop.sh
bash tools/compatibility/desktop.sh plain
bash tools/compatibility/desktop.sh np
bash tools/compatibility/desktop.sh sat
bash tools/compatibility/desktop.sh ivan
bash tools/compatibility/desktop.sh ivan-runtime
```

[prepare.sh](../../tools/compatibility/prepare.sh) pins the download URLs and
SHA-256 values. The initial run also checked the [Godot manifest](https://github.com/godotengine/godot-builds/releases/download/4.5.1-stable/SHA512-SUMS.txt),
[SDK release metadata](https://builds.dotnet.microsoft.com/dotnet/release-metadata/8.0/releases.json)
and [local server manifest](https://github.com/IvanMurzak/GameDev-MCP-Server/releases/download/v9.7.3/SHA256SUMS).
Candidate archive hashes record the downloaded bytes. They are local pins.

Skip preparation when the cache is ready. The desktop preparation script
checks the .NET template archive against the Godot SHA-512 manifest and pins
the Linux runtime packs. The exporter uses Xvfb. A headless export with the
plugin enabled logged an `_EDITOR_GET` error on shutdown.

Each runner prints its output directory first. Set `run` to that directory
to replay its checks. Use the matching candidate or the desktop command.
For interrupted moves, set `candidate` to `np`, `sat` or `ivan` and add
`--recovery`. The recovery run skips the NPGameDev extension comparison.

```bash
python3 -B tools/compatibility/check.py np "$run"
python3 -B tools/compatibility/check.py sat "$run"
python3 -B tools/compatibility/check.py ivan "$run"
python3 -B tools/compatibility/check.py "$candidate" "$run" --recovery
python3 -B tools/compatibility/desktop.py "$run"
```

The editor runner waits for a readable Wall and runtime events. Probe retries
do not shift the numbered evidence. Missing or inconsistent evidence exits
nonzero. Older NPGameDev runs report a null extension result. Keep raw logs
and run directories local. A restart checks the saved projection only.
The fixture has no canonical transaction journal.

## Transaction and evidence boundary

The host launches one .NET server over stdio JSON-RPC 2.0. One session owns
writes for each project. Local Godot clients use Unix domain sockets or Windows
named pipes. Preview computes a change without committing. Commit checks
`expected_revision` and write ownership again. A connected projection failure
cancels the pending commit. Rebuild the projection from the last committed
revision after a partial update. Explicit headless sessions skip projection.
Do not silently switch to headless when a connected editor fails.

Human takeover blocks agent writes. The agent rereads the summary on return.
Persist the journal, snapshots and savepoints. LIFO undo restores the content
hash and advances the revision. The ordinary fixture preserves revision 7.
Only the recovery test creates a temporary revision 8 marker. Neither test
validates undo.

### Pure C# transaction-boundary fixture

The [transaction probe](../../tools/compatibility/transaction_probe.cs) is a
small engine-independent fixture for the missing transaction evidence. It
owns a `SceneContent` value, a monotonic revision, a content hash that excludes
the revision, a separate projection, and a journal. It does not load Godot,
call an MCP bridge, parse a `.sco` file, or represent the formal map core.

The run records one connected projection that is applied and then interrupted.
The canonical state remains at revision 7 with its original hash, the journal
stays empty, and the projection is rebuilt from that state. It then records two
explicit Headless commits at revisions 8 and 9. Undo restores the content hash
from the second commit's before-state and advances the revision to 10. Headless
commits leave the separate connected projection unchanged because they skip the
projection boundary.

Run and replay the probe with the following commands.

```bash
bash tools/compatibility/transaction.sh
python3 -B tools/compatibility/transaction_check.py "$run"
```

The runner prints a private cache directory and the replay checker validates
the event sequence, content hashes, journal transitions, interruption result,
and undo result. The committed [transaction evidence](../evidence/transaction-boundary.json)
is a deterministic fixture record. This evidence establishes the transaction
boundary contract only. It does not establish Godot projection behavior,
Warband `.sco` semantics, or Native and WSE2 acceptance.

For the evidence profile, pair each PNG with JSON containing the current
revision, camera, world bounds, visible IDs, analysis, logs and warnings.
None of these PNG calls supplied that complete record. Before G5 collect an
overview, one ground view per team, terrain or collision, and routes or AI
mesh. Missing or stale views block acceptance.

### Grouped visual evidence fixture

The [grouped visual evidence runner](../../tools/compatibility/visual_evidence.sh)
captures three views from a disposable Godot scene. Every frame has the same
scene revision, a camera record, world bounds, stable object IDs, a center-ray
visibility result, an occlusion witness, sampled pixel colors, logs, and
warnings. The group contains an `overview`, a `team-a` view, and a `route` view.

Run and replay it with:

```bash
bash tools/compatibility/visual_evidence.sh
python3 -B tools/compatibility/visual_evidence.py /path/to/visual.XXXXXXXX/evidence
```

The measured run captured revision 7. In the overview, `route-03` and
`cover-22` were blocked by `wall-17`. The team view showed `cover-22` and
`route-03` while `spawn-b` was blocked by `wall-17`. The route view showed
`cover-22`, while `spawn-a` was blocked by `wall-17` and `route-03` was blocked
by `cover-22`. The checker compares each visible sample against its rendered
object color and each occluded sample against its blocking object's color.

The runner copies the evidence four times and applies one corruption to each
copy. Stale revision, missing visible ID, missing occlusion witness, and a
broken PNG all fail replay. The [evidence summary](../evidence/grouped-visual-evidence.json)
records the hashes and the boundary. The PNGs remain in the private cache.
This fixture tests the evidence contract only. It does not establish Warband
visibility, `.sco` semantics, Native or WSE2 behavior, Windows acceptance, or
human Battle balance.
