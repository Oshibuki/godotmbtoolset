"""Native end-to-end checks. Print only deterministic observations, never paths or scene records."""

import hashlib
import json
import math
import resource
import shutil
import signal
import struct
import uuid
from pathlib import Path

from client import Client, INITIALIZE, SOURCE, unavailable

PROJECT = Path("project")
JOURNAL = PROJECT / "journal.json"
SOURCE_HASH = "75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f"
MOVED_HASH = "9c7ace09a82a8dc5d3ee5d31424d40ccba84d614701288dd7586b3bd647e31d7"
GATES = {"G1": "PASS", **{f"G{i}": "NOT VERIFIED" for i in range(2, 6)}}
RESOURCE_EVIDENCE = {}
SEARCH_EVIDENCE = {}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot():
    return {p.name: (p.stat().st_mtime_ns, digest(p.read_bytes())) for p in PROJECT.iterdir() if p.is_file()}


def first(server, kind="Prop"):
    page = server.call("read_objects", kind=kind, limit=1)
    assert page["total"] >= 1 and len(page["objects"]) == 1
    return page["objects"][0]


def all_objects(server, revision, **filters):
    page = server.call("read_objects", expected_revision=revision, limit=200, **filters)
    objects = list(page["objects"])
    while page["next_offset"] is not None:
        assert page["has_more"]
        page = server.call("read_objects", expected_revision=revision, limit=200,
                           offset=page["next_offset"], **filters)
        objects.extend(page["objects"])
    assert not page["has_more"] and page["next_offset"] is None
    assert len(objects) == page["total"]
    assert len({obj["id"] for obj in objects}) == len(objects)
    return objects


def invalid_json(server, tool, arguments):
    server.number += 1
    request_id = f"raw-{server.number}"
    server.line('{"jsonrpc":"2.0","id":' + json.dumps(request_id) +
                ',"method":"tools/call","params":{"name":' + json.dumps(tool) +
                ',"arguments":' + arguments + '}}')
    assert server.receive(request_id)["error"]["code"] == -32602


def check_delta(server, since, state, expected):
    delta = server.call("read_delta", since_revision=since)
    assert set(delta) == {
        "since_revision", "revision", "content_hash", "validation", "total", "offset", "limit",
        "objects", "deleted_object_ids", "has_more", "next_offset"
    }
    assert delta["since_revision"] == since and delta["revision"] == state["revision"]
    assert delta["content_hash"] == state["content_hash"] and delta["validation"] == state["validation"]
    assert delta["total"] == len(expected) and delta["objects"] == expected
    assert delta["offset"] == 0 and delta["limit"] == 100
    assert delta["deleted_object_ids"] == [] and not delta["has_more"] and delta["next_offset"] is None
    return delta


TERRAIN_KEYS = {
    "revision", "content_hash", "available", "status", "diagnostic", "width", "height",
    "layers", "elevation", "total", "offset", "limit", "cells", "has_more", "next_offset"
}
TERRAIN_LAYERS = [
    {"index": 0, "name": "gray_stone", "enabled": True, "kind": "material"},
    {"index": 1, "name": "brown_stone", "enabled": False, "kind": "material"},
    {"index": 2, "name": "turf", "enabled": True, "kind": "material"},
    {"index": 3, "name": "steppe", "enabled": True, "kind": "material"},
    {"index": 4, "name": "snow", "enabled": False, "kind": "material"},
    {"index": 5, "name": "earth", "enabled": False, "kind": "material"},
    {"index": 6, "name": "desert", "enabled": False, "kind": "material"},
    {"index": 7, "name": "forest", "enabled": True, "kind": "material"},
    {"index": 8, "name": "pebbles", "enabled": False, "kind": "material"},
    {"index": 9, "name": "village", "enabled": True, "kind": "material"},
    {"index": 10, "name": "path", "enabled": True, "kind": "material"},
    {"index": -7793, "name": "ground_elevation", "enabled": True, "kind": "elevation"},
    {"index": -12565, "name": "ground_leveling", "enabled": True, "kind": "leveling"},
]
TERRAIN_ELEVATION = {"min": -1.0369327068328857, "max": 18.92206573486328, "non_zero_count": 5088}
TERRAIN_MATERIAL_WEIGHTS = {0: 56913, 2: 107281, 7: 33285, 9: 32299, 10: 2040}


