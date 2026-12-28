"""Synthetic replay checks. These fixtures provide no in-game evidence."""

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from wine_no_steam import digest, verify_spawn_review


class SpawnReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        self.path = self.out / "review.json"
        line = "Starting map multi_scene_1 in mode multiplayer_bt"
        self.run = {
            "scene_revision": 7,
            "scene_sha256": "a" * 64,
            "probe": {"map_lines": ["12:34:56 - " + line]},
            "executed_actions": [
                {"step": {"wait_log": line}, "result": "log-observed"}
            ],
            "files": {},
        }
        self.review = {"scene_revision": 7, "scene_sha256": "a" * 64, "teams": {}}
        for label, color in (("menu", "blue"), ("1", "red"), ("2", "green")):
            name = f"shot_{label}.png"
            Image.new("RGB", (1024, 768), color).save(self.out / name)
            checksum = digest(self.out / name)
            self.run["files"][name] = checksum
            self.run["executed_actions"].append(
                {
                    "step": {"shot": label, "spawn_candidate": label != "menu"},
                    "result": name,
                }
            )
            if label != "menu":
                self.review["teams"][label] = {
                    "actor": "bot",
                    "observation": "test fixture",
                    "shot": name,
                    "sha256": checksum,
                }
        manifest = self.out / "manifest.json"
        manifest.write_text(json.dumps(self.run))
        self.review["manifest_sha256"] = digest(manifest)

    def replay(self, revision=7):
        self.path.write_text(json.dumps(self.review))
        return verify_spawn_review(self.out, self.run, revision, self.path)

    def test_references(self):
        self.assertEqual(set(self.replay()), {"1", "2"})

    def test_missing_review_or_team(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            verify_spawn_review(self.out, self.run, 7, None)
        del self.review["teams"]["2"]
        with self.assertRaisesRegex(ValueError, "both teams"):
            self.replay()

    def test_stale_identity(self):
        with self.assertRaisesRegex(ValueError, "stale"):
            self.replay(8)
        for key in ("manifest_sha256", "scene_sha256", "scene_revision"):
            original = self.review[key]
            self.review[key] = None
            with self.assertRaisesRegex(ValueError, "stale"):
                self.replay()
            self.review[key] = original

    def test_duplicate_observation(self):
        self.review["teams"]["2"] = self.review["teams"]["1"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.replay()

    def test_blank_frame(self):
        Image.new("RGB", (1024, 768)).save(self.out / "shot_1.png")
        checksum = digest(self.out / "shot_1.png")
        self.run["files"]["shot_1.png"] = checksum
        self.review["teams"]["1"]["sha256"] = checksum
        with self.assertRaisesRegex(ValueError, "invalid spawn frame"):
            self.replay()

    def test_stale_frame(self):
        self.review["teams"]["1"]["sha256"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "team 1"):
            self.replay()

    def test_frozen_menu(self):
        checksum = self.run["files"]["shot_menu.png"]
        self.run["files"]["shot_1.png"] = checksum
        self.review["teams"]["1"]["sha256"] = checksum
        with self.assertRaisesRegex(ValueError, "team 1"):
            self.replay()

    def test_wrong_map_or_timeout(self):
        self.run["executed_actions"][0]["result"] = "timeout"
        with self.assertRaisesRegex(ValueError, "Battle start"):
            self.replay()
        self.run["probe"]["map_lines"] = [
            "Starting map multi_scene_2 in mode multiplayer_bt"
        ]
        with self.assertRaisesRegex(ValueError, "Battle map"):
            self.replay()
