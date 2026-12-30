#!/usr/bin/env python3
"""Create 14 tickets on GitHub Issues via API."""
import json, os, subprocess, sys
from pathlib import Path

REPO = "Oshibuki/godotmbtoolset"
API = f"https://api.github.com/repos/{REPO}/issues"
SPEC_NUM = 68
ISSUES_DIR = Path(__file__).resolve().parent / "issues"

# Get token from git credential
r = subprocess.run(
    ["git", "credential", "fill"],
    input="protocol=https\nhost=github.com\n",
    capture_output=True, text=True,
)
token = ""
for line in r.stdout.splitlines():
    if line.startswith("password="):
        token = line.split("=", 1)[1]
        break

if not token:
    print("No token found")
    sys.exit(1)

TITLES = {
    "01": "G4 dedicated server environment verification (32-bit + x64)",
    "02": "Object inspector expansion with bounded revision-aware reads",
    "03": "S2 placement resolver — Edit request operations in MapCore transactions",
    "04": "S2 terrain and material brushes with grid compatibility guard",
    "05": "G4 human playtesting — staged export Battle with human checklist",
    "06": "S3 deterministic height generation with terrain-code confirmation",
    "07": "S3 navmesh editing inside MapCore transactions",
    "08": "S3 offline route checks as advisory findings",
    "09": "G5 Native release acceptance with original Steam DLLs",
    "10": "G5 WSE2 release acceptance with original Steam DLLs",
    "11": "G5 human balance evaluation against temporary thresholds",
    "12": "P2 production Godot Editor plugin with docked projection",
    "13": "P2 terrain brush workflow with preview, validation, and rollback",
    "14": "P2 portable Windows packaging with runtime/cache handling",
}

BLOCKED_BY = {
    "01": None,
    "02": None,
    "03": None,
    "04": ["03"],
    "05": ["01"],
    "06": ["03"],
    "07": ["03"],
    "08": ["03", "07"],
    "09": ["05"],
    "10": ["05"],
    "11": ["09", "10"],
    "12": ["02"],
    "13": ["04", "12"],
    "14": ["12"],
}

# Map local ticket numbers to GitHub issue numbers (filled after creation)
gh_nums = {}

for num in sorted(TITLES.keys()):
    file = ISSUES_DIR / f"{num}-*.md"
    files = list(ISSUES_DIR.glob(f"{num}-*.md"))
    if not files:
        print(f"File not found for {num}")
        continue
    body = files[0].read_text()

    # Remove local Status line, add Parent section
    lines = body.split("\n")
    out = []
    for line in lines:
        if line.startswith("**Status:**"):
            continue
        out.append(line)
    body_text = "\n".join(out)

    blocked = BLOCKED_BY[num]
    if blocked:
        blocked_refs = ", ".join(f"#{gh_nums[b]}" for b in blocked)
        blocked_section = f"\n## Blocked by\n\n- {blocked_refs}\n"
    else:
        blocked_section = "\n## Blocked by\n\n- None (can start immediately)\n"

    parent_section = f"## Parent\n\n#{SPEC_NUM}: Spec: G4/G5 milestone — three waves from G3 to release\n\n"

    full_body = parent_section + body_text + blocked_section

    data = json.dumps({
        "title": TITLES[num],
        "body": full_body,
        "labels": ["ready-for-agent"],
    })

    import urllib.request
    req = urllib.request.Request(
        API,
        data=data.encode(),
        headers={
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        resp = urllib.request.urlopen(req, timeout=30)
        result = json.loads(resp.read())
        gh_num = result["number"]
        gh_nums[num] = gh_num
        print(f"#{gh_num}: {TITLES[num]}")
    except Exception as e:
        print(f"ERR {num}: {e}")
        # Try to read error body
        if hasattr(e, 'read'):
            print(e.read().decode()[:200])

print(f"\nCreated {len(gh_nums)} issues")
