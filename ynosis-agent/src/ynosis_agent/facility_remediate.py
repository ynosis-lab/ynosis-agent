"""Agent 重複誤登録の整理（正規施設へ編集依頼 + 誤登録取り下げ）。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ynosis_agent.facility_match import (
    MATCH_SCORE_MIN,
    facility_search_queries,
    score_facility_item,
)
from ynosis_agent.facility_prepare import merge_facility_updates

if TYPE_CHECKING:
    from ynosis_agent.client import AgentApiClient


def _append_note(existing: str | None, line: str) -> str:
    base = (existing or "").strip()
    if line in base:
        return base
    return f"{base}\n{line}".strip() if base else line


def find_canonical_facility(
    client: AgentApiClient,
    duplicate: dict[str, Any],
    *,
    search_limit: int = 30,
) -> dict[str, Any] | None:
    """誤登録以外で、同一とみなせる既存施設を返す。"""
    from ynosis_agent.client import AgentApiError

    dup_id = int(duplicate["id"])
    name = (duplicate.get("name") or "").strip()
    prefecture = duplicate.get("prefecture")
    if not name:
        return None

    best_score = 0
    best_item: dict[str, Any] | None = None
    queries: list[str] = []
    for q in facility_search_queries(name):
        if q not in queries:
            queries.append(q)

    for q in queries:
        params: dict[str, Any] = {"q": q, "limit": search_limit}
        if prefecture:
            params["prefecture"] = prefecture
        try:
            res = client.search_facilities(params)
        except AgentApiError:
            continue
        for item in res.get("items") or []:
            if int(item.get("id") or 0) == dup_id:
                continue
            if prefecture and (item.get("prefecture") or "") != prefecture:
                continue
            sc = score_facility_item(name, item)
            if sc > best_score:
                best_score = sc
                best_item = item

    if best_score < MATCH_SCORE_MIN or best_item is None:
        return None
    return best_item


def remediate_duplicate_facility(
    client: AgentApiClient,
    duplicate_id: int,
    *,
    canonical_id: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """正規施設へ編集依頼を出し、誤登録側を withdraw する。"""
    duplicate = client.get_facility(duplicate_id)
    if duplicate.get("is_agent_approved"):
        return {"ok": False, "error": "承認済みのため取り下げ不可", "duplicate_id": duplicate_id}

    canonical: dict[str, Any] | None
    if canonical_id is not None:
        canonical = client.get_facility(canonical_id)
    else:
        canonical = find_canonical_facility(client, duplicate)

    if canonical is None:
        return {
            "ok": False,
            "action": "no_canonical",
            "duplicate_id": duplicate_id,
            "duplicate_name": duplicate.get("name"),
        }

    canon_id = int(canonical["id"])
    canonical = client.get_facility(canon_id)
    marker = (
        f"[Agent重複整理] 未承認ID {duplicate_id}「{duplicate.get('name')}」は"
        f" 当施設（ID {canon_id}）と同一の誤登録。Agent 側で取り下げ{'予定' if dry_run else '済み'}。"
    )
    proposed = dict(duplicate)
    proposed["notes"] = _append_note(canonical.get("notes"), marker)
    updates = merge_facility_updates(canonical, proposed) or {}
    if proposed.get("notes") != canonical.get("notes"):
        updates["notes"] = proposed["notes"]

    result: dict[str, Any] = {
        "ok": True,
        "action": "remediate",
        "duplicate_id": duplicate_id,
        "duplicate_name": duplicate.get("name"),
        "canonical_id": canon_id,
        "canonical_name": canonical.get("name"),
        "updates": updates,
        "dry_run": dry_run,
    }

    if dry_run:
        return result

    edit_request_id = None
    if not updates:
        result["warning"] = "正規施設への追記差分なし（認定・タグは既に付与済みの可能性）"
    else:
        resp = client.update_facility(canon_id, updates)
        edit_request_id = resp.get("edit_request_id")
        if not edit_request_id:
            result["warning"] = "編集依頼が作成されなかった（差分なし扱い）"
    withdraw = client.withdraw_facility(duplicate_id)
    result["edit_request_id"] = edit_request_id
    result["withdraw"] = withdraw
    return result