def check_terrain(server, scene):
    default = server.call("terrain")
    assert set(default) == TERRAIN_KEYS
    assert default["revision"] == scene["revision"] == 0
    assert default["content_hash"] == scene["content_hash"]
    assert default["available"] is True and default["status"] == "available"
    assert default["diagnostic"] is None
    assert default["width"] == 101 and default["height"] == 101 and default["total"] == 10201
    assert default["offset"] == 0 and default["limit"] == 512
    assert len(default["cells"]) == 512 and default["has_more"] and default["next_offset"] == 512
    assert default["layers"] == TERRAIN_LAYERS, default["layers"]
    assert default["elevation"] == TERRAIN_ELEVATION, default["elevation"]
    assert all(set(cell) == {"elevation", "leveling", "materials"} for cell in default["cells"])

    cells = []
    pages = []
    offset = 0
    first = None
    while True:
        arguments = {"limit": 2048, "expected_revision": 0}
        if offset:
            arguments["offset"] = offset
        page = server.call("terrain", **arguments)
        assert set(page) == TERRAIN_KEYS
        assert page["revision"] == 0 and page["content_hash"] == scene["content_hash"]
        assert page["available"] is True and page["status"] == "available" and page["diagnostic"] is None
        assert page["width"] == 101 and page["height"] == 101 and page["total"] == 10201
        assert page["layers"] == TERRAIN_LAYERS and page["elevation"] == TERRAIN_ELEVATION
        assert page["offset"] == offset and page["limit"] == 2048
        assert len(page["cells"]) == min(2048, 10201 - offset)
        assert all(set(cell) == {"elevation", "leveling", "materials"} for cell in page["cells"])
        assert all(math.isfinite(cell["elevation"]) for cell in page["cells"])
        if first is None:
            first = page
        cells.extend(page["cells"])
        pages.append({
            "offset": page["offset"], "count": len(page["cells"]), "total": page["total"],
            "has_more": page["has_more"], "next_offset": page["next_offset"],
        })
        if not page["has_more"] or page["next_offset"] is None:
            break
        assert page["next_offset"] > offset
        offset = page["next_offset"]
    assert [page["count"] for page in pages] == [2048, 2048, 2048, 2048, 2009]
    assert [page["offset"] for page in pages] == [0, 2048, 4096, 6144, 8192]
    assert [page["has_more"] for page in pages] == [True, True, True, True, False]
    assert pages[-1]["next_offset"] is None and len(cells) == 10201
    assert cells[:512] == default["cells"]
    assert first["cells"] == cells[:2048]

    assert cells[0] == {"elevation": 0.0, "leveling": 0, "materials": []}
    assert math.isclose(cells[755]["elevation"], 18.92206573486328, rel_tol=0, abs_tol=1e-12)
    assert math.isclose(cells[5914]["elevation"], -1.0369327068328857, rel_tol=0, abs_tol=1e-12)
    assert cells[767]["materials"] == [{"index": 2, "weight": 86}]
    assert cells[1758] == {"elevation": cells[1758]["elevation"], "leveling": 15658734, "materials": []}
    assert cells[2081]["materials"] == [
        {"index": 2, "weight": 255}, {"index": 7, "weight": 255}, {"index": 9, "weight": 255}
    ]
    assert sum(1 for cell in cells if cell["materials"]) == 869
    assert sum(1 for cell in cells if cell["leveling"] != 0) == 11
    weights = {}
    for cell in cells:
        for material in cell["materials"]:
            assert material["weight"] in range(1, 256)
            weights[material["index"]] = weights.get(material["index"], 0) + material["weight"]
    assert weights == TERRAIN_MATERIAL_WEIGHTS

    for offset in (10201, 90000, 2**63 - 1):
        empty = server.call("terrain", expected_revision=0, limit=200, offset=offset)
        assert empty["total"] == 10201 and empty["offset"] == offset and empty["cells"] == []
        assert not empty["has_more"] and empty["next_offset"] is None
    server.call("terrain", offset=1, error=-32602)
    server.call("terrain", expected_revision=1, error="stale_revision")
    for limit in (0, 2049, -1, 1.5, "512", None):
        server.call("terrain", limit=limit, error=-32602)
    for offset in (-1, 0.5, "0", None):
        server.call("terrain", offset=offset, error=-32602)
    server.call("terrain", kind="Prop", error=-32602)
    server.call("terrain", unknown=True, error=-32602)
    invalid_json(server, "terrain", '{"limit":1,"limit":2}')
    invalid_json(server, "terrain", '{"expected_revision":0,"expected_revision":1}')
    return pages


def check_terrain_fixtures():
    missing_source = Path("missing-terrain.sco")
    missing_source.write_bytes(struct.pack("<III", 0xFFFFFD33, 2, 0))
    with Client(Path("missing-terrain"), missing_source) as server:
        scene = server.initialize()
        assert scene["terrain"] is None
        for offset in (0, 1):
            page = server.call("terrain", expected_revision=0, offset=offset)
            assert set(page) == TERRAIN_KEYS
            assert page["revision"] == 0 and page["content_hash"] == scene["content_hash"]
            assert page["available"] is False and page["status"] == "missing"
            assert isinstance(page["diagnostic"], str) and "terrain section" in page["diagnostic"].lower()
            assert page["width"] is None and page["height"] is None
            assert page["layers"] == [] and page["elevation"] is None
            assert page["total"] == 0 and page["offset"] == offset and page["limit"] == 512
            assert page["cells"] == [] and page["has_more"] is False and page["next_offset"] is None
        server.call("terrain", expected_revision=1, error="stale_revision")
        server.call("terrain", limit=0, error=-32602)

    name = b"turf"
    layer = struct.pack("<iI", 0, len(name)) + name + struct.pack("<II", 1, 4)
    payload = struct.pack("<III", 1, 2, 2) + layer
    section = struct.pack("<II", 0xFF4AD1A6, len(payload)) + payload
    incompatible_source = Path("incompatible-terrain.sco")
    incompatible_source.write_bytes(struct.pack("<III", 0xFFFFFD33, 2, 0) + section)
    with Client(Path("incompatible-terrain"), incompatible_source) as server:
        scene = server.initialize()
        assert scene["terrain"] == {"width": 2, "height": 2, "layers": 1}
        page = server.call("terrain")
        assert set(page) == TERRAIN_KEYS
        assert page["revision"] == 0 and page["content_hash"] == scene["content_hash"]
        assert page["available"] is False and page["status"] == "incompatible"
        assert isinstance(page["diagnostic"], str) and "ground_elevation" in page["diagnostic"]
        assert page["width"] == 2 and page["height"] == 2
        assert page["layers"] == [{"index": 0, "name": "turf", "enabled": True, "kind": "material"}]
        assert page["elevation"] is None and page["total"] == 0
        assert page["cells"] == [] and not page["has_more"] and page["next_offset"] is None
        server.call("terrain", expected_revision=1, error="stale_revision")


def checked_protocol(server):
    server.line("{")
    assert server.receive(None)["error"]["code"] == -32700
    server.line("[]")
    assert server.receive(None)["error"]["code"] == -32600
    server.rpc("tools/list", error=-32002)
    scene = server.initialize()
    server.line(r'{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"\ud800"}}')
    assert server.receive(None)["error"]["code"] == -32600
    server.rpc("initialize", INITIALIZE, error=-32600)
    server.rpc("editor/execute", error=-32601)
    server.call("godot_execute", error=-32602)
    prop = first(server)
    server.call("read", path="outside", error=-32602)
    server.call("preview", object_id=prop["id"], position=prop["position"], error=-32602)
    server.call("validate", expected_revision=0, run_id="../outside", error=-32602)
    server.write("export", 0, path="../outside", error=-32602)
    server.write("export", 0, destination="/game/Modules/Native/SceneObj/scn_multi_scene_1.sco", error=-32602)
    server.write("export", -1, error=-32602)
    server.write("export", 0.5, error=-32602)
    server.line('{"jsonrpc":"2.0","id":0,"method":"tools/call","params":{"name":"validate",'
                '"arguments":{"expected_revision":0,"expected_revision":1}}}')
    assert server.receive(0)["error"]["code"] == -32602
    return scene


