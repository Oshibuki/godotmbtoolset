#!/usr/bin/env python3
"""Local HTTP/WebSocket adapter layer for the Godot map editor.

Exposes the same bounded MapCore MCP tools to other local clients over HTTP
and WebSocket. Each request creates a fresh MCP stdio session against the
real Mcp.dll. Only the bounded tool allowlist is exposed; no full-scene
dump or unbounded reads. This is a local-only adapter — no authentication,
no remote access, loopback bind only.
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
MCP_DLL = str(REPO / "src/Mcp/bin/Release/net8.0/Mcp.dll")
SDK = os.path.expanduser("~/.cache/godotmbtoolset/spike-451/sdk")
SOURCE = os.path.expanduser(
    "~/.steam/steam/steamapps/common/MountBlade Warband/Modules/Native/SceneObj/scn_multi_scene_1.sco")

# Bounded tool allowlist — only safe read + single-object write tools.
QUESTION_TOOLS = {"ask_question", "read_questions", "answer_question", "cancel_question"}
ALLOWED_TOOLS = {
    "ask_question", "read_questions", "answer_question", "cancel_question",
    "read", "read_objects", "read_delta", "history", "savepoints",
    "terrain", "resources", "mesh", "inspect", "catalog",
    "preview", "commit", "undo", "redo", "savepoint", "resume",
    "duplicate", "delete", "validate", "export",
}


class McpBridge:
    """One MCP stdio bridge per request; closes when the request ends."""

    def __init__(self, project_dir: str, source_path: str, questions_only=False):
        self.project = str(Path(project_dir).resolve())
        self.source = source_path
        env = dict(os.environ)
        env["DOTNET_ROOT"] = SDK
        env["DOTNET_NOLOGO"] = "1"
        env["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
        command = [str(Path(SDK) / "dotnet"), str(Path(MCP_DLL).resolve()), "--headless", self.project]
        if questions_only:
            command += ["--questions-only"]
        # Only pass --import if the project doesn't already have a project.json.
        if not questions_only and self.source and Path(self.source).is_file() and not Path(self.project, "project.json").exists():
            command += ["--import", str(Path(self.source).resolve())]
        self.proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env, text=True, encoding="utf-8", bufsize=1,
            cwd=str(Path(MCP_DLL).parent),
        )
        self._write_initialize()

    def _send(self, req):
        self.proc.stdin.write(json.dumps(req, allow_nan=False) + "\n")
        self.proc.stdin.flush()

    def _recv(self):
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP process closed unexpectedly")
        return json.loads(line)

    def _write_initialize(self):
        self._send({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                             "clientInfo": {"name": "http-adapter", "version": "1"}}})
        resp = self._recv()
        self.session_id = resp.get("result", {}).get("session_id", "")
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return resp

    def call(self, tool: str, args: dict):
        if tool not in ALLOWED_TOOLS:
            return {"error": {"code": "tool_not_allowed", "message": f"Tool '{tool}' is not exposed by the local adapter."}}
        # Inject the MCP session owner into write-capable tool calls.
        if tool in ("preview", "commit", "undo", "redo", "savepoint", "duplicate", "delete", "export"):
            args.setdefault("session_id", self.session_id)
        self._send({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": tool, "arguments": args}})
        result = self._recv()
        return result

    def close(self):
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


# Per-project lock so concurrent HTTP requests serialize on the MCP session.
_project_locks = {}
_locks_mutex = threading.Lock()


def _get_lock(project: str) -> threading.Lock:
    with _locks_mutex:
        if project not in _project_locks:
            _project_locks[project] = threading.Lock()
        return _project_locks[project]


class AdapterHandler(BaseHTTPRequestHandler):
    bridge = None

    def log_message(self, fmt, *args):
        pass  # Quiet — request logging is the caller's job.

    def _send_json(self, code: int, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/health":
            self._send_json(200, {"status": "ok", "adapter": "godot-map-http", "tools": sorted(ALLOWED_TOOLS)})
            return
        if path == "/tools":
            self._send_json(200, {"tools": sorted(ALLOWED_TOOLS)})
            return
        self._send_json(404, {"error": {"code": "not_found", "message": "Unknown endpoint."}})

    def do_POST(self):
        path = self.path.split("?")[0]
        if path != "/call":
            self._send_json(404, {"error": {"code": "not_found", "message": "Unknown endpoint."}})
            return
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            self._send_json(400, {"error": {"code": "bad_json", "message": "Request body is not valid JSON."}})
            return
        tool = str(body.get("tool", ""))
        args = body.get("arguments", {})
        if not isinstance(args, dict):
            args = {}
        if tool not in ALLOWED_TOOLS:
            self._send_json(403, {"error": {"code": "tool_not_allowed", "message": f"Tool '{tool}' is not exposed."}})
            return
        project = str(body.get("project", ""))
        source = str(body.get("source", SOURCE))
        if not project:
            self._send_json(400, {"error": {"code": "missing_project", "message": "The project directory is required."}})
            return
        lock = _get_lock(project)
        with lock:
            bridge = McpBridge(project, source, questions_only=tool in QUESTION_TOOLS)
            try:
                result = bridge.call(tool, args)
            except Exception as exc:
                self._send_json(502, {"error": {"code": "mcp_error", "message": str(exc)}})
                return
            finally:
                bridge.close()
        self._send_json(200, result)


def main():
    parser = argparse.ArgumentParser(description="Local HTTP adapter for MapCore MCP tools")
    parser.add_argument("--port", type=int, default=8765, help="HTTP listen port (default 8765)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default 127.0.0.1 loopback)")
    parser.add_argument("--project", required=True, help="Private MapCore project directory")
    parser.add_argument("--source", default=SOURCE, help="Source SCO path")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), AdapterHandler)
    print(json.dumps({
        "status": "listening",
        "host": args.host, "port": args.port, "project": args.project,
        "tools": sorted(ALLOWED_TOOLS),
    }), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
