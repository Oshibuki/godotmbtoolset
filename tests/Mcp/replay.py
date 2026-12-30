"""Native end-to-end checks. Print only deterministic observations, never paths or scene records."""

import hashlib
import json
import math
import re
import resource
import shutil
import signal
import struct
import sys
import uuid
from pathlib import Path

from client import Client, DLL, INITIALIZE, SOURCE, unavailable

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


NATIVE_CODE = "0x00000001300389800003a4ea000058340000637a0000399b"
COMPATIBLE_CODE = "0x0000000435078a0ac00320c8000000328000006400000064"
RISK_CODES = [
    "underwater", "on_nav", "steep", "outside", "missing_bounds",
    "overlap", "possible_overlap", "spawn_overlap", "blocked_entry",
]
SURFACES = ["ground", "water", "nav", "model"]
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def sco_sections(source):
    """Independently read the golden SCO elevation cells, AI mesh vertices and faces."""
    _, version, count = struct.unpack_from("<III", source)
    assert version == 4
    offset = 12
    for _ in range(count):
        name_length = struct.unpack_from("<I", source, offset + 60)[0]
        offset += 84 + name_length
    ai = None
    if struct.unpack_from("<I", source, offset)[0] != 0xFF4AD1A6:
        offset += 4
        vertex_count = struct.unpack_from("<I", source, offset)[0]
        offset += 4
        vertices = [struct.unpack_from("<3f", source, offset + 12 * i) for i in range(vertex_count)]
        offset += 12 * vertex_count
        edge_count = struct.unpack_from("<I", source, offset)[0]
        offset += 4 + 20 * edge_count
        face_count = struct.unpack_from("<I", source, offset)[0]
        offset += 4
        faces = []
        for _ in range(face_count):
            corners = struct.unpack_from("<I", source, offset)[0]
            offset += 4
            vertex_indices = struct.unpack_from(f"<{corners}I", source, offset)
            offset += 8 * corners
            has_more = struct.unpack_from("<I", source, offset)[0]
            offset += 4
            if has_more:
                offset += 4
            faces.append(vertex_indices)
        ai = (vertices, faces, offset)
    terrain = None
    if offset < len(source):
        assert struct.unpack_from("<I", source, offset)[0] == 0xFF4AD1A6
        section_size = struct.unpack_from("<I", source, offset + 4)[0]
        start = offset + 8
        end = start + section_size
        layer_count, width, height = struct.unpack_from("<III", source, start)
        pos = start + 12
        elevation = None
        for _ in range(layer_count):
            index = struct.unpack_from("<i", source, pos)[0]
            pos += 4
            name_length = struct.unpack_from("<I", source, pos)[0]
            pos += 4
            name = source[pos:pos + name_length].decode()
            pos += name_length
            enabled = struct.unpack_from("<I", source, pos)[0]
            pos += 4
            if not enabled:
                continue
            cells = [0.0] * (width * height)
            cursor = 0
            while cursor < width * height:
                zero_run = struct.unpack_from("<I", source, pos)[0]
                pos += 4
                cursor += zero_run
                if cursor == width * height:
                    break
                element_count = struct.unpack_from("<I", source, pos)[0]
                pos += 4
                element_size = 4 if name in ("ground_elevation", "ground_leveling") else 1
                raw = source[pos:pos + element_count * element_size]
                pos += element_count * element_size
                if name == "ground_elevation":
                    for i in range(element_count):
                        cells[cursor + i] = struct.unpack_from("<f", raw, 4 * i)[0]
                cursor += element_count
            if name == "ground_elevation":
                elevation = cells
        assert pos == end
        terrain = (width, height, elevation)
    return ai, terrain


