#!/usr/bin/env python3
"""D1+D2: IvanMurzak adapter verification.

Generates a MapCore snapshot, loads it into a Godot project with the IvanMurzak
addon, reads back transforms via Godot log output, and verifies the prototype
coordinate/rotation mapping against native data.

Usage: python3 tools/godot-map-adapter/adapter_verify.py
"""
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "tools" / "godot-map" / "backend.py"
ADAPTER_PROJECT = REPO / "tools" / "godot-map-adapter"
GODOT = os.environ.get(
    "GMBT_GODOT",
    str(Path.home() / ".cache/godotmbtoolset/spike-451/engine/"
        "Godot_v4.5.1-stable_mono_linux_x86_64/"
        "Godot_v4.5.1-stable_mono_linux.x86_64"),
)
SDK = os.environ.get(
    "GMBT_DOTNET_SDK",
    str(Path.home() / ".cache/godotmbtoolset/spike-451/sdk"),
)
MCP_DLL = REPO / ".temp" / "godot-map" / "mcp" / "Mcp.dll"
SOURCE_SCO = os.environ.get(
    "GMBT_SCENE",
    str(Path.home() / ".steam/steam/steamapps/common/MountBlade Warband/"
        "Modules/Native/SceneObj/scn_multi_scene_1.sco"),
)
NATIVE_SCALE = 0.1


def run_backend(args):
    env = os.environ.copy()
    env["DOTNET_ROOT"] = SDK
    env["PATH"] = f"{SDK}:{env.get('PATH', '')}"
    result = subprocess.run(
        [sys.executable, str(BACKEND), *args],
        capture_output=True, text=True, env=env, timeout=120,
    )
    if result.returncode != 0:
        print(f"backend failed: {result.stderr[:500]}", file=sys.stderr)
        sys.exit(1)
    return json.loads(result.stdout)


def extract_objects(snapshot):
    objects = []
    for obj in snapshot["objects"]:
        if obj.get("kind") != "Prop":
            continue
        pos = obj.get("position", {})
        rot = obj.get("rotation", [])
        scale = obj.get("scale", [1.0, 1.0, 1.0])
        objects.append({
            "id": obj["id"],
            "kind": "prop",
            "position": [pos.get("x", 0.0), pos.get("y", 0.0), pos.get("z", 0.0)],
            "rotation": rot if len(rot) == 9 else [1,0,0, 0,1,0, 0,0,1],
            "scale": scale if len(scale) == 3 else [1.0, 1.0, 1.0],
        })
    return objects


def expected_godot_position(nx, ny, nz):
    return (nx * NATIVE_SCALE, nz * NATIVE_SCALE, ny * NATIVE_SCALE)


def expected_godot_basis_rows(rot, scale):
    m = rot
    sx, sy, sz = scale
    r0 = (m[0]*sx, m[2]*sz, m[1]*sy)
    r1 = (m[6]*sx, m[8]*sz, m[7]*sy)
    r2 = (m[3]*sx, m[5]*sz, m[4]*sy)
    return [r0, r1, r2]


