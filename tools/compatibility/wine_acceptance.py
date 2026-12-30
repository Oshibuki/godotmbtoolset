"""Capture or replay a launch of the installed Warband build on stock Native."""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from PIL import Image, ImageGrab

SCENE = Path("Modules/Native/SceneObj/scn_multi_scene_1.sco")
GAME_ROOT = Path("/game")
WORK = Path("/work")
EVIDENCE = Path("/evidence")
PROBE_HOME = Path("/probe-home")
UDP = Path("/proc/net/udp")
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
set_mission multiplayer_bt
set_map multi_scene_1
set_factions fac_kingdom_1 fac_kingdom_2
set_max_players 32 32
set_bot_count 1 16
set_bot_count 2 16
set_port 7240
start
"""


def wine_guest_path(path):
    """Translate a sandbox path to the Wine guest path (fresh prefix Z: -> /)."""
    return "Z:" + str(path).replace("/", "\\")


@dataclass(frozen=True)
class Profile:
    executable: str
    args: tuple[str, ...]
    configs: tuple[tuple[str, str], ...] = ()

    @property
    def command(self):
        # Portable contract: config names are relative to the profile directory.
        return [self.executable, *self.args]

    @property
    def launch_args(self):
        # Relative config names are resolved against the executable directory by
        # the dedicated server, which is read-only (/game), so the Wine runtime
        # adapter passes absolute guest paths to the generated files in /work.
        names = {name for name, _ in self.configs}
        return [
            wine_guest_path(self.cwd / arg) if arg in names else arg
            for arg in self.args
        ]

    @property
    def cwd(self):
        return WORK if self.configs else GAME_ROOT


def dedicated(executable):
    ini, script = "server.ini", "Native.txt"
    return Profile(
        executable,
        ("--config-path", ini, "-r", script, "--module", "Native"),
        ((ini, SERVER), (script, BATTLE)),
    )


PROFILES = {
    "native": Profile("mb_warband.exe", ("-m", "Native")),
    "wse2": Profile("mb_warband_wse2.exe", ("--module", "Native", "--no-intro")),
    "dedicated": dedicated("mb_warband_wse2_dedicated.exe"),
    "dedicated_x64": dedicated("mb_warband_wse2_dedicated_x64.exe"),
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def find_process(executable):
    matches = []
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            parts = path.read_bytes().split(b"\0")
            first = parts[0].decode(errors="replace")
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if re.split(r"[\\/]", first)[-1].lower() == executable.lower():
            matches.append({"pid": int(path.parent.name), "image": executable})
    return matches


def copy_runtime_logs(out):
    live = WORK / "rgl_log.txt"
    stored = max(
        (p for p in (WORK / "Logs").glob("rgl_log*.txt")
         if not p.is_symlink() and p.is_file() and p.stat().st_size),
        key=lambda p: (p.stat().st_mtime_ns, p.name),
        default=None,
    )
    if stored:
        shutil.copyfile(stored, out / "stored_engine.txt")
    if not live.is_symlink() and live.is_file() and live.stat().st_size:
        shutil.copyfile(live, out / "engine.txt")
    elif stored:
        shutil.copyfile(stored, out / "engine.txt")
    else:
        (out / "engine.txt").touch()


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


GATES = (
    "G1_reparse_exported_files",
    "G2_warband_map_load",
    "G3_battle_and_both_teams",
    "G4_dedicated_server",
    "G5_native_or_wse2_battle",
)


def unverified_gates():
    return {gate: "NOT VERIFIED" for gate in GATES}


def summarize_probe(profile, run, engine, windows):
    map_lines = [line for line in engine.splitlines() if "Starting map " in line]
    mode_lines = [
        line for line in map_lines if re.search(r"\bmultiplayer_(?:battle|bt)\b", line, re.I)
    ]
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
    return {
        "process": bool(run["processes"]),
        "window": any("mount&blade warband" in title.lower() for title in windows["titles"]),
        "map_lines": map_lines,
        "battle_lines": mode_lines,
        "spawn_lines": spawn_lines,
        "server_lines": server_lines,
        "udp_7240_bound": bool(run["udp_7240"]),
        "server_bind_observed": bool(run["udp_7240"]),
    }


def check_isolation():
    interfaces = [name for _, name in socket.if_nameindex()]
    if interfaces != ["lo"]:
        raise RuntimeError("expected an isolated loopback namespace")
    if not os.statvfs(GAME_ROOT).f_flag & os.ST_RDONLY:
        raise RuntimeError("expected a read-only game mount")
    prefix = PROBE_HOME / "prefix"
    if (
        os.environ.get("HOME") != str(PROBE_HOME)
        or os.environ.get("WINEPREFIX") != str(prefix)
        or os.environ.get("WINEARCH") != "win64"
        or prefix.is_symlink()
        or prefix.exists()
    ):
        raise RuntimeError("expected a new private win64 prefix")
    live, logs = WORK / "rgl_log.txt", WORK / "Logs"
    if (
        any(EVIDENCE.iterdir())
        or set(WORK.iterdir()) != {live, logs}
        or live.is_symlink()
        or logs.is_symlink()
        or not live.is_file()
        or live.stat().st_size
        or any(logs.iterdir())
        or not live.samefile(GAME_ROOT / live.name)
        or not logs.samefile(GAME_ROOT / logs.name)
    ):
        raise RuntimeError("expected fresh private evidence and log mounts")
    return interfaces


def game_digest(path):
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(GAME_ROOT):
        raise RuntimeError("expected a regular file inside the game mount")
    return digest(path)


STEAM_DLL = re.compile(
    r"steam_api(?:64)?\.dll(?:\.(?:bak|backup|orig|original|old|steam))?", re.I | re.ASCII
)


def steam_dlls():
    hashes = {p.name: game_digest(p) for p in GAME_ROOT.iterdir() if STEAM_DLL.fullmatch(p.name)}
    return {"sha256": hashes, "no_steam": steam_marker(hashes)}


def steam_marker(hashes):
    by_name = {name.lower(): value for name, value in hashes.items()}
    differs = any(
        name.count(".") == 2 and by_name.get(name.rsplit(".", 1)[0], value) != value
        for name, value in by_name.items()
    )
    return "possible" if differs else "unknown"


def capture(profile):
    spec = PROFILES[profile]
    out = EVIDENCE
    interfaces = check_isolation()
    wine = Path(os.environ["WINE"])
    executable = GAME_ROOT / spec.executable
    argv = [str(wine), str(executable), *spec.launch_args]
    boot = [str(wine), "wineboot", "-i"]
    prefix = PROBE_HOME / "prefix"
    config = {}
    for name, text in spec.configs:
        path = spec.cwd / name
        with path.open("xb") as stream:
            stream.write(text.encode())
        # Make the generated config read-only so the server's startup
        # normalization cannot change the bytes recorded in the manifest.
        path.chmod(0o444)
        config[name] = {"path": str(path), "sha256": digest(path)}
    run = {
        "runner": "wine_acceptance",
        "schema_version": 1,
        "profile": profile,
        "command": spec.command,
        "argv": argv,
        "cwd": str(spec.cwd),
        "wine_sha256": digest(wine),
        "prefix": {
            "source": "fresh-wineboot", "path": str(prefix),
            "arch": os.environ["WINEARCH"], "command": boot,
        },
        "interfaces": interfaces,
        "isolation": {
            "network": "loopback-only",
            "game_dir": "read-only-bind",
            "logs": "private-bind",
            "libgl_always_software": os.environ.get("LIBGL_ALWAYS_SOFTWARE"),
            "xvfb": "1024x768x24 -nolisten tcp",
        },
        "executable": spec.executable,
        "executable_sha256": game_digest(executable),
        "scene": str(SCENE),
        "scene_sha256": game_digest(GAME_ROOT / SCENE),
        "config": config,
        "steam_dlls": steam_dlls(),
        "udp_7240": [],
    }
    run["wine"] = subprocess.check_output([str(wine), "--version"], text=True).strip()
    subprocess.run(boot, timeout=40, check=True)
    if prefix.is_symlink() or not prefix.is_dir():
        raise RuntimeError("wineboot did not create a private prefix")
    seen = {}
    live = WORK / "rgl_log.txt"
    wine_log = WORK / "wine.log"
    with wine_log.open("x") as log:
        game = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, cwd=spec.cwd)
        try:
            deadline = time.monotonic() + (115 if spec.configs else 55)
            while time.monotonic() < deadline:
                for process in find_process(spec.executable):
                    seen[process["pid"]] = process
                if game.poll() is not None:
                    break
                if not live.is_symlink() and live.is_file() and "Starting map " in live.read_text(errors="replace"):
                    time.sleep(3)
                    break
                time.sleep(0.15)
            run["launcher_exit"] = game.poll()
            for process in find_process(spec.executable):
                seen[process["pid"]] = process
            run["processes"] = list(seen.values())
            for source, target in [(UDP, "udp.txt"), (wine_log, "wine.txt")]:
                dest = out / target
                if source.is_file():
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
            if not spec.configs:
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
            subprocess.run([str(wine.with_name("wineserver")), "-k"], timeout=5, check=False)
            if game.poll() is None:
                game.kill()
            game.wait(timeout=5)
    copy_runtime_logs(out)
    engine = (out / "engine.txt").read_text(errors="replace")
    run["windows"] = window_state
    run["files"] = {file.name: digest(file) for file in out.iterdir() if file.name != "manifest.json"}
    run["probe"] = summarize_probe(profile, run, engine, window_state)
    run["gates"] = unverified_gates()
    (out / "manifest.json").write_text(json.dumps(run, indent=2) + "\n")


def valid_digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def check_manifest(run, profile, spec):
    if not isinstance(run, dict):
        raise ValueError("invalid manifest")
    argv = run.get("argv")
    if (
        not isinstance(argv, list) or not argv
        or not isinstance(argv[0], str) or not Path(argv[0]).is_absolute()
    ):
        raise ValueError("invalid argv")
    expected = {
        "runner": "wine_acceptance",
        "schema_version": 1,
        "profile": profile,
        "command": spec.command,
        "argv": [argv[0], str(GAME_ROOT / spec.executable), *spec.launch_args],
        "cwd": str(spec.cwd),
        "executable": spec.executable,
        "scene": str(SCENE),
        "prefix": {
            "source": "fresh-wineboot", "path": str(PROBE_HOME / "prefix"),
            "arch": "win64", "command": [argv[0], "wineboot", "-i"],
        },
        "interfaces": ["lo"],
        "isolation": {
            "network": "loopback-only", "game_dir": "read-only-bind", "logs": "private-bind",
            "libgl_always_software": "1", "xvfb": "1024x768x24 -nolisten tcp",
        },
        "gates": unverified_gates(),
    }
    for name, value in expected.items():
        if type(run.get(name)) is not type(value) or run[name] != value:
            raise ValueError(f"unexpected {name}")
    if not isinstance(run.get("wine"), str) or not run["wine"].startswith("wine-"):
        raise ValueError("invalid wine version")
    for name in ("scene_sha256", "executable_sha256", "wine_sha256"):
        if not valid_digest(run.get(name)):
            raise ValueError(name)
    dlls = run.get("steam_dlls")
    hashes = dlls.get("sha256") if isinstance(dlls, dict) else None
    if (
        not isinstance(hashes, dict)
        or any(not STEAM_DLL.fullmatch(k) or not valid_digest(v) for k, v in hashes.items())
        or len({k.lower() for k in hashes}) != len(hashes)
        or dlls.get("no_steam") != steam_marker(hashes)
    ):
        raise ValueError("invalid steam_dlls")
    if "launcher_exit" not in run or type(run["launcher_exit"]) not in (int, type(None)):
        raise ValueError("invalid launcher_exit")
    processes = run.get("processes")
    if not isinstance(processes, list) or not processes:
        raise ValueError("missing process")
    seen = set()
    for process in processes:
        pid = process.get("pid") if isinstance(process, dict) else None
        if type(pid) is not int or pid <= 1 or pid in seen:
            raise ValueError("invalid process pid")
        image = process.get("image")
        if not isinstance(image, str) or re.split(r"[\\/]", image)[-1].lower() != spec.executable:
            raise ValueError("wrong process image")
        seen.add(pid)


def check_files(directory, out, run, spec):
    files = run.get("files")
    required = {"screen.png", "windows.txt", "udp.txt", "engine.txt", "wine.txt"}
    if not isinstance(files, dict) or set(files) not in (required, required | {"stored_engine.txt"}):
        raise ValueError("unexpected files list")
    for name, checksum in files.items():
        path = out / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"missing evidence: {name}")
        if checksum != digest(path):
            raise ValueError(f"changed evidence: {name}")
    if {p.name for p in out.iterdir()} != set(files) | {"manifest.json"}:
        raise ValueError("unexpected evidence files")
    config = {}
    work = directory / "work"
    for name, text in spec.configs:
        path = work / name
        if work.is_symlink() or path.is_symlink() or not path.is_file() or path.read_bytes() != text.encode():
            raise ValueError(f"unexpected config: {name}")
        config[name] = {"path": str(spec.cwd / name), "sha256": sha256(text.encode()).hexdigest()}
    if run.get("config") != config:
        raise ValueError("unexpected config manifest")


def verify(directory, profile):
    out = directory / "evidence"
    manifest = out / "manifest.json"
    if out.is_symlink() or manifest.is_symlink() or not manifest.is_file():
        raise ValueError("missing evidence manifest")
    run = json.loads(manifest.read_text())
    if profile not in PROFILES:
        raise ValueError("unknown profile")
    spec = PROFILES[profile]
    check_manifest(run, profile, spec)
    check_files(directory, out, run, spec)
    with Image.open(out / "screen.png", formats=["PNG"]) as screen:
        if screen.size != (1024, 768):
            raise ValueError("unexpected Xvfb size")
        screen.load()
        blank = screen.convert("RGB").getcolors(1) is not None
    windows = run.get("windows")
    titles = windows.get("titles") if isinstance(windows, dict) else None
    if (
        not isinstance(titles, list)
        or any(not isinstance(title, str) or "\n" in title or "\r" in title for title in titles)
        or not valid_digest(windows.get("raw_sha256"))
        or (out / "windows.txt").read_bytes() != ("\n".join(titles) + "\n").encode()
    ):
        raise ValueError("invalid windows evidence")
    engine = (out / "engine.txt").read_text(errors="replace")
    bindings = []
    for line in (out / "udp.txt").read_text().splitlines()[1:]:
        fields = line.split()
        if len(fields) > 1 and fields[1].endswith(":1C48"):
            bindings.append(fields[1])
    if run.get("udp_7240") != bindings:
        raise ValueError("unexpected udp_7240")
    probe = summarize_probe(profile, run, engine, windows)
    recorded = run.get("probe")
    if recorded != probe or any(type(recorded[k]) is not type(v) for k, v in probe.items()):
        raise ValueError("inconsistent probe")
    return {
        "profile": profile,
        "process_observed": True,
        "launcher_exit": run["launcher_exit"],
        "blank_screen": blank,
        "udp_7240": bindings,
        "engine_lines": len(engine.splitlines()),
        "map_messages": [
            line for line in engine.splitlines() if "Starting map " in line
        ],
        "gates": unverified_gates(),
        "probe": probe,
    }


if __name__ == "__main__":
    if sys.argv[1] == "--check-profile":
        if sys.argv[2] not in PROFILES:
            sys.exit("Expected one of " + ", ".join(PROFILES))
    elif sys.argv[1] == "--capture":
        capture(sys.argv[2])
    else:
        try:
            print(json.dumps(verify(Path(sys.argv[1]), sys.argv[2]), indent=2))
        except (ValueError, OSError) as error:
            sys.exit(str(error))