def nav_z(vertices, faces, face_index, x, y):
    """Barycentric height of one AI mesh face at XY, or None if it misses."""
    face = faces[face_index]
    for k in range(len(face) - 2):
        a = vertices[face[0]]
        b = vertices[face[k + 1]]
        c = vertices[face[k + 2]]
        det = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        if abs(det) < 1e-9:
            continue
        s = ((x - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (y - a[1])) / det
        t = ((b[0] - a[0]) * (y - a[1]) - (x - a[0]) * (b[1] - a[1])) / det
        if s >= -1e-6 and t >= -1e-6 and s + t <= 1 + 1e-6:
            return (1 - s - t) * a[2] + s * b[2] + t * c[2]
    return None


def check_probe(server, scene, before):
    ai, terrain = sco_sections(Path(SOURCE).read_bytes())
    assert terrain is not None and ai is not None
    vertices, faces, _ = ai
    width, height, elevation = terrain
    ground_z = lambda x, y: elevation[y * width + x]
    bounds = {"min_x": 0, "min_y": 0, "max_x": width - 1, "max_y": height - 1}

    ground = server.call("probe", x=10, y=20, surface="ground")
    assert ground["revision"] == scene["revision"] and ground["content_hash"] == scene["content_hash"]
    assert ground["advisory"] is True and ground["preview_only"] is False
    assert ground["request"] == {"x": 10, "y": 20, "surface": "ground"}
    assert ground["terrain_code_compatibility"] is None
    surface = ground["surface"]
    assert surface["kind"] == "ground" and surface["available"] is True
    assert surface["preview_only"] is False and surface["estimated"] is False
    assert surface["status"] == "ok" and surface["height"] == ground_z(10, 20)
    assert surface["source"] == "sco_ground_elevation" and surface["missing_source"] is None
    assert surface["reason"] and surface["bounds"] == bounds
    assert ground == server.call("probe", x=10, y=20, surface="ground", expected_revision=scene["revision"])
    assert server.call("probe", x=50, y=50, surface="ground")["surface"]["height"] == ground_z(50, 50)

    outside = server.call("probe", x=width + 10, y=0, surface="ground")
    assert outside["revision"] == scene["revision"] and outside["content_hash"] == scene["content_hash"]
    assert outside["preview_only"] is False
    assert outside["surface"]["available"] is False and outside["surface"]["status"] == "out_of_range"
    assert outside["surface"]["bounds"] == bounds and "height" not in outside["surface"]

    disagree = server.call("probe", x=10, y=20, surface="ground", code=NATIVE_CODE)
    assert disagree["revision"] == scene["revision"] and disagree["content_hash"] == scene["content_hash"]
    assert disagree["preview_only"] is True
    assert disagree["request"]["code"] == NATIVE_CODE
    assert disagree["surface"]["kind"] == "ground" and disagree["surface"]["available"] is False
    assert disagree["surface"]["preview_only"] is True and "height" not in disagree["surface"]
    assert disagree["surface"]["status"] == "preview_only" and disagree["surface"]["reason"]
    compat = disagree["terrain_code_compatibility"]
    assert compat["grids_agree"] is False and compat["step_agreement"] == "unverified"
    assert compat["preview_only"] is True and compat["reason"]

    agree = server.call("probe", x=10, y=20, surface="ground", code=COMPATIBLE_CODE)
    assert agree["preview_only"] is False and agree["surface"]["available"] is True
    assert agree["surface"]["preview_only"] is False and agree["surface"]["height"] == ground_z(10, 20)
    assert agree["terrain_code_compatibility"]["grids_agree"] is True
    assert agree["terrain_code_compatibility"]["step_agreement"] == "unverified"
    assert server.call("probe", x=10, y=20, surface="ground", expected_revision=scene["revision"] + 1,
                       error="stale_revision")["actual_revision"] == scene["revision"]

    water = server.call("probe", x=10, y=20, surface="water")
    assert water["revision"] == scene["revision"] and water["content_hash"] == scene["content_hash"]
    assert water["request"] == {"x": 10, "y": 20, "surface": "water"}
    assert water["surface"]["kind"] == "water" and water["surface"]["available"] is True
    assert water["surface"]["preview_only"] is False and water["surface"]["estimated"] is True
    assert water["surface"]["status"] == "estimated" and water["surface"]["height"] == -0.30
    assert water["surface"]["source"] and "estimate" in water["surface"]["reason"]

    nav_x, nav_y = 40, 38
    nav_expected = nav_z(vertices, faces, 0, nav_x, nav_y)
    assert nav_expected is not None
    nav = server.call("probe", x=nav_x, y=nav_y, surface="nav")
    assert nav["revision"] == scene["revision"] and nav["content_hash"] == scene["content_hash"]
    assert nav["surface"]["kind"] == "nav" and nav["surface"]["available"] is True
    assert nav["surface"]["preview_only"] is False and nav["surface"]["estimated"] is False
    assert nav["surface"]["status"] == "ok" and abs(nav["surface"]["height"] - nav_expected) < 1e-5
    assert nav["surface"]["face"] == 0 and nav["surface"]["source"] == "sco_ai_mesh"
    assert nav == {**server.call("probe", x=nav_x, y=nav_y, surface="nav", face=0),
                   "request": {"x": nav_x, "y": nav_y, "surface": "nav"}}

    multi_x, multi_y = 81.84556325276692, 146.8851318359375
    multi = server.call("probe", x=multi_x, y=multi_y, surface="nav")
    assert multi["surface"]["available"] is False and multi["surface"]["status"] == "multiple_faces"
    assert "height" not in multi["surface"]
    candidates = {c["face"]: c["height"] for c in multi["surface"]["face_candidates"]}
    assert {40, 652} <= set(candidates)
    assert abs(candidates[40] - nav_z(vertices, faces, 40, multi_x, multi_y)) < 1e-5
    assert abs(candidates[652] - nav_z(vertices, faces, 652, multi_x, multi_y)) < 1e-5
    for face_index in (40, 652):
        selected = server.call("probe", x=multi_x, y=multi_y, surface="nav", face=face_index)
        assert selected["surface"]["available"] is True and selected["surface"]["face"] == face_index
        assert abs(selected["surface"]["height"] - nav_z(vertices, faces, face_index, multi_x, multi_y)) < 1e-5
    no_face = server.call("probe", x=1000, y=1000, surface="nav")
    assert no_face["surface"]["available"] is False and no_face["surface"]["status"] == "no_face"
    assert "height" not in no_face["surface"] and no_face["surface"]["missing_source"] is None

    model = server.call("probe", x=10, y=20, surface="model")
    assert model["revision"] == scene["revision"] and model["content_hash"] == scene["content_hash"]
    assert model["request"] == {"x": 10, "y": 20, "surface": "model"}
    assert model["surface"]["kind"] == "model" and model["surface"]["available"] is False
    assert model["surface"]["preview_only"] is False and model["surface"]["estimated"] is False
    assert model["surface"]["status"] == "missing_bounds" and model["surface"]["missing_source"] == "brf_model_bounds"
    assert "height" not in model["surface"] and model["surface"]["reason"]
    assert model["surface"]["source"] is None

    server.call("probe", error=-32602)
    server.call("probe", x=10, y=20, error=-32602)
    server.call("probe", x="10", y=20, surface="ground", error=-32602)
    server.call("probe", x=10, y=20, surface="sky", error=-32602)
    server.call("probe", x=10, y=20, surface="ground", face=-1, error=-32602)
    server.call("probe", x=10, y=20, surface="ground", face=1.5, error=-32602)
    for extra in ({"model": 1}, {"model": "interior"}, {"model": "../outside"},
                  {"model": 1.5}, {"near_z": 0.5}, {"near_z": "0.5"}):
        server.call("probe", x=10, y=20, surface="model", error=-32602, **extra)
    server.call("probe", x=10, y=20, surface="ground", code=123, error=-32602)
    server.call("probe", x=10, y=20, surface="ground", path="outside", error=-32602)
    server.call("probe", x=10, y=20, surface="ground", expected_revision=-1, error=-32602)
    server.call("probe", x=10, y=20, surface="ground", expected_revision="0", error=-32602)
    server.line('{"jsonrpc":"2.0","id":"dup-probe","method":"tools/call",'
                '"params":{"name":"probe","arguments":' +
                '{"x":10,"x":10,"y":20,"surface":"ground"}}}')
    assert server.receive("dup-probe")["error"]["code"] == -32602
    for code, expected in (
        ("0x00000001300389800003a4ea000058340000637a0000399g", "invalid_terrain_code"),
        ("0x" + "0" * 49, "invalid_terrain_code"),
        ("0x00000004f5078a0ac00320c8000000328000006400000064", "unsupported_terrain_code"),
    ):
        result = server.call("probe", x=10, y=20, surface="ground", code=code, error=expected)
        assert result == {"code": expected}
        assert "revision" not in result and "content_hash" not in result and "surface" not in result
    assert snapshot() == before


def mutate_positions(source, changes):
    """Return a copy of the golden SCO with selected mission object positions replaced."""
    _, version, count = struct.unpack_from("<III", source)
    assert version == 4
    target = bytearray(source)
    offset = 12
    for index in range(count):
        name_length = struct.unpack_from("<I", source, offset + 60)[0]
        if index in changes:
            struct.pack_into("<3f", target, offset + 48, *changes[index])
        offset += 84 + name_length
    return bytes(target)


def check_risk_report(server, scene, before):
    report = server.call("risk_report")
    assert report["revision"] == scene["revision"] and report["content_hash"] == scene["content_hash"]
    assert report["advisory"] is True and "G2" in report["advisory_scope"] and "G4" in report["advisory_scope"]
    assert report["preview_only"] is False and report["terrain_code_compatibility"] is None
    assert set(report["finding_codes"]) == set(RISK_CODES) and len(report["finding_codes"]) == 9

    objects = all_objects(server, scene["revision"])
    ids = {obj["id"] for obj in objects}
    assert report["confirmed_intersections"] == [f for f in report["findings"] if f["code"] == "overlap"]
    assert report["suspected_intersections"] == [f for f in report["findings"] if f["code"] == "possible_overlap"]
    for finding in report["findings"]:
        assert finding["revision"] == scene["revision"] and finding["content_hash"] == scene["content_hash"]
        assert finding["object_id"] in ids and finding["code"] in RISK_CODES
        assert finding["advisory"] is True and finding["status"] and finding["reason"] and finding["evidence"]
    summary = report["summary"]
    assert summary["total"] == len(report["findings"])
    assert summary["confirmed_intersections"] == len(report["confirmed_intersections"])
    assert summary["suspected_intersections"] == len(report["suspected_intersections"])
    assert sum(summary[code] for code in RISK_CODES) == len(report["findings"])
    for code in RISK_CODES:
        assert summary[code] == sum(1 for f in report["findings"] if f["code"] == code)
    assert summary["overlap"] == 0 and report["confirmed_intersections"] == []
    assert set(RISK_CODES) - {"overlap"} <= {f["code"] for f in report["findings"]}
    assert summary["missing_bounds"] == len(objects)

    thresholds = report["thresholds"]
    assert thresholds["advisory"] is True
    assert "warband-map-making-notes.md section 7" in thresholds["source"]
    assert "RiskReport.cs" in thresholds["source"]
    for key, value in (("water_tolerance_m", 0.05), ("slope_limit_deg", 25), ("water_level_m", -0.30)):
        entry = thresholds[key]
        assert entry["value"] == value and entry["status"] == "offline_estimate"
        assert "warband-map-making-notes.md" in entry["source"]
        assert "G4" in entry["calibration"] and "not a game fact" in entry["calibration"]
    assert "warband-map-making-notes.md section 7" in thresholds["water_tolerance_m"]["source"]
    assert "warband-map-making-notes.md section 7" in thresholds["slope_limit_deg"]["source"]
    for key, value in (("possible_overlap_radius_m", 0.5), ("spawn_overlap_radius_m", 2.0),
                       ("entry_clearance_m", 0.8)):
        entry = thresholds[key]
        assert entry["value"] == value and entry["status"] == "offline_estimate"
        assert "RiskReport.cs" in entry["source"] and "proxy" in entry["source"]
        assert "G4" in entry["calibration"] and "not a game fact" in entry["calibration"]
    assert "section 7" not in thresholds["possible_overlap_radius_m"]["source"]
    assert "section 7" not in thresholds["spawn_overlap_radius_m"]["source"]
    assert "infantry passage width" in thresholds["entry_clearance_m"]["source"]

    ai, terrain = sco_sections(Path(SOURCE).read_bytes())
    assert ai is not None and terrain is not None
    vertices, _, _ = ai
    width, height, _ = terrain
    expected_bounds = {
        "min_x": min(0, math.floor(min(v[0] for v in vertices))),
        "min_y": min(0, math.floor(min(v[1] for v in vertices))),
        "max_x": max(width - 1, math.ceil(max(v[0] for v in vertices))),
        "max_y": max(height - 1, math.ceil(max(v[1] for v in vertices))),
    }
    sources = report["sources"]
    assert sources["ground"]["available"] is True and sources["ground"]["status"] == "ok"
    assert sources["ground"]["bounds"] == {"min_x": 0, "min_y": 0, "max_x": width - 1, "max_y": height - 1}
    assert sources["water"]["available"] is True and sources["water"]["estimated"] is True
    assert sources["water"]["height"] == -0.30
    assert sources["nav"]["available"] is True and sources["nav"]["status"] == "ok"
    assert sources["model"]["available"] is False and sources["model"]["status"] == "missing_bounds"
    assert sources["model"]["missing_source"] == "brf_model_bounds" and "height" not in sources["model"]
    assert sources["bounds"]["status"] == "ok"
    assert sources["bounds"]["source"] == "union_sco_ground_elevation_sco_ai_mesh_bounds"
    assert sources["bounds"]["bounds"] == expected_bounds

    disagree = server.call("risk_report", code=NATIVE_CODE)
    assert disagree["revision"] == report["revision"] and disagree["content_hash"] == report["content_hash"]
    assert disagree["preview_only"] is True and disagree["terrain_code_compatibility"]["preview_only"] is True
    assert disagree["sources"]["ground"]["available"] is False
    assert disagree["sources"]["ground"]["status"] == "preview_only" and "height" not in disagree["sources"]["ground"]
    assert disagree["summary"]["steep"] == 0 and disagree["summary"]["underwater"] == 0
    assert disagree["summary"]["missing_bounds"] == len(objects)
    assert disagree["confirmed_intersections"] == [f for f in disagree["findings"] if f["code"] == "overlap"]

    agree = server.call("risk_report", code=COMPATIBLE_CODE)
    assert agree["preview_only"] is False and agree["sources"]["ground"]["available"] is True
    assert agree["summary"]["steep"] == summary["steep"] and agree["summary"]["underwater"] == summary["underwater"]
    assert server.call("risk_report", expected_revision=scene["revision"]) == report
    assert server.call("risk_report", expected_revision=scene["revision"] + 1,
                       error="stale_revision")["actual_revision"] == scene["revision"]

    server.call("risk_report", path="outside", error=-32602)
    server.call("risk_report", unknown=1, error=-32602)
    server.call("risk_report", expected_revision=-1, error=-32602)
    server.call("risk_report", expected_revision="0", error=-32602)
    server.call("risk_report", code=123, error=-32602)
    server.line('{"jsonrpc":"2.0","id":"dup-risk","method":"tools/call",'
                '"params":{"name":"risk_report","arguments":{"expected_revision":0,"expected_revision":0}}}')
    assert server.receive("dup-risk")["error"]["code"] == -32602
    for code, expected in (
        ("0x00000001300389800003a4ea000058340000637a0000399g", "invalid_terrain_code"),
        ("0x" + "0" * 49, "invalid_terrain_code"),
        ("0x00000004f5078a0ac00320c8000000328000006400000064", "unsupported_terrain_code"),
    ):
        assert server.call("risk_report", code=code, error=expected) == {"code": expected}
    assert snapshot() == before


def check_risk_fixture(source):
    """A synthetic SCO exercises all nine finding codes, including confirmed overlap."""
    fixture = Path("risk-report.sco")
    fixture.write_bytes(mutate_positions(source, {
        0: (21, 77, 14.05),       # steep ground
        1: (40, 38, 0.0),         # on_nav and suspected near object 2
        2: (40.2, 38, 0.0),       # on_nav and suspected near object 1
        3: (10, 20, -0.35),       # below estimated water surface
        4: (250, 250, 0.0),       # outside committed ground and AI mesh bounds
        5: (40, 38, 0.0),         # confirmed identical origin with object 6
        6: (40, 38, 0.0),         # confirmed identical origin with object 5
        7: (57.9, 170.3, 6.23),   # inside entry 508 clearance
    }))
    with Client(Path("risk-report"), fixture) as server:
        scene = server.initialize()
        objects = server.call("inspect")["objects"]
        ids = {index: obj["id"] for index, obj in enumerate(objects)}
        report = server.call("risk_report")
        assert report["revision"] == scene["revision"] and report["content_hash"] == scene["content_hash"]
        assert set(RISK_CODES) <= {f["code"] for f in report["findings"]}
        by_code = {}
        for finding in report["findings"]:
            assert finding["advisory"] is True and finding["revision"] == scene["revision"]
            assert finding["content_hash"] == scene["content_hash"] and finding["object_id"] in set(ids.values())
            by_code.setdefault(finding["code"], []).append(finding)
        assert ids[0] in {f["object_id"] for f in by_code["steep"]}
        assert ids[1] in {f["object_id"] for f in by_code["on_nav"]}
        assert ids[2] in {f["object_id"] for f in by_code["on_nav"]}
        assert ids[3] in {f["object_id"] for f in by_code["underwater"]}
        assert ids[4] in {f["object_id"] for f in by_code["outside"]}
        assert {ids[5], ids[6]} <= {f["object_id"] for f in by_code["overlap"]}
        assert ids[1] in {f["object_id"] for f in by_code["possible_overlap"]}
        assert ids[7] in {f["object_id"] for f in by_code["spawn_overlap"]}
        assert any(f["object_id"] == ids[508] and f["evidence"].get("blocking_object_id") == ids[7]
                   for f in by_code["blocked_entry"])
        assert report["confirmed_intersections"] == by_code["overlap"]
        assert report["suspected_intersections"] == by_code["possible_overlap"]
        assert report["summary"]["confirmed_intersections"] == len(by_code["overlap"])
        assert report["summary"]["suspected_intersections"] == len(by_code["possible_overlap"])


def check_missing_risk_sources(source):
    """Missing terrain or AI mesh sources never become zero heights or zero bounds."""
    ai, _ = sco_sections(source)
    assert ai is not None
    truncated = source[:ai[2]]
    fixture = Path("risk-missing-terrain.sco")
    fixture.write_bytes(truncated)
    with Client(Path("risk-missing-terrain"), fixture) as server:
        scene = server.initialize()
        report = server.call("risk_report")
        assert report["revision"] == scene["revision"] and report["content_hash"] == scene["content_hash"]
        assert report["preview_only"] is False
        ground = report["sources"]["ground"]
        assert ground["available"] is False and ground["status"] == "missing_source"
        assert ground["missing_source"] == "terrain_section" and "height" not in ground
        assert report["sources"]["model"]["status"] == "missing_bounds"
        assert report["summary"]["steep"] == 0 and report["summary"]["underwater"] == 0
        assert report["summary"]["missing_bounds"] == scene["object_count"]
        with_code = server.call("risk_report", code=COMPATIBLE_CODE)
        assert with_code["sources"]["ground"]["status"] == "missing_source"
        assert with_code["terrain_code_compatibility"]["step_agreement"] == "missing_ground_grid"

    _, _, count = struct.unpack_from("<III", source)
    offset = 12
    for _ in range(count):
        offset += 84 + struct.unpack_from("<I", source, offset + 60)[0]
    empty = Path("risk-missing-all.sco")
    empty.write_bytes(source[:offset])
    with Client(Path("risk-missing-all"), empty) as server:
        server.initialize()
        report = server.call("risk_report")
        assert report["sources"]["ground"]["status"] == "missing_source"
        assert report["sources"]["nav"]["available"] is False
        assert report["sources"]["nav"]["status"] == "missing_source"
        assert report["sources"]["nav"]["missing_source"] == "sco_ai_mesh"
        assert "height" not in report["sources"]["nav"]
        assert report["sources"]["bounds"]["status"] == "missing_source"
        assert "bounds" not in report["sources"]["bounds"]


def check_missing_probe_sources(source):
    """A committed SCO without a terrain section reports missing ground instead of zero."""
    ai, _ = sco_sections(source)
    assert ai is not None
    truncated = source[:ai[2]]
    fixture = Path("probe-missing-terrain.sco")
    fixture.write_bytes(truncated)
    project = Path("probe-missing-terrain")
    with Client(project, fixture) as server:
        scene = server.initialize()
        ground = server.call("probe", x=10, y=20, surface="ground")
        assert ground["revision"] == scene["revision"] and ground["content_hash"] == scene["content_hash"]
        assert ground["preview_only"] is False and ground["terrain_code_compatibility"] is None
        assert ground["surface"]["available"] is False and ground["surface"]["status"] == "missing_source"
        assert ground["surface"]["missing_source"] and "height" not in ground["surface"]
        assert ground["surface"]["reason"]
        with_code = server.call("probe", x=10, y=20, surface="ground", code=COMPATIBLE_CODE)
        assert with_code["preview_only"] is False and with_code["surface"]["available"] is False
        assert with_code["surface"]["status"] == "missing_source" and "height" not in with_code["surface"]
        assert with_code["terrain_code_compatibility"]["step_agreement"] == "missing_ground_grid"
        nav = server.call("probe", x=40, y=38, surface="nav")
        assert nav["surface"]["available"] is True and nav["surface"]["face"] == 0
        model = server.call("probe", x=10, y=20, surface="model")
        assert model["surface"]["available"] is False and model["surface"]["status"] == "missing_bounds"


def terrain_failure(server, code, expected):
    result = server.call("decode_terrain", code=code, error=expected)
    assert result == {"code": expected}, (code, result)
    assert "revision" not in result and "content_hash" not in result
    assert "fields" not in result and "words" not in result and "grid" not in result
    assert "compatibility" not in result and "gates" not in result


def check_terrain_code(server, scene, before):
    native = server.call("decode_terrain", code=NATIVE_CODE)
    assert native["revision"] == scene["revision"] and native["content_hash"] == scene["content_hash"]
    assert native["code"] == NATIVE_CODE and native["advisory"] is True
    assert native["words"] == ["0000399b", "0000637a", "00005834", "0003a4ea", "30038980", "00000001"]
    assert native["fields"] == {
        "terrain_seed": 14747, "river_seed": 25466, "flora_seed": 22580,
        "deep_water": False, "place_river": False, "shade_occluded": False, "disable_grass": False,
        "size_x": 234, "size_y": 233, "valley_size": 0, "hill_height": 19,
        "ruggedness": 14, "vegetation": 0, "region_type": 3, "biome": "plain", "region_detail": 1
    }
    assert native["grid"] == {
        "step": 3, "samples_x": 79, "samples_y": 78,
        "sampling_range": {"clamp_min": 40, "clamp_max": 250, "min_samples": 41, "max_samples": 251}, "physical_x": 234, "physical_y": 231
    }
    assert native["compatibility"]["sco_ground_grid"] == {"width": 101, "height": 101, "layers": 13}
    assert native["compatibility"]["grids_agree"] is False
    assert native["compatibility"]["step_agreement"] == "unverified"
    assert native["compatibility"]["preview_only"] is True
    assert native["compatibility"]["reason"]

    # Lowercase without 0x is the same code; a matching 101x101 grid is not preview-only.
    assert server.call("decode_terrain", code=NATIVE_CODE[2:]) == native
    matching = server.call("decode_terrain", code=COMPATIBLE_CODE)
    assert matching["revision"] == scene["revision"] and matching["content_hash"] == scene["content_hash"]
    assert matching["words"] == ["00000064", "80000064", "00000032", "c00320c8", "35078a0a", "00000004"]
    assert matching["fields"] == {
        "terrain_seed": 100, "river_seed": 100, "flora_seed": 50,
        "deep_water": True, "place_river": True, "shade_occluded": True, "disable_grass": True,
        "size_x": 200, "size_y": 200, "valley_size": 10, "hill_height": 20,
        "ruggedness": 30, "vegetation": 40, "region_type": 3, "biome": "plain", "region_detail": 0
    }
    assert matching["grid"] == {
        "step": 2, "samples_x": 101, "samples_y": 101,
        "sampling_range": {"clamp_min": 40, "clamp_max": 250, "min_samples": 41, "max_samples": 251}, "physical_x": 200, "physical_y": 200
    }
    assert matching["compatibility"]["grids_agree"] is True
    assert matching["compatibility"]["step_agreement"] == "unverified"
    assert matching["compatibility"]["preview_only"] is False
    assert server.call("decode_terrain", code=COMPATIBLE_CODE, expected_revision=scene["revision"]) == matching
    assert server.call("decode_terrain", code=COMPATIBLE_CODE,
                       expected_revision=scene["revision"] + 1, error="stale_revision")["actual_revision"] == scene["revision"]

    server.call("decode_terrain", error=-32602)
    server.call("decode_terrain", code=123, error=-32602)
    server.call("decode_terrain", code=NATIVE_CODE, path="outside", error=-32602)
    server.call("decode_terrain", code=NATIVE_CODE, expected_revision=-1, error=-32602)
    server.call("decode_terrain", code=NATIVE_CODE, expected_revision="0", error=-32602)
    server.line('{"jsonrpc":"2.0","id":"dup-terrain","method":"tools/call",'
                '"params":{"name":"decode_terrain","arguments":{' +
                '"code":"' + NATIVE_CODE + '","code":"' + NATIVE_CODE + '"}}}')
    assert server.receive("dup-terrain")["error"]["code"] == -32602

    terrain_failure(server, "0x00000001300389800003a4ea000058340000637a0000399g",
                    "invalid_terrain_code")
    terrain_failure(server, "0x" + "0" * 49, "invalid_terrain_code")
    terrain_failure(server, "0x399b", "invalid_terrain_code")
    terrain_failure(server, "0x00000004f5078a0ac00320c8000000328000006400000064",
                    "unsupported_terrain_code")
    terrain_failure(server, "0x0000000435078a0ac0000000000000328000006400000064",
                    "unsupported_terrain_code")
    assert snapshot() == before


def check_read_seam(server, scene, before):
    objects = all_objects(server, scene["revision"])
    prop = next(obj for obj in objects if obj["kind"] == "Prop")
    assert server.call("read") == scene
    inspect = server.call("inspect")
    assert inspect["revision"] == scene["revision"] and inspect["content_hash"] == scene["content_hash"]
    assert "session_id" not in inspect and inspect["object_count"] == len(objects)
    assert [(o["id"], o["kind"], o["position"]) for o in inspect["objects"]] == [
        (o["id"], o["kind"], o["position"]) for o in objects
    ]
    detail = server.call("inspect", object_id=prop["id"])
    assert detail["object_count"] == len(objects) and len(detail["objects"]) == 1
    assert detail["objects"][0]["id"] == prop["id"] and detail["objects"][0]["kind"] == "Prop"
    assert detail["objects"][0]["position"] == prop["position"]
    assert len(detail["objects"][0]["rotation"]) == 9 and len(detail["objects"][0]["scale"]) == 3
    catalog = server.call("catalog")
    assert catalog["revision"] == scene["revision"] and catalog["content_hash"] == scene["content_hash"]
    assert "session_id" not in catalog and catalog["advisory"] is True
    assert catalog["kinds"] == {"Entry": 89, "Plant": 323, "Prop": 212}
    assert len(catalog["resources"]) == 71 and catalog["modules"] == []
    assert catalog["module_source"]["status"] == "missing_source"
    server.call("inspect", path="outside", error=-32602)
    server.call("inspect", object_id="../outside", error=-32602)
    server.call("catalog", path="outside", error=-32602)
    server.call("inspect", expected_revision=-1, error=-32602)
    server.call("catalog", expected_revision="0", error=-32602)
    server.line('{"jsonrpc":"2.0","id":"dup-inspect","method":"tools/call",'
                '"params":{"name":"inspect","arguments":{"object_id":"' + str(prop["id"]) +
                '","object_id":"' + str(prop["id"]) + '"}}}')
    assert server.receive("dup-inspect")["error"]["code"] == -32602
    assert server.call("inspect", object_id=str(uuid.uuid4()), error="unknown_object") == {"code": "unknown_object"}
    assert server.call("inspect", expected_revision=scene["revision"] + 1, error="stale_revision")["actual_revision"] == scene["revision"]
    assert server.call("catalog", expected_revision=scene["revision"] + 1, error="stale_revision")["actual_revision"] == scene["revision"]
    assert server.call("inspect", expected_revision=scene["revision"])["content_hash"] == scene["content_hash"]
    assert server.call("catalog", expected_revision=scene["revision"])["content_hash"] == scene["content_hash"]
    check_terrain_code(server, scene, before)
    check_probe(server, scene, before)
    check_risk_report(server, scene, before)
    assert snapshot() == before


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
    assert all(set(obj) == {
        "id", "kind", "native_id", "name", "entry_no", "menu_entry_no",
        "position", "rotation", "scale",
    } for obj in default["objects"])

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
        check_read_seam(server, scene, before)
        assert scene["revision"] == 0 and scene["object_count"] == 624
        assert len({uuid.UUID(obj["id"]) for obj in original_objects}) == 624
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


def check_wave2_advisory_tools(server):
    """Wave 2 advisory reads: route findings and confirmed deterministic height baseline."""
    scene = server.call("read")
    revision = scene["revision"]
    content_hash = scene["content_hash"]
    before = snapshot()
    journal = JOURNAL.read_bytes()
    route = server.call("route_check", expected_revision=revision)
    assert route["revision"] == revision and route["content_hash"] == content_hash
    assert route["advisory"] is True and route["estimated"] is True
    assert route["finding_codes"] == ["blocked_entry", "outside_bounds", "unreachable_spawn"]
    assert set(route["thresholds"]) >= {"advisory", "estimated", "max_slope_deg", "entry_clearance_m"}
    assert "G3-G5" in route["advisory_scope"]
    assert route["summary"]["total"] == len(route["findings"])
    for code in route["finding_codes"]:
        assert route["summary"][code] == sum(1 for f in route["findings"] if f["code"] == code)
    ids = {obj["id"] for obj in all_objects(server, revision)}
    for finding in route["findings"]:
        assert finding["advisory"] is True and finding["estimated"] is True
        assert finding["revision"] == revision and finding["content_hash"] == content_hash
        assert finding["object_id"] in ids and finding["code"] in route["finding_codes"]
    assert route["sources"]["nav"]["available"] is True
    report = server.call("risk_report", expected_revision=revision)
    assert report["advisory"] is True
    nested = report["route_check"]
    assert nested["advisory"] is True and nested["estimated"] is True
    assert nested["summary"]["total"] == route["summary"]["total"]

    lookup = server.call("lookup_terrain_code", scene="scn_multi_scene_1", expected_revision=revision)
    assert lookup["revision"] == revision and lookup["content_hash"] == content_hash
    assert lookup["code"] == NATIVE_CODE and lookup["advisory"] is True
    assert server.call("lookup_terrain_code", scene="missing_scene",
                       expected_revision=revision, error="scene_not_found") == {"code": "scene_not_found"}
    code = lookup["code"]
    assert server.call("height_baseline", code=code, expected_revision=revision,
                       error="confirmation_required") == {"code": "confirmation_required"}
    assert server.call("height_baseline", code=code, confirmed_code=COMPATIBLE_CODE,
                       expected_revision=revision, error="confirmation_mismatch") == {"code": "confirmation_mismatch"}
    baseline = server.call("height_baseline", code=code, confirmed_code=code,
                           expected_revision=revision, limit=8)
    assert baseline["revision"] == revision and baseline["content_hash"] == content_hash
    assert baseline["advisory"] is True and baseline["estimated"] is True
    assert baseline["deterministic"] is True and baseline["canonical"] is False
    assert baseline["isolated_from_canonical_state"] is True
    assert baseline["confirmation"] == {
        "required": True, "confirmed": True, "confirmed_code": NATIVE_CODE,
    }
    assert baseline["grid"] == {"step": 3, "samples_x": 79, "samples_y": 78}
    assert baseline["total"] == 79 * 78 and len(baseline["cells"]) == 8 and baseline["has_more"] is True
    assert baseline["advisory_scope"]
    second = server.call("height_baseline", code=code, confirmed_code=code,
                         expected_revision=revision, limit=8)
    assert second["baseline"] == baseline["baseline"] and second["cells"] == baseline["cells"]
    by_scene = server.call("height_baseline", scene="scn_multi_scene_1", confirmed_code=code,
                           expected_revision=revision, limit=4)
    assert by_scene["baseline"] == baseline["baseline"] and by_scene["code"] == NATIVE_CODE
    assert server.call("height_baseline", scene="scn_multi_scene_1",
                       expected_revision=revision, error="confirmation_required") == {
        "code": "confirmation_required"}
    server.call("route_check", expected_revision=revision + 1, error="stale_revision")
    server.call("lookup_terrain_code", scene="scn_multi_scene_1",
                expected_revision=revision + 1, error="stale_revision")
    server.call("height_baseline", code=code, confirmed_code=code,
                expected_revision=revision + 1, error="stale_revision")
    server.call("height_baseline", confirmed_code=code, error=-32602)
    server.call("height_baseline", code=code, scene="scn_multi_scene_1", error=-32602)
    server.call("height_baseline", code="0x123", confirmed_code="0x123", error="invalid_terrain_code")
    assert snapshot() == before and JOURNAL.read_bytes() == journal
    assert server.call("read") == scene


def check_terrain_brush(server, scene, before, project_dir=None):
    """Terrain brush preview/commit/undo through the real MCP seam."""
    revision = scene["revision"]
    content_hash = scene["content_hash"]
    proj = Path(project_dir) if project_dir else PROJECT
    # COMPATIBLE_CODE has grids_agree=True, so the terrain code guard passes.
    code = COMPATIBLE_CODE
    # ground_elevation layer index is -7793 (from TERRAIN_LAYERS).
    layer_index = -7793
    cells = [{"x": 10, "y": 20, "value": 5.0}, {"x": 11, "y": 20, "value": 5.0}]

    preview = server.write("terrain_brush", revision, code=code, layer_index=layer_index, cells=cells)
    assert preview["preview_id"] and preview["revision"] == revision
    assert preview["content_hash"] != content_hash
    assert preview["layer_index"] == layer_index
    assert preview["cell_count"] == 2
    assert preview["validation"]["can_export"] is True

    committed = server.write("commit", revision, preview_id=preview["preview_id"])
    assert committed["revision"] == revision + 1
    assert committed["content_hash"] == preview["content_hash"]
    assert committed["validation"]["can_export"] is True

    # Terrain read reflects the committed edit.
    terrain = server.call("terrain", expected_revision=revision + 1, limit=1, offset=10 * 101 + 20)
    assert terrain["revision"] == revision + 1
    assert terrain["available"] is True

    undone = server.write("undo", revision + 1)
    assert undone["revision"] == revision + 2
    assert undone["content_hash"] == content_hash

    # Snapshot after undo: error cases must not change anything further.
    journal_path = proj / "journal.json"
    snap_after = {p.name: (p.stat().st_mtime_ns, digest(p.read_bytes())) for p in proj.iterdir() if p.is_file()}
    journal_after = journal_path.read_bytes()

    # Error cases: stale revision, invalid params, grid-incompatible code.
    server.call("terrain_brush", session_id=server.owner, expected_revision=revision,
                code=code, layer_index=layer_index, cells=cells, error="stale_revision")
    server.call("terrain_brush", session_id=server.owner, expected_revision=revision + 2,
                code=code, layer_index=layer_index, cells=[], error=-32602)
    server.call("terrain_brush", session_id=server.owner, expected_revision=revision + 2,
                code=code, layer_index=layer_index, cells=[{"x": -1, "y": 0, "value": 1.0}], error=-32602)
    server.call("terrain_brush", session_id=server.owner, expected_revision=revision + 2,
                code=code, layer_index=-1, cells=[{"x": 0, "y": 0, "value": 1.0}], error="layer_not_found")
    # NATIVE_CODE has grids_agree=False, so the grid guard rejects it.
    server.call("terrain_brush", session_id=server.owner, expected_revision=revision + 2,
                code=NATIVE_CODE, layer_index=layer_index,
                cells=[{"x": 0, "y": 0, "value": 1.0}], error="grid_incompatible")
    assert {p.name: (p.stat().st_mtime_ns, digest(p.read_bytes())) for p in proj.iterdir() if p.is_file()} == snap_after
    assert journal_path.read_bytes() == journal_after
    current = server.call("read")
    assert current["content_hash"] == scene["content_hash"]
    assert current["object_count"] == scene["object_count"]


def check_questions():
    project = Path("clarification-project")
    question_id = str(uuid.uuid4())
    with Client(project, SOURCE) as agent:
        original = agent.initialize()
        before = {p.name: p.read_bytes() for p in project.iterdir() if p.is_file()}
        args = {"question_id": question_id, "question": "Which spawn should remain clear?",
                "context": "Both teams have entry points.", "options": ["Team 1", "Team 2"],
                "expected_revision": original["revision"]}
        question = agent.call("ask_question", **args)
        assert question["status"] == "pending" and not question["stale"]
        assert question["answer"] is None and question["requires_edit_approval"]
        assert agent.call("ask_question", **args) == question
        agent.call("ask_question", **{**args, "question": "Different question"}, error="question_conflict")
        for invalid in ({"question": " "}, {"question": "x" * 2001}, {"context": "x" * 4001},
                        {"options": ["x"] * 9}, {"options": ["x", " x "]}, {"options": [1]}):
            agent.call("ask_question", **{**args, **invalid}, error=-32602)
        assert agent.call("read_questions")["total"] == 1
        # Keep the scene-owning stdio process alive while the editor's second process answers.
        with Client(project, questions_only=True) as editor:
            editor.initialize()
            editor.call("read", error="questions_only")
            editor.call("undo", expected_revision=0, session_id=original["session_id"], error="questions_only")
            listed = editor.call("read_questions", question_id=question_id)
            assert listed["questions"] == [question]
            editor.call("answer_question", question_id=question_id, answer=" ", error=-32602)
            answered = editor.call("answer_question", question_id=question_id, answer="Keep both clear")
            assert answered["status"] == "answered" and answered["answer"] == "Keep both clear"
            assert editor.call("answer_question", question_id=question_id, answer="Keep both clear") == answered
            editor.call("answer_question", question_id=question_id, answer="Other", error="question_closed")
            editor.call("cancel_question", question_id=question_id, error="question_closed")
        assert agent.call("read_questions", question_id=question_id)["questions"] == [answered]
        after = agent.call("read")
        assert after["revision"] == original["revision"] and after["content_hash"] == original["content_hash"]
        for name, data in before.items():
            assert (project / name).read_bytes() == data
        pending = agent.call("ask_question", question="How much clearance?", expected_revision=0)
        prop = first(agent)
        agent.commit(0, agent.preview(0, prop, 0.125))
        stale = agent.call("read_questions", question_id=pending["question_id"])["questions"][0]
        assert stale["stale"] and stale["current_revision"] == 1
        with Client(project, questions_only=True) as editor:
            editor.initialize()
            # An old basis revision does not prevent a human answer.
            result = editor.call("answer_question", question_id=pending["question_id"], answer="10 meters")
            assert result["stale"] and result["status"] == "answered"
        cancelled = agent.call("ask_question", question="Optional decoration?", expected_revision=1)
        cancelled = agent.call("cancel_question", question_id=cancelled["question_id"])
        assert cancelled["status"] == "cancelled"
        assert agent.call("cancel_question", question_id=cancelled["question_id"]) == cancelled
        agent.call("answer_question", question_id=cancelled["question_id"], answer="Yes", error="question_closed")
        agent.call("read_questions", status="invalid", error=-32602)
        agent.call("read_questions", limit=201, error=-32602)
        agent.call("ask_question", question="Old basis", expected_revision=0, error="stale_revision")
    with Client(project) as reopened:
        state = reopened.initialize()
        page = reopened.call("read_questions", limit=1)
        assert page["total"] == 3 and page["has_more"] and page["next_offset"] == 1
        assert reopened.call("read_questions", question_id=question_id)["questions"][0]["answer"] == "Keep both clear"
        assert reopened.call("read_questions", status="pending")["total"] == 0
        assert state["revision"] == 1
        inbox = project / "questions.json"
        saved = inbox.read_bytes()
        inbox.write_text("[null]")
        reopened.call("read_questions", error="invalid_data")
        inbox.write_bytes(saved)
        assert reopened.call("read_questions")["total"] == 3


def main():
    check_questions()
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
        check_read_seam(server, server.call("read"), snapshot())
        assert server.verify(report) == report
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
        history = server.call("history", expected_revision=4)
        assert history["revision"] == 4 and history["total"] == 4
        rev2 = next(e for e in history["entries"] if e["revision"] == 2)
        assert rev2["undo_of"] is None and len(rev2["moves"]) == 1
        assert rev2["moves"][0]["object_id"] == prop["id"]
        assert rev2["moves"][0]["before"] == moved_prop["position"] and rev2["moves"][0]["after"] == second_prop["position"]
        rev4 = next(e for e in history["entries"] if e["revision"] == 4)
        assert rev4["undo_of"] == 1 and len(rev4["moves"]) == 1
        assert rev4["moves"][0]["before"] == moved_prop["position"] and rev4["moves"][0]["after"] == prop["position"]
        server.call("history", expected_revision=5, error="stale_revision")
        server.call("history", revision=-1, error=-32602)
        server.call("history", revision="0", error=-32602)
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
    check_missing_probe_sources(source)
    check_risk_fixture(source)
    check_missing_risk_sources(source)
    check_terrain_fixtures()
    assert Path(SOURCE).read_bytes() == source == (PROJECT / "source.sco").read_bytes()
    entries = json.loads(JOURNAL.read_bytes())["Entries"]
    assert [entry["UndoOf"] for entry in entries] == [None, None, 2, 1]

    # Redo re-applies the head undo's target commit as a new monotonic commit (ADR 0007).
    with Client(PROJECT) as server:
        server.initialize()
        redone = server.write("redo", 4)
        assert redone["revision"] == 5 and redone["content_hash"] == one["content_hash"]
        assert server.call("read_objects", object_ids=[prop["id"]], expected_revision=5)["objects"][0]["position"] == moved_prop["position"]
        server.write("redo", 5, error="invalid_operation")  # head is now a commit, nothing to redo.
        reverted = server.write("undo", 5)
        assert reverted["revision"] == 6 and reverted["content_hash"] == four["content_hash"]
        redone2 = server.write("redo", 6)
        assert redone2["revision"] == 7 and redone2["content_hash"] == one["content_hash"]
        # Savepoint create + resume (read-only candidate) through the real MCP seam.
        prop_now = server.call("read_objects", object_ids=[prop["id"]], expected_revision=7)["objects"][0]
        point = server.call("savepoint", session_id=server.owner, expected_revision=7,
                           object_id=prop["id"], position=prop_now["position"])
        assert point["savepoint_id"] and point["content_hash"] == server.call("read")["content_hash"]
        resumed = server.call("resume", expected_revision=7, savepoint_id=point["savepoint_id"])
        assert resumed["savepoint_id"] == point["savepoint_id"] and resumed["object_count"] == 624

    # Duplicate and delete through the real MCP seam, with structural export validation.
    with Client(PROJECT) as server:
        server.initialize()
        prop = server.call("read_objects", kind="Prop", limit=1)["objects"][0]
        before_count = server.call("read")["object_count"]
        dup = server.call("duplicate", session_id=server.owner, expected_revision=7,
                          object_id=prop["id"], position=prop["position"])
        assert dup["object_count"] == before_count + 1 and dup["object_id"] != prop["id"]
        assert len(server.call("read_objects", object_ids=[dup["object_id"]], expected_revision=8)["objects"]) == 1
        add_report = server.write("export", 8)
        assert add_report["revision"] == 8 and add_report["object_count"] == before_count + 1
        assert add_report["content_hash"] == dup["content_hash"] and add_report["gates"] == GATES
        assert add_report["validation"] == dup["validation"]
        assert server.verify(add_report) == add_report
        deleted = server.call("delete", session_id=server.owner, expected_revision=8,
                              object_id=dup["object_id"])
        assert deleted["revision"] == 9 and deleted["content_hash"] != dup["content_hash"]
        assert server.call("read")["object_count"] == before_count
        assert server.call("read_objects", object_ids=[dup["object_id"]], expected_revision=9)["objects"] == []
        delete_report = server.write("export", 9)
        assert delete_report["revision"] == 9 and delete_report["object_count"] == before_count
        assert delete_report["content_hash"] == deleted["content_hash"] and delete_report["gates"] == GATES
        assert delete_report["validation"] == deleted["validation"]
        assert server.verify(delete_report) == delete_report
        structural_export = {
            "afterAdd": {"revision": add_report["revision"], "object_count": add_report["object_count"],
                         "validation": add_report["validation"], "gates": add_report["gates"],
                         "verified": True},
            "afterDelete": {"revision": delete_report["revision"], "object_count": delete_report["object_count"],
                            "validation": delete_report["validation"], "gates": delete_report["gates"],
                            "verified": True},
        }

    with Client(PROJECT) as server:
        server.initialize()
        check_wave2_advisory_tools(server)
    # Terrain brush uses a fresh project to avoid savepoint residue from prior tests.
    brush_project = Path("terrain-brush-" + uuid.uuid4().hex[:8])
    with Client(brush_project, SOURCE) as server:
        scene = server.initialize()
        check_terrain_brush(server, scene, snapshot(), project_dir=brush_project)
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
        "structuralExport": structural_export,
        "verified": [
"stdio handshake and tool allowlist", "side-effect-free reads and previews",
            "session-free read seam, scene inspection and resource catalog",
            "terrain-code decoding and grid compatibility",
            "height probing with surface availability and missing-source reporting",
            "offline advisory risk report covering all nine documented finding codes",
            "bounded summary and stable filtered object pages", "revision-keyed collapsed deltas and undo",
            "bounded revision-keyed terrain pages with real elevation and surface layers",
            "missing and incompatible terrain diagnostics without fabricated geometry",
            "bounded revision-keyed BRF resource resolution and real mesh/texture reads with diagnostics",
            "bounded name, stable-ID-prefix, kind, EntryNo/MenuEntryNo and region filters with paging boundaries",
            "exclusive process owner", "session and preview ownership", "stale revision rejection",
            "interrupted journal publication", "persistent LIFO undo", "unknown-byte export block",
            "fresh staging and failed write cleanup", "disk parse, structure, hash and manifest failures",
            "same content at wrong revision or project", "non-Native gate exclusion",
            "object duplicate and delete with structural staging export and validation"
        ],
    }, indent=2))


