"""register 用 registration_warnings の組み立て。"""

from __future__ import annotations

from typing import Any, Literal

OcrRoute = Literal["vision", "azure_di", "hybrid"]

_PARSE_WARNING_KEYS = (
    "ion_total_warnings",
    "bisulfate_keyword_detected",
    "metasilicate_ion_keyword_detected",
    "metaborate_ion_keyword_detected",
    "trace_quantified_detected",
)


def build_registration_warnings(
    parsed: dict[str, Any] | None,
    *,
    custom: list[str] | None = None,
    ocr_route: OcrRoute | None = None,
    differing_parsed_keys: list[str] | None = None,
    source_name_diff: bool = False,
    spring_location_diff: bool = False,
) -> dict[str, Any] | None:
    """parsed の警告 + Agent 独自 custom + 低信頼項目を register payload 用 dict に。"""
    out: dict[str, Any] = {}
    src = parsed or {}
    for key in _PARSE_WARNING_KEYS:
        val = src.get(key)
        if val is None or val is False or val == {} or val == []:
            continue
        out[key] = val
    cleaned = [s.strip() for s in (custom or []) if isinstance(s, str) and s.strip()]
    if cleaned:
        out["custom"] = cleaned
    if ocr_route:
        out["ocr_route"] = ocr_route
    keys = [key.strip() for key in (differing_parsed_keys or []) if isinstance(key, str) and key.strip()]
    if keys:
        out["dual_route_differing_parsed_keys"] = keys
    if source_name_diff:
        out["dual_route_source_name_diff"] = True
    if spring_location_diff:
        out["dual_route_spring_location_diff"] = True
    if src.get("radon_unit") == "unknown":
        custom = list(out.get("custom") or [])
        line = "ラドン単位不明（印字単位を確認してください。数値は登録しません）"
        if line not in custom:
            custom.append(line)
        out["custom"] = custom
    return out or None


def merge_agent_registration_warnings(
    payload: dict[str, Any],
    *,
    custom: list[str] | None = None,
    ocr_route: str | None = None,
    differing_parsed_keys: list[str] | None = None,
    source_name_diff: bool = False,
    spring_location_diff: bool = False,
) -> dict[str, Any]:
    """register payload に、Agent が渡した低信頼項目を registration_warnings へ足す。"""
    if not (differing_parsed_keys or source_name_diff or spring_location_diff or custom or ocr_route):
        return payload
    route: OcrRoute | None = ocr_route if ocr_route in ("vision", "azure_di", "hybrid") else None
    parsed = payload.get("parsed") if isinstance(payload.get("parsed"), dict) else {}
    built = build_registration_warnings(
        parsed,
        custom=custom,
        ocr_route=route,
        differing_parsed_keys=differing_parsed_keys,
        source_name_diff=source_name_diff,
        spring_location_diff=spring_location_diff,
    ) or {}
    existing = payload.get("registration_warnings")
    base = existing if isinstance(existing, dict) else {}
    merged = {**base, **built}
    custom_lines: list[str] = []
    for source in (base.get("custom"), built.get("custom")):
        if not isinstance(source, list):
            continue
        for line in source:
            if isinstance(line, str) and line.strip() and line.strip() not in custom_lines:
                custom_lines.append(line.strip())
    if custom_lines:
        merged["custom"] = custom_lines
    out = dict(payload)
    out["registration_warnings"] = merged
    return out
