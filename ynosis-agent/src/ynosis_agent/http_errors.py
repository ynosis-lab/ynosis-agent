"""FastAPI / Agent API の HTTP エラー detail を文字列化（MCP に [object Object] を出さない）。"""

from __future__ import annotations

import json
from typing import Any


def format_http_error_detail(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    if isinstance(raw, (int, float, bool)):
        return str(raw)
    if isinstance(raw, list):
        parts = [format_http_error_detail(item) for item in raw]
        return "; ".join(p for p in parts if p)
    if isinstance(raw, dict):
        if "msg" in raw and len(raw) <= 3:
            loc = raw.get("loc")
            msg = raw.get("msg")
            if loc:
                return f"{'.'.join(str(x) for x in loc)}: {msg}"
            return str(msg)
        if "code" in raw and "message" in raw:
            return f"{raw.get('code')}: {raw.get('message')}"
        if len(raw) == 1 and "detail" in raw:
            return format_http_error_detail(raw["detail"])
        return json.dumps(raw, ensure_ascii=False)
    return str(raw)