def check_read_tools(server, scene):
    before = snapshot()
    assert server.call("read") == scene
    assert set(scene) == {
        "session_id", "revision", "content_hash", "sco_version", "terrain", "ai_mesh", "validation",
        "object_count", "kind_counts"
    }
    assert scene["revision"] == 0 and scene["object_count"] == 624
    assert scene["kind_counts"] == {"Prop": 212, "Entry": 89, "Plant": 323}

    default = server.call("read_objects")
    assert set(default) == {
        "revision", "content_hash", "total", "offset", "limit", "objects", "has_more", "next_offset"
    }
    assert default["revision"] == scene["revision"] and default["content_hash"] == scene["content_hash"]
    assert default["total"] == 624 and default["offset"] == 0 and default["limit"] == 100
    assert len(default["objects"]) == 100 and default["has_more"] and default["next_offset"] == 100
    assert all(set(obj) == {"id", "kind", "position"} for obj in default["objects"])

    objects = all_objects(server, 0)
    assert len(objects) == 624 and objects[:100] == default["objects"]
    maximum = server.call("read_objects", limit=200)
    assert len(maximum["objects"]) == 200 and maximum["next_offset"] == 200
    last = server.call("read_objects", limit=200, offset=600, expected_revision=0)
    assert len(last["objects"]) == 24 and not last["has_more"] and last["next_offset"] is None
    assert objects[600:] == last["objects"]
    for offset in (624, 900, 2**63 - 1):
        empty = server.call("read_objects", limit=200, offset=offset, expected_revision=0)
        assert empty["total"] == 624 and empty["objects"] == [] and empty["offset"] == offset
        assert not empty["has_more"] and empty["next_offset"] is None
    server.call("read_objects", offset=1, error=-32602)
    server.call("read_objects", expected_revision=1, error="stale_revision")
    for limit in (0, 201, -1, 1.5, "100", None):
        server.call("read_objects", limit=limit, error=-32602)
    for offset in (-1, 0.5, "0", None):
        server.call("read_objects", offset=offset, error=-32602)

    entries = all_objects(server, 0, kind="Entry")
    assert len(entries) == 89 and all(obj["kind"] == "Entry" for obj in entries)
    plants = server.call("read_objects", kind="Plant", limit=200)
    assert plants["total"] == 323 and len(plants["objects"]) == 200
    for kind in ("prop", "0", "", None, 0):
        server.call("read_objects", kind=kind, error=-32602)

    foreign = str(uuid.uuid4())
    selected = [objects[10], objects[2], objects[7]]
    by_id = server.call("read_objects", object_ids=[selected[0]["id"], foreign, selected[1]["id"],
                                                     selected[2]["id"]], limit=200)
    expected = [obj for obj in objects if obj["id"] in {item["id"] for item in selected}]
    assert by_id["objects"] == expected and by_id["total"] == 3
    two_hundred = server.call("read_objects", object_ids=[obj["id"] for obj in objects[:200]], limit=200)
    assert two_hundred["total"] == 200 and len(two_hundred["objects"]) == 200
    server.call("read_objects", object_ids=[obj["id"] for obj in objects[:201]], error=-32602)
    unknown = server.call("read_objects", object_ids=[foreign])
    assert unknown["total"] == 0 and unknown["objects"] == [] and unknown["next_offset"] is None
    for ids in ([], [""], ["not-a-guid"], [str(uuid.UUID(int=0))], [1], None, "not-an-array",
                [objects[0]["id"], objects[0]["id"]],
                [objects[0]["id"], objects[0]["id"].upper()]):
        server.call("read_objects", object_ids=ids, error=-32602)

    prop = next(obj for obj in objects if obj["kind"] == "Prop")
    entry = entries[0]
    point = prop["position"]
    region = {"min": point, "max": point}
    at_point = server.call("read_objects", region=region, limit=200)
    assert at_point["objects"] == [obj for obj in objects if obj["position"] == point]
    combined = server.call("read_objects", kind="Prop", region=region,
                           object_ids=[entry["id"], foreign, prop["id"]])
    assert combined["total"] == 1 and combined["objects"] == [prop]
    bad_regions = [
        None, {}, {"min": point}, {"min": point, "max": point, "extra": 0},
        {"min": {**point, "extra": 0}, "max": point},
        {"min": {"x": 0, "y": 0}, "max": point},
        {"min": {"x": "0", "y": 0, "z": 0}, "max": point},
        {"min": {"x": None, "y": 0, "z": 0}, "max": point},
        {"min": point, "max": {**point, "x": point["x"] - 1}},
    ]
    for bounds in bad_regions:
        server.call("read_objects", region=bounds, error=-32602)
    invalid_json(server, "read_objects", '{"limit":1,"limit":2}')
    invalid_json(server, "read_objects",
                 '{"region":{"min":{"x":0,"y":0,"z":0},"max":{"x":0,"y":0,"z":0},'
                 '"max":{"x":1,"y":1,"z":1}}}')
    invalid_json(server, "read_objects",
                 '{"region":{"min":{"x":1e400,"y":0,"z":0},'
                 '"max":{"x":1e400,"y":0,"z":0}}}')
    server.call("read_objects", unknown=True, error=-32602)

    named = server.call("read_objects", name="destroy_castle_b", limit=200)
    assert named["total"] == 7 and len(named["objects"]) == 7
    first_named = named["objects"][0]
    upper = server.call("read_objects", name="DESTROY_CASTLE_B", limit=200)
    assert upper["total"] == 7 and upper["objects"] == named["objects"]
    tree_matches = server.call("read_objects", name="tree_14", limit=200)
    assert tree_matches["total"] == 5 and len(tree_matches["objects"]) == 5
    combined_name_kind = server.call("read_objects", name="destroy_castle_b", kind="Prop", limit=200)
    assert combined_name_kind["total"] == 7 and combined_name_kind["objects"] == named["objects"]
    empty_name = server.call("read_objects", name="no_such_asset_name")
    assert empty_name["total"] == 0 and empty_name["objects"] == [] and empty_name["next_offset"] is None
    named_plant = server.call("read_objects", name="destroy_castle_b", kind="Plant")
    assert named_plant["total"] == 0 and named_plant["objects"] == []
    prefix = objects[10]["id"][:8]
    by_prefix = server.call("read_objects", id_prefix=prefix, limit=200)
    assert any(obj["id"] == objects[10]["id"] for obj in by_prefix["objects"])
    assert all(obj["id"].lower().startswith(prefix.lower()) for obj in by_prefix["objects"])
    assert by_prefix["total"] >= 1
    combined_prefix_kind = server.call("read_objects", id_prefix=prefix, kind=objects[10]["kind"], limit=200)
    assert all(obj["id"].lower().startswith(prefix.lower()) and obj["kind"] == objects[10]["kind"]
               for obj in combined_prefix_kind["objects"])
    entry_one = server.call("read_objects", entry_no=1, limit=200)
    assert entry_one["total"] == 56 and len(entry_one["objects"]) == 56
    entry_zero = server.call("read_objects", entry_no=0, limit=200)
    assert entry_zero["total"] == 463 and len(entry_zero["objects"]) == 200
    kind_entry_one = server.call("read_objects", kind="Entry", entry_no=1)
    assert kind_entry_one["total"] == 1 and len(kind_entry_one["objects"]) == 1
    kind_entry_zero = server.call("read_objects", kind="Entry", entry_no=0)
    assert kind_entry_zero["total"] == 2 and len(kind_entry_zero["objects"]) == 2
    menu_zero = server.call("read_objects", menu_entry_no=0, limit=200)
    assert menu_zero["total"] == 624 and len(menu_zero["objects"]) == 200
    menu_one = server.call("read_objects", menu_entry_no=1)
    assert menu_one["total"] == 0 and menu_one["objects"] == []
    named_point = first_named["position"]
    named_region = {"min": named_point, "max": named_point}
    named_region_result = server.call("read_objects", name="destroy_castle_b", kind="Prop", region=named_region)
    assert first_named in named_region_result["objects"]
    assert all(obj["id"] in {item["id"] for item in named["objects"]}
               for obj in named_region_result["objects"])
    paged = server.call("read_objects", name="big_bush", limit=2)
    assert paged["total"] == 103 and len(paged["objects"]) == 2
    assert paged["has_more"] and paged["next_offset"] == 2
    last_page = server.call("read_objects", name="big_bush", limit=2, offset=102, expected_revision=0)
    assert last_page["total"] == 103 and len(last_page["objects"]) == 1
    assert not last_page["has_more"] and last_page["next_offset"] is None
    past_end = server.call("read_objects", name="big_bush", limit=2, offset=104, expected_revision=0)
    assert past_end["total"] == 103 and past_end["objects"] == []
    server.call("read_objects", name="big_bush", limit=2, offset=2, error=-32602)
    for bad_name in ("", "   ", "a" * 129, 1, None, ["x"]):
        server.call("read_objects", name=bad_name, error=-32602)
    for bad_prefix in ("", "xyz", "z" * 10, "a" * 37, 1, None, ["a"]):
        server.call("read_objects", id_prefix=bad_prefix, error=-32602)
    for field in ("entry_no", "menu_entry_no"):
        for bad_value in (-1, 1.5, "1", None, 4294967296, True):
            server.call("read_objects", **{field: bad_value}, error=-32602)
    invalid_json(server, "read_objects", '{"name":"a","name":"b"}')
    SEARCH_EVIDENCE.update({
        "nameMatchTotal": named["total"],
        "nameCaseInsensitive": upper["objects"] == named["objects"],
        "tree14Total": tree_matches["total"],
        "emptyNameTotal": empty_name["total"],
        "idPrefixMatched": by_prefix["total"],
        "entryNoOneTotal": entry_one["total"],
        "entryNoZeroTotal": entry_zero["total"],
        "kindEntryEntryNoOneTotal": kind_entry_one["total"],
        "menuEntryNoZeroTotal": menu_zero["total"],
        "bigBushTotal": paged["total"],
        "lastPageCount": len(last_page["objects"]),
        "pastEndEmpty": past_end["objects"] == [],
    })

    check_delta(server, 0, scene, [])
    server.call("read_delta", error=-32602)
    for since in (-1, 0.5, "0", None):
        server.call("read_delta", since_revision=since, error=-32602)
    for limit in (0, 201, -1):
        server.call("read_delta", since_revision=0, limit=limit, error=-32602)
    server.call("read_delta", since_revision=0, offset=-1, error=-32602)
    server.call("read_delta", since_revision=0, expected_revision=1, error="stale_revision")
    server.call("read_delta", since_revision=1, error="stale_revision")
    server.call("read_delta", since_revision=0, kind="Prop", error=-32602)
    server.call("read_delta", since_revision=0, region=region, error=-32602)
    invalid_json(server, "read_delta", '{"since_revision":0,"since_revision":1}')
    empty_page = server.call("read_delta", since_revision=0, offset=1, expected_revision=0)
    assert empty_page["total"] == 0 and empty_page["objects"] == [] and empty_page["next_offset"] is None

    check_terrain(server, scene)
    check_resources(server, scene, objects)

    assert snapshot() == before
    return objects


