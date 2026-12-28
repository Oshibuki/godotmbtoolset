"""Replay and validate grouped visual evidence from the isolated Godot fixture."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

from PIL import Image

EXPECTED_IDS = {"spawn-a", "spawn-b", "wall-17", "route-03", "cover-22"}
EXPECTED_VIEWS = {
    "overview": {
        "visible": {"spawn-a", "spawn-b", "wall-17"},
        "occluded": {"route-03": "wall-17", "cover-22": "wall-17"},
    },
    "team-a": {
        "visible": {"spawn-a", "wall-17", "route-03", "cover-22"},
        "occluded": {"spawn-b": "wall-17"},
    },
    "route": {
        "visible": {"spawn-b", "wall-17", "cover-22"},
        "occluded": {"spawn-a": "wall-17", "route-03": "cover-22"},
    },
}
COLORS = {
    "spawn-a": (47, 128, 237),
    "spawn-b": (242, 153, 74),
    "wall-17": (235, 87, 87),
    "route-03": (39, 174, 96),
    "cover-22": (155, 81, 224),
}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def load_frame(directory, name):
    frame = json.loads((directory / f"{name}.json").read_text())
    image_path = directory / frame["image"]
    require(image_path.is_file(), f"{name} image missing")
    try:
        image = Image.open(image_path)
        image.verify()
        image = Image.open(image_path).convert("RGBA")
    except (OSError, ValueError) as exc:
        raise ValueError(f"{name} PNG invalid: {exc}") from exc
    require(image.size == (640, 360), f"{name} viewport size")
    return frame, image


def check_frame(directory, frame, image):
    name = frame["name"]
    expected = EXPECTED_VIEWS[name]
    require(frame["scene_revision"] == 7, f"{name} stale revision")
    visible = set(frame["visible_object_ids"])
    occluded = set(frame["occluded_object_ids"])
    require(visible.isdisjoint(occluded), f"{name} visible and occluded overlap")
    require(visible == expected["visible"], f"{name} visible IDs")
    require(occluded == set(expected["occluded"]), f"{name} occluded IDs")
    samples = {sample["object_id"]: sample for sample in frame["object_samples"]}
    require(set(samples) == EXPECTED_IDS, f"{name} sample IDs")
    for object_id, sample in samples.items():
        x, y = sample["pixel"]
        require(0 <= x < image.width and 0 <= y < image.height, f"{name} sample bounds {object_id}")
        actual = image.getpixel((x, y))[:3]
        expected_color = COLORS[object_id]
        if object_id in visible:
            require(all(abs(a - b) <= 12 for a, b in zip(actual, expected_color)), f"{name} visible pixel {object_id}")
            require(sample["visible"] is True and sample["hit_object_id"] == object_id, f"{name} visible witness {object_id}")
        elif object_id in occluded:
            require(sample["visible"] is False, f"{name} occluded visibility {object_id}")
            blocking_id = expected["occluded"][object_id]
            require(sample["hit_object_id"] == blocking_id, f"{name} occlusion witness {object_id}")
            blocking_color = image.getpixel((x, y))[:3]
            require(
                all(abs(a - b) <= 12 for a, b in zip(blocking_color, COLORS[blocking_id])),
                f"{name} blocking pixel {object_id}",
            )
    witnesses = {
        (item["object_id"], item["blocking_object_id"])
        for item in frame["occlusion_witnesses"]
    }
    require(
        witnesses == set(expected["occluded"].items()),
        f"{name} occlusion witnesses",
    )
    require(isinstance(frame["logs"], list) and isinstance(frame["warnings"], list), f"{name} diagnostics")


def check(directory):
    evidence = json.loads((directory / "evidence.json").read_text())
    require(evidence["schema_version"] == 1, "schema version")
    require(evidence["fixture"] == "grouped-visual-evidence", "fixture name")
    require(evidence["group_id"] == "battle-layout-v1", "group ID")
    require(evidence["scene_revision"] == 7, "group stale revision")
    require(set(evidence["expected_object_ids"]) == EXPECTED_IDS, "expected object IDs")
    frames = evidence["frames"]
    require([frame["name"] for frame in frames] == list(EXPECTED_VIEWS), "frame order")
    digests = {}
    for frame in frames:
        require(frame["scene_revision"] == evidence["scene_revision"], f"{frame['name']} group revision")
        loaded, image = load_frame(directory, frame["name"])
        require(loaded == frame, f"{frame['name']} duplicated frame record")
        check_frame(directory, frame, image)
        digests[frame["name"]] = sha256((directory / frame["image"]).read_bytes()).hexdigest()
    require("cover-22" in set(next(frame for frame in frames if frame["name"] == "team-a")["visible_object_ids"]), "paired visible cover")
    return {
        "fixture": evidence["fixture"],
        "group_id": evidence["group_id"],
        "scene_revision": evidence["scene_revision"],
        "frames": len(frames),
        "occlusion": {
            "overview": ["route-03 blocked by wall-17", "cover-22 blocked by wall-17"],
            "team-a": ["spawn-b blocked by wall-17"],
            "route": ["spawn-a blocked by wall-17", "route-03 blocked by cover-22"],
        },
        "paired_visibility": "cover-22 visible from team-a",
        "png_sha256": digests,
    }


def tamper(directory, kind):
    evidence_path = directory / "evidence.json"
    evidence = json.loads(evidence_path.read_text())
    if kind == "stale-revision":
        evidence["frames"][0]["scene_revision"] = 6
        (directory / "overview.json").write_text(json.dumps(evidence["frames"][0]))
    elif kind == "missing-id":
        evidence["frames"][0]["visible_object_ids"].remove("spawn-a")
        (directory / "overview.json").write_text(json.dumps(evidence["frames"][0]))
    elif kind == "occlusion":
        frame = evidence["frames"][0]
        frame["occlusion_witnesses"] = []
        (directory / "overview.json").write_text(json.dumps(frame))
    elif kind == "bad-png":
        path = directory / "overview.png"
        data = bytearray(path.read_bytes())
        data[len(data) // 2] ^= 0xFF
        path.write_bytes(data)
    else:
        raise ValueError(f"unknown tamper kind {kind}")
    if kind != "bad-png":
        evidence_path.write_text(json.dumps(evidence))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--tamper", choices=("stale-revision", "missing-id", "occlusion", "bad-png"))
    args = parser.parse_args()
    try:
        if args.tamper:
            tamper(args.directory, args.tamper)
            print(f"VISUAL tampered {args.tamper}")
        else:
            print(json.dumps(check(args.directory), indent=2))
    except (OSError, ValueError, KeyError, IndexError, TypeError, SyntaxError, json.JSONDecodeError) as exc:
        sys.exit(f"visual evidence check failed: {exc}")


if __name__ == "__main__":
    main()
