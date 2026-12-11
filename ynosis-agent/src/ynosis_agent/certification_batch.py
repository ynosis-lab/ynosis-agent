"""認定タグ付き施設の一括登録・編集依頼（CLI / MCP 共通）。"""

from __future__ import annotations

import re
import time
import unicodedata
from typing import Any, Literal

from ynosis_agent.client import AgentApiClient, AgentApiError
from ynosis_agent.facility_match import resolve_existing_facility
from ynosis_agent.facility_prepare import filter_valid_tags, merge_facility_updates
from ynosis_agent.places import PlacesError, fetch_place_candidates_address_first

DEFAULT_INTERVAL_SEC = 20.0

ProcessStatus = Literal[
    "skip_has_cert",
    "skip_no_updates",
    "would_edit_request",
    "edit_request",
    "would_register",
    "registered",
    "error",
]


def normalize_member_address(addr: str) -> str:
    a = unicodedata.normalize("NFKC", (addr or "").strip())
    a = re.sub(r"^〒?\d{3}-?\d{4}\s*", "", a)
    return a.strip()


def _pick_place(candidates: list[dict[str, Any]], address: str) -> dict[str, Any] | None:
    norm = re.sub(r"\s+", "", normalize_member_address(address))
    for c in candidates:
        fa = (
            c.get("formatted_address")
            or c.get("formattedAddress")
            or ""
        ).replace(" ", "")
        if fa and norm[-8:] in fa.replace(" ", ""):
            return c
    return None


def build_registration_payload(
    member: dict[str, Any],
    *,
    certification: str,
    source_link: str,
    certification_url: str | None = None,
    place: dict[str, Any] | None = None,
) -> dict[str, Any]:
    tags: list[str] = list(member.get("tags") or [])
    if member.get("day_use") and "日帰り入浴可" not in tags:
        tags.append("日帰り入浴可")

    cert_url = certification_url or source_link
    payload: dict[str, Any] = {
        "name": member["name"],
        "prefecture": member["prefecture"],
        "address": normalize_member_address(member.get("address") or ""),
        "certifications": [certification],
        "certification_urls": {certification: cert_url},
        "source_link": source_link,
        "tags": tags,
    }
    if member.get("onsen_name"):
        payload["onsen_name"] = member["onsen_name"]
    if place:
        payload["place_id"] = place.get("place_id") or place.get("id")
        loc = place.get("location") or {}
        if loc.get("latitude") is not None:
            payload["lat"] = loc["latitude"]
            payload["lng"] = loc["longitude"]
        elif place.get("lat") is not None:
            payload["lat"] = place["lat"]
            payload["lng"] = place["lng"]
    return payload


def scan_member(
    client: AgentApiClient,
    member: dict[str, Any],
    *,
    certification: str,
) -> dict[str, Any]:
    name = member["name"]
    pref = member.get("prefecture")
    existing, matched_by, match = resolve_existing_facility(
        client,
        name,
        pref,
        address=member.get("address"),
    )
    return {
        "name": name,
        "prefecture": pref,
        "existing_id": existing.get("id") if existing else None,
        "existing_name": existing.get("name") if existing else None,
        "match_score": (match or {}).get("match_score") if match else None,
        "matched_by": matched_by,
        "has_certification": certification in (existing.get("certifications") or [])
        if existing
        else False,
    }


def process_member(
    client: AgentApiClient,
    member: dict[str, Any],
    *,
    certification: str,
    source_link: str,
    certification_url: str | None = None,
    dry_run: bool = False,
    resolve_places: bool = True,
) -> dict[str, Any]:
    name = member["name"]
    pref = member.get("prefecture")
    cert_url = certification_url or source_link
    result: dict[str, Any] = {"name": name, "prefecture": pref}

    existing, matched_by, match = resolve_existing_facility(
        client,
        name,
        pref,
        address=member.get("address"),
    )
    if matched_by:
        result["matched_by"] = matched_by
    if match:
        result["match_score"] = match.get("match_score")

    if existing:
        result["action"] = "existing"
        result["facility_id"] = existing.get("id")
        certs = existing.get("certifications") or []
        if certification in certs:
            result["status"] = "skip_has_cert"
            return result
        updates = merge_facility_updates(
            existing,
            {
                "certifications": [certification],
                "certification_urls": {certification: cert_url},
            },
        )
        if not updates:
            result["status"] = "skip_no_updates"
            return result
        updates["source_link"] = source_link
        if dry_run:
            result["status"] = "would_edit_request"
            result["updates"] = updates
            return result
        try:
            resp = client.update_facility(existing["id"], updates)
            result["status"] = "edit_request"
            result["edit_request_id"] = resp.get("edit_request_id")
            return result
        except AgentApiError as e:
            result["status"] = "error"
            result["error"] = str(e)
            return result

    place: dict[str, Any] | None = None
    addr = normalize_member_address(member.get("address") or "")
    if resolve_places and addr:
        try:
            candidates = fetch_place_candidates_address_first(
                name, pref or "", addr, max_results=5
            )["candidates"]
            place = _pick_place(candidates, addr)
        except PlacesError:
            place = None

    payload = build_registration_payload(
        member,
        certification=certification,
        source_link=source_link,
        certification_url=cert_url,
        place=place,
    )
    payload["tags"] = filter_valid_tags(payload.get("tags"))
    prepared, _status, _detail = client.prepare_facility_payload(payload, place=place)

    if dry_run:
        result["action"] = "new"
        result["status"] = "would_register"
        result["address"] = prepared.get("address")
        result["has_coords"] = prepared.get("lat") is not None
        return result

    try:
        resp = client.register_facility(prepared)
        body = resp.get("facility") if isinstance(resp.get("facility"), dict) else resp
        result["action"] = "new"
        if body.get("edit_request_id"):
            result["status"] = "edit_request"
            result["facility_id"] = body.get("id")
            result["edit_request_id"] = body.get("edit_request_id")
        else:
            result["status"] = "registered"
            result["facility_id"] = body.get("id")
        return result
    except AgentApiError as e:
        result["action"] = "new"
        result["status"] = "error"
        result["error"] = str(e)
        return result


def process_queue(
    client: AgentApiClient,
    members: list[dict[str, Any]],
    *,
    certification: str,
    source_link: str,
    certification_url: str | None = None,
    dry_run: bool = False,
    scan_only: bool = False,
    interval_sec: float = DEFAULT_INTERVAL_SEC,
    offset: int = 0,
    limit: int | None = None,
) -> dict[str, Any]:
    items = members[offset:]
    if limit is not None and limit > 0:
        items = items[:limit]

    log: list[dict[str, Any]] = []
    counts: dict[str, int] = {}

    for i, member in enumerate(items):
        if scan_only:
            row = scan_member(client, member, certification=certification)
            log.append(row)
            key = "existing" if row.get("existing_id") else "new"
            counts[key] = counts.get(key, 0) + 1
            continue

        row = process_member(
            client,
            member,
            certification=certification,
            source_link=source_link,
            certification_url=certification_url,
            dry_run=dry_run,
        )
        log.append(row)
        status = row.get("status", "?")
        counts[status] = counts.get(status, 0) + 1

        if not dry_run and not scan_only and i < len(items) - 1:
            time.sleep(interval_sec)

    return {
        "summary": {
            "counts": counts,
            "total": len(items),
            "dry_run": dry_run,
            "scan_only": scan_only,
            "offset": offset,
            "certification": certification,
        },
        "log": log,
    }
