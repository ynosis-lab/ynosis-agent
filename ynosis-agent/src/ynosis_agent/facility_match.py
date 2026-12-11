"""施設名の類似度と Agent 検索結果からの既存施設照合。

サーバー `dedup_service`（docs/spec/logic/dedup.md）と同一の正規化・閾値。
登録前の重複確認は CLI / MCP / 任意スクリプトから共通利用する。
"""

from __future__ import annotations

import difflib
import math
import re
import unicodedata
from typing import TYPE_CHECKING, Any, Literal

import pykakasi

if TYPE_CHECKING:
    from ynosis_agent.client import AgentApiClient

_kks = pykakasi.kakasi()

NEARBY_RADIUS_METERS = 50.0
NAME_SIMILARITY_HIGH = 0.8
NAME_SIMILARITY_LOW_WITH_LOCATION_HINT = 0.5
# find_existing_facility が「既存ヒット」と返す最低スコア（0〜100）
MATCH_SCORE_MIN = 85


def normalize_facility_name(name: str) -> str:
    """表記ゆれを吸収するための正規化（backend dedup_service と同期）。"""
    text = unicodedata.normalize("NFKC", name)
    text = re.sub(r"[\s・･\-‐‑–—_/]+", "", text)
    text = re.sub(r"[（(][^）)]*[）)]", "", text)
    text = re.sub(r"(温泉|旅館|ホテル)$", "", text)
    romaji = "".join(item["hepburn"] for item in _kks.convert(text))
    return romaji.lower()


def name_similarity(a: str, b: str) -> float:
    """2つの施設名の類似度（0.0〜1.0）。"""
    norm_a, norm_b = normalize_facility_name(a), normalize_facility_name(b)
    if not norm_a or not norm_b:
        return 0.0
    return difflib.SequenceMatcher(None, norm_a, norm_b).ratio()


def haversine_distance_meters(
    lat1: float, lng1: float, lat2: float, lng2: float
) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(a))


def compound_facility_name_variants(full: str) -> list[str]:
    """「長湯温泉　紅葉館」→ 全体・温泉地名・施設名（旅館名）などの候補。"""
    full = (full or "").strip()
    if not full:
        return []
    out: list[str] = []

    def add(s: str) -> None:
        s = s.strip()
        if s and s not in out:
            out.append(s)

    add(full)
    spaced = re.sub(r"[　・･/／]", " ", full)
    for part in spaced.split():
        add(part)
    m = re.match(r"^(.+?温泉)\s+(.+)$", spaced)
    if m:
        add(m.group(1).strip())
        add(m.group(2).strip())
    return out


def facility_search_queries(name: str) -> list[str]:
    """Agent 検索用クエリ（括弧内読みを除いた表記・複合名の分割も含める）。"""
    clean = (name or "").strip()
    if not clean:
        return []
    queries: list[str] = []
    for variant in compound_facility_name_variants(clean):
        if variant not in queries:
            queries.append(variant)
    no_paren = re.sub(r"[（(].*?[）)]", "", clean).strip()
    if no_paren and no_paren not in queries:
        queries.append(no_paren)
    return queries


def _compound_onsen_inn_parts(full: str) -> tuple[str | None, str | None]:
    spaced = re.sub(r"[　・･/／]", " ", (full or "").strip())
    m = re.match(r"^(.+?温泉)\s+(.+)$", spaced)
    if not m:
        return None, None
    return m.group(1).strip(), m.group(2).strip()


def _match_inn_name_with_onsen_tag(csv_label: str, db_name: str, onsen_name: str) -> bool:
    """CSV が「xx温泉 yy旅館」で DB が name=yy + onsen_name=xx のとき。"""
    if not onsen_name or not db_name:
        return False
    spaced = re.sub(r"[　・･/／]", " ", (csv_label or "").strip())
    m = re.match(r"^(.+?温泉)\s+(.+)$", spaced)
    if not m:
        return False
    onsen_part, inn_part = m.group(1).strip(), m.group(2).strip()
    if len(inn_part) < 2:
        return False
    return (
        name_similarity(inn_part, db_name) >= NAME_SIMILARITY_HIGH
        and name_similarity(onsen_part, onsen_name) >= NAME_SIMILARITY_HIGH
    )


def _core_name_in_facility_name(query: str, facility_name: str) -> bool:
    """「みかゑり温泉」⊂「鉄輪温泉 みかゑり温泉」のような部分一致。"""
    core = normalize_facility_name(query)
    norm_db = normalize_facility_name(facility_name)
    if len(core) < 2:
        return False
    return core in norm_db