def check_resources(server, scene, objects):
    prop = next(obj for obj in objects if obj["kind"] == "Prop")
    entry = next(obj for obj in objects if obj["kind"] == "Entry")
    page = server.call("resources", object_ids=[prop["id"], entry["id"]], expected_revision=0)
    assert set(page) == {
        "revision", "content_hash", "module_status", "module_diagnostic_code", "module_diagnostic",
        "module_files_scanned", "module_files_skipped", "mesh_group_count", "material_count", "objects"
    }
    assert page["revision"] == 0 and page["content_hash"] == scene["content_hash"]
    assert page["module_status"] == "available"
    assert page["module_diagnostic_code"] is None and page["module_diagnostic"] is None
    assert page["module_files_scanned"] == 220 and page["module_files_skipped"] == 1
    assert page["mesh_group_count"] == 2939 and page["material_count"] == 633
    assert [item["id"] for item in page["objects"]] == [
        obj["id"] for obj in objects if obj["id"] in {prop["id"], entry["id"]}
    ]
    by_id = {item["id"]: item for item in page["objects"]}
    prop_item = by_id[prop["id"]]
    entry_item = by_id[entry["id"]]
    for item in page["objects"]:
        assert set(item) == {
            "id", "kind", "name", "entry_no", "menu_entry_no", "rotation", "scale", "status",
            "mesh_group", "submesh_count", "diagnostic_code", "diagnostic"
        }
        assert isinstance(item["name"], str) and len(item["rotation"]) == 9 and len(item["scale"]) == 3
    assert prop_item["status"] == "resolved"
    assert isinstance(prop_item["mesh_group"], str) and prop_item["mesh_group"]
    assert prop_item["submesh_count"] > 0
    assert prop_item["diagnostic_code"] is None and prop_item["diagnostic"] is None
    assert entry_item["status"] == "unresolved" and entry_item["mesh_group"] is None
    assert entry_item["submesh_count"] == 0
    assert entry_item["diagnostic_code"] == "entry_point_no_mesh" and entry_item["diagnostic"].strip()
    many = server.call("resources", object_ids=[obj["id"] for obj in objects[:200]])
    assert len(many["objects"]) == 200
    assert any(item["status"] == "resolved" for item in many["objects"])

    group = prop_item["mesh_group"]
    mesh = server.call("mesh", group=group, expected_revision=0)
    assert set(mesh) == {"revision", "content_hash", "group", "status", "mesh_count", "meshes"}
    assert mesh["revision"] == 0 and mesh["content_hash"] == scene["content_hash"]
    assert mesh["group"] == group and mesh["status"] == "available"
    assert mesh["mesh_count"] == prop_item["submesh_count"] == len(mesh["meshes"])
    vertices = triangles = textures = 0
    for submesh in mesh["meshes"]:
        assert set(submesh) == {
            "name", "material", "brf_file", "brf_sha256", "texture", "vertex_count", "triangle_count",
            "position_count", "positions", "vertex_position_indices", "normals", "uvs", "colors",
            "triangles", "diagnostic"
        }
        assert submesh["vertex_count"] > 0 and submesh["triangle_count"] > 0 and submesh["position_count"] > 0
        assert len(submesh["positions"]) == submesh["position_count"] * 3
        assert len(submesh["vertex_position_indices"]) == submesh["vertex_count"]
        assert len(submesh["normals"]) == submesh["vertex_count"] * 3
        assert len(submesh["uvs"]) == submesh["vertex_count"] * 2
        assert len(submesh["colors"]) == submesh["vertex_count"]
        assert len(submesh["triangles"]) == submesh["triangle_count"] * 3
        assert all(0 <= index < submesh["position_count"] for index in submesh["vertex_position_indices"])
        assert all(0 <= index < submesh["vertex_count"] for index in submesh["triangles"])
        assert isinstance(submesh["brf_file"], str) and not submesh["brf_file"].startswith("/")
        assert ".." not in submesh["brf_file"] and len(submesh["brf_sha256"]) == 64
        assert submesh["diagnostic"] is None
        texture = submesh["texture"]
        assert isinstance(texture, dict) and texture["status"] == "resolved"
        assert texture["relative_path"].startswith("Textures/")
        assert Path(texture["path"]).is_file()
        vertices += submesh["vertex_count"]
        triangles += submesh["triangle_count"]
        textures += 1

    server.call("resources", error=-32602)
    server.call("resources", object_ids=[], error=-32602)
    server.call("resources", object_ids=[prop["id"]] * 2, error=-32602)
    server.call("resources", object_ids=[str(uuid.UUID(int=0))], error=-32602)
    server.call("resources", object_ids=[prop["id"]], expected_revision=1, error="stale_revision")
    server.call("resources", object_ids=[prop["id"]], unknown=True, error=-32602)
    invalid_json(server, "resources", '{"object_ids":["x"],"object_ids":["y"]}')
    for bad_group in ("", "../destroy", "a" * 129, 1, None):
        server.call("mesh", group=bad_group, error=-32602)
    server.call("mesh", error=-32602)
    server.call("mesh", group="no_such_group", expected_revision=0, error="unknown_mesh_group")
    server.call("mesh", group=group, expected_revision=1, error="stale_revision")
    server.call("mesh", group=group, extra=True, error=-32602)
    RESOURCE_EVIDENCE.update({
        "moduleStatus": "available", "moduleFilesScanned": 220, "moduleFilesSkipped": 1,
        "meshGroupCount": 2939, "materialCount": 633, "boundedObjectIds": 200,
        "propName": prop_item["name"], "propStatus": prop_item["status"],
        "propMeshGroup": group, "entryDiagnostic": entry_item["diagnostic_code"],
        "meshGroup": group, "meshCount": mesh["mesh_count"], "meshSubmeshes": len(mesh["meshes"]),
        "meshVertices": vertices, "meshTriangles": triangles, "meshTextures": textures,
        "unknownGroupError": "unknown_mesh_group",
    })


