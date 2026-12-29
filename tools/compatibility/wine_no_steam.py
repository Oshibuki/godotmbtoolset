"""Capture or replay an isolated launch of the no-steam Warband build."""

import argparse
import ctypes
import json
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import uuid
from hashlib import sha256
from pathlib import Path

from PIL import Image, ImageGrab

HOME = Path(os.environ["HOME"])
STEAM_ROOT = HOME / ".local/share/Steam"
GAME_DIR = STEAM_ROOT / "steamapps/common/MountBlade Warband"
WRAPPER = HOME / ".local/bin/warband-no-steam.sh"
RUNTIME = STEAM_ROOT / "steamapps/common/SteamLinuxRuntime_sniper"
PROTON = STEAM_ROOT / "steamapps/common/Proton 8.0"
PREFIX = STEAM_ROOT / "steamapps/compatdata/48700"
SCENE = Path("Modules/Native/SceneObj/scn_multi_scene_1.sco")
WSE2_RGL_CONFIG = (
    PREFIX / "pfx/drive_c/users/steamuser/Documents/Mount&Blade Warband WSE2/rgl_config.ini"
)
WSE2_PRIVATE_CONFIG_OVERRIDES = {
    "bThreadedRenderer": "false",
    "bThreadedNetwork": "false",
    "bThreadedPhysics": "false",
    "bThreadedSkeletalAnimation": "false",
    "bThreadedLogger": "false",
    "bThreadedIndexBufferWrites": "false",
    "bThreadedVertexBufferWrites": "false",
    "iNumTaskThreads": "1",
    "bUseWSE2Effect": "false",
}
COMMANDS = {
    "wse2": ["wse2", "--module", "Native", "--no-intro"],
    "native": ["warband", "--module", "Native", "--no-intro"],
}
EXECUTABLES = {
    "wse2": "mb_warband_wse2.exe",
    "native": "mb_warband.exe",
}
CONFIG_FILES = {
    "game_module_ini": GAME_DIR / "Modules/Native/module.ini",
    "game_server_config_ini": GAME_DIR / "server_config.ini",
    "game_input_ini": GAME_DIR / "input.ini",
    "game_wse2_shaders_ini": GAME_DIR / "wse2_shaders.ini",
    "game_steam_appid": GAME_DIR / "steam_appid.txt",
    "game_steam_settings_appid": GAME_DIR / "steam_settings/steam_appid.txt",
    "game_warband_compatibility_ini": GAME_DIR / "warband_compatibility.ini",
    "proton_version": PROTON / "version",
    "runtime_versions": RUNTIME / "VERSIONS.txt",
    "prefix_wse2_rgl_config": WSE2_RGL_CONFIG,
    "prefix_wse2_module_config": PREFIX
    / "pfx/drive_c/users/steamuser/Documents/Mount&Blade Warband WSE2/Native/module_config.ini",
    "prefix_rgl_config": PREFIX
    / "pfx/drive_c/users/steamuser/Documents/Mount&Blade Warband/rgl_config.txt",
}
GATES = (
    "G1_reparse_exported_files",
    "G2_warband_map_load",
    "G3_battle_and_both_teams",
    "G4_dedicated_server",
    "G5_native_or_wse2_battle",
)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def digest_or_none(path):
    return digest(path) if path.is_file() else None


def display_path(path):
    try:
        return str(path.relative_to(STEAM_ROOT))
    except ValueError:
        return str(path)


def unverified_gates():
    return {gate: "NOT VERIFIED" for gate in GATES}


def find_process(executable):
    matches = []
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            parts = path.read_bytes().split(b"\0")
            first = parts[0].decode(errors="replace")
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if not first:
            continue
        base = re.split(r"[\\/]", first)[-1].lower()
        if base == executable.lower():
            matches.append({"pid": int(path.parent.name), "image": first})
    return matches


def read_window_state():
    try:
        result = subprocess.run(
            ["xwininfo", "-root", "-tree"], capture_output=True, text=True, timeout=4, check=True
        )
    except (subprocess.SubprocessError, OSError):
        return {"titles": [], "raw_sha256": ""}
    lines = result.stdout.splitlines()
    return {
        "titles": [
            line.strip()
            for line in lines
            if "mb_warband" in line.lower() or "mount&blade" in line.lower()
        ],
        "raw_sha256": sha256(result.stdout.encode()).hexdigest(),
    }


