#!/usr/bin/env python3
"""M1 production editor plugin acceptance: real Godot editor + dock round trip.

Launches the pinned Godot 4.5.1 Mono editor under xvfb with the production
EditorPlugin enabled, lets the dock load the real Native MapCore snapshot, and
drives the real dock callbacks (select, zero-offset preview rejection, preview ->
commit move, staged export, undo). Records replayable evidence and rejects
tampered records; also checks the plugin-missing negative case.
"""
import argparse
import copy
import hashlib
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PROJECT_DIR = REPO / "tools" / "godot-map" / "project"
DEFAULT_SOURCE = Path.home() / ".steam/steam/steamapps/common/MountBlade Warband/Modules/Native/SceneObj/scn_multi_scene_1.sco"
DEFAULT_GODOT = os.environ.get(
    "GMBT_GODOT",
    str(Path.home() / ".cache" / "godotmbtoolset" / "spike-451" / "engine" /
        "Godot_v4.5.1-stable_mono_linux_x86_64" / "Godot_v4.5.1-stable_mono_linux.x86_64"),
)
DEFAULT_SDK = os.environ.get(
    "GMBT_DOTNET_SDK",
    str(Path.home() / ".cache" / "godotmbtoolset" / "spike-451" / "sdk"),
)
DEFAULT_EVIDENCE = REPO / "docs" / "evidence" / "m1-plugin-acceptance.json"
SCHEMA = "godotmb.m1_plugin_acceptance.v1"
SOURCE_SHA256 = "75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f"
EXPECTED_CONTENT_HASH = "218ff0e2b227c96fc8e7a718978d37be4a0e66f19af14fdec127e6118a87fe32"
EXPECTED_KIND_COUNTS = {"Entry": 89, "Plant": 323, "Prop": 212}
EXPECTED_OBJECT_COUNT = 624


class AcceptanceError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise AcceptanceError(message)


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_bounded(command, *, timeout, env=None):
    process = subprocess.Popen(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               env=env, start_new_session=True)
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
        raise AcceptanceError(f"command timed out after {timeout}s: {' '.join(command[:3])}\n"
                              f"STDOUT tail:\n{stdout[-1000:]}\nSTDERR tail:\n{stderr[-2000:]}")
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def editor_environment(source, sdk, mcp_dll, backend, project_root, *, autoload=True, accept=True):
    environment = os.environ.copy()
    environment.update({
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "DOTNET_ROOT": str(sdk),
        "PATH": str(sdk) + os.pathsep + environment.get("PATH", ""),
        "DOTNET_NOLOGO": "1",
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        "GMBT_SOURCE_SCO": str(source),
        "GMBT_MCP_DLL": str(mcp_dll),
        "GMBT_SDK": str(sdk),
        "GMBT_BACKEND": str(backend),
        "GMBT_PYTHON": sys.executable,
        "GMBT_PROJECT_ROOT": str(project_root),
    })
    if autoload:
        environment["GMBT_PLUGIN_AUTOLOAD"] = "1"
    if accept:
        environment["GMBT_PLUGIN_ACCEPT"] = "1"
    return environment


def marker_values(stdout, prefix):
    return [line[len(prefix):] for line in stdout.splitlines() if line.startswith(prefix)]


