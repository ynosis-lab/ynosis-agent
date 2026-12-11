"""調査 CSV → FacilityCreate 形式へのマッピング。"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from ynosis_agent.tags import FACILITY_TAG_OPTIONS

_STATUS_MAP = {
    "営業中": "active",
    "休業": "dormant",
    "閉業": "closed",
    "不明": "unknown",
}


def _split_tags(raw: str | None) -> list[str]:
    if not raw or not raw.strip():
        return []
    return [t.strip() for t in raw.replace("，", ",").split(";") if t.strip()]


def _build_notes(row: dict[str, str]) -> str | None:
    parts: list[str] = []
    for key in ("湧出タイプ", "利用形態", "備考", "情報源"):
        val = (row.get(key) or "").strip()
        if val:
            parts.append(f"{key}: {val}" if key != "備考" else val)
    return "\n".join(parts) if parts else None


def _facility_name(row: dict[str, str]) -> str:
    base = (row.get("施設名") or "").strip()
    bath = (row.get("浴場名") or "").strip()
    if base and bath:
        return f"{base} {bath}"
    return base or bath


def row_to_facility_payload(row: dict[str, str]) -> dict[str, Any]:
    """1行を `FacilityCreate` 相当の dict に変換する。"""
    name = _facility_name(row)
    if not name:
        raise ValueError("施設名・浴場名のいずれかが必要です")

    prefecture = (row.get("都道府県") or "").strip() or None
    address = (row.get("住所") or row.get("address") or "").strip() or None
    onsen_name = (row.get("温泉地名") or "").strip() or None
    status_raw = (row.get("営業状況(営業中/休業/閉業/不明)") or row.get("営業状況") or "").strip()
    status = _STATUS_MAP.get(status_raw, "unknown" if status_raw else "active")

    payload: dict[str, Any] = {
        "name": name,
        "prefecture": prefecture,
        "address": address,
        "onsen_name": onsen_name,
        "status_operational": status,
        "tags": _split_tags(row.get("タグ(;区切り)") or row.get("タグ")),
    }
    warnings: list[str] = []
    for tag in payload.get("tags") or []:
        if tag not in FACILITY_TAG_OPTIONS:
            warnings.append(f"マスタに無いタグ（登録前に get_tag_options で確認）: {tag}")
    if warnings:
        payload["warnings"] = warnings
    notes = _build_notes(row)
    if notes:
        payload["notes"] = notes
    return payload


def facilities_from_csv(path: str | Path) -> list[dict[str, Any]]:
    """UTF-8 CSV を読み、施設 payload のリストを返す。"""
    csv_path = Path(path)
    if not csv_path.is_file():
        raise FileNotFoundError(f"CSV が見つかりません: {csv_path}")

    payloads: list[dict[str, Any]] = []
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, start=2):
            try:
                payloads.append(row_to_facility_payload(row))
            except ValueError as e:
                raise ValueError(f"CSV {csv_path.name} 行 {i}: {e}") from e
    return payloads
