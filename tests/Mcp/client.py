"""Drive the installed stdio transport. Only the sandbox passes filesystem paths."""

import json
import select
import subprocess
import sys
import uuid
from pathlib import Path

DLL = sys.argv[1]
SOURCE = sys.argv[2]
INITIALIZE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "mcp-replay", "version": "1"},
}


def command(project, source=None, *, questions_only=False):
    args = ["dotnet", DLL, "--headless", str(project)]
    if questions_only:
        args.append("--questions-only")
    if source:
        args.extend(["--import", str(source)])
    else:
        scene_dir = Path(SOURCE).resolve().parent
        module = scene_dir.parent
        if scene_dir.name.lower() == "sceneobj" and (module / "module.ini").is_file():
            args.extend(["--module-root", str(module)])
    return args


def unavailable(project, source=None):
    result = subprocess.run(command(project, source), input="", text=True, capture_output=True, timeout=15)
    assert result.returncode == 1 and not result.stdout
    assert result.stderr.strip() == "Project unavailable, invalid or already owned."


class Client:
    def __init__(self, project, source=None, *, restore_signals=True, questions_only=False):
        self.process = subprocess.Popen(
            command(project, source, questions_only=questions_only), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, restore_signals=restore_signals
        )
        self.number = 0
        self.questions_only = questions_only

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type is not None:
            self.process.kill()
            self.process.communicate(timeout=10)
        elif self.process.returncode is None:
            out, err = self.process.communicate(timeout=10)
            assert self.process.returncode == 0 and not out and not err

    def send(self, method, params, request_id=None):
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        if request_id is not None:
            message["id"] = request_id
        self.line(json.dumps(message, allow_nan=False))

    def line(self, text):
        self.process.stdin.write(text + "\n")
        self.process.stdin.flush()

    def receive(self, request_id):
        assert select.select([self.process.stdout], [], [], 10)[0], "stdio response timed out"
        line = self.process.stdout.readline()
        assert line, "server closed stdout"
        response = json.loads(line)
        assert response["id"] == request_id and response["jsonrpc"] == "2.0"
        assert ("result" in response) != ("error" in response)
        return response

    def rpc(self, method, params=None, *, error=None, request_id=None):
        self.number += 1
        key = request_id if request_id is not None else self.number
        self.send(method, params if params is not None else {}, key)
        response = self.receive(key)
        if error is not None:
            assert response["error"]["code"] == error
            return
        return response["result"]

    def initialize(self):
        result = self.rpc("initialize", INITIALIZE, request_id="init")
        assert result["protocolVersion"] == INITIALIZE["protocolVersion"]
        assert result["capabilities"] == {"tools": {}}
        self.rpc("tools/list", error=-32002)
        self.send("notifications/initialized", {})
        tools = self.rpc("tools/list")["tools"]
        assert sorted(t["name"] for t in tools) == [
            "answer_question", "ask_question", "cancel_question",
            "catalog", "commit", "decode_terrain", "delete", "duplicate", "entry", "export",
            "height_baseline", "history", "inspect", "line", "lookup_terrain_code", "mesh",
            "orient", "passage", "place", "preview", "probe", "read", "read_delta",
            "read_objects", "read_questions", "redo", "reindex", "resources", "resume", "risk_report",
            "route_check", "savepoint", "savepoints", "terrain", "terrain_brush", "undo", "validate",
        ]
        for tool in tools:
            schema = tool["inputSchema"]
            assert schema["type"] == "object" and not schema["additionalProperties"]
            if tool["name"] in ("preview", "commit", "undo", "redo", "savepoint", "export"):
                assert {"expected_revision", "session_id"} <= set(schema["required"])
            if tool["name"] in ("read", "inspect", "catalog"):
                assert not schema["required"]
            if tool["name"] == "inspect":
                assert set(schema["properties"]) == {"expected_revision", "object_id"}
            if tool["name"] == "catalog":
                assert set(schema["properties"]) == {"expected_revision"}
            if tool["name"] == "decode_terrain":
                assert schema["required"] == ["code"]
                assert set(schema["properties"]) == {"code", "expected_revision"}
                assert schema["properties"]["code"]["type"] == "string"
            if tool["name"] == "probe":
                assert schema["required"] == ["x", "y", "surface"]
                assert set(schema["properties"]) == {
                    "x", "y", "surface", "expected_revision", "code", "face"
                }
                assert schema["properties"]["surface"]["enum"] == ["ground", "water", "nav", "model"]
                assert all(schema["properties"][key]["type"] == "number" for key in ("x", "y"))
            if tool["name"] == "risk_report":
                assert not schema["required"]
                assert set(schema["properties"]) == {"expected_revision", "code"}
                assert schema["properties"]["code"]["type"] == "string"
            if tool["name"] == "lookup_terrain_code":
                assert schema["required"] == ["scene"]
                assert set(schema["properties"]) == {"scene", "expected_revision"}
            if tool["name"] == "height_baseline":
                assert not schema["required"]
                assert set(schema["properties"]) == {
                    "code", "scene", "confirmed_code", "expected_revision", "limit", "offset",
                }
                assert schema["properties"]["confirmed_code"]["type"] == "string"
            if tool["name"] == "route_check":
                assert not schema["required"]
                assert set(schema["properties"]) == {"expected_revision", "code"}
        if self.questions_only:
            return {}
        scene = self.call("read")
        self.owner = scene["session_id"]
        uuid.UUID(self.owner)
        return scene

    def call(self, tool_name, *, error=None, **args):
        params = {"name": tool_name, "arguments": args}
        if isinstance(error, int):
            return self.rpc("tools/call", params, error=error)
        result = self.rpc("tools/call", params)
        assert result["isError"] == (error is not None)
        data = result["structuredContent"]
        assert result["content"][0]["type"] == "text"
        assert json.loads(result["content"][0]["text"]) == data
        if error is not None:
            assert data["code"] == error and "gates" not in data, (tool_name, error, data["code"])
        return data

    def write(self, name, revision, **args):
        args.setdefault("session_id", self.owner)
        return self.call(name, expected_revision=revision, **args)

    def preview(self, revision, prop, distance, **args):
        position = dict(prop["position"])
        position["x"] += distance
        return self.write("preview", revision, object_id=prop["id"], position=position, **args)

    def commit(self, revision, preview, **args):
        return self.write("commit", revision, preview_id=preview["preview_id"], **args)

    def verify(self, report, **args):
        return self.call("validate", expected_revision=report["revision"], run_id=report["run_id"], **args)
