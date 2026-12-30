#!/usr/bin/env python3
"""D1+D2 verification: run Godot adapter and check coordinate/rotation mapping."""
import json, os, re, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GODOT = os.environ.get("GMBT_GODOT",
    str(Path.home() / ".cache/godotmbtoolset/spike-451/engine/"
        "Godot_v4.5.1-stable_mono_linux_x86_64/"
        "Godot_v4.5.1-stable_mono_linux.x86_64"))
SDK = os.environ.get("GMBT_DOTNET_SDK",
    str(Path.home() / ".cache/godotmbtoolset/spike-451/sdk"))
INPUT = REPO / ".temp" / "adapter-debug" / "input.json"
NATIVE_SCALE = 0.1

def main():
    if not INPUT.exists():
        print(f"Input not found: {INPUT}")
        sys.exit(1)

    env = os.environ.copy()
    env["DOTNET_ROOT"] = SDK
    env["PATH"] = f"{SDK}:{env.get('PATH', '')}"
    env.pop("DISPLAY", None)

    r = subprocess.run(
        [GODOT, "--headless", "--path", str(REPO / "tools/godot-map-adapter"),
         "--quit-after", "30", "--", f"--snapshot={INPUT.resolve()}"],
        env=env, capture_output=True, text=True, timeout=120,
    )
    print(f"Godot exit: {r.returncode}")
    print(r.stdout[:500])

    sample_pattern = re.compile(
        r"ADAPTER_SAMPLE (\S+) pos=([\d.\-]+),([\d.\-]+),([\d.\-]+) "
        r"basis=([\d.\-]+),([\d.\-]+),([\d.\-]+)\|([\d.\-]+),([\d.\-]+),([\d.\-]+)\|"
        r"([\d.\-]+),([\d.\-]+),([\d.\-]+)")
    samples = {}
    for line in r.stdout.splitlines():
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

    print(f"Samples parsed: {len(samples)}")

    data = json.loads(INPUT.read_text())
    objs = data["objects"]
    failures = 0
    checked = 0
    for obj in objs:
        if obj["id"] not in samples:
            continue
        checked += 1
        nx, ny, nz = obj["position"]["x"], obj["position"]["y"], obj["position"]["z"]
        rot = obj["rotation"]
        scale = obj["scale"]
        exp_pos = (nx * NATIVE_SCALE, nz * NATIVE_SCALE, ny * NATIVE_SCALE)
        m = rot
        sx, sy, sz = scale
        exp_basis = [
            [m[0]*sx, m[2]*sz, m[1]*sy],
            [m[6]*sx, m[8]*sz, m[7]*sy],
            [m[3]*sx, m[5]*sz, m[4]*sy],
        ]
        got = samples[obj["id"]]
        for i, (a, b) in enumerate(zip(got["pos"], exp_pos)):
            if abs(a - b) > 0.001:
                print(f"  FAIL {obj['id'][:8]} pos[{i}]: got={a:.4f} exp={b:.4f}")
                failures += 1
        for ri in range(3):
            for ci in range(3):
                if abs(got["basis"][ri][ci] - exp_basis[ri][ci]) > 0.001:
                    print(f"  FAIL {obj['id'][:8]} basis[{ri}][{ci}]: "
                          f"got={got['basis'][ri][ci]:.4f} exp={exp_basis[ri][ci]:.4f}")
                    failures += 1

    print(f"Checked: {checked}, Failures: {failures}")
    if failures == 0 and checked > 0:
        print("PASS: D1 IvanMurzak adapter loads into Godot")
        print("PASS: D2 coordinate mapping (X->X, Y->Z, Z->Y + 0.1 scale) verified")
        print("PASS: D2 rotation mapping (row-major SCO -> Godot basis) verified")
        sys.exit(0)
    sys.exit(1)

if __name__ == "__main__":
    main()
