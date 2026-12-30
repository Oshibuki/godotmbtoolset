"""Persistent prototype setup preserves committed work and isolates new requirements."""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest

BACKEND_PATH = Path(__file__).resolve().parents[1] / "godot-map" / "backend.py"
SPEC = importlib.util.spec_from_file_location("project_workflow_backend", BACKEND_PATH)
backend = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(backend)


class ProjectSourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "my prototype"
        self.project.mkdir()
        (self.project / "source.sco").write_bytes(b"original")

    def test_remembered_source_and_missing_source_fallback(self):
        source = self.root / "original scene.sco"
        source.write_bytes(b"original")
        backend.write_local_json(self.project / "launch.json", {
            "schema_version": 1, "source_path": str(source), "brief": "new goal",
        })
        self.assertEqual(backend.project_source(self.project, None), source)
        source.unlink()
        self.assertEqual(backend.project_source(self.project, None), self.project / "source.sco")

    def test_conflicting_source_rejected(self):
        other = self.root / "other.sco"
        other.write_bytes(b"different")
        with self.assertRaises(backend.BackendError) as failure:
            backend.project_source(self.project, other)
        self.assertEqual(failure.exception.code, "source_mismatch")

    def test_invalid_metadata_rejected(self):
        (self.project / "launch.json").write_text("[]")
        with self.assertRaises(backend.BackendError):
            backend.read_launch(self.project)


@unittest.skipUnless(os.environ.get("GMBT_MCP_DLL"), "set GMBT_MCP_DLL for real MCP prototype lifecycle")
class RealProjectWorkflowTests(unittest.TestCase):
    def test_fresh_edit_continue_fork_and_replace(self):
        sdk = Path(os.environ.get("GMBT_DOTNET_SDK", Path.home() / ".cache/godotmbtoolset/spike-451/sdk"))
        native = Path(os.environ.get("GMBT_SCENE", Path.home() / ".steam/steam/steamapps/common/MountBlade Warband/Modules/Native/SceneObj/scn_multi_scene_1.sco"))
        with tempfile.TemporaryDirectory(prefix="prototype workflow ") as directory:
            root = Path(directory)
            source = root / "source scene.sco"
            source.write_bytes(native.read_bytes())
            original_bytes = source.read_bytes()
            options = argparse.Namespace(mcp_dll=os.environ["GMBT_MCP_DLL"], sdk=str(sdk), fork_from=None, brief="Open arena")
            first = root / "arena v1"
            fresh = backend.command_prepare(options, first, source)
            self.assertEqual(fresh["mode"], "fresh")
            move_options = argparse.Namespace(**vars(options), object_id=next(o["id"] for o in fresh["snapshot"]["objects"] if o["kind"] == "Prop"), dx=0.0, dy=1.0, dz=0.0)
            moved = backend.command_commit_move(move_options, first, source)["snapshot"]
            before = {name: (first / name).read_bytes() for name in ("source.sco", "project.json", "journal.json")}
            options.brief = None
            continued = backend.command_prepare(options, first, None)
            self.assertEqual(continued["snapshot"]["revision"], moved["revision"])
            self.assertEqual(continued["snapshot"]["content_hash"], moved["content_hash"])
            with backend.McpSession(options.mcp_dll, first, sdk) as agent:
                agent.initialize()
                agent.call_tool("ask_question", {"expected_revision": moved["revision"], "question": "Old assumptions?"})
                busy_options = argparse.Namespace(**{**vars(options), "fork_from": str(first), "brief": "New goal"})
                with self.assertRaises(backend.BackendError):
                    backend.command_prepare(busy_options, root / "busy fork", None)
            options.fork_from = str(first)
            options.brief = "Replace the central fight"
            second = root / "arena v2"
            forked = backend.command_prepare(options, second, None)
            self.assertEqual(forked["snapshot"]["content_hash"], moved["content_hash"])
            self.assertEqual(forked["snapshot"]["revision"], moved["revision"])
            self.assertEqual(forked["prototype"]["brief"], options.brief)
            self.assertFalse((second / "questions.json").exists())
            self.assertTrue((first / "questions.json").exists())
            for name, content in before.items():
                self.assertEqual((first / name).read_bytes(), content)
            config = json.loads((second / "agent.mcp.json").read_text())["mcpServers"]["godotmbtoolset"]
            self.assertIn(str(second), config["args"])
            self.assertEqual(config["command"], str(sdk.resolve() / "dotnet"))
            self.assertIn("Replace the central fight", (second / "AGENT_BRIEF.md").read_text())
            options.fork_from = None
            options.brief = "Start over entirely"
            reset = backend.command_prepare(options, root / "arena v3", source)
            self.assertEqual(reset["snapshot"]["revision"], 0)
            self.assertEqual(source.read_bytes(), original_bytes)
            with self.assertRaises(backend.BackendError):
                backend.command_prepare(options, second, source)
            source.unlink()
            options.brief = None
            reopened = backend.command_prepare(options, second, None)
            self.assertEqual(reopened["snapshot"]["content_hash"], moved["content_hash"])


if __name__ == "__main__":
    unittest.main()
