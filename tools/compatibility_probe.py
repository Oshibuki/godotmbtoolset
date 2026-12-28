#!/usr/bin/env python3
"""Capture a reproducible baseline for the community Godot MCP spike.

The probe reports local tool availability and public GitHub metadata. It does
not install software, start an editor, or expose environment variables.
Missing tools and unavailable releases are recorded as observations instead of
being treated as passing compatibility results.
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_REPOSITORIES = (
    "IvanMurzak/Godot-MCP",
    "NPGameDev/godot-mcp-toolkit",
    "satelliteoflove/godot-mcp",
)

COMMANDS = {
    "git": ("--version",),
    "node": ("--version",),
    "npm": ("--version",),
    "python3": ("--version",),
    "godot": ("--version",),
    "godot4": ("--version",),
    "dotnet": ("--version",),
    "pwsh": ("--version",),
    "powershell": ("-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"),
    "wine": ("--version",),
    "wsl": ("--status",),
}


def command_observation(name: str, args: tuple[str, ...]) -> dict[str, Any]:
    path = shutil.which(name)
    observation: dict[str, Any] = {"available": path is not None}
    if path is None:
        return observation

    try:
        result = subprocess.run(
            [path, *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        observation["version_status"] = "error"
        observation["error_type"] = type(exc).__name__
        return observation

    output = (result.stdout or result.stderr).strip().splitlines()
    if output:
        observation["version"] = output[0][:240]
    observation["exit_code"] = result.returncode
    return observation


def github_get(path: str) -> tuple[int, Any]:
    request = urllib.request.Request(
        f"https://api.github.com{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "godotmbtoolset-compatibility-probe/1",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, {}
    except (OSError, ValueError) as exc:
        return 0, {"error_type": type(exc).__name__}


def repository_observation(repository: str, offline: bool) -> dict[str, Any]:
    result: dict[str, Any] = {
        "repository": repository,
        "url": f"https://github.com/{repository}",
        "status": "not-run" if offline else "pending",
    }
    if offline:
        return result

    status, metadata = github_get(f"/repos/{repository}")
    if status != 200 or not isinstance(metadata, dict):
        result["status"] = "unavailable"
        result["metadata_http_status"] = status
        return result

    license_info = metadata.get("license") or {}
    result.update(
        {
            "status": "metadata-loaded",
            "default_branch": metadata.get("default_branch"),
            "default_branch_url": metadata.get("html_url"),
            "license": license_info.get("spdx_id") or license_info.get("name"),
            "archived": metadata.get("archived"),
            "fork": metadata.get("fork"),
            "updated_at": metadata.get("updated_at"),
            "pushed_at": metadata.get("pushed_at"),
        }
    )

    release_status, release = github_get(f"/repos/{repository}/releases/latest")
    if release_status == 200 and isinstance(release, dict):
        result["latest_release"] = {
            "tag": release.get("tag_name"),
            "published_at": release.get("published_at"),
            "draft": release.get("draft"),
            "prerelease": release.get("prerelease"),
            "url": release.get("html_url"),
        }
    else:
        result["latest_release"] = {
            "status": "unavailable",
            "http_status": release_status,
        }

    branch = metadata.get("default_branch")
    if branch:
        commit_status, commit = github_get(f"/repos/{repository}/commits/{branch}")
        if commit_status == 200 and isinstance(commit, dict):
            result["default_branch_commit"] = {
                "sha": (commit.get("sha") or "")[:40],
                "url": commit.get("html_url"),
            }
        else:
            result["default_branch_commit"] = {
                "status": "unavailable",
                "http_status": commit_status,
            }
    return result


def build_report(repositories: list[str], offline: bool) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "probe": "community-godot-mcp-compatibility",
        "observed_at_utc": datetime.now(timezone.utc).isoformat(),
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "commands": {
            name: command_observation(name, args) for name, args in COMMANDS.items()
        },
        "repositories": [repository_observation(repo, offline) for repo in repositories],
        "compatibility_policy": {
            "missing_tool_result": "not-verified",
            "metadata_only_result": "not-verified",
            "successful_compatibility_requires": [
                "pinned Godot .NET build",
                "local bridge or editor run",
                "projection and evidence checks",
                "failure recovery check",
                "Linux development and Windows acceptance evidence",
            ],
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write JSON report to this path")
    parser.add_argument(
        "--repo",
        action="append",
        dest="repositories",
        metavar="OWNER/REPO",
        help="candidate repository, repeatable",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="skip GitHub requests and report only local command availability",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = build_report(args.repositories or list(DEFAULT_REPOSITORIES), args.offline)
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
