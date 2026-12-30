#!/usr/bin/env python3
"""Verify the production coordinate mapping against the Godot engine golden sample.

Runs a headless Godot script that builds Node3D transforms from the committed
golden sample through the single coordinate mapping module, independently
recomputes expected values from native data, writes replayable evidence, and
rejects tampered golden or evidence inputs.
"""
import argparse
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_GOLDEN = REPO / "tools" / "godot-map" / "golden" / "coordinate_mapping_golden.json"
DEFAULT_EVIDENCE = REPO / "docs" / "evidence" / "m1-coordinate-mapping.json"
PROJECT_DIR = REPO / "tools" / "godot-map" / "project"
DEFAULT_GODOT = os.environ.get(
    "GMBT_GODOT",
    str(Path.home() / ".cache" / "godotmbtoolset" / "spike-451" / "engine" /
        "Godot_v4.5.1-stable_mono_linux_x86_64" / "Godot_v4.5.1-stable_mono_linux.x86_64"),
)
DEFAULT_SDK = os.environ.get(
    "GMBT_DOTNET_SDK",
    str(Path.home() / ".cache" / "godotmbtoolset" / "spike-451" / "sdk"),
)
TOLERANCE = 1e-4
GOLDEN_SCHEMA = "godotmb.coordinate_mapping_golden.v1"
EVIDENCE_SCHEMA = "godotmb.coordinate_mapping_evidence.v1"
EXPECTED_SOURCE_SHA256 = "75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f"


class VerificationError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise VerificationError(message)


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def expected_position(position):
    return [
        float(position["x"]) * 0.1,
        float(position["z"]) * 0.1,
        float(position["y"]) * 0.1,
    ]


