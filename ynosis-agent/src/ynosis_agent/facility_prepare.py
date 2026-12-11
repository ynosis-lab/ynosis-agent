"""施設登録前の payload 整形（座標候補・タグ・湯使い）。

別府 JSON 等のソース固有マッピングは各スクリプト側。ここは Agent 共通。
"""

from __future__ import annotations

from typing import Any, Literal

from ynosis_agent.places import (
    PlacesError,
    attach_place_to_payload,
    build_place_query,
    fetch_place_candidates_address_first,
    is_google_maps_key_missing_error,
    pick_place_candidate,
    place_fields_from_candidate,
    place_key_missing_response,
    resolve_place_candidates,
)
from ynosis_agent.tags import FACILITY_TAG_OPTIONS

PlaceResolveStatus = Literal[
    "attached_given",
    "attached_picked",
    "needs_llm",
    "places_error",
    "places_key_missing",
    "skipped_has_location",
]

WATER_TREATMENT_FIELDS = ("added_water", "added_heat", "circulation", "disinfection")
TERNARY_STATES = frozenset({"yes", "no", "unknown"})


def filter_valid_tags(tags: list[str] | None) -> list[str]:
    """マスタに存在するタグだけ残す（重複除去・順序維持）。"""
    if not tags:
        return []
    allowed = set(FACILITY_TAG_OPTIONS)
    out: list[str] = []
    for tag in tags:
        t = (tag or "").strip()
        if t and t in allowed and t not in out:
            out.append(t)
    return out


def pick_water_treatment_fields(payload: dict[str, Any]) -> dict[str, str]:
    """湯使い 4 項目（yes/no/unknown）だけ抽出。無効値は捨てる（推測はしない）。"""
    out: dict[str, str] = {}
    for key in WATER_TREATMENT_FIELDS:
        val = payload.get(key)
        if val is None:
            continue
        s = str(val).strip().lower()
        if s in TERNARY_STATES:
            out[key] = s
    return out


def merge_facility_updates(
    existing: dict[str, Any],
    proposed: dict[str, Any],
    *,
    merge_tags: bool = True,
) -> dict[str, Any] | None:
    """既存施設への編集依頼用 diff。proposed にある非空項目だけ上書き提案。"""
    updates: dict[str, Any] = {}

    for key in ("hours", "price", "price_detail", "area", "address", "onsen_name", "notes"):
        val = proposed.get(key)
        if val is not None and str(val).strip() and existing.get(key) != val:
            updates[key] = val

    for key, val in pick_water_treatment_fields(proposed).items():
        if existing.get(key) != val:
            updates[key] = val

    certs = list(existing.get("certifications") or [])
    new_certs = proposed.get("certifications")
    if isinstance(new_certs, list):
        merged_certs = list(certs)
        changed = False
        for c in new_certs:
            if c and c not in merged_certs:
                merged_certs.append(c)
                changed = True
        if changed:
            updates["certifications"] = merged_certs

    prop_urls = proposed.get("certification_urls")
    if isinstance(prop_urls, dict) and prop_urls:
        urls = dict(existing.get("certification_urls") or {})
        url_changed = False
        for cert, url in prop_urls.items():
            if url and urls.get(cert) != url:
                urls[cert] = url
                url_changed = True
        if url_changed:
            updates["certification_urls"] = urls

    if merge_tags:
        new_tags = filter_valid_tags(proposed.get("tags"))
        if new_tags:
            merged = list(existing.get("tags") or [])
            changed = False
            for t in new_tags:
                if t not in merged:
                    merged.append(t)
                    changed = True
            if changed:
                updates["tags"] = merged

    return updates or None


def resolve_place_for_payload(
    payload: dict[str, Any],
    *,
    place: dict[str, Any] | None = None,
    max_results: int = 5,
) -> tuple[dict[str, Any], PlaceResolveStatus, Any]:
    """新規 register 前に Places 候補を付ける。LLM が選んだ place を渡せば attached_given。"""
    if place:
        return attach_place_to_payload(payload, place), "attached_given", place

    if payload.get("lat") is not None and payload.get("lng") is not None:
        return payload, "skipped_has_location", None

    name = (payload.get("name") or "").strip()
    prefecture = (payload.get("prefecture") or "").strip()
    address = (payload.get("address") or "").strip()
    try:
        if address:
            fetched = fetch_place_candidates_address_first(
                name,
                prefecture,
                address,
                max_results=max_results,
            )
            candidates = fetched["candidates"]
        else:
            query = build_place_query(
                name,
                prefecture=prefecture or None,
                address=None,
                onsen_name=payload.get("onsen_name"),
            )
            candidates = resolve_place_candidates(query, max_results=max_results)
    except PlacesError as e:
        if is_google_maps_key_missing_error(e):
            return payload, "places_key_missing", place_key_missing_response()
        return payload, "places_error", str(e)

    picked = pick_place_candidate(name, prefecture, candidates)
    if picked:
        return attach_place_to_payload(payload, picked), "attached_picked", picked
    return payload, "needs_llm", candidates


def resolve_place_updates_for_facility(
    facility: dict[str, Any],
    *,
    max_results: int = 5,
) -> tuple[dict[str, Any] | None, PlaceResolveStatus, Any]:
    """既存施設の座標編集依頼用。一意に判断できるときだけ lat/lng/place_id/address を返す。"""
    if facility.get("lat") is not None and facility.get("lng") is not None:
        return None, "skipped_has_location", None

    name = (facility.get("name") or "").strip()
    prefecture = (facility.get("prefecture") or "").strip()
    address = (facility.get("address") or "").strip()
    try:
        if address:
            candidates = fetch_place_candidates_address_first(
                name, prefecture, address, max_results=max_results
            )["candidates"]
        else:
            query = build_place_query(
                name,
                prefecture=prefecture or None,
                address=None,
                onsen_name=facility.get("onsen_name"),
            )
            candidates = resolve_place_candidates(query, max_results=max_results)
    except PlacesError as e:
        if is_google_maps_key_missing_error(e):
            return None, "places_key_missing", place_key_missing_response()
        return None, "places_error", str(e)

    picked = pick_place_candidate(name, prefecture, candidates)
    if not picked:
        return None, "needs_llm", candidates
    return place_fields_from_candidate(picked), "attached_picked", picked
