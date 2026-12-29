#!/usr/bin/env python3
"""Drive the throwaway CLI and print only deterministic, sanitized acceptance facts."""

import argparse
import hashlib
import json
import select
import shutil
import subprocess
import sys
import uuid
from pathlib import Path


SOURCE_HASH = "75c0e449a7efe0341aea90bb22391a4e4869c70adcda58eff8f68b1fa5801d3f"
MOVED_HASH = "9c7ace09a82a8dc5d3ee5d31424d40ccba84d614701288dd7586b3bd647e31d7"
INITIAL_CONTENT_HASH = "218ff0e2b227c96fc8e7a718978d37be4a0e66f19af14fdec127e6118a87fe32"
MOVED_CONTENT_HASH = "6853b50633bc2e16bbb3dafa38acc60326ff2c6dd1b7b249ae4e9b502578d807"
NATIVE_GATES = {"G1": "PASS", **{f"G{i}": "NOT VERIFIED" for i in range(2, 6)}}
OTHER_GATES = {f"G{i}": "NOT VERIFIED" for i in range(1, 6)}


class Failure(Exception):
    pass


def check(condition, label):
    if not condition:
        raise Failure(label)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def journal_snapshot(path):
    data = path.read_bytes()
    return data, path.stat().st_mtime_ns, hashlib.sha256(data).hexdigest()


class Driver:
    def __init__(self, repo, sdk, source):
        self.process = subprocess.Popen(
            ["bash", str(repo / "tools/mvp-prototype/run.sh"), "--sdk", str(sdk), "--source", str(source)],
            cwd=repo, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1,
        )
        self.project = None

    def ask(self, command):
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()
        while True:
            if not select.select([self.process.stdout], [], [], 120)[0]:
                raise Failure(command + " timed out")
            line = self.process.stdout.readline()
            if not line:
                raise Failure(command + " reached EOF")
            line = line.rstrip("\n")
            if line.startswith("project: "):
                self.project = Path(line.removeprefix("project: "))
            if not line.startswith("MVP "):
                continue
            result = json.loads(line[4:])
            check(result["command"] != "error", command + " returned " + result.get("code", "error"))
            return result

    def quit(self):
        self.process.stdin.write("quit\n")
        self.process.stdin.flush()
        self.process.stdin.close()
        check(self.process.wait(timeout=15) == 0, "CLI exit status")
        check(not self.process.stderr.read(), "CLI stderr")

    def stop(self):
        if self.process.returncode is None:
            self.process.kill()
            self.process.communicate(timeout=10)


