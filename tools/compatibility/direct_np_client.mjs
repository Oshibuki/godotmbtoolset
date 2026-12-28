import { readFile, writeFile } from "node:fs/promises";
import { once } from "node:events";
import WebSocket from "/deps/bridges/node_modules/ws/index.js";

const tokenPath = process.env.GODOT_MCP_TOKEN_PATH;
if (!tokenPath) throw new Error("GODOT_MCP_TOKEN_PATH is required");
const token = (await readFile(tokenPath, "utf8")).trim();
const port = Number(process.env.GODOT_MCP_EDITOR_PORT || 6550);
const ws = new WebSocket(`ws://127.0.0.1:${port}`);
await once(ws, "open", { signal: AbortSignal.timeout(5000) });

function request(payload, matches) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => finish(new Error("direct bridge timeout")), 8000);
    function finish(error, message) {
      clearTimeout(timer);
      ws.off("message", receive);
      ws.off("close", closed);
      if (error) reject(error);
      else resolve(message);
    }
    function closed() {
      finish(new Error("direct bridge closed before reply"));
    }
    function receive(data) {
      const message = JSON.parse(String(data));
      if (matches(message)) finish(null, message);
    }
    ws.on("message", receive);
    ws.once("close", closed);
    ws.send(JSON.stringify(payload));
  });
}

async function readState(id, expected_revision) {
  const response = await request({
    jsonrpc: "2.0",
    id,
    method: "spike_fixture_state",
    params: { expected_revision },
  }, (message) => message.id === id);
  if (response.error) throw new Error("direct fixture read failed");
  return response.result;
}

try {
  const auth = await request(
    { auth: token, version: "1.1.2", server_version: "1.1.2" },
    (message) => message.authed === true,
  );
  if (auth.godot_version !== "4.5.1") throw new Error("unexpected Godot version");
  const stale = await readState(1, 6);
  const state = await readState(2, 7);
  await writeFile("../direct-bridge.json", JSON.stringify({ stale, state }, null, 2) + "\n");
} finally {
  ws.close();
}
