#!/usr/bin/env python3
"""THROWAWAY headless MVP. All scene operations belong to the real MCP server."""

import argparse
import json
import math
import select
import subprocess
import sys
import uuid
from pathlib import Path


INITIALIZE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "throwaway-headless-mvp", "version": "1"},
}


def emit(command, **data):
    print("MVP " + json.dumps({"command": command, **data}, sort_keys=True,
                              separators=(",", ":"), allow_nan=False), flush=True)


class CommandError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message


class ToolError(Exception):
    def __init__(self, data):
        self.data = data


class Client:
    def __init__(self, dll, project, source):
        self.process = subprocess.Popen(
            ["dotnet", dll, "--headless", project, "--import", source],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1,
        )
        self.number = 0

    def send(self, method, params, request_id=None):
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        if request_id is not None:
            message["id"] = request_id
        self.process.stdin.write(json.dumps(message, allow_nan=False) + "\n")
        self.process.stdin.flush()

    def rpc(self, method, params=None):
        self.number += 1
        request_id = self.number
        self.send(method, params or {}, request_id)
        if not select.select([self.process.stdout], [], [], 30)[0]:
            raise RuntimeError("MCP response timed out")
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("MCP server closed stdout")
        response = json.loads(line)
        if response.get("id") != request_id or response.get("jsonrpc") != "2.0":
            raise RuntimeError("Invalid MCP response")
        if "error" in response:
            error = response["error"]
            raise RuntimeError(f"JSON-RPC {error['code']}: {error['message']}")
        return response["result"]

    def initialize(self):
        result = self.rpc("initialize", INITIALIZE)
        if result["protocolVersion"] != INITIALIZE["protocolVersion"]:
            raise RuntimeError("MCP protocol mismatch")
        self.send("notifications/initialized", {})

    def call(self, name, **arguments):
        result = self.rpc("tools/call", {"name": name, "arguments": arguments})
        data = result["structuredContent"]
        if result["isError"]:
            raise ToolError(data)
        return data

    def write(self, name, revision, session_id, **arguments):
        return self.call(name, expected_revision=revision, session_id=session_id, **arguments)

    def close(self):
        if self.process.returncode is None:
            self.process.stdin.close()
            self.process.wait(timeout=10)
        error = self.process.stderr.read()
        if self.process.returncode != 0:
            raise RuntimeError(error.strip() or "MCP server failed")