def validate_result(result, snapshot_marker=None):
    require(isinstance(result, dict), "acceptance result is not an object")
    require(result.get("status") == "PASS", f"acceptance status is {result.get('status')}")
    require(result.get("editor_mode") is True, "acceptance did not run in the Godot editor")
    require(str(result.get("godot_version", "")).startswith("4.5.1"), "unexpected Godot version")
    dock = result.get("dock", {})
    require(isinstance(dock, dict) and dock.get("name") == "GodotMBToolset", "dock name mismatch")
    require(dock.get("in_tree") is True, "dock is not registered in the editor tree")
    require(dock.get("main_editor_present") is True, "dock did not load the map editor")
    snapshot = result.get("snapshot", {})
    require(snapshot.get("object_count") == EXPECTED_OBJECT_COUNT,
            f"snapshot object count mismatch: {snapshot.get('object_count')}")
    require(snapshot.get("revision") == 0, "snapshot start revision is not 0")
    require(snapshot.get("content_hash") == EXPECTED_CONTENT_HASH, "snapshot content hash mismatch")
    require(snapshot.get("terrain_status") == "available", "terrain is not available")
    require(snapshot.get("terrain_width") == 101 and snapshot.get("terrain_height") == 101,
            "terrain dimensions mismatch")
    kind_counts = snapshot.get("kind_counts", {})
    require({str(k): int(v) for k, v in kind_counts.items()} == EXPECTED_KIND_COUNTS,
            f"snapshot kind counts mismatch: {kind_counts}")
    inspector = result.get("inspector", {})
    require(isinstance(inspector, dict) and str(inspector.get("id", "")) != "", "inspector object id missing")
    require(inspector.get("kind") == "Prop", "inspector selected object is not a Prop")
    require(inspector.get("has_rotation") is True and inspector.get("has_scale") is True
            and inspector.get("has_position") is True, "inspector lacks native fields")
    preview = result.get("preview_zero_offset", {})
    require(preview.get("rejected") is True, "zero-offset preview was not rejected")
    require(preview.get("revision") == 0, "zero-offset preview mutated revision")
    require("no_change" in str(preview.get("status", "")), "zero-offset preview lacks no_change status")
    commit = result.get("commit", {})
    require(commit.get("revision") == 1, f"commit revision is {commit.get('revision')}, expected 1")
    require(commit.get("moved_by_five") is True, "commit move did not move the Prop by +5")
    require(commit.get("ai_mesh_stale") is True, "commit did not mark AI mesh stale")
    require(commit.get("can_export") is True, "commit reports export blocked")
    export = result.get("export", {})
    require(export.get("validated") is True, "staged export was not validated")
    require(export.get("staged_exists") is True, "staged SCO file is missing")
    staged_path = str(export.get("staged_path", ""))
    require("/staging-" in staged_path and staged_path.endswith("/scn_multi_scene_1.sco"),
            f"staged path is not a staged SCO: {staged_path}")
    undo = result.get("undo", {})
    require(undo.get("revision") == 2, f"undo revision is {undo.get('revision')}, expected 2")
    require(undo.get("content_hash_restored") is True, "undo did not restore the content hash")
    require(undo.get("content_hash") == EXPECTED_CONTENT_HASH, "undo content hash mismatch")
    require(undo.get("ai_mesh_stale") is False, "undo did not restore AI-fresh state")
    if snapshot_marker is not None:
        require(isinstance(snapshot_marker, dict), "snapshot marker is not an object")
        require(snapshot_marker.get("editor_mode") is True, "snapshot marker is not from the editor")
        require(snapshot_marker.get("dock_name") == "GodotMBToolset" and snapshot_marker.get("dock_in_tree") is True,
                "snapshot marker lacks the registered dock")
        require(snapshot_marker.get("object_count") == EXPECTED_OBJECT_COUNT, "snapshot marker object count mismatch")
        require(snapshot_marker.get("revision") == 0 and snapshot_marker.get("content_hash") == EXPECTED_CONTENT_HASH,
                "snapshot marker identity mismatch")
        panels = snapshot_marker.get("panels", {})
        require(isinstance(panels, dict) and all(panels.get(name) is True for name in ("projection", "inspector", "export")),
                f"snapshot marker panels incomplete: {panels}")


def prepare_project_copy(work_dir):
    """Run the editor against a private copy so editor startup never mutates repo files."""
    copy_dir = work_dir / ("project-copy-" + secrets.token_hex(4))
    if copy_dir.exists():
        shutil.rmtree(copy_dir)
    shutil.copytree(
        PROJECT_DIR, copy_dir,
        ignore=shutil.ignore_patterns(".godot", "*.uid", "__pycache__"),
    )
    return copy_dir


