"""Capture or replay a launch of the installed Warband build on stock Native."""

import json
import re
import shutil
import socket
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path

from PIL import Image, ImageGrab

COMMANDS = {
    "native": ["mb_warband.exe", "-m", "Native"],
    "wse2": ["mb_warband_wse2.exe", "--module", "Native", "--no-intro"],
    "dedicated": [
        "mb_warband_wse2_dedicated.exe",
        "--config-path",
        "server.ini",
        "-r",
        "Native.txt",
        "--module",
        "Native",
    ],
}
SCENE = Path("Modules/Native/SceneObj/scn_multi_scene_1.sco")
GAME_ROOT = Path("/game")
SERVER = """[DedicatedServer]
bAutoRestartOnCrash=false
bLogIPs=false
[Log]
bAutoFlushLog=true
sLogPath=rgl_log.txt
[Network]
bLoopbackServer=true
sServerAddress=127.0.0.1
iServerPort=7240
bRCONServer=false
bHttpServerQueries=false
"""
BATTLE = """set_server_name GMBT_Local
set_add_to_game_servers_list 0
set_game_type battle
set_map multi_scene_1
set_max_players 32 32
set_num_bots_team_1 16
set_num_bots_team_2 16
set_port 7240
start
"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def capture(profile):
    out = Path("/evidence")
    command = COMMANDS[profile]
    interfaces = [name for _, name in socket.if_nameindex()]
    if interfaces != ["lo"]:
        raise RuntimeError("expected an isolated loopback namespace")
    if profile == "dedicated":
        Path("server.ini").write_text(SERVER)
        Path("Native.txt").write_text(BATTLE)
    subprocess.run(["wine", "wineboot", "-i"], timeout=40, check=True)
    run = {
        "profile": profile,
        "command": command,
        "wine": subprocess.check_output(["wine", "--version"], text=True).strip(),
        "interfaces": interfaces,
        "executable_sha256": digest(GAME_ROOT / command[0]),
        "scene": str(SCENE),
        "scene_sha256": digest(GAME_ROOT / SCENE),
        "process": None,
    }
    with Path("wine.log").open("w") as log:
        game = subprocess.Popen(
            ["wine", "start", "/wait", "/unix", f"/game/{command[0]}", *command[1:]],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 55
            while time.monotonic() < deadline:
                for path in Path("/proc").glob("[0-9]*/cmdline"):
                    try:
                        first = (
                            path.read_bytes().split(b"\0")[0].decode(errors="replace")
                        )
                    except (FileNotFoundError, ProcessLookupError):
                        continue
                    if re.split(r"[\\/]", first)[-1].lower() == command[0]:
                        run["process"] = {"pid": int(path.parent.name), "image": first}
                if game.poll() is not None:
                    break
                if Path("rgl_log.txt").exists() and "Starting map " in Path(
                    "rgl_log.txt"
                ).read_text(errors="replace"):
                    time.sleep(3)
                    break
                time.sleep(0.15)
            run["launcher_exit"] = game.poll()
            for source, target in [
                ("/proc/net/udp", "udp.txt"),
                ("rgl_log.txt", "engine.txt"),
                ("wine.log", "wine.txt"),
            ]:
                dest = out / target
                if Path(source).is_file():
                    shutil.copyfile(source, dest)
                else:
                    dest.touch()
            with (out / "windows.txt").open("w") as windows:
                subprocess.run(
                    ["xwininfo", "-root", "-tree"],
                    stdout=windows,
                    timeout=4,
                    check=True,
                )
            ImageGrab.grab(xdisplay=None).save(out / "screen.png")
        finally:
            subprocess.run(["wineserver", "-k"], timeout=5, check=False)
            if game.poll() is None:
                game.kill()
            game.wait(timeout=5)
    run["files"] = {file.name: digest(file) for file in out.iterdir()}
    (out / "manifest.json").write_text(json.dumps(run, indent=2) + "\n")


def verify(directory, profile):
    out = directory / "evidence"
    run = json.loads((out / "manifest.json").read_text())
    command = COMMANDS[profile]
    if (
        run["profile"] != profile
        or run["command"] != command
        or run["interfaces"] != ["lo"]
        or run["scene"] != str(SCENE)
        or not run["wine"].startswith("wine-")
    ):
        raise ValueError("wrong profile, command, isolation or scene")
    for name in ("scene_sha256", "executable_sha256"):
        if not re.fullmatch("[0-9a-f]{64}", run[name]):
            raise ValueError(name)
    for name in ("screen.png", "windows.txt", "udp.txt", "engine.txt", "wine.txt"):
        if run["files"][name] != digest(out / name):
            raise ValueError(f"changed evidence: {name}")
    with Image.open(out / "screen.png", formats=["PNG"]) as screen:
        screen.load()
        if screen.size != (1024, 768):
            raise ValueError("unexpected Xvfb size")
        blank = screen.convert("RGB").getcolors(1) is not None
    process = run["process"]
    if process is not None and (
        process["pid"] <= 1
        or re.split(r"[\\/]", process["image"])[-1].lower() != command[0]
    ):
        raise ValueError("wrong process")
    if profile == "dedicated":
        for name, expected in [("server.ini", SERVER), ("Native.txt", BATTLE)]:
            if (directory / "game" / name).read_text() != expected:
                raise ValueError(f"unexpected {name}")
    engine = (out / "engine.txt").read_text(errors="replace")
    bindings = [
        line.split()[1]
        for line in (out / "udp.txt").read_text().splitlines()[1:]
        if line.split()[1].endswith(":1C48")
    ]
    return {
        "profile": profile,
        "process_observed": process is not None,
        "launcher_exit": run["launcher_exit"],
        "blank_screen": blank,
        "udp_7240": bindings,
        "engine_lines": len(engine.splitlines()),
        "map_messages": [
            line for line in engine.splitlines() if "Starting map " in line
        ],
    }


if __name__ == "__main__":
    if sys.argv[1] == "--capture":
        capture(sys.argv[2])
    else:
        print(json.dumps(verify(Path(sys.argv[1]), sys.argv[2]), indent=2))