def score_facility_item(candidate_name: str, item: dict[str, Any]) -> int:
    """検索結果1件との一致スコア（0〜100）。"""
    db_name = item.get("name") or ""
    onsen_name = (item.get("onsen_name") or "").strip()
    if onsen_name and _match_inn_name_with_onsen_tag(candidate_name, db_name, onsen_name):
        return 95

    onsen_part, inn_part = _compound_onsen_inn_parts(candidate_name)
    best = 0
    for label in compound_facility_name_variants(candidate_name):
        if onsen_part and inn_part and label == onsen_part:
            continue
        score = name_similarity(label, db_name)
        contains = _core_name_in_facility_name(label, db_name)
        for alias in item.get("aliases") or []:
            alias_name = alias.get("name") if isinstance(alias, dict) else alias
            if alias_name:
                alias_str = str(alias_name)
                score = max(score, name_similarity(label, alias_str))
                contains = contains or _core_name_in_facility_name(label, alias_str)
        if contains:
            best = max(best, 100 if score >= 0.95 else 95)
        elif score >= 0.95:
            best = max(best, 100)
        elif score >= NAME_SIMILARITY_HIGH:
            best = max(best, 90)
    return best


def _score_with_location(
    compare_names: list[str],
    item: dict[str, Any],
    lat: float | None,
    lng: float | None,
) -> int:
    base = max(score_facility_item(cn, item) for cn in compare_names)
    if base >= MATCH_SCORE_MIN:
        return base
    if lat is None or lng is None:
        return base
    item_lat, item_lng = item.get("lat"), item.get("lng")
    if item_lat is None or item_lng is None:
        return base
    distance = haversine_distance_meters(lat, lng, float(item_lat), float(item_lng))
    if distance > NEARBY_RADIUS_METERS:
        return base
    sim = max(name_similarity(cn, item.get("name") or "") for cn in compare_names)
    if sim >= NAME_SIMILARITY_LOW_WITH_LOCATION_HINT:
        return max(base, 85)
    return base


def find_existing_facility(
    client: AgentApiClient,
    name: str,
    prefecture: str | None = None,
    *,
    compare_names: list[str] | None = None,
    queries: list[str] | None = None,
    lat: float | None = None,
    lng: float | None = None,
    search_limit: int = 30,
    expected_areas: set[str] | frozenset[str] | None = None,
) -> dict[str, Any] | None:
    """Agent 検索で既存施設を探す。見つかれば `{ facility, match_score, name_similarity }`。"""
    from ynosis_agent.client import AgentApiError

    primary = (name or "").strip()
    if not primary:
        return None

    names = list(compare_names) if compare_names else [primary]
    if primary not in names:
        names.insert(0, primary)

    search_qs: list[str] = []
    if queries:
        search_qs.extend(q.strip() for q in queries if q and q.strip())
    for cn in names:
        for q in facility_search_queries(cn):
            if q not in search_qs:
                search_qs.append(q)

    candidates: list[tuple[int, float, dict[str, Any]]] = []

    for q in search_qs:
        params: dict[str, Any] = {"q": q, "limit": search_limit}
        if prefecture:
            params["prefecture"] = prefecture
        try:
            res = client.search_facilities(params)
        except AgentApiError:
            continue
        for item in res.get("items") or []:
            if prefecture and (item.get("prefecture") or "") != prefecture:
                continue
            if expected_areas:
                area = (item.get("area") or "").strip()
                if area and area not in expected_areas:
                    continue
            sc = _score_with_location(names, item, lat, lng)
            if sc < MATCH_SCORE_MIN:
                continue
            sim = max(name_similarity(cn, item.get("name") or "") for cn in names)
            candidates.append((sc, sim, item))

    if not candidates:
        return None

    def _rank(entry: tuple[int, float, dict[str, Any]]) -> tuple[int, float, int]:
        sc, sim, item = entry
        unapproved_agent = bool(item.get("is_agent_registered")) and not item.get(
            "is_agent_approved"
        )
        # 未承認 Agent 誤登録より、承認済み既存を優先（スコア同程度でも正規を選ぶ）
        return (sc - (15 if unapproved_agent else 0), sim, 0 if unapproved_agent else 1)

    best_score, best_sim, best_item = max(candidates, key=_rank)
    return {
        "facility": best_item,
        "match_score": best_score,
        "name_similarity": best_sim,
    }


