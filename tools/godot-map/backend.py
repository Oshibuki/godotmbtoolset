#!/usr/bin/env python3
"""One-command bridge from the Godot map prototype to the canonical MapCore MCP server.

Every command opens a fresh stdio MCP session against the real Mcp.dll and uses only its
public tools. The source SCO is read once by `--import`; SCO/BRF parsing and serialization
stay inside MapCore. Read-only module DDS diffuse textures are converted by the backend
to derived PNG cache files outside the canonical project. Output is one JSON object per
invocation.
"""

import argparse
import hashlib
import json
import math
import os
import select
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

INITIALIZE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "godot-map-prototype", "version": "1"},
}
MCP_TOOLS = sorted([
    "answer_question", "ask_question", "cancel_question", "read_questions",
    "catalog", "commit", "decode_terrain", "delete", "duplicate", "entry", "export",
    "height_baseline", "history", "inspect", "line", "lookup_terrain_code", "mesh", "orient",
    "passage", "place", "preview", "probe", "read", "read_delta", "read_objects", "redo",
    "reindex", "resources", "resume", "risk_report", "route_check", "savepoint", "savepoints",
    "terrain", "terrain_brush", "undo", "validate",
])
NATIVE_SOURCE_SHA = "75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f"
PAGE_LIMIT = 200
TERRAIN_PAGE_LIMIT = 2048


class BackendError(Exception):
    def __init__(self, code, message, **detail):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail

    def payload(self):
        error = {"code": self.code, "message": self.message}
        if self.detail:
            error["detail"] = self.detail
        return error


class ToolError(BackendError):
    pass


def digest_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tool_message(raw, tool):
    messages = {
        "not_owner": "The MCP session no longer owns this project.",
        "unknown_preview": "The MCP session did not recognise the preview.",
        "stale_preview": "The preview is stale; reload the snapshot and try again.",
        "stale_revision": "The project revision changed before the operation completed.",
        "unknown_object": "The selected object does not exist in this project.",
        "invalid_position": "The requested position is not a valid finite coordinate.",
        "export_blocked": "Export blocked: validation.can_export is false (unknown bytes at risk).",
        "staged_parse_failed": "The staged SCO failed the on-disk reparse check.",
        "io_error": "The MCP server could not read or write project files.",
        "invalid_data": "The project or staged export failed data validation.",
        "inconsistent_read": "The project was inconsistent while reading; retry.",
        "unknown_mesh_group": "The requested BRF mesh group does not exist in the source module resources.",
        "mesh_exceeds_bounds": "The BRF mesh exceeds the bounded geometry read limits.",
        "mesh_invalid": "The BRF mesh could not be decoded from the module resources.",
        "module_unavailable": "The source module resources are unavailable for BRF lookup.",
        "confirmation_required": "An explicit terrain-code confirmation is required before using the estimated height baseline.",
        "confirmation_mismatch": "The confirmed terrain code does not match the requested terrain code.",
        "scenes_txt_unavailable": "The module scenes.txt terrain code source is unavailable.",
        "scene_not_found": "The requested scene name was not found in the module scenes.txt.",
    }
    if raw == "invalid_operation":
        if tool == "undo":
            return "Nothing to undo."
        if tool in ("preview", "commit"):
            return "MapCore rejected the move (only Prop objects can be moved)."
        return "MapCore rejected the operation."
    return messages.get(raw, "The MCP server rejected the operation.")


