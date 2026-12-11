/** MCP / CLI 用 env 補完（`.cursor/mcp.json` からキー読込）。 */

import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const KEYS = [
  "YNOSIS_AGENT_API_KEY",
  "AGENT_API_KEY",
  "YNOSIS_AGENT_API_BASE",
  "AGENT_API_BASE",
  "GOOGLE_MAPS_API_KEY",
];

export function loadAgentEnvFromMcpJson(repoRoot = null) {
  if (process.env.YNOSIS_AGENT_API_KEY || process.env.AGENT_API_KEY) return true;

  const candidates = [];
  if (repoRoot) candidates.push(path.join(repoRoot, ".cursor", "mcp.json"));
  candidates.push(path.join(process.cwd(), ".cursor", "mcp.json"));
  candidates.push(path.join(os.homedir(), ".cursor", "mcp.json"));

  for (const mcpPath of candidates) {
    if (!fs.existsSync(mcpPath)) continue;
    let cfg;
    try {
      cfg = JSON.parse(fs.readFileSync(mcpPath, "utf8"));
    } catch {
      continue;
    }
    for (const srv of Object.values(cfg.mcpServers || {})) {
      const env = srv.env || {};
      for (const key of KEYS) {
        if (env[key] && !process.env[key]) process.env[key] = env[key];
      }
    }
    if (process.env.YNOSIS_AGENT_API_KEY || process.env.AGENT_API_KEY) return true;
  }
  return false;
}