def interrupt_commit():
    with Client(PROJECT, SOURCE) as server:
        scene = checked_protocol(server)
        before = snapshot()
        original_objects = check_read_tools(server, scene)
        assert server.call("read") == scene
        prop = first(server)
        foreign = str(uuid.uuid4())
        server.preview(0, prop, 1, session_id=foreign, error="not_owner")
        server.call("preview", expected_revision=0, object_id=prop["id"], position=prop["position"], error=-32602)
        server.call("preview", session_id=server.owner, object_id=prop["id"], position=prop["position"], error=-32602)
        server.preview(1, prop, 1, error="stale_revision")
        server.preview(0, first(server, "Entry"), 1, error="invalid_operation")
        server.preview(0, {**prop, "id": foreign}, 1, error="unknown_object")
        server.preview(0, prop, 1e100, error="invalid_position")
        server.write("preview", 0, object_id=1, position=prop["position"], error=-32602)
        server.write("preview", 0, object_id=prop["id"], position={"x": 1}, error=-32602)
        old = server.preview(0, prop, 1)
        preview = server.preview(0, prop, 0.125)
        assert preview["revision"] == 0 and preview["content_hash"] != scene["content_hash"]
        server.commit(0, old, error="unknown_preview")
        server.commit(0, preview, session_id=foreign, error="not_owner")
        lease = PROJECT / ".mcp-owner"
        held = lease.rename(PROJECT / "displaced-lease")
        server.preview(0, prop, 1, error="not_owner")
        server.commit(0, preview, error="not_owner")
        with Client(PROJECT) as replacement:
            replacement.initialize()
            replacement.preview(0, prop, 1)
            server.preview(0, prop, 1, error="not_owner")
            server.commit(0, preview, error="not_owner")
        lease.unlink()
        held.rename(lease)
        server.commit(1, preview, error="stale_revision")
        server.call("commit", session_id=server.owner, preview_id=preview["preview_id"], error=-32602)
        server.call("commit", expected_revision=0, preview_id=preview["preview_id"], error=-32602)
        server.write("undo", 0, session_id=foreign, error="not_owner")
        server.write("export", 0, session_id=foreign, error="not_owner")
        params = {"name": "commit", "arguments": {
            "session_id": server.owner, "expected_revision": 0, "preview_id": preview["preview_id"]}}
        server.send("tools/call", params)  # A notification must never execute a mutation.
        server.send("tools/call", params, "\ud800")
        assert server.receive(None)["error"]["code"] == -32600
        assert server.call("validate", expected_revision=0)["validation"]["can_export"]
        assert server.call("read") == scene and snapshot() == before
        assert not list(PROJECT.glob("staging-*"))
        Path("alias").symlink_to(PROJECT, target_is_directory=True)
        unavailable("alias")
        unavailable(PROJECT, SOURCE)

        next_file = PROJECT / "journal.next"
        next_file.mkdir()
        server.commit(0, preview, error="io_error")
        next_file.rmdir()
        assert server.call("read") == scene and before["journal.json"] == snapshot()["journal.json"]

        # A real OS file size limit stops the writer after a partial journal.next, before rename.
        resource.prlimit(server.process.pid, resource.RLIMIT_FSIZE, (32, 32))
        server.send("tools/call", params, 999)
        assert server.process.wait(timeout=10) == -signal.SIGXFSZ
        assert 0 < next_file.stat().st_size <= 32 and before["journal.json"] == snapshot()["journal.json"]
        assert not server.process.stdout.read()
        return scene, original_objects, preview