READ_TOOLS = ["read", "inspect", "catalog", "decode_terrain", "probe", "risk_report"]


def dir_digest(directory, exclude=()):
    return {p.name: digest(p.read_bytes()) for p in directory.iterdir()
            if p.is_file() and p.name not in exclude}


def staging_paths(directory):
    return sorted(p.name for p in directory.glob("staging-*"))


def agreeing_code(width, height):
    """A documented six-word Terrain code whose decoded grid is width x height."""
    words = [100, 0x80000000 | 100, 50, (2 * (height - 1) << 10) | (2 * (width - 1)),
             (3 << 28) | 0x5078A0A, 4]
    return "0x" + "".join(f"{word:08x}" for word in reversed(words))


def check_read_only_set(server, scene, entry, preview_code, agree_code):
    """Assert the complete read-only tool set over one committed Native revision."""
    revision, content_hash = scene["revision"], scene["content_hash"]
    width, height = entry["terrain"]["width"], entry["terrain"]["height"]
    bounds = {"min_x": 0, "min_y": 0, "max_x": width - 1, "max_y": height - 1}
    ground_summary = {"width": width, "height": height, "layers": entry["terrain"]["layerCount"]}
    mesh_summary = {"vertices": entry["aiMesh"]["vertices"],
                    "edges": entry["aiMesh"]["edges"], "faces": entry["aiMesh"]["faces"]}

    state = server.call("read")
    assert state["revision"] == revision and state["content_hash"] == content_hash
    assert state["object_count"] == entry["missionObjectCount"]
    assert state["terrain"] == ground_summary and state["ai_mesh"] == mesh_summary
    objects = all_objects(server, revision)
    assert len(objects) == entry["missionObjectCount"]
    prop = next(obj for obj in objects if obj["kind"] == "Prop")

    inspected = server.call("inspect")
    assert inspected["revision"] == revision and inspected["content_hash"] == content_hash
    assert "session_id" not in inspected and inspected["object_count"] == len(objects)
    assert [(o["id"], o["kind"], o["position"]) for o in inspected["objects"]] == [
        (o["id"], o["kind"], o["position"]) for o in objects]
    detail = server.call("inspect", object_id=prop["id"])
    assert detail["object_count"] == len(objects) and len(detail["objects"]) == 1
    assert detail["objects"][0]["position"] == prop["position"]

    catalog = server.call("catalog")
    assert catalog["revision"] == revision and catalog["content_hash"] == content_hash
    assert catalog["advisory"] is True and catalog["modules"] == []
    assert catalog["module_source"]["available"] is False
    assert catalog["module_source"]["status"] == "missing_source"

    disagree = server.call("decode_terrain", code=preview_code)
    assert disagree["revision"] == revision and disagree["content_hash"] == content_hash
    assert disagree["compatibility"]["sco_ground_grid"] == ground_summary
    assert disagree["compatibility"]["grids_agree"] is False
    assert disagree["compatibility"]["step_agreement"] == "unverified"
    assert disagree["compatibility"]["preview_only"] is True and disagree["compatibility"]["reason"]
    agree = server.call("decode_terrain", code=agree_code)
    assert agree["revision"] == revision and agree["content_hash"] == content_hash
    assert agree["grid"]["samples_x"] == width and agree["grid"]["samples_y"] == height
    assert agree["compatibility"]["grids_agree"] is True
    assert agree["compatibility"]["preview_only"] is False

    ground = server.call("probe", x=10, y=20, surface="ground")
    assert ground["revision"] == revision and ground["content_hash"] == content_hash
    assert ground["surface"]["available"] is True and ground["surface"]["status"] == "ok"
    assert ground["surface"]["preview_only"] is False and ground["surface"]["estimated"] is False
    assert ground["surface"]["source"] == "sco_ground_elevation" and ground["surface"]["bounds"] == bounds
    assert isinstance(ground["surface"]["height"], (int, float))

    preview = server.call("probe", x=10, y=20, surface="ground", code=preview_code)
    assert preview["revision"] == revision and preview["content_hash"] == content_hash
    assert preview["preview_only"] is True and preview["surface"]["available"] is False
    assert preview["surface"]["preview_only"] is True and preview["surface"]["status"] == "preview_only"
    assert "height" not in preview["surface"] and preview["surface"]["reason"]
    assert preview["terrain_code_compatibility"]["grids_agree"] is False

    out_of_range = server.call("probe", x=width + 10, y=0, surface="ground")
    assert out_of_range["surface"]["available"] is False
    assert out_of_range["surface"]["status"] == "out_of_range" and "height" not in out_of_range["surface"]

    water = server.call("probe", x=10, y=20, surface="water")
    assert water["surface"]["available"] is True and water["surface"]["estimated"] is True
    assert water["surface"]["status"] == "estimated" and water["surface"]["height"] == -0.30

    nav = server.call("probe", x=10, y=20, surface="nav")
    assert nav["surface"]["kind"] == "nav"
    if entry["aiMesh"]["faces"] == 0:
        assert nav["surface"]["available"] is False and nav["surface"]["status"] == "no_face"
        assert "height" not in nav["surface"]
    else:
        assert nav["surface"]["status"] in ("ok", "multiple_faces", "no_face")
        assert ("height" in nav["surface"]) == nav["surface"]["available"]

    model = server.call("probe", x=10, y=20, surface="model")
    assert model["surface"]["available"] is False and model["surface"]["status"] == "missing_bounds"
    assert model["surface"]["missing_source"] == "brf_model_bounds"
    assert "height" not in model["surface"] and model["surface"]["reason"]

    report = server.call("risk_report")
    assert report["revision"] == revision and report["content_hash"] == content_hash
    assert report["advisory"] is True and report["preview_only"] is False
    assert report["finding_codes"] == RISK_CODES
    assert report["sources"]["ground"]["available"] is True
    assert report["sources"]["ground"]["bounds"] == bounds
    assert report["sources"]["water"]["available"] is True and report["sources"]["water"]["estimated"] is True
    assert report["sources"]["model"]["available"] is False
    assert report["sources"]["model"]["status"] == "missing_bounds" and "height" not in report["sources"]["model"]
    assert report["sources"]["bounds"]["status"] == "ok"
    assert report["sources"]["bounds"]["source"] in {
        "union_sco_ground_elevation_sco_ai_mesh_bounds", "sco_ground_elevation", "sco_ai_mesh_bounds"
    }
    report_bounds = report["sources"]["bounds"]["bounds"]
    assert report_bounds["min_x"] <= bounds["min_x"] and report_bounds["min_y"] <= bounds["min_y"]
    assert report_bounds["max_x"] >= bounds["max_x"] and report_bounds["max_y"] >= bounds["max_y"]
    if entry["aiMesh"]["vertices"] == 0:
        assert report["sources"]["bounds"]["source"] == "sco_ground_elevation"
        assert report_bounds == bounds
    assert report["summary"]["missing_bounds"] == len(objects)
    ids = {obj["id"] for obj in objects}
    assert report["confirmed_intersections"] == [f for f in report["findings"] if f["code"] == "overlap"]
    assert report["suspected_intersections"] == [f for f in report["findings"] if f["code"] == "possible_overlap"]
    for finding in report["findings"]:
        assert finding["revision"] == revision and finding["content_hash"] == content_hash
        assert finding["object_id"] in ids and finding["code"] in RISK_CODES and finding["advisory"] is True
    assert report["summary"]["total"] == len(report["findings"])
    assert sum(report["summary"][code] for code in RISK_CODES) == len(report["findings"])
    for code in RISK_CODES:
        assert report["summary"][code] == sum(1 for f in report["findings"] if f["code"] == code)

    preview_report = server.call("risk_report", code=preview_code)
    assert preview_report["revision"] == revision and preview_report["content_hash"] == content_hash
    assert preview_report["preview_only"] is True
    assert preview_report["sources"]["ground"]["available"] is False
    assert preview_report["sources"]["ground"]["status"] == "preview_only"
    assert "height" not in preview_report["sources"]["ground"]
    assert preview_report["summary"]["steep"] == 0 and preview_report["summary"]["underwater"] == 0
    assert preview_report["summary"]["missing_bounds"] == len(objects)
    return {
        "surfaceAvailability": {kind: {key: report["sources"][kind][key]
                                       for key in ("available", "status", "preview_only", "estimated", "missing_source")}
                                for kind in SURFACES},
        "previewOnly": {"code": preview_code, "grids_agree": disagree["compatibility"]["grids_agree"],
                        "preview_only": preview["preview_only"], "status": preview["surface"]["status"]},
        "findingSummary": report["summary"],
    }


