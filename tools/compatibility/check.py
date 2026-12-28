"""Replay one Linux fixture run without starting Godot or connecting to a bridge."""

import argparse
import base64
import hashlib
import io
import json
import re
import sys
from pathlib import Path

from PIL import Image

READY = "SPIKE ready 7 wall-17 (1, 0, 0)"
WALL = "/root/Main/Wall"
ORIGIN = (0, 0, 0)
MOVED = (1, 0, 0)
SPACE = (0, 1, 0)


def require(condition, label):
    if not condition:
        raise ValueError(label)


def check_headless(directory: Path):
    lines = (directory / "game.log").read_text().splitlines()
    require("SPIKE ready 7 wall-17 (0, 0, 0)" in lines, "initial headless state")


def check_saved_scene(path: Path):
    nodes = {}
    for section in re.split(r"(?m)^\[", path.read_text()):
        header, _, body = section.partition("\n")
        if match := re.match(r'node name="(Main|Wall)" ', header):
            name = match[1]
            require(name not in nodes, f"duplicate node {name}")
            nodes[name] = body.splitlines()
    require("metadata/scene_revision = 7" in nodes["Main"], "saved Main revision")
    require('metadata/object_id = "wall-17"' in nodes["Wall"], "saved Wall ID")
    transform = "transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0)"
    require(transform in nodes["Wall"], "saved Wall transform")


def xyz(value):
    return value["x"], value["y"], value["z"]


class Run:
    def __init__(self, directory):
        self.directory = directory
        self.tools = {tool["name"] for tool in self.load("tools.json")}

    def load(self, name):
        return json.loads((self.directory / name).read_text())

    def result(self, step, tool, *, error=False):
        require(tool in self.tools, f"{tool} missing from tool list")
        name = f"{step}-{tool}.json"
        result = self.load(name)
        require(result.get("isError", False) is error, f"{name} unexpected error status")
        return result

    def text(self, step, tool, *, error=False):
        result = self.result(step, tool, error=error)
        item = result["content"][0]
        require(item["type"] == "text", f"{step}-{tool} expected text")
        value = item["text"]
        if value.startswith("{"):
            value = json.loads(value)
            require(value.get("success", not error) is not error, f"{step}-{tool} status")
            if "structuredContent" in result:
                require(
                    result["structuredContent"] == value,
                    f"{step}-{tool} conflicting data",
                )
        return value

    def png(self, step, tool, source):
        result = self.result(step, tool)
        (image,) = [item for item in result["content"] if item["type"] == "image"]
        require(image["mimeType"] == "image/png", "screenshot MIME type")
        raw = base64.b64decode(image["data"], validate=True)
        with Image.open(io.BytesIO(raw), formats=["PNG"]) as png:
            png.verify()
        with Image.open(io.BytesIO(raw), formats=["PNG"]) as png:
            png.load()
            if source == "playtest":
                require(png.size == (640, 360), "unexpected game viewport size")
            return {
                "source": source,
                "size": png.size,
                "sha256": hashlib.sha256(raw).hexdigest(),
            }


def check_extension(run):
    tool = "spike_fixture_state"
    if (
        tool not in run.tools
        and not (run.directory / "project/MCPToolkitSpikeExtension.gd").exists()
    ):
        return None
    groups = run.text(9, "discover_tools")["groups"]
    require(
        any(g["name"] == "spike_extension" and g["status"] == "activated" for g in groups),
        "extension discovery",
    )
    state = run.text("extension", tool)
    require(
        state["success"] is True
        and state["object_id"] == "wall-17"
        and state["scene_revision"] == 7
        and xyz(state["position"]) == MOVED,
        "extension readback",
    )
    stale = run.text("stale", tool, error=True)
    require(
        stale["success"] is False and stale["code"] == "STALE_REVISION",
        "stale revision",
    )
    direct = run.load("direct-bridge.json")
    require(
        direct["state"] == state and direct["stale"] == stale,
        "WebSocket and MCP disagree",
    )
    return {"state": state, "stale": stale["code"], "direct_matches_mcp": True}


