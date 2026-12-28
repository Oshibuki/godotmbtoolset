"""Drive the release in Xvfb, or replay its evidence from a completed run."""

import json
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path

from PIL import Image, ImageChops


def wait_for_frame(game, label):
    deadline = time.monotonic() + 20
    while not Path(f"/evidence/{label}.json").is_file():
        if game.poll() is not None or time.monotonic() >= deadline:
            raise RuntimeError(f"desktop release did not capture {label}")
        time.sleep(0.05)


def drive():
    with subprocess.Popen(["./Spike.x86_64", "--audio-driver", "Dummy"]) as game:
        try:
            wait_for_frame(game, "before")
            opt_in = Path("/ivan_runtime.py").is_file()
            if opt_in:
                import ivan_runtime

                ivan_runtime.read_state("before")
            window = subprocess.check_output(
                ["xdotool", "search", "--sync", "--onlyvisible", "--pid", str(game.pid)],
                text=True,
                timeout=5,
            ).splitlines()[0]
            subprocess.run(
                ["xdotool", "windowfocus", "--sync", window, "key", "space"], timeout=5, check=True
            )
            if opt_in:
                wait_for_frame(game, "after")
                ivan_runtime.read_state("after")
                Path("/evidence/reads.done").touch()
            if game.wait(timeout=10) != 0:
                raise RuntimeError("desktop process failed")
        finally:
            if game.poll() is None:
                game.kill()


def export_profile(project, export):
    plugins = {
        "np": ("MCPToolkitSpikeExtension.gd", "+ spike_fixture_state (group: spike_extension)"),
        "sat": ("addons/godot_mcp/plugin.gd", "[godot-mcp] Plugin initialized"),
        "ivan": ("addons/godot_mcp/Editor/GodotMcpPlugin.cs", "[Godot-MCP] plugin loaded"),
    }
    installed = [name for name, (path, _) in plugins.items() if (project / path).is_file()]
    loaded = [name for name, (_, marker) in plugins.items() if marker in export]
    if installed != loaded or len(installed) > 1:
        raise ValueError("loaded plugins did not match the export project")
    profile = installed[0] if installed else "plain"
    if profile == "ivan" and not (
        "connecting (mode=Custom, host=http://127.0.0.1:8080)" in export
        and "Version handshake completed. Compatible: True" in export
    ):
        raise ValueError("missing local Ivan editor handshake")
    if profile == "ivan" and (project / "IvanRuntime.cs").is_file():
        return "ivan-runtime"
    return profile


def check_runtime(frame, profile):
    ivan = frame["ivan_runtime"]
    if profile in ("ivan", "ivan-runtime"):
        if ivan["initialize_available"] is not True or ivan["dispatcher_installed"] is not (
            profile == "ivan-runtime"
        ):
            raise ValueError("unexpected Ivan runtime state")
    elif ivan is not None:
        raise ValueError("unexpected Ivan probe")
    if (
        frame["sat_resource"] is not (profile == "sat")
        or frame["sat_runtime_node"] is not (profile == "sat")
        or frame["debugger_active"] is not False
    ):
        raise ValueError("unexpected game bridge or debugger state")
    return {
        key: frame[key]
        for key in ("sat_resource", "sat_runtime_node", "debugger_active", "ivan_runtime")
    }


def verify(directory, expected_profile=None):
    log = (directory / "desktop.log").read_text().splitlines()
    export = (directory / "export.log").read_text()
    project = directory / "project"
    profile = export_profile(project, export)
    if expected_profile is not None and profile != expected_profile:
        raise ValueError("unexpected export profile")
    # Earlier plain and NP runs only measured the two NP flags.
    extended = (
        profile not in ("plain", "np") or "debugger_active" in (project / "capture.gd").read_text()
    )
    runtime = None
    if [line for line in log if line.startswith("SPIKE ")] != [
        "SPIKE ready 7 wall-17 (0, 0, 0)",
        "SPIKE captured before",
        "SPIKE space",
        "SPIKE captured after",
    ]:
        raise ValueError("unexpected desktop event sequence")
    if any("ERROR:" in line for line in log + export.splitlines()):
        raise ValueError("export or runtime error")
    evidence = directory / "evidence"
    result = {}
    for label, y in [("before", 0), ("after", 1)]:
        frame = json.loads((evidence / f"{label}.json").read_text())
        if extended:
            runtime = check_runtime(frame, profile)
        path = evidence / f"{label}.png"
        digest = sha256(path.read_bytes()).hexdigest()
        if not (
            frame["release"] is True
            and frame["np_extension"] is False
            and frame["np_runtime_node"] is False
            and frame["scene_revision"] == 7
            and frame["in_frustum"]
            and frame["runtime_state"] == {"object_id": "wall-17", "position": [0, y, 0]}
            and frame["camera"]["position"] == [0, 0, 4]
            and frame["camera"]["rotation"] == [0, 0, 0]
            and frame["camera"]["fov"] == 75
            and 0 < frame["camera"]["near"] < 3.5
            and 4.5 < frame["camera"]["far"]
            and frame["world_bounds"] == {"min": [-0.5, y - 0.5, -0.5], "max": [0.5, y + 0.5, 0.5]}
            and frame["image"] == path.name
            and frame["sha256"] == digest
        ):
            raise ValueError(f"inconsistent {label} frame")
        with Image.open(path, formats=["PNG"]) as image:
            if image.size != (640, 360):
                raise ValueError("unexpected viewport")
            rgb = image.convert("RGB")
            background = Image.new("RGB", image.size, rgb.getpixel((0, 0)))
            box = ImageChops.difference(rgb, background).getbbox()
            # The fixture has one mesh against a solid background.
            target_y = 180 if label == "before" else 120
            if not box or not (box[0] < 320 < box[2] and box[1] < target_y < box[3]):
                raise ValueError(f"missing Wall at projected position in {label}")
        result[label] = {"sha256": digest, "pixel_bounds": box}
    if result["after"]["pixel_bounds"][3] >= 180 or result["before"]["pixel_bounds"][1] <= 120:
        raise ValueError("rendered Wall did not move upward")
    if profile == "ivan-runtime":
        import ivan_runtime

        runtime["mcp_read"] = ivan_runtime.verify(directory)
    print(
        json.dumps(
            {
                "desktop_release": True,
                "space": True,
                "frames": result,
                "profile": profile,
                "np_enabled_at_export": profile == "np",
                "np_extension": False,
                "np_runtime_node": False,
                "runtime_probes": runtime,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        drive()
    else:
        verify(Path(sys.argv[1]), *sys.argv[2:])
