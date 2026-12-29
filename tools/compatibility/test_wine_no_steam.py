"""Synthetic replay checks. These fixtures provide no in-game evidence."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest import mock

from PIL import Image
from wine_no_steam import (
    SCENE,
    apply_wse2_private_config,
    digest,
    look_relative,
    summarize_probe,
    unverified_gates,
    verify,
)

BATTLE = "Starting map multi_scene_1 in mode multiplayer_bt"


class SpawnReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.out = self.directory / "evidence"
        self.out.mkdir()
        self.path = self.directory / "review.json"
        self.plan = [
            {"shot": "menu"},
            {"wait_log": BATTLE},
            {"shot": "faction"},
            {"click": [100, 200]},
            {"shot": "1", "spawn_candidate": True},
            {"shot": "2", "spawn_candidate": True},
            {"key": "Tab"},
        ]
        results = [
            "shot_menu.png",
            "log-observed",
            "shot_faction.png",
            "clicked",
            "shot_1.png",
            "shot_2.png",
        ]
        self.events = [
            {"step": deepcopy(self.plan[i]), "result": result, "elapsed": i + 0.5}
            for i, result in enumerate(results)
        ]
        self.manifest = {
            "runner": "wine_no_steam",
            "profile": "wse2",
            "command": [
                "/fixture/.local/bin/warband-no-steam.sh",
                "wse2",
                "--module",
                "Native",
                "--no-intro",
            ],
            "interfaces": ["lo"],
            "isolation": {
                "network": "loopback-only",
                "game_dir": "read-only-bind",
                "dev_dri": "dev-bind",
                "game_dir_writable": False,
            },
            "wine": "proton-8.0",
            "executable_sha256": "b" * 64,
            "wrapper_sha256": "c" * 64,
            "scene": str(SCENE),
            "scene_revision": 7,
            "scene_sha256": "a" * 64,
            "gates": unverified_gates(),
            "processes": [{"pid": 42, "image": r"C:\game\mb_warband_wse2.exe"}],
            "final_processes": [],
            "launcher_exit": -15,
            "cleanup": "sigterm",
            "windows": {"titles": ["Mount&Blade Warband WSE2"]},
            "udp_7240": ["00000000:1C48"],
            "actions": deepcopy(self.plan),
            "executed_actions": self.events,
        }
        self.write_engine(BATTLE)
        (self.out / "windows.txt").write_text("Mount&Blade Warband WSE2\n")
        (self.out / "udp.txt").write_text("00000000:1C48\n")
        for name in ("stored_engine.txt", "wrapper.txt"):
            (self.out / name).touch()
        for label, color in (
            ("menu", "blue"),
            ("faction", "yellow"),
            ("1", "red"),
            ("2", "green"),
        ):
            Image.new("RGB", (1024, 768), color).save(self.out / f"shot_{label}.png")
        shutil.copyfile(self.out / "shot_2.png", self.out / "screen.png")
        self.teams = {
            team: {
                "actor": "bot",
                "observation": f"fixture actor {team}",
                "shot": f"shot_{team}.png",
                "sha256": digest(self.out / f"shot_{team}.png"),
            }
            for team in ("1", "2")
        }
        self.review = {
            "scene_revision": 7,
            "scene_sha256": "a" * 64,
            "teams": self.teams,
        }

    def write_engine(self, line):
        engine = "12:34:56 - " + line + "\n"
        (self.out / "engine.txt").write_text(engine)
        self.manifest["probe"] = summarize_probe(
            "wse2",
            self.manifest["processes"],
            self.manifest["udp_7240"],
            engine,
            self.manifest["windows"],
        )

    def save(self):
        if self.plan is not None:
            (self.out / "actions.json").write_text(json.dumps(self.plan))
        manifest = self.out / "manifest.json"
        self.manifest["files"] = {
            path.name: digest(path) for path in self.out.iterdir() if path != manifest
        }
        manifest.write_text(json.dumps(self.manifest))
        self.review["manifest_sha256"] = digest(manifest)
        self.path.write_text(json.dumps(self.review))

    def replay(self, revision=7):
        self.save()
        return verify(self.directory, "wse2", revision, self.path)

    def test_references(self):
        strict = self.replay()
        self.assertEqual(strict["probe"]["reviewed_spawns"], self.teams)
        ordinary = verify(self.directory, "wse2")
        self.assertNotIn("reviewed_spawns", ordinary["probe"])
        for report in (strict, ordinary):
            self.assertEqual(len(report["gates"]), 5)
            self.assertEqual(set(report["gates"].values()), {"NOT VERIFIED"})

    def test_missing_review_or_team(self):
        self.save()
        with self.assertRaisesRegex(ValueError, "missing both-team"):
            verify(self.directory, "wse2", 7)
        del self.teams["2"]
        with self.assertRaisesRegex(ValueError, "both teams"):
            self.replay()

    def test_stale_identity(self):
        with self.assertRaisesRegex(ValueError, "stale"):
            self.replay(8)
        for key in ("manifest_sha256", "scene_sha256", "scene_revision"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "stale"):
                self.path.write_text(json.dumps({**self.review, key: None}))
                verify(self.directory, "wse2", 7, self.path)

    def test_missing_or_empty_processes_despite_positive_probe(self):
        del self.manifest["processes"]
        for state in ("missing", "empty"):
            with (
                self.subTest(state=state),
                self.assertRaisesRegex(ValueError, "process"),
            ):
                self.replay()
            self.assertFalse(verify(self.directory, "wse2")["process_observed"])
            self.manifest["processes"] = []

    def test_wrong_process(self):
        for process in (
            {"pid": 1, "image": "mb_warband_wse2.exe"},
            {"pid": 42, "image": "mb_warband.exe"},
        ):
            self.manifest["processes"] = [process]
            with (
                self.subTest(process=process),
                self.assertRaisesRegex(ValueError, "wrong process"),
            ):
                self.replay()

    def test_input_failure_after_both_shots(self):
        self.manifest["launch_error"] = "CalledProcessError: xdotool key Tab"
        with self.assertRaisesRegex(ValueError, "launch_error"):
            self.replay()
        self.assertNotIn("reviewed_spawns", verify(self.directory, "wse2")["probe"])

    def cli(self, *args):
        return subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("wine_no_steam.py")),
                str(self.directory),
                "wse2",
                *args,
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def replay_cli(self):
        self.save()
        ordinary = self.cli()
        self.assertEqual(ordinary.returncode, 0, ordinary.stderr)
        report = json.loads(ordinary.stdout)
        self.assertNotIn("reviewed_spawns", report["probe"])
        self.assertEqual(report["gates"], unverified_gates())
        return self.cli("--require-spawns", "7", "--spawn-review", str(self.path))

    def test_cli_reviews_both_teams(self):
        result = self.replay_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["probe"]["reviewed_spawns"], self.teams)
        self.assertEqual(report["gates"], unverified_gates())

    def rejected_cli(self):
        result = self.replay_cli()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        return result

    def test_cli_rejects_failed_run(self):
        self.manifest["launch_error"] = "xdotool failed"
        result = self.rejected_cli()
        self.assertIn("launch_error", result.stderr)

    def test_cli_rejects_empty_processes(self):
        self.manifest["processes"] = []
        result = self.rejected_cli()
        self.assertIn("process", result.stderr)

    def test_cli_rejects_missing_plan(self):
        self.plan = None
        result = self.rejected_cli()
        self.assertIn("action plan", result.stderr)

    def test_cli_rejects_duplicate_with_note(self):
        self.teams["2"] = {**self.teams["1"], "note": "extra"}
        result = self.rejected_cli()
        self.assertIn("duplicate", result.stderr)

    def test_cli_rejects_shot_at_start(self):
        self.events[4]["elapsed"] = self.events[1]["elapsed"]
        result = self.rejected_cli()
        self.assertIn("after Battle start", result.stderr)

    def test_missing_plan(self):
        self.plan = None
        with self.assertRaisesRegex(ValueError, "action plan"):
            self.replay()

    def test_unhashed_plan(self):
        self.plan = None
        self.save()
        (self.out / "actions.json").write_text(json.dumps(self.manifest["actions"]))
        with self.assertRaisesRegex(ValueError, "action plan"):
            verify(self.directory, "wse2", 7, self.path)

    def test_changed_captured_plan(self):
        self.plan[3]["click"][0] += 1
        with self.assertRaisesRegex(ValueError, "action plan"):
            self.replay()

    def test_changed_manifest_plan(self):
        self.manifest["actions"][3]["click"][0] += 1
        with self.assertRaisesRegex(ValueError, "action plan"):
            self.replay()

    def test_unrecorded_control_shot(self):
        del self.plan[5:]
        with self.assertRaisesRegex(ValueError, "action plan"):
            self.replay()

    def test_control_after_last_reference_cannot_overwrite_it(self):
        step = self.plan.pop()
        self.events.append({"step": step, "result": "key-sent", "elapsed": 6})
        self.assertEqual(self.replay()["probe"]["reviewed_spawns"], self.teams)
        self.manifest["actions"].append(self.plan[4])
        self.events.append({**self.events[4], "elapsed": 7})
        with self.assertRaisesRegex(ValueError, "action plan"):
            self.replay()

    def test_execution_must_match_plan_prefix(self):
        before, click, shots = self.events[:3], self.events[3], self.events[4:]
        for case, events in {
            "inserted": before + [click, click] + shots,
            "skipped": before + shots,
            "reordered": before + [click] + shots[::-1],
            "changed": before + [{**click, "step": {"click": [101, 200]}}] + shots,
        }.items():
            self.manifest["executed_actions"] = events
            with (
                self.subTest(case=case),
                self.assertRaisesRegex(ValueError, "action plan"),
            ):
                self.replay()

    def test_candidate_flag_added_at_replay(self):
        for plan in (self.plan, self.manifest["actions"]):
            del plan[4]["spawn_candidate"]
        with self.assertRaisesRegex(ValueError, "action plan"):
            self.replay()

    def test_only_boolean_true_marks_a_candidate(self):
        self.plan[4]["spawn_candidate"] = 1
        with self.assertRaisesRegex(ValueError, "action plan"):
            self.replay()

    def test_non_candidate_is_ineligible(self):
        for step in (self.plan[4], self.manifest["actions"][4], self.events[4]["step"]):
            del step["spawn_candidate"]
        with self.assertRaisesRegex(ValueError, "team 1"):
            self.replay()

    def test_multiple_starts(self):
        self.write_engine(BATTLE + "\n" + BATTLE)
        with self.assertRaisesRegex(ValueError, "Battle map"):
            self.replay()

    def test_repeated_start_observation(self):
        for plan in (self.plan, self.manifest["actions"]):
            plan.insert(2, {"wait_log": BATTLE})
        self.events.insert(2, {**self.events[1], "elapsed": 2})
        with self.assertRaisesRegex(ValueError, "Battle start"):
            self.replay()

    def test_wrong_map(self):
        self.write_engine(BATTLE.replace("scene_1", "scene_2"))
        with self.assertRaisesRegex(ValueError, "Battle map"):
            self.replay()

    def test_battle_start_must_match_the_whole_message(self):
        message = "Not " + BATTLE
        self.write_engine(message)
        for step in (self.plan[1], self.manifest["actions"][1], self.events[1]["step"]):
            step["wait_log"] = message
        with self.assertRaisesRegex(ValueError, "Battle map"):
            self.replay()

    def test_timeout(self):
        self.events[1]["result"] = "timeout"
        with self.assertRaisesRegex(ValueError, "Battle start"):
            self.replay()

    def test_invalid_elapsed(self):
        for index in (1, 5):
            event = self.events[index]
            original = event.pop("elapsed")
            for value in (None, -1, float("inf"), float("nan"), True, "3"):
                if value is not None:
                    event["elapsed"] = value
                with (
                    self.subTest(index=index, value=value),
                    self.assertRaisesRegex(ValueError, "elapsed"),
                ):
                    self.replay()
            event["elapsed"] = original

    def test_shot_not_later_than_start(self):
        start = self.events[1]["elapsed"]
        for value in (start, start - 1):
            self.events[4]["elapsed"] = value
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ValueError, "after Battle start"),
            ):
                self.replay()

    def test_wrong_shot_result(self):
        self.events[5]["result"] = "shot_1.png"
        with self.assertRaisesRegex(ValueError, "shot result"):
            self.replay()

    def test_pre_start_candidate(self):
        for step in (self.plan[0], self.manifest["actions"][0], self.events[0]["step"]):
            step["spawn_candidate"] = True
        self.teams["1"].update(
            shot="shot_menu.png", sha256=digest(self.out / "shot_menu.png")
        )
        with self.assertRaisesRegex(ValueError, "after Battle start"):
            self.replay()

    def test_frozen_menu(self):
        for name in ("shot_menu.png", "shot_faction.png"):
            shutil.copyfile(self.out / name, self.out / "shot_1.png")
            self.teams["1"]["sha256"] = digest(self.out / "shot_1.png")
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "team 1"):
                self.replay()

    def test_copy_of_flagged_pre_start_shot(self):
        for step in (self.plan[0], self.manifest["actions"][0], self.events[0]["step"]):
            step["spawn_candidate"] = True
        shutil.copyfile(self.out / "shot_menu.png", self.out / "shot_2.png")
        self.teams["2"]["sha256"] = digest(self.out / "shot_2.png")
        with self.assertRaisesRegex(ValueError, "team 2"):
            self.replay()

    def test_noncandidate_after_reviewed_shots(self):
        step = {"shot": "roster"}
        self.plan[-1] = self.manifest["actions"][-1] = step
        self.events.append({"step": step, "result": "shot_roster.png", "elapsed": 7})
        shutil.copyfile(self.out / "shot_1.png", self.out / "shot_roster.png")
        with self.assertRaisesRegex(ValueError, "team 1"):
            self.replay()

    def test_copy_of_periodic_shot(self):
        shutil.copyfile(self.out / "shot_1.png", self.out / "shot_periodic_00_0s.png")
        with self.assertRaisesRegex(ValueError, "team 1"):
            self.replay()

    def test_independent_observations_in_one_frame(self):
        self.teams["2"].update(shot="shot_1.png", sha256=self.teams["1"]["sha256"])
        self.assertEqual(self.replay()["probe"]["reviewed_spawns"], self.teams)

    def test_duplicate_observation(self):
        for metadata in ({}, {"note": "extra"}):
            self.teams["2"] = {**self.teams["1"], **metadata}
            with (
                self.subTest(metadata=metadata),
                self.assertRaisesRegex(ValueError, "duplicate"),
            ):
                self.replay()

    def test_blank_frame(self):
        Image.new("RGB", (1024, 768)).save(self.out / "shot_1.png")
        self.teams["1"]["sha256"] = digest(self.out / "shot_1.png")
        with self.assertRaisesRegex(ValueError, "invalid spawn frame"):
            self.replay()

    def test_stale_frame(self):
        self.teams["1"]["sha256"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "team 1"):
            self.replay()

    def test_reviewed_spawns_never_promote_gates(self):
        result = self.replay()
        self.assertEqual(result["probe"]["reviewed_spawns"], self.teams)
        self.assertEqual(result["gates"], unverified_gates())
        self.assertEqual(result["gates"]["G3_battle_and_both_teams"], "NOT VERIFIED")


class PrivateConfigTest(unittest.TestCase):
    def test_disables_threads_and_preserves_other_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "rgl_config.ini"
            path.write_text(
                "first=true\nbThreadedRenderer=true\niNumTaskThreads=8\nlast=keep\n"
            )
            self.assertTrue(apply_wse2_private_config(path))
            text = path.read_text()
            self.assertIn("first=true\n", text)
            self.assertIn("last=keep\n", text)
            self.assertIn("bThreadedRenderer=false\n", text)
            self.assertIn("iNumTaskThreads=1\n", text)
            self.assertIn("bUseWSE2Effect=false\n", text)
            self.assertNotIn("true\niNumTaskThreads", text)
            self.assertTrue(apply_wse2_private_config(path))
            self.assertEqual(path.read_text(), text)

    def test_missing_config_is_untouched(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "missing.ini"
            self.assertFalse(apply_wse2_private_config(path))
            self.assertFalse(path.exists())


class LookActionTest(unittest.TestCase):
    def test_relative_motion_uses_xtest(self):
        events = []

        class FakeDisplay:
            pass

        def fake_cdll(name):
            lib = mock.MagicMock()

            def motion(display, dx, dy, delay):
                events.append((name, display, dx, dy, delay))

            lib.XTestFakeRelativeMotionEvent.side_effect = motion
            if name == "libX11.so.6":
                lib.XOpenDisplay.return_value = FakeDisplay()
            return lib

        with mock.patch("wine_no_steam.ctypes.CDLL", side_effect=fake_cdll):
            look_relative(300, 0)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0][0], "libXtst.so.6")
        self.assertEqual(events[0][2:], (300, 0, 0))

    def test_validation_and_display_requirement(self):
        for value in ((1.5, 0), (0, "1"), (True, 0), (2049, 0)):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "look"):
                look_relative(*value)
        with mock.patch("wine_no_steam.ctypes.CDLL") as cdll:
            cdll.return_value.XOpenDisplay.return_value = None
            with self.assertRaisesRegex(RuntimeError, "X display"):
                look_relative(1, 2)