class McpSession:
    """Owns one Mcp.dll process and one MCP session for the duration of a command."""

    def __init__(self, mcp_dll, project, sdk, import_source=None, module_root=None, questions_only=False):
        self.mcp_dll = Path(mcp_dll).resolve()
        self.sdk = Path(sdk).resolve()
        self.questions_only = questions_only
        dotnet = self.sdk / "dotnet"
        if not self.mcp_dll.is_file():
            raise BackendError("missing_mcp_dll", "Mcp.dll was not built; run through tools/godot-map/run.sh.")
        if not dotnet.is_file():
            raise BackendError("missing_sdk", "The configured .NET SDK does not contain a dotnet executable.")
        command = [str(dotnet), str(self.mcp_dll), "--headless", str(project), ]
        if questions_only:
            command += ["--questions-only"]
        if import_source is not None:
            command += ["--import", str(Path(import_source).resolve())]
        if module_root is not None:
            command += ["--module-root", str(Path(module_root).resolve())]
        environment = os.environ.copy()
        environment.update({
            "DOTNET_ROOT": str(self.sdk),
            "DOTNET_NOLOGO": "1",
            "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        })
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", bufsize=1, cwd=str(self.mcp_dll.parent), env=environment,
        )
        self.number = 0
        self.tools = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close(kill=exc_type is not None)

    def close(self, kill=False):
        if self.process.poll() is None:
            if kill:
                self.process.kill()
            else:
                try:
                    self.process.stdin.close()
                except OSError:
                    pass
                try:
                    self.process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    self.process.kill()
        for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
            try:
                stream.close()
            except OSError:
                pass

    def stderr_text(self):
        try:
            if self.process.poll() is None:
                self.process.wait(timeout=5)
            return self.process.stderr.read().strip()
        except Exception:
            return ""

    def send_notification(self, method, params):
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        try:
            self.process.stdin.write(json.dumps(message, allow_nan=False) + "\n")
            self.process.stdin.flush()
        except (BrokenPipeError, OSError) as error:
            raise BackendError("mcp_transport_failed", "Could not write to the MCP server.",
                               cause=type(error).__name__)

    def rpc(self, method, params, timeout=30):
        self.number += 1
        request_id = self.number
        message = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        try:
            self.process.stdin.write(json.dumps(message, allow_nan=False) + "\n")
            self.process.stdin.flush()
        except (BrokenPipeError, OSError) as error:
            raise BackendError("mcp_transport_failed", "Could not write to the MCP server.",
                               cause=type(error).__name__)
        ready, _, _ = select.select([self.process.stdout], [], [], timeout)
        if not ready:
            raise BackendError("mcp_timeout", "The MCP server did not answer in time.", method=method)
        line = self.process.stdout.readline()
        if not line:
            stderr = self.stderr_text()
            raise BackendError("mcp_exit", "The MCP server closed stdout.", method=method,
                               stderr=stderr[-400:])
        try:
            response = json.loads(line)
        except json.JSONDecodeError:
            raise BackendError("mcp_protocol_error", "The MCP server returned non-JSON output.", method=method)
        if response.get("id") != request_id or response.get("jsonrpc") != "2.0":
            raise BackendError("mcp_protocol_error", "The MCP server returned a mismatched response.",
                               method=method)
        if "error" in response:
            error = response["error"]
            raise BackendError("mcp_rpc_error", str(error.get("message", "MCP RPC error")),
                               method=method, rpc_code=error.get("code"))
        return response["result"]

    def initialize(self):
        try:
            result = self.rpc("initialize", INITIALIZE)
        except BackendError as error:
            if error.code == "mcp_exit":
                error.message = "MCP import/start failed for this project and source."
            raise
        if result.get("protocolVersion") != INITIALIZE["protocolVersion"]:
            raise BackendError("mcp_protocol_error", "Unexpected MCP protocol version.")
        self.send_notification("notifications/initialized", {})
        listed = self.rpc("tools/list", {})
        self.tools = sorted(tool["name"] for tool in listed.get("tools", []))
        if self.tools != MCP_TOOLS:
            raise BackendError("mcp_protocol_error", "Unexpected MCP tool allowlist.", tools=self.tools)
        return {} if self.questions_only else self.call_tool("read")

    def call_tool(self, name, arguments=None):
        arguments = arguments or {}
        result = self.rpc("tools/call", {"name": name, "arguments": arguments})
        data = result["structuredContent"]
        if result["isError"]:
            raw = str(data.get("code", "tool_error"))
            raise ToolError(raw, tool_message(raw, name), tool=name, mcp_code=raw, detail=data)
        return data



def terrain_from_session(session, revision, content_hash):
    """Read the bounded terrain contract in pages and verify revision/hash identity."""
    first = session.call_tool("terrain", {
        "limit": TERRAIN_PAGE_LIMIT, "expected_revision": revision,
    })
    if first["revision"] != revision or first["content_hash"] != content_hash:
        raise BackendError("inconsistent_read", "Terrain page revision/hash does not match the summary.")
    cells = []
    pages = []
    if first["available"]:
        width = first["width"]
        height = first["height"]
        total = first["total"]
        if not isinstance(width, int) or not isinstance(height, int) or width < 2 or height < 2:
            raise BackendError("inconsistent_read", "Terrain page reported invalid dimensions.")
        if total != width * height:
            raise BackendError("inconsistent_read", "Terrain page total does not match its dimensions.")
        offset = 0
        page = first
        while True:
            if (page["revision"] != revision or page["content_hash"] != content_hash
                    or page["available"] is not True or page["status"] != "available"):
                raise BackendError("inconsistent_read", "Terrain page identity changed while reading.")
            if (page["width"] != width or page["height"] != height or page["total"] != total
                    or page["offset"] != offset):
                raise BackendError("inconsistent_read", "Terrain pagination metadata is inconsistent.")
            if page["layers"] != first["layers"] or page["elevation"] != first["elevation"]:
                raise BackendError("inconsistent_read", "Terrain layer metadata changed between pages.")
            cells.extend(page["cells"])
            pages.append({
                "offset": page["offset"], "count": len(page["cells"]), "total": page["total"],
                "has_more": page["has_more"], "next_offset": page["next_offset"],
            })
            if not page["has_more"] or page["next_offset"] is None:
                break
            if page["next_offset"] <= offset:
                raise BackendError("inconsistent_read", "Terrain pagination did not advance.")
            offset = page["next_offset"]
            page = session.call_tool("terrain", {
                "limit": TERRAIN_PAGE_LIMIT, "offset": offset, "expected_revision": revision,
            })
        if len(cells) != total:
            raise BackendError("inconsistent_read", "Paginated terrain cell count does not match the total.",
                               collected=len(cells), reported=total)
    else:
        total = 0
        if (first["total"] != 0 or first["cells"] or first["has_more"]
                or first["next_offset"] is not None):
            raise BackendError("inconsistent_read", "Unavailable terrain returned cell data.")
        pages.append({
            "offset": first["offset"], "count": 0, "total": 0,
            "has_more": False, "next_offset": None,
        })
    return {
        "revision": revision,
        "content_hash": content_hash,
        "available": first["available"],
        "status": first["status"],
        "diagnostic": first["diagnostic"],
        "width": first["width"],
        "height": first["height"],
        "layers": first["layers"],
        "elevation": first["elevation"],
        "total": total,
        "cells": cells,
        "pagination": {"limit": TERRAIN_PAGE_LIMIT, "pages": pages},
    }


def module_root_for(source):
    if source is None:
        return None
    try:
        scene_dir = Path(source).resolve().parent
        if scene_dir.name.lower() != "sceneobj":
            return None
        module = scene_dir.parent
        if not (module / "module.ini").is_file():
            return None
        return str(module)
    except OSError:
        return None


def texture_cache_dir(project):
    """Derive a stable, project-specific texture cache directory on persistent storage."""
    project_hash = hashlib.sha256(str(Path(project).resolve()).encode("utf-8")).hexdigest()[:16]
    return Path.home() / ".cache" / "godotmbtoolset" / "textures" / project_hash


def convert_dds_to_png(source_path, png_path):
    from PIL import Image

    temp = png_path.with_name(png_path.name + f".tmp-{os.getpid()}")
    try:
        with Image.open(source_path) as image:
            image.load()
            rgba = image.convert("RGBA")
            rgba.save(temp, format="PNG")
        os.replace(temp, png_path)
    finally:
        try:
            temp.unlink()
        except OSError:
            pass


def module_signature(source_path):
    module = module_root_for(source_path)
    if module is None:
        return None
    try:
        module_path = Path(module).resolve()
        parent = module_path.parent
        game = parent.parent if parent.name == "Modules" else module_path
        entries = []
        for path in (module_path / "module.ini", module_path / "scene_props.txt"):
            if path.is_file():
                stat = path.stat()
                entries.append([path.relative_to(game).as_posix(), stat.st_size, stat.st_mtime_ns])
        for directory in (module_path / "Resource", game / "CommonRes"):
            if directory.is_dir():
                for path in sorted(directory.glob("*.brf")):
                    stat = path.stat()
                    entries.append([path.relative_to(game).as_posix(), stat.st_size, stat.st_mtime_ns])
        for directory in (module_path / "Textures", game / "Textures", game / "TexturesHD"):
            if directory.is_dir():
                entries.append([directory.relative_to(game).as_posix() + "/", -1, directory.stat().st_mtime_ns])
        return hashlib.sha256(json.dumps(entries, separators=(",", ":")).encode("utf-8")).hexdigest()
    except OSError:
        return None


def enrich_resource_objects(objects, resolutions):
    enriched = []
    groups = []
    for obj in objects:
        item = resolutions.get(obj["id"])
        if not isinstance(item, dict):
            return None, None
        if item.get("status") == "resolved" and not item.get("mesh_group"):
            return None, None
        merged = dict(obj)
        merged["name"] = item["name"]
        merged["entry_no"] = item.get("entry_no", 0)
        merged["menu_entry_no"] = item.get("menu_entry_no", 0)
        merged["rotation"] = item["rotation"]
        merged["scale"] = item["scale"]
        merged["resource"] = {
            key: item.get(key) for key in
            ("status", "mesh_group", "submesh_count", "diagnostic_code", "diagnostic")
        }
        group = item.get("mesh_group")
        if item["status"] == "resolved" and isinstance(group, str) and group not in groups:
            groups.append(group)
        enriched.append(merged)
    return enriched, groups


def resources_from_session(session, project, source_path, revision, content_hash, objects):
    cache_dir = texture_cache_dir(project)
    cache_path = cache_dir / "resource-cache.json"
    cache_key = None
    if source_path is not None:
        signature = module_signature(source_path)
        source_file = Path(project) / "source.sco"
        if signature is not None and source_file.is_file():
            cache_key = "resource-cache-v2:" + digest_file(source_file) + ":" + signature
            if cache_path.is_file():
                try:
                    cached = json.loads(cache_path.read_text())
                    cached_models = cached.get("models")
                    cached_resolutions = cached.get("resolutions")
                    cached_module = cached.get("module")
                    if (cached.get("key") == cache_key and isinstance(cached_models, dict)
                            and isinstance(cached_resolutions, dict) and isinstance(cached_module, dict)):
                        if all(Path(sub["texture"]["png_path"]).is_file()
                               for model in cached_models.values() for sub in model["submeshes"]
                               if isinstance(sub.get("texture"), dict)
                               and sub["texture"].get("status") == "resolved"):
                            enriched, groups = enrich_resource_objects(objects, cached_resolutions)
                            if enriched is not None and set(groups) == set(cached_models):
                                return cached_module, enriched, cached_models
                except (OSError, ValueError, KeyError, TypeError):
                    pass
    resolutions = {}
    module = None
    for start in range(0, len(objects), PAGE_LIMIT):
        page = session.call_tool("resources", {
            "object_ids": [item["id"] for item in objects[start:start + PAGE_LIMIT]],
            "expected_revision": revision,
        })
        if page["revision"] != revision or page["content_hash"] != content_hash:
            raise BackendError("inconsistent_read", "Resource page revision/hash does not match the summary.")
        if module is None:
            module = {key: page.get(key) for key in (
                "module_status", "module_diagnostic_code", "module_diagnostic",
                "module_files_scanned", "module_files_skipped", "mesh_group_count", "material_count",
            )}
        for item in page["objects"]:
            if item["id"] in resolutions:
                raise BackendError("inconsistent_read", "Resource page repeated an object ID.")
            resolutions[item["id"]] = item
    if len(resolutions) != len(objects):
        raise BackendError("inconsistent_read", "Resource resolution count does not match the object count.",
                           collected=len(resolutions), expected=len(objects))
    enriched, groups = enrich_resource_objects(objects, resolutions)
    if enriched is None or groups is None:
        raise BackendError("inconsistent_read", "Resource resolution metadata is incomplete.")
    models = {}
    cache_ready = False
    for group in groups:
        model = session.call_tool("mesh", {"group": group, "expected_revision": revision})
        if model["revision"] != revision or model["content_hash"] != content_hash:
            raise BackendError("inconsistent_read", "Mesh page revision/hash does not match the summary.")
        submeshes = []
        for mesh in model["meshes"]:
            raw_texture = mesh.get("texture")
            texture = None
            if raw_texture is not None:
                status = raw_texture.get("status")
                if status == "resolved":
                    source_path = Path(raw_texture.get("path", ""))
                    if not source_path.is_file():
                        raise BackendError("resource_unavailable", "A resolved DDS texture is missing from the module resources.")
                    source_sha = digest_file(source_path)
                    png_name = source_sha + ".png"
                    png_path = cache_dir / png_name
                    if not cache_ready:
                        cache_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                        cache_ready = True
                    if not png_path.is_file():
                        try:
                            convert_dds_to_png(source_path, png_path)
                        except Exception as error:
                            raise BackendError("texture_decode_failed", "The resolved DDS texture could not be converted.",
                                               cause=type(error).__name__)
                    texture = {
                        "status": "resolved",
                        "name": raw_texture.get("name"),
                        "source_relative": raw_texture.get("relative_path"),
                        "source_sha256": source_sha,
                        "png_path": str(png_path),
                        "png_sha256": digest_file(png_path),
                    }
                elif status == "none":
                    texture = {"status": "none", "name": raw_texture.get("name", "")}
                else:
                    raise BackendError("resource_unavailable", "A mesh references an unavailable texture.")
            submeshes.append({
                "name": mesh["name"], "material": mesh["material"],
                "brf_file": mesh.get("brf_file"), "brf_sha256": mesh.get("brf_sha256"),
                "texture": texture,
                "vertex_count": mesh["vertex_count"],
                "triangle_count": mesh["triangle_count"],
                "position_count": mesh["position_count"],
                "positions": mesh["positions"],
                "vertex_position_indices": mesh["vertex_position_indices"],
                "normals": mesh["normals"], "uvs": mesh["uvs"], "colors": mesh["colors"],
                "triangles": mesh["triangles"], "diagnostic": mesh.get("diagnostic"),
            })
        models[group] = {"group": group, "mesh_count": model["mesh_count"], "submeshes": submeshes}
    if module is None:
        module = {
            "module_status": "unavailable", "module_diagnostic_code": "module_unavailable",
            "module_diagnostic": "No scene objects were available for resource lookup.",
            "module_files_scanned": 0, "module_files_skipped": 0,
            "mesh_group_count": 0, "material_count": 0,
        }
    if cache_key is not None:
        try:
            cache_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            cached_resolutions = {
                item["id"]: {
                    key: item.get(key) for key in
                    ("name", "entry_no", "menu_entry_no", "rotation", "scale", "status", "mesh_group",
                     "submesh_count", "diagnostic_code", "diagnostic")
                }
                for item in resolutions.values()
            }
            temporary = cache_path.with_name(cache_path.name + f".tmp-{os.getpid()}")
            temporary.write_text(json.dumps({
                "key": cache_key, "module": module, "resolutions": cached_resolutions, "models": models,
            }, separators=(",", ":")))
            os.replace(temporary, cache_path)
        except OSError:
            pass
    return module, enriched, models


def snapshot_from_session(session, project, source_path):
    scene = session.call_tool("read")
    revision = scene["revision"]
    content_hash = scene["content_hash"]
    objects = []
    pages = []
    offset = 0
    while True:
        arguments = {"limit": PAGE_LIMIT, "expected_revision": revision}
        if offset:
            arguments["offset"] = offset
        page = session.call_tool("read_objects", arguments)
        if page["revision"] != revision or page["content_hash"] != content_hash:
            raise BackendError("inconsistent_read", "Object page revision/hash does not match the summary.")
        if page["total"] != scene["object_count"]:
            raise BackendError("inconsistent_read", "Object page total does not match the summary.")
        objects.extend(page["objects"])
        pages.append({
            "offset": page["offset"], "count": len(page["objects"]), "total": page["total"],
            "has_more": page["has_more"], "next_offset": page["next_offset"],
        })
        if not page["has_more"] or page["next_offset"] is None:
            break
        if page["next_offset"] <= offset:
            raise BackendError("inconsistent_read", "Object pagination did not advance.")
        offset = page["next_offset"]
    if len(objects) != scene["object_count"]:
        raise BackendError("inconsistent_read", "Paginated object count does not match the summary.",
                           collected=len(objects), reported=scene["object_count"])
    if len({item["id"] for item in objects}) != len(objects):
        raise BackendError("inconsistent_read", "Paginated objects contain duplicate stable IDs.")
    terrain_data = terrain_from_session(session, revision, content_hash)
    history_data = history_from_session(session, revision, content_hash)
    module_meta, objects, models = resources_from_session(session, project, source_path, revision, content_hash, objects)
    source_file = Path(project) / "source.sco"
    source_sha = digest_file(source_file)
    if source_path is not None:
        name = Path(source_path).name
    elif source_sha == NATIVE_SOURCE_SHA:
        name = "scn_multi_scene_1.sco"
    else:
        name = "source.sco"
    return {
        "project": str(Path(project).resolve()),
        "source": {"name": name, "sha256": source_sha},
        "session_id": scene["session_id"],
        "revision": revision,
        "content_hash": content_hash,
        "sco_version": scene["sco_version"],
        "terrain": scene["terrain"],
        "terrain_data": terrain_data,
        "ai_mesh": scene["ai_mesh"],
        "validation": scene["validation"],
        "object_count": scene["object_count"],
        "kind_counts": scene["kind_counts"],
        "objects": objects,
        "models": models,
        "resources": module_meta,
        "history": history_data,
        "pagination": {"limit": PAGE_LIMIT, "pages": pages},
        "prototype": read_launch(project),
    }


def history_from_session(session, revision, content_hash, limit=50):
    """Read a bounded, revision-aware change list (one entry per journal revision)."""
    result = session.call_tool("history", {
        "expected_revision": revision, "limit": limit,
    })
    if result["revision"] != revision or result["content_hash"] != content_hash:
        raise BackendError("inconsistent_read", "History revision/hash does not match the summary.")
    return {
        "revision": revision,
        "content_hash": content_hash,
        "total": result["total"],
        "entries": result["entries"],
    }


def find_object(snapshot, object_id):
    for item in snapshot["objects"]:
        if item["id"] == object_id:
            return item
    return None


def read_launch(project):
    path = Path(project) / "launch.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema_version") != 1:
            raise ValueError()
        if not isinstance(data.get("source_path"), str) or not isinstance(data.get("brief", ""), str):
            raise ValueError()
        return data
    except (OSError, ValueError):
        raise BackendError("invalid_launch_metadata", "The project's launch.json is invalid.")


