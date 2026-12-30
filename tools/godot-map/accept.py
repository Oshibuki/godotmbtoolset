#!/usr/bin/env python3
"""Standalone real-artifact acceptance for the Godot GUI map prototype (T4-GODOT-GUI).

Run through: bash tools/godot-map/run.sh --accept --source <fixed Native SCO>
It builds on the real Mcp.dll from run.sh, drives fresh random MapCore projects through
tools/godot-map/backend.py, launches the real Godot GUI under xvfb + software OpenGL for
one capture, and writes docs/evidence/godot-map-gui.{png,json} only after every check passes.
"""

import argparse
import hashlib
import json
import math
import os
import secrets
import signal
import struct
import subprocess
import sys
import uuid
import zlib
from pathlib import Path

NATIVE_SOURCE_SHA = "75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f"
EXPECTED_KIND_COUNTS = {"Prop": 212, "Plant": 323, "Entry": 89}
EXPECTED_OBJECTS = 624
EXPECTED_PAGE_COUNTS = [200, 200, 200, 24]
EXPECTED_PAGE_OFFSETS = [0, 200, 400, 600]
EXPECTED_GATES = {
    "G1": "PASS", "G2": "NOT VERIFIED", "G3": "NOT VERIFIED",
    "G4": "NOT VERIFIED", "G5": "NOT VERIFIED",
}
MCP_TOOLS = ["commit", "export", "mesh", "preview", "read", "read_delta", "read_objects", "resources", "terrain", "undo", "validate"]
TERRAIN_PAGE_LIMIT = 2048
EXPECTED_TERRAIN = {"width": 101, "height": 101, "layers": 13}
EXPECTED_TERRAIN_TOTAL = 10201
EXPECTED_TERRAIN_ELEVATION = {
    "min": -1.0369327068328857, "max": 18.92206573486328, "non_zero_count": 5088,
}
EXPECTED_TERRAIN_PAGE_COUNTS = [2048, 2048, 2048, 2048, 2009]
EXPECTED_TERRAIN_PAGE_OFFSETS = [0, 2048, 4096, 6144, 8192]
EXPECTED_ENABLED_MATERIALS = ["gray_stone", "turf", "steppe", "forest", "village", "path"]
EXPECTED_PAINTED_MATERIALS = ["gray_stone", "turf", "forest", "village", "path"]
EXPECTED_TERRAIN_MATERIAL_WEIGHTS = {0: 56913, 2: 107281, 7: 33285, 9: 32299, 10: 2040}
EXPECTED_MODULE_FILES_SCANNED = 220
EXPECTED_MODULE_FILES_SKIPPED = 1
EXPECTED_MESH_GROUP_COUNT = 2939
EXPECTED_MATERIAL_COUNT = 633
EXPECTED_RESOLVED_KINDS = {"Prop": 212, "Plant": 290, "Entry": 0}
EXPECTED_PLACEHOLDER_KINDS = {"Prop": 0, "Plant": 33, "Entry": 89}
EXPECTED_RESOURCE_DIAGNOSTICS = {"mesh_not_found": 33, "entry_point_no_mesh": 89}
EXPECTED_MODEL_GROUPS = 69
EXPECTED_MODEL_SUBMESHES = 134
EXPECTED_MODEL_TRIANGLES = 32139
EXPECTED_RESOURCE_TEXTURES = 34
EXPECTED_TEXTURED_SURFACES = 134
EXPECTED_RESOLVED_OBJECTS = 502
EXPECTED_PLACEHOLDER_OBJECTS = 122


class AcceptanceError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise AcceptanceError(message)


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path, payload):
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def redact_repo_prefix(value, repo):
    """Keep evidence portable by replacing the machine-specific repo root in raw GUI strings."""
    prefix = str(repo)
    if isinstance(value, str):
        return value.replace(prefix, "<repo>")
    if isinstance(value, list):
        return [redact_repo_prefix(item, repo) for item in value]
    if isinstance(value, dict):
        return {key: redact_repo_prefix(item, repo) for key, item in value.items()}
    return value


def parse_args():
    parser = argparse.ArgumentParser(description="Standalone acceptance for the Godot map prototype.")
    parser.add_argument("--repo")
    parser.add_argument("--source")
    parser.add_argument("--sdk")
    parser.add_argument("--godot")
    parser.add_argument("--mcp-dll")
    parser.add_argument("--no-write", action="store_true",
                        help="Run the full acceptance but keep captures under .temp/ and leave docs/evidence untouched")
    parser.add_argument("--replay", metavar="EVIDENCE",
                        help="Validate an existing evidence file and its captures without launching Godot")
    args = parser.parse_args()
    if not args.replay:
        missing = [name for name in ("repo", "source", "sdk", "godot", "mcp_dll")
                   if not getattr(args, name)]
        if missing:
            parser.error("missing required arguments: " + ", ".join("--" + name.replace("_", "-") for name in missing))
    return args


def validate_evidence(evidence, repo):
    """Validate a recorded GUI evidence file and the captures it references on disk."""
    require(isinstance(evidence, dict), "evidence is not an object")
    require(evidence.get("schema_version") == 1, f"evidence schema_version mismatch: {evidence.get('schema_version')}")
    require(evidence.get("task") == "T4-GODOT-GUI", "evidence task is not T4-GODOT-GUI")
    require(evidence.get("status") == "PASS", "evidence status is not PASS")
    source = evidence.get("source", {})
    require(source.get("sha256_before") == NATIVE_SOURCE_SHA and source.get("sha256_after") == NATIVE_SOURCE_SHA
            and source.get("unchanged") is True, "evidence source is not the unchanged fixed Native SCO")
    snapshot = evidence.get("initial_snapshot", {})
    require(snapshot.get("revision") == 0 and snapshot.get("object_count") == EXPECTED_OBJECTS
            and snapshot.get("kind_counts") == EXPECTED_KIND_COUNTS
            and isinstance(snapshot.get("content_hash"), str) and len(snapshot["content_hash"]) == 64,
            "evidence initial snapshot shape mismatch")
    export = evidence.get("flow", {}).get("export", {})
    require(export.get("validated") is True and export.get("gates") == EXPECTED_GATES,
            "evidence export gates mismatch")
    require(evidence.get("boundaries", {}).get("gates", {}).get("gui_is_gate_evidence") is False,
            "evidence claims GUI gate credit")
    gui = evidence.get("gui", {})
    resolution = gui.get("resolution", {})
    require([resolution.get("width"), resolution.get("height")] == [1360, 840],
            "evidence GUI resolution mismatch")
    gui_png = repo / str(gui.get("capture_path", ""))
    require(gui.get("capture_path") and gui_png.is_file(), f"evidence GUI capture missing: {gui.get('capture_path')}")
    require(sha256_file(gui_png) == gui.get("sha256"), "evidence GUI capture sha256 mismatch")
    missing = evidence.get("missing_terrain_fixture", {})
    missing_gui = missing.get("gui", {})
    missing_png = repo / str(missing_gui.get("capture_path", ""))
    require(missing_gui.get("terrain_status") == "missing" and missing_gui.get("terrain_mesh_present") is False,
            "evidence missing-terrain fixture is not an explicit missing diagnostic")
    require(missing_gui.get("capture_path") and missing_png.is_file()
            and sha256_file(missing_png) == missing_gui.get("sha256"),
            "evidence missing-terrain capture missing or tampered")
    missing_resource = evidence.get("missing_resource_fixture", {})
    resource_png = repo / str(missing_resource.get("capture_path", ""))
    require(missing_resource.get("capture_path") and resource_png.is_file()
            and sha256_file(resource_png) == missing_resource.get("sha256"),
            "evidence missing-resource capture missing or tampered")
    require(missing_resource.get("selected_resource", {}).get("diagnostic_code") == "mesh_not_found",
            "evidence missing-resource fixture mismatch")
    verified = evidence.get("verified")
    require(isinstance(verified, list) and len(verified) >= 10, "evidence verified list is incomplete")


def replay(evidence_path, repo):
    evidence_path = Path(evidence_path)
    require(evidence_path.is_file(), f"evidence missing: {evidence_path}")
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    validate_evidence(evidence, repo)
    return evidence


def new_project(projects_dir, label):
    projects_dir.mkdir(parents=True, exist_ok=True)
    while True:
        candidate = projects_dir / f"project.{label}{secrets.token_hex(4)}"
        if not candidate.exists():
            return candidate


def run_backend(repo, backend, source, sdk, mcp_dll, project, command, *extra, expect_ok=True, timeout=90):
    command_line = [
        sys.executable, "-B", str(backend),
        "--project", str(project), "--mcp-dll", str(mcp_dll), "--sdk", str(sdk), "--source", str(source),
        command, *map(str, extra),
    ]
    result = run_bounded(command_line, timeout=timeout)
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    require(len(lines) == 1, f"backend {command} did not emit exactly one JSON object; stderr={result.stderr[-500:]!r}")
    try:
        payload = json.loads(lines[0])
    except json.JSONDecodeError as error:
        raise AcceptanceError(f"backend {command} emitted invalid JSON: {error}")
    if expect_ok:
        require(result.returncode == 0 and payload.get("ok") is True,
                f"backend {command} failed (exit {result.returncode}): {payload.get('error', payload)}")
    else:
        require(result.returncode == 1 and payload.get("ok") is False,
                f"backend {command} was expected to fail cleanly with exit 1: exit={result.returncode} payload={payload}")
    return payload


def normalize_position(position):
    return {"x": float(position["x"]), "y": float(position["y"]), "z": float(position["z"])}


def positions_close(left, right, tolerance=1e-4):
    return all(abs(float(left[axis]) - float(right[axis])) <= tolerance for axis in ("x", "y", "z"))


def find_object(objects, object_id):
    for item in objects:
        if item["id"] == object_id:
            return item
    return None



def check_terrain_data(snapshot, label):
    terrain = snapshot.get("terrain")
    require(terrain == EXPECTED_TERRAIN, f"{label}: terrain summary mismatch: {terrain}")
    td = snapshot.get("terrain_data")
    require(isinstance(td, dict), f"{label}: terrain_data missing")
    require(td.get("revision") == snapshot["revision"] and td.get("content_hash") == snapshot["content_hash"],
            f"{label}: terrain identity differs from summary")
    require(td.get("available") is True and td.get("status") == "available" and td.get("diagnostic") is None,
            f"{label}: terrain is not available")
    require(td.get("width") == 101 and td.get("height") == 101 and td.get("total") == EXPECTED_TERRAIN_TOTAL,
            f"{label}: terrain dimensions/total mismatch")
    cells = td.get("cells", [])
    require(len(cells) == EXPECTED_TERRAIN_TOTAL, f"{label}: terrain cell count is not {EXPECTED_TERRAIN_TOTAL}")
    layers = td.get("layers", [])
    require(len(layers) == 13, f"{label}: terrain layer count is not 13")
    enabled_materials = [layer["name"] for layer in layers
                         if layer.get("enabled") and layer.get("kind") == "material"]
    require(enabled_materials == EXPECTED_ENABLED_MATERIALS,
            f"{label}: enabled terrain material layers mismatch: {enabled_materials}")
    require(td.get("elevation") == EXPECTED_TERRAIN_ELEVATION,
            f"{label}: terrain elevation summary mismatch: {td.get('elevation')}")
    paging = td.get("pagination", {})
    pages = paging.get("pages", [])
    require(paging.get("limit") == TERRAIN_PAGE_LIMIT, f"{label}: terrain page limit mismatch")
    require([page["count"] for page in pages] == EXPECTED_TERRAIN_PAGE_COUNTS,
            f"{label}: terrain page counts mismatch: {pages}")
    require([page["offset"] for page in pages] == EXPECTED_TERRAIN_PAGE_OFFSETS,
            f"{label}: terrain page offsets mismatch: {pages}")
    require([page["has_more"] for page in pages] == [True, True, True, True, False],
            f"{label}: terrain has_more flags mismatch")
    require(pages[-1]["next_offset"] is None, f"{label}: last terrain page has next_offset")
    require(sum(page["count"] for page in pages) == EXPECTED_TERRAIN_TOTAL, f"{label}: terrain page sum mismatch")
    require(cells[0] == {"elevation": 0.0, "leveling": 0, "materials": []}, f"{label}: terrain cell 0 mismatch")
    require(abs(cells[755]["elevation"] - 18.92206573486328) <= 1e-12, f"{label}: terrain max cell mismatch")
    require(abs(cells[5914]["elevation"] + 1.0369327068328857) <= 1e-12, f"{label}: terrain min cell mismatch")
    require(cells[767]["materials"] == [{"index": 2, "weight": 86}], f"{label}: terrain cell 767 materials mismatch")
    require(cells[1758]["leveling"] == 15658734 and cells[1758]["materials"] == [],
            f"{label}: terrain cell 1758 leveling mismatch")
    require(cells[2081]["materials"] == [
        {"index": 2, "weight": 255}, {"index": 7, "weight": 255}, {"index": 9, "weight": 255}
    ], f"{label}: terrain cell 2081 materials mismatch")
    require(sum(1 for cell in cells if cell["materials"]) == 869, f"{label}: material cell count mismatch")
    require(sum(1 for cell in cells if cell["leveling"] != 0) == 11, f"{label}: leveling cell count mismatch")
    weights = {}
    for cell in cells:
        for material in cell["materials"]:
            weights[material["index"]] = weights.get(material["index"], 0) + material["weight"]
    require(weights == EXPECTED_TERRAIN_MATERIAL_WEIGHTS, f"{label}: terrain material weights mismatch: {weights}")
    painted = []
    for layer in layers:
        if not layer.get("enabled") or layer.get("kind") != "material":
            continue
        if any(material["index"] == layer["index"] for cell in cells for material in cell["materials"]):
            painted.append(layer["name"])
    require(painted == EXPECTED_PAINTED_MATERIALS, f"{label}: painted material layers mismatch: {painted}")
    return td


