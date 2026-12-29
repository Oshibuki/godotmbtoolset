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
MCP_TOOLS = ["commit", "export", "preview", "read", "read_delta", "read_objects", "undo", "validate"]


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
    parser.add_argument("--repo", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--sdk", required=True)
    parser.add_argument("--godot", required=True)
    parser.add_argument("--mcp-dll", required=True)
    return parser.parse_args()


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
    result = subprocess.run(command_line, text=True, capture_output=True, timeout=timeout)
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
            buckets.add(((red >> 3) << 10) | ((green >> 3) << 5) | (blue >> 3))
    stats = {
        "sampled_pixels": total,
        "mean_rgb": [round(sums[i] / total, 2) for i in range(3)],
        "bright_fraction": round(bright / total, 4),
        "distinct_color_buckets_5bit": len(buckets),
    }
    return {
        "width": width, "height": height, "file_bytes": len(data), "sha256": sha256_bytes(data),
        "pixel_stats": stats,
    }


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
    result = subprocess.run(command, text=True, capture_output=True, timeout=150, env=environment)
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
    require(meta.get("selected_kind") == "Prop", f"GUI auto-selection is not a Prop: {meta.get('selected_kind')}")
    selected = find_object(snapshot_b["objects"], meta.get("selected_id"))
    require(selected is not None and selected["kind"] == "Prop", "GUI selected object is not in the real snapshot")
    require(positions_close(selected["position"], meta.get("selected_native_position", {}), 1e-9),
            "GUI selected native position differs from snapshot")
    screen = meta.get("selected_screen_position")
    require(isinstance(screen, list) and len(screen) == 2, "GUI has no selected screen position")
    viewport = meta.get("viewport_size", [])
    require(isinstance(viewport, list) and len(viewport) == 2 and viewport[0] > 700 and viewport[1] > 600,
            f"3D viewport is unexpectedly small: {viewport}")
    require(0 < screen[0] < viewport[0] and 0 < screen[1] < viewport[1],
            f"auto-selected Prop is outside the 3D viewport: {screen} of {viewport}")
    stats = png["pixel_stats"]
    require(stats["distinct_color_buckets_5bit"] >= 32 and stats["bright_fraction"] >= 0.01,
            f"capture appears blank or nearly uniform: {stats}")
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
    result = subprocess.run(command, text=True, capture_output=True, timeout=150, env=environment)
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
        "quick_minus_hash_restored",
    ):
        require(checks.get(key) is True, f"GUI interaction smoke check failed: {key}={checks.get(key)!r}")
    require(not checks.get("undo_stale", True), "GUI undo did not clear ai_mesh_stale")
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


def main():
    args = parse_args()
    repo = Path(args.repo).resolve()
    source = Path(args.source).resolve()
    sdk = Path(args.sdk).resolve()
    godot = Path(args.godot).resolve()
    mcp_dll = Path(args.mcp_dll).resolve()
    backend = repo / "tools/godot-map/backend.py"
    evidence_png = repo / "docs/evidence/godot-map-gui.png"
    evidence_json = repo / "docs/evidence/godot-map-gui.json"
    work_dir = repo / ".temp/godot-map"

    for path in (evidence_png, evidence_json):
        if path.exists():
            path.unlink()

    require(source.is_file(), f"fixed Native SCO not found: {source}")
    source_before = sha256_file(source)
    require(source_before == NATIVE_SOURCE_SHA,
            "--accept requires the fixed Native golden scn_multi_scene_1.sco (sha256 75c0e449...) for G1 PASS")
    require(backend.is_file(), "tools/godot-map/backend.py is missing")
    require(mcp_dll.is_file(), "built Mcp.dll is missing")

    sdk_env = os.environ.copy()
    sdk_env.update({"DOTNET_ROOT": str(sdk), "DOTNET_NOLOGO": "1", "DOTNET_CLI_TELEMETRY_OPTOUT": "1"})
    sdk_version = subprocess.run([str(sdk / "dotnet"), "--version"], text=True, capture_output=True,
                                 timeout=30, env=sdk_env).stdout.strip()
    require(sdk_version == "8.0.428", f"pinned SDK version mismatch: {sdk_version!r}")
    godot_result = subprocess.run([str(godot), "--version"], text=True, capture_output=True, timeout=30)
    godot_version = godot_result.stdout.strip().splitlines()[0] if godot_result.stdout.strip() else ""
    require(godot_version.startswith("4.5.1"), f"Godot version mismatch: {godot_version!r}")
    require(subprocess.run(["which", "xvfb-run"], capture_output=True).returncode == 0, "xvfb-run is unavailable")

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

    # 5b) Real GUI callback/pick smoke on its own fresh project (revisions 0 -> 1 -> 2 -> 3 -> 4).
    project_c = new_project(projects, "guismoke")
    snapshot_c = run_backend(repo, backend, source, sdk, mcp_dll, project_c, "init")["snapshot"]
    check_snapshot_shape(snapshot_c, "GUI smoke snapshot")
    require(snapshot_c["revision"] == 0, "GUI smoke snapshot revision is not 0")
    smoke_checks = smoke_gui(repo, source, sdk, godot, mcp_dll, backend, project_c, snapshot_c, run_dir)
    source_after = sha256_file(source)
    require(source_after == source_before, "source SCO hash changed during acceptance")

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
            "ai_mesh": snap0["ai_mesh"],
        },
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
            "snapshot_project": str(project_b.relative_to(repo)),
            "interaction_smoke": smoke_checks,
            "labels": [
                "Projection prototype",
                "MapCore via MCP",
                "G2 PASS (separate) / G3-G5 NOT VERIFIED",
            ],
        },
        "boundaries": {
            "projection": (
                "Derived 3D projection only: native X and native Y are the ground axes; native Z is height "
                "(0.1 world units per native unit). Objects are shown as points/volumes. SCO terrain heightfield "
                "and BRF meshes are NOT projected. This is not a production adapter."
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
                "UI displays object markers, not SCO terrain elevation or BRF meshes; marker sizes are presentation volumes.",
                "Only Prop objects can be moved; selecting a Plant or Entry shows details, and a move attempt returns a GUI error without changing state.",
                "The GUI runs as a visible window for a human; --accept uses xvfb only to capture one real rendered frame.",
                "GUI capture selection is programmatic (auto-select-kind), not a simulated mouse click.",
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
            "Real main.tscn callbacks: viewport pick, zero-offset error, Commit Move, Export, Focus/Overview, Undo, empty-undo error and Quick Y +/-5 passed against the real backend (revisions 0->1->2->3->4).",
        ],
    }
    write_json(evidence_json, evidence)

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
        "gui_interaction_smoke": "PASS (callbacks real backend; revisions 0->1->2->3->4)",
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