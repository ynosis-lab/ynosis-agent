"""register payload 組み立て（警告抽出 → prepare の順）。"""

from __future__ import annotations

from typing import Any, Literal

from ynosis_agent.prepare import prepare_parsed_for_save
from ynosis_agent.registration_warnings import OcrRoute, build_registration_warnings


def build_register_payload(
    parsed: dict[str, Any],
    *,
    registration_warnings: dict[str, Any] | None = None,
    custom: list[str] | None = None,
    ocr_route: OcrRoute | None = None,
    differing_parsed_keys: list[str] | None = None,
    source_name_diff: bool = False,
    spring_location_diff: bool = False,
    **fields: Any,
) -> dict[str, Any]:
    """parsed から register 用 payload。警告は prepare 前の parsed から抽出する。"""
    raw = dict(parsed)
    warnings = registration_warnings
    if warnings is None:
        warnings = build_registration_warnings(
            raw,
            custom=custom,
            ocr_route=ocr_route,
            differing_parsed_keys=differing_parsed_keys,
            source_name_diff=source_name_diff,
            spring_location_diff=spring_location_diff,
        )
    payload = {**fields, "parsed": prepare_parsed_for_save(raw)}
    if warnings:
        payload["registration_warnings"] = warnings
    return payload
