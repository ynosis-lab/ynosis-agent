"""Ynosis エージェント MCP サーバー（stdio）。`pip install 'ynosis-agent[mcp]'` 後に `ynosis-agent-mcp`。"""

from __future__ import annotations

import json
from typing import Any, Literal

from ynosis_agent.client import AgentApiClient, AgentApiError
from ynosis_agent.csv_import import facilities_from_csv, row_to_facility_payload
from ynosis_agent.facility_match import (
    find_existing_facility as match_existing_facility,
    find_existing_facility_candidates as match_existing_facility_candidates,
)
from ynosis_agent.facility_prepare import resolve_place_for_payload
from ynosis_agent.facility_remediate import remediate_duplicate_facility as remediate_dup
from ynosis_agent.places import (
    PLACE_RESOLVE_LLM_HINT,
    PlacesError,
    build_place_query,
    fetch_place_candidates_address_first,
    google_maps_api_key_configured,
    is_google_maps_key_missing_error,
    place_key_missing_response,
    resolve_place_candidates as fetch_place_candidates,
)
from ynosis_agent.analyze_register import (
    prepare_register_payload_from_analyze as build_register_payload_from_analyze,
)
from ynosis_agent.prepare import prepare_parsed_for_save
from ynosis_agent.mcp_resources import REGISTRATION_GUIDE, SPRING_QUALITY_VOCABULARY
from ynosis_agent.search_facilities_tool import search_facilities_tool_description

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as e:  # pragma: no cover
    raise SystemExit(
        "MCP 依存がありません。次を実行してください: pip install 'ynosis-agent[mcp]'"
    ) from e

mcp = FastMCP(
    "ynosis-agent",
    instructions=(
        "Ynosis（温泉データベース）への施設・成分表登録・検索用ツール。"
        "新規施設登録前: find_existing_facility で重複確認 → 既存なら update_facility、"
        "新規のみ 公式等で住所調査 → （任意）resolve_place_candidates(address=フル住所・要 GOOGLE_MAPS_API_KEY）"
        "→ キーなしなら address / google_maps_url だけで register_facility 可。"
        "検索は search_facilities / get_facility / find_existing_facility。"
        "登録手順・泉質語彙は MCP リソース ynosis://agent/registration-guide 等。"
        "施設登録は register_facilities_batch または register_facility。"
        "成分表は analyze_source_image（本番二段 OCR・Web upload 同等）→ "
        "prepare_register_payload_from_analyze → register_source。"
        "新規源泉は image_path 必須。OCR は並列禁止・20秒以上間隔。"
        "YNOSIS_AGENT_API_KEY（または AGENT_API_KEY）が必要。"
        "CLI は ynosis-agent コマンド。"
    ),
)


def _client() -> AgentApiClient:
    return AgentApiClient()


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


@mcp.resource("ynosis://agent/registration-guide")
def agent_registration_guide_resource() -> str:
    """Ynosis Agent 登録手順（要点）。"""
    return REGISTRATION_GUIDE


@mcp.resource("ynosis://agent/spring-quality-vocabulary")
def spring_quality_vocabulary_resource() -> str:
    """泉質語彙・検索正規化メモ。"""
    return SPRING_QUALITY_VOCABULARY


@mcp.tool()
def resolve_place_candidates(
    query: str | None = None,
    name: str | None = None,
    prefecture: str | None = None,
    address: str | None = None,
    onsen_name: str | None = None,
    max_results: int = 5,
) -> str:
    """Google Places で座標候補を返す。要 GOOGLE_MAPS_API_KEY（yna_ とは別）。未設定時は代替手順を返す。"""
    if not google_maps_api_key_configured():
        return _json(place_key_missing_response())
    try:
        q = (query or "").strip()
        if q:
            candidates = fetch_place_candidates(q, max_results=max_results)
            return _json(
                {
                    "query": q,
                    "candidates": candidates,
                    "llm_hint": PLACE_RESOLVE_LLM_HINT,
                }
            )
        addr = (address or "").strip()
        reg_name = (name or "").strip()
        pref = (prefecture or "").strip()
        if addr and reg_name:
            fetched = fetch_place_candidates_address_first(
                reg_name, pref, addr, max_results=max_results
            )
            return _json(fetched)
        q = build_place_query(reg_name, prefecture=pref or None, address=addr or None, onsen_name=onsen_name)
        candidates = fetch_place_candidates(q, max_results=max_results)
        hint = PLACE_RESOLVE_LLM_HINT
        if not addr:
            hint += " 住所未知: 公式等で調べてから address を渡すこと（name+県だけの一括検索は不可）。"
        return _json({"query": q, "candidates": candidates, "llm_hint": hint})
    except (PlacesError, ValueError) as e:
        if is_google_maps_key_missing_error(e):
            return _json(place_key_missing_response())
        return _json({"error": str(e)})