def write_local_json(path, data):
    temporary = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex)
    try:
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def project_source(project, source):
    imported = Path(project) / "source.sco"
    if source is not None:
        if not source.is_file():
            raise BackendError("missing_source", "The selected source SCO does not exist.")
        if imported.is_file() and digest_file(source) != digest_file(imported):
            raise BackendError("source_mismatch", "This project was imported from different SCO bytes. Choose a new --project for a fresh prototype.")
        return source
    launch = read_launch(project)
    remembered = Path(launch["source_path"]) if launch.get("source_path") else None
    if remembered is not None and remembered.is_file():
        if imported.is_file() and digest_file(remembered) != digest_file(imported):
            raise BackendError("source_mismatch", "The original SCO changed. Reopen with the project's source.sco or create a fresh prototype.")
        return remembered
    return imported if imported.is_file() else None


def agent_config(options, project, source):
    args = [str(Path(options.mcp_dll).resolve()), "--headless", str(project)]
    module = module_root_for(source)
    if module:
        args += ["--module-root", module]
    return {"mcpServers": {"godotmbtoolset": {
        "command": str(Path(options.sdk).resolve() / "dotnet"), "args": args,
        "env": {"DOTNET_ROOT": str(Path(options.sdk).resolve()), "DOTNET_NOLOGO": "1"},
    }}}