def read_proc_net(name):
    path = Path("/proc/net") / name
    try:
        return path.read_text()
    except OSError:
        return ""


def read_udp_bindings():
    bindings = []
    for name in ("udp", "udp6"):
        lines = read_proc_net(name).splitlines()[1:]
        for line in lines:
            fields = line.split()
            if len(fields) > 1 and fields[1].upper().endswith(":1C48"):
                bindings.append(fields[1])
    return sorted(set(bindings))


def read_engine_text(work):
    parts = []
    engine = work / "rgl_log.txt"
    if engine.is_file():
        parts.append(engine.read_text(errors="replace"))
    for stored in sorted((work / "Logs").glob("rgl_log*.txt")):
        parts.append(stored.read_text(errors="replace"))
    return "\n".join(parts)


def copy_runtime_logs(out, work):
    engine = work / "rgl_log.txt"
    if not engine.is_file() or engine.stat().st_size == 0:
        stored = sorted((work / "Logs").glob("rgl_log*.txt"))
        if stored:
            engine = stored[-1]
    dest = out / "engine.txt"
    if engine.is_file():
        shutil.copyfile(engine, dest)
    else:
        dest.touch()
    stored_files = sorted((work / "Logs").glob("rgl_log*.txt"))
    dest2 = out / "stored_engine.txt"
    if stored_files:
        shutil.copyfile(stored_files[-1], dest2)
    else:
        dest2.touch()
    wrapper = work / "wrapper.log"
    dest3 = out / "wrapper.txt"
    if wrapper.is_file():
        shutil.copyfile(wrapper, dest3)
    else:
        dest3.touch()
    for log_file in sorted(work.glob("*.log")):
        if log_file.name == "wrapper.log":
            continue
        shutil.copyfile(log_file, out / f"extra_{log_file.name}")


def grab_screen(path):
    image = ImageGrab.grab(xdisplay=None)
    image.save(path)


def run_xdotool(args):
    subprocess.run(["xdotool", *args], capture_output=True, text=True, timeout=5, check=True)


def click_pointer(x, y, repeat=1):
    if not 1 <= repeat <= 32:
        raise ValueError("click repeat must be between 1 and 32")
    for index in range(repeat):
        run_xdotool(["mousemove", str(x), str(y)])
        time.sleep(0.1)
        run_xdotool(["mousedown", "1"])
        time.sleep(0.2)
        run_xdotool(["mouseup", "1"])
        if index + 1 < repeat:
            time.sleep(0.15)


def apply_wse2_private_config(path=WSE2_RGL_CONFIG):
    """Disable WSE2 renderer/net threads in the sandbox's private prefix copy.

    The config is written only after bwrap has bound the private compatdata
    copy, so the host prefix and the read-only game directory stay untouched.
    WSE2's threaded renderer drops synthetic X11 clicks under Xvfb.
    """
    if not path.is_file():
        return False
    lines = path.read_text(errors="replace").splitlines()
    seen = set()
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line else ""
        if key in WSE2_PRIVATE_CONFIG_OVERRIDES:
            out.append(f"{key}={WSE2_PRIVATE_CONFIG_OVERRIDES[key]}")
            seen.add(key)
        else:
            out.append(line)
    for key, value in WSE2_PRIVATE_CONFIG_OVERRIDES.items():
        if key not in seen:
            out.append(f"{key}={value}")
    path.write_text("\n".join(out) + "\n")
    return True


def look_relative(dx, dy):
    if type(dx) is not int or type(dy) is not int:
        raise ValueError("look requires two integers")
    if abs(dx) > 2048 or abs(dy) > 2048:
        raise ValueError("look out of range")
    x11 = ctypes.CDLL("libX11.so.6")
    xtst = ctypes.CDLL("libXtst.so.6")
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    display = x11.XOpenDisplay(None)
    if not display:
        raise RuntimeError("cannot open X display for XTest relative motion")
    try:
        xtst.XTestFakeRelativeMotionEvent.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_ulong,
        ]
        x11.XFlush.argtypes = [ctypes.c_void_p]
        xtst.XTestFakeRelativeMotionEvent(display, dx, dy, 0)
        x11.XFlush(display)
    finally:
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        x11.XCloseDisplay(display)