def find_existing_facility_candidates(
    client: AgentApiClient,
    name: str,
    prefecture: str | None = None,
    *,
    compare_names: list[str] | None = None,
    queries: list[str] | None = None,
    lat: float | None = None,
    lng: float | None = None,
    search_limit: int = 30,
    expected_areas: set[str] | frozenset[str] | None = None,
    max_candidates: int = 10,
) -> list[dict[str, Any]]:
    """重複候補をスコア順に複数返す（同一 facility_id は最高スコアのみ）。"""
    from ynosis_agent.client import AgentApiError

    primary = (name or "").strip()
    if not primary:
        return []

    names = list(compare_names) if compare_names else [primary]
    if primary not in names:
        names.insert(0, primary)

    search_qs: list[str] = []
    if queries:
        search_qs.extend(q.strip() for q in queries if q and q.strip())
    for cn in names:
        for q in facility_search_queries(cn):
            if q not in search_qs:
                search_qs.append(q)

    by_id: dict[int, tuple[int, float, dict[str, Any]]] = {}

    for q in search_qs:
        params: dict[str, Any] = {"q": q, "limit": search_limit}
        if prefecture:
            params["prefecture"] = prefecture
        try:
            res = client.search_facilities(params)
        except AgentApiError:
            continue
        for item in res.get("items") or []:
            fid = item.get("id")
            if fid is None:
                continue
            if prefecture and (item.get("prefecture") or "") != prefecture:
                continue
            if expected_areas:
                area = (item.get("area") or "").strip()
                if area and area not in expected_areas:
                    continue
            sc = _score_with_location(names, item, lat, lng)
            if sc < MATCH_SCORE_MIN:
                continue
            sim = max(name_similarity(cn, item.get("name") or "") for cn in names)
            prev = by_id.get(int(fid))
            if prev is None or sc > prev[0] or (sc == prev[0] and sim > prev[1]):
                by_id[int(fid)] = (sc, sim, item)

    ranked = sorted(
        by_id.values(),
        key=lambda entry: (
            entry[0] - (15 if entry[2].get("is_agent_registered") and not entry[2].get("is_agent_approved") else 0),
            entry[1],
        ),
        reverse=True,
    )
    out: list[dict[str, Any]] = []
    for sc, sim, item in ranked[: max(1, max_candidates)]:
        out.append(
            {
                "facility": item,
                "match_score": sc,
                "name_similarity": sim,
            }
        )
    return out


MatchSource = Literal["name", "address"]


def unwrap_facility_match(match: dict[str, Any] | None) -> dict[str, Any] | None:
    """find_existing_facility の戻り `{ facility, ... }` から facility を取り出す。"""
    if not match:
        return None
    if "facility" in match:
        return match["facility"]
    return match if match.get("id") is not None else None


def normalize_address_for_match(addr: str) -> str:
    """住所照合用正規化（NFKC・郵便番号除去・空白除去）。"""
    a = unicodedata.normalize("NFKC", (addr or "").strip())
    a = re.sub(r"^〒?\d{3}-?\d{4}\s*", "", a)
    a = re.sub(r"番地", "", a)
    return re.sub(r"\s+", "", a)


def addresses_match(a: str, b: str) -> bool:
    na, nb = normalize_address_for_match(a), normalize_address_for_match(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    tail = min(len(na), len(nb), 12)
    return na[-tail:] == nb[-tail:]


def find_facility_by_address(
    client: AgentApiClient,
    address: str,
    prefecture: str | None = None,
    *,
    search_limit: int = 15,
) -> dict[str, Any] | None:
    """Agent 検索 + 番地一致で既存施設を探す（表記ゆれ救済）。"""
    from ynosis_agent.client import AgentApiError

    norm = normalize_address_for_match(address)
    if len(norm) < 8:
        return None
    query = norm[-16:]
    params: dict[str, Any] = {"q": query, "limit": search_limit}
    if prefecture:
        params["prefecture"] = prefecture
    try:
        res = client.search_facilities(params)
    except AgentApiError:
        return None
    for item in res.get("items") or []:
        if prefecture and (item.get("prefecture") or "") != prefecture:
            continue
        if addresses_match(address, item.get("address") or ""):
            return item
    return None


def resolve_existing_facility(
    client: AgentApiClient,
    name: str,
    prefecture: str | None = None,
    *,
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
    search_limit: int = 30,
) -> tuple[dict[str, Any] | None, MatchSource | None, dict[str, Any] | None]:
    """名前照合 → 住所照合の順で既存施設を返す。

    Returns:
        (facility, matched_by, name_match_meta)
    """
    match = find_existing_facility(
        client,
        name,
        prefecture,
        lat=lat,
        lng=lng,
        search_limit=search_limit,
    )
    facility = unwrap_facility_match(match)
    if facility:
        return facility, "name", match
    if address:
        by_addr = find_facility_by_address(
            client, address, prefecture, search_limit=search_limit
        )
        if by_addr:
            return by_addr, "address", None
    return None, None, match