def command_prepare(options, project, source):
    parent = Path(options.fork_from).resolve() if options.fork_from else None
    if parent is not None and not (options.brief or "").strip():
        raise BackendError("missing_brief", "A fork requires a new --brief describing what replaces the old goal.")
    if parent is not None and source is not None:
        raise BackendError("conflicting_inputs", "Choose --fork-from to keep geometry or --source to start fresh.")
    if parent is not None and (parent == project or parent in project.parents):
        raise BackendError("invalid_project", "The new prototype must be outside its parent project directory.")
    if parent is not None and project.exists():
        raise BackendError("project_exists", "The fork target already exists. Choose a new --project.")
    if project.exists() and not (project / "project.json").is_file():
        raise BackendError("project_exists", "The target exists but is not a MapCore project. Choose a new directory.")
    if project.exists() and options.brief is not None:
        raise BackendError("project_exists", "A new brief needs a new prototype. Use --fork-from with a new --project.")
    brief = options.brief or ""
    if len(brief) > 8000:
        raise BackendError("invalid_brief", "Keep the prototype brief within 8000 characters.")
    mode = "continue" if project.exists() else "fresh"
    if parent is not None:
        if not (parent / "project.json").is_file():
            raise BackendError("project_missing", "The parent MapCore project does not exist.")
        source = project_source(parent, None)
        project.parent.mkdir(parents=True, exist_ok=True)
        staging = project.with_name(project.name + ".fork-" + uuid.uuid4().hex)
        staging.mkdir(mode=0o700)
        try:
            with McpSession(options.mcp_dll, parent, options.sdk, module_root=module_root_for(source)) as session:
                state = session.initialize()
                names = ("source.sco", "project.json", "journal.json")
                before = {name: digest_file(parent / name) for name in names}
                for name in names:
                    shutil.copy2(parent / name, staging / name)
                current = session.call_tool("read")
                if (current["revision"] != state["revision"] or current["content_hash"] != state["content_hash"]
                        or any(digest_file(parent / name) != before[name] or digest_file(staging / name) != before[name]
                               for name in names)):
                    raise BackendError("inconsistent_read", "The parent changed during the fork; retry when editing is idle.")
            write_local_json(staging / "launch.json", {
                "schema_version": 1, "source_path": str(source),
                "source_sha256": digest_file(staging / "source.sco"), "brief": brief,
                "parent_project": str(parent), "fork_revision": state["revision"],
            })
            staging.rename(project)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        mode = "fork"
    elif not project.exists():
        if source is None:
            raise BackendError("missing_source", "A fresh prototype requires --source SCO; use --fork-from to keep committed geometry.")
        command_init(options, project, source)
        launch = read_launch(project)
        launch["brief"] = brief
        write_local_json(project / "launch.json", launch)
    source = project_source(project, source)
    body = command_snapshot(options, project, source)
    config_path = project / "agent.mcp.json"
    write_local_json(config_path, agent_config(options, project, source))
    prototype = read_launch(project)
    brief_path = project / "AGENT_BRIEF.md"
    brief_path.write_text(
        "# Prototype brief\n\n"
        + "Project: " + str(project) + "\n\n"
        + "## Current goal\n\n" + (prototype.get("brief") or "No brief supplied. Ask the operator for the goal before dependent edits.") + "\n\n"
        + "This goal replaces the parent's requirements. Do not reuse previous assumptions or answers.\n\n"
        + "Parent: " + str(prototype.get("parent_project") or "none (fresh source)") + "\n"
        + "Fork revision: " + str(prototype.get("fork_revision", "not applicable")) + "\n\n"
        + "## Workflow\n\n"
        + "Read the current scene and revision first. Ask ask_question when a decision needs the operator; read_questions before dependent edits. "
        + "No answer or cancellation is consent. Preview bounded changes and obtain the requested review before committing. "
        + "An answer clarifies requirements and does not approve edits. Export and validate the staged run, then report its path and unverified game checks.\n\n"
        + "Only one scene-writing MCP connection can own this project. Release it before GUI scene editing or forking. "
        + "The editor's question-only connection can answer while the agent remains connected.\n",
        encoding="utf-8",
    )
    _record_recent(str(project), body["snapshot"]["source"]["name"], body["snapshot"]["source"]["sha256"])
    return {**body, "mode": mode, "source_path": str(source),
            "agent_config": str(config_path), "agent_brief": str(brief_path), "prototype": prototype}


def command_init(options, project, source):
    if not source:
        raise BackendError("missing_source", "The init command requires --source SCO.")
    if not source.is_file():
        raise BackendError("missing_source", "The source SCO does not exist or is not readable.")
    if project.exists():
        raise BackendError("project_exists", "The new project directory already exists.")
    original_sha = digest_file(source)
    project.parent.mkdir(parents=True, exist_ok=True)
    with McpSession(options.mcp_dll, project, options.sdk, import_source=source, module_root=module_root_for(source)) as session:
        session.initialize()
        snapshot = snapshot_from_session(session, project, source)
    if snapshot["source"]["sha256"] != original_sha:
        raise BackendError("source_mismatch", "Imported source hash does not match the requested SCO.")
    write_local_json(project / "launch.json", {
        "schema_version": 1, "source_path": str(source),
        "source_sha256": original_sha, "brief": "", "parent_project": None,
    })
    _record_recent(str(Path(project).resolve()), snapshot["source"]["name"], snapshot["source"]["sha256"])
    return {"snapshot": snapshot}


def _record_recent(project_path, name, sha):
    path = recent_registry_path()
    entries = []
    if path.is_file():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(stored, list):
                entries = [e for e in stored if isinstance(e, dict)]
        except (OSError, json.JSONDecodeError):
            entries = []
    entries = [e for e in entries if e.get("path") != project_path]
    entries.insert(0, {"path": project_path, "name": name, "sha256": sha})
    entries = entries[:20]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + f".tmp-{os.getpid()}")
        temporary.write_text(json.dumps(entries, indent=2), encoding="utf-8")
        os.replace(temporary, path)
    except OSError:
        pass


