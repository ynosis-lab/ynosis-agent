"""Agent API / Places 用 env の読み込み（CLI・バッチスクリプト向け）。"""

from __future__ import annotations

import json
import os
from pathlib import Path


def load_agent_env_from_mcp_json(*, repo_root: Path | None = None) -> bool:
    """`.cursor/mcp.json` から YNOSIS_AGENT_* / AGENT_* を os.environ に補完。

    既に env にキーがある場合は上書きしない。
    キーが見つかったら True。
    """
    if os.environ.get("YNOSIS_AGENT_API_KEY") or os.environ.get("AGENT_API_KEY"):
        return True

    candidates: list[Path] = []
    if repo_root:
        candidates.append(repo_root / ".cursor" / "mcp.json")
    candidates.append(Path.cwd() / ".cursor" / "mcp.json")
    candidates.append(Path.home() / ".cursor" / "mcp.json")

    keys = (
        "YNOSIS_AGENT_API_KEY",
        "AGENT_API_KEY",
        "YNOSIS_AGENT_API_BASE",
        "AGENT_API_BASE",
        "GOOGLE_MAPS_API_KEY",
    )

    for mcp_path in candidates:
        if not mcp_path.is_file():
            continue
        try:
            cfg = json.loads(mcp_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for srv in cfg.get("mcpServers", {}).values():
            env = srv.get("env") or {}
            for key in keys:
                val = env.get(key)
                if val and key not in os.environ:
                    os.environ[key] = str(val)
        if os.environ.get("YNOSIS_AGENT_API_KEY") or os.environ.get("AGENT_API_KEY"):
            return True
    return False