def layout(source):
    # Read just enough of the golden version 4 layout to check the edit independently of C#.
    _, version, count = struct.unpack_from("<III", source)
    assert version == 4
    offset = 12
    first_prop = None
    for _ in range(count):
        kind = struct.unpack_from("<I", source, offset)[0]
        if kind == 0 and first_prop is None:
            first_prop = offset + 48
        name_length = struct.unpack_from("<I", source, offset + 60)[0]
        offset += 84 + name_length
    vertex_count = struct.unpack_from("<I", source, offset + 4)[0]
    first_edge = offset + 12 + 12 * vertex_count
    return first_prop, first_edge


def expected_move(source, delta):
    pos, _ = layout(source)
    target = bytearray(source)
    x = struct.unpack_from("<f", source, pos)[0]
    struct.pack_into("<f", target, pos, x + delta)
    return bytes(target)


def run_path(report):
    return PROJECT / ("staging-" + str(uuid.UUID(report["run_id"])))


def check_export(server, state, expected):
    before = snapshot()
    report = server.write("export", state["revision"])
    run = run_path(report)
    assert run.is_dir() and not run.is_symlink() and run.stat().st_mode & 0o077 == 0
    assert {p.name for p in run.iterdir()} == {"scn_multi_scene_1.sco", "validation.json"}
    assert report["artifact"] == "scn_multi_scene_1.sco" and report["gates"] == GATES
    assert report["source_sha256"] == SOURCE_HASH
    assert report["project_sha256"] == digest((PROJECT / "project.json").read_bytes())
    assert report["revision"] == state["revision"] and report["content_hash"] == state["content_hash"]
    assert report["validation"] == state["validation"] and report["object_count"] == 624
    assert report["sco_version"] == 4
    assert report["terrain"] == {"width": 101, "height": 101, "layers": 13}
    assert report["ai_mesh"] == {"vertices": 1110, "edges": 2126, "faces": 987}
    assert (run / report["artifact"]).read_bytes() == expected
    assert digest(expected) == report["staged_sha256"]
    assert json.loads((run / "validation.json").read_bytes()) == report
    assert server.verify(report) == report and snapshot() == before
    return report