def command_snapshot(options, project, source):
    if not (project / "project.json").is_file():
        raise BackendError("project_missing", "The project directory does not exist.")
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        snapshot = snapshot_from_session(session, project, source)
    return {"snapshot": snapshot}


def command_commit_move(options, project, source):
    if not all(math.isfinite(value) for value in (options.dx, options.dy, options.dz)):
        raise BackendError("invalid_position", "Offsets must be finite numbers.")
    if options.dx == 0 and options.dy == 0 and options.dz == 0:
        raise BackendError("no_change", "No change: X, Y and Z offsets are all zero.")
    try:
        object_id = str(uuid.UUID(options.object_id))
    except (ValueError, AttributeError):
        raise BackendError("invalid_object_id", "The selected object ID is not a valid UUID.")
    if object_id == str(uuid.UUID(int=0)):
        raise BackendError("invalid_object_id", "The selected object ID is empty.")
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        revision = scene["revision"]
        owner = scene["session_id"]
        lookup = session.call_tool("read_objects", {
            "object_ids": [object_id], "limit": 1, "expected_revision": revision,
        })
        if not lookup["objects"]:
            raise BackendError("unknown_object", "The selected object does not exist in this project.")
        selected = lookup["objects"][0]
        before = selected["position"]
        requested = {
            "x": before["x"] + options.dx,
            "y": before["y"] + options.dy,
            "z": before["z"] + options.dz,
        }
        if not all(math.isfinite(value) for value in requested.values()):
            raise BackendError("invalid_position", "The resulting position is not finite.")
        preview = session.call_tool("preview", {
            "session_id": owner, "expected_revision": revision, "object_id": object_id,
            "position": requested,
        })
        commit = session.call_tool("commit", {
            "session_id": owner, "expected_revision": revision, "preview_id": preview["preview_id"],
        })
        snapshot = snapshot_from_session(session, project, source)
        moved = find_object(snapshot, object_id)
        if moved is None:
            raise BackendError("inconsistent_read", "Committed object is missing from the new snapshot.")
        if snapshot["revision"] != revision + 1 or commit["revision"] != snapshot["revision"]:
            raise BackendError("inconsistent_read", "Committed revision does not match the new snapshot.")
        return {
            "snapshot": snapshot,
            "result": {
                "object_id": object_id,
                "kind": selected["kind"],
                "offset": {"x": options.dx, "y": options.dy, "z": options.dz},
                "position_before": before,
                "position_requested": requested,
                "position_after": moved["position"],
                "revision_before": revision,
                "revision_after": snapshot["revision"],
                "preview_id": preview["preview_id"],
                "preview_candidate_revision": preview["revision"],
                "preview_candidate_hash": preview["content_hash"],
                "preview_validation": preview["validation"],
                "committed": commit,
                "mcp_session": owner,
                "flow": "preview -> commit in one MCP session",
            },
        }


def command_preview_move(options, project, source):
    """Validate an absolute prop move as a real MapCore preview without committing.

    Opens one MCP session, calls the bounded preview tool, and returns the candidate
    snapshot identity; the preview is discarded when the session closes, so this is a
    read-only preview check. The commit path (commit-move) previews and commits atomically.
    """
    if not all(math.isfinite(value) for value in (options.x, options.y, options.z)):
        raise BackendError("invalid_position", "The preview position must be finite.")
    try:
        object_id = str(uuid.UUID(options.object_id))
    except (ValueError, AttributeError):
        raise BackendError("invalid_object_id", "The selected object ID is not a valid UUID.")
    if object_id == str(uuid.UUID(int=0)):
        raise BackendError("invalid_object_id", "The selected object ID is empty.")
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        revision = scene["revision"]
        owner = scene["session_id"]
        lookup = session.call_tool("read_objects", {
            "object_ids": [object_id], "limit": 1, "expected_revision": revision,
        })
        if not lookup["objects"]:
            raise BackendError("unknown_object", "The selected object does not exist in this project.")
        selected = lookup["objects"][0]
        if selected["kind"] != "Prop":
            raise BackendError("invalid_operation", "Only Prop objects can be moved.")
        requested = {"x": options.x, "y": options.y, "z": options.z}
        if not all(math.isfinite(value) for value in requested.values()):
            raise BackendError("invalid_position", "The preview position is not finite.")
        preview = session.call_tool("preview", {
            "session_id": owner, "expected_revision": revision, "object_id": object_id,
            "position": requested,
        })
    return {
        "object_id": object_id,
        "kind": selected["kind"],
        "position_before": selected["position"],
        "position_requested": requested,
        "preview_id": preview["preview_id"],
        "preview_revision": preview["revision"],
        "preview_hash": preview["content_hash"],
        "preview_validation": preview["validation"],
        "flow": "preview-only check; discard on session close; commit via commit-move",
    }


def command_undo(options, project, source):
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        owner = scene["session_id"]
        revision = scene["revision"]
        try:
            undone = session.call_tool("undo", {
                "session_id": owner, "expected_revision": revision,
            })
        except ToolError as error:
            if error.detail.get("mcp_code") == "invalid_operation":
                raise BackendError("no_undo", "Nothing to undo.", tool="undo", mcp_code="invalid_operation")
            raise
        snapshot = snapshot_from_session(session, project, source)
        return {
            "snapshot": snapshot,
            "result": {
                "revision_before": revision,
                "revision_after": snapshot["revision"],
                "content_hash_before": scene["content_hash"],
                "content_hash_after": snapshot["content_hash"],
                "undone": undone,
                "mcp_session": owner,
            },
        }


def command_redo(options, project, source):
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        owner = scene["session_id"]
        revision = scene["revision"]
        try:
            redone = session.call_tool("redo", {
                "session_id": owner, "expected_revision": revision,
            })
        except ToolError as error:
            if error.detail.get("mcp_code") == "invalid_operation":
                raise BackendError("no_redo", "Nothing to redo.", tool="redo", mcp_code="invalid_operation")
            raise
        snapshot = snapshot_from_session(session, project, source)
        return {
            "snapshot": snapshot,
            "result": {
                "revision_before": revision,
                "revision_after": snapshot["revision"],
                "content_hash_before": scene["content_hash"],
                "content_hash_after": snapshot["content_hash"],
                "redone": redone,
                "mcp_session": owner,
            },
        }


def command_terrain_brush(options, project, source):
    """Preview or commit a terrain elevation/material brush edit through MCP."""
    import json as _json
    try:
        cells_data = _json.loads(options.cells)
        if not isinstance(cells_data, list) or not cells_data:
            raise BackendError("invalid_cells", "Cells must be a non-empty JSON array.")
        cells = []
        for item in cells_data:
            if not isinstance(item, dict):
                raise BackendError("invalid_cells", "Each cell must be an object with x, y, value.")
            if not all(k in item for k in ("x", "y", "value")):
                raise BackendError("invalid_cells", "Each cell needs x, y, and value fields.")
            cells.append({"x": int(item["x"]), "y": int(item["y"]), "value": float(item["value"])})
    except (ValueError, TypeError) as error:
        raise BackendError("invalid_cells", f"Invalid cells JSON: {error}")
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        owner = scene["session_id"]
        revision = scene["revision"]
        preview = session.call_tool("terrain_brush", {
            "session_id": owner, "expected_revision": revision,
            "code": options.code, "layer_index": options.layer_index, "cells": cells,
        })
        if not options.commit:
            return {
                "preview_id": preview["preview_id"],
                "preview_revision": preview["revision"],
                "preview_hash": preview["content_hash"],
                "preview_validation": preview["validation"],
                "layer_index": preview["layer_index"],
                "cell_count": preview["cell_count"],
                "flow": "preview-only; commit via terrain-brush --commit",
            }
        committed = session.call_tool("commit", {
            "session_id": owner, "expected_revision": revision,
            "preview_id": preview["preview_id"],
        })
        return {
            "revision": committed["revision"],
            "content_hash": committed["content_hash"],
            "validation": committed["validation"],
            "layer_index": preview["layer_index"],
            "cell_count": preview["cell_count"],
            "flow": "committed",
        }