def verify():
    print("=== D1+D2: IvanMurzak adapter coordinate/rotation verification ===")

    with tempfile.TemporaryDirectory(prefix="adapter-verify-") as tmp:
        project = Path(tmp) / "project"
        input_path = Path(tmp) / "adapter-input.json"
        run_backend([
            "--project", str(project),
            "--mcp-dll", str(MCP_DLL),
            "--sdk", SDK,
            "--source", SOURCE_SCO,
            "init",
        ])
        print(f"[init] project created")

        result = run_backend([
            "--project", str(project),
            "--mcp-dll", str(MCP_DLL),
            "--sdk", SDK,
            "--source", SOURCE_SCO,
            "snapshot",
        ])
        snapshot = result["snapshot"]
        revision = snapshot["revision"]
        print(f"[snapshot] revision={revision} objects={snapshot['object_count']}")

        objects = extract_objects(snapshot)
        print(f"[extract] {len(objects)} props extracted")

        adapter_input = {
            "revision": revision,
            "objects": objects,
            "entries": [],
        }
        input_path = Path(tmp) / "adapter-input.json"
        input_path.write_text(json.dumps(adapter_input), encoding="utf-8")

        env = os.environ.copy()
        env["DOTNET_ROOT"] = SDK
        env["PATH"] = f"{SDK}:{env.get('PATH', '')}"
        env["DOTNET_CLI_HOME"] = str(Path.home() / ".cache/godotmbtoolset/spike-451/nuget")
        env["NUGET_PACKAGES"] = str(Path.home() / ".cache/godotmbtoolset/spike-451/nuget/packages")
        env.pop("DISPLAY", None)

        build_result = subprocess.run(
            ["dotnet", "build", str(ADAPTER_PROJECT / "GodotMapAdapter.csproj"),
             "-p:NuGetAudit=false"],
            env=env, capture_output=True, text=True, timeout=120,
        )
        if build_result.returncode != 0:
            print(f"[build] FAILED:\n{build_result.stderr[:1000]}")
            return False
        print("[build] C# assembly compiled")

        log_path = Path(tmp) / "godot.log"
        with open(log_path, "w") as log:
            godot_cmd = [
                GODOT,
                "--headless",
                "--path", str(ADAPTER_PROJECT),
                "--quit-after", "30",
                "--",
                f"--snapshot={input_path}",
            ]
            godot_proc = subprocess.run(
                godot_cmd, env=env, timeout=120,
                stdout=log, stderr=subprocess.STDOUT,
            )

        log_text = log_path.read_text(errors="replace")
        print(f"[godot] exit={godot_proc.returncode}")

        props_line = [l for l in log_text.splitlines() if l.startswith("ADAPTER props=")]
        if not props_line:
            print(f"[godot] LOG (first 2000 chars):\n{log_text[:2000]}")
            print("[FAIL] Godot did not report adapter props count")
            return False
        godot_prop_count = int(props_line[0].split("=")[1])
        print(f"[godot] props loaded: {godot_prop_count}")

        if godot_prop_count == 0:
            print(f"[godot] FULL LOG:\n{log_text[:3000]}")
            return False

        if godot_prop_count != len(objects):
            print(f"[FAIL] prop count mismatch: godot={godot_prop_count} expected={len(objects)}")
            return False

        sample_pattern = re.compile(
            r"ADAPTER_SAMPLE (\S+) pos=([\d.\-]+),([\d.\-]+),([\d.\-]+) "
            r"basis=([\d.\-]+),([\d.\-]+),([\d.\-]+)\|([\d.\-]+),([\d.\-]+),([\d.\-]+)\|"
            r"([\d.\-]+),([\d.\-]+),([\d.\-]+)"
        )

        samples = {}
        for line in log_text.splitlines():
            m = sample_pattern.match(line)
            if m:
                oid = m.group(1)
                pos = [float(m.group(i)) for i in range(2, 5)]
                basis = [
                    [float(m.group(i)) for i in range(5, 8)],
                    [float(m.group(i)) for i in range(8, 11)],
                    [float(m.group(i)) for i in range(11, 14)],
                ]
                samples[oid] = {"pos": pos, "basis": basis}

        print(f"[samples] {len(samples)} samples parsed from Godot log")

        if not samples:
            print("[FAIL] no ADAPTER_SAMPLE lines found")
            return False

        failures = []
        checked = 0
        for obj in objects:
            if obj["id"] not in samples:
                continue
            checked += 1
            nx, ny, nz = obj["position"]
            rot = obj["rotation"]
            scale = obj["scale"]

            exp_pos = expected_godot_position(nx, ny, nz)
            exp_basis = expected_godot_basis_rows(rot, scale)
            got = samples[obj["id"]]

            for i, (a, b) in enumerate(zip(got["pos"], exp_pos)):
                if abs(a - b) > 0.001:
                    failures.append(f"  {obj['id'][:8]} pos[{i}]: got={a:.4f} expected={b:.4f}")

            for ri in range(3):
                for ci in range(3):
                    if abs(got["basis"][ri][ci] - exp_basis[ri][ci]) > 0.001:
                        failures.append(
                            f"  {obj['id'][:8]} basis[{ri}][{ci}]: "
                            f"got={got['basis'][ri][ci]:.4f} expected={exp_basis[ri][ci]:.4f}")

        if failures:
            print(f"[FAIL] {len(failures)} mismatches out of {checked} samples:")
            for f in failures[:20]:
                print(f)
            return False

        print(f"[verify] {checked} props fully verified (position + basis within 0.001)")
        print("[PASS] D1: IvanMurzak adapter loads into Godot with MapCore snapshot")
        print("[PASS] D2: coordinate mapping (X→X, Y→Z, Z→Y + 0.1 scale) verified")
        print("[PASS] D2: rotation mapping (row-major SCO → Godot basis) verified")
        return True


if __name__ == "__main__":
    ok = verify()
    sys.exit(0 if ok else 1)