def run_plugin_acceptance(godot, sdk, mcp_dll, backend, source, project_root, work_dir, project_copy):
    project_root.mkdir(parents=True, exist_ok=True)
    environment = editor_environment(source, sdk, mcp_dll, backend, project_root)
    command = [
        "xvfb-run", "-a", "-s", "-screen 0 1440x960x24",
        str(godot), "--editor", "--path", str(project_copy),
        "--audio-driver", "Dummy",
    ]
    result = run_bounded(command, timeout=240, env=environment)
    combined = (result.stdout or "") + (result.stderr or "")
    log_path = work_dir / f"plugin-accept-{secrets.token_hex(4)}.log"
    log_path.write_text(combined, encoding="utf-8")
    require(result.returncode == 0,
            f"Godot editor plugin acceptance exited {result.returncode}; log={log_path}\n{combined[-2500:]}")
    for marker in ("SCRIPT ERROR", "Parse Error", "Failed to load script"):
        require(marker not in combined, f"Godot editor reported {marker}; log={log_path}")
    entered = [line for line in combined.splitlines() if line.startswith("GMBT_PLUGIN_ENTERED")]
    require(len(entered) == 1, f"plugin entered marker missing or duplicated; log={log_path}")
    require("editor=true" in entered[0], "plugin did not load in editor mode")
    accept_markers = marker_values(combined, "GMBT_PLUGIN_ACCEPT_JSON=")
    require(len(accept_markers) == 1, f"acceptance marker missing or duplicated; log={log_path}")
    try:
        accept_result = json.loads(accept_markers[0])
    except json.JSONDecodeError as error:
        raise AcceptanceError(f"acceptance marker is not valid JSON: {error}")
    snapshot_markers = marker_values(combined, "GMBT_PLUGIN_SNAPSHOT=")
    require(len(snapshot_markers) == 1, f"snapshot marker missing or duplicated; log={log_path}")
    try:
        snapshot_marker = json.loads(snapshot_markers[0])
    except json.JSONDecodeError as error:
        raise AcceptanceError(f"snapshot marker is not valid JSON: {error}")
    validate_result(accept_result, snapshot_marker)
    return accept_result, snapshot_marker, log_path


def run_plugin_missing_negative(godot, sdk, source, backend, mcp_dll, work_dir):
    """A project without the addon enabled must not emit plugin acceptance markers."""
    negative_project = work_dir / "negative-project"
    if negative_project.exists():
        shutil.rmtree(negative_project)
    negative_project.mkdir(parents=True)
    for name in ("project.godot", "main.tscn", "main.gd", "minimap.gd", "coordinate_mapping.gd"):
        source_file = PROJECT_DIR / name
        if source_file.exists():
            shutil.copy2(source_file, negative_project / name)
    project_godot = (negative_project / "project.godot").read_text(encoding="utf-8")
    filtered = []
    skip = False
    for line in project_godot.splitlines():
        stripped = line.strip()
        if stripped == "[editor_plugins]":
            skip = True
            continue
        if skip and stripped.startswith("["):
            skip = False
        if not skip:
            filtered.append(line)
    (negative_project / "project.godot").write_text("\n".join(filtered) + "\n", encoding="utf-8")
    environment = editor_environment(source, sdk, mcp_dll, backend, work_dir / "negative-projects")
    command = [
        str(godot), "--headless", "--editor", "--path", str(negative_project), "--quit-after", "3",
    ]
    result = run_bounded(command, timeout=90, env=environment)
    combined = (result.stdout or "") + (result.stderr or "")
    rejected = "GMBT_PLUGIN_ENTERED" not in combined and "GMBT_PLUGIN_ACCEPT_JSON=" not in combined
    require(rejected, "plugin-missing negative case unexpectedly produced plugin markers")
    return {"case": "plugin_missing", "rejected": True, "editor_exit": result.returncode}


