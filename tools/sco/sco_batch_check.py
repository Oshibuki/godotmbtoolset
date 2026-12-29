"""Replay and validate the Native multiplayer SCO batch round-trip evidence."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

EXPECTED_SCENES = [f"scn_multi_scene_{index}.sco" for index in range(1, 21)]
SCENE_PATTERN = re.compile(r"^scn_multi_scene_\d+\.sco$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
SECTION_SETS = (
    ["header", "missionObjects"],
    ["header", "missionObjects", "aiMesh"],
    ["header", "missionObjects", "terrain"],
    ["header", "missionObjects", "aiMesh", "terrain"],
)
READ_TOOLS = ["read", "inspect", "catalog", "decode_terrain", "probe", "risk_report"]
FINDING_CODES = [
    "underwater", "on_nav", "steep", "outside", "missing_bounds",
    "overlap", "possible_overlap", "spawn_overlap", "blocked_entry",
]
SURFACES = ["ground", "water", "nav", "model"]
NATIVE_SOURCE_SHA256 = "75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f"
TAMPER_OUTCOMES = {
    "corruptImport": {"unavailable"},
    "corruptJournal": {"invalid_data"},
    "staleExpectedRevision": {"stale_revision"},
    "staleAfterCommit": {"stale_revision"},
    "malformedArguments": {"-32602"},
    "invalidTerrainCode": {"invalid_terrain_code"},
    "unsupportedTerrainCode": {"unsupported_terrain_code"},
}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_read_replay(replay, baseline, expected, baseline_path: Path):
    require(replay == expected, "read replay evidence matches expected record")
    require(replay.get("schemaVersion") == 1 and replay.get("issue") == 28, "read replay schema")
    require(replay.get("command") == "bash tools/sco/sco_batch_roundtrip.sh", "read replay command")
    require(replay.get("selection") == {"pattern": "scn_multi_scene_*.sco", "sceneCount": 20},
            "read replay selection")
    require(replay.get("baseline") == {
        "file": "docs/evidence/sco-native-multiplayer-batch.json",
        "sha256": sha256_file(baseline_path),
    }, "read replay baseline identity")
    require(replay.get("readTools") == READ_TOOLS, "read replay tool set")
    summary = replay.get("summary")
    require(isinstance(summary, dict), "read replay summary")
    require(summary.get("sceneCount") == 20 and summary.get("byteIdentical") == 20
            and summary.get("stagedByteIdentical") == 20, "read replay totals")
    require(summary.get("gatesUnchanged") is True and summary.get("tamperNegativeChecked") is True,
            "read replay gate and tamper flags")

    scenes = replay.get("scenes")
    require(isinstance(scenes, list) and len(scenes) == len(EXPECTED_SCENES), "read replay scene list")
    baseline_by_name = {scene["fileName"]: scene for scene in baseline["scenes"]}
    for scene in scenes:
        name = scene.get("fileName")
        source = baseline_by_name.get(name)
        require(source is not None, f"{name}: known baseline scene")
        require(scene.get("revision") == 0, f"{name}: revision")
        require(SHA256_PATTERN.match(str(scene.get("contentHash"))) is not None, f"{name}: content hash")
        require(scene.get("baselineSha256") == source["sha256"] == source["outputSha256"],
                f"{name}: baseline sha256")
        require(scene.get("stagedSha256") == source["sha256"], f"{name}: staged bytes equal baseline")
        require(scene.get("byteIdentical") is True, f"{name}: byte identical")
        expected_gates = {
            "G1": "PASS" if source["sha256"] == NATIVE_SOURCE_SHA256 else "NOT VERIFIED",
            "G2": "NOT VERIFIED", "G3": "NOT VERIFIED", "G4": "NOT VERIFIED", "G5": "NOT VERIFIED",
        }
        require(scene.get("gates") == expected_gates, f"{name}: gate states unchanged")

        surfaces = scene.get("surfaceAvailability")
        require(isinstance(surfaces, dict) and set(surfaces) == set(SURFACES), f"{name}: surface availability")
        for kind, surface in surfaces.items():
            require(set(surface) == {"available", "status", "preview_only", "estimated", "missing_source"},
                    f"{name}: {kind} surface fields")
            require(isinstance(surface["available"], bool) and isinstance(surface["status"], str),
                    f"{name}: {kind} surface flags")
            require("height" not in surface and "bounds" not in surface, f"{name}: {kind} no fabricated values")
            if surface["available"] is False:
                require(surface["status"] in ("preview_only", "missing_source", "missing_bounds",
                                              "out_of_range", "no_face", "multiple_faces"),
                        f"{name}: {kind} explicit unavailable status")

        preview = scene.get("previewOnly")
        require(isinstance(preview, dict) and preview.get("grids_agree") is False
                and preview.get("preview_only") is True and preview.get("status") == "preview_only",
                f"{name}: preview-only grid disagreement")
        missing = scene.get("missingSource")
        require(isinstance(missing, dict) and missing.get("model") == "missing_bounds"
                and missing.get("catalog") == "missing_source"
                and missing.get("truncatedTerrain") == "missing_source"
                and missing.get("truncatedAllBounds") == "missing_source",
                f"{name}: missing-source outcomes")
        require(scene.get("findingCodes") == FINDING_CODES, f"{name}: finding codes")
        counts = scene.get("findingSummary")
        require(isinstance(counts, dict) and set(counts) == set(FINDING_CODES) | {
            "total", "confirmed_intersections", "suspected_intersections"},
                f"{name}: finding summary")
        require(sum(counts[code] for code in FINDING_CODES) == counts["total"], f"{name}: finding total")
        tamper = scene.get("tamperNegative")
        require(isinstance(tamper, dict) and set(tamper) == set(TAMPER_OUTCOMES), f"{name}: tamper keys")
        for key, allowed in TAMPER_OUTCOMES.items():
            require(tamper[key] in allowed, f"{name}: tamper {key}")

    return {"sceneCount": len(scenes), "byteIdentical": summary["byteIdentical"],
            "stagedByteIdentical": summary["stagedByteIdentical"]}


def check(directory: Path, expected_summary: Path | None,
          read_replay_path: Path | None = None, expected_read_replay_path: Path | None = None):
    evidence = json.loads((directory / "batch-evidence.json").read_text())
    require(evidence.get("schemaVersion") == 1, "schema version")
    require(evidence.get("format") == "warband-sco-batch", "format")
    require(evidence.get("generator") == "tools/sco/sco_batch_probe.cs", "generator")

    selection = evidence.get("selection")
    require(isinstance(selection, dict), "selection")
    require(selection.get("pattern") == "scn_multi_scene_*.sco", "selection pattern")
    scenes = evidence.get("scenes")
    require(isinstance(scenes, list), "scenes list")
    require(len(scenes) == len(EXPECTED_SCENES), "scene count")
    require(selection.get("sceneCount") == len(scenes), "selection scene count")
    names = [scene.get("fileName") for scene in scenes]
    require(names == EXPECTED_SCENES, "scene names and order")

    totals = evidence.get("summary")
    require(isinstance(totals, dict), "summary totals")
    passed = sum(1 for scene in scenes if scene.get("passed") is True)
    failed = len(scenes) - passed
    byte_identical = sum(1 for scene in scenes if scene.get("byteIdentical") is True)
    require(totals.get("total") == len(scenes), "summary total")
    require(totals.get("passed") == passed, "summary passed")
    require(totals.get("failed") == failed, "summary failed")
    require(totals.get("byteIdentical") == byte_identical, "summary byte-identical")
    require(failed == 0, "failed scene count")

    for scene in scenes:
        name = scene.get("fileName")
        require(isinstance(name, str) and SCENE_PATTERN.match(name) is not None, f"{name}: file name")
        size = scene.get("sizeBytes")
        require(isinstance(size, int) and not isinstance(size, bool) and size > 0, f"{name}: size")
        require(SHA256_PATTERN.match(str(scene.get("sha256"))) is not None, f"{name}: sha256 shape")
        require(scene.get("version") in (2, 3, 4), f"{name}: version")
        require(isinstance(scene.get("missionObjectCount"), int), f"{name}: mission object count shape")
        require(scene.get("error") is None, f"{name}: error")
        require(scene.get("byteIdentical") is True, f"{name}: byte-identical flag")
        require(scene.get("passed") is True, f"{name}: passed flag")
        require(scene.get("outputSizeBytes") == size, f"{name}: output size equals source size")
        require(scene.get("outputSha256") == scene.get("sha256"), f"{name}: output hash equals source hash")

        sections = scene.get("sections")
        require(sections in SECTION_SETS, f"{name}: sections present")
        has_ai_mesh = "aiMesh" in sections
        has_terrain = "terrain" in sections
        require((scene.get("aiMesh") is not None) == has_ai_mesh, f"{name}: AI mesh section presence")
        require((scene.get("terrain") is not None) == has_terrain, f"{name}: terrain section presence")

        layout = scene.get("layout")
        require(isinstance(layout, dict), f"{name}: layout")
        require(layout.get("headerOffset") == 0 and layout.get("headerSize") == 12, f"{name}: header layout")
        require(layout.get("missionObjectsOffset") == 12, f"{name}: mission object offset")
        require((layout.get("aiMeshOffset") is not None) == has_ai_mesh, f"{name}: AI mesh layout presence")
        require((layout.get("terrainOffset") is not None) == has_terrain, f"{name}: terrain layout presence")
        cursor = layout["missionObjectsOffset"] + layout["missionObjectsSize"]
        if has_ai_mesh:
            require(layout.get("aiMeshOffset") == cursor, f"{name}: AI mesh offset")
            mesh = scene["aiMesh"]
            require(mesh.get("declaredSectionSize") == layout.get("aiMeshDeclaredSize"), f"{name}: AI mesh declared size")
            require(layout.get("aiMeshSize") == layout.get("aiMeshDeclaredSize", 0) + 4, f"{name}: AI mesh total size")
            require(sum(mesh["faceVertexCounts"].values()) == mesh.get("faces"), f"{name}: AI face corner counts")
            cursor += layout["aiMeshSize"]
        if has_terrain:
            require(layout.get("terrainOffset") == cursor, f"{name}: terrain offset")
            terrain = scene["terrain"]
            require(terrain.get("declaredSectionSize") == layout.get("terrainDeclaredSize"), f"{name}: terrain declared size")
            require(layout.get("terrainSize") == layout.get("terrainDeclaredSize", 0) + 8, f"{name}: terrain total size")
            require(
                terrain.get("layerCount") == terrain.get("declaredLayerCount") == len(terrain.get("layers", [])),
                f"{name}: terrain layer count",
            )
            block_count = terrain["width"] * terrain["height"]
            require(block_count > 0, f"{name}: terrain dimensions")
            for layer in terrain["layers"]:
                require(layer.get("elementKind") in ("byte", "float32", "uint32"), f"{name}: layer {layer.get('index')} element kind")
                if layer.get("enabled"):
                    require(layer.get("cellsCovered") == block_count, f"{name}: layer {layer.get('index')} covers all cells")
                else:
                    require(layer.get("blockCount") == 0, f"{name}: layer {layer.get('index')} disabled has no blocks")
            cursor += layout["terrainSize"]
        require(cursor == size, f"{name}: sections cover file")

        mission_objects = scene.get("missionObjects")
        require(isinstance(mission_objects, dict), f"{name}: mission objects summary")
        require(mission_objects.get("total") == scene.get("missionObjectCount"), f"{name}: mission object count")
        require(sum(mission_objects.get("countsByType", {}).values()) == mission_objects.get("total"), f"{name}: mission object type counts")

        output_path = directory / "roundtrip" / name
        require(output_path.is_file(), f"{name}: roundtrip file exists")
        require(output_path.stat().st_size == scene.get("outputSizeBytes"), f"{name}: roundtrip file size")
        require(sha256_file(output_path) == scene.get("outputSha256"), f"{name}: roundtrip file sha256")

    if expected_summary is not None:
        expected = json.loads(expected_summary.read_text())
        require(evidence == expected, "batch evidence matches expected summary")

    replay_summary = None
    if read_replay_path is not None or expected_read_replay_path is not None:
        require(read_replay_path is not None and expected_read_replay_path is not None,
                "read replay requires both generated and expected evidence")
        replay = json.loads(read_replay_path.read_text())
        expected_replay = json.loads(expected_read_replay_path.read_text())
        replay_summary = check_read_replay(replay, evidence, expected_replay, expected_summary)

    result = {
        "sceneCount": len(scenes),
        "passed": passed,
        "failed": failed,
        "versions": sorted({scene["version"] for scene in scenes}),
        "sectionSets": sorted({",".join(scene["sections"]) for scene in scenes}),
        "scenes": [
            {
                "fileName": scene["fileName"],
                "sizeBytes": scene["sizeBytes"],
                "sha256": scene["sha256"],
                "version": scene["version"],
                "sections": scene["sections"],
                "byteIdentical": scene["byteIdentical"],
            }
            for scene in scenes
        ],
    }
    if replay_summary is not None:
        result["readReplay"] = replay_summary
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("expected_summary", nargs="?", type=Path)
    parser.add_argument("--read-replay", type=Path)
    parser.add_argument("--expected-read-replay", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.directory, args.expected_summary,
                               args.read_replay, args.expected_read_replay), indent=2))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        sys.exit(f"sco batch check failed: {exc}")
