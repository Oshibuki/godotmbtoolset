"""Capture numbered evidence in the disposable project. Probe retries use separate RPC IDs."""

import json
import os
import select
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

kind = None
child = None
editor = None
headers = {}
n = 0
query = 'nodes | where name == "Wall" | select name Position'


def start():
    with open("../editor.log", "a") as log:
        return subprocess.Popen(
            [
                os.environ["GODOT"],
                "--editor",
                "--path",
                ".",
                "--audio-driver",
                "Dummy",
                "Main.tscn",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )


def rpc(method, params, timeout=20):
    global n
    n += 1
    request = {"jsonrpc": "2.0", "method": method, "params": params}
    if not method.startswith("notifications/"):
        request["id"] = n
    body = json.dumps(request).encode()
    message = {}
    if kind == "ivan":
        with urllib.request.urlopen(
            urllib.request.Request("http://127.0.0.1:8080/mcp", body, headers),
            timeout=timeout,
        ) as response:
            if response.headers.get("Mcp-Session-Id"):
                headers["Mcp-Session-Id"] = response.headers["Mcp-Session-Id"]
            if "id" not in request:
                return None
            if response.headers.get_content_type() == "application/json":
                message = json.load(response)
            else:
                for line in response:
                    if line.startswith(b"data:"):
                        message = json.loads(line[5:])
                        if message.get("id") == n:
                            break
    else:
        if child is None or child.stdin is None or child.stdout is None:
            raise RuntimeError("bridge is not running")
        child.stdin.write(body + b"\n")
        if "id" not in request:
            return None
        deadline = time.monotonic() + timeout
        while True:
            if not select.select([child.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
                raise TimeoutError(method)
            line = child.stdout.readline()
            if not line:
                raise RuntimeError("bridge closed")
            message = json.loads(line)
            if message.get("id") == n:
                break
    if message.get("id") != n:
        raise RuntimeError("mismatched reply id")
    if "error" in message:
        raise RuntimeError(f"RPC {method} failed at request {n}")
    return message["result"]


def connect():
    global child, headers
    if kind == "ivan":
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
    else:
        name = {
            "np": "@npgamedev/godot-mcp-server",
            "sat": "@satelliteoflove/godot-mcp",
        }[kind]
        with open("../bridge.log", "a") as log:
            child = subprocess.Popen(
                [
                    "node",
                    f"/deps/bridges/node_modules/{name}/dist/{'cli' if kind == 'sat' else 'index'}.js",
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log,
                bufsize=0,
            )

    deadline = time.monotonic() + 35
    last_error = None
    while time.monotonic() < deadline:
        try:
            server_info = rpc(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "fixture", "version": "1"},
                },
                timeout=4,
            )["serverInfo"]
            print(f"BRIDGE_READY {kind} {server_info}")
            break
        except (OSError, RuntimeError) as exc:
            last_error = exc
            time.sleep(0.25)
    else:
        raise RuntimeError(f"bridge did not become ready: {last_error}")
    rpc("notifications/initialized", {})


def response_payload(data):
    for block in data.get("content", []):
        if block.get("type") == "text":
            text = block.get("text", "")
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text
    return None


def record(step, name, data):
    Path(f"../{step}-{name}.json").write_text(json.dumps(data), encoding="utf-8")
    print(step, name, "error" if data.get("isError") else "response")


def call(step, name, **args):
    result = rpc("tools/call", {"name": name, "arguments": args})
    record(step, name, result)
    if result.get("isError") and step != "stale":
        raise RuntimeError(f"tool failed, see {step}-{name}.json")


def read():
    name, args = {
        "np": ("node_get_property", {"node_path": "./Wall", "property": "position"}),
        "sat": ("godot_node_read", {"action": "get_properties", "node_path": "Wall"}),
        "ivan": ("rql-query", {"query": query}),
    }[kind]
    return name, rpc("tools/call", {"name": name, "arguments": args}, timeout=18)


def wait_for_editor(expected):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if editor.poll() is not None:
            raise RuntimeError("editor exited during startup")
        try:
            name, result = read()
            payload = response_payload(result)
            if not result.get("isError"):
                if kind == "ivan" and f"Wall|{expected}" in str(payload).splitlines():
                    return name, result
                if isinstance(payload, dict):
                    value = payload.get("value", payload.get("position"))
                    if (
                        isinstance(value, dict)
                        and tuple(value.get(axis) for axis in "xyz") == expected
                    ):
                        return name, result
        except (OSError, RuntimeError):
            pass
        time.sleep(0.2)
    raise TimeoutError(f"editor Wall position {expected}")


def wait_log(marker):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        if marker in Path("../editor.log").read_text(errors="replace"):
            return
        if editor.poll() is not None:
            break
        time.sleep(0.1)
    raise TimeoutError(marker)


def move(step, x):
    if kind == "ivan":
        call(
            step,
            "rql-mutate",
            query=f'nodes | where name == "Wall" | set Position = [{x}, 0, 0]',
        )
    elif kind == "np":
        call(
            step,
            "node_set_property",
            node_path="./Wall",
            property="position",
            value={"type": "Vector3", "x": x, "y": 0, "z": 0},
        )
    else:
        call(
            step,
            "godot_node_edit",
            action="update",
            node_path="Wall",
            properties={"position": {"x": x, "y": 0, "z": 0}},
        )


def save(step):
    if kind == "ivan":
        call(step, "rql-mutate", query="editor | call SaveScene()")
    elif kind == "np":
        call(step, "editor_save_scene")
    else:
        call(step, "godot_scene", action="save")


def run_ivan():
    call(4, "rql-query", query=query)
    move(5, 1)
    call(6, "rql-query", query=query)
    save(7)
    call(8, "screenshot-viewport", mode="3d")
    call(9, "game-run", seconds=1)


def run_np():
    call(4, "node_get_property", node_path="./Wall", property="metadata/object_id")
    move(5, 1)
    call(6, "node_get_property", node_path="./Wall", property="position")
    call(7, "node_get_property", node_path="./Wall", property="metadata/object_id")
    call(8, "discover_tools", request="runtime_advanced")
    call(9, "discover_tools", request="spike_extension")
    Path("../advanced.json").write_text(json.dumps(rpc("tools/list", {})["tools"]))
    call("stale", "spike_fixture_state", expected_revision=6)
    call("extension", "spike_fixture_state", expected_revision=7)
    subprocess.run(["node", "/test/direct_np_client.mjs"], check=True, timeout=20)
    save(10)
    call(11, "game_start")
    wait_log("SPIKE ready")
    call(12, "runtime_screenshot", image_response_mode="inline")
    call(
        13,
        "input_simulate",
        events=[
            {"event_type": "key", "event_data": {"keycode": 32, "pressed": b}}
            for b in (True, False)
        ],
    )
    wait_log("SPIKE space")
    call(14, "runtime_get_node_state", node_path="/root/Main/Wall")
    call(15, "debugger_get_log", limit=10)
    call(16, "game_stop")


def run_sat():
    call(4, "godot_node_read", action="get_properties", node_path="Wall")
    move(5, 1)
    call(6, "godot_node_read", action="get_properties", node_path="Wall")
    save(7)
    call(8, "godot_editor_edit", action="run")
    wait_log("Game bridge: ready to drive")
    call(9, "godot_editor_read", action="screenshot_game")
    call(
        10,
        "godot_input",
        action="sequence",
        inputs=[{"key": "Space", "duration_ms": 100}],
    )
    wait_log("SPIKE space")
    call(11, "godot_runtime_state", action="digest", paths=["/root/Main/Wall"])
    call(12, "godot_editor_read", action="get_log_messages", limit=12)
    call(13, "godot_game_time", action="freeze")
    call(14, "godot_game_time", action="step", frames=2)
    call(15, "godot_game_time", action="thaw")
    call(16, "godot_editor_edit", action="stop")


def observe_projection(x, revision):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        for line in Path("../editor-states.jsonl").read_text().splitlines(keepends=True):
            if not line.endswith("\n"):
                continue
            state = json.loads(line)
            if (
                state["pid"] == editor.pid
                and state["position"] == [x, 0, 0]
                and state["scene_revision"] == revision
            ):
                return
        time.sleep(0.05)
    raise TimeoutError(f"missing projection x={x}, revision={revision}")


def interrupt_projection():
    observe_projection(0, 7)
    move("first", 1)
    record("moved", *read())
    observe_projection(1, 7)
    save("save")
    shutil.copyfile("Main.tscn", "../saved.tscn")
    move("second", 2)
    record("pending", *read())
    observe_projection(2, 8)
    shutil.copyfile("Main.tscn", "../pending.tscn")


def headless_control():
    shutil.copyfile("Main.tscn", "../control/Main.tscn")
    shutil.copyfile(".godot/uid_cache.bin", "../control/.godot/uid_cache.bin")
    with open("../control.log", "w") as log:
        subprocess.run(
            [
                os.environ["GODOT"],
                "--headless",
                "--path",
                "../control",
                "--quit-after",
                "3",
                "--",
                "--spike-headless-move",
            ],
            env={
                k: v
                for k, v in os.environ.items()
                if k != "DISPLAY" and not k.startswith("GODOT_MCP_")
            },
            timeout=20,
            check=True,
            stdout=log,
            stderr=subprocess.STDOUT,
        )


def main():
    global editor
    recovery = "--recovery" in sys.argv[2:]
    if recovery:
        Path("../editor-states.jsonl").touch()
    editor = start()
    connect()
    record("initial", *wait_for_editor((0, 0, 0)))
    tools = rpc("tools/list", {})["tools"]
    Path("../tools.json").write_text(json.dumps(tools), encoding="utf-8")
    if recovery:
        interrupt_projection()
    else:
        {"ivan": run_ivan, "np": run_np, "sat": run_sat}[kind]()

    editor.kill()
    editor.wait()
    offline_step = 10 if kind == "ivan" else 17
    try:
        record(offline_step, *read())
    except TimeoutError:
        if kind != "ivan":
            raise
        print("offline error TimeoutError")

    if recovery:
        headless_control()
    editor = start()
    record(offline_step + 1, *wait_for_editor((1, 0, 0)))
    if recovery:
        observe_projection(1, 7)


if __name__ == "__main__":
    kind = sys.argv[1]
    try:
        main()
    finally:
        for process in (editor, child):
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