def summarize_probe(profile, processes, udp, engine, windows):
    lines = engine.splitlines()
    map_lines = [line for line in lines if "Starting map " in line]
    battle_lines = [
        line
        for line in map_lines
        if "multiplayer_battle" in line.lower() or "multiplayer_bt" in line.lower()
    ]
    spawn_lines = [
        line
        for line in lines
        if re.search(r"spawn|team [12]|joined the game", line, re.IGNORECASE)
    ]
    server_lines = [
        line
        for line in lines
        if re.search(
            r"server (port|name|started|listening)|current map|current module", line, re.IGNORECASE
        )
    ]
    gpu_lines = [line for line in lines if re.search(r"-- GPU:|GPU:", line)]
    wine_lines = [line for line in lines if re.search(r" - Wine:", line)]
    command_line_lines = [line for line in lines if "Command line:" in line]
    return {
        "process": bool(processes),
        "window": any("mount&blade warband" in title.lower() for title in windows.get("titles", [])),
        "map_lines": map_lines,
        "battle_lines": battle_lines,
        "spawn_lines": spawn_lines,
        "server_lines": server_lines,
        "udp_7240_bound": bool(udp),
        "server_bind_observed": bool(udp)
        or any("server port" in line.lower() for line in server_lines),
        "starting_map_observed": bool(map_lines),
        "native_battle_map_load_observed": bool(battle_lines),
        "gpu_lines": gpu_lines,
        "wine_lines": wine_lines,
        "command_line_lines": command_line_lines,
        "last_log_lines": lines[-15:],
    }


def wine_label(engine):
    match = re.search(r" - Wine:\s*(\S+)", engine)
    if match:
        return f"wine-{match.group(1)}"
    return "proton-8.0"