def command_list_runs(options, project, source):
    """Read-only listing of this private project's published staged runs.

    Only staging-* directories are listed; hidden pending directories and any
    path outside the project are excluded. Each entry reports the recorded
    revision/hash/validation/gates and the on-disk staged path honestly.
    """
    project_root = Path(project).resolve()
    runs = []
    for staging in sorted(project_root.glob("staging-*")):
        if not staging.is_dir() or staging.is_symlink():
            continue
        manifest_path = staging / "validation.json"
        if not manifest_path.is_file() or manifest_path.is_symlink():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        artifact = str(manifest.get("artifact", ""))
        staged = staging / artifact
        runs.append({
            "run_id": str(manifest.get("run_id", staging.name)),
            "revision": manifest.get("revision"),
            "content_hash": manifest.get("content_hash", ""),
            "artifact": artifact,
            "staged_sha256": manifest.get("staged_sha256", ""),
            "validation": manifest.get("validation", {}),
            "gates": manifest.get("gates", {}),
            "staged_path": str(staged) if staged.is_file() else "",
            "staging_dir": str(staging),
            "manifest_present": True,
        })
    return {"runs": runs, "project": str(project_root)}


def command_advisories(options, project, source):
    """Read offline advisory route findings, risk summary and an estimated height baseline (read-only)."""
    if not (project / "project.json").is_file():
        raise BackendError("project_missing", "The project directory does not exist.")
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        revision = scene["revision"]
        route = session.call_tool("route_check", {"expected_revision": revision})
        risk = session.call_tool("risk_report", {"expected_revision": revision})
        height: dict = {
            "status": "unavailable", "advisory": True, "estimated": True,
            "canonical": False,
            "reason": "No source SCO path was provided to resolve the module scenes.txt terrain code.",
        }
        if source is not None:
            scene_name = Path(source).stem
            try:
                lookup = session.call_tool("lookup_terrain_code", {
                    "scene": scene_name, "expected_revision": revision,
                })
                code = lookup["code"]
                baseline = session.call_tool("height_baseline", {
                    "code": code, "confirmed_code": code,
                    "expected_revision": revision, "limit": 1,
                })
                summary = baseline.get("baseline", {})
                height = {
                    "status": "available", "advisory": True, "estimated": True,
                    "deterministic": baseline.get("deterministic", True),
                    "canonical": False,
                    "isolated_from_canonical_state": baseline.get("isolated_from_canonical_state", True),
                    "code": baseline.get("code", code),
                    "grid": baseline.get("grid", {}),
                    "compatibility": baseline.get("compatibility", {}),
                    "summary": {
                        "min": summary.get("min"), "max": summary.get("max"),
                        "mean": summary.get("mean"),
                        "non_zero_cells": summary.get("non_zero_cells"),
                        "fingerprint": summary.get("fingerprint", ""),
                    },
                    "advisory_scope": baseline.get("advisory_scope", ""),
                    "confirmation": baseline.get("confirmation", {}),
                }
            except ToolError as error:
                height = {
                    "status": str(error.code), "advisory": True, "estimated": True,
                    "canonical": False, "reason": error.message,
                }
    risk_summary = risk.get("summary", {}) if isinstance(risk.get("summary"), dict) else {}
    return {"snapshot": None, "result": {
        "revision": revision,
        "content_hash": scene["content_hash"],
        "advisory": True,
        "estimated": True,
        "canonical": False,
        "route_check": route,
        "risk_summary": risk_summary,
        "risk_advisory": risk.get("advisory", True),
        "height_baseline": height,
        "flow": "manual read-only advisory refresh; no canonical mutation",
    }}


