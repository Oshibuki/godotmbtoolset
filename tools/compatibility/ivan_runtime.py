"""Read the exported Ivan fixture through its one explicitly registered tool."""

import json
import time
from pathlib import Path

TOOL = "spike-fixture-state"


def read_state(label):
    import client

    if label == "before":
        client.kind = "ivan"
        client.connect()
    deadline = time.monotonic() + 15
    while True:
        tools = client.rpc("tools/list", {}, timeout=5)["tools"]
        names = [tool["name"] for tool in tools]
        if TOOL in names:
            break
        if time.monotonic() >= deadline:
            raise TimeoutError(f"missing runtime fixture tool among {names}")
        time.sleep(0.2)
    result = client.rpc("tools/call", {"name": TOOL, "arguments": {}}, timeout=8)
    Path(f"/evidence/ivan-{label}.json").write_text(json.dumps({"tools": names, "result": result}))


def verify_state(directory, label, y):
    data = json.loads((directory / f"evidence/ivan-{label}.json").read_text())
    if data["tools"] != [TOOL] or data["result"].get("isError") is not False:
        raise ValueError("unexpected Ivan runtime tool list or failed call")
    (item,) = data["result"]["content"]
    if item["type"] != "text":
        raise ValueError("unexpected Ivan runtime response")
    state = json.loads(item["text"])
    if state != {"scene_revision": 7, "object_id": "wall-17", "position": [0, y, 0]}:
        raise ValueError("unexpected Ivan runtime fixture state")
    return state


def verify(directory):
    return {
        "tool": TOOL,
        "before": verify_state(directory, "before", 0),
        "after": verify_state(directory, "after", 1),
    }