def build_evidence(godot, source, accept_result, snapshot_marker, negative, log_path, project_root):
    home_prefix = str(Path.home())

    def normalize(value):
        text = str(value)
        text = text.replace(str(REPO) + os.sep, "").replace(str(REPO), ".")
        if text.startswith(home_prefix + os.sep):
            text = "~" + text[len(home_prefix):]
        return text

    def scene_name(path):
        return Path(str(path)).name

    normalized = copy.deepcopy(accept_result)
    normalized["snapshot"]["project"] = normalize(normalized["snapshot"].get("project", ""))
    normalized["snapshot"]["source"] = scene_name(normalized["snapshot"].get("source", ""))
    normalized["export"]["staged_path"] = normalize(normalized["export"].get("staged_path", ""))
    normalized_marker = copy.deepcopy(snapshot_marker)
    normalized_marker["project"] = normalize(normalized_marker.get("project", ""))
    normalized_marker["source"] = scene_name(normalized_marker.get("source", ""))
    normalized_marker["backend"] = normalize(normalized_marker.get("backend", ""))
    return {
        "schema": SCHEMA,
        "milestone": "M1",
        "source": {
            "scene": "scn_multi_scene_1.sco",
            "sha256": sha256_file(source),
        },
        "godot": {
            "executable": normalize(godot),
            "version": normalized.get("godot_version", ""),
            "mode": "real Godot editor under xvfb + software GL, plugin enabled",
        },
        "plugin": {
            "addon": "res://addons/godot_mb_toolset/plugin.cfg",
            "entered_editor_mode": True,
            "dock_name": "GodotMBToolset",
        },
        "result": normalized,
        "snapshot_marker": normalized_marker,
        "negative_plugin_missing": negative,
        "log_file": normalize(log_path),
        "status": "PASS",
        "boundary": (
            "Automated evidence from a real pinned Godot 4.5.1 Mono editor under xvfb. "
            "Drives the dock callbacks through the real MapCore MCP backend. "
            "Does not sign or satisfy the M1 human checklist item; human plugin/dock/"
            "edit-export signature remains pending the operator."
        ),
    }


def validate_evidence(evidence):
    require(isinstance(evidence, dict), "evidence is not an object")
    require(evidence.get("schema") == SCHEMA, f"evidence schema mismatch: {evidence.get('schema')}")
    require(evidence.get("status") == "PASS", "evidence status is not PASS")
    require(evidence.get("milestone") == "M1", "evidence milestone is not M1")
    source = evidence.get("source", {})
    require(source.get("scene") == "scn_multi_scene_1.sco", "evidence source scene mismatch")
    require(source.get("sha256") == SOURCE_SHA256, "evidence source SHA-256 mismatch")
    godot = evidence.get("godot", {})
    require(str(godot.get("version", "")).startswith("4.5.1"), "evidence Godot version mismatch")
    require(str(godot.get("mode", "")) != "", "evidence Godot mode missing")
    plugin = evidence.get("plugin", {})
    require(plugin.get("entered_editor_mode") is True, "evidence plugin did not enter editor mode")
    require(plugin.get("dock_name") == "GodotMBToolset", "evidence plugin dock mismatch")
    validate_result(evidence.get("result"), evidence.get("snapshot_marker"))
    negative = evidence.get("negative_plugin_missing", {})
    require(isinstance(negative, dict) and negative.get("case") == "plugin_missing"
            and negative.get("rejected") is True, "evidence lacks plugin-missing negative rejection")
    require(str(evidence.get("boundary", "")) != "", "evidence boundary note missing")