def terrain_cells_sha256(td):
    canonical = json.dumps(td["cells"], separators=(",", ":"), sort_keys=True).encode("utf-8")
    return sha256_bytes(canonical)


def terrain_evidence(td):
    cells = td["cells"]
    weights = {}
    for cell in cells:
        for material in cell["materials"]:
            weights[str(material["index"])] = weights.get(str(material["index"]), 0) + material["weight"]
    pages = td["pagination"]["pages"]
    return {
        "available": td["available"],
        "status": td["status"],
        "diagnostic": td["diagnostic"],
        "width": td["width"],
        "height": td["height"],
        "total_cells": td["total"],
        "layers": len(td["layers"]),
        "enabled_material_layers": [layer["name"] for layer in td["layers"]
                                    if layer["enabled"] and layer["kind"] == "material"],
        "elevation": td["elevation"],
        "material_cells": sum(1 for cell in cells if cell["materials"]),
        "leveling_cells": sum(1 for cell in cells if cell["leveling"] != 0),
        "material_weights": weights,
        "pagination": {
            "limit": td["pagination"]["limit"],
            "page_counts": [page["count"] for page in pages],
            "page_offsets": [page["offset"] for page in pages],
            "page_count": len(pages),
            "complete": True,
        },
        "cells_sha256": terrain_cells_sha256(td),
    }


def expected_instance_transform(position, rotation, scale):
    m = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
    if isinstance(rotation, list) and len(rotation) == 9:
        m = [float(value) for value in rotation]
    sx, sy, sz = 1.0, 1.0, 1.0
    if isinstance(scale, list) and len(scale) == 3:
        sx, sy, sz = [float(value) for value in scale]
    basis = [
        [m[0] * sx, m[6] * sx, m[3] * sx],
        [m[2] * sz, m[8] * sz, m[5] * sz],
        [m[1] * sy, m[7] * sy, m[4] * sy],
    ]
    pos = [float(position["x"]) * 0.1, float(position["z"]) * 0.1, float(position["y"]) * 0.1]
    return pos, basis


def vectors_close(left, right, tolerance=1e-5):
    return all(abs(float(a) - float(b)) <= tolerance for a, b in zip(left, right))


def check_resource_data(snapshot, label):
    resources = snapshot.get("resources")
    require(isinstance(resources, dict), f"{label}: resources metadata missing")
    require(resources.get("module_status") == "available", f"{label}: module resources are not available: {resources}")
    require(resources.get("module_diagnostic_code") in (None, "") and
            resources.get("module_diagnostic") in (None, ""), f"{label}: available module has a diagnostic")
    require(resources.get("module_files_scanned") == EXPECTED_MODULE_FILES_SCANNED,
            f"{label}: module file scan count mismatch: {resources.get('module_files_scanned')}")
    require(resources.get("module_files_skipped") == EXPECTED_MODULE_FILES_SKIPPED,
            f"{label}: module skipped file count mismatch: {resources.get('module_files_skipped')}")
    require(resources.get("mesh_group_count") == EXPECTED_MESH_GROUP_COUNT,
            f"{label}: mesh group count mismatch: {resources.get('mesh_group_count')}")
    require(resources.get("material_count") == EXPECTED_MATERIAL_COUNT,
            f"{label}: material count mismatch: {resources.get('material_count')}")

    objects = snapshot["objects"]
    resolved = [obj for obj in objects if obj.get("resource", {}).get("status") == "resolved"]
    unresolved = [obj for obj in objects if obj.get("resource", {}).get("status") != "resolved"]
    require(len(resolved) == EXPECTED_RESOLVED_OBJECTS and len(unresolved) == EXPECTED_PLACEHOLDER_OBJECTS,
            f"{label}: resource resolution counts mismatch: {len(resolved)}/{len(unresolved)}")
    resolved_kinds = {}
    placeholder_kinds = {}
    diagnostics = {}
    for obj in objects:
        res = obj.get("resource")
        require(isinstance(res, dict), f"{label}: object is missing resource metadata")
        require(isinstance(obj.get("name"), str) and isinstance(obj.get("rotation"), list) and
                len(obj.get("rotation")) == 9 and isinstance(obj.get("scale"), list) and len(obj.get("scale")) == 3,
                f"{label}: object is missing name/rotation/scale")
        kind = obj["kind"]
        if res.get("status") == "resolved":
            resolved_kinds[kind] = resolved_kinds.get(kind, 0) + 1
            require(isinstance(res.get("mesh_group"), str) and res["mesh_group"], f"{label}: resolved object missing mesh group")
            require(res.get("diagnostic_code") is None and res.get("diagnostic") is None,
                    f"{label}: resolved object has a resource diagnostic")
        else:
            placeholder_kinds[kind] = placeholder_kinds.get(kind, 0) + 1
            code = res.get("diagnostic_code")
            require(isinstance(code, str) and code, f"{label}: unresolved object has no diagnostic code")
            require(isinstance(res.get("diagnostic"), str) and res["diagnostic"].strip(),
                    f"{label}: unresolved object has no diagnostic detail")
            diagnostics[code] = diagnostics.get(code, 0) + 1
    require(resolved_kinds == {k: v for k, v in EXPECTED_RESOLVED_KINDS.items() if v} or resolved_kinds == EXPECTED_RESOLVED_KINDS,
            f"{label}: resolved kind counts mismatch: {resolved_kinds}")
    require(placeholder_kinds == {k: v for k, v in EXPECTED_PLACEHOLDER_KINDS.items() if v} or placeholder_kinds == EXPECTED_PLACEHOLDER_KINDS,
            f"{label}: placeholder kind counts mismatch: {placeholder_kinds}")
    require(diagnostics == EXPECTED_RESOURCE_DIAGNOSTICS,
            f"{label}: resource diagnostics mismatch: {diagnostics}")
    for obj in objects:
        if obj["kind"] == "Plant" and obj.get("name") == "small_rock":
            require(obj["resource"].get("status") == "unresolved" and
                    obj["resource"].get("diagnostic_code") == "mesh_not_found",
                    f"{label}: small_rock missing asset diagnostic mismatch")
        if obj["kind"] == "Entry":
            require(obj["resource"].get("diagnostic_code") == "entry_point_no_mesh",
                    f"{label}: Entry diagnostic mismatch")

    models = snapshot.get("models")
    require(isinstance(models, dict) and len(models) == EXPECTED_MODEL_GROUPS,
            f"{label}: model group count mismatch: {len(models) if isinstance(models, dict) else models}")
    resolved_groups = {obj["resource"]["mesh_group"] for obj in resolved}
    require(resolved_groups == set(models), f"{label}: models do not match resolved object mesh groups")
    submesh_count = 0
    triangle_count = 0
    textured_surfaces = 0
    texture_hashes = set()
    brf_hashes = {}
    for group, model in models.items():
        require(isinstance(model, dict) and model.get("group") == group, f"{label}: model identity mismatch for {group}")
        require(isinstance(model.get("submeshes"), list) and model["submeshes"], f"{label}: model {group} has no submeshes")
        for submesh in model["submeshes"]:
            require(isinstance(submesh, dict), f"{label}: invalid submesh in {group}")
            for key in ("name", "material", "brf_file", "brf_sha256", "vertex_count", "triangle_count",
                        "position_count", "positions", "vertex_position_indices", "normals", "uvs",
                        "colors", "triangles", "texture"):
                require(key in submesh, f"{label}: submesh in {group} lacks {key}")
            vertex_count = submesh["vertex_count"]
            position_count = submesh["position_count"]
            tri_count = submesh["triangle_count"]
            require(vertex_count > 0 and position_count > 0 and tri_count > 0, f"{label}: empty geometry in {group}")
            require(len(submesh["positions"]) == position_count * 3, f"{label}: positions length mismatch")
            require(len(submesh["vertex_position_indices"]) == vertex_count, f"{label}: position index count mismatch")
            require(len(submesh["normals"]) == vertex_count * 3 and len(submesh["uvs"]) == vertex_count * 2,
                    f"{label}: vertex attribute length mismatch")
            require(len(submesh["colors"]) == vertex_count and len(submesh["triangles"]) == tri_count * 3,
                    f"{label}: color/index array length mismatch")
            require(all(0 <= int(i) < position_count for i in submesh["vertex_position_indices"]),
                    f"{label}: vertex position index out of range")
            require(all(0 <= int(i) < vertex_count for i in submesh["triangles"]),
                    f"{label}: triangle index out of range")
            require(all(math.isfinite(float(value)) for value in submesh["positions"][:300]),
                    f"{label}: non-finite BRF positions")
            require(isinstance(submesh["brf_file"], str) and not submesh["brf_file"].startswith("/") and
                    ".." not in submesh["brf_file"], f"{label}: BRF source path is not relative")
            require(isinstance(submesh["brf_sha256"], str) and len(submesh["brf_sha256"]) == 64,
                    f"{label}: BRF source hash missing")
            brf_hashes[submesh["brf_file"]] = submesh["brf_sha256"]
            texture = submesh["texture"]
            require(isinstance(texture, dict) and texture.get("status") == "resolved",
                    f"{label}: resolved model submesh lacks a real texture")
            require(isinstance(texture.get("source_relative"), str) and texture["source_relative"].startswith("Textures/"),
                    f"{label}: texture source path mismatch: {texture.get('source_relative')}")
            require(isinstance(texture.get("source_sha256"), str) and len(texture["source_sha256"]) == 64,
                    f"{label}: texture source hash missing")
            png_path = Path(texture.get("png_path", ""))
            require(png_path.is_file(), f"{label}: derived texture PNG missing")
            require(sha256_file(png_path) == texture.get("png_sha256"), f"{label}: derived texture hash mismatch")
            texture_hashes.add(texture["source_sha256"])
            textured_surfaces += 1
            submesh_count += 1
            triangle_count += tri_count
    require(submesh_count == EXPECTED_MODEL_SUBMESHES,
            f"{label}: submesh count mismatch: {submesh_count}")
    require(triangle_count == EXPECTED_MODEL_TRIANGLES,
            f"{label}: model triangle count mismatch: {triangle_count}")
    require(len(texture_hashes) == EXPECTED_RESOURCE_TEXTURES,
            f"{label}: unique texture count mismatch: {len(texture_hashes)}")
    require(textured_surfaces == EXPECTED_TEXTURED_SURFACES,
            f"{label}: textured surface count mismatch: {textured_surfaces}")
    return {
        "module_status": "available",
        "module_files_scanned": EXPECTED_MODULE_FILES_SCANNED,
        "module_files_skipped": EXPECTED_MODULE_FILES_SKIPPED,
        "mesh_group_count": EXPECTED_MESH_GROUP_COUNT,
        "material_count": EXPECTED_MATERIAL_COUNT,
        "model_group_count": len(models),
        "submesh_count": submesh_count,
        "triangle_count": triangle_count,
        "unique_textures": len(texture_hashes),
        "textured_surfaces": textured_surfaces,
        "resolved_objects": len(resolved),
        "placeholder_objects": len(unresolved),
        "resolved_kinds": resolved_kinds,
        "placeholder_kinds": placeholder_kinds,
        "diagnostics": diagnostics,
        "brf_files": brf_hashes,
        "texture_source_hashes": sorted(texture_hashes),
    }