def expected_basis(rotation, scale):
    m = [float(v) for v in rotation] if isinstance(rotation, list) and len(rotation) == 9 \
        else [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
    sx, sy, sz = [float(v) for v in scale] if isinstance(scale, list) and len(scale) == 3 \
        else [1.0, 1.0, 1.0]
    return [
        [m[0] * sx, m[6] * sx, m[3] * sx],
        [m[2] * sz, m[8] * sz, m[5] * sz],
        [m[1] * sy, m[7] * sy, m[4] * sy],
    ]


def expected_terrain_world(sample):
    return [
        float(sample["col"]) * 3.0 * 0.1,
        float(sample["elevation"]) * 0.1,
        float(sample["row"]) * 3.0 * 0.1,
    ]


def vectors_close(left, right, tolerance=TOLERANCE):
    return len(left) == len(right) and all(abs(float(a) - float(b)) <= tolerance for a, b in zip(left, right))


def matrix_close(left, right, tolerance=TOLERANCE):
    return len(left) == len(right) and all(vectors_close(a, b, tolerance) for a, b in zip(left, right))


def validate_golden(golden):
    require(isinstance(golden, dict), "golden sample is not an object")
    require(golden.get("schema") == GOLDEN_SCHEMA, f"golden schema mismatch: {golden.get('schema')}")
    source = golden.get("generated_from", {})
    require(isinstance(source, dict), "golden generated_from missing")
    require(source.get("scene") == "scn_multi_scene_1.sco", "golden scene is not the fixed Native sample")
    sha = str(source.get("source_sha256", ""))
    require(len(sha) == 64 and all(c in "0123456789abcdef" for c in sha), "golden source path hash missing")
    require(sha == EXPECTED_SOURCE_SHA256, "golden source SHA-256 does not match the fixed Native sample")
    params = golden.get("parameters", {})
    require(params.get("native_scale") == 0.1, "golden native_scale parameter mismatch")
    require(params.get("terrain_cell_step_native") == 3.0, "golden terrain step parameter mismatch")

    samples = golden.get("object_samples", [])
    require(isinstance(samples, list) and len(samples) >= 4, "golden object_samples insufficient")
    saw_identity = saw_rotation = saw_scale = False
    for index, sample in enumerate(samples):
        require(isinstance(sample, dict), f"object sample {index} is not an object")
        label = str(sample.get("label", ""))
        rotation = sample.get("rotation", [])
        scale = sample.get("scale", [])
        require(isinstance(rotation, list) and len(rotation) == 9, f"{label}: rotation must have 9 values")
        require(isinstance(scale, list) and len(scale) == 3, f"{label}: scale must have 3 values")
        exp_pos = expected_position(sample["native_position"])
        exp_basis = expected_basis(rotation, scale)
        require(vectors_close(exp_pos, sample.get("expected_godot_position", [])),
                f"{label}: golden expected position differs from independent expectation")
        require(matrix_close(exp_basis, sample.get("expected_godot_basis", [])),
                f"{label}: golden expected basis differs from independent expectation")
        is_identity = (all(abs(float(rotation[i]) - (1.0 if i in (0, 4, 8) else 0.0)) <= 1e-6 for i in range(9))
                       and all(abs(float(v) - 1.0) <= 1e-6 for v in scale))
        is_rotated = any(abs(float(rotation[i]) - (1.0 if i in (0, 4, 8) else 0.0)) > 1e-6 for i in range(9))
        is_scaled = any(abs(float(v) - 1.0) > 1e-6 for v in scale)
        saw_identity = saw_identity or is_identity
        saw_rotation = saw_rotation or is_rotated
        if not sample.get("synthetic", False):
            saw_scale = saw_scale or is_scaled

    terrain = golden.get("terrain_samples", [])
    require(isinstance(terrain, list) and len(terrain) >= 2, "golden terrain_samples insufficient")
    for sample in terrain:
        require(isinstance(sample, dict), "terrain sample is not an object")
        require(int(sample.get("col", -1)) >= 0 and int(sample.get("row", -1)) >= 0,
                "terrain sample col/row invalid")
        require(vectors_close(expected_terrain_world(sample), sample.get("expected_world", [])),
                f"terrain cell {sample.get('cell_index')} golden expected world mismatch")
    require(saw_identity, "golden sample lacks identity rotation/unit scale coverage")
    require(saw_rotation, "golden sample lacks nontrivial rotation coverage")
    require(saw_scale, "golden sample lacks non-unit scale coverage")


def run_godot(godot, sdk, golden_path):
    environment = os.environ.copy()
    environment.update({
        "DOTNET_ROOT": str(sdk),
        "PATH": str(sdk) + os.pathsep + environment.get("PATH", ""),
        "DOTNET_NOLOGO": "1",
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
    })
    command = [
        str(godot), "--headless", "--path", str(PROJECT_DIR),
        "--script", "res://coordinate_golden_test.gd",
        "--", f"--golden={Path(golden_path).resolve()}",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=90, env=environment)
    except subprocess.TimeoutExpired as error:
        raise VerificationError(f"Godot coordinate golden test timed out: {error}")
    combined = (result.stdout or "") + (result.stderr or "")
    require(result.returncode == 0, f"Godot coordinate golden test exited {result.returncode}: {combined[-1200:]}")
    require("SCRIPT ERROR" not in combined and "Parse Error" not in combined,
            f"Godot coordinate golden test reported script errors: {combined[-1200:]}")
    lines = [line for line in result.stdout.splitlines() if line.startswith("COORD_GOLDEN_JSON=")]
    require(len(lines) == 1, f"Godot coordinate golden marker missing or duplicated: {result.stdout[-800:]}")
    try:
        return json.loads(lines[0][len("COORD_GOLDEN_JSON="):])
    except json.JSONDecodeError as error:
        raise VerificationError(f"Godot coordinate golden marker is not valid JSON: {error}")


def compare_engine_output(golden, engine):
    require(isinstance(engine, dict), "engine output is not an object")
    require(bool(str(engine.get("godot_version", ""))), "engine output lacks Godot version")
    samples = golden["object_samples"]
    measured_objects = engine.get("objects", [])
    require(len(measured_objects) == len(samples),
            f"engine object sample count mismatch: {len(measured_objects)} vs {len(samples)}")
    for sample, measured in zip(samples, measured_objects):
        label = str(sample["label"])
        require(measured.get("label") == label, f"engine sample label mismatch: {measured.get('label')} vs {label}")
        require(measured.get("object_id") == sample["object_id"],
                f"{label}: engine sample object_id mismatch")
        require(vectors_close(measured.get("position", []), sample["expected_godot_position"]),
                f"{label}: engine position differs from golden: {measured.get('position')} vs {sample['expected_godot_position']}")
        require(matrix_close(measured.get("basis", []), sample["expected_godot_basis"]),
                f"{label}: engine basis differs from golden")
    terrain = golden["terrain_samples"]
    measured_terrain = engine.get("terrain", [])
    require(len(measured_terrain) == len(terrain),
            f"engine terrain sample count mismatch: {len(measured_terrain)} vs {len(terrain)}")
    for sample, measured in zip(terrain, measured_terrain):
        require(int(measured.get("cell_index", -1)) == int(sample["cell_index"]),
                "engine terrain cell index mismatch")
        require(vectors_close(measured.get("position", []), sample["expected_world"]),
                f"terrain cell {sample['cell_index']}: engine position differs from golden")


def build_evidence(golden, golden_path, engine):
    return {
        "schema": EVIDENCE_SCHEMA,
        "golden_sample": {
            "path": str(Path(golden_path).resolve().relative_to(REPO)) if Path(golden_path).resolve().is_relative_to(REPO) else str(golden_path),
            "sha256": sha256_file(golden_path),
            "schema": golden["schema"],
            "source": golden["generated_from"],
        },
        "godot_version": engine["godot_version"],
        "engine": "Godot headless SceneTree, Node3D global transforms through coordinate_mapping.gd",
        "tolerance": TOLERANCE,
        "checked_object_samples": len(golden["object_samples"]),
        "checked_terrain_samples": len(golden["terrain_samples"]),
        "objects": engine["objects"],
        "terrain": engine["terrain"],
        "status": "PASS",
        "boundary": "Verifies the documented native-to-Godot mapping arithmetic in the Godot runtime against a recorded Native golden sample; it does not by itself claim in-game Warband axis/height semantics.",
    }


def validate_evidence(evidence, golden):
    require(isinstance(evidence, dict), "evidence is not an object")
    require(evidence.get("schema") == EVIDENCE_SCHEMA, f"evidence schema mismatch: {evidence.get('schema')}")
    require(evidence.get("status") == "PASS", "evidence status is not PASS")
    require(evidence.get("checked_object_samples") == len(golden["object_samples"]),
            "evidence object sample count mismatch")
    require(evidence.get("checked_terrain_samples") == len(golden["terrain_samples"]),
            "evidence terrain sample count mismatch")
    golden_ref = evidence.get("golden_sample", {})
    require(golden_ref.get("schema") == GOLDEN_SCHEMA, "evidence golden schema mismatch")
    require(golden_ref.get("source") == golden["generated_from"], "evidence golden source mismatch")
    compare_engine_output(golden, {
        "godot_version": evidence.get("godot_version", ""),
        "objects": evidence.get("objects", []),
        "terrain": evidence.get("terrain", []),
    })
    require(bool(str(evidence.get("engine", ""))), "evidence engine description missing")


def verify(golden_path, godot, sdk, evidence_path, write_evidence=True):
    golden_path = Path(golden_path)
    require(golden_path.is_file(), f"golden sample missing: {golden_path}")
    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    validate_golden(golden)

    # Tamper-negative: shifting one expected position must be rejected.
    tampered = copy.deepcopy(golden)
    tampered["object_samples"][0]["expected_godot_position"][0] += 1.0
    try:
        validate_golden(tampered)
        raise VerificationError("tampered golden sample was accepted")
    except VerificationError as error:
        if str(error) == "tampered golden sample was accepted":
            raise
    # Tamper-negative: a corrupted source hash must be rejected.
    tampered_hash = copy.deepcopy(golden)
    tampered_hash["generated_from"]["source_sha256"] = "0" * 64
    try:
        validate_golden(tampered_hash)
        raise VerificationError("tampered golden source hash was accepted")
    except VerificationError as error:
        if str(error) == "tampered golden source hash was accepted":
            raise

    engine = run_godot(godot, sdk, golden_path)
    compare_engine_output(golden, engine)
    evidence = build_evidence(golden, golden_path, engine)
    validate_evidence(evidence, golden)

    # Tamper-negative: altered evidence measurement must be rejected.
    tampered_evidence = copy.deepcopy(evidence)
    tampered_evidence["objects"][0]["position"][1] += 0.5
    try:
        validate_evidence(tampered_evidence, golden)
        raise VerificationError("tampered evidence was accepted")
    except VerificationError as error:
        if str(error) == "tampered evidence was accepted":
            raise

    if write_evidence:
        evidence_path = Path(evidence_path)
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        evidence_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        replay(evidence_path, golden_path)
    return evidence


def replay(evidence_path, golden_path):
    golden_path = Path(golden_path)
    evidence_path = Path(evidence_path)
    require(golden_path.is_file(), f"golden sample missing: {golden_path}")
    require(evidence_path.is_file(), f"evidence missing: {evidence_path}")
    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    validate_golden(golden)
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    golden_ref = evidence.get("golden_sample", {}) if isinstance(evidence, dict) else {}
    expected_sha = sha256_file(golden_path)
    require(golden_ref.get("sha256") == expected_sha,
            "evidence golden sample hash does not match committed golden sample")
    validate_evidence(evidence, golden)
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--golden", default=str(DEFAULT_GOLDEN))
    parser.add_argument("--evidence", default=str(DEFAULT_EVIDENCE))
    parser.add_argument("--godot", default=DEFAULT_GODOT)
    parser.add_argument("--sdk", default=DEFAULT_SDK)
    parser.add_argument("--replay", metavar="EVIDENCE", help="Replay an existing evidence file without running Godot")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args()
    try:
        if args.replay:
            replay(args.replay, args.golden)
            print(f"COORD REPLAY PASS: {args.replay}")
        else:
            evidence = verify(args.golden, args.godot, args.sdk, args.evidence, not args.no_write)
            print(f"COORD GOLDEN PASS: {evidence['checked_object_samples']} objects, "
                  f"{evidence['checked_terrain_samples']} terrain samples; tamper cases rejected")
            if not args.no_write:
                print(f"evidence: {args.evidence}")
        return 0
    except VerificationError as error:
        print(f"COORD GOLDEN FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())