def check_np(run):
    read = "node_get_property"
    if (run.directory / "project/MCPToolkitSpikeExtension.gd").exists():
        require(xyz(run.text("initial", read)["value"]) == ORIGIN, "initial editor position")
    require(run.text(4, read)["value"] == "wall-17", "initial Wall ID")
    require(run.text(5, "node_set_property")["success"] is True, "move Wall")
    require(xyz(run.text(6, read)["value"]) == MOVED, "editor position")
    require(run.text(7, read)["value"] == "wall-17", "moved Wall ID")
    groups = run.text(8, "discover_tools")["groups"]
    require(any(g["name"] == "runtime_advanced" for g in groups), "runtime discovery")
    run.tools.update(tool["name"] for tool in run.load("advanced.json"))
    extension = check_extension(run)
    require(run.text(10, "editor_save_scene")["path"] == "res://Main.tscn", "scene save")
    require(run.text(11, "game_start")["runtime_ready"] is True, "game start")
    png = run.png(12, "runtime_screenshot", "playtest")
    require(run.text(13, "input_simulate")["events_processed"] == 2, "key press/release")
    state = run.text(14, "runtime_get_node_state")
    props = state["properties"]
    require(state["path"] == WALL and props["metadata/object_id"] == "wall-17", "runtime ID")
    require(xyz(props["position"]) == SPACE, "runtime position after Space")
    log = run.text(15, "debugger_get_log")["lines"]
    require(READY in log and "SPIKE space" in log, "debugger fixture messages")
    require(run.text(16, "game_stop")["was_running"] is True, "game stop")
    require(xyz(run.text(18, read)["value"]) == MOVED, "reopened Wall position")
    return {
        "png": png,
        "input_effect": True,
        "mcp_log_has_fixture_output": True,
        "extension": extension,
    }


def check_sat(run):
    read = "godot_node_read"
    for step, expected in [(4, ORIGIN), (6, MOVED), (18, MOVED)]:
        props = run.text(step, read)
        require(props["metadata/object_id"] == "wall-17", f"{step} Wall ID")
        require(xyz(props["position"]) == expected, f"{step} Wall position")
    require("Updated node: Wall" in run.text(5, "godot_node_edit"), "move Wall")
    require("Saved scene: res://Main.tscn" in run.text(7, "godot_scene"), "scene save")
    require("Running project" in run.text(8, "godot_editor_edit"), "game start")
    png = run.png(9, "godot_editor_read", "playtest")
    require("[key:Space]" in run.text(10, "godot_input"), "Space input")
    entities = run.text(11, "godot_runtime_state")["entities"]
    positions = [xyz(e["pos"]) for e in entities if e["path"] == WALL]
    require(positions == [SPACE], "runtime position after Space")
    log = run.text(12, "godot_editor_read")["messages"]
    editor = (run.directory / "editor.log").read_text().splitlines()
    require(READY in editor and "SPIKE space" in editor, "editor fixture messages")
    require(run.text(13, "godot_game_time").startswith("Frozen."), "freeze")
    step = run.text(14, "godot_game_time")
    require(step["completed"] and step["frozen"] and step["frames"] == 2, "two-frame step")
    require(run.text(15, "godot_game_time").startswith("Thawed"), "thaw")
    require("Stopped project" in run.text(16, "godot_editor_edit"), "game stop")
    return {
        "png": png,
        "input_effect": True,
        "two_frame_step": True,
        "mcp_log_has_fixture_output": READY in str(log),
        "x11_bad_window": "BadWindow" in str(log),
    }


def check_ivan(run):
    for step, expected in [(4, ORIGIN), (6, MOVED), (11, MOVED)]:
        lines = run.text(step, "rql-query").splitlines()
        require(f"Wall|{expected}" in lines, f"{step} Wall position")
    require("|Position|(0, 0, 0)|(1, 0, 0)" in run.text(5, "rql-mutate"), "move Wall")
    require("saved to disk: res://Main.tscn" in run.text(7, "rql-mutate"), "scene save")
    png = run.png(8, "screenshot-viewport", "editor")
    log = run.text(9, "game-run")
    require(
        "exit code 0, 0 error(s)" in log and READY in log.splitlines(),
        "game-run output",
    )
    return {
        "png": png,
        "input_effect": None,
        "mcp_log_has_fixture_output": True,
    }


CHECKS = {"np": check_np, "sat": check_sat, "ivan": check_ivan}


def check_disconnect(candidate, run):
    if candidate == "np":
        error = run.text(17, "node_get_property", error=True)
        require(error["code"] == "DISCONNECTED", "offline read")
        return error["code"]
    if candidate == "sat":
        error = run.text(17, "godot_node_read", error=True)
        require("Not connected to Godot" in error, "offline read")
        return "not connected"
    lines = (run.directory / "run.log").read_text().splitlines()
    require(
        "offline error TimeoutError" in lines
        and not (run.directory / "10-rql-query.json").exists(),
        "offline timeout",
    )
    return "timeout"