def tree_digest(root):
    root = Path(root)
    digest = hashlib.sha256()
    count = 0
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        digest.update(rel.encode("utf-8") + b"\0" + str(path.stat().st_size).encode() + b"\0")
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                digest.update(chunk)
        count += 1
    return digest.hexdigest(), count


def check_snapshot_shape(snapshot, label):
    require(snapshot["object_count"] == EXPECTED_OBJECTS, f"{label}: object_count is not {EXPECTED_OBJECTS}")
    require(len(snapshot["objects"]) == EXPECTED_OBJECTS, f"{label}: paginated object list is not {EXPECTED_OBJECTS}")
    require(snapshot["kind_counts"] == EXPECTED_KIND_COUNTS, f"{label}: kind_counts mismatch: {snapshot['kind_counts']}")
    require(len({item["id"] for item in snapshot["objects"]}) == EXPECTED_OBJECTS, f"{label}: IDs are not unique")
    require(snapshot["source"]["sha256"] == NATIVE_SOURCE_SHA, f"{label}: source hash mismatch")
    paging = snapshot["pagination"]
    pages = paging["pages"]
    require(paging["limit"] == 200, f"{label}: page limit is not 200")
    require([p["count"] for p in pages] == EXPECTED_PAGE_COUNTS, f"{label}: page counts mismatch: {pages}")
    require([p["offset"] for p in pages] == EXPECTED_PAGE_OFFSETS, f"{label}: page offsets mismatch: {pages}")
    require([p["has_more"] for p in pages] == [True, True, True, False], f"{label}: has_more flags wrong")
    require(pages[-1]["next_offset"] is None, f"{label}: last page still has next_offset")
    require(sum(p["count"] for p in pages) == EXPECTED_OBJECTS, f"{label}: page sum mismatch")
    check_terrain_data(snapshot, label)
    check_resource_data(snapshot, label)