def verify(godot, sdk, mcp_dll, backend, source, evidence_path, work_dir, write_evidence=True):
    require(Path(godot).is_file(), f"Godot executable missing: {godot}")
    require(Path(sdk, "dotnet").is_file(), f"SDK dotnet missing: {sdk}")
    require(Path(mcp_dll).is_file(), f"MCP DLL missing: {mcp_dll}")
    require(Path(backend).is_file(), f"backend missing: {backend}")
    require(Path(source).is_file(), f"source SCO missing: {source}")
    require(sha256_file(source) == SOURCE_SHA256, "source SCO SHA-256 differs from fixed Native sample")
    work_dir.mkdir(parents=True, exist_ok=True)
    project_root = work_dir / ("plugin-accept-" + secrets.token_hex(4))
    project_copy = prepare_project_copy(work_dir)
    accept_result, snapshot_marker, log_path = run_plugin_acceptance(
        godot, sdk, mcp_dll, backend, source, project_root, work_dir, project_copy)
    negative = run_plugin_missing_negative(godot, sdk, source, backend, mcp_dll, work_dir)
    evidence = build_evidence(godot, source, accept_result, snapshot_marker, negative, log_path, project_root)
    validate_evidence(evidence)

    # Tamper negatives on evidence and acceptance result.
    tampered = copy.deepcopy(evidence)
    tampered["result"]["commit"]["revision"] = 0
    try:
        validate_evidence(tampered)
        raise AcceptanceError("tampered commit revision was accepted")
    except AcceptanceError as error:
        if str(error) == "tampered commit revision was accepted":
            raise
    tampered_hash = copy.deepcopy(evidence)
    tampered_hash["result"]["undo"]["content_hash_restored"] = False
    try:
        validate_evidence(tampered_hash)
        raise AcceptanceError("tampered undo result was accepted")
    except AcceptanceError as error:
        if str(error) == "tampered undo result was accepted":
            raise
    tampered_dock = copy.deepcopy(evidence)
    tampered_dock["result"]["dock"]["in_tree"] = False
    try:
        validate_evidence(tampered_dock)
        raise AcceptanceError("tampered dock state was accepted")
    except AcceptanceError as error:
        if str(error) == "tampered dock state was accepted":
            raise
    tampered_snapshot = copy.deepcopy(evidence)
    tampered_snapshot["result"]["snapshot"]["object_count"] = 0
    try:
        validate_evidence(tampered_snapshot)
        raise AcceptanceError("tampered snapshot was accepted")
    except AcceptanceError as error:
        if str(error) == "tampered snapshot was accepted":
            raise

    if write_evidence:
        evidence_path = Path(evidence_path)
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        evidence_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replay(evidence_path)
    return evidence


def replay(evidence_path):
    evidence_path = Path(evidence_path)
    require(evidence_path.is_file(), f"evidence missing: {evidence_path}")
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    validate_evidence(evidence)
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", default=DEFAULT_GODOT)
    parser.add_argument("--sdk", default=DEFAULT_SDK)
    parser.add_argument("--mcp-dll", required=True)
    parser.add_argument("--backend", default=str(REPO / "tools" / "godot-map" / "backend.py"))
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--evidence", default=str(DEFAULT_EVIDENCE))
    parser.add_argument("--work-dir", default=str(REPO / ".temp" / "godot-map"))
    parser.add_argument("--replay", metavar="EVIDENCE", help="Replay an existing evidence file without launching Godot")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args()
    try:
        if args.replay:
            replay(str(Path(args.replay).resolve()))
            print(f"PLUGIN ACCEPT REPLAY PASS: {args.replay}")
        else:
            evidence = verify(
                str(Path(args.godot).resolve()), str(Path(args.sdk).resolve()),
                str(Path(args.mcp_dll).resolve()), str(Path(args.backend).resolve()),
                str(Path(args.source).resolve()), str(Path(args.evidence).resolve()),
                Path(args.work_dir).resolve(), not args.no_write)
            result = evidence["result"]
            print(f"PLUGIN ACCEPT PASS: objects={result['snapshot']['object_count']} "
                  f"commit_rev={result['commit']['revision']} undo_rev={result['undo']['revision']} "
                  f"export_validated={result['export']['validated']}; negative plugin_missing rejected; "
                  f"tamper cases rejected")
            if not args.no_write:
                print(f"evidence: {args.evidence}")
        return 0
    except AcceptanceError as error:
        print(f"PLUGIN ACCEPT FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())