def check_recovery(candidate, run):
    directory = run.directory
    pending = (2, 0, 0)
    for step, position in [
        ("initial", ORIGIN),
        ("moved", MOVED),
        ("pending", pending),
        (11 if candidate == "ivan" else 18, MOVED),
    ]:
        if candidate == "np":
            actual = xyz(run.text(step, "node_get_property")["value"])
        elif candidate == "sat":
            data = run.text(step, "godot_node_read")
            require(data["metadata/object_id"] == "wall-17", f"{step} Wall ID")
            actual = xyz(data["position"])
        else:
            lines = run.text(step, "rql-query").splitlines()
            require(lines[-1:] == [f"Wall|{position}"], f"{step} Wall position")
            continue
        require(actual == position, f"{step} Wall position")

    for step, old, new in [("first", ORIGIN, MOVED), ("second", MOVED, pending)]:
        if candidate == "np":
            require(run.text(step, "node_set_property")["success"] is True, step)
        elif candidate == "sat":
            require("Updated node: Wall" in run.text(step, "godot_node_edit"), step)
        else:
            require(f"|Position|{old}|{new}" in run.text(step, "rql-mutate"), step)
    if candidate == "np":
        saved = run.text("save", "editor_save_scene")["path"] == "res://Main.tscn"
    elif candidate == "sat":
        saved = "Saved scene: res://Main.tscn" in run.text("save", "godot_scene")
    else:
        saved = "saved to disk: res://Main.tscn" in run.text("save", "rql-mutate")
    require(saved, "explicit scene save")

    states = [
        json.loads(line) for line in (directory / "editor-states.jsonl").read_text().splitlines()
    ]
    pids = [state.pop("pid") for state in states]
    require(
        len(pids) == 4 and pids[:3] == [pids[0]] * 3 and pids[3] != pids[0],
        "editor restart",
    )
    require(
        states
        == [
            {
                "object_id": "wall-17",
                "position": list(position),
                "scene_revision": revision,
            }
            for position, revision in [
                (ORIGIN, 7),
                (MOVED, 7),
                (pending, 8),
                (MOVED, 7),
            ]
        ],
        "editor projection history",
    )

    scene = (directory / "saved.tscn").read_bytes()
    for path in ("pending.tscn", "control/Main.tscn", "project/Main.tscn"):
        require((directory / path).read_bytes() == scene, f"saved scene changed at {path}")
    control = (directory / "control.log").read_text().splitlines()
    require(
        [line for line in control if line.startswith("SPIKE ")]
        == [READY, "SPIKE headless 8 wall-17 (2, 0, 0)"],
        "explicit headless control",
    )
    require(
        not any("ERROR:" in line or "invalid UID" in line for line in control),
        "control diagnostics",
    )
    project = (directory / "control/project.godot").read_text()
    require(
        "[autoload]" not in project and "[editor_plugins]" not in project,
        "control plugins",
    )
    return {
        "projection": states,
        "saved_bytes_unchanged": True,
        "explicit_headless_move": True,
        "transaction_rollback": None,
    }


def check(candidate, directory, recovery=False):
    check_headless(directory)
    check_saved_scene(directory / "project/Main.tscn")
    run = Run(directory)
    disconnect = check_disconnect(candidate, run)
    if recovery:
        result = check_recovery(candidate, run)
    else:
        result = CHECKS[candidate](run)
        result["saved_scene_runtime"] = True
    editor = (directory / "editor.log").read_text(errors="replace")
    diagnostics = [
        label
        for label in (
            "BadWindow",
            "ERR_CANT_OPEN",
            "Unreferenced static string",
            "Do not use progress dialog",
        )
        if label in editor
    ]
    return dict(
        candidate=candidate,
        headless_initial=True,
        editor_move_readback=True,
        saved_id_and_revision=True,
        disconnect=disconnect,
        read_after_restart=True,
        editor_diagnostics=diagnostics,
        **result,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=CHECKS)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--recovery", action="store_true", help="check the interrupted unsaved move"
    )
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.candidate, args.directory, args.recovery), indent=2))
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        SyntaxError,
    ) as exc:
        sys.exit(f"{args.candidate} check failed: {exc}")
