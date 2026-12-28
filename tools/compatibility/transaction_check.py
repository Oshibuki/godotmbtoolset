"""Replay and validate the pure C# transaction-boundary evidence."""

import argparse
import hashlib
import json
import sys
from pathlib import Path


def require(condition, label):
    if not condition:
        raise ValueError(label)


def snapshot(evidence, name):
    return next(event for event in evidence["events"] if event["name"] == name)


def content_hash(state):
    object_id = state["objectId"]
    position = state["position"]
    canonical = f"{object_id}|{position[0]}|{position[1]}|{position[2]}"
    return hashlib.sha256(canonical.encode()).hexdigest()


def check_state(state, label):
    require(state["contentHash"] == content_hash(state), f"{label} content hash")
    require(len(state["position"]) == 3, f"{label} position shape")


def check(directory: Path):
    evidence = json.loads((directory / "transaction-evidence.json").read_text())
    require(evidence["schemaVersion"] == 1, "schema version")
    require(evidence["fixture"] == "pure-csharp-transaction-boundary", "fixture name")
    require(evidence["engineIndependent"] is True, "engine independence")
    require(evidence["formalMapCore"] is False, "formal map core boundary")

    contract = evidence["contract"]
    require(contract == {
        "interruptionCreatesCommit": False,
        "interruptionKeepsRevision": True,
        "interruptionKeepsHash": True,
        "commitAdvancesRevisionBy": 1,
        "undoAdvancesRevisionBy": 1,
        "undoRestoresContentHash": True,
        "headlessSkipsProjection": True,
    }, "transaction contract")

    initial = evidence["initial"]
    final = evidence["final"]
    for event in evidence["events"]:
        check_state(event["canonical"], f"{event['name']} canonical")
        check_state(event["projection"], f"{event['name']} projection")
    for entry in evidence["journal"]:
        before = {
            "objectId": entry["beforeObjectId"],
            "position": entry["beforePosition"],
            "contentHash": entry["beforeHash"],
        }
        after = {
            "objectId": entry["objectId"],
            "position": entry["position"],
            "contentHash": entry["afterHash"],
        }
        check_state(before, f"{entry['kind']} before")
        check_state(after, f"{entry['kind']} after")
        require(entry["toRevision"] > entry["fromRevision"], f"{entry['kind']} revision order")
    require(
        [event["name"] for event in evidence["events"]]
        == [
            "baseline",
            "connected_projection_applied",
            "connected_interrupted",
            "connected_projection_rebuilt",
            "headless_commit",
            "headless_commit_for_undo",
            "undo",
        ],
        "event sequence",
    )
    require(initial == {
        "objectId": "wall-17",
        "position": [1, 0, 0],
        "revision": 7,
        "contentHash": initial["contentHash"],
    }, "initial state shape")
    require(len(initial["contentHash"]) == 64, "initial hash")

    interrupted = snapshot(evidence, "connected_interrupted")
    rebuilt = snapshot(evidence, "connected_projection_rebuilt")
    require(interrupted["canonical"] == snapshot(evidence, "baseline")["canonical"], "interrupted canonical")
    require(interrupted["canonical"]["revision"] == 7, "interrupted revision")
    require(interrupted["canonical"]["contentHash"] == initial["contentHash"], "interrupted hash")
    require(interrupted["journalEntries"] == 0, "interrupted journal")
    require(rebuilt["projection"] == rebuilt["canonical"], "projection rebuild")
    require(rebuilt["projection"]["position"] == [1, 0, 0], "projection restored position")

    commits = [event for event in evidence["events"] if event["name"] in ("headless_commit", "headless_commit_for_undo")]
    require(len(commits) == 2, "headless commit count")
    require(commits[0]["canonical"]["position"] == [2, 0, 0], "first commit position")
    require(commits[0]["canonical"]["revision"] == 8, "first commit revision")
    require(commits[0]["journalEntries"] == 1, "first commit journal")
    require(commits[1]["canonical"]["position"] == [3, 0, 0], "second commit position")
    require(commits[1]["canonical"]["revision"] == 9, "second commit revision")
    require(commits[1]["journalEntries"] == 2, "second commit journal")
    require(all(event["projection"] == rebuilt["projection"] for event in commits), "headless projection unchanged")

    undo = snapshot(evidence, "undo")
    require(undo["canonical"]["position"] == [2, 0, 0], "undo position")
    require(undo["canonical"]["revision"] == 10, "undo revision")
    require(undo["canonical"]["contentHash"] == commits[0]["canonical"]["contentHash"], "undo hash")
    require(undo["restoredHash"] is True, "undo restored hash marker")
    require(undo["hashBeforeUndo"] == commits[1]["canonical"]["contentHash"], "undo source hash")
    require(undo["revisionBeforeUndo"] == 9, "undo source revision")
    require(len(evidence["journal"]) == 3, "journal count")
    require([entry["kind"] for entry in evidence["journal"]] == ["commit", "commit", "undo"], "journal kinds")
    require(final == undo["canonical"], "final state")
    return {
        "fixture": evidence["fixture"],
        "interruption": {
            "revision_unchanged": True,
            "hash_unchanged": True,
            "journal_entries": interrupted["journalEntries"],
            "projection_rebuilt": True,
        },
        "headless_commits": len(commits),
        "undo": {"hash_restored": True, "revision": undo["canonical"]["revision"]},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.directory), indent=2))
    except (OSError, KeyError, TypeError, ValueError, IndexError) as exc:
        sys.exit(f"transaction check failed: {exc}")
