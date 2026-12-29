"""Native end-to-end checks. Print only deterministic observations, never paths or scene records."""

import hashlib
import json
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


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot():
    return {p.name: (p.stat().st_mtime_ns, digest(p.read_bytes())) for p in PROJECT.iterdir() if p.is_file()}


def first(scene, kind="Prop"):
    return next(obj for obj in scene["objects"] if obj["kind"] == kind)


NATIVE_CODE = "0x00000001300389800003a4ea000058340000637a0000399b"
COMPATIBLE_CODE = "0x0000000435078a0ac00320c8000000328000006400000064"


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
    read = server.call("read")
    inspect = server.call("inspect")
    assert inspect["revision"] == scene["revision"] and inspect["content_hash"] == scene["content_hash"]
    assert "session_id" not in inspect and inspect["object_count"] == len(scene["objects"])
    assert [(o["id"], o["kind"], o["position"]) for o in inspect["objects"]] == [
        (o["id"], o["kind"], o["position"]) for o in read["objects"]
    ]
    detail = server.call("inspect", object_id=first(scene)["id"])
    assert detail["object_count"] == len(scene["objects"]) and len(detail["objects"]) == 1
    assert detail["objects"][0]["id"] == first(scene)["id"] and detail["objects"][0]["kind"] == "Prop"
    assert detail["objects"][0]["position"] == first(scene)["position"]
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
                '"params":{"name":"inspect","arguments":{"object_id":"' + str(first(scene)["id"]) +
                '","object_id":"' + str(first(scene)["id"]) + '"}}}')
    assert server.receive("dup-inspect")["error"]["code"] == -32602
    assert server.call("inspect", object_id=str(uuid.uuid4()), error="unknown_object") == {"code": "unknown_object"}
    assert server.call("inspect", expected_revision=scene["revision"] + 1, error="stale_revision")["actual_revision"] == scene["revision"]
    assert server.call("catalog", expected_revision=scene["revision"] + 1, error="stale_revision")["actual_revision"] == scene["revision"]
    assert server.call("inspect", expected_revision=scene["revision"])["content_hash"] == scene["content_hash"]
    assert server.call("catalog", expected_revision=scene["revision"])["content_hash"] == scene["content_hash"]
    check_terrain_code(server, scene, before)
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
    server.call("read", path="outside", error=-32602)
    server.call("preview", object_id=first(scene)["id"], position=first(scene)["position"], error=-32602)
    server.call("validate", expected_revision=0, run_id="../outside", error=-32602)
    server.write("export", 0, path="../outside", error=-32602)
    server.write("export", 0, destination="/input/scene.sco", error=-32602)
    server.write("export", -1, error=-32602)
    server.write("export", 0.5, error=-32602)
    server.line('{"jsonrpc":"2.0","id":0,"method":"tools/call","params":{"name":"validate",'
                '"arguments":{"expected_revision":0,"expected_revision":1}}}')
    assert server.receive(0)["error"]["code"] == -32602
    return scene


def interrupt_commit():
    with Client(PROJECT, SOURCE) as server:
        scene = checked_protocol(server)
        before = snapshot()
        check_read_seam(server, scene, before)
        assert scene["revision"] == 0 and len(scene["objects"]) == 624
        assert len({uuid.UUID(obj["id"]) for obj in scene["objects"]}) == 624
        assert server.call("read") == scene
        prop = first(scene)
        foreign = str(uuid.uuid4())
        server.preview(0, prop, 1, session_id=foreign, error="not_owner")
        server.call("preview", expected_revision=0, object_id=prop["id"], position=prop["position"], error=-32602)
        server.call("preview", session_id=server.owner, object_id=prop["id"], position=prop["position"], error=-32602)
        server.preview(1, prop, 1, error="stale_revision")
        server.preview(0, first(scene, "Entry"), 1, error="invalid_operation")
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
        return scene, preview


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
        preview = server.preview(0, first(scene), 1)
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
        same = server.commit(0, server.preview(0, first(scene), 0.125))
        assert same["content_hash"] == report["content_hash"] and same["revision"] == report["revision"]
        run = run_path(report)
        shutil.copytree(run, other / run.name)
        server.verify(report, error="invalid_data")


def main():
    source = Path(SOURCE).read_bytes()
    assert digest(source) == SOURCE_HASH
    original, abandoned = interrupt_commit()
    with Client(PROJECT, restore_signals=False) as server:
        scene = server.initialize()
        assert scene["session_id"] != original["session_id"]
        assert {**scene, "session_id": original["session_id"]} == original
        prop = first(scene)
        server.preview(0, prop, 1, session_id=original["session_id"], error="not_owner")
        server.commit(0, abandoned, session_id=original["session_id"], error="not_owner")
        server.commit(0, abandoned, error="unknown_preview")
        one = server.commit(0, server.preview(0, prop, 0.125))
        assert one["revision"] == 1 and one["content_hash"] == abandoned["content_hash"]
        assert first(server.call("read"))["position"] == abandoned["position"]
        assert one["validation"] == {"ai_mesh_stale": True, "unknown_bytes_at_risk": False, "can_export": True}
        assert server.call("validate", expected_revision=1) == one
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
        two = server.commit(1, next_preview)
        assert two["revision"] == 2 and two["content_hash"] == next_preview["content_hash"]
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
        assert reopened["content_hash"] == two["content_hash"] and first(reopened)["id"] == prop["id"]
        three = server.write("undo", 2)
        assert three["revision"] == 3 and three["content_hash"] == one["content_hash"]
        # Even identical SCO bytes cannot make a revision 1 manifest valid at revision 3.
        server.call("validate", expected_revision=3, run_id=report["run_id"], error="invalid_data")
        check_export(server, three, moved)
        four = server.write("undo", 3)
        assert four["revision"] == 4 and four["content_hash"] == original["content_hash"]
        server.write("undo", 4, error="invalid_operation")
        assert server.call("read")["objects"] == original["objects"]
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
        "verified": [
            "stdio handshake and tool allowlist", "side-effect-free reads and previews",
            "session-free read seam, scene inspection and resource catalog",
            "terrain-code decoding and grid compatibility",
            "exclusive process owner", "session and preview ownership", "stale revision rejection",
            "interrupted journal publication", "persistent LIFO undo", "unknown-byte export block",
            "fresh staging and failed write cleanup", "disk parse, structure, hash and manifest failures",
            "same content at wrong revision or project", "non-Native gate exclusion"
        ],
    }, indent=2))


if __name__ == "__main__":
    main()