class Mvp:
    def __init__(self, dll, project, source):
        self.project = Path(project)
        self.client = Client(dll, project, source)
        self.client.initialize()
        self.pending = None
        self.page = None
        self.limit = 20
        self.session_id = None
        self.revision = None
        self.summary = None
        self.read_summary()

    def read_summary(self):
        summary = self.client.call("read")
        if self.session_id is not None and summary["session_id"] != self.session_id:
            raise RuntimeError("MCP session changed")
        self.session_id = summary["session_id"]
        self.revision = summary["revision"]
        self.summary = summary
        return summary

    def read_page(self, offset, limit):
        page = self.client.call(
            "read_objects", kind="Prop", expected_revision=self.revision,
            offset=offset, limit=limit,
        )
        self.page = page
        self.limit = page["limit"]
        return page

    def refresh_write(self, command, result):
        self.read_summary()
        if self.summary["revision"] != result["revision"] or self.summary["content_hash"] != result["content_hash"]:
            raise RuntimeError("Committed state refresh mismatch")
        offset = self.page["offset"] if self.page is not None else 0
        page = self.read_page(offset, self.limit)
        emit(command, revision=self.summary["revision"], content_hash=self.summary["content_hash"],
             validation=self.summary["validation"], session_id=self.session_id, page=page)

    def props(self, command, offset=0, limit=20):
        emit(command, **self.read_page(offset, limit))

    def move(self, parts):
        if self.page is None:
            raise CommandError("no_page", "run props first")
        try:
            index = int(parts[0])
            distances = [float(value) for value in parts[1:]]
        except ValueError:
            raise CommandError("invalid_command", "move requires PAGE_NUMBER DX DY DZ")
        if not 1 <= index <= len(self.page["objects"]):
            raise CommandError("invalid_page_number", "choose a number from the current props page")
        if not all(math.isfinite(value) for value in distances):
            raise CommandError("invalid_position", "offsets must be finite")
        prop = self.page["objects"][index - 1]
        original = dict(prop["position"])
        candidate = {axis: original[axis] + distance for axis, distance in zip(("x", "y", "z"), distances)}
        if not all(math.isfinite(value) for value in candidate.values()):
            raise CommandError("invalid_position", "candidate position must be finite")
        preview = self.client.write(
            "preview", self.revision, self.session_id,
            object_id=prop["id"], position=candidate,
        )
        self.pending = preview
        emit("move", preview_id=preview["preview_id"], revision=preview["revision"],
             content_hash=preview["content_hash"], object_id=preview["object_id"],
             original=original, candidate=preview["position"],
             ai_mesh_stale=preview["validation"]["ai_mesh_stale"], validation=preview["validation"])

    def commit(self):
        if self.pending is None:
            raise CommandError("no_preview", "run move before commit; a preview alone never commits")
        result = self.client.write(
            "commit", self.revision, self.session_id, preview_id=self.pending["preview_id"],
        )
        self.pending = None
        self.refresh_write("commit", result)

    def undo(self):
        result = self.client.write("undo", self.revision, self.session_id)
        self.pending = None
        self.refresh_write("undo", result)

    def export(self):
        report = self.client.write("export", self.revision, self.session_id)
        validated = self.client.call("validate", expected_revision=report["revision"], run_id=report["run_id"])
        if validated != report:
            raise RuntimeError("Export validation mismatch")
        run = self.project / ("staging-" + str(uuid.UUID(report["run_id"])))
        artifact = run / report["artifact"]
        emit("export", report=report, artifact_path=str(artifact),
             validation_path=str(run / "validation.json"), validated=True)

    def run(self):
        while True:
            line = sys.stdin.readline()
            if not line:
                return
            parts = line.split()
            if not parts:
                continue
            name, args = parts[0], parts[1:]
            try:
                if name == "summary" and not args:
                    emit("summary", **self.read_summary())
                elif name == "props" and len(args) <= 1:
                    limit = integer(args[0], 1, 200) if args else 20
                    self.props("props", 0, limit)
                elif name == "next" and not args:
                    if self.page is None:
                        raise CommandError("no_page", "run props first")
                    if self.page["next_offset"] is None:
                        raise CommandError("no_next_page", "the current page is the last page")
                    self.props("next", self.page["next_offset"], self.limit)
                elif name == "offset" and len(args) == 1:
                    self.props("offset", integer(args[0], 0, 2**63 - 1), self.limit)
                elif name == "move" and len(args) == 4:
                    self.move(args)
                elif name == "commit" and not args:
                    self.commit()
                elif name == "undo" and not args:
                    self.undo()
                elif name == "export" and not args:
                    self.export()
                elif name == "help" and not args:
                    emit("help", commands=[
                        "summary", "props [limit:1-200]", "next", "offset N",
                        "move PAGE_NUMBER DX DY DZ", "commit", "undo", "export", "help", "quit",
                    ])
                elif name == "quit" and not args:
                    return
                else:
                    raise CommandError("invalid_command", "type help for the command list")
            except ToolError as error:
                emit("error", requested=name, **error.data)
            except CommandError as error:
                emit("error", requested=name, code=error.code, message=error.message)


def integer(text, minimum, maximum):
    try:
        value = int(text)
    except ValueError:
        raise CommandError("invalid_command", "expected an integer")
    if not minimum <= value <= maximum:
        raise CommandError("invalid_command", f"integer must be between {minimum} and {maximum}")
    return value


def main():
    parser = argparse.ArgumentParser(description="THROWAWAY headless MVP")
    parser.add_argument("--dll", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--source", required=True)
    args = parser.parse_args()
    project = Path(args.project).resolve()
    repo = Path(__file__).resolve().parents[2]
    projects = repo / ".temp" / "mvp-prototype" / "projects"
    if project.parent != projects or not project.name.startswith("project.") or project.exists() or project.is_symlink():
        print("MVP requires a new random project directly under .temp/mvp-prototype/projects.", file=sys.stderr)
        return 2
    print("THROWAWAY MVP / Headless only / G2 G3 NOT VERIFIED", flush=True)
    print(f"project: {project}", flush=True)
    print("source: /input/scene.sco (read-only); exports remain under the project staging directory", flush=True)
    print("Type help for commands. Preview never commits; export never targets a game/MOD directory.", flush=True)
    app = Mvp(str(Path(args.dll).resolve()), str(project), args.source)
    try:
        app.run()
    finally:
        app.client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
