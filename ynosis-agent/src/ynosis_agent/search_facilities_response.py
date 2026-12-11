"""Agent 施設検索 GET のレスポンス正規化（result=items|count|aggregate）。"""

from __future__ import annotations

from typing import Any, Literal


def parse_agent_search_facilities_response(
    body: Any,
    total_header: str | None,
    *,
    result_param: str | None = None,
) -> dict[str, Any]:
    """`search_facilities` の戻り値。`items` は result=items のときのみ施設 dict の list。"""
    mode: Literal["items", "count", "aggregate"] = "items"
    if result_param and str(result_param).strip():
        raw = str(result_param).strip().lower()
        if raw in ("items", "count", "aggregate"):
            mode = raw  # type: ignore[assignment]

    total_count: int | None = None
    if total_header is not None:
        try:
            total_count = int(total_header)
        except ValueError:
            total_count = None

    if mode == "count":
        if isinstance(body, dict) and "total" in body:
            total_count = int(body["total"])
        return {
            "result": "count",
            "total_count": total_count if total_count is not None else 0,
            "data": body,
            "items": [],
        }

    if mode == "aggregate":
        if isinstance(body, dict) and "total" in body:
            total_count = int(body["total"])
        return {
            "result": "aggregate",
            "total_count": total_count if total_count is not None else 0,
            "data": body,
            "items": [],
        }

    if not isinstance(body, list):
        raise ValueError(
            "施設検索のレスポンスが配列ではありません。"
            "result=count または result=aggregate を指定していないか確認してください。"
        )
    if total_count is None:
        total_count = len(body)
    return {
        "result": "items",
        "total_count": total_count,
        "data": None,
        "items": body,
    }
