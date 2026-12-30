"""Exercise the standard capture and replay with synthetic inputs only."""

import json
import os
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

import wine_acceptance as probe


SERVER_ARGS = ["--config-path", "server.ini", "-r", "Native.txt", "--module", "Native"]
CASES = {
    "native": ("mb_warband.exe", ["-m", "Native"]),
    "wse2": ("mb_warband_wse2.exe", ["--module", "Native", "--no-intro"]),
    "dedicated": ("mb_warband_wse2_dedicated.exe", SERVER_ARGS),
    "dedicated_x64": ("mb_warband_wse2_dedicated_x64.exe", SERVER_ARGS),
}
SCENE = "Modules/Native/SceneObj/scn_multi_scene_1.sco"
START = "Starting map multi_scene_1 in mode multiplayer_bt"


def checksum(data):
    return sha256(data).hexdigest()


class WineProfilesTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.game = self.root / "game"
        self.work = self.root / "work"
        self.out = self.root / "evidence"
        self.home = self.root / "home"
        self.prefix = self.home / "prefix"
        self.wine = self.root / "wine"
        self.wine.write_bytes(b"fake loader")
        for directory in (self.game, self.work, self.out, self.home):
            directory.mkdir()
        self.live = self.work / "rgl_log.txt"
        self.live.touch()
        self.logs = self.work / "Logs"
        self.logs.mkdir()
        (self.game / "rgl_log.txt").hardlink_to(self.live)
        (self.game / "Logs").symlink_to(self.logs, target_is_directory=True)
        (self.game / SCENE).parent.mkdir(parents=True)
        (self.game / SCENE).write_bytes(b"stock fixture")
        for exe, _ in CASES.values():
            (self.game / exe).write_bytes(exe.encode())
        self.udp = self.root / "udp"
        self.udp.write_text("header\n0: 0100007F:1C48\n")
        self.enterContext(patch.multiple(
            probe, GAME_ROOT=self.game, WORK=self.work, EVIDENCE=self.out,
            PROBE_HOME=self.home, UDP=self.udp,
        ))
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.home), "WINEPREFIX": str(self.prefix), "WINEARCH": "win64",
            "WINE": str(self.wine), "LIBGL_ALWAYS_SOFTWARE": "1",
        }, clear=True))
        self.interfaces = self.enterContext(patch.object(probe.socket, "if_nameindex", return_value=[(1, "lo")]))
        self.mount = self.enterContext(patch.object(probe.os, "statvfs", return_value=SimpleNamespace(f_flag=os.ST_RDONLY)))
        self.external = self.enterContext(patch.object(probe, "subprocess"))
        self.external.check_output.return_value = "wine-fixture\n"
        self.external.run.side_effect = self.run_tool
        self.external.Popen.side_effect = self.launch
        self.processes = self.enterContext(patch.object(probe, "find_process"))
        self.enterContext(patch.object(probe.time, "sleep"))
        self.enterContext(patch.object(probe.ImageGrab, "grab", return_value=Image.new("RGB", (1024, 768))))
        self.observed_configs = {}

    def run_tool(self, argv, **kwargs):
        if argv == [str(self.wine), "wineboot", "-i"]:
            self.prefix.mkdir()
        elif argv[0] == "xwininfo":
            return SimpleNamespace(stdout="Mount&Blade Warband\n")
        elif argv[0] not in ("xdotool", str(self.wine.with_name("wineserver"))):
            self.fail("unexpected external command")

    def launch(self, argv, *, cwd, **kwargs):
        self.assertTrue(self.prefix.is_dir())
        for name in ("Native.txt", "server.ini"):
            path = Path(cwd) / name
            if path.is_file():
                self.observed_configs[name] = path.read_bytes()
        self.live.write_text(START)
        self.processes.side_effect = [
            [{"pid": 42, "image": Path(argv[1]).name}], [], [],
        ]
        child = Mock()
        child.poll.side_effect = [None, 0, 0, 0]
        return child

    def capture(self, profile):
        probe.capture(profile)
        return json.loads((self.out / "manifest.json").read_text())

    def check_profile(self, profile):
        exe, args = CASES[profile]
        server = args == SERVER_ARGS
        cwd = self.work if server else self.game
        run = self.capture(profile)
        argv = [str(self.wine), str(self.game / exe), *probe.PROFILES[profile].launch_args]
        self.assertEqual(self.external.Popen.call_args.args[0], argv)
        self.assertEqual(Path(self.external.Popen.call_args.kwargs["cwd"]), cwd)
        self.assertEqual(run["profile"], profile)
        self.assertEqual(run["command"], [exe, *args])
        self.assertEqual(run["argv"], argv)
        self.assertEqual(run["cwd"], str(cwd))
        self.assertEqual(run["executable"], exe)
        self.assertEqual(run["executable_sha256"], checksum(exe.encode()))
        self.assertEqual(run["scene"], SCENE)
        self.assertEqual(run["scene_sha256"], checksum(b"stock fixture"))
        self.assertEqual(run["wine"], "wine-fixture")
        self.assertEqual(run["wine_sha256"], checksum(b"fake loader"))
        self.assertEqual(run["prefix"], {
            "source": "fresh-wineboot", "path": str(self.prefix), "arch": "win64",
            "command": [str(self.wine), "wineboot", "-i"],
        })
        self.assertEqual(run["interfaces"], ["lo"])
        self.assertEqual(run["isolation"]["network"], "loopback-only")
        self.assertEqual(run["isolation"]["game_dir"], "read-only-bind")
        self.assertEqual(run["isolation"]["logs"], "private-bind")
        self.assertEqual(run["config"], {
            name: {"path": str(self.work / name), "sha256": checksum(data)}
            for name, data in self.observed_configs.items()
        })
        if server:
            self.assertEqual(set(self.observed_configs), {"server.ini", "Native.txt"})
            ini = self.observed_configs["server.ini"].decode().splitlines()
            for option in ("bLoopbackServer=true", "sServerAddress=127.0.0.1",
                           "iServerPort=7240", "sLogPath=rgl_log.txt", "bRCONServer=false",
                           "bHttpServerQueries=false"):
                self.assertIn(option, ini)
            self.assertEqual(self.observed_configs["Native.txt"],
                             Path(__file__).with_name("warband_battle.txt").read_bytes())
        else:
            self.assertFalse(self.observed_configs)
            self.assertFalse((self.work / "server.ini").exists())
            self.assertFalse((self.work / "Native.txt").exists())
        self.assertEqual(run["processes"], [{"pid": 42, "image": exe}])
        self.assertEqual(run["probe"]["battle_lines"], [START])
        self.assertTrue(run["probe"]["udp_7240_bound"])
        replay = probe.verify(self.root, profile)
        self.assertTrue(replay["process_observed"])
        self.assertEqual(replay["probe"], run["probe"])
        self.assertEqual(len(run["gates"]), 5)
        self.assertEqual(set(run["gates"].values()), {"NOT VERIFIED"})
        self.assertEqual(replay["gates"], run["gates"])

    def test_native(self):
        self.check_profile("native")

    def test_wse2(self):
        self.check_profile("wse2")

    def test_dedicated(self):
        self.check_profile("dedicated")

    def test_dedicated_x64(self):
        self.check_profile("dedicated_x64")