def png_metadata_and_stats(path):
    data = path.read_bytes()
    require(data[:8] == b"\x89PNG\r\n\x1a\n", "capture is not a PNG file")
    width, height = struct.unpack(">II", data[16:24])
    bit_depth, color_type = data[24], data[25]
    interlace = data[28]
    require(bit_depth == 8 and color_type in (2, 6) and interlace == 0,
            f"unsupported PNG format: bit_depth={bit_depth} color_type={color_type} interlace={interlace}")

    position = 8
    idat = bytearray()
    complete = False
    while position < len(data):
        length = struct.unpack(">I", data[position:position + 4])[0]
        chunk_type = data[position + 4:position + 8]
        chunk = data[position + 8:position + 8 + length]
        position += 12 + length
        if chunk_type == b"IDAT":
            idat.extend(chunk)
        elif chunk_type == b"IEND":
            complete = True
            break
    require(complete and idat, "PNG is missing IDAT/IEND chunks")

    channels = 3 if color_type == 2 else 4
    stride = width * channels
    raw = zlib.decompress(bytes(idat))
    require(len(raw) == height * (stride + 1), "PNG decoded size mismatch")
    rows = bytearray()
    previous = bytearray(stride)
    offset = 0
    for _row_index in range(height):
        filter_type = raw[offset]
        offset += 1
        row = bytearray(raw[offset:offset + stride])
        offset += stride
        if filter_type == 1:
            for i in range(channels, stride):
                row[i] = (row[i] + row[i - channels]) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                row[i] = (row[i] + previous[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                left = row[i - channels] if i >= channels else 0
                row[i] = (row[i] + ((left + previous[i]) >> 1)) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                left = row[i - channels] if i >= channels else 0
                up = previous[i]
                up_left = previous[i - channels] if i >= channels else 0
                estimate = left + up - up_left
                distance_left = abs(estimate - left)
                distance_up = abs(estimate - up)
                distance_up_left = abs(estimate - up_left)
                if distance_left <= distance_up and distance_left <= distance_up_left:
                    predictor = left
                elif distance_up <= distance_up_left:
                    predictor = up
                else:
                    predictor = up_left
                row[i] = (row[i] + predictor) & 0xFF
        elif filter_type != 0:
            raise AcceptanceError(f"unsupported PNG row filter {filter_type}")
        rows.extend(row)
        previous = row

    total = 0
    bright = 0
    terrain_like = 0
    placeholder_like = 0
    sums = [0, 0, 0]
    buckets = set()
    for y in range(0, height, 2):
        base = y * stride
        for x in range(0, width, 2):
            index = base + x * channels
            red, green, blue = rows[index], rows[index + 1], rows[index + 2]
            total += 1
            sums[0] += red
            sums[1] += green
            sums[2] += blue
            if max(red, green, blue) > 100:
                bright += 1
            if 30 <= red <= 140 and green >= red + 4 and green >= blue + 4 and green <= 160 and blue <= 140:
                terrain_like += 1
            if red >= 110 and blue >= 110 and red >= green + 35 and blue >= green + 35:
                placeholder_like += 1
            buckets.add(((red >> 3) << 10) | ((green >> 3) << 5) | (blue >> 3))
    stats = {
        "sampled_pixels": total,
        "mean_rgb": [round(sums[i] / total, 2) for i in range(3)],
        "bright_fraction": round(bright / total, 4),
        "terrain_like_fraction": round(terrain_like / total, 4),
        "placeholder_like_fraction": round(placeholder_like / total, 4),
        "distinct_color_buckets_5bit": len(buckets),
    }
    return {
        "width": width, "height": height, "file_bytes": len(data), "sha256": sha256_bytes(data),
        "pixel_stats": stats,
    }



def run_bounded(command, *, timeout, env=None):
    """Run one process group with a hard timeout and no orphan Xvfb/Godot children."""
    process = subprocess.Popen(
        command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env, start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            stdout, stderr = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            stdout, stderr = "", ""
        raise AcceptanceError(
            f"command timed out after {timeout} seconds: {command[0]} {command[1] if len(command) > 1 else ''}"
            f"\nSTDOUT tail:\n{stdout[-1000:]}\nSTDERR tail:\n{stderr[-2000:]}"
        )
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def godot_script_environment(sdk):
    environment = os.environ.copy()
    environment.update({
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "DOTNET_ROOT": str(sdk),
        "PATH": str(sdk) + os.pathsep + environment.get("PATH", ""),
        "DOTNET_NOLOGO": "1",
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
    })
    return environment


def check_godot_scripts(godot, sdk, project_dir):
    """Fail in seconds on GDScript parse errors before launching the full Xvfb acceptance."""
    environment = godot_script_environment(sdk)
    for script in ("main.gd", "ui_smoke.gd"):
        command = [
            str(godot), "--headless", "--path", str(project_dir),
            "--check-only", "--script", f"res://{script}",
        ]
        result = run_bounded(command, timeout=30, env=environment)
        if result.returncode != 0 or "SCRIPT ERROR" in (result.stdout + result.stderr):
            raise AcceptanceError(
                f"Godot script {script} failed parse preflight (exit {result.returncode})\n"
                f"STDOUT tail:\n{result.stdout[-1000:]}\nSTDERR tail:\n{result.stderr[-2000:]}"
            )

def capture_gui(repo, source, sdk, godot, mcp_dll, backend, project_b, snapshot_b, evidence_png, work_dir):
    snapshot_file = work_dir / f"accept-gui-{secrets.token_hex(4)}.json"
    write_json(snapshot_file, {"ok": True, "snapshot": snapshot_b})
    already = [path for path in (evidence_png, snapshot_file) if path.exists()]
    if evidence_png.exists():
        evidence_png.unlink()
    godot_project = repo / "tools/godot-map/project"
    command = [
        "xvfb-run", "-a", "-s", "-screen 0 1440x960x24",
        str(godot), "--path", str(godot_project), "--audio-driver", "Dummy", "--",
        "--project", str(project_b), "--snapshot", str(snapshot_file),
        "--mcp-dll", str(mcp_dll), "--sdk", str(sdk), "--backend", str(backend),
        "--python", sys.executable, "--source", str(source),
        "--capture", str(evidence_png), "--auto-select-kind", "Prop",
    ]
    environment = os.environ.copy()
    environment["LIBGL_ALWAYS_SOFTWARE"] = "1"
    # The Godot editor binary is a .NET build and looks for hostfxr under DOTNET_ROOT.
    environment["DOTNET_ROOT"] = str(sdk)
    environment["PATH"] = str(sdk) + os.pathsep + environment.get("PATH", "")
    environment["DOTNET_NOLOGO"] = "1"
    environment["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
    result = run_bounded(command, timeout=150, env=environment)
    if result.returncode != 0:
        raise AcceptanceError(
            f"Godot GUI capture exited {result.returncode}\nSTDOUT tail:\n{result.stdout[-2000:]}\n"
            f"STDERR tail:\n{result.stderr[-3000:]}")
    markers = [line[len("GODOT_CAPTURE_JSON="):] for line in result.stdout.splitlines()
               if line.startswith("GODOT_CAPTURE_JSON=")]
    require(len(markers) == 1, f"Godot capture marker missing or duplicated; stdout tail:\n{result.stdout[-2000:]}")
    try:
        meta = json.loads(markers[0])
    except json.JSONDecodeError as error:
        raise AcceptanceError(f"Godot capture marker is not valid JSON: {error}")
    require(evidence_png.is_file(), "Godot reported success but the evidence PNG is missing")
    png = png_metadata_and_stats(evidence_png)
    require([png["width"], png["height"]] == [1360, 840],
            f"capture resolution is {png['width']}x{png['height']}, expected 1360x840")
    require(meta.get("sha256") == png["sha256"], "Godot-reported capture hash differs from disk hash")
    require(meta.get("width") == 1360 and meta.get("height") == 840, f"Godot capture size mismatch: {meta}")
    require(meta.get("window_size") == [1360, 840], f"real window size is not 1360x840: {meta.get('window_size')}")
    require(meta.get("object_count") == EXPECTED_OBJECTS, f"GUI did not load {EXPECTED_OBJECTS} objects")
    require(meta.get("revision") == snapshot_b["revision"] == 0, "GUI snapshot revision mismatch")
    require(meta.get("content_hash") == snapshot_b["content_hash"], "GUI content hash mismatch")
    require(meta.get("kind_counts") == EXPECTED_KIND_COUNTS, "GUI kind counts mismatch")
    require(meta.get("terrain_status") == "available", f"GUI terrain status is not available: {meta.get('terrain_status')}")
    require(meta.get("terrain_available") is True, "GUI reports terrain unavailable")
    require(meta.get("terrain_mesh_present") is True, "GUI did not build a real terrain mesh")
    require(meta.get("terrain_dimensions") == [101, 101], f"GUI terrain dimensions mismatch: {meta.get('terrain_dimensions')}")
    require(meta.get("terrain_vertex_count") == EXPECTED_TERRAIN_TOTAL,
            f"GUI terrain vertex count mismatch: {meta.get('terrain_vertex_count')}")
    require(meta.get("terrain_triangle_count") == 20000, f"GUI terrain triangle count mismatch")
    require(meta.get("terrain_page_count") == 5, f"GUI terrain page count mismatch: {meta.get('terrain_page_count')}")
    require(meta.get("terrain_diagnostic") == "", f"GUI available terrain has a diagnostic: {meta.get('terrain_diagnostic')}")
    require(meta.get("terrain_material_layers") == EXPECTED_ENABLED_MATERIALS,
            f"GUI terrain enabled material layers mismatch: {meta.get('terrain_material_layers')}")
    require(meta.get("terrain_painted_materials") == EXPECTED_PAINTED_MATERIALS,
            f"GUI terrain painted materials mismatch: {meta.get('terrain_painted_materials')}")
    require(isinstance(meta.get("terrain_palette"), dict) and
            set(meta["terrain_palette"]) == set(EXPECTED_ENABLED_MATERIALS),
            f"GUI terrain palette mismatch: {meta.get('terrain_palette')}")
    terrain_elevation = meta.get("terrain_elevation", {})
    require(terrain_elevation.get("nonzero_count") == 5088, f"GUI terrain nonzero elevation mismatch: {terrain_elevation}")
    require(abs(float(terrain_elevation.get("min", 0.0)) + 1.0369327068328857) <= 1e-6,
            f"GUI terrain min elevation mismatch: {terrain_elevation}")
    require(abs(float(terrain_elevation.get("max", 0.0)) - 18.92206573486328) <= 1e-6,
            f"GUI terrain max elevation mismatch: {terrain_elevation}")
    mapping = meta.get("terrain_mapping", {})
    require(mapping.get("cell_step_native") == 3.0 and mapping.get("world_scale_per_native_unit") == 0.1,
            f"GUI terrain mapping mismatch: {mapping}")
    require(meta.get("selected_kind") == "Prop", f"GUI auto-selection is not a Prop: {meta.get('selected_kind')}")
    selected = find_object(snapshot_b["objects"], meta.get("selected_id"))
    require(selected is not None and selected["kind"] == "Prop", "GUI selected object is not in the real snapshot")
    require(positions_close(selected["position"], meta.get("selected_native_position", {}), 1e-9),
            "GUI selected native position differs from snapshot")
    screen = meta.get("selected_screen_position")
    require(isinstance(screen, list) and len(screen) == 2, "GUI has no selected screen position")
    viewport = meta.get("viewport_size", [])
    require(isinstance(viewport, list) and len(viewport) == 2 and viewport[0] > 600 and viewport[1] > 500,
            f"3D viewport is unexpectedly small: {viewport}")
    require(0 < screen[0] < viewport[0] and 0 < screen[1] < viewport[1],
            f"auto-selected Prop is outside the 3D viewport: {screen} of {viewport}")
    stats = png["pixel_stats"]
    require(stats["distinct_color_buckets_5bit"] >= 32 and stats["bright_fraction"] >= 0.01,
            f"capture appears blank or nearly uniform: {stats}")
    require(stats["terrain_like_fraction"] >= 0.03,
            f"capture does not show the rendered SCO terrain surface: {stats}")
    resources = meta.get("resources", {})
    require(resources.get("module_status") == "available",
            f"GUI did not resolve the read-only module resources: {resources.get('module_status')}")
    require(resources.get("module_files_scanned") == EXPECTED_MODULE_FILES_SCANNED and
            resources.get("module_files_skipped") == EXPECTED_MODULE_FILES_SKIPPED,
            f"GUI module scan counts mismatch: {resources}")
    require(resources.get("mesh_group_count") == EXPECTED_MESH_GROUP_COUNT and
            resources.get("material_count") == EXPECTED_MATERIAL_COUNT,
            f"GUI module catalog counts mismatch: {resources}")
    require(resources.get("model_group_count") == EXPECTED_MODEL_GROUPS,
            f"GUI model group count mismatch: {resources.get('model_group_count')}")
    require(resources.get("submesh_count") == EXPECTED_MODEL_SUBMESHES,
            f"GUI submesh count mismatch: {resources.get('submesh_count')}")
    require(resources.get("triangle_count") == EXPECTED_MODEL_TRIANGLES,
            f"GUI BRF triangle count mismatch: {resources.get('triangle_count')}")
    require(resources.get("texture_count") == EXPECTED_RESOURCE_TEXTURES,
            f"GUI texture count mismatch: {resources.get('texture_count')}")
    require(resources.get("texture_applied_surface_count") == EXPECTED_TEXTURED_SURFACES,
            f"GUI textured surface count mismatch: {resources.get('texture_applied_surface_count')}")
    require(resources.get("texture_load_failures") == 0,
            f"GUI failed to load derived textures: {resources.get('texture_load_failures')}")
    require(resources.get("resolved_object_count") == EXPECTED_RESOLVED_OBJECTS and
            resources.get("real_model_node_count") == EXPECTED_RESOLVED_OBJECTS,
            f"GUI real model node count mismatch: {resources.get('real_model_node_count')}")
    require(resources.get("placeholder_node_count") == EXPECTED_PLACEHOLDER_OBJECTS and
            resources.get("unresolved_object_count") == EXPECTED_PLACEHOLDER_OBJECTS,
            f"GUI placeholder node count mismatch: {resources.get('placeholder_node_count')}")
    require(resources.get("diagnostics") == EXPECTED_RESOURCE_DIAGNOSTICS,
            f"GUI resource diagnostics mismatch: {resources.get('diagnostics')}")
    for kind, expected in EXPECTED_RESOLVED_KINDS.items():
        if expected:
            require(resources.get("resolved_kinds", {}).get(kind) == expected,
                    f"GUI resolved kind mismatch for {kind}")
    for kind, expected in EXPECTED_PLACEHOLDER_KINDS.items():
        if expected:
            require(resources.get("placeholder_kinds", {}).get(kind) == expected,
                    f"GUI placeholder kind mismatch for {kind}")
    samples = resources.get("transform_samples", [])
    require(isinstance(samples, list) and len(samples) >= 1, "GUI has no BRF transform samples")
    saw_scale = saw_rotation = False
    for sample in samples:
        expected_position, expected_basis = expected_instance_transform(
            sample["native_position"], sample["rotation"], sample["scale"])
        require(vectors_close(sample["instance_position"], expected_position),
                f"BRF instance position mapping mismatch: {sample['object_id']}")
        basis = sample["instance_basis"]
        for axis in range(3):
            require(vectors_close(basis[axis], expected_basis[axis]),
                    f"BRF instance rotation/scale mapping mismatch: {sample['object_id']}")
        if any(abs(float(value) - 1.0) > 1e-6 for value in sample["scale"]):
            saw_scale = True
        rotation = sample["rotation"]
        if abs(float(rotation[0]) - 1.0) > 1e-6 or abs(float(rotation[4]) - 1.0) > 1e-6 or \
                abs(float(rotation[8]) - 1.0) > 1e-6 or abs(float(rotation[1])) > 1e-6 or \
                abs(float(rotation[3])) > 1e-6:
            saw_rotation = True
    require(saw_scale, "BRF transform samples do not cover non-unit scale")
    require(saw_rotation, "BRF transform samples do not cover rotation")
    selected_resource = meta.get("selected_resource")
    require(isinstance(selected_resource, dict) and selected_resource.get("status") == "resolved" and
            selected_resource.get("rendered_as") == "brf" and selected_resource.get("mesh_group"),
            f"GUI auto-selected object is not a resolved BRF model: {selected_resource}")
    selected_position, selected_basis = expected_instance_transform(
        selected_resource["native_position"], selected_resource["rotation"], selected_resource["scale"])
    require(vectors_close(selected_resource.get("instance_position", []), selected_position),
            "selected BRF instance position differs from recorded native position")
    for axis in range(3):
        require(vectors_close(selected_resource["instance_basis"][axis], selected_basis[axis]),
                "selected BRF instance rotation/scale differs from recorded native data")
    return meta, png, [str(path) for path in already if path != evidence_png]


def smoke_gui(repo, source, sdk, godot, mcp_dll, backend, project_c, snapshot_c, work_dir):
    """Exercise the real main.tscn callbacks against the real backend under xvfb."""
    snapshot_file = work_dir / f"accept-smoke-{secrets.token_hex(4)}.json"
    write_json(snapshot_file, {"ok": True, "snapshot": snapshot_c})
    godot_project = repo / "tools/godot-map/project"
    smoke_script = godot_project / "ui_smoke.gd"
    require(smoke_script.is_file(), "project/ui_smoke.gd is missing")
    command = [
        "xvfb-run", "-a", "-s", "-screen 0 1440x960x24",
        str(godot), "--path", str(godot_project), "--audio-driver", "Dummy", "--script", str(smoke_script), "--",
        "--project", str(project_c), "--snapshot", str(snapshot_file),
        "--mcp-dll", str(mcp_dll), "--sdk", str(sdk), "--backend", str(backend),
        "--python", sys.executable, "--source", str(source),
    ]
    environment = os.environ.copy()
    environment.update({
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "DOTNET_ROOT": str(sdk),
        "PATH": str(sdk) + os.pathsep + environment.get("PATH", ""),
        "DOTNET_NOLOGO": "1", "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
    })
    result = run_bounded(command, timeout=150, env=environment)
    if result.returncode != 0:
        raise AcceptanceError(
            f"Godot GUI interaction smoke exited {result.returncode}\nSTDOUT tail:\n{result.stdout[-2000:]}\n"
            f"STDERR tail:\n{result.stderr[-2000:]}")
    markers = [line[len("UI_SMOKE_PASS="):] for line in result.stdout.splitlines()
               if line.startswith("UI_SMOKE_PASS=")]
    require(len(markers) == 1, f"GUI interaction smoke marker missing; stdout tail:\n{result.stdout[-2000:]}")
    try:
        checks = json.loads(markers[0])
    except json.JSONDecodeError as error:
        raise AcceptanceError(f"GUI interaction smoke marker is not JSON: {error}")
    for key in (
        "pick_click_selected_same_prop", "no_change_kept_revision", "commit_stale", "commit_can_export",
        "commit_moved_by_five", "export_validated", "focus_moved_center", "overview_center",
        "undo_hash_restored", "undo_position_restored", "no_undo_kept_revision",
        "quick_minus_hash_restored", "terrain_available", "terrain_mesh_present",
        "search_name_total", "search_summary_has_total", "search_combined_prop",
        "search_combined_empty", "search_combined_region", "search_empty", "search_empty_label",
        "search_pagination_first", "search_pagination_next", "search_pagination_last",
        "search_pagination_label", "search_pagination_prev", "search_status_entry_filter",
        "search_select_first", "search_select_list_row", "search_select_focus",
        "search_3d_selection_sync", "search_state_unchanged",
        "questions_visible", "question_answer_persisted", "questions_no_scene_mutation",
        "ai_missing_offsets_blocked", "ai_ambiguous_target_blocked",
        "ai_edit_regenerates_target", "ai_rejected_plan_blocked",
        "prototype_fork_preserves_map", "prototype_new_brief_visible", "prototype_clears_old_context",
        "prototype_questions_isolated", "prototype_continue_preserves_parent",
    ):
        require(checks.get(key) is True, f"GUI interaction smoke check failed: {key}={checks.get(key)!r}")
    require(not checks.get("undo_stale", True), "GUI undo did not clear ai_mesh_stale")
    require(checks.get("terrain_status") == "available", f"GUI smoke terrain status mismatch: {checks.get('terrain_status')}")
    require(checks.get("terrain_dimensions") == [101, 101], f"GUI smoke terrain dimensions mismatch")
    require(checks.get("terrain_vertex_count") == EXPECTED_TERRAIN_TOTAL, f"GUI smoke terrain vertex count mismatch")
    require(checks.get("terrain_triangle_count") == 20000, f"GUI smoke terrain triangle count mismatch")
    require(checks.get("terrain_material_layers") == EXPECTED_ENABLED_MATERIALS,
            f"GUI smoke terrain material layers mismatch")
    require(checks.get("commit_revision") == 1, f"GUI commit revision mismatch: {checks.get('commit_revision')}")
    require(checks.get("undo_revision") == 2, f"GUI undo revision mismatch: {checks.get('undo_revision')}")
    require(checks.get("quick_plus_revision") == 3, f"GUI Y +5 revision mismatch: {checks.get('quick_plus_revision')}")
    require(checks.get("quick_minus_revision") == 4, f"GUI Y -5 revision mismatch: {checks.get('quick_minus_revision')}")
    require("no_change" in checks.get("no_change_status", ""), "zero-offset error missing from GUI status")
    require("no_undo" in checks.get("no_undo_status", ""), "empty-undo error missing from GUI status")
    require("revision 1" in checks.get("commit_status", ""), "commit status did not report revision 1")
    require(checks.get("export_gates") == EXPECTED_GATES, f"GUI export gates mismatch: {checks.get('export_gates')}")
    staged = Path(checks.get("export_staged_path", ""))
    require(staged.is_file() and staged.name == "scn_multi_scene_1.sco", "GUI export staged SCO is missing")
    require(staged.parent.parent == project_c.resolve() and staged.parent.name.startswith("staging-"),
            "GUI export staged SCO is outside its private project")
    require("G1 PASS (fixed Native sample)" in checks.get("export_label", ""),
            "GUI export label did not show the fixed Native G1 result")
    return {
        "how": (
            "Real main.tscn loaded by project/ui_smoke.gd; the callbacks wired to Commit Move, Export, "
            "Undo, Quick Y +/-5 and Focus/Overview were invoked against the real backend, plus one synthetic "
            "left-click InputEventMouseButton sent to the real viewport pick handler. No backend response or "
            "screenshot pixels were mocked."
        ),
        "godot_exit_code": 0,
        "revision_sequence": [0, 1, 2, 3, 4],
        "staged_path_after_smoke": str(staged.relative_to(repo)) if staged.is_relative_to(repo) else str(staged),
        "checks": redact_repo_prefix(checks, repo),
    }



def capture_missing_gui(repo, source, sdk, godot, mcp_dll, backend, project, snapshot, evidence_png, work_dir):
    """Render the real GUI on a valid SCO with no terrain section; assert explicit diagnosis and no mesh."""
    snapshot_file = work_dir / f"accept-missing-{secrets.token_hex(4)}.json"
    write_json(snapshot_file, {"ok": True, "snapshot": snapshot})
    if evidence_png.exists():
        evidence_png.unlink()
    godot_project = repo / "tools/godot-map/project"
    command = [
        "xvfb-run", "-a", "-s", "-screen 0 1440x960x24",
        str(godot), "--path", str(godot_project), "--audio-driver", "Dummy", "--",
        "--project", str(project), "--snapshot", str(snapshot_file),
        "--mcp-dll", str(mcp_dll), "--sdk", str(sdk), "--backend", str(backend),
        "--python", sys.executable, "--source", str(source),
        "--capture", str(evidence_png),
    ]
    environment = os.environ.copy()
    environment.update({
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "DOTNET_ROOT": str(sdk),
        "PATH": str(sdk) + os.pathsep + environment.get("PATH", ""),
        "DOTNET_NOLOGO": "1", "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
    })
    result = run_bounded(command, timeout=150, env=environment)
    if result.returncode != 0:
        raise AcceptanceError(
            f"Godot missing-terrain capture exited {result.returncode}\nSTDOUT tail:\n{result.stdout[-2000:]}\n"
            f"STDERR tail:\n{result.stderr[-3000:]}")
    markers = [line[len("GODOT_CAPTURE_JSON="):] for line in result.stdout.splitlines()
               if line.startswith("GODOT_CAPTURE_JSON=")]
    require(len(markers) == 1, f"Godot missing-terrain capture marker missing or duplicated; stdout tail:\n{result.stdout[-2000:]}")
    try:
        meta = json.loads(markers[0])
    except json.JSONDecodeError as error:
        raise AcceptanceError(f"Godot missing-terrain capture marker is not valid JSON: {error}")
    require(evidence_png.is_file(), "Godot reported success but the missing-terrain evidence PNG is missing")
    png = png_metadata_and_stats(evidence_png)
    require([png["width"], png["height"]] == [1360, 840],
            f"missing-terrain capture resolution is {png['width']}x{png['height']}, expected 1360x840")
    require(meta.get("sha256") == png["sha256"], "Godot-reported missing-terrain capture hash differs from disk hash")
    require(meta.get("object_count") == len(snapshot["objects"]),
            f"missing-terrain GUI loaded {meta.get('object_count')} objects, expected {len(snapshot['objects'])}")
    require(meta.get("revision") == snapshot["revision"] == 0, "missing-terrain GUI revision mismatch")
    require(meta.get("content_hash") == snapshot["content_hash"], "missing-terrain GUI content hash mismatch")
    require(meta.get("terrain_status") == "missing", f"missing-terrain status is not explicit missing: {meta.get('terrain_status')}")
    require(meta.get("terrain_available") is False, "missing-terrain GUI reports terrain available")
    require(meta.get("terrain_mesh_present") is False, "missing-terrain GUI fabricated a terrain mesh")
    require(meta.get("terrain_vertex_count") == 0 and meta.get("terrain_triangle_count") == 0,
            "missing-terrain GUI has terrain geometry counts")
    require(meta.get("terrain_dimensions") == [0, 0], f"missing-terrain GUI dimensions are not empty: {meta.get('terrain_dimensions')}")
    diagnostic = meta.get("terrain_diagnostic", "")
    require(isinstance(diagnostic, str) and "terrain section" in diagnostic.lower(),
            f"missing-terrain GUI diagnostic is not explicit: {diagnostic!r}")
    require(meta.get("terrain_material_layers") == [] and meta.get("terrain_painted_materials") == [],
            "missing-terrain GUI invented material layers")
    require(meta.get("terrain_elevation", {}).get("nonzero_count") == 0,
            f"missing-terrain GUI invented elevation: {meta.get('terrain_elevation')}")
    stats = png["pixel_stats"]
    require(stats["distinct_color_buckets_5bit"] >= 16 and stats["bright_fraction"] >= 0.005,
            f"missing-terrain capture appears blank or nearly uniform: {stats}")
    require(stats["terrain_like_fraction"] <= 0.02,
            f"missing-terrain capture appears to contain fabricated terrain geometry: {stats}")
    return meta, png


def capture_missing_resource_gui(repo, source, sdk, godot, mcp_dll, backend, project, snapshot, evidence_png, work_dir):
    """Render a focused unresolved BRF object and verify its explicit placeholder and diagnostics."""
    snapshot_file = work_dir / f"accept-missing-resource-{secrets.token_hex(4)}.json"
    write_json(snapshot_file, {"ok": True, "snapshot": snapshot})
    if evidence_png.exists():
        evidence_png.unlink()
    godot_project = repo / "tools/godot-map/project"
    command = [
        "xvfb-run", "-a", "-s", "-screen 0 1440x960x24",
        str(godot), "--path", str(godot_project), "--audio-driver", "Dummy", "--",
        "--project", str(project), "--snapshot", str(snapshot_file),
        "--mcp-dll", str(mcp_dll), "--sdk", str(sdk), "--backend", str(backend),
        "--python", sys.executable, "--source", str(source),
        "--capture", str(evidence_png), "--auto-select-diagnostic", "mesh_not_found",
    ]
    environment = os.environ.copy()
    environment.update({
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "DOTNET_ROOT": str(sdk),
        "PATH": str(sdk) + os.pathsep + environment.get("PATH", ""),
        "DOTNET_NOLOGO": "1", "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
    })
    result = run_bounded(command, timeout=150, env=environment)
    if result.returncode != 0:
        raise AcceptanceError(
            f"Godot missing-resource capture exited {result.returncode}\nSTDOUT tail:\n{result.stdout[-2000:]}\n"
            f"STDERR tail:\n{result.stderr[-3000:]}")
    markers = [line[len("GODOT_CAPTURE_JSON="):] for line in result.stdout.splitlines()
               if line.startswith("GODOT_CAPTURE_JSON=")]
    require(len(markers) == 1, "Godot missing-resource capture marker missing or duplicated")
    try:
        meta = json.loads(markers[0])
    except json.JSONDecodeError as error:
        raise AcceptanceError(f"Godot missing-resource capture marker is not valid JSON: {error}")
    require(evidence_png.is_file(), "Godot reported success but the missing-resource evidence PNG is missing")
    png = png_metadata_and_stats(evidence_png)
    require([png["width"], png["height"]] == [1360, 840],
            f"missing-resource capture resolution is {png['width']}x{png['height']}, expected 1360x840")
    require(meta.get("sha256") == png["sha256"],
            "Godot-reported missing-resource capture hash differs from disk hash")
    require(meta.get("object_count") == EXPECTED_OBJECTS and meta.get("revision") == snapshot["revision"] == 0,
            "missing-resource capture loaded the wrong snapshot")
    selected = meta.get("selected_resource")
    require(isinstance(selected, dict) and selected.get("status") == "unresolved" and
            selected.get("diagnostic_code") == "mesh_not_found" and
            selected.get("name") == "small_rock" and selected.get("kind") == "Plant" and
            selected.get("rendered_as") == "placeholder" and selected.get("mesh_group") == "",
            f"missing-resource capture did not focus the unresolved placeholder: {selected}")
    resources = meta.get("resources", {})
    require(resources.get("diagnostics") == EXPECTED_RESOURCE_DIAGNOSTICS and
            resources.get("placeholder_node_count") == EXPECTED_PLACEHOLDER_OBJECTS and
            resources.get("real_model_node_count") == EXPECTED_RESOLVED_OBJECTS and
            resources.get("texture_load_failures") == 0,
            f"missing-resource GUI resource metadata mismatch: {resources.get('diagnostics')}")
    stats = png["pixel_stats"]
    require(stats["placeholder_like_fraction"] > 0.0005,
            f"missing-resource capture shows no distinguishable placeholder pixels: {stats}")
    return meta, png


def main():
    args = parse_args()
    if args.replay:
        repo = Path(args.repo).resolve() if args.repo else Path(__file__).resolve().parents[2]
        replay(args.replay, repo)
        print(f"GUI ACCEPT REPLAY PASS: {args.replay}")
        return
    repo = Path(args.repo).resolve()
    source = Path(args.source).resolve()
    sdk = Path(args.sdk).resolve()
    godot = Path(args.godot).resolve()
    mcp_dll = Path(args.mcp_dll).resolve()
    backend = repo / "tools/godot-map/backend.py"
    write_evidence = not args.no_write
    evidence_dir = (repo / "docs/evidence" if write_evidence
                    else repo / ".temp/godot-map/accept-evidence")
    evidence_png = evidence_dir / "godot-map-gui.png"
    evidence_json = evidence_dir / "godot-map-gui.json"
    missing_evidence_png = evidence_dir / "godot-map-gui-missing-terrain.png"
    missing_resource_png = evidence_dir / "godot-map-gui-missing-resource.png"
    work_dir = repo / ".temp/godot-map"

    evidence_dir.mkdir(parents=True, exist_ok=True)
    if write_evidence:
        for path in (evidence_png, evidence_json, missing_evidence_png, missing_resource_png):
            if path.exists():
                path.unlink()

    require(source.is_file(), f"fixed Native SCO not found: {source}")
    source_before = sha256_file(source)
    require(source_before == NATIVE_SOURCE_SHA,
            "--accept requires the fixed Native golden scn_multi_scene_1.sco (sha256 75c0e449...) for G1 PASS")
    require(backend.is_file(), "tools/godot-map/backend.py is missing")
    require(mcp_dll.is_file(), "built Mcp.dll is missing")
    missing_source = Path(os.environ.get(
        "GMBT_MISSING_SCENE", str(source.parent / "scn_castle_10_prison.sco"))).resolve()
    require(missing_source.is_file(), f"missing-terrain fixture SCO not found: {missing_source}")
    require(missing_source != source, "missing-terrain fixture must differ from the fixed Native source")
    missing_before = sha256_file(missing_source)

    module_root = source.parent.parent
    game_root = module_root.parent.parent if module_root.parent.name == "Modules" else module_root
    module_digest_roots = {
        "module": module_root,
        "common_res": game_root / "CommonRes",
        "textures": game_root / "Textures",
    }
    module_digests_before = {name: tree_digest(path) for name, path in module_digest_roots.items()}

    sdk_env = os.environ.copy()
    sdk_env.update({"DOTNET_ROOT": str(sdk), "DOTNET_NOLOGO": "1", "DOTNET_CLI_TELEMETRY_OPTOUT": "1"})
    sdk_version = subprocess.run([str(sdk / "dotnet"), "--version"], text=True, capture_output=True,
                                 timeout=30, env=sdk_env).stdout.strip()
    require(sdk_version == "8.0.428", f"pinned SDK version mismatch: {sdk_version!r}")
    godot_result = subprocess.run([str(godot), "--version"], text=True, capture_output=True, timeout=30)
    godot_version = godot_result.stdout.strip().splitlines()[0] if godot_result.stdout.strip() else ""
    require(godot_version.startswith("4.5.1"), f"Godot version mismatch: {godot_version!r}")
    require(subprocess.run(["which", "xvfb-run"], capture_output=True).returncode == 0, "xvfb-run is unavailable")
    check_godot_scripts(godot, sdk, repo / "tools/godot-map/project")

    projects = work_dir / "projects"
    run_dir = work_dir / "runs"
    run_dir.mkdir(parents=True, exist_ok=True)

    # 1) Fresh project --import plus complete bounded pagination.
    project_a = new_project(projects, "accept")
    init = run_backend(repo, backend, source, sdk, mcp_dll, project_a, "init")
    snap0 = init["snapshot"]
    check_snapshot_shape(snap0, "initial snapshot")
    require(snap0["revision"] == 0, "initial revision is not 0")
    require(snap0["source"]["name"] == source.name, "snapshot source filename mismatch")
    require(snap0["validation"] == {"ai_mesh_stale": False, "unknown_bytes_at_risk": False, "can_export": True},
            f"initial validation mismatch: {snap0['validation']}")
    require(snap0["sco_version"] == 4, "unexpected SCO version")
    first_prop = next(item for item in snap0["objects"] if item["kind"] == "Prop")
    require(uuid.UUID(first_prop["id"]), "first Prop id is not a UUID")

    resource_source_hashes = {}
    for model in snap0["models"].values():
        for submesh in model["submeshes"]:
            resource_source_hashes[submesh["brf_file"]] = submesh["brf_sha256"]
            texture = submesh["texture"]
            resource_source_hashes[texture["source_relative"]] = texture["source_sha256"]
    for relative, expected_hash in resource_source_hashes.items():
        path = game_root / relative
        require(path.is_file(), f"Resource source path is not inside the game root: {relative}")
        require(sha256_file(path) == expected_hash,
                f"Snapshot resource hash does not match the read-only module file: {relative}")
    resource_source_summary = {
        "checked_files": len(resource_source_hashes),
        "brf_files": len({m["brf_file"] for model in snap0["models"].values() for m in model["submeshes"]}),
        "texture_files": len({s["texture"]["source_relative"] for model in snap0["models"].values()
                              for s in model["submeshes"]}),
        "all_snapshot_hashes_match_sources": True,
        "source_hashes": resource_source_hashes,
    }

    # Error path: zero offsets must be rejected without changing project state.
    no_change = run_backend(repo, backend, source, sdk, mcp_dll, project_a, "commit-move",
                            "--object-id", first_prop["id"], "--dx", "0", "--dy", "0", "--dz", "0",
                            expect_ok=False)
    require(no_change["error"]["code"] == "no_change", f"unexpected no-change error: {no_change}")
    snap_after_no_change = run_backend(repo, backend, source, sdk, mcp_dll, project_a, "snapshot")["snapshot"]
    require(snap_after_no_change["revision"] == 0 and snap_after_no_change["content_hash"] == snap0["content_hash"],
            "no_change error mutated the project")

    # 2) First Prop: preview -> commit in one MCP session, then reopen with a fresh MCP session.
    move_offset = {"x": 0.0, "y": 5.0, "z": 0.0}
    moved = run_backend(repo, backend, source, sdk, mcp_dll, project_a, "commit-move",
                        "--object-id", first_prop["id"], "--dx", "0", "--dy", "5", "--dz", "0")
    snap1 = moved["snapshot"]
    move_result = moved["result"]
    check_snapshot_shape(snap1, "committed snapshot")
    require(snap1["revision"] == 1 and move_result["revision_before"] == 0 and move_result["revision_after"] == 1,
            "commit did not advance revision 0 -> 1")
    require(move_result["committed"]["revision"] == 1 and snap1["content_hash"] == move_result["committed"]["content_hash"],
            "commit result and snapshot disagree")
    require(snap1["content_hash"] != snap0["content_hash"], "commit did not change content hash")
    preview_id = move_result["preview_id"]
    require(str(uuid.UUID(preview_id)) == preview_id, "preview_id is not a UUID")
    require(move_result["preview_candidate_revision"] == 0 and move_result["preview_validation"]["ai_mesh_stale"] is True,
            "preview did not report a stale AI mesh candidate")
    require(move_result["committed"]["validation"] == {
        "ai_mesh_stale": True, "unknown_bytes_at_risk": False, "can_export": True,
    }, f"commit validation mismatch: {move_result['committed']['validation']}")
    require(snap1["validation"] == move_result["committed"]["validation"], "snapshot validation mismatch")
    moved_prop = find_object(snap1["objects"], first_prop["id"])
    require(moved_prop is not None and moved_prop["kind"] == "Prop", "moved Prop missing after commit")
    expected_position = {
        "x": first_prop["position"]["x"] + move_offset["x"],
        "y": first_prop["position"]["y"] + move_offset["y"],
        "z": first_prop["position"]["z"] + move_offset["z"],
    }
    require(positions_close(moved_prop["position"], expected_position),
            f"moved position mismatch: {moved_prop['position']} != {expected_position}")

    reopened1 = run_backend(repo, backend, source, sdk, mcp_dll, project_a, "snapshot")["snapshot"]
    require(reopened1["revision"] == 1 and reopened1["content_hash"] == snap1["content_hash"],
            "fresh MCP session did not read back revision 1")
    require(reopened1["session_id"] != snap1["session_id"], "fresh MCP process reused the session id")
    reopened_prop = find_object(reopened1["objects"], first_prop["id"])
    require(reopened_prop is not None and positions_close(reopened_prop["position"], expected_position),
            "fresh MCP session did not read back the moved position")
    require(reopened1["validation"] == {
        "ai_mesh_stale": True, "unknown_bytes_at_risk": False, "can_export": True,
    }, f"reopened validation mismatch: {reopened1['validation']}")

    # 3) Export + disk validate: real staged SCO, validation.json and G1 gates.
    exported = run_backend(repo, backend, source, sdk, mcp_dll, project_a, "export")
    snap_export = exported["snapshot"]
    export_result = exported["result"]
    report = export_result["export"]
    require(export_result["validated"] is True and export_result["validation_manifest_matches"] is True,
            "backend export was not validated")
    require(report["revision"] == 1 and report["content_hash"] == snap1["content_hash"],
            "export report revision/hash mismatch")
    require(report["gates"] == EXPECTED_GATES, f"export gates mismatch: {report['gates']}")
    require(report["object_count"] == EXPECTED_OBJECTS and report["sco_version"] == 4, "export report shape mismatch")
    require(report["terrain"] == {"width": 101, "height": 101, "layers": 13}, "export terrain summary mismatch")
    require(report["ai_mesh"] == {"vertices": 1110, "edges": 2126, "faces": 987}, "export AI mesh summary mismatch")
    staged_path = Path(export_result["staged_path"]).resolve()
    staging_dir = Path(export_result["staging_dir"]).resolve()
    require(staged_path.is_file(), "staged SCO is missing on disk")
    require(staged_path.parent == staging_dir, "staged SCO is not directly inside its staging directory")
    require(staging_dir.parent == project_a.resolve(), "staging directory escaped the private project")
    require(staging_dir.name == "staging-" + report["run_id"], "staging directory name does not match run_id")
    require(staged_path.name == report["artifact"] == "scn_multi_scene_1.sco", "staged artifact name mismatch")
    require({entry.name for entry in staging_dir.iterdir()} == {"scn_multi_scene_1.sco", "validation.json"},
            "staging directory contains unexpected entries")
    disk_sha = sha256_file(staged_path)
    require(disk_sha == report["staged_sha256"] == export_result["disk_sha256"],
            "staged SCO disk hash does not match export report")
    manifest = json.loads((staging_dir / "validation.json").read_text(encoding="utf-8"))
    require(manifest == report, "validation.json on disk differs from the export report")
    require(sha256_file(source) == source_before, "source SCO changed during export")
    require(sha256_file(project_a / "source.sco") == source_before, "project source copy differs from source SCO")
    try:
        staged_path_relative = str(staged_path.relative_to(repo))
        staging_dir_relative = str(staging_dir.relative_to(repo))
    except ValueError:
        staged_path_relative = str(staged_path)
        staging_dir_relative = str(staging_dir)

    # 4) Undo: revision 2 restores initial hash and position; source SCO untouched.
    undone = run_backend(repo, backend, source, sdk, mcp_dll, project_a, "undo")
    snap2 = undone["snapshot"]
    undo_result = undone["result"]
    check_snapshot_shape(snap2, "undone snapshot")
    require(undo_result["revision_before"] == 1 and undo_result["revision_after"] == 2 and snap2["revision"] == 2,
            "undo did not advance revision 1 -> 2")
    require(snap2["content_hash"] == snap0["content_hash"] == undo_result["content_hash_after"],
            "undo did not restore the initial content hash")
    require(snap2["validation"] == {"ai_mesh_stale": False, "unknown_bytes_at_risk": False, "can_export": True},
            f"undo validation mismatch: {snap2['validation']}")
    restored_prop = find_object(snap2["objects"], first_prop["id"])
    require(restored_prop is not None and positions_close(restored_prop["position"], first_prop["position"], 1e-6),
            "undo did not restore the selected Prop position")
    require(sha256_file(source) == source_before, "source SCO changed during undo")
    reopened2 = run_backend(repo, backend, source, sdk, mcp_dll, project_a, "snapshot")["snapshot"]
    require(reopened2["revision"] == 2 and reopened2["content_hash"] == snap0["content_hash"],
            "fresh MCP session did not read back revision 2")
    require(reopened2["session_id"] != snap2["session_id"], "second fresh MCP process reused the session id")
    restored_reopened = find_object(reopened2["objects"], first_prop["id"])
    require(restored_reopened is not None and positions_close(restored_reopened["position"], first_prop["position"], 1e-6),
            "fresh MCP session did not read back the restored position")
    require(reopened2["validation"]["ai_mesh_stale"] is False, "AI mesh stale flag did not clear after undo")

    no_undo = run_backend(repo, backend, source, sdk, mcp_dll, project_a, "undo", expect_ok=False)
    require(no_undo["error"]["code"] == "no_undo", f"unexpected empty-undo error: {no_undo}")
    after_no_undo = run_backend(repo, backend, source, sdk, mcp_dll, project_a, "snapshot")["snapshot"]
    require(after_no_undo["revision"] == 2 and after_no_undo["content_hash"] == snap0["content_hash"],
            "empty-undo error mutated the project")

    # 5) Real Godot GUI on a fresh real snapshot, rendered under xvfb + software OpenGL.
    project_b = new_project(projects, "gui")
    snapshot_b = run_backend(repo, backend, source, sdk, mcp_dll, project_b, "init")["snapshot"]
    check_snapshot_shape(snapshot_b, "GUI snapshot")
    require(snapshot_b["revision"] == 0, "GUI snapshot revision is not 0")
    evidence_png.parent.mkdir(parents=True, exist_ok=True)
    meta, png, _ = capture_gui(repo, source, sdk, godot, mcp_dll, backend, project_b, snapshot_b,
                               evidence_png, run_dir)
    selected_rank = next(index for index, item in enumerate(snapshot_b["objects"]) if item["id"] == meta["selected_id"])
    selected_snapshot_object = find_object(snapshot_b["objects"], meta["selected_id"])
    missing_resource_meta, missing_resource_png_stats = capture_missing_resource_gui(
        repo, source, sdk, godot, mcp_dll, backend, project_b, snapshot_b, missing_resource_png, run_dir)

    # 5b) Real GUI callback/pick/drag/redo smoke on its own fresh project (revisions 0 -> 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7).
    project_c = new_project(projects, "guismoke")
    snapshot_c = run_backend(repo, backend, source, sdk, mcp_dll, project_c, "init")["snapshot"]
    check_snapshot_shape(snapshot_c, "GUI smoke snapshot")
    require(snapshot_c["revision"] == 0, "GUI smoke snapshot revision is not 0")
    smoke_checks = smoke_gui(repo, source, sdk, godot, mcp_dll, backend, project_c, snapshot_c, run_dir)
    source_after = sha256_file(source)
    require(source_after == source_before, "source SCO hash changed during acceptance")

    # 5c) Real missing-terrain fixture: valid SCO with no terrain section renders an explicit diagnostic, no mesh.
    project_d = new_project(projects, "missing")
    missing_init = run_backend(repo, backend, missing_source, sdk, mcp_dll, project_d, "init")
    missing_snap = missing_init["snapshot"]
    missing_td = missing_snap.get("terrain_data")
    require(missing_snap.get("terrain") is None, "missing-terrain snapshot summary is not null")
    require(isinstance(missing_td, dict), "missing-terrain snapshot has no terrain_data")
    require(missing_td.get("revision") == missing_snap["revision"] == 0 and
            missing_td.get("content_hash") == missing_snap["content_hash"],
            "missing-terrain identity mismatch")
    require(missing_td.get("available") is False and missing_td.get("status") == "missing",
            f"missing-terrain status is not missing: {missing_td.get('status')}")
    require(isinstance(missing_td.get("diagnostic"), str) and "terrain section" in missing_td["diagnostic"].lower(),
            f"missing-terrain diagnostic is not explicit: {missing_td.get('diagnostic')!r}")
    require(missing_td.get("width") is None and missing_td.get("height") is None,
            "missing-terrain snapshot invented dimensions")
    require(missing_td.get("layers") == [] and missing_td.get("elevation") is None,
            "missing-terrain snapshot invented layers/elevation")
    require(missing_td.get("total") == 0 and missing_td.get("cells") == [],
            "missing-terrain snapshot invented cells")
    missing_pages = missing_td.get("pagination", {}).get("pages", [])
    require(len(missing_pages) == 1 and missing_pages[0]["count"] == 0 and
            missing_pages[0]["has_more"] is False and missing_pages[0]["next_offset"] is None,
            f"missing-terrain pagination mismatch: {missing_pages}")
    require(len(missing_snap["objects"]) == missing_snap["object_count"] and
            sum(missing_snap["kind_counts"].values()) == missing_snap["object_count"],
            "missing-terrain object pagination mismatch")
    require(missing_snap["source"]["sha256"] == missing_before,
            "missing-terrain source hash mismatch after import")
    missing_meta, missing_png = capture_missing_gui(
        repo, missing_source, sdk, godot, mcp_dll, backend, project_d, missing_snap,
        missing_evidence_png, run_dir)
    missing_after = sha256_file(missing_source)
    require(missing_after == missing_before, "missing-terrain fixture SCO hash changed during acceptance")
    require(sha256_file(project_d / "source.sco") == missing_before,
            "missing-terrain project source copy differs from fixture SCO")
    module_digests_after = {name: tree_digest(path) for name, path in module_digest_roots.items()}
    require(module_digests_after == module_digests_before,
            "Read-only module resources changed during acceptance")
    module_resource_check = {
        "roots": {name: {"file_count": value[1], "tree_sha256_before": value[0],
                         "tree_sha256_after": module_digests_after[name][0],
                         "unchanged": module_digests_after[name] == value}
                  for name, value in module_digests_before.items()},
        "all_unchanged": module_digests_after == module_digests_before,
        **resource_source_summary,
    }

    # 6) Persist evidence only after every check above has passed.
    evidence = {
        "schema_version": 1,
        "task": "T4-GODOT-GUI",
        "status": "PASS",
        "command": "bash tools/godot-map/run.sh --accept --source <fixed Native scn_multi_scene_1.sco>",
        "toolchain": {
            "sdk": sdk_version,
            "godot": godot_version,
            "renderer": "Godot GL Compatibility under xvfb with LIBGL_ALWAYS_SOFTWARE=1",
            "offline_mcp_build": "bwrap --unshare-all, pinned SDK, NuGet audit disabled",
        },
        "source": {
            "name": source.name,
            "sha256_before": source_before,
            "sha256_after": source_after,
            "unchanged": source_after == source_before,
            "project_copy_sha256": sha256_file(project_a / "source.sco"),
        },
        "canonical_state": {
            "owner": "MapCore project under .temp/godot-map/projects (existing Mcp.dll tools only)",
            "mcp_protocol": "2025-06-18",
            "mcp_tools": MCP_TOOLS,
            "backend": "tools/godot-map/backend.py",
            "godot_parses_or_writes_sco": False,
        },
        "initial_snapshot": {
            "revision": 0,
            "content_hash": snap0["content_hash"],
            "object_count": EXPECTED_OBJECTS,
            "unique_stable_ids": len({item["id"] for item in snap0["objects"]}),
            "kind_counts": snap0["kind_counts"],
            "pagination": {
                "limit": 200,
                "page_counts": [p["count"] for p in snap0["pagination"]["pages"]],
                "page_offsets": [p["offset"] for p in snap0["pagination"]["pages"]],
                "page_count": len(snap0["pagination"]["pages"]),
                "complete": True,
            },
            "validation": snap0["validation"],
            "source_name": snap0["source"]["name"],
            "source_sha256": snap0["source"]["sha256"],
            "sco_version": snap0["sco_version"],
            "terrain": snap0["terrain"],
            "terrain_projection": terrain_evidence(snap0["terrain_data"]),
            "resource_projection": {
                "module_status": snap0["resources"]["module_status"],
                "module_files_scanned": snap0["resources"]["module_files_scanned"],
                "module_files_skipped": snap0["resources"]["module_files_skipped"],
                "mesh_group_count": snap0["resources"]["mesh_group_count"],
                "material_count": snap0["resources"]["material_count"],
                "model_group_count": len(snap0["models"]),
                "submesh_count": sum(len(model["submeshes"]) for model in snap0["models"].values()),
                "triangle_count": sum(sub["triangle_count"] for model in snap0["models"].values()
                                      for sub in model["submeshes"]),
                "texture_count": len({sub["texture"]["source_sha256"] for model in snap0["models"].values()
                                      for sub in model["submeshes"]}),
                "resolved_object_count": sum(1 for item in snap0["objects"]
                                             if item["resource"]["status"] == "resolved"),
                "placeholder_object_count": sum(1 for item in snap0["objects"]
                                                if item["resource"]["status"] != "resolved"),
                "diagnostics": dict(sorted(
                    (code, sum(1 for item in snap0["objects"]
                               if item["resource"].get("diagnostic_code") == code))
                    for code in {item["resource"].get("diagnostic_code") for item in snap0["objects"]
                                 if item["resource"].get("diagnostic_code")}
                )),
                "coordinate_convention": (
                    "native X,Y -> Godot X,Z; native Z -> Godot Y; row-major rotation acts on scaled native "
                    "local column vector; 0.1 world units per native unit; prototype convention, not engine-verified"
                ),
            },
            "ai_mesh": snap0["ai_mesh"],
        },
        "module_resources": module_resource_check,
        "flow": {
            "no_change_error": {
                "ok": False, "code": no_change["error"]["code"],
                "revision_after": snap_after_no_change["revision"],
                "content_hash_unchanged": snap_after_no_change["content_hash"] == snap0["content_hash"],
            },
            "commit": {
                "object_id": first_prop["id"],
                "kind": "Prop",
                "offset": move_offset,
                "position_before": normalize_position(first_prop["position"]),
                "position_after": normalize_position(moved_prop["position"]),
                "preview_id": preview_id,
                "preview_candidate_hash": move_result["preview_candidate_hash"],
                "preview_validation": move_result["preview_validation"],
                "flow": move_result["flow"],
                "revision_after": 1,
                "content_hash_after": snap1["content_hash"],
                "validation_after": snap1["validation"],
                "reopened_mcp": {
                    "new_session_id": reopened1["session_id"] != snap1["session_id"],
                    "revision": reopened1["revision"],
                    "content_hash_matches": reopened1["content_hash"] == snap1["content_hash"],
                    "position": normalize_position(reopened_prop["position"]),
                    "ai_mesh_stale": reopened1["validation"]["ai_mesh_stale"],
                    "can_export": reopened1["validation"]["can_export"],
                },
            },
            "export": {
                "revision": report["revision"],
                "run_id": report["run_id"],
                "artifact": report["artifact"],
                "staging_dir": staging_dir_relative,
                "staged_path": staged_path_relative,
                "staged_sha256": report["staged_sha256"],
                "disk_sha256": disk_sha,
                "disk_hash_matches_report": disk_sha == report["staged_sha256"],
                "validation_json_matches_report": True,
                "validated": export_result["validated"],
                "gates": report["gates"],
                "object_count": report["object_count"],
                "sco_version": report["sco_version"],
                "terrain": report["terrain"],
                "ai_mesh": report["ai_mesh"],
            },
            "undo": {
                "revision_before": undo_result["revision_before"],
                "revision_after": undo_result["revision_after"],
                "content_hash_after": snap2["content_hash"],
                "restored_initial_content_hash": snap2["content_hash"] == snap0["content_hash"],
                "position_restored": positions_close(restored_prop["position"], first_prop["position"], 1e-6),
                "validation_after": snap2["validation"],
                "source_after_sha256": source_after,
                "source_unchanged": source_after == source_before,
                "reopened_mcp": {
                    "new_session_id": reopened2["session_id"] != snap2["session_id"],
                    "revision": reopened2["revision"],
                    "content_hash": reopened2["content_hash"],
                    "ai_mesh_stale": reopened2["validation"]["ai_mesh_stale"],
                },
                "no_undo_error": {
                    "ok": False, "code": no_undo["error"]["code"],
                    "revision_after": after_no_undo["revision"],
                    "content_hash_unchanged": after_no_undo["content_hash"] == snap2["content_hash"],
                },
            },
        },
        "gui": {
            "capture_path": str(evidence_png.relative_to(repo)),
            "resolution": {"width": png["width"], "height": png["height"]},
            "sha256": png["sha256"],
            "file_bytes": png["file_bytes"],
            "pixel_stats": png["pixel_stats"],
            "godot_exit_code": 0,
            "window_size": meta["window_size"],
            "viewport_3d_size": meta["viewport_size"],
            "ui_language": meta["ui_language"],
            "revision": meta["revision"],
            "content_hash": meta["content_hash"],
            "object_count": meta["object_count"],
            "kind_counts": {
                "Prop": int(meta["kind_counts"]["Prop"]),
                "Plant": int(meta["kind_counts"]["Plant"]),
                "Entry": int(meta["kind_counts"]["Entry"]),
            },
            "validation": meta["validation"],
            "selected_object_id": meta["selected_id"],
            "selected_kind": meta["selected_kind"],
            "selected_snapshot_index": selected_rank,
            "selected_native_position": normalize_position(selected_snapshot_object["position"]),
            "selected_screen_position": meta["selected_screen_position"],
            "selection_mode": "auto-select-kind Prop: first visible Prop chosen programmatically in the overview; no click was simulated",
            "terrain": {
                "status": meta["terrain_status"],
                "available": meta["terrain_available"],
                "diagnostic": meta["terrain_diagnostic"],
                "dimensions": meta["terrain_dimensions"],
                "mesh_present": meta["terrain_mesh_present"],
                "vertex_count": meta["terrain_vertex_count"],
                "triangle_count": meta["terrain_triangle_count"],
                "page_count": meta["terrain_page_count"],
                "elevation": meta["terrain_elevation"],
                "enabled_material_layers": meta["terrain_material_layers"],
                "painted_materials": meta["terrain_painted_materials"],
                "palette": meta["terrain_palette"],
                "mapping": meta["terrain_mapping"],
            },
            "snapshot_project": str(project_b.relative_to(repo)),
            "resources": meta["resources"],
            "selected_resource": meta["selected_resource"],
            "interaction_smoke": smoke_checks,
            "labels": [
                "Projection prototype",
                "MapCore via MCP",
                "G2 PASS (separate) / G3-G5 NOT VERIFIED",
            ],
        },
        "missing_terrain_fixture": {
            "source": {
                "name": missing_source.name,
                "sha256_before": missing_before,
                "sha256_after": missing_after,
                "unchanged": missing_after == missing_before,
                "project_copy_sha256": sha256_file(project_d / "source.sco"),
            },
            "snapshot": {
                "revision": missing_snap["revision"],
                "content_hash": missing_snap["content_hash"],
                "object_count": missing_snap["object_count"],
                "kind_counts": missing_snap["kind_counts"],
                "terrain_summary": missing_snap["terrain"],
                "terrain_projection": {
                    "available": missing_td["available"],
                    "status": missing_td["status"],
                    "diagnostic": missing_td["diagnostic"],
                    "width": missing_td["width"],
                    "height": missing_td["height"],
                    "layers": missing_td["layers"],
                    "elevation": missing_td["elevation"],
                    "total": missing_td["total"],
                    "cell_count": len(missing_td["cells"]),
                    "pagination": missing_td["pagination"],
                },
                "project": str(project_d.relative_to(repo)),
            },
            "gui": {
                "capture_path": str(missing_evidence_png.relative_to(repo)),
                "resolution": {"width": missing_png["width"], "height": missing_png["height"]},
                "sha256": missing_png["sha256"],
                "file_bytes": missing_png["file_bytes"],
                "pixel_stats": missing_png["pixel_stats"],
                "godot_exit_code": 0,
                "window_size": missing_meta["window_size"],
                "viewport_3d_size": missing_meta["viewport_size"],
                "revision": missing_meta["revision"],
                "content_hash": missing_meta["content_hash"],
                "object_count": missing_meta["object_count"],
                "terrain_status": missing_meta["terrain_status"],
                "terrain_available": missing_meta["terrain_available"],
                "terrain_diagnostic": missing_meta["terrain_diagnostic"],
                "terrain_dimensions": missing_meta["terrain_dimensions"],
                "terrain_mesh_present": missing_meta["terrain_mesh_present"],
                "terrain_vertex_count": missing_meta["terrain_vertex_count"],
                "terrain_triangle_count": missing_meta["terrain_triangle_count"],
                "terrain_material_layers": missing_meta["terrain_material_layers"],
                "terrain_painted_materials": missing_meta["terrain_painted_materials"],
                "terrain_elevation": missing_meta["terrain_elevation"],
            },
        },
        "missing_resource_fixture": {
            "source": source.name,
            "capture_path": str(missing_resource_png.relative_to(repo)),
            "resolution": {"width": missing_resource_png_stats["width"],
                           "height": missing_resource_png_stats["height"]},
            "sha256": missing_resource_png_stats["sha256"],
            "file_bytes": missing_resource_png_stats["file_bytes"],
            "pixel_stats": missing_resource_png_stats["pixel_stats"],
            "selected_resource": missing_resource_meta["selected_resource"],
            "resources": missing_resource_meta["resources"],
            "how": "Real Native snapshot with auto-select-diagnostic mesh_not_found focusing the unresolved Plant small_rock; placeholder only, no BRF geometry for that object.",
        },
        "boundaries": {
            "projection": (
                "Derived 3D projection only: native X and native Y are the ground axes; native Z is height "
                "(0.1 world units per native unit). The SCO terrain heightfield is rendered from bounded, "
                "revision-aware MCP terrain pages (101x101 cells, elevation and enabled material layers). "
                "Prop and Plant objects resolve read-only module BRF meshes and DDS diffuse textures through "
                "bounded MCP resource/model reads; unresolved resources use magenta diagnostic placeholders and "
                "never real mesh geometry. The terrain cell mapping (cell index * 3.0 native units, origin 0), "
                "row-major object rotation convention and DDS-to-overview texture presentation remain a "
                "documented prototype, not a production engine-verified coordinate/rotation mapping. This is "
                "not a production adapter."
            ),
            "canonical_state": (
                "Existing MapCore is the only canonical state. Every edit goes through Mcp.dll tools "
                "(preview -> commit in one session; undo; export; validate run_id). Godot never parses or writes SCO."
            ),
            "export_scope": (
                "The only written SCO is the staged copy inside the private project's staging-<run_id>/ directory. "
                "No MOD or game directory was touched; the source SCO was never written."
            ),
            "wine_and_game": "No Wine, Warband/WSE2, game process, network, package install, or game file change occurred.",
            "gates": {
                "export_report": EXPECTED_GATES,
                "G1_scope": "Staged SCO on-disk reparse, structure, hash and manifest verification for the fixed Native sample only.",
                "G2_context": "PASS was recorded separately earlier; this GUI prototype acceptance does not re-verify it.",
                "G3_G4_G5": "NOT VERIFIED",
                "gui_is_gate_evidence": False,
            },
            "known_limits": [
                "Resolved Prop/Plant objects display real BRF mesh geometries and DDS diffuse textures converted to derived PNGs; Entry points and unresolved names (small_rock in the Native sample) render explicit placeholder markers with machine-readable diagnostics instead of fabricated model geometry.",
                "BRF rotation uses a documented row-major column-vector prototype convention and DDS textures use the diffuse layer only; normal maps, shaders, vertex animation frames, skeletal animation and engine-verified axis/rotation conventions are not implemented.",
                "Terrain surface colors use a presentation palette keyed by real enabled material layer names and weights from the SCO; unpainted cells use a neutral base color, and ground_leveling is applied as raw RGB tinting.",
                "Terrain cell-to-native spacing/origin is derived from the fixed Native sample evidence and has not been engine-verified; true in-game ground height may include terrain-code base contribution not stored in the SCO.",
                "Only Prop objects can be moved; selecting a Plant or Entry shows details, and a move attempt returns a GUI error without changing state.",
                "The GUI runs as a visible window for a human; --accept uses xvfb only to capture one real rendered frame.",
                "GUI capture selection is programmatic (auto-select-kind), not a simulated mouse click.",
                "The missing-terrain fixture defaults to the sibling Native interior scn_castle_10_prison.sco (override with GMBT_MISSING_SCENE); it proves explicit missing diagnostics, not every incompatible terrain shape.",
            ],
        },
        "verified": [
            "Fresh random MapCore project imported by Mcp.dll --import from the read-only fixed Native SCO.",
            f"Complete bounded pagination: 4 pages of {EXPECTED_PAGE_COUNTS} objects = {EXPECTED_OBJECTS}; kind counts {EXPECTED_KIND_COUNTS}.",
            "Backend zero-offset move rejected as no_change without mutating revision or content hash.",
            "First Prop: preview and commit in one MCP session; revision 0 -> 1; ai_mesh_stale=true; fresh MCP process read-back matches.",
            "Export + staged validate: G1 PASS for fixed Native sample; G2-G5 NOT VERIFIED; disk SCO hash and validation.json match the report.",
            "Undo: revision 1 -> 2; initial content hash and Prop position restored; ai_mesh_stale=false; fresh MCP process read-back matches.",
            "Empty undo rejected as no_undo without mutating state; source SCO hash unchanged before/after.",
            "Real Godot 4.5.1 GUI window 1360x840 rendered a real snapshot under xvfb + software GL and exited 0.",
            "Screenshot is non-blank PNG 1360x840 with sha256 recorded; GUI loaded 624 objects and auto-selected a real Prop for details.",
            "Real main.tscn callbacks: viewport pick, zero-offset error, Commit Move, ground-plane Prop drag (preview-only ghost, cancel no-mutation, commit revision 5), Export, Focus/Overview, Undo, Redo (re-applies undone commit at revision 3), empty-undo error and Quick Y +/-5 passed against the real backend (revisions 0->1->2->3->4->5, then undo->redo to 6->7).",
            "Bounded revision-aware MCP terrain pages returned the real 101x101 Native terrain: 13 layers, enabled gray_stone/turf/steppe/forest/village/path, elevation -1.03693..18.92207, 5088 non-zero cells, 869 material cells, 11 leveling cells (5 pages of 2048).",
            "Real Godot terrain mesh has 10201 vertices, 20000 triangles and vertex colors from the real material weights + raw leveling tint; capture is non-blank and the source SCO hash is unchanged.",
            "Missing-terrain fixture (valid SCO with no terrain section) reported status=missing with a diagnostic, rendered zero terrain vertices/triangles and no fabricated mesh; fixture SHA was unchanged.",
            "Bounded MCP resources/mesh reads resolved 220 read-only BRF files (1 skipped) into 2939 mesh groups and 633 materials; 502/624 objects resolved to 69 BRF model groups with 134 submeshes, 32139 triangles and 34 real DDS textures; 122 unresolved objects (33 Plants with mesh_not_found, 89 Entry points with entry_point_no_mesh) rendered diagnostic placeholders.",
            "Real Godot frame rendered explicit BRF model geometry and applied 134 textured surfaces with zero texture load failures; recorded non-unit scale and rotation transform samples match recorded native position/rotation/scale within tolerance under the documented prototype convention.",
            "Missing-asset capture focused the unresolved small_rock Plant and rendered a distinguishable magenta placeholder with mesh_not_found diagnostics; read-only module resource tree digests and source hashes stayed unchanged.",
        ],
    }
    validate_evidence(evidence, repo)
    if write_evidence:
        write_json(evidence_json, evidence)
        replay(evidence_json, repo)
        tampered = json.loads(evidence_json.read_text(encoding="utf-8"))
        tampered["status"] = "FAIL"
        try:
            validate_evidence(tampered, repo)
            raise AcceptanceError("tampered evidence status was accepted")
        except AcceptanceError as error:
            if str(error) == "tampered evidence status was accepted":
                raise
        tampered_count = json.loads(evidence_json.read_text(encoding="utf-8"))
        tampered_count["initial_snapshot"]["object_count"] = 0
        try:
            validate_evidence(tampered_count, repo)
            raise AcceptanceError("tampered evidence object count was accepted")
        except AcceptanceError as error:
            if str(error) == "tampered evidence object count was accepted":
                raise
    else:
        print(f"GUI ACCEPT PASS (--no-write; tracked docs/evidence untouched; captures under {evidence_dir.relative_to(repo)})")

    summary = {
        "status": "PASS",
        "evidence_png": str(evidence_png),
        "evidence_json": str(evidence_json),
        "resolution": f"{png['width']}x{png['height']}",
        "sha256": png["sha256"],
        "objects": EXPECTED_OBJECTS,
        "kind_counts": EXPECTED_KIND_COUNTS,
        "revisions": {"initial": 0, "after_commit": 1, "after_undo": 2},
        "gates": EXPECTED_GATES,
        "g2_note": "G2 PASS recorded separately; G3-G5 NOT VERIFIED; GUI is not gate evidence.",
        "staged_path": staged_path_relative,
        "selected_prop": meta["selected_id"],
        "gui_interaction_smoke": "PASS (callbacks real backend; revisions 0->1->2->3->4->5, undo->redo to 6->7)",
        "terrain": {
            "status": meta["terrain_status"],
            "dimensions": meta["terrain_dimensions"],
            "mesh_vertices": meta["terrain_vertex_count"],
            "mesh_triangles": meta["terrain_triangle_count"],
            "elevation": meta["terrain_elevation"],
            "enabled_material_layers": meta["terrain_material_layers"],
        },
        "resources": {
            "status": meta["resources"]["module_status"],
            "model_groups": meta["resources"]["model_group_count"],
            "submeshes": meta["resources"]["submesh_count"],
            "triangles": meta["resources"]["triangle_count"],
            "real_textures": meta["resources"]["texture_count"],
            "resolved_objects": meta["resources"]["resolved_object_count"],
            "placeholder_objects": meta["resources"]["placeholder_node_count"],
            "texture_load_failures": meta["resources"]["texture_load_failures"],
        },
        "missing_resource_fixture": {
            "source": source.name,
            "selected_object": missing_resource_meta["selected_resource"]["name"],
            "diagnostic_code": missing_resource_meta["selected_resource"]["diagnostic_code"],
            "rendered_as": missing_resource_meta["selected_resource"]["rendered_as"],
            "capture_png": str(missing_resource_png),
            "capture_sha256": missing_resource_png_stats["sha256"],
        },
        "missing_terrain_fixture": {
            "source": missing_source.name,
            "status": missing_meta["terrain_status"],
            "mesh_present": missing_meta["terrain_mesh_present"],
            "capture_png": str(missing_evidence_png),
            "capture_sha256": missing_png["sha256"],
        },
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    try:
        main()
    except AcceptanceError as error:
        print(f"ACCEPT FAIL: {error}", file=sys.stderr)
        sys.exit(1)
    except subprocess.TimeoutExpired as error:
        print(f"ACCEPT FAIL: command timed out: {error}", file=sys.stderr)
        sys.exit(1)
    except Exception as error:  # Last-resort honest failure without hiding unexpected bugs.
        import traceback
        traceback.print_exc()
        print(f"ACCEPT FAIL: unexpected {type(error).__name__}: {error}", file=sys.stderr)
        sys.exit(1)