def check_read_tamper_negatives(server, scene, preview_code):
    """Mismatched revisions, invalid codes and malformed arguments for every read tool."""
    revision = scene["revision"]
    for name, args in (
        ("inspect", {}), ("catalog", {}),
        ("decode_terrain", {"code": preview_code}),
        ("probe", {"x": 10, "y": 20, "surface": "ground"}),
        ("risk_report", {}),
    ):
        result = server.call(name, expected_revision=revision + 1, error="stale_revision", **args)
        assert result["actual_revision"] == revision and result["expected_revision"] == revision + 1

    unknown_cases = [
        ("read", {"path": "../outside"}), ("inspect", {"unknown": 1}),
        ("catalog", {"destination": "/tmp/outside"}), ("decode_terrain", {"code": preview_code, "path": "../outside"}),
        ("probe", {"x": 10, "y": 20, "surface": "ground", "unknown": 1}),
        ("risk_report", {"path": "../outside"}),
    ]
    for name, args in unknown_cases:
        server.call(name, error=-32602, **args)
    server.call("inspect", object_id="../outside", error=-32602)
    server.call("probe", x=10, y=20, surface="model", near_z=0.5, error=-32602)
    server.call("probe", x=10, y=20, surface="ground", code="../outside", error="invalid_terrain_code")
    for index, (name, args) in enumerate(unknown_cases):
        body = json.dumps(args)[1:-1]
        server.line('{"jsonrpc":"2.0","id":"native-dup-' + str(index) + '","method":"tools/call",'
                    '"params":{"name":"' + name + '","arguments":{' + body + ',' + body + '}}}')
        assert server.receive("native-dup-" + str(index))["error"]["code"] == -32602

    invalid_code = "0x00000001300389800003a4ea000058340000637a0000399g"
    unsupported_code = "0x00000004f5078a0ac00320c8000000328000006400000064"
    for name, args in (
        ("decode_terrain", {"code": invalid_code}),
        ("probe", {"x": 10, "y": 20, "surface": "ground", "code": invalid_code}),
        ("risk_report", {"code": invalid_code}),
    ):
        assert server.call(name, error="invalid_terrain_code", **args) == {"code": "invalid_terrain_code"}
    for name, args in (
        ("decode_terrain", {"code": unsupported_code}),
        ("probe", {"x": 10, "y": 20, "surface": "ground", "code": unsupported_code}),
        ("risk_report", {"code": unsupported_code}),
    ):
        assert server.call(name, error="unsupported_terrain_code", **args) == {"code": "unsupported_terrain_code"}
    return {"staleExpectedRevision": "stale_revision", "malformedArguments": "-32602",
            "invalidTerrainCode": "invalid_terrain_code", "unsupportedTerrainCode": "unsupported_terrain_code"}


