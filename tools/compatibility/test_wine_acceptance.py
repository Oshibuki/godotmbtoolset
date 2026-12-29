"""Replay synthetic capture output. Never invoke Wine or read a game installation."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy

import test_wine_profiles as fixtures
import wine_acceptance as probe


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
                run["cwd"] = "/work" if run["config"] else "/game"
                run["prefix"]["path"] = "/probe-home/prefix"
                for name, entry in run["config"].items():
                    entry["path"] = "/work/" + name
                cmd = [sys.executable, "-B", probe.__file__, str(root), profile]
                self.save(case, run)
                result = subprocess.run(cmd, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["probe"], run["probe"])
                self.assertEqual(report["gates"], probe.unverified_gates())
                run["processes"] = []
                self.save(case, run)
                result = subprocess.run(cmd, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("process", result.stderr)
                case.doCleanups()