def terminate(game):
    if game.poll() is not None:
        return "already-exited"
    try:
        os.killpg(os.getpgid(game.pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        game.terminate()
    try:
        game.wait(timeout=5)
        return "sigterm"
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(game.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            game.kill()
        try:
            game.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        return "sigkill"


def capture(
    profile, timeout_s, shot_interval, actions_path, control=False, scene_revision=None
):
    out = Path("/evidence")
    work = Path("/work")
    private_config = (
        apply_wse2_private_config() if profile == "wse2" else False
    )
    executable = EXECUTABLES[profile]
    command = [str(WRAPPER), *COMMANDS[profile]]
    interfaces = [name for _, name in socket.if_nameindex()]
    if interfaces != ["lo"]:
        raise RuntimeError("expected an isolated loopback namespace")
    actions = []
    if actions_path:
        actions = json.loads(Path(actions_path).read_text())
        if not isinstance(actions, list):
            raise ValueError("actions must be a JSON list")
        shutil.copyfile(actions_path, out / "actions.json")
    proton_version = digest_or_none(CONFIG_FILES["proton_version"])
    runtime_versions = digest_or_none(CONFIG_FILES["runtime_versions"])
    config = {
        key: {"path": display_path(path), "sha256": digest_or_none(path)}
        for key, path in CONFIG_FILES.items()
    }
    run = {
        "runner": "wine_no_steam",
        "profile": profile,
        "command": command,
        "wrapper_sha256": digest_or_none(WRAPPER),
        "proton_version": (
            (PROTON / "version").read_text().strip() if (PROTON / "version").is_file() else None
        ),
        "runtime_version": (
            (RUNTIME / "VERSIONS.txt").read_text(errors="replace").splitlines()[0]
            if (RUNTIME / "VERSIONS.txt").is_file()
            else None
        ),
        "interfaces": interfaces,
        "isolation": {
            "network": "loopback-only",
            "interfaces": interfaces,
            "game_dir": "read-only-bind",
            "steam_root": "read-only-bind",
            "runtime_tree": "private-hardlink-copy",
            "compatdata": "private-copy",
            "dev_dri": "dev-bind",
            "libgl_always_software": os.environ.get("LIBGL_ALWAYS_SOFTWARE"),
            "xvfb": "1024x768x24 -nolisten tcp",
            "game_dir_writable": os.access(GAME_DIR, os.W_OK),
        },
        "executable": executable,
        "executable_sha256": digest(GAME_DIR / executable),
        "scene": str(SCENE),
        "scene_revision": scene_revision,
        "scene_sha256": digest(GAME_DIR / SCENE),
        "config": config,
        "private_config": {
            "wse2_rgl_overrides": sorted(WSE2_PRIVATE_CONFIG_OVERRIDES)
            if private_config
            else []
        },
        "proton_version_sha256": proton_version,
        "runtime_versions_sha256": runtime_versions,
        "processes": [],
        "launcher_exit": None,
        "cleanup": None,
        "windows": {"titles": [], "raw_sha256": ""},
        "udp_7240": [],
        "actions": actions,
        "executed_actions": [],
        "environment": {
            key: os.environ.get(key)
            for key in (
                "LIBGL_ALWAYS_SOFTWARE",
                "PROTON_USE_WINED3D",
                "PROTON_LOG",
                "DXVK_LOG_LEVEL",
            )
        },
        "files": {},
        "probe": {},
        "gates": unverified_gates(),
    }
    if Path('/selection.json').is_file():
        from staged_battle import NO_STEAM_DLLS, check_mount

        if profile != 'wse2' or any(os.environ.get(key) != '1' for key in (
                'PROTON_USE_WINED3D', 'LIBGL_ALWAYS_SOFTWARE')):
            raise ValueError('staged Battle requires WSE2 with wined3d software rendering')
        run['staged_export'] = check_mount(Path('/selection.json'), GAME_DIR / SCENE)
        run['staged_export']['checked_before_launch'] = True
        run['run_id'] = str(uuid.uuid4())
        run['capture_kind'] = 'live'
        run['runtime_identity'] = {
            'proton_sha256': proton_version, 'runtime_sha256': runtime_versions,
            'dlls': {name: digest(GAME_DIR / name) for name in NO_STEAM_DLLS},
            'no_steam': True,
        }
        if run['staged_export']['export']['revision'] != scene_revision:
            raise ValueError('mounted export revision mismatch')
    start = time.monotonic()
    deadline = start + timeout_s
    seen_processes = []
    seen_windows = {"titles": [], "raw_sha256": ""}
    seen_udp = []
    udp_snapshot_text = None
    udp_snapshot_elapsed = None
    executed = []
    action_index = 0
    step_started = None
    finished = False
    next_shot = start + shot_interval if shot_interval else None
    shot_counter = 0
    last_shot_path = None
    game = None
    log_handle = None
    try:
        log_handle = (work / "wrapper.log").open("w")
        game = subprocess.Popen(
            command,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            cwd="/work",
            start_new_session=True,
        )
        while True:
            now = time.monotonic()
            elapsed = now - start
            proc_now = find_process(executable)
            if proc_now:
                seen_processes = proc_now
            win_now = read_window_state()
            if win_now["titles"]:
                seen_windows = win_now
            udp_now = read_udp_bindings()
            if udp_now:
                seen_udp = sorted(set(seen_udp) | set(udp_now))
                udp_snapshot_text = read_proc_net("udp")
                udp_snapshot_elapsed = round(elapsed, 2)
            if next_shot is not None and now >= next_shot:
                shot_path = out / f"shot_periodic_{shot_counter:02d}_{int(elapsed)}s.png"
                grab_screen(shot_path)
                last_shot_path = shot_path
                shot_counter += 1
                next_shot = now + shot_interval
            if action_index < len(actions):
                step = actions[action_index]
                if step_started is None:
                    step_started = now
                result = None
                if "wait_window" in step:
                    if win_now["titles"]:
                        result = "window-observed"
                    elif now - step_started >= float(step["wait_window"]):
                        result = "timeout"
                elif "wait_log" in step:
                    if step["wait_log"] in read_engine_text(work):
                        result = "log-observed"
                    elif now - step_started >= float(step.get("timeout", 30)):
                        result = "timeout"
                elif "wait_exit" in step:
                    if game.poll() is not None:
                        result = "exited"
                    elif now - step_started >= float(step["wait_exit"]):
                        result = "timeout"
                elif "wait" in step:
                    if now - step_started >= float(step["wait"]):
                        result = "waited"
                elif "shot" in step:
                    name = re.sub(r"[^A-Za-z0-9_.-]", "_", str(step["shot"]))
                    shot_path = out / f"shot_{name}.png"
                    grab_screen(shot_path)
                    last_shot_path = shot_path
                    result = shot_path.name
                elif "click" in step:
                    x, y = step["click"]
                    repeat = int(step.get("repeat", 1))
                    click_pointer(x, y, repeat)
                    result = f"clicked-x{repeat}" if repeat > 1 else "clicked"
                elif "look" in step:
                    dx, dy = step["look"]
                    look_relative(dx, dy)
                    result = "looked"
                elif "key" in step:
                    run_xdotool(["key", str(step["key"])])
                    result = "key-sent"
                elif "keydown" in step:
                    run_xdotool(["keydown", str(step["keydown"])])
                    result = "key-down"
                elif "keyup" in step:
                    run_xdotool(["keyup", str(step["keyup"])])
                    result = "key-up"
                elif "move" in step:
                    x, y = step["move"]
                    run_xdotool(["mousemove", str(x), str(y)])
                    result = "moved"
                elif "finish" in step:
                    result = "finished"
                else:
                    result = "unknown-step"
                if result is not None:
                    executed.append({"step": step, "result": result, "elapsed": round(elapsed, 2)})
                    action_index += 1
                    step_started = None
                    if result == "finished":
                        finished = True
            if control and action_index >= len(actions) and not finished:
                control_path = work / "control.json"
                if control_path.is_file():
                    try:
                        extra = json.loads(control_path.read_text())
                        if not isinstance(extra, list):
                            raise TypeError("control must be a list")
                    except (OSError, ValueError, TypeError):
                        pass
                    else:
                        control_path.unlink(missing_ok=True)
                        actions.extend(extra)
            if finished:
                break
            if game.poll() is not None:
                break
            if not control and actions and action_index >= len(actions):
                break
            if now >= deadline:
                break
            time.sleep(0.15)
    except Exception as exc:  # noqa: BLE001
        run["launch_error"] = repr(exc)
    finally:
        if game is not None:
            run["cleanup"] = terminate(game)
            run["launcher_exit"] = game.poll()
        if log_handle is not None:
            log_handle.close()
    final_processes = find_process(executable)
    final_windows = read_window_state()
    final_udp = read_udp_bindings()
    processes = seen_processes or final_processes
    windows = seen_windows if seen_windows["titles"] else final_windows
    udp = seen_udp or final_udp
    final_shot = out / "final.png"
    grab_screen(final_shot)
    if last_shot_path is not None and last_shot_path.is_file():
        shutil.copyfile(last_shot_path, out / "screen.png")
    else:
        shutil.copyfile(final_shot, out / "screen.png")
    if udp_snapshot_text is None:
        udp_snapshot_text = read_proc_net("udp")
        udp_snapshot_elapsed = None
    (out / "udp.txt").write_text(udp_snapshot_text)
    (out / "udp6.txt").write_text(read_proc_net("udp6"))
    copy_runtime_logs(out, work)
    engine = (out / "engine.txt").read_text(errors="replace")
    (out / "windows.txt").write_text("\n".join(windows["titles"]) + "\n")
    run["processes"] = processes
    run["final_processes"] = final_processes
    run["windows"] = windows
    run["final_windows"] = final_windows
    run["udp_7240"] = udp
    run["udp_observation_elapsed"] = udp_snapshot_elapsed
    run["wine"] = wine_label(engine)
    run["executed_actions"] = executed
    run["probe"] = summarize_probe(profile, processes, udp, engine, windows)
    if 'staged_export' in run:
        (out / 'load_views.json').write_text(json.dumps({
            'run_id': run['run_id'],
            'views': [{'shot': event['result'], 'elapsed': event['elapsed'],
                       'sha256': digest(out / event['result'])}
                      for event in executed if event['step'].get('load_candidate') is True
                      and 'shot' in event['step'] and (out / event['result']).is_file()],
        }))
    run["files"] = {
        file.name: digest(file)
        for file in sorted(out.iterdir())
        if file.is_file() and file.name != "manifest.json"
    }
    (out / "manifest.json").write_text(json.dumps(run, indent=2) + "\n")


def verified_spawn_shots(out, run, referenced):
    files = run["files"]
    if "actions.json" not in files:
        raise ValueError("missing hashed action plan")
    captured = json.loads((out / "actions.json").read_text())
    actions = run.get("actions")
    events = run.get("executed_actions")
    if not all(isinstance(items, list) for items in (captured, actions, events)):
        raise ValueError("invalid action plan or execution record")

    maps = run["probe"]["map_lines"]
    battle = maps[0].rsplit(" - ", 1)[-1] if len(maps) == 1 else ""
    if not re.fullmatch(r"Starting map multi_scene_1 in mode multiplayer_(bt|battle)", battle):
        raise ValueError("expected one Native Battle map")
    start_elapsed = None
    prefix_matches = True
    candidates = set()
    excluded = set()
    for index, event in enumerate(events):
        if not isinstance(event, dict) or not isinstance(event.get("step"), dict):
            raise ValueError("invalid action plan execution record")
        step = event["step"]
        # JSON comparison distinguishes true from 1, including inside nested steps.
        prefix_matches = (
            prefix_matches
            and index < len(captured)
            and index < len(actions)
            and json.dumps(captured[index], sort_keys=True)
            == json.dumps(actions[index], sort_keys=True)
            == json.dumps(step, sort_keys=True)
        )
        elapsed = event.get("elapsed")
        if type(elapsed) not in (int, float) or not 0 <= elapsed < math.inf:
            raise ValueError("invalid action elapsed time")
        if step.get("wait_log") == battle:
            if start_elapsed is not None or event.get("result") != "log-observed":
                raise ValueError("expected one successful Battle start observation")
            start_elapsed = elapsed
        if "shot" not in step:
            continue
        label = re.sub(r"[^A-Za-z0-9_.-]", "_", str(step["shot"]))
        name = f"shot_{label}.png"
        if name in referenced and not prefix_matches:
            raise ValueError("referenced shot does not match the action plan")
        if event.get("result") != name or name not in files:
            raise ValueError("missing or mismatched shot result")
        after_start = start_elapsed is not None and elapsed > start_elapsed
        if name in referenced and not after_start:
            raise ValueError("expected shot after Battle start")
        if prefix_matches and after_start and step.get("spawn_candidate") is True:
            candidates.add(name)
        else:
            excluded.add(name)
    if start_elapsed is None:
        raise ValueError("missing Battle start observation")

    # A reused filename can cover an earlier menu. Periodic shots have no step.
    candidates -= excluded
    excluded_hashes = {
        sha
        for name, sha in files.items()
        if name.startswith("shot_") and name.endswith(".png") and name not in candidates
    }
    return {name for name in candidates if files[name] not in excluded_hashes}


def verify_spawn_review(out, run, revision, review_path):
    """Check a separate observer's screenshot references against this capture."""
    if not review_path or not review_path.is_file():
        raise ValueError("missing both-team spawn review")
    review = json.loads(review_path.read_text())
    if (
        revision < 0
        or type(run.get("scene_revision")) is not int
        or run["scene_revision"] != revision
        or type(review.get("scene_revision")) is not int
        or review["scene_revision"] != revision
        or review.get("scene_sha256") != run["scene_sha256"]
        or review.get("manifest_sha256") != digest(out / "manifest.json")
    ):
        raise ValueError("stale spawn review or scene revision")
    teams = review.get("teams", {})
    if not isinstance(teams, dict) or set(teams) != {"1", "2"}:
        raise ValueError("expected spawn observations for both teams")
    if not all(isinstance(item, dict) for item in teams.values()):
        raise TypeError("invalid spawn observation")
    fields = ("actor", "observation", "shot", "sha256")
    if all(teams["1"].get(key) == teams["2"].get(key) for key in fields):
        raise ValueError("duplicate spawn observation")
    shots = verified_spawn_shots(out, run, [item.get("shot") for item in teams.values()])
    for team, observation in teams.items():
        name = observation.get("shot")
        detail = observation.get("observation")
        if (
            observation.get("actor") not in ("player", "bot")
            or not isinstance(detail, str)
            or not detail.strip()
            or not isinstance(name, str)
            or name not in shots
            or not re.fullmatch(r"shot_[A-Za-z0-9_.-]+\.png", name)
            or observation.get("sha256") != run["files"][name]
        ):
            raise ValueError(f"missing or stale spawn evidence for team {team}")
        with Image.open(out / name, formats=["PNG"]) as frame:
            if (
                frame.size != (1024, 768)
                or not frame.convert("RGB").crop((32, 32, 992, 736)).getbbox()
            ):
                raise ValueError(f"invalid spawn frame for team {team}")
    return teams


def verify(directory, profile, revision=None, review_path=None):
    out = directory / "evidence"
    run = json.loads((out / "manifest.json").read_text())
    executable = EXECUTABLES[profile]
    if (
        run.get("runner") != "wine_no_steam"
        or run.get("profile") != profile
        or run.get("command", [None])[1:] != COMMANDS[profile]
        or not str(run.get("command", [""])[0]).endswith("/.local/bin/warband-no-steam.sh")
        or run.get("interfaces") != ["lo"]
        or run.get("scene") != str(SCENE)
        or not str(run.get("wine", "")).startswith(("wine-", "proton-"))
    ):
        raise ValueError("wrong runner, profile, command, isolation or scene")
    isolation = run.get("isolation", {})
    if (
        isolation.get("network") != "loopback-only"
        or isolation.get("game_dir") != "read-only-bind"
        or isolation.get("dev_dri") != "dev-bind"
        or isolation.get("game_dir_writable") is not False
    ):
        raise ValueError("unexpected isolation")
    for name in ("executable_sha256", "scene_sha256", "wrapper_sha256"):
        if not re.fullmatch("[0-9a-f]{64}", run.get(name, "")):
            raise ValueError(name)
    if run.get("gates") != unverified_gates():
        raise ValueError("invalid probe gates")
    for name in (
        "screen.png",
        "windows.txt",
        "udp.txt",
        "engine.txt",
        "stored_engine.txt",
        "wrapper.txt",
    ):
        if not (out / name).is_file():
            raise ValueError(f"missing evidence: {name}")
        if run["files"].get(name) != digest(out / name):
            raise ValueError(f"changed evidence: {name}")
    for name, expected in run["files"].items():
        path = out / name
        if not path.is_file() or digest(path) != expected:
            raise ValueError(f"changed evidence: {name}")
    with Image.open(out / "screen.png", formats=["PNG"]) as screen:
        screen.load()
        if screen.size != (1024, 768):
            raise ValueError("unexpected Xvfb size")
    processes = run.get("processes", [])
    if revision is not None:
        if not processes:
            raise ValueError("missing game process for spawn review")
        if "launch_error" in run:
            raise ValueError("cannot review spawns after launch_error")
    if not isinstance(processes, list) or any(
        not isinstance(process, dict)
        or type(process.get("pid")) is not int
        or process["pid"] <= 1
        or not isinstance(process.get("image"), str)
        or re.split(r"[\\/]", process["image"])[-1].lower() != executable.lower()
        for process in processes
    ):
        raise ValueError("wrong process")
    engine = (out / "engine.txt").read_text(errors="replace")
    probe = summarize_probe(profile, processes, run.get("udp_7240", []), engine, run.get("windows", {"titles": []}))
    for key in (
        "map_lines",
        "battle_lines",
        "spawn_lines",
        "server_lines",
        "udp_7240_bound",
        "starting_map_observed",
        "native_battle_map_load_observed",
        "last_log_lines",
    ):
        if run.get("probe", {}).get(key) != probe[key]:
            raise ValueError(f"probe mismatch: {key}")
    if revision is not None:
        probe["reviewed_spawns"] = verify_spawn_review(out, run, revision, review_path)
    result = {
        "profile": profile,
        "launcher_exit": run["launcher_exit"],
        "process_observed": bool(processes),
        "window_observed": probe["window"],
        "udp_7240": run.get("udp_7240", []),
        "engine_lines": len(engine.splitlines()),
        "map_lines": probe["map_lines"],
        "battle_lines": probe["battle_lines"],
        "last_log_lines": probe["last_log_lines"],
        "gates": unverified_gates(),
        "probe": probe,
    }
    if 'staged_export' in run:
        from staged_battle import replay_load

        result['staged_load'] = replay_load(out, run)
    return result


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--capture":
        parser = argparse.ArgumentParser()
        parser.add_argument("--capture", choices=sorted(COMMANDS), required=True)
        parser.add_argument("--timeout", type=float, default=120)
        parser.add_argument("--shot-interval", type=float, default=15)
        parser.add_argument("--actions")
        parser.add_argument("--control", action="store_true")
        parser.add_argument("--scene-revision", type=int)
        args = parser.parse_args()
        capture(
            args.capture,
            args.timeout,
            args.shot_interval,
            args.actions,
            args.control,
            args.scene_revision,
        )
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("directory", type=Path)
        parser.add_argument("profile", choices=sorted(COMMANDS))
        parser.add_argument("--require-spawns", type=int, metavar="REVISION")
        parser.add_argument("--spawn-review", type=Path)
        args = parser.parse_args()
        if args.spawn_review and args.require_spawns is None:
            parser.error("--spawn-review requires --require-spawns REVISION")
        result = verify(
            args.directory, args.profile, args.require_spawns, args.spawn_review
        )
        print(json.dumps(result, indent=2))
