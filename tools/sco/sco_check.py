"""Replay and validate the pure C# SCO parse/serialize round-trip evidence."""

import argparse
import hashlib
import json
import sys
from pathlib import Path


def require(condition, label):
    if not condition:
        raise ValueError(label)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(directory: Path, expected_sha256: str | None):
    evidence = json.loads((directory / "sco-evidence.json").read_text())
    require(evidence["schemaVersion"] == 1, "schema version")
    require(evidence["format"] == "warband-sco", "format")
    require(evidence["generator"] == "tools/sco/sco_probe.cs", "generator")

    source = evidence["source"]
    round_trip = evidence["roundTrip"]
    require(len(source["sha256"]) == 64 and source["sha256"].islower(), "source sha256 shape")
    require(len(round_trip["outputSha256"]) == 64 and round_trip["outputSha256"].islower(), "output sha256 shape")
    require(round_trip["byteIdentical"] is True, "byte-identical flag")
    require(round_trip["outputSizeBytes"] == source["sizeBytes"], "output size equals source size")
    require(round_trip["outputSha256"] == source["sha256"], "output hash equals source hash")
    if expected_sha256 is not None:
        require(source["sha256"] == expected_sha256, "expected golden sha256")

    output_path = directory / "roundtrip.sco"
    require(output_path.is_file(), "roundtrip.sco exists")
    require(output_path.stat().st_size == round_trip["outputSizeBytes"], "roundtrip.sco size")
    require(sha256_file(output_path) == round_trip["outputSha256"], "roundtrip.sco sha256")

    header = evidence["header"]
    require(header["magicHex"] == "0xfffffd33", "header magic")
    require(header["version"] in (2, 3, 4), "header version")
    mission_objects = evidence["missionObjects"]
    require(mission_objects["total"] == header["missionObjectCount"], "mission object count")
    require(sum(mission_objects["countsByType"].values()) == mission_objects["total"], "mission object type counts")

    layout = evidence["layout"]
    require(layout["headerOffset"] == 0 and layout["headerSize"] == 12, "header layout")
    require(layout["missionObjectsOffset"] == 12, "mission object offset")
    cursor = layout["missionObjectsOffset"] + layout["missionObjectsSize"]
    if evidence.get("aiMesh") is not None:
        require(layout["aiMeshOffset"] == cursor, "AI mesh offset")
        require(evidence["aiMesh"]["declaredSectionSize"] == layout["aiMeshDeclaredSize"], "AI mesh declared size")
        require(evidence["aiMesh"]["computedSectionSize"] == layout["aiMeshDeclaredSize"], "AI mesh computed size")
        require(layout["aiMeshSize"] == layout["aiMeshDeclaredSize"] + 4, "AI mesh total size")
        cursor += layout["aiMeshSize"]
    if evidence.get("terrain") is not None:
        require(layout["terrainOffset"] == cursor, "terrain offset")
        terrain = evidence["terrain"]
        require(terrain["declaredSectionSize"] == layout["terrainDeclaredSize"], "terrain declared size")
        require(terrain["computedSectionSize"] == layout["terrainDeclaredSize"], "terrain computed size")
        require(layout["terrainSize"] == layout["terrainDeclaredSize"] + 8, "terrain total size")
        require(terrain["layerCount"] == terrain["declaredLayerCount"] == len(terrain["layers"]), "terrain layer count")
        block_count = terrain["width"] * terrain["height"]
        require(block_count > 0, "terrain dimensions")
        for layer in terrain["layers"]:
            require(layer["elementKind"] in ("byte", "float32", "uint32"), f"layer {layer['index']} element kind")
            if layer["enabled"]:
                require(layer["cellsCovered"] == block_count, f"layer {layer['index']} covers all cells")
            else:
                require(layer["blockCount"] == 0, f"layer {layer['index']} disabled has no blocks")
        cursor += layout["terrainSize"]
    require(cursor == source["sizeBytes"], "sections cover file")

    if evidence.get("aiMesh") is not None:
        mesh = evidence["aiMesh"]
        require(mesh["vertices"] >= 0 and mesh["edges"] >= 0 and mesh["faces"] >= 0, "AI mesh counts")
        require(sum(mesh["faceVertexCounts"].values()) == mesh["faces"], "AI face corner counts")

    return {
        "source": source["fileName"],
        "sha256": source["sha256"],
        "sizeBytes": source["sizeBytes"],
        "byteIdentical": round_trip["byteIdentical"],
        "header": header,
        "missionObjects": mission_objects["total"],
        "aiMesh": None if evidence.get("aiMesh") is None else {
            "vertices": evidence["aiMesh"]["vertices"],
            "edges": evidence["aiMesh"]["edges"],
            "faces": evidence["aiMesh"]["faces"],
        },
        "terrain": None if evidence.get("terrain") is None else {
            "width": evidence["terrain"]["width"],
            "height": evidence["terrain"]["height"],
            "layers": evidence["terrain"]["layerCount"],
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("expected_sha256", nargs="?")
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.directory, args.expected_sha256), indent=2))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        sys.exit(f"sco check failed: {exc}")
