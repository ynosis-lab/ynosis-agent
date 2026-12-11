"""POST /api/agent/analyze 結果から register payload を組み立てる（二段 OCR 差分メタ込み）。"""

from __future__ import annotations

from typing import Any

from ynosis_agent.prepare import prepare_parsed_for_save
from ynosis_agent.registration_warnings import build_registration_warnings


def dual_route_low_confidence_count(analyzed: dict[str, Any]) -> int:
    """`/api/upload` と同じ dual_route_* メタの件数（バナー相当）。"""
    keys = analyzed.get("dual_route_differing_parsed_keys") or []
    n = len(keys)
    if analyzed.get("dual_route_source_name_diff"):
        n += 1
    if analyzed.get("dual_route_spring_location_diff"):
        n += 1
    return n


def prepare_register_payload_from_analyze(
    analyzed: dict[str, Any],
    *,
    name: str,
    prefecture: str,
    facility_id: int | None = None,
    source_id: int | None = None,
    source_name: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """analyze 応答 → register_source の payload + 差分サマリ。"""
    raw_parsed = dict(analyzed.get("parsed") or {})
    diff_n = dual_route_low_confidence_count(analyzed)
    custom: list[str] = []
    if diff_n:
        custom.append(f"信頼度が低い項目が{diff_n}件（Azure DI と LLM 前段の読み取り差）")
    warnings = build_registration_warnings(
        raw_parsed,
        custom=custom or None,
        ocr_route="azure_di",
        differing_parsed_keys=analyzed.get("dual_route_differing_parsed_keys") or None,
        source_name_diff=bool(analyzed.get("dual_route_source_name_diff")),
        spring_location_diff=bool(analyzed.get("dual_route_spring_location_diff")),
    ) or {}
    parsed = prepare_parsed_for_save(raw_parsed)
    if source_name and not (parsed.get("source_name") or "").strip():
        parsed = {**parsed, "source_name": source_name.strip()}
    payload: dict[str, Any] = {
        "name": name,
        "prefecture": prefecture,
        "raw_text": analyzed.get("raw_text") or "",
        "parsed": parsed,
    }
    if source_name and not (raw_parsed.get("source_name") or "").strip():
        payload["source_name"] = source_name.strip()
    if facility_id is not None:
        payload["facility_id"] = facility_id
    if source_id is not None:
        payload["source_id"] = source_id
    if warnings:
        payload["registration_warnings"] = warnings
    if extra:
        payload.update(extra)
    return {
        "register_payload": payload,
        "dual_route_diff_count": diff_n,
        "dual_route_differing_parsed_keys": analyzed.get("dual_route_differing_parsed_keys") or [],
        "dual_route_source_name_diff": bool(analyzed.get("dual_route_source_name_diff")),
        "dual_route_spring_location_diff": bool(analyzed.get("dual_route_spring_location_diff")),
    }