@mcp.tool()
def prepare_facility_for_register(
    facility: dict[str, Any],
    place: dict[str, Any] | None = None,
) -> str:
    """register 前にタグ整理・座標候補付与。place は LLM が resolve_place_candidates から選んだ1件。"""
    try:
        payload, status, detail = resolve_place_for_payload(facility, place=place)
        return _json({"payload": payload, "place_status": status, "detail": detail})
    except (PlacesError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def register_facility(facility: dict[str, Any], dry_run: bool = False) -> str:
    """施設を1件登録する（FacilityCreate 形式）。dry_run でサーバー側検査（必須・重複・タグ）。"""
    try:
        if dry_run:
            return _json(_client().register_facility(facility, dry_run=True))
        return _json(_client().register_facility(facility))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def withdraw_facility(facility_id: int) -> str:
    """未承認 Agent 新規施設を取り下げ（削除）。重複誤登録の整理用。"""
    try:
        return _json(_client().withdraw_facility(facility_id))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def withdraw_source(source_id: int) -> str:
    """未承認 Agent 新規源泉を取り下げ（削除）。空欄誤登録の整理用。"""
    try:
        return _json(_client().withdraw_source(source_id))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def withdraw_edit_request(edit_request_id: int) -> str:
    """未確定の Agent 編集依頼を提出者が取り下げる（出し直し用）。"""
    try:
        return _json(_client().withdraw_edit_request(edit_request_id))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def request_facility_deletion(facility_id: int, reason: str, source_link: str) -> str:
    """施設の削除依頼（管理者承認後に削除）。source_link 必須。"""
    try:
        return _json(
            _client().request_facility_deletion(
                facility_id, reason=reason, source_link=source_link
            )
        )
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def request_source_deletion(source_id: int, reason: str, source_link: str) -> str:
    """源泉の削除依頼（管理者承認後に削除）。source_link 必須。"""
    try:
        return _json(
            _client().request_source_deletion(
                source_id, reason=reason, source_link=source_link
            )
        )
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def remediate_duplicate_facility(
    duplicate_id: int,
    canonical_id: int | None = None,
    dry_run: bool = False,
) -> str:
    """正規施設へ編集依頼（備考に重複整理メモ）→ 誤登録を withdraw。"""
    try:
        return _json(
            remediate_dup(
                _client(),
                duplicate_id,
                canonical_id=canonical_id,
                dry_run=dry_run,
            )
        )
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def find_existing_facility(
    name: str,
    prefecture: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
    search_limit: int = 30,
) -> str:
    """登録前に既存施設を照合（未承認含む）。ヒット時は update_facility、無ければ新規 register_facility。facility.has_facility_photo が代表写真の有無。"""
    try:
        result = match_existing_facility(
            _client(),
            name,
            prefecture,
            lat=lat,
            lng=lng,
            search_limit=search_limit,
        )
        if result is None:
            return _json({"match": None, "hint": "既存施設なし。resolve_place_candidates の後 register_facility。"})
        return _json({"match": result})
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def find_existing_facility_candidates(
    name: str,
    prefecture: str | None = None,
    max_candidates: int = 10,
    search_limit: int = 30,
) -> str:
    """重複候補をスコア順に複数返す。"""
    try:
        candidates = match_existing_facility_candidates(
            _client(),
            name,
            prefecture,
            max_candidates=max_candidates,
            search_limit=search_limit,
        )
        return _json({"candidates": candidates})
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def get_facilities_search_options() -> str:
    """施設検索の has_analysis / status / sort / limit / tags AND 等の説明。"""
    try:
        return _json(_client().get_facilities_search_meta())
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def list_my_edit_requests(
    status: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
    fields: str | None = None,
) -> str:
    """自分の編集依頼と承認状況（省略時 fields=compact）。"""
    try:
        params = {k: v for k, v in {"status": status, "limit": limit, "offset": offset, "fields": fields}.items() if v is not None}
        return _json(_client().list_my_edit_requests(**params))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def get_my_edit_request(edit_request_id: int) -> str:
    """自分が提出した編集依頼の詳細（proposed_changes・base_snapshot）。"""
    try:
        return _json(_client().get_my_edit_request(edit_request_id))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def link_source_to_facility(
    facility_id: int,
    source_id: int,
    client_request_id: str | None = None,
) -> str:
    """既存成分表を施設に紐付ける（複製しない・冪等）。client_request_id で再送時は初回と同じ応答。"""
    try:
        return _json(
            _client().link_source_to_facility(
                facility_id, source_id, client_request_id=client_request_id
            )
        )
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def get_facility_work_queue(limit: int = 50) -> str:
    """一次情報不足の未承認 Agent 施設キュー。"""
    try:
        return _json(_client().get_facility_work_queue(limit=limit))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def search_facilities(
    q: str | None = None,
    prefecture: str | None = None,
    area: str | None = None,
    onsen_name: str | None = None,
    spring_type: str | None = None,
    tags: str | None = None,
    tags_match: str = "all",
    certifications: str | None = None,
    certifications_match: str = "all",
    has_analysis: str | None = None,
    status: str | None = None,
    origin_prefecture: str | None = None,
    origin_lat: float | None = None,
    origin_lng: float | None = None,
    max_distance_km: float | None = None,
    max_travel_hours: float | None = None,
    limit: int = 20,
    skip: int = 0,
    sort: str = "default",
    sort_dir: str = "asc",
    fields: str | None = None,
    result: str | None = None,
    aggregate_by: str | None = None,
    missing: str | None = None,
    missing_match: str = "any",
) -> str:
    try:
        result_payload = _client().search_facilities(
            {
                "q": q,
                "prefecture": prefecture,
                "area": area,
                "onsen_name": onsen_name,
                "spring_type": spring_type,
                "tags": tags,
                "tags_match": tags_match,
                "certifications": certifications,
                "certifications_match": certifications_match,
                "has_analysis": has_analysis,
                "status": status,
                "origin_prefecture": origin_prefecture,
                "origin_lat": origin_lat,
                "origin_lng": origin_lng,
                "max_distance_km": max_distance_km,
                "max_travel_hours": max_travel_hours,
                "limit": limit,
                "skip": skip,
                "sort": sort,
                "sort_dir": sort_dir,
                "fields": fields,
                "result": result,
                "aggregate_by": aggregate_by,
                "missing": missing,
                "missing_match": missing_match,
            }
        )
        return _json(result_payload)
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


search_facilities.__doc__ = search_facilities_tool_description()


@mcp.tool()
def get_facility(facility_id: int) -> str:
    """施設詳細を取得する（未承認可）。has_facility_photo が代表写真の有無。"""
    try:
        return _json(_client().get_facility(facility_id))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def register_facilities_batch(
    facilities: list[dict[str, Any]] | None = None,
    csv_path: str | None = None,
    continue_on_error: bool = True,
    dry_run: bool = False,
) -> str:
    """施設を一括登録する。JSON 配列または調査 CSV から。"""
    try:
        if csv_path:
            payloads = facilities_from_csv(csv_path)
        elif facilities:
            payloads = facilities
        else:
            return _json({"error": "facilities または csv_path のいずれかを指定してください"})
        if dry_run:
            return _json({"dry_run": True, "count": len(payloads), "facilities": payloads})
        return _json(
            _client().register_facilities_batch(payloads, continue_on_error=continue_on_error)
        )
    except (AgentApiError, ValueError, FileNotFoundError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def update_facility(facility_id: int, updates: dict[str, Any]) -> str:
    """既存施設を部分更新する（Agent キー時は編集依頼）。updates に source_link（根拠 URL）必須。"""
    try:
        return _json(_client().update_facility(facility_id, updates))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def update_source(source_id: int, updates: dict[str, Any]) -> str:
    """既存源泉を部分更新する（Agent キー時は編集依頼。マスタは即時変更しない）。source_link は変更するときだけ updates に含める。現値と同じ項目だけのときは edit_request_id は返らない。"""
    try:
        return _json(_client().update_source(source_id, updates))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def register_source(
    payload: dict[str, Any],
    image_path: str | None = None,
    differing_parsed_keys: list[str] | None = None,
    source_name_diff: bool = False,
    spring_location_diff: bool = False,
    custom: list[str] | None = None,
    ocr_route: str | None = None,
    source_link: str | None = None,
    source_link_hidden: bool | None = None,
    source_image_hidden: bool | None = None,
) -> str:
    """成分表付きで施設・源泉を登録する。一般キーは新規源泉に image_path 必須。管理者キーは画像省略可。
    payload に client_request_id を入れると再送時は二重登録せず初回応答を返す。応答不明時は list_my_registrations で確認。
    source_link は任意。source_link_hidden / source_image_hidden で公開抑制（非公式出所は true 推奨）。"""
    from ynosis_agent.registration_warnings import merge_agent_registration_warnings

    body = merge_agent_registration_warnings(
        payload,
        custom=custom,
        ocr_route=ocr_route,
        differing_parsed_keys=differing_parsed_keys,
        source_name_diff=source_name_diff,
        spring_location_diff=spring_location_diff,
    )
    if source_link and not body.get("source_link"):
        body = {**body, "source_link": source_link}
    if source_link_hidden is not None:
        body = {**body, "source_link_hidden": source_link_hidden}
    if source_image_hidden is not None:
        body = {**body, "source_image_hidden": source_image_hidden}
    try:
        return _json(_client().register_source(body, image_path=image_path))
    except (AgentApiError, ValueError, FileNotFoundError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def create_audit_collection_from_file(name: str, file_path: str) -> str:
    """CSV/TSV からデータ確認コレクション（kind=audit）を作成する。"""
    try:
        return _json(_client().create_audit_collection(name, file_path))
    except (AgentApiError, ValueError, FileNotFoundError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def list_save_collections() -> str:
    """Agent キー所有者の保存コレクション一覧を返す。"""
    try:
        return _json(_client().list_save_collections())
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def get_save_collection(collection_id: int) -> str:
    """保存コレクション 1 件（items・unmatched_rows 含む）。"""
    try:
        return _json(_client().get_save_collection(collection_id))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def delete_save_collection(collection_id: int) -> str:
    """保存コレクションを削除する。施設の「保存」自体は残り、コレクション紐付けのみ解除。"""
    try:
        return _json(_client().delete_save_collection(collection_id))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def sync_collection_row_memos(collection_id: int, file_path: str) -> str:
    """CSV/TSV の各行日付を、コレクション内の保存メモに追記する（既存 save のみ）。"""
    try:
        return _json(_client().sync_collection_row_memos(collection_id, file_path))
    except (AgentApiError, FileNotFoundError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def update_save_memo(facility_id: int, memo: str) -> str:
    """保存行のコレクション用メモを更新する。空文字でクリア。"""
    try:
        cleaned = memo.strip() or None
        return _json(_client().update_save_memo(facility_id, cleaned))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def register_visit(
    facility_id: int,
    visit_date: str,
    visit_count: int = 1,
    rating: float | None = None,
    memo: str | None = None,
    memo_visibility: str = "public",
) -> str:
    """既存施設に訪問（行った）記録を登録する。visit_date は YYYY-MM-DD。"""
    payload: dict = {
        "facility_id": facility_id,
        "visit_date": visit_date,
        "visit_count": visit_count,
        "memo_visibility": memo_visibility,
    }
    if rating is not None:
        payload["rating"] = rating
    if memo is not None:
        payload["memo"] = memo
    try:
        return _json(_client().register_visit(payload))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def analyze_source_image(image_path: str) -> str:
    """成分表画像を Ynosis 二段 OCR で解析する（POST /api/agent/analyze・DB 未書込）。並列禁止・20秒間隔。"""
    try:
        return _json(_client().analyze_image(image_path))
    except (AgentApiError, ValueError, FileNotFoundError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def prepare_register_payload_from_analyze(
    analyzed: dict[str, Any],
    name: str,
    prefecture: str,
    facility_id: int | None = None,
    source_id: int | None = None,
    source_name: str | None = None,
    extra: dict[str, Any] | None = None,
) -> str:
    """analyze_source_image の JSON から register_source 用 payload を組み立てる（二段 OCR 差分を registration_warnings に反映）。"""
    try:
        return _json(
            build_register_payload_from_analyze(
                analyzed,
                name=name,
                prefecture=prefecture,
                facility_id=facility_id,
                source_id=source_id,
                source_name=source_name,
                extra=extra,
            )
        )
    except (ValueError, TypeError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def build_registration_warnings(
    parsed: dict[str, Any],
    custom: list[str] | None = None,
    ocr_route: str | None = None,
    differing_parsed_keys: list[str] | None = None,
    source_name_diff: bool = False,
    spring_location_diff: bool = False,
) -> str:
    """register 用 registration_warnings を組み立てる。手元 OCR でも低信頼項目を渡せる。"""
    from ynosis_agent.registration_warnings import build_registration_warnings as _build

    route = ocr_route if ocr_route in ("vision", "azure_di", "hybrid") else None
    return _json(
        _build(
            parsed,
            custom=custom,
            ocr_route=route,
            differing_parsed_keys=differing_parsed_keys,
            source_name_diff=source_name_diff,
            spring_location_diff=spring_location_diff,
        )
    )


@mcp.tool()
def prepare_parsed(parsed: dict[str, Any]) -> str:
    """register 前の parsed 整形（mg 換算・total_mg_excludes_gas は保持）。"""
    try:
        return _json(prepare_parsed_for_save(parsed))
    except Exception as e:
        return _json({"error": str(e)})


@mcp.tool()
def find_similar_sources(source: dict[str, Any]) -> str:
    """登録前に成分が近い既存源泉を検索する。"""
    try:
        return _json(_client().find_similar_sources(source))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def get_tag_options() -> str:
    """登録可能な施設タグ一覧を返す（search_facilities の tags に使う）。"""
    try:
        return _json({"tags": _client().get_tag_options()})
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def get_certification_options() -> str:
    """登録・検索可能な認定・選定一覧を返す（search_facilities の certifications に使う）。"""
    try:
        return _json({"certifications": _client().get_certification_options()})
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def preview_csv_row(row: dict[str, str]) -> str:
    """調査 CSV の1行を FacilityCreate にマッピングした結果をプレビューする。"""
    try:
        return _json(row_to_facility_payload(row))
    except ValueError as e:
        return _json({"error": str(e)})


@mcp.tool()
def upload_facility_photo(facility_id: int, image_path: str) -> str:
    """施設の代表写真をアップロードする。画面と同じく編集者以上の Agent キーが必要。"""
    try:
        return _json(_client().upload_facility_photo(facility_id, image_path))
    except (AgentApiError, ValueError, FileNotFoundError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def upload_source_image(source_id: int, image_path: str) -> str:
    """成分表の証憑画像をアップロードする。"""
    try:
        return _json(_client().upload_source_image(source_id, image_path))
    except (AgentApiError, ValueError, FileNotFoundError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def fetch_hitou_members() -> str:
    """日本秘湯を守る会の会員宿一覧を公式サイトから取得する（登録キュー作成用）。"""
    from ynosis_agent.hitou_members import HITOU_LIST_URL, fetch_hitou_members as _fetch

    try:
        members = _fetch()
        return _json({"count": len(members), "source_url": HITOU_LIST_URL, "members": members})
    except Exception as e:
        return _json({"error": str(e)})


@mcp.tool()
def create_facility_article(facility_id: int, title: str, body: str) -> str:
    """施設にユーザー記事（Markdown）を投稿。リンクは ynosis 内のみ。著者は Agent キー主体。"""
    try:
        return _json(_client().create_facility_article(facility_id, title=title, body=body))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def delete_facility_article(facility_id: int, article_id: int) -> str:
    """施設ユーザー記事を削除。著者または admin の Agent キーのみ。"""
    try:
        _client().delete_facility_article(facility_id, article_id)
        return _json({"ok": True, "facility_id": facility_id, "article_id": article_id})
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def link_facility_note(facility_id: int, note_id: str) -> str:
    """既存草子ノート（notes.note_id）を施設記事タブに紐付け。要 admin/editor の Agent 主体。"""
    try:
        return _json(_client().link_facility_note(facility_id, note_id))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def search_facility_notes_for_link(facility_id: int, q: str) -> str:
    """施設への草子紐付け前に、タイトル部分一致で note_id を探す。"""
    try:
        return _json(_client().search_facility_note_links(facility_id, q))
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def process_facility_registration_queue(
    members: list[dict[str, Any]],
    certification: str,
    source_link: str,
    certification_url: str | None = None,
    scan_only: bool = False,
    dry_run: bool = False,
    interval_seconds: float = 20,
    offset: int = 0,
    limit: int | None = None,
) -> str:
    """施設キュー（JSON 配列）を重複確認→登録/編集依頼。20秒間隔。scan_only / dry_run 可。"""
    from ynosis_agent.certification_batch import process_queue

    try:
        return _json(
            process_queue(
                _client(),
                members,
                certification=certification,
                source_link=source_link,
                certification_url=certification_url,
                dry_run=dry_run,
                scan_only=scan_only,
                interval_sec=interval_seconds,
                offset=offset,
                limit=limit,
            )
        )
    except (AgentApiError, ValueError) as e:
        return _json({"error": str(e)})


@mcp.tool()
def admin_analytics_summary(
    date_from: str | None = None,
    date_to: str | None = None,
    include_admins: bool = False,
    include_bots: bool = False,
) -> str:
    """管理者 Agent のみ。アクセス分析 PV/UU 推移。"""
    try:
        params = {
            k: v
            for k, v in {
                "date_from": date_from,
                "date_to": date_to,
                "include_admins": include_admins,
                "include_bots": include_bots,
            }.items()
            if v is not None
        }
        return _json(_client().admin_analytics_summary(**params))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def admin_analytics_report(
    date_from: str | None = None,
    date_to: str | None = None,
    sections: str | None = None,
    limit: int = 50,
    include_admins: bool = False,
    include_bots: bool = False,
) -> str:
    """管理者 Agent のみ。JST 期間のアクセス分析レポート。sections で totals/daily/facility_ranking/page_types/notes/referrer_domains/referrer_components/search_terms/search_zero_hits/location/search_prefecture/search_tags を選択（省略時は全件）。include_admins/include_bots でボット・管理者を含める。"""
    try:
        params = {
            k: v
            for k, v in {
                "date_from": date_from,
                "date_to": date_to,
                "sections": sections,
                "limit": limit,
                "include_admins": include_admins,
                "include_bots": include_bots,
            }.items()
            if v is not None
        }
        return _json(_client().admin_analytics_report(**params))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def admin_analytics_facility_insights(
    date_from: str | None = None,
    date_to: str | None = None,
    facility_limit: int = 50,
    search_limit: int = 30,
    include_admins: bool = False,
    include_bots: bool = False,
) -> str:
    """（非推奨）admin_analytics_report の sections=facility_ranking,search_terms 相当。"""
    try:
        params = {
            k: v
            for k, v in {
                "date_from": date_from,
                "date_to": date_to,
                "facility_limit": facility_limit,
                "search_limit": search_limit,
                "include_admins": include_admins,
                "include_bots": include_bots,
            }.items()
            if v is not None
        }
        return _json(_client().admin_analytics_facility_insights(**params))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def admin_run_daily_aggregate(date: str | None = None) -> str:
    """管理者 Agent のみ。JST 1 日分の日次集計（生ログ削除なし）。"""
    try:
        params: dict[str, Any] = {}
        if date:
            params["date"] = date
        return _json(_client().admin_run_daily_aggregate(**params))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def admin_registration_stats(
    date_from: str | None = None,
    date_to: str | None = None,
    omit_zero_days: bool = False,
) -> str:
    """管理者 Agent のみ。登録データ推移（JST）。"""
    try:
        params: dict[str, Any] = {}
        if date_from:
            params["date_from"] = date_from
        if date_to:
            params["date_to"] = date_to
        if omit_zero_days:
            params["omit_zero_days"] = True
        return _json(_client().admin_registration_stats(**params))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def admin_usage_monthly(year: int | None = None, month: int | None = None) -> str:
    """管理者 Agent のみ。LLM トークン利用。"""
    try:
        params = {k: v for k, v in {"year": year, "month": month}.items() if v is not None}
        return _json(_client().admin_usage_monthly(**params))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def admin_notes_sync() -> str:
    """管理者 Agent のみ。草子ファイル → DB 同期。"""
    try:
        return _json(_client().admin_notes_sync())
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def admin_notes_embed() -> str:
    """管理者 Agent のみ。草子 embedding 生成（コストあり）。"""
    try:
        return _json(_client().admin_notes_embed())
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def admin_analytics_raw_logs(
    page: int = 1,
    page_size: int = 50,
    event_type: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> str:
    """管理者 Agent のみ。event_log 一覧（PII マスク済み）。"""
    try:
        params: dict[str, Any] = {"page": page, "page_size": page_size}
        if event_type:
            params["event_type"] = event_type
        if date_from:
            params["date_from"] = date_from
        if date_to:
            params["date_to"] = date_to
        return _json(_client().admin_analytics_raw_logs(**params))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def admin_notes_list(
    stats_days: int | None = None,
    limit: int | None = None,
    offset: int | None = None,
    min_view_count: int | None = None,
) -> str:
    """管理者 Agent のみ。取り込み済み草子一覧（limit 省略時 API 既定 100）。"""
    try:
        params: dict[str, Any] = {}
        if stats_days is not None:
            params["stats_days"] = stats_days
        if limit is not None:
            params["limit"] = limit
        if offset is not None:
            params["offset"] = offset
        if min_view_count is not None:
            params["min_view_count"] = min_view_count
        return _json(_client().admin_notes_list(**params))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def admin_source_statistics_rebuild() -> str:
    """管理者 Agent のみ。源泉統計スナップショット再集計（重い）。"""
    try:
        return _json(_client().admin_source_statistics_rebuild())
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def list_review_queue(
    target_type: str | None = None,
    limit: int | None = None,
    skip: int | None = None,
) -> str:
    """管理者 Agent（判定・ランナー用キー）。承認待ち ER・成分表・施設のキュー。skip でページ送り（API 既定 limit 最大 100）。"""
    try:
        params = {
            k: v
            for k, v in {
                "target_type": target_type,
                "limit": limit,
                "skip": skip,
            }.items()
            if v is not None
        }
        return _json(_client().list_review_queue(**params))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def withdraw_review_ballot(
    target_type: str,
    target_id: int,
    mode: str = "live",
) -> str:
    """管理者 Agent。自分の判定票を撤回する。修正したい場合は withdraw → submit_review_ballot の順。"""
    try:
        return _json(
            _client().withdraw_review_ballot(target_type, target_id, mode=mode)
        )
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def submit_review_ballot(
    target_type: str,
    target_id: int,
    verdict: Literal["approve", "reject", "hold"],
    checklist: dict[str, str],
    reason: str,
    evidence_quotes: list[dict[str, Any]] | None = None,
    pages_checked: list[str] | None = None,
    reject_category: str | None = None,
    mode: Literal["shadow", "live"] | None = None,
) -> str:
    """管理者 Agent。判定票を1件提出（A/B キー。詳細は approval_ensemble 仕様）。"""
    try:
        body: dict[str, Any] = {
            "target_type": target_type,
            "target_id": target_id,
            "verdict": verdict,
            "checklist": checklist,
            "reason": reason,
        }
        if evidence_quotes is not None:
            body["evidence_quotes"] = evidence_quotes
        if pages_checked is not None:
            body["pages_checked"] = pages_checked
        if reject_category is not None:
            body["reject_category"] = reject_category
        if mode is not None:
            body["mode"] = mode
        return _json(_client().submit_review_ballot(body))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def execute_review_decision(target_type: str, target_id: int) -> str:
    """管理者 Agent（ランナーキーまたは管理画面実行）。集計条件を満たす対象の自動承認/却下を実行（ER・成分表・施設。単独席 B 時は tally 次第）。"""
    try:
        return _json(
            _client().execute_review_decision(
                target_type=target_type, target_id=target_id
            )
        )
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def get_review_ballot_status(
    target_type: str,
    target_id: int,
    mode: str = "live",
) -> str:
    """管理者 Agent。自分の票・pair_complete・state（awaiting/ready/executed/escalated）。他者の票は封印。"""
    try:
        return _json(
            _client().get_review_ballot_status(
                target_type=target_type, target_id=target_id, mode=mode
            )
        )
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def list_review_escalations(limit: int | None = None) -> str:
    """管理者 Agent。票割れ・滞留のエスカレーション一覧（ここでのみ他者票の理由が見える）。"""
    try:
        params = {"limit": limit} if limit is not None else {}
        return _json(_client().list_review_escalations(**params))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def get_reviewer_stats() -> str:
    """管理者 Agent。成績のサマリ（自動処理率・spot_check NG など）。"""
    try:
        return _json(_client().get_reviewer_stats())
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def record_owner_judgment(
    target_type: str,
    target_id: int,
    decision: Literal["approved", "rejected"],
) -> str:
    """管理者 Agent。段階1の答え合わせ用にオーナー判断を先に記録。"""
    try:
        return _json(
            _client().record_review_owner_judgment(
                target_type=target_type,
                target_id=target_id,
                decision=decision,
            )
        )
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def record_spot_check(
    decision_id: int,
    spot_check: Literal["ok", "ng"],
    note: str | None = None,
) -> str:
    """管理者 Agent。自動承認後の抜き取り ok/ng を確定記録へ。"""
    try:
        return _json(
            _client().record_review_spot_check(
                decision_id, spot_check=spot_check, note=note
            )
        )
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def list_agent_keys() -> str:
    """管理者 Agent。自分のキー一覧（平文は返さない）。assigned_role は reviews 設定と対応。"""
    try:
        return _json(_client().admin_list_agent_keys())
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def issue_agent_key(label: str, reviewer_role: str | None = None) -> str:
    """管理者 Agent。用途別キーを追加発行（平文は1回だけ）。reviewer_role は A/B/runner で役キーを設定に割当可。"""
    try:
        return _json(
            _client().admin_issue_agent_key(label=label, reviewer_role=reviewer_role)
        )
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def revoke_agent_key(key_id: int) -> str:
    """管理者 Agent。自分のキーを失効。"""
    try:
        return _json(_client().admin_revoke_agent_key(key_id))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def get_review_target(target_type: str, target_id: int) -> str:
    """管理者 Agent。ER・成分表・施設の判定用詳細。target_id は登録番号（ER #=edit_request、成分表 #=source、施設 #=facility）。edit_request は facility/source 特定＋提出キー（submitter_agent_*）。source は紐付け用のみ（ph・warnings・画像パスなし）＋登録キー（agent_registered_by_*）。"""
    try:
        return _json(_client().get_review_target(target_type, target_id))
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def patch_review_source_display_flags(
    source_id: int,
    source_link_hidden: bool | None = None,
    source_image_hidden: bool | None = None,
) -> str:
    """管理者 Agent（判定者）。Agent 登録源泉の source_link_hidden / source_image_hidden を直接更新（ER 不要）。応答に更新後の両フラグ。"""
    try:
        return _json(
            _client().patch_review_source_display_flags(
                source_id,
                source_link_hidden=source_link_hidden,
                source_image_hidden=source_image_hidden,
            )
        )
    except AgentApiError as e:
        return _json({"error": str(e)})


@mcp.tool()
def list_my_registrations(limit: int | None = None) -> str:
    """Agent キー本人の施設・成分表登録の pending/approved/rejected（却下理由含む）。
    register 応答不明・タイムアウト時は client_request_id 再送の前にここで登録有無を確認する。"""
    try:
        params = {"limit": limit} if limit is not None else {}
        return _json(_client().list_my_registrations(**params))
    except AgentApiError as e:
        return _json({"error": str(e)})


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