def check_native_missing_sources(source, entry, preview_code, scope):
    """Truncated SCOs never substitute ground heights or zero bounds."""
    ai, _ = sco_sections(source)
    assert ai is not None
    no_terrain = Path(scope + "-missing-terrain.sco")
    no_terrain.write_bytes(source[:ai[2]])
    with Client(Path(scope + "-missing-terrain"), no_terrain) as server:
        scene = server.initialize()
        assert scene["revision"] == 0 and SHA256_PATTERN.match(scene["content_hash"])
        ground = server.call("probe", x=10, y=20, surface="ground")
        assert ground["surface"]["available"] is False and ground["surface"]["status"] == "missing_source"
        assert ground["surface"]["missing_source"] == "terrain_section" and "height" not in ground["surface"]
        report = server.call("risk_report")
        assert report["sources"]["ground"]["available"] is False
        assert report["sources"]["ground"]["status"] == "missing_source" and "height" not in report["sources"]["ground"]
        assert report["summary"]["steep"] == 0 and report["summary"]["underwater"] == 0
        assert report["sources"]["model"]["status"] == "missing_bounds"
        if entry["aiMesh"]["vertices"] > 0:
            assert report["sources"]["bounds"]["status"] == "ok"
            assert report["sources"]["bounds"]["bounds"]["max_x"] > 0
        else:
            assert report["sources"]["bounds"]["status"] == "missing_source"
            assert "bounds" not in report["sources"]["bounds"]
        with_code = server.call("risk_report", code=preview_code)
        assert with_code["sources"]["ground"]["status"] == "missing_source"
        assert with_code["terrain_code_compatibility"]["step_agreement"] == "missing_ground_grid"

    _, version, count = struct.unpack_from("<III", source)
    assert version == 4
    offset = 12
    for _ in range(count):
        offset += 84 + struct.unpack_from("<I", source, offset + 60)[0]
    no_sections = Path(scope + "-missing-all.sco")
    no_sections.write_bytes(source[:offset])
    with Client(Path(scope + "-missing-all"), no_sections) as server:
        server.initialize()
        report = server.call("risk_report")
        assert report["sources"]["ground"]["status"] == "missing_source"
        assert report["sources"]["nav"]["available"] is False
        assert report["sources"]["nav"]["status"] == "missing_source"
        assert report["sources"]["nav"]["missing_source"] == "sco_ai_mesh"
        assert "height" not in report["sources"]["nav"]
        assert report["sources"]["bounds"]["status"] == "missing_source"
        assert "bounds" not in report["sources"]["bounds"]
        nav = server.call("probe", x=10, y=20, surface="nav")
        assert nav["surface"]["available"] is False and nav["surface"]["status"] == "missing_source"
        assert "height" not in nav["surface"]
    return {"model": "missing_bounds", "catalog": "missing_source",
            "truncatedTerrain": "missing_source", "truncatedAllBounds": "missing_source"}


