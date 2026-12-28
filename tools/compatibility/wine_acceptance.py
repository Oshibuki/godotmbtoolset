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
    "dedicated_x64": [
        "mb_warband_wse2_dedicated_x64.exe",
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


def find_process(executable):
    matches = []
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            parts = path.read_bytes().split(b"\0")
            first = parts[0].decode(errors="replace")
        except (FileNotFoundError, ProcessLookupError):
            continue
        if re.split(r"[\\/]", first)[-1].lower() == executable.lower():
            matches.append({"pid": int(path.parent.name), "image": first})
    return matches


def copy_runtime_logs(out):
    sources = {}
    for candidate in (Path("/game/rgl_log.txt"), Path("/work/rgl_log.txt")):
        if candidate.is_file() and candidate.stat().st_size:
            sources["engine.txt"] = candidate
            break
    for directory in (Path("/game/Logs"), Path("/work/Logs")):
        log_files = sorted(directory.glob("rgl_log*.txt"))
        if log_files:
            sources["stored_engine.txt"] = log_files[-1]
            break
    if "engine.txt" not in sources:
        sources["engine.txt"] = Path("/game/rgl_log.txt")
    for target, source in sources.items():
        dest = out / target
        if source.is_file():
            shutil.copyfile(source, dest)
        else:
            dest.touch()


def read_window_state():
    result = subprocess.run(
        ["xwininfo", "-root", "-tree"], capture_output=True, text=True, timeout=4, check=True
    )
    lines = result.stdout.splitlines()
    return {
        "titles": [
            line.strip()
            for line in lines
            if "mb_warband" in line.lower() or "mount&blade" in line.lower()
        ],
        "raw_sha256": sha256(result.stdout.encode()).hexdigest(),
    }


def summarize_gates(profile, run, engine, windows):
    map_lines = [line for line in engine.splitlines() if "Starting map " in line]
    mode_lines = [line for line in map_lines if "multiplayer_battle" in line.lower()]
    spawn_lines = [
        line
        for line in engine.splitlines()
        if re.search(r"spawn|team [12]|joined the game", line, re.IGNORECASE)
    ]
    server_lines = [
        line
        for line in engine.splitlines()
        if re.search(r"server (port|name|started|listening)|current map|current module", line, re.IGNORECASE)
    ]
    process_ok = bool(run["processes"])
    window_ok = any("mount&blade warband" in title.lower() for title in windows["titles"])
    map_ok = bool(map_lines)
    battle_ok = bool(mode_lines)
    spawn_ok = len(spawn_lines) >= 2
    server_ok = profile == "dedicated" and (
        bool(run["udp_7240"]) or any("server port" in line.lower() for line in server_lines)
    )
    return {
        "G1_scene_snapshot": "VERIFIED" if run["scene_sha256"] else "NOT VERIFIED",
        "G2_warband_map_load": "VERIFIED" if map_ok else "NOT VERIFIED",
        "G3_battle_and_both_teams": "VERIFIED" if battle_ok and spawn_ok else "NOT VERIFIED",
        "G4_dedicated_server": "VERIFIED" if server_ok else "NOT VERIFIED",
        "G5_native_or_wse2_battle": "VERIFIED" if process_ok and window_ok and battle_ok and spawn_ok else "NOT VERIFIED",
        "observations": {
            "process": process_ok,
            "window": window_ok,
            "map_lines": map_lines,
            "battle_lines": mode_lines,
            "spawn_lines": spawn_lines,
            "server_lines": server_lines,
        },
    }


def capture(profile):
    out = Path("/evidence")
    command = COMMANDS[profile]
    window_state = {"titles": [], "raw_sha256": ""}
    interfaces = [name for _, name in socket.if_nameindex()]
    if interfaces != ["lo"]:
        raise RuntimeError("expected an isolated loopback namespace")
    if profile == "dedicated":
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
        "processes": [],
        "udp_7240": [],
    }
    with Path("wine.log").open("w") as log:
        game = subprocess.Popen(
            ["wine", f"/game/{command[0]}", *command[1:]],
            stdout=log,
            stderr=subprocess.STDOUT,
            cwd="/work" if profile == "dedicated" else "/game",
        )
        try:
            deadline = time.monotonic() + (115 if profile.startswith("dedicated") else 55)
            while time.monotonic() < deadline:
                run["processes"] = find_process(command[0])
                if game.poll() is not None:
                    break
                if Path("/game/rgl_log.txt").exists() and "Starting map " in Path(
                    "/game/rgl_log.txt"
                ).read_text(errors="replace"):
                    time.sleep(3)
                    break
                time.sleep(0.15)
            run["launcher_exit"] = game.poll()
            run["processes"] = find_process(command[0]) or run["processes"]
            for source, target in [
                ("/proc/net/udp", "udp.txt"),
                ("wine.log", "wine.txt"),
            ]:
                dest = out / target
                if Path(source).is_file():
                    shutil.copyfile(source, dest)
                else:
                    dest.touch()
            window_state = read_window_state()
            (out / "windows.txt").write_text("\n".join(window_state["titles"]) + "\n")
            run["udp_7240"] = [
                fields[1]
                for line in (out / "udp.txt").read_text().splitlines()[1:]
                if len(fields := line.split()) > 1 and fields[1].endswith(":1C48")
            ]
            ImageGrab.grab(xdisplay=None).save(out / "screen.png")
            if not profile.startswith("dedicated"):
                subprocess.run(
                    ["xdotool", "search", "--name", "Mount&Blade Warband", "windowactivate", "--sync"],
                    timeout=4,
                    check=False,
                )
                subprocess.run(["xdotool", "key", "alt+F4"], timeout=4, check=False)
                try:
                    game.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            subprocess.run(["wineserver", "-k"], timeout=5, check=False)
            if game.poll() is None:
                game.kill()
            game.wait(timeout=5)
    copy_runtime_logs(out)
    engine = (out / "engine.txt").read_text(errors="replace")
    run["windows"] = window_state
    run["files"] = {file.name: digest(file) for file in out.iterdir() if file.name != "manifest.json"}
    run["gates"] = summarize_gates(profile, run, engine, window_state)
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
    for name in ("screen.png", "windows.txt", "udp.txt", "engine.txt", "stored_engine.txt", "wine.txt"):
        if not (out / name).is_file():
            if name == "stored_engine.txt":
                continue
            raise ValueError(f"missing evidence: {name}")
        if run["files"][name] != digest(out / name):
            raise ValueError(f"changed evidence: {name}")
    with Image.open(out / "screen.png", formats=["PNG"]) as screen:
        screen.load()
        if screen.size != (1024, 768):
            raise ValueError("unexpected Xvfb size")
        blank = screen.convert("RGB").getcolors(1) is not None
    processes = run.get("processes", [])
    if any(
        process["pid"] <= 1
        or re.split(r"[\\/]", process["image"])[-1].lower() != command[0]
        for process in processes
    ):
        raise ValueError("wrong process")
    if profile.startswith("dedicated"):
        server = (directory / "work" / "server.ini").read_text()
        if any(
            required not in server
            for required in ("bLoopbackServer=true", "sServerAddress=127.0.0.1", "iServerPort=7240")
        ):
            raise ValueError("unexpected server isolation config")
        if (directory / "work" / "Native.txt").read_text() != BATTLE:
            raise ValueError("unexpected Native.txt")
    engine = (out / "engine.txt").read_text(errors="replace")
    bindings = []
    for line in (out / "udp.txt").read_text().splitlines()[1:]:
        fields = line.split()
        if len(fields) > 1 and fields[1].endswith(":1C48"):
            bindings.append(fields[1])
    return {
        "profile": profile,
        "process_observed": bool(processes),
        "launcher_exit": run["launcher_exit"],
        "blank_screen": blank,
        "udp_7240": bindings,
        "engine_lines": len(engine.splitlines()),
        "map_messages": [
            line for line in engine.splitlines() if "Starting map " in line
        ],
        "gates": run.get("gates", {}),
    }


if __name__ == "__main__":
    if sys.argv[1] == "--capture":
        capture(sys.argv[2])
    else:
        print(json.dumps(verify(Path(sys.argv[1]), sys.argv[2]), indent=2))