def accept(repo, sdk, source):
    source_hash = digest(source)
    native = source_hash == SOURCE_HASH
    driver = Driver(repo, sdk, source)
    try:
        initial = driver.ask("summary")
        check(initial["revision"] == 0, "initial revision")
        check(not initial["validation"]["ai_mesh_stale"], "initial AI mesh state")
        if native:
            check(initial["object_count"] == 624, "Native object count")
            check(initial["kind_counts"] == {"Prop": 212, "Entry": 89, "Plant": 323}, "Native kind counts")
            check(initial["content_hash"] == INITIAL_CONTENT_HASH, "Native initial content hash")
        check(driver.project is not None, "project path banner")
        projects = repo / ".temp" / "mvp-prototype" / "projects"
        check(driver.project.parent == projects and driver.project.is_dir() and not driver.project.is_symlink(),
              "random project location")
        journal = driver.project / "journal.json"
        initial_journal = journal_snapshot(journal)

        first = driver.ask("props")
        check(first["limit"] == 20 and first["offset"] == 0, "default bounded page")
        check(1 <= len(first["objects"]) <= 20 and first["total"] >= len(first["objects"]), "bounded props")
        check(first["revision"] == 0 and all(obj["kind"] == "Prop" for obj in first["objects"]), "prop page state")
        if native:
            check(first["total"] == 212 and len(first["objects"]) == 20 and first["next_offset"] == 20,
                  "Native prop page")
        if first["has_more"]:
            second = driver.ask("next")
            check(second["offset"] == first["next_offset"] and len(second["objects"]) <= 20, "next page")
            check(not {obj["id"] for obj in first["objects"]} & {obj["id"] for obj in second["objects"]},
                  "stable page boundary")
        again = driver.ask("offset 0")
        check(again["objects"] == first["objects"], "offset page replay")
        check(journal_snapshot(journal) == initial_journal, "read-only journal")
        original = again["objects"][0]

        preview = driver.ask("move 1 0.125 0 0")
        expected = dict(original["position"])
        expected["x"] += 0.125
        check(preview["revision"] == 0 and preview["original"] == original["position"], "preview base")
        check(preview["candidate"] == expected and preview["object_id"] == original["id"], "relative move")
        check(preview["content_hash"] != initial["content_hash"], "preview candidate hash")
        check(preview["ai_mesh_stale"] and preview["validation"]["ai_mesh_stale"], "preview AI mesh stale")
        check(journal_snapshot(journal) == initial_journal, "preview journal unchanged")
        during = driver.ask("summary")
        check(during["revision"] == 0 and during["content_hash"] == initial["content_hash"],
              "preview committed state unchanged")
        check(journal_snapshot(journal) == initial_journal, "preview summary journal unchanged")

        committed = driver.ask("commit")
        check(committed["revision"] == 1 and committed["content_hash"] == preview["content_hash"], "commit revision")
        check(committed["validation"]["ai_mesh_stale"], "commit AI mesh stale")
        check(committed["page"]["objects"][0]["id"] == original["id"], "committed object identity")
        check(committed["page"]["objects"][0]["position"] == preview["candidate"], "committed position")
        if native:
            check(committed["content_hash"] == MOVED_CONTENT_HASH, "Native moved content hash")
        committed_journal = journal_snapshot(journal)
        check(committed_journal != initial_journal, "commit journal publication")
        check(len(json.loads(committed_journal[0])["Entries"]) == 1, "commit journal entry")

        exported = driver.ask("export")
        report = exported["report"]
        check(exported["validated"] and report["revision"] == 1, "immediate export validation")
        check(report["content_hash"] == committed["content_hash"], "export committed hash")
        check(report["validation"] == committed["validation"], "export validation state")
        artifact = Path(exported["artifact_path"])
        manifest = Path(exported["validation_path"])
        run = driver.project / ("staging-" + str(uuid.UUID(report["run_id"])))
        check(artifact == run / report["artifact"] and manifest == run / "validation.json", "staging paths")
        check(artifact.is_file() and not artifact.is_symlink() and manifest.is_file(), "retained export files")
        staged_hash = digest(artifact)
        check(staged_hash == report["staged_sha256"], "disk SCO hash")
        check(json.loads(manifest.read_text()) == report, "validation.json consistency")
        expected_gates = NATIVE_GATES if native else OTHER_GATES
        check(report["gates"] == expected_gates, "export gates")
        if native:
            check(staged_hash == MOVED_HASH and report["source_sha256"] == SOURCE_HASH, "Native export hashes")
        check(journal_snapshot(journal) == committed_journal, "export journal unchanged")

        undone = driver.ask("undo")
        check(undone["revision"] == 2 and undone["content_hash"] == initial["content_hash"], "undo revision and hash")
        check(not undone["validation"]["ai_mesh_stale"], "undo AI mesh state")
        check(undone["page"]["objects"][0]["position"] == original["position"], "undo position")
        check(len(json.loads(journal.read_text())["Entries"]) == 2, "undo journal entry")
        driver.quit()
        check(digest(source) == source_hash, "source SCO unchanged")
        check(digest(artifact) == staged_hash and json.loads(manifest.read_text()) == report, "export retained")

        return {
            "status": "PASS",
            "native_sample": native,
            "object_count": initial["object_count"],
            "prop_count": first["total"],
            "page_limit": first["limit"],
            "revisions": {"preview": preview["revision"], "commit": committed["revision"], "undo": undone["revision"]},
            "source_sha256": source_hash,
            "staged_sha256": staged_hash,
            "content_restored": undone["content_hash"] == initial["content_hash"],
            "position_restored": undone["page"]["objects"][0]["position"] == original["position"],
            "source_unchanged": True,
            "export_validate_match": True,
            "ai_mesh_stale": {"preview": True, "commit": True, "undo": False},
            "gates": report["gates"],
            "verified": [
                "real CLI stdio vertical slice", "bounded props and stable paging",
                "preview leaves revision and journal unchanged", "commit and immediate disk validation",
                "undo restores content and position", "source remains read-only", "exports retained in repo temp",
            ],
        }
    finally:
        driver.stop()


def main():
    parser = argparse.ArgumentParser(description="THROWAWAY headless MVP acceptance")
    parser.add_argument("--sdk")
    parser.add_argument("--source")
    args = parser.parse_args()
    if not args.sdk or not args.source:
        print("MVP ACCEPT NOT RUN: explicit --sdk and --source are required.", file=sys.stderr)
        return 2
    sdk = Path(args.sdk).resolve()
    source = Path(args.source).resolve()
    if not (sdk / "dotnet").is_file() or not (sdk / "dotnet").stat().st_mode & 0o111 or not source.is_file() or not shutil.which("bwrap"):
        print("MVP ACCEPT NOT RUN: executable SDK, readable source SCO and bwrap are required.", file=sys.stderr)
        return 2
    repo = Path(__file__).resolve().parents[2]
    try:
        summary = accept(repo, sdk, source)
    except (Failure, KeyError, ValueError, OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        print(f"MVP ACCEPT FAILED: {error}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