def native_read_replay(dll, sceneobj, baseline_path):
    """Replay the complete read-only tool set over all 20 native multiplayer scenes."""
    baseline_bytes = Path(baseline_path).read_bytes()
    baseline = json.loads(baseline_bytes)
    assert baseline["schemaVersion"] == 1 and baseline["format"] == "warband-sco-batch"
    assert len(baseline["scenes"]) == 20
    assert baseline["summary"] == {"total": 20, "passed": 20, "failed": 0, "byteIdentical": 20}
    records = []
    base = Path("native-read-replay")
    base.mkdir(exist_ok=True)

    for entry in baseline["scenes"]:
        name = entry["fileName"]
        source_path = Path(sceneobj) / name
        source = source_path.read_bytes()
        assert digest(source) == entry["sha256"] == entry["outputSha256"]
        width, height = entry["terrain"]["width"], entry["terrain"]["height"]
        preview_code = NATIVE_CODE if (width, height) != (79, 78) else COMPATIBLE_CODE
        agree_code = agreeing_code(width, height)
        project = base / name[:-4]
        gates = {"G1": "PASS" if entry["sha256"] == SOURCE_HASH else "NOT VERIFIED",
                 "G2": "NOT VERIFIED", "G3": "NOT VERIFIED", "G4": "NOT VERIFIED", "G5": "NOT VERIFIED"}

        with Client(project, source_path) as server:
            scene = server.initialize()
            assert scene["revision"] == 0 and SHA256_PATTERN.match(scene["content_hash"])
            before = dir_digest(project)
            assert staging_paths(project) == []
            observed = check_read_only_set(server, scene, entry, preview_code, agree_code)
            tamper = check_read_tamper_negatives(server, scene, preview_code)
            assert dir_digest(project) == before and staging_paths(project) == []

            report = server.write("export", 0)
            assert report["revision"] == 0 and report["content_hash"] == scene["content_hash"]
            assert report["gates"] == gates
            assert report["staged_sha256"] == entry["sha256"] == entry["outputSha256"]
            assert report["object_count"] == entry["missionObjectCount"]
            assert report["terrain"] == {"width": width, "height": height, "layers": entry["terrain"]["layerCount"]}
            assert report["ai_mesh"] == {"vertices": entry["aiMesh"]["vertices"],
                                        "edges": entry["aiMesh"]["edges"], "faces": entry["aiMesh"]["faces"]}
            assert server.verify(report) == report
            staged = project / ("staging-" + str(uuid.UUID(report["run_id"])))
            staged_before = dir_digest(staged)
            staged_names = staging_paths(project)
            assert staged.is_dir() and staged_names == [staged.name]
            assert digest((staged / report["artifact"]).read_bytes()) == entry["sha256"]

            assert check_read_only_set(server, scene, entry, preview_code, agree_code) == observed
            assert check_read_tamper_negatives(server, scene, preview_code) == tamper
            assert dir_digest(staged) == staged_before and staging_paths(project) == staged_names

            # A stale read after a real commit must still reject the old revision explicitly.
            moved = server.commit(0, server.preview(0, first(server), 0.125))
            assert moved["revision"] == 1 and moved["content_hash"] != entry["sha256"]
            assert server.call("read")["revision"] == 1
            for call_name, args in (
                ("inspect", {}), ("catalog", {}),
                ("decode_terrain", {"code": preview_code}),
                ("probe", {"x": 10, "y": 20, "surface": "ground"}),
                ("risk_report", {}),
            ):
                assert server.call(call_name, expected_revision=0, error="stale_revision", **args)[
                    "actual_revision"] == 1
            assert server.write("export", 0, error="stale_revision")["actual_revision"] == 1
            assert dir_digest(staged) == staged_before and staging_paths(project) == staged_names
            tamper["staleAfterCommit"] = "stale_revision"

            # Tampering with the committed project data must yield an explicit invalid outcome.
            (project / "journal.json").write_bytes(b'{"Entries":')
            assert server.call("read", error="invalid_data") == {"code": "invalid_data"}
            assert server.call("risk_report", error="invalid_data") == {"code": "invalid_data"}
            tamper["corruptJournal"] = "invalid_data"

        corrupted = Path(name[:-4] + "-corrupt.sco")
        corrupted.write_bytes(source[:12])
        unavailable(base / (name[:-4] + "-corrupt-truncated"), corrupted)
        corrupted.write_bytes(bytes([source[0] ^ 1]) + source[1:])
        unavailable(base / (name[:-4] + "-corrupt-header"), corrupted)
        tamper["corruptImport"] = "unavailable"

        missing = check_native_missing_sources(source, entry, preview_code, name[:-4])
        records.append({
            "fileName": name,
            "revision": 0,
            "contentHash": scene["content_hash"],
            "baselineSha256": entry["sha256"],
            "byteIdentical": True,
            "stagedSha256": entry["sha256"],
            "gates": gates,
            "surfaceAvailability": observed["surfaceAvailability"],
            "previewOnly": observed["previewOnly"],
            "missingSource": missing,
            "findingCodes": RISK_CODES,
            "findingSummary": observed["findingSummary"],
            "tamperNegative": tamper,
        })

    print(json.dumps({
        "schemaVersion": 1,
        "issue": 28,
        "command": "bash tools/sco/sco_batch_roundtrip.sh",
        "selection": {"pattern": "scn_multi_scene_*.sco", "sceneCount": 20},
        "baseline": {
            "file": "docs/evidence/sco-native-multiplayer-batch.json",
            "sha256": digest(baseline_bytes),
        },
        "readTools": READ_TOOLS,
        "summary": {
            "sceneCount": len(records),
            "byteIdentical": sum(1 for r in records if r["byteIdentical"]),
            "stagedByteIdentical": sum(1 for r in records if r["stagedSha256"] == r["baselineSha256"]),
            "gatesUnchanged": True,
            "tamperNegativeChecked": True,
        },
        "scenes": records,
    }, indent=2))


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[4] == "--read-replay":
        native_read_replay(DLL, Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        main()