def check_tampering(server, report, source):
    run = run_path(report)
    artifact = run / report["artifact"]
    manifest = run / "validation.json"
    original = artifact.read_bytes()
    evidence = manifest.read_bytes()
    artifact.write_bytes(b"bad!" + original[4:])
    server.verify(report, error="staged_parse_failed")
    for truncated in (original[:-1], original[:3], b""):
        artifact.write_bytes(truncated)
        server.verify(report, error="staged_parse_failed")
    artifact.write_bytes(original + b"extra")
    server.verify(report, error="invalid_data")
    artifact.write_bytes(source)  # A valid SCO for the wrong scene state.
    server.verify(report, error="invalid_data")
    changed = bytearray(original)
    changed[20] ^= 1  # Only an opaque object field changed. Structure and positions still match.
    artifact.write_bytes(changed)
    server.verify(report, error="invalid_data")
    artifact.unlink()
    server.verify(report, error="io_error")
    artifact.symlink_to(SOURCE)
    server.verify(report, error="invalid_data")
    artifact.unlink()
    artifact.write_bytes(original)
    for key, value in (("revision", 2), ("content_hash", "0" * 64), ("gates", {"G5": "PASS"})):
        manifest.write_text(json.dumps({**report, key: value}, separators=(",", ":")))
        server.verify(report, error="invalid_data")
    manifest.write_bytes(evidence)
    extra = run / "unverified.sco"
    extra.write_bytes(source)
    server.verify(report, error="invalid_data")
    extra.unlink()
    alias = str(uuid.uuid4())
    (PROJECT / ("staging-" + alias)).symlink_to(run.name, target_is_directory=True)
    server.verify({**report, "run_id": alias}, error="invalid_data")
    assert server.verify(report) == report


def check_unknown_data(source):
    _, edge = layout(source)
    variant = bytearray(source)
    assert struct.unpack_from("<i", variant, edge + 12)[0] == -1
    struct.pack_into("<i", variant, edge + 12, 42)
    path = Path("unusual.sco")
    path.write_bytes(variant)
    guarded = Path("guarded")
    with Client(guarded, path) as server:
        scene = server.initialize()
        preview = server.preview(0, first(server), 1)
        assert not preview["validation"]["can_export"]
        server.commit(0, preview)
        validation = server.call("validate", expected_revision=1)
        assert validation["validation"] == {
            "ai_mesh_stale": True, "unknown_bytes_at_risk": True, "can_export": False
        }
        server.write("export", 1, error="export_blocked")
        assert not list(guarded.glob("staging-*")) and not list(guarded.glob(".pending-*"))
        assert server.write("undo", 1)["content_hash"] == scene["content_hash"]
        report = server.write("export", 2)
        assert report["gates"] == {key: "NOT VERIFIED" for key in GATES}
        assert report["artifact"] == "scene.sco"
        assert (guarded / run_path(report).name / report["artifact"]).read_bytes() == variant
        assert server.verify(report) == report


def check_other_project(report, prop):
    other = Path("independent")
    with Client(other, SOURCE) as server:
        scene = server.initialize()
        server.preview(0, prop, 0.125, error="unknown_object")
        same = server.commit(0, server.preview(0, first(server), 0.125))
        assert same["content_hash"] == report["content_hash"] and same["revision"] == report["revision"]
        run = run_path(report)
        shutil.copytree(run, other / run.name)
        server.verify(report, error="invalid_data")