def command_revalidate_run(options, project, source):
    """Revalidate an existing staged run by confirming its on-disk files still match
    the recorded revision, hash and manifest. This is a read-only disk check; it does
    not re-export and does not couple to the current scene revision."""
    run_id = options.run_id
    project_root = Path(project).resolve()
    staging = project_root / ("staging-" + str(uuid.UUID(run_id)))
    if staging.parent != project_root or not staging.is_dir():
        raise BackendError("run_missing", "The staged run does not exist in this project.")
    manifest_path = staging / "validation.json"
    if not manifest_path.is_file():
        raise BackendError("manifest_missing", "The staged validation manifest is missing.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise BackendError("manifest_invalid", "The staged validation manifest is unreadable.")
    artifact = str(manifest.get("artifact", ""))
    staged = staging / artifact
    if not staged.is_file():
        raise BackendError("artifact_missing", "The staged SCO artifact is missing.")
    on_disk_sha = digest_file(staged)
    matches = (
        on_disk_sha == manifest.get("staged_sha256", "")
        and manifest.get("revision") is not None
        and manifest.get("run_id") == run_id
        and (staging / "validation.json").is_file()
    )
    return {
        "run_id": run_id,
        "validated": matches,
        "matches": matches,
        "on_disk_sha256": on_disk_sha,
        "manifest_sha256": manifest.get("staged_sha256", ""),
        "manifest": manifest,
    }


def command_import(options, project, source):
    """Create a fresh private project from a chosen source SCO (read-only source).

    The source is never written; a new private random project directory is created
    and the full snapshot is read back. Returns the new project path and snapshot.
    """
    if not source:
        raise BackendError("missing_source", "The import command requires --source SCO.")
    if not source.is_file():
        raise BackendError("missing_source", "The source SCO does not exist or is not readable.")
    if project.exists():
        raise BackendError("project_exists", "The target project directory already exists.")
    return command_init(options, project, source)


def recent_registry_path():
    return Path.home() / ".cache" / "godotmbtoolset" / "recent-projects.json"


def command_recent(_options, _project, _source):
    """List recent private MapCore project directories (read-only registry)."""
    path = recent_registry_path()
    entries = []
    if path.is_file():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(stored, list):
                entries = [e for e in stored if isinstance(e, dict)]
        except (OSError, json.JSONDecodeError):
            entries = []
    return {"recent": entries, "registry": str(path)}


def command_evidence_dashboard(_options, _project, _source):
    """Read G1-G5 evidence status from docs/evidence/*.json (read-only)."""
    import glob as globmod
    evidence_dir = Path(__file__).resolve().parent.parent.parent / "docs" / "evidence"
    gates = {}
    for fname in ["g2-staged-battle-load.json", "g3-battle-and-both-teams.json",
                  "g3-battle-spawn-diagnostic.json", "wine-acceptance-replay.json",
                  "wine-no-steam-probe.json", "wine-profiles.json"]:
        fpath = evidence_dir / fname
        if not fpath.is_file():
            continue
        try:
            data = json.loads(fpath.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        gate = data.get("gate", "")
        result = data.get("result", "")
        if not gate and isinstance(data.get("gates"), dict):
            for gk, gv in data["gates"].items():
                gates[gk] = str(gv)
        elif gate:
            gates[gate] = str(result)
    # Always include G1 (export reparse) from mcp-export evidence.
    mcp_export = evidence_dir / "mcp-export.json"
    if mcp_export.is_file():
        try:
            d = json.loads(mcp_export.read_text(encoding="utf-8"))
            gates.setdefault("G1_reparse_exported_files", "PASS" if d.get("gates", {}).get("G1") == "PASS" else "NOT VERIFIED")
        except (OSError, json.JSONDecodeError):
            pass
    return {"gates": gates, "evidence_dir": str(evidence_dir)}


def command_questions(options, project, source):
    with McpSession(options.mcp_dll, project, options.sdk, questions_only=True) as session:
        session.initialize()
        if options.command == "list-questions":
            arguments = {"limit": options.limit, "offset": options.offset}
            if options.status:
                arguments["status"] = options.status
            if options.question_id:
                arguments["question_id"] = options.question_id
            tool = "read_questions"
        elif options.command == "ask-question":
            arguments = {"question": options.question, "expected_revision": options.revision}
            if options.context:
                arguments["context"] = options.context
            if options.question_id:
                arguments["question_id"] = options.question_id
            tool = "ask_question"
        else:
            arguments = {"question_id": options.question_id}
            tool = "answer_question" if options.command == "answer-question" else "cancel_question"
            if tool == "answer_question":
                arguments["answer"] = options.answer
        result = session.call_tool(tool, arguments)
        return {"snapshot": None, "result": result}


def command_list_savepoints(options, project, source):
    """List persistent savepoints recorded in the journal (read-only)."""
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        revision = scene["revision"]
        points = session.call_tool("savepoints", {"expected_revision": revision})
    return {"snapshot": None, "result": {
        "revision": revision, "total": points["total"],
        "savepoints": points["savepoints"],
    }}


def command_savepoint(options, project, source):
    """Create a persistent savepoint from a real MapCore preview transaction."""
    if not all(math.isfinite(value) for value in (options.x, options.y, options.z)):
        raise BackendError("invalid_position", "The savepoint position must be finite.")
    try:
        object_id = str(uuid.UUID(options.object_id))
    except (ValueError, AttributeError):
        raise BackendError("invalid_object_id", "The object ID is not a valid UUID.")
    if object_id == str(uuid.UUID(int=0)):
        raise BackendError("invalid_object_id", "The object ID is empty.")
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        revision = scene["revision"]
        owner = scene["session_id"]
        lookup = session.call_tool("read_objects", {
            "object_ids": [object_id], "limit": 1, "expected_revision": revision,
        })
        if not lookup["objects"]:
            raise BackendError("unknown_object", "The object does not exist in this project.")
        if lookup["objects"][0]["kind"] != "Prop":
            raise BackendError("invalid_operation", "Only Prop objects can be previewed for a savepoint.")
        point = session.call_tool("savepoint", {
            "session_id": owner, "expected_revision": revision,
            "object_id": object_id, "position": {"x": options.x, "y": options.y, "z": options.z},
        })
    return {"snapshot": None, "result": {
        "savepoint_id": point["savepoint_id"], "revision": revision,
        "candidate_hash": point["content_hash"], "validated": point["validation"],
        "flow": "savepoint created; resume via resume --savepoint-id",
    }}


def command_resume(options, project, source):
    """Resume a persistent savepoint as a read-only candidate snapshot."""
    try:
        savepoint_id = str(uuid.UUID(options.savepoint_id))
    except (ValueError, AttributeError):
        raise BackendError("invalid_savepoint", "The savepoint ID is not a valid UUID.")
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        revision = scene["revision"]
        resumed = session.call_tool("resume", {
            "expected_revision": revision, "savepoint_id": savepoint_id,
        })
    return {"snapshot": None, "result": {
        "savepoint_id": resumed["savepoint_id"], "candidate_revision": resumed["revision"],
        "candidate_hash": resumed["content_hash"], "validated": resumed["validation"],
        "object_count": resumed["object_count"],
        "flow": "resume inspected the savepoint candidate; no canonical mutation",
    }}


def command_duplicate(options, project, source):
    """Duplicate a Prop object with an offset through the real MCP duplicate tool."""
    if not all(math.isfinite(value) for value in (options.dx, options.dy, options.dz)):
        raise BackendError("invalid_position", "The duplicate offset must be finite.")
    try:
        object_id = str(uuid.UUID(options.object_id))
    except (ValueError, AttributeError):
        raise BackendError("invalid_object_id", "The object ID is not a valid UUID.")
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        owner = scene["session_id"]
        revision = scene["revision"]
        result = session.call_tool("duplicate", {
            "session_id": owner, "expected_revision": revision,
            "object_id": object_id, "position": {"x": options.dx, "y": options.dy, "z": options.dz},
        })
        snapshot = snapshot_from_session(session, project, source)
    return {
        "snapshot": snapshot,
        "result": {
            "revision_before": revision, "revision_after": snapshot["revision"],
            "new_object_id": result.get("object_id", ""),
            "content_hash_before": scene["content_hash"],
            "content_hash_after": snapshot["content_hash"],
            "mcp_session": owner,
        },
    }


def command_delete(options, project, source):
    """Delete a Prop object through the real MCP delete tool."""
    try:
        object_id = str(uuid.UUID(options.object_id))
    except (ValueError, AttributeError):
        raise BackendError("invalid_object_id", "The object ID is not a valid UUID.")
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        owner = scene["session_id"]
        revision = scene["revision"]
        result = session.call_tool("delete", {
            "session_id": owner, "expected_revision": revision, "object_id": object_id,
        })
        snapshot = snapshot_from_session(session, project, source)
    return {
        "snapshot": snapshot,
        "result": {
            "revision_before": revision, "revision_after": snapshot["revision"],
            "deleted_object_id": object_id,
            "content_hash_before": scene["content_hash"],
            "content_hash_after": snapshot["content_hash"],
            "mcp_session": owner,
        },
    }


def command_export(options, project, source):
    with McpSession(options.mcp_dll, project, options.sdk, module_root=module_root_for(source)) as session:
        session.initialize()
        scene = session.call_tool("read")
        owner = scene["session_id"]
        revision = scene["revision"]
        report = session.call_tool("export", {
            "session_id": owner, "expected_revision": revision,
        })
        verified = session.call_tool("validate", {
            "expected_revision": revision, "run_id": report["run_id"],
        })
        if verified != report:
            raise BackendError("export_mismatch", "Staged validate did not reproduce the export report.")
        project_root = project.resolve()
        run_id = report["run_id"]
        if not isinstance(run_id, str) or len(run_id) != 36:
            raise BackendError("export_mismatch", "Export returned an unexpected run id.")
        staging = (project_root / ("staging-" + run_id)).resolve()
        if staging.parent != project_root or not staging.is_dir():
            raise BackendError("export_mismatch", "Export staging directory is missing or outside the project.")
        staged = (staging / report["artifact"]).resolve()
        if staged.parent != staging or not staged.is_file():
            raise BackendError("export_mismatch", "Staged SCO is missing from the staging directory.")
        disk_sha = digest_file(staged)
        if disk_sha != report["staged_sha256"]:
            raise BackendError("export_mismatch", "Staged SCO on disk does not match the exported hash.")
        manifest_path = staging / "validation.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise BackendError("export_mismatch", "Staged validation.json is missing or unreadable.")
        if manifest != report:
            raise BackendError("export_mismatch", "Staged validation.json does not match the export report.")
        snapshot = snapshot_from_session(session, project, source)
        if snapshot["revision"] != report["revision"]:
            raise BackendError("inconsistent_read", "Snapshot revision changed during export.")
        return {
            "snapshot": snapshot,
            "result": {
                "export": report,
                "revision": report["revision"],
                "staged_path": str(staged),
                "staging_dir": str(staging),
                "disk_sha256": disk_sha,
                "validation_manifest_matches": True,
                "validated": True,
                "gates": report["gates"],
                "validation": report["validation"],
                "mcp_session": owner,
            },
        }


def build_parser():
    parser = argparse.ArgumentParser(
        description="Godot map prototype backend: real MapCore state through Mcp.dll stdio JSON-RPC.",
        epilog="Common options must precede the command. Success prints {ok:true,...}; failure prints "
               "{ok:false,error:{...}} and exits 1. No command writes the source SCO.",
    )
    parser.add_argument("--project", required=True, help="Private MapCore project directory")
    parser.add_argument("--mcp-dll", required=True, help="Path to the Release Mcp.dll built from src/Mcp")
    parser.add_argument("--sdk", required=True, help=".NET SDK root containing dotnet (fixed 8.0.428)")
    parser.add_argument("--source", help="Original source SCO path (read for --import and filename only)")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    prepare = commands.add_parser("prepare", help="Create, reopen or fork a persistent prototype and write its agent MCP config")
    prepare.add_argument("--fork-from", help="Existing MapCore project whose committed geometry is copied")
    prepare.add_argument("--brief", help="New prototype requirements; never inherits the parent brief")
    commands.add_parser("init", help="Create a fresh random project via MCP --import and fetch the full snapshot")
    commands.add_parser("snapshot", help="Read a bounded, paginated snapshot in a fresh MCP session")
    commands.add_parser("evidence-dashboard", help="Read G1-G5 evidence status from docs/evidence (read-only)")
    commands.add_parser("advisories", help="Read offline advisory route/risk findings and an estimated height baseline (read-only)")
    dup = commands.add_parser("duplicate", help="Duplicate a Prop object with an offset via MCP")
    dup.add_argument("--object-id", required=True, help="Source Prop UUID")
    dup.add_argument("--dx", type=float, default=0.0, help="Copy offset X")
    dup.add_argument("--dy", type=float, default=0.0, help="Copy offset Y")
    dup.add_argument("--dz", type=float, default=0.0, help="Copy offset Z")
    delete_parser = commands.add_parser("delete", help="Delete a Prop object via MCP")
    delete_parser.add_argument("--object-id", required=True, help="Prop UUID to delete")
    commands.add_parser("list-savepoints", help="List persistent savepoints in the journal (read-only)")
    commands.add_parser("recent", help="List recent private MapCore project directories (read-only)")
    commands.add_parser("import", help="Create a fresh private project from a chosen source SCO")
    move = commands.add_parser("commit-move", help="Preview then commit an offset move for one Prop in one session")
    move.add_argument("--object-id", required=True, help="Stable object UUID from the snapshot")
    move.add_argument("--dx", type=float, default=0.0, help="Native X offset (default 0)")
    move.add_argument("--dy", type=float, default=0.0, help="Native Y offset (default 0)")
    move.add_argument("--dz", type=float, default=0.0, help="Native Z offset (default 0)")
    preview_move = commands.add_parser("preview-move", help="Validate an absolute Prop move as a real MapCore preview without committing")
    preview_move.add_argument("--object-id", required=True, help="Stable object UUID from the snapshot")
    preview_move.add_argument("--x", type=float, required=True, help="Native X target")
    preview_move.add_argument("--y", type=float, required=True, help="Native Y target")
    preview_move.add_argument("--z", type=float, required=True, help="Native Z target")
    savepoint = commands.add_parser("savepoint", help="Create a persistent savepoint from a real MapCore preview")
    savepoint.add_argument("--object-id", required=True, help="Stable Prop UUID")
    savepoint.add_argument("--x", type=float, required=True, help="Native X")
    savepoint.add_argument("--y", type=float, required=True, help="Native Y")
    savepoint.add_argument("--z", type=float, required=True, help="Native Z")
    resume = commands.add_parser("resume", help="Resume a persistent savepoint as a read-only candidate")
    resume.add_argument("--savepoint-id", required=True, help="Savepoint UUID")
    commands.add_parser("undo", help="Undo the latest remaining commit through MCP")
    commands.add_parser("redo", help="Redo the latest undone commit through MCP")
    tb = commands.add_parser("terrain-brush", help="Preview/commit a terrain elevation or material brush edit through MCP")
    tb.add_argument("--code", required=True, help="Terrain code from scenes.txt (0x...)")
    tb.add_argument("--layer-index", type=int, required=True, help="Terrain layer index (e.g. -7793 for ground_elevation)")
    tb.add_argument("--cells", required=True, help="JSON array of {x,y,value} cell edits")
    tb.add_argument("--commit", action="store_true", help="Commit the preview instead of leaving it pending")
    commands.add_parser("export", help="Export and validate the staged SCO through MCP")
    list_runs = commands.add_parser("list-runs", help="List this private project's published staged runs (read-only)")
    revalidate = commands.add_parser("revalidate-run", help="Revalidate an existing staged run through MCP")
    revalidate.add_argument("--run-id", required=True, help="Staged run UUID")
    questions = commands.add_parser("list-questions", help="Read the agent clarification inbox without taking scene ownership")
    questions.add_argument("--question-id")
    questions.add_argument("--status", choices=["pending", "answered", "cancelled"])
    questions.add_argument("--limit", type=int, default=100)
    questions.add_argument("--offset", type=int, default=0)
    ask = commands.add_parser("ask-question", help="Ask a clarification without modifying the scene")
    ask.add_argument("--question", required=True)
    ask.add_argument("--revision", type=int, required=True)
    ask.add_argument("--context")
    ask.add_argument("--question-id")
    answer = commands.add_parser("answer-question", help="Answer a pending clarification without approving edits")
    answer.add_argument("--question-id", required=True)
    answer.add_argument("--answer", required=True)
    cancel = commands.add_parser("cancel-question", help="Cancel a pending clarification")
    cancel.add_argument("--question-id", required=True)
    return parser


def main():
    options = build_parser().parse_args()
    project = Path(options.project).resolve()
    source = Path(options.source).resolve() if options.source else None
    handlers = {
        "prepare": command_prepare,
        "list-questions": command_questions,
        "ask-question": command_questions,
        "answer-question": command_questions,
        "cancel-question": command_questions,
        "init": command_init,
        "snapshot": command_snapshot,
        "commit-move": command_commit_move,
        "preview-move": command_preview_move,
        "undo": command_undo,
        "redo": command_redo,
        "terrain-brush": command_terrain_brush,
        "export": command_export,
        "list-runs": command_list_runs,
        "revalidate-run": command_revalidate_run,
        "savepoint": command_savepoint,
        "resume": command_resume,
        "list-savepoints": command_list_savepoints,
        "duplicate": command_duplicate,
        "delete": command_delete,
        "evidence-dashboard": command_evidence_dashboard,
        "advisories": command_advisories,
        "import": command_import,
        "recent": command_recent,
    }
    try:
        if options.command not in ("init", "import", "prepare", "recent", "evidence-dashboard", "list-questions", "ask-question", "answer-question", "cancel-question"):
            source = project_source(project, source)
        body = handlers[options.command](options, project, source)
        payload = {"ok": True, **body}
        code = 0
    except BackendError as error:
        payload = {"ok": False, "error": error.payload()}
        code = 1
    except Exception as error:  # Keep the JSON contract even for unexpected failures.
        if os.environ.get("GMBT_GODOT_MAP_DEBUG"):
            import traceback
            traceback.print_exc()
        payload = {"ok": False, "error": {
            "code": "backend_error", "message": "Unexpected backend failure.",
            "detail": {"type": type(error).__name__},
        }}
        code = 1
    print(json.dumps(payload, separators=(",", ":"), allow_nan=False))
    return code


if __name__ == "__main__":
    sys.exit(main())