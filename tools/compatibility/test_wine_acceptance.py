"""Exercise the shell launcher and replay captures without Wine or game files."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import test_wine_profiles as fixtures
import wine_acceptance as probe


class ShellLauncherTest(unittest.TestCase):
    def test_namespace_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / "home"
            stubs = root / "bin"
            home.mkdir()
            stubs.mkdir()
            bwrap_args = root / "bwrap.args"
            replay_args = root / "replay.args"
            bwrap = stubs / "bwrap"
            bwrap.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$BWRAP_ARGS\"\n")
            python = stubs / "python3"
            python.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$REPLAY_ARGS\"\n")
            bwrap.chmod(0o755)
            python.chmod(0o755)
            env = {
                "HOME": str(home),
                "PATH": os.pathsep.join((str(stubs), "/usr/bin", "/bin")),
                "BWRAP_ARGS": str(bwrap_args),
                "REPLAY_ARGS": str(replay_args),
            }
            launcher = Path(probe.__file__).with_name("wine_acceptance.sh")
            result = subprocess.run(
                ["bash", str(launcher), "native"],
                capture_output=True, text=True, timeout=10, env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(result.stdout.splitlines()), 1)
            run = Path(result.stdout.strip())
            self.assertEqual(run.parent, home / ".cache/godotmbtoolset/spike-451")

            args = bwrap_args.read_text().splitlines()
            settings = {
                args[index + 1]: args[index + 2]
                for index, arg in enumerate(args[:-2]) if arg == "--setenv"
            }
            expected = {
                "HOME": "/probe-home",
                "WINEPREFIX": "/probe-home/prefix",
                "WINE": "/opt/deepin-wine11-stable/bin/wine",
                "XDG_RUNTIME_DIR": "/probe-home",
            }
            self.assertEqual({key: settings.get(key) for key in expected}, expected)
            self.assertTrue((run / "passwd").read_text().endswith(":/probe-home:/bin/bash\n"))

            bindings = [
                (args[index], args[index + 1], args[index + 2])
                for index, arg in enumerate(args[:-2]) if arg in ("--bind", "--ro-bind")
            ]
            game = home / ".local/share/Steam/steamapps/common/MountBlade Warband"
            expected_bindings = (
                ("--bind", str(run / "home"), "/probe-home"),
                ("--bind", str(run / "evidence"), "/evidence"),
                ("--bind", str(run / "work"), "/work"),
                ("--ro-bind", str(game), "/game"),
                ("--bind", str(run / "work/rgl_log.txt"), "/game/rgl_log.txt"),
                ("--bind", str(run / "work/Logs"), "/game/Logs"),
                ("--ro-bind", str(launcher.with_name("wine_acceptance.py")), "/driver.py"),
            )
            for binding in expected_bindings:
                with self.subTest(binding=binding):
                    self.assertIn(binding, bindings)
            for option in ("--unshare-all", "--clearenv", "--new-session", "--die-with-parent"):
                self.assertIn(option, args)
            self.assertNotIn("--share-net", args)
            self.assertEqual(args[args.index("xvfb-run"):], [
                "xvfb-run", "-a", "-s", "-screen 0 1024x768x24 -nolisten tcp",
                "python3", "-B", "/driver.py", "--capture", "native",
            ])
            self.assertEqual(replay_args.read_text().splitlines(), [
                "-B", str(launcher.with_name("wine_acceptance.py")), str(run), "native",
            ])


class ReplayTest(unittest.TestCase):
    def record(self, profile):
        case = fixtures.WineProfilesTest()
        self.addCleanup(case.doCleanups)
        case.setUp()
        (case.game / "steam_api.dll").write_bytes(b"fixture")
        (case.game / "steam_api.dll.bak").write_bytes(b"backup")

        def launch(*args, **kwargs):
            (case.logs / "rgl_log_1.txt").write_text("stored")
            return case.launch(*args, **kwargs)

        case.external.Popen.side_effect = launch
        return case, case.capture(profile)

    def save(self, case, run):
        (case.out / "manifest.json").write_text(json.dumps(run))

    def test_manifest_changes(self):
        case, original = self.record("native")
        changes = [
            ("runner", "other", "runner"),
            ("schema_version", True, "schema_version"),
            ("profile", "wse2", "profile"),
            ("command", ["mb_warband.exe"], "command"),
            ("argv", original["argv"] + ["-extra"], "argv"),
            ("cwd", "/work", "cwd"),
            ("executable", "other.exe", "executable"),
            ("scene", "other.sco", "scene"),
            ("scene_sha256", "A" * 64, "scene_sha256"),
            ("executable_sha256", None, "executable_sha256"),
            ("wine_sha256", "bad", "wine_sha256"),
            ("wine", "other", "wine"),
            ("prefix.source", "reused", "prefix"),
            ("prefix.command", ["other"], "prefix"),
            ("interfaces", ["lo", "eth0"], "interfaces"),
            ("isolation.network", "external", "isolation"),
            ("isolation.game_dir", "writable", "isolation"),
            ("config", {"server.ini": {}}, "config"),
            ("processes", [], "process"),
            ("processes", [{"pid": 1, "image": "mb_warband.exe"}], "process"),
            ("processes", [{"pid": 2.5, "image": "mb_warband.exe"}], "process"),
            ("processes", [{"pid": 42, "image": "other.exe"}], "process"),
            ("processes", original["processes"] * 2, "process"),
            ("steam_dlls.no_steam", "unknown", "steam_dlls"),
            ("steam_dlls.sha256", {"steam_api.dll": "bad"}, "steam_dlls"),
            ("steam_dlls.sha256", {"other.dll": "a" * 64}, "steam_dlls"),
            ("udp_7240", [], "udp_7240"),
            ("windows.titles", [], "windows"),
            ("probe.process", 1, "probe"),
            ("gates", {}, "gates"),
            ("launcher_exit", False, "launcher_exit"),
            ("files", {}, "files"),
        ]
        for path, value, reason in changes:
            with self.subTest(path=path, value=value):
                run = deepcopy(original)
                parent, _, key = path.rpartition(".")
                (run[parent] if parent else run)[key] = value
                self.save(case, run)
                with self.assertRaisesRegex(ValueError, reason):
                    probe.verify(case.root, "native")

    def test_rehashed_observations(self):
        case, original = self.record("native")
        for name, reason in (("engine.txt", "probe"), ("windows.txt", "windows"), ("udp.txt", "udp_7240")):
            with self.subTest(name=name):
                path = case.out / name
                before = path.read_bytes()
                path.write_bytes(b"")
                run = deepcopy(original)
                run["files"][name] = probe.digest(path)
                self.save(case, run)
                with self.assertRaisesRegex(ValueError, reason):
                    probe.verify(case.root, "native")
                path.write_bytes(before)

    def test_missing_fields(self):
        case, original = self.record("wse2")
        for key in original:
            with self.subTest(key=key):
                run = original.copy()
                del run[key]
                self.save(case, run)
                with self.assertRaises(ValueError):
                    probe.verify(case.root, "wse2")

    def test_files(self):
        case, run = self.record("wse2")
        self.assertTrue(probe.verify(case.root, "wse2")["process_observed"])
        for name in run["files"]:
            with self.subTest(name=name):
                file = case.out / name
                data = file.read_bytes()
                file.write_bytes(data + b"x")
                with self.assertRaisesRegex(ValueError, "changed evidence"):
                    probe.verify(case.root, "wse2")
                file.unlink()
                with self.assertRaisesRegex(ValueError, "missing evidence"):
                    probe.verify(case.root, "wse2")
                file.write_bytes(data)
        (case.out / "extra").touch()
        with self.assertRaisesRegex(ValueError, "files"):
            probe.verify(case.root, "wse2")
        (case.out / "extra").unlink()
        file = case.out / "wine.txt"
        file.rename(case.root / "copy")
        file.symlink_to(case.root / "copy")
        with self.assertRaisesRegex(ValueError, "wine.txt"):
            probe.verify(case.root, "wse2")

    def test_dedicated_configs(self):
        for profile in ("dedicated", "dedicated_x64"):
            case, run = self.record(profile)
            for name in ("server.ini", "Native.txt"):
                with self.subTest(profile=profile, name=name):
                    file = case.work / name
                    original = file.read_bytes()
                    for key in ("path", "sha256"):
                        changed = deepcopy(run)
                        changed["config"][name][key] = "wrong"
                        self.save(case, changed)
                        with self.assertRaisesRegex(ValueError, "config"):
                            probe.verify(case.root, profile)
                    self.save(case, run)
                    file.unlink()
                    with self.assertRaisesRegex(ValueError, name):
                        probe.verify(case.root, profile)
                    file.write_bytes(original + b"\nbLoopbackServer=false\n")
                    changed = deepcopy(run)
                    changed["config"][name]["sha256"] = probe.digest(file)
                    self.save(case, changed)
                    with self.assertRaisesRegex(ValueError, name):
                        probe.verify(case.root, profile)
                    file.write_bytes(original)
                    self.save(case, run)
                    self.assertTrue(probe.verify(case.root, profile)["process_observed"])
            case.doCleanups()

    def test_cli(self):
        for profile in fixtures.CASES:
            with self.subTest(profile=profile):
                case, run = self.record(profile)
                root = case.root
                # The capture fixture substitutes temporary paths for the namespace mounts.
                run["argv"][1] = "/game/" + run["executable"]
                config_names = {name for name, _ in probe.PROFILES[profile].configs}
                run["argv"] = [run["argv"][0], "/game/" + run["executable"], *(
                    "Z:\\work\\" + arg if arg in config_names else arg
                    for arg in probe.PROFILES[profile].args
                )]
                run["cwd"] = "/work" if run["config"] else "/game"
                run["prefix"]["path"] = "/probe-home/prefix"
                for name, entry in run["config"].items():
                    entry["path"] = "/work/" + name
                cmd = [sys.executable, "-B", probe.__file__, str(root), profile]
                # The capture fixture clears os.environ; preserve this interpreter's module search path.
                env = dict(os.environ)
                env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(filter(None, sys.path)))
                self.save(case, run)
                result = subprocess.run(cmd, capture_output=True, text=True, env=env)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["probe"], run["probe"])
                self.assertEqual(report["gates"], probe.unverified_gates())
                run["processes"] = []
                self.save(case, run)
                result = subprocess.run(cmd, capture_output=True, text=True, env=env)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("process", result.stderr)
                case.doCleanups()