def main():
    source = Path(SOURCE).read_bytes()
    assert digest(source) == SOURCE_HASH
    original, original_objects, abandoned = interrupt_commit()
    with Client(PROJECT, restore_signals=False) as server:
        scene = server.initialize()
        assert scene["session_id"] != original["session_id"]
        assert {**scene, "session_id": original["session_id"]} == original
        prop = first(server)
        server.preview(0, prop, 1, session_id=original["session_id"], error="not_owner")
        server.commit(0, abandoned, session_id=original["session_id"], error="not_owner")
        server.commit(0, abandoned, error="unknown_preview")
        one = server.commit(0, server.preview(0, prop, 0.125))
        assert one["revision"] == 1 and one["content_hash"] == abandoned["content_hash"]
        assert first(server)["position"] == abandoned["position"]
        assert one["validation"] == {"ai_mesh_stale": True, "unknown_bytes_at_risk": False, "can_export": True}
        assert server.call("validate", expected_revision=1) == one
        moved_prop = {**prop, "position": abandoned["position"]}
        terrain_one = server.call("terrain", expected_revision=1, limit=1)
        assert terrain_one["revision"] == 1 and terrain_one["content_hash"] == one["content_hash"]
        assert terrain_one["available"] and terrain_one["total"] == 10201
        server.call("terrain", expected_revision=0, error="stale_revision")
        read_before = snapshot()
        check_delta(server, 0, one, [moved_prop])
        check_delta(server, 1, one, [])
        server.call("read_objects", offset=1, expected_revision=0, error="stale_revision")
        server.call("read_delta", since_revision=0, expected_revision=0, error="stale_revision")
        server.call("read_delta", since_revision=2, error="stale_revision")
        empty_delta = server.call("read_delta", since_revision=0, limit=1, offset=1, expected_revision=1)
        assert empty_delta["total"] == 1 and empty_delta["objects"] == []
        assert not empty_delta["has_more"] and empty_delta["next_offset"] is None
        assert snapshot() == read_before
        server.preview(0, prop, 1, error="stale_revision")
        server.write("undo", 0, error="stale_revision")
        server.write("export", 0, error="stale_revision")
        server.call("validate", expected_revision=0, error="stale_revision")

        # Ignore SIGXFSZ here so a partial file write reaches the exporter's cleanup path.
        limit = resource.prlimit(server.process.pid, resource.RLIMIT_FSIZE)
        resource.prlimit(server.process.pid, resource.RLIMIT_FSIZE, (1024, limit[1]))
        server.write("export", 1, error="io_error")
        resource.prlimit(server.process.pid, resource.RLIMIT_FSIZE, limit)
        assert not list(PROJECT.glob("staging-*")) and not list(PROJECT.glob(".pending-*"))
        moved = expected_move(source, 0.125)
        assert digest(moved) == MOVED_HASH
        report = check_export(server, one, moved)
        again = check_export(server, one, moved)
        assert report["run_id"] != again["run_id"] and server.verify(report) == report
        check_tampering(server, again, source)
        check_other_project(report, prop)
        journal_one = JOURNAL.read_bytes()
        next_preview = server.preview(1, prop, 0.1)
        assert server.verify(report) == report  # Uncommitted changes never affect the file.
        check_delta(server, 0, one, [moved_prop])  # The pending preview is not a delta.
        assert JOURNAL.read_bytes() == journal_one
        two = server.commit(1, next_preview)
        assert two["revision"] == 2 and two["content_hash"] == next_preview["content_hash"]
        second_prop = {**prop, "position": next_preview["position"]}
        check_delta(server, 1, two, [second_prop])
        check_delta(server, 0, two, [second_prop])  # Collapse both commits to one current-state upsert.
        check_delta(server, 2, two, [])
        server.verify(report, error="stale_revision")
        server.call("validate", expected_revision=2, run_id=report["run_id"], error="invalid_data")
        check_export(server, two, expected_move(source, 0.1))
        # Simulate restoring an older, valid journal while a preview remains open.
        journal_two = JOURNAL.read_bytes()
        stale = server.preview(2, prop, 1)
        JOURNAL.write_bytes(journal_one)
        result = server.commit(2, stale, error="stale_revision")
        assert result["actual_revision"] == 1 and JOURNAL.read_bytes() == journal_one
        server.commit(1, stale, error="stale_preview")
        assert JOURNAL.read_bytes() == journal_one
        JOURNAL.write_bytes(journal_two)

    with Client(PROJECT) as server:
        reopened = server.initialize()
        assert reopened["content_hash"] == two["content_hash"] and first(server)["id"] == prop["id"]
        three = server.write("undo", 2)
        assert three["revision"] == 3 and three["content_hash"] == one["content_hash"]
        check_delta(server, 2, three, [moved_prop])
        check_delta(server, 1, three, [moved_prop])  # Equal hashes do not suppress revision deltas.
        # Even identical SCO bytes cannot make a revision 1 manifest valid at revision 3.
        server.call("validate", expected_revision=3, run_id=report["run_id"], error="invalid_data")
        check_export(server, three, moved)
        four = server.write("undo", 3)
        assert four["revision"] == 4 and four["content_hash"] == original["content_hash"]
        check_delta(server, 3, four, [prop])
        check_delta(server, 0, four, [prop])
        check_delta(server, 4, four, [])
        server.write("undo", 4, error="invalid_operation")
        assert all_objects(server, 4) == original_objects
        restored = check_export(server, four, source)
        assert (run_path(report) / report["artifact"]).read_bytes() == moved
        assert json.loads((run_path(report) / "validation.json").read_bytes()) == report
        metadata = PROJECT / "project.json"
        original_metadata = metadata.read_bytes()
        published = set(PROJECT.glob("staging-*"))
        metadata.write_bytes(original_metadata + b" ")
        server.write("export", 4, error="invalid_data")
        server.verify(restored, error="invalid_data")
        assert set(PROJECT.glob("staging-*")) == published and not list(PROJECT.glob(".pending-*"))
        metadata.write_bytes(original_metadata)
        assert server.verify(restored) == restored

    check_unknown_data(source)
    check_terrain_fixtures()
    assert Path(SOURCE).read_bytes() == source == (PROJECT / "source.sco").read_bytes()
    entries = json.loads(JOURNAL.read_bytes())["Entries"]
    assert [entry["UndoOf"] for entry in entries] == [None, None, 2, 1]
    print(json.dumps({
        "schemaVersion": 1,
        "issue": 12,
        "command": "bash tests/Mcp/run.sh",
        "sdk": "8.0.428",
        "input": "Native/scn_multi_scene_1.sco",
        "sourceSha256": digest(source),
        "protocolVersion": INITIALIZE["protocolVersion"],
        "history": [{"revision": state["revision"], "contentHash": state["content_hash"]}
                    for state in (original, one, two, three, four)],
        "diskReparse": {key: report[key] for key in (
            "revision", "content_hash", "artifact", "staged_sha256", "sco_version", "object_count",
            "terrain", "ai_mesh", "validation", "gates")},
        "restoredSha256": restored["staged_sha256"],
        "boundedRead": {
            "objectCount": original["object_count"], "kindCounts": original["kind_counts"],
            "defaultLimit": 100, "maximumLimit": 200, "deltaDeletedObjectIds": []
        },
        "terrainRead": {
            "availability": "available", "width": 101, "height": 101, "totalCells": 10201,
            "defaultLimit": 512, "maximumLimit": 2048,
            "layers": 13, "enabledLayers": 8, "elevation": TERRAIN_ELEVATION,
            "materialCells": 869, "levelingCells": 11,
            "materialWeights": TERRAIN_MATERIAL_WEIGHTS,
            "missingFixtureStatus": "missing", "incompatibleFixtureStatus": "incompatible"
        },
        "resourceRead": RESOURCE_EVIDENCE,
        "searchRead": SEARCH_EVIDENCE,
        "verified": [
            "stdio handshake and eleven-tool allowlist", "side-effect-free reads and previews",
            "bounded summary and stable filtered object pages", "revision-keyed collapsed deltas and undo",
            "bounded revision-keyed terrain pages with real elevation and surface layers",
            "missing and incompatible terrain diagnostics without fabricated geometry",
            "bounded revision-keyed BRF resource resolution and real mesh/texture reads with diagnostics",
            "bounded name, stable-ID-prefix, kind, EntryNo/MenuEntryNo and region filters with paging boundaries",
            "exclusive process owner", "session and preview ownership", "stale revision rejection",
            "interrupted journal publication", "persistent LIFO undo", "unknown-byte export block",
            "fresh staging and failed write cleanup", "disk parse, structure, hash and manifest failures",
            "same content at wrong revision or project", "non-Native gate exclusion"
        ],
    }, indent=2))


if __name__ == "__main__":
    main()
