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


def require(condition, label):
    if not condition:
        raise ValueError(label)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(directory: Path, expected_summary: Path | None):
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

    return {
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("expected_summary", nargs="?", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.directory, args.expected_summary), indent=2))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        sys.exit(f"sco batch check failed: {exc}")
