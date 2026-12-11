"""Google Places Text Search で施設座標候補を返す（採用判断は LLM / 人間）。

env: GOOGLE_MAPS_API_KEY（必須）
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
FIELD_MASK = "places.id,places.displayName,places.formattedAddress,places.location"


class PlacesError(Exception):
    """Places API 呼び出し失敗。"""


def _load_backend_dotenv() -> None:
    if os.environ.get("GOOGLE_MAPS_API_KEY"):
        return
    for env_path in (
        Path(__file__).resolve().parents[4] / "backend" / ".env",
        Path.cwd() / "backend" / ".env",
        Path.cwd() / ".env",
    ):
        if not env_path.is_file():
            continue
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            if k.strip() == "GOOGLE_MAPS_API_KEY" and v.strip():
                os.environ.setdefault("GOOGLE_MAPS_API_KEY", v.strip().strip('"').strip("'"))
                return


PLACE_KEY_MISSING_CODE = "google_maps_api_key_required"


def google_maps_api_key_configured(explicit: str | None = None) -> bool:
    _load_backend_dotenv()
    return bool(explicit or os.environ.get("GOOGLE_MAPS_API_KEY"))


def place_key_missing_response() -> dict[str, Any]:
    """GOOGLE_MAPS_API_KEY 未設定時に MCP/CLI が返す代替手段付きエラー。"""
    return {
        "error": (
            "GOOGLE_MAPS_API_KEY が未設定です。"
            "resolve_place_candidates は Google Maps API キーがないと実行できません。"
        ),
        "code": PLACE_KEY_MISSING_CODE,
        "required_env": "GOOGLE_MAPS_API_KEY",
        "note": (
            "Ynosis の Agent キー（yna_）とは別です。"
            "Ynosis は利用者に Google キーを配布しません。"
            "各自の Google Cloud でキーを発行するか、下記のキーなし手順で register_facility してください。"
        ),
        "alternatives_without_key": [
            {
                "step": 1,
                "action": "find_existing_facility(name, prefecture) で重複確認（未承認含む）",
            },
            {
                "step": 2,
                "action": "公式サイト・観光協会等から住所（都道府県+市町村+番地）を調べ、"
                "register_facility の payload.address に文字列として入れる",
            },
            {
                "step": 3,
                "action": "ブラウザの Google マップで施設を開き、"
                "「共有」URL（/maps/place/… 形式）を google_maps_url に入れる（/maps/search/ だけでは不可）",
            },
            {
                "step": 4,
                "action": "lat / lng / place_id は省略可。"
                "name + prefecture（+ address または google_maps_url）で register_facility → 管理者が承認時に位置を整える",
            },
        ],
        "docs": "docs/agent/facility-registration.md#google-キーなしの施設登録",
    }


def is_google_maps_key_missing_error(exc: BaseException) -> bool:
    return isinstance(exc, PlacesError) and PLACE_KEY_MISSING_CODE in str(exc)


def resolve_google_maps_api_key(explicit: str | None = None) -> str:
    _load_backend_dotenv()
    key = explicit or os.environ.get("GOOGLE_MAPS_API_KEY") or ""
    if not key:
        raise PlacesError(
            f"{PLACE_KEY_MISSING_CODE}: GOOGLE_MAPS_API_KEY が未設定です。"
            "座標候補の取得には Google Maps API キーが必要です。"
        )
    return key


PLACE_RESOLVE_LLM_HINT = (
    "候補から同一施設を1件選び、register_facility の payload に lat/lng/place_id/address を含める。"
    "調査した公式住所と formatted_address の番地が一致すること。"
    "番地 POI のみ（候補名が番地だけ）のときは name+address 再検索結果を優先。"
    "曖昧・隣接別店・番地不一致なら座標は付けない。"
)


def fetch_place_candidates_address_first(
    name: str,
    prefecture: str,
    address: str,
    *,
    max_results: int = 5,
    api_key: str | None = None,
) -> dict[str, Any]:
    """住所 → name+住所 の順で Places 候補を取得（仕様: agent-api 住所優先）。"""
    addr = (address or "").strip()
    reg_name = (name or "").strip()
    if not addr:
        raise PlacesError("address が空です（住所優先 Places にはフル住所が必要）")

    queries: list[str] = [addr]
    combo = f"{reg_name} {addr}".strip()
    if combo != addr:
        queries.append(combo)

    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for q in queries:
        for c in resolve_place_candidates(q, max_results=max_results, api_key=api_key):
            pid = c.get("place_id")
            if pid and pid in seen:
                continue
            if pid:
                seen.add(pid)
            merged.append({**c, "query": q})
    return {"queries": queries, "candidates": merged, "llm_hint": PLACE_RESOLVE_LLM_HINT}


def resolve_place_candidates(
    query: str,
    *,
    max_results: int = 5,
    api_key: str | None = None,
) -> list[dict[str, Any]]:
    """Text Search で候補を返す。自動採用はしない（LLM が同一施設か判断する）。"""
    q = (query or "").strip()
    if not q:
        raise PlacesError("query が空です")
    key = resolve_google_maps_api_key(api_key)
    limit = max(1, min(max_results, 10))

    with httpx.Client(timeout=15.0) as client:
        response = client.post(
            TEXT_SEARCH_URL,
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": key,
                "X-Goog-FieldMask": FIELD_MASK,
            },
            json={
                "textQuery": q,
                "languageCode": "ja",
                "regionCode": "JP",
                "maxResultCount": limit,
            },
        )
    if response.is_error:
        raise PlacesError(f"Places Text Search 失敗: HTTP {response.status_code} {response.text[:200]}")

    places = response.json().get("places") or []
    candidates: list[dict[str, Any]] = []
    for place in places[:limit]:
        loc = place.get("location") or {}
        candidates.append(
            {
                "place_id": place.get("id"),
                "name": (place.get("displayName") or {}).get("text"),
                "formatted_address": place.get("formattedAddress"),
                "lat": loc.get("latitude"),
                "lng": loc.get("longitude"),
            }
        )
    return candidates


def place_fields_from_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    """FacilityCreate に載せる位置フィールド。"""
    out: dict[str, Any] = {}
    if candidate.get("place_id"):
        out["place_id"] = candidate["place_id"]
    if candidate.get("lat") is not None:
        out["lat"] = candidate["lat"]
    if candidate.get("lng") is not None:
        out["lng"] = candidate["lng"]
    if candidate.get("formatted_address"):
        out["address"] = candidate["formatted_address"]
    return out


def _norm_name(s: str) -> str:
    import re
    import unicodedata

    s = unicodedata.normalize("NFKC", s or "")
    return re.sub(r"\s+", "", s).lower()


def accept_place_candidate(
    facility_name: str,
    prefecture: str,
    candidate: dict[str, Any],
) -> bool:
    """ルール準拠の同一施設判定（LLM が行う判断の参考実装。複数候補が残る場合は None 扱い）。"""
    addr = candidate.get("formatted_address") or ""
    if prefecture and prefecture not in addr:
        return False
    fn = _norm_name(facility_name)
    cn = _norm_name(str(candidate.get("name") or ""))
    if not fn or not cn:
        return False
    if fn == cn:
        return True
    if fn in cn or cn in fn:
        return min(len(fn), len(cn)) >= 4
    return False


def pick_place_candidate(
    facility_name: str,
    prefecture: str,
    candidates: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """一意に判断できるときだけ候補を返す。それ以外は LLM 判断待ち。"""
    if not candidates:
        return None
    accepted = [c for c in candidates if accept_place_candidate(facility_name, prefecture, c)]
    if len(accepted) == 1:
        return accepted[0]
    return None


def attach_place_to_payload(
    payload: dict[str, Any],
    candidate: dict[str, Any],
) -> dict[str, Any]:
    merged = {**payload, **place_fields_from_candidate(candidate)}
    return merged


def build_place_query(
    name: str,
    prefecture: str | None = None,
    address: str | None = None,
    onsen_name: str | None = None,
) -> str:
    """Places 検索用クエリを組み立てる。"""
    parts = [name.strip()]
    if address and address.strip():
        parts.append(address.strip())
    elif prefecture and prefecture.strip():
        parts.append(prefecture.strip())
    if onsen_name and onsen_name.strip() and onsen_name not in parts:
        parts.append(onsen_name.strip())
    return " ".join(p for p in parts if p)
