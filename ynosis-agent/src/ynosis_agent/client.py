"""Ynosis エージェント API の HTTP クライアント（スクリプト・MCP 共通）。

サーバーは薄い `/api/agent/*` のみ。一括はクライアントループ、更新・画像・similar は通常 API。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx

from ynosis_agent.http_errors import format_http_error_detail
from ynosis_agent.image_prep import cleanup_temp_image, prepare_source_image_for_upload
from ynosis_agent.search_facilities_response import parse_agent_search_facilities_response
from ynosis_agent.tags import FACILITY_TAG_OPTIONS

DEFAULT_TIMEOUT = 120.0
DEFAULT_AGENT_API_BASE = "https://ynosis.jp"


def _image_content_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".png":
        return "image/png"
    if suffix in (".webp", ".bmp", ".tif", ".tiff"):
        return f"image/{suffix.lstrip('.')}"
    if suffix in (".heic", ".heif"):
        return "image/heic"
    if suffix == ".pdf":
        return "application/pdf"
    return "image/jpeg"


def resolve_agent_api_key(explicit: str | None = None) -> str:
    """AGENT_API_KEY / YNOSIS_AGENT_API_KEY（yna_ または運営キー）。"""
    if explicit:
        return explicit
    return (
        os.environ.get("AGENT_API_KEY")
        or os.environ.get("YNOSIS_AGENT_API_KEY")
        or ""
    )


def resolve_agent_api_base(explicit: str | None = None) -> str:
    """AGENT_API_BASE / YNOSIS_AGENT_API_BASE。未設定時は本番。"""
    if explicit:
        return explicit.rstrip("/")
    return (
        os.environ.get("AGENT_API_BASE")
        or os.environ.get("YNOSIS_AGENT_API_BASE")
        or os.environ.get("API_BASE")
        or DEFAULT_AGENT_API_BASE
    ).rstrip("/")


class AgentApiError(Exception):
    """エージェント API の HTTP エラー。"""

    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"HTTP {status_code}: {detail}")


class AgentApiClient:
    """`X-API-Key` 認証で Agent / 通常 API を呼ぶ。"""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT,
    ):
        self.base_url = resolve_agent_api_base(base_url)
        self.api_key = resolve_agent_api_key(api_key)
        self.timeout = timeout

    def _require_key(self) -> None:
        if not self.api_key:
            raise ValueError(
                "API キーが未設定です。"
                "AGENT_API_KEY または YNOSIS_AGENT_API_KEY に yna_…（または運営キー）を設定してください"
            )

    def _headers(self, *, json_body: bool = True) -> dict[str, str]:
        self._require_key()
        headers = {"X-API-Key": self.api_key}
        if json_body:
            headers["Content-Type"] = "application/json"
        return headers

    def _httpx(self, timeout: float | None = None) -> httpx.Client:
        return httpx.Client(timeout=timeout or self.timeout, follow_redirects=True)

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict | list | None = None,
        files: dict | None = None,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response:
        url = f"{self.base_url}{path}"
        headers = self._headers(json_body=json is not None and files is None)
        with self._httpx() as client:
            res = client.request(
                method,
                url,
                headers=headers,
                json=json,
                files=files,
                params=params,
            )
        if res.is_error:
            detail = res.text
            try:
                body = res.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = format_http_error_detail(body["detail"])
            except Exception:
                pass
            raise AgentApiError(res.status_code, detail)
        return res

    def register_facility(self, payload: dict[str, Any], *, dry_run: bool = False) -> dict[str, Any]:
        params = {"dry_run": "true"} if dry_run else None
        res = self._request("POST", "/api/agent/facilities", json=payload, params=params)
        if dry_run:
            return res.json()
        return {"status_code": res.status_code, "facility": res.json()}

    def search_facilities(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """施設検索。

        戻り値: `result`（items|count|aggregate）, `items`（items 時のみ list）,
        `total_count`, `data`（count/aggregate 時の JSON 本体）。
        """
        url = f"{self.base_url}/api/agent/facilities/search"
        headers = self._headers(json_body=False)
        clean = {
            k: v
            for k, v in (params or {}).items()
            if v is not None and v != ""
        }
        result_param = clean.get("result")
        with self._httpx() as client:
            res = client.get(url, headers=headers, params=clean)
        if res.is_error:
            detail = res.text
            try:
                body = res.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = format_http_error_detail(body["detail"])
            except Exception:
                pass
            raise AgentApiError(res.status_code, detail)
        return parse_agent_search_facilities_response(
            res.json(),
            res.headers.get("X-Total-Count"),
            result_param=str(result_param) if result_param is not None else None,
        )

    def get_facilities_search_meta(self) -> dict[str, Any]:
        res = self._request("GET", "/api/agent/facilities/search-meta")
        return res.json()

    def get_facility(self, facility_id: int) -> dict[str, Any]:
        res = self._request("GET", f"/api/agent/facilities/{facility_id}")
        return res.json()

    def withdraw_facility(self, facility_id: int) -> dict[str, Any]:
        """未承認 Agent 新規施設を取り下げ（削除）。"""
        res = self._request("POST", f"/api/agent/facilities/{facility_id}/withdraw")
        return res.json()

    def withdraw_source(self, source_id: int) -> dict[str, Any]:
        """未承認 Agent 新規源泉を取り下げ（削除）。"""
        res = self._request("POST", f"/api/agent/sources/{source_id}/withdraw")
        return res.json()

    def withdraw_edit_request(self, edit_request_id: int) -> dict[str, Any]:
        """未確定の Agent 編集依頼を提出者が取り下げる。"""
        res = self._request(
            "POST", f"/api/agent/edit-requests/{edit_request_id}/withdraw"
        )
        return res.json()

    def request_facility_deletion(
        self,
        facility_id: int,
        *,
        reason: str,
        source_link: str,
    ) -> dict[str, Any]:
        """施設の削除依頼（管理者承認後に削除）。source_link 必須。"""
        res = self._request(
            "POST",
            f"/api/agent/facilities/{facility_id}/deletion-requests",
            json={"reason": reason, "source_link": source_link},
        )
        return res.json()

    def request_source_deletion(
        self,
        source_id: int,
        *,
        reason: str,
        source_link: str,
    ) -> dict[str, Any]:
        """源泉の削除依頼（管理者承認後に削除）。source_link 必須。"""
        res = self._request(
            "POST",
            f"/api/agent/sources/{source_id}/deletion-requests",
            json={"reason": reason, "source_link": source_link},
        )
        return res.json()

    def remediate_duplicate_facility(
        self,
        duplicate_id: int,
        *,
        canonical_id: int | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """正規施設へ編集依頼 + 誤登録 withdraw。"""
        from ynosis_agent.facility_remediate import remediate_duplicate_facility

        return remediate_duplicate_facility(
            self, duplicate_id, canonical_id=canonical_id, dry_run=dry_run
        )

    def prepare_facility_payload(
        self,
        payload: dict[str, Any],
        *,
        place: dict[str, Any] | None = None,
        max_results: int = 5,
    ) -> tuple[dict[str, Any], str, Any]:
        """register 前にタグ整理・座標候補付与（docs/agent/facility-registration.md）。"""
        from ynosis_agent.facility_prepare import filter_valid_tags, resolve_place_for_payload

        prepared = dict(payload)
        if "tags" in prepared:
            prepared["tags"] = filter_valid_tags(prepared.get("tags"))
        return resolve_place_for_payload(prepared, place=place, max_results=max_results)

    def find_existing_facility(
        self,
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
        """登録前に Agent 検索で既存施設を照合（docs/spec/logic/dedup.md と同一類似度）。"""
        from ynosis_agent.facility_match import find_existing_facility

        return find_existing_facility(
            self,
            name,
            prefecture,
            compare_names=compare_names,
            queries=queries,
            lat=lat,
            lng=lng,
            search_limit=search_limit,
            expected_areas=expected_areas,
        )

    def register_facilities_batch(
        self,
        facilities: list[dict[str, Any]],
        *,
        continue_on_error: bool = True,
    ) -> dict[str, Any]:
        """サーバー batch は持たず、クライアント側で 1 件ずつ登録する。"""
        results: list[dict[str, Any]] = []
        created = updated = failed = 0
        for i, payload in enumerate(facilities):
            try:
                one = self.register_facility(payload)
                status_code = int(one["status_code"])
                facility = one["facility"]
                if status_code == 201:
                    created += 1
                    action = "created"
                else:
                    updated += 1
                    action = "updated"
                results.append(
                    {
                        "index": i,
                        "ok": True,
                        "action": action,
                        "status_code": status_code,
                        "facility_id": facility.get("id"),
                        "name": facility.get("name"),
                    }
                )
            except AgentApiError as e:
                failed += 1
                results.append(
                    {
                        "index": i,
                        "ok": False,
                        "error": e.detail,
                        "status_code": e.status_code,
                        "name": payload.get("name"),
                    }
                )
                if not continue_on_error:
                    break
        return {
            "created": created,
            "updated": updated,
            "failed": failed,
            "results": results,
        }

    def update_facility(self, facility_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        res = self._request("PUT", f"/api/facilities/{facility_id}", json=payload)
        return res.json()

    def update_source(self, source_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        """源泉の部分更新。Agent キーでは編集依頼（差分が無ければ edit_request_id は無い）。"""
        res = self._request("PUT", f"/api/sources/{source_id}", json=payload)
        return res.json()

    def register_source(
        self,
        payload: dict[str, Any],
        image_path: str | Path | None = None,
    ) -> dict[str, Any]:
        """成分表を登録する。新規源泉は image_path 必須（サーバーが圧縮保存）。"""
        if image_path is None:
            res = self._request("POST", "/api/agent/register", json=payload)
            return res.json()
        upload_path, is_temp = prepare_source_image_for_upload(Path(image_path))
        try:
            timeout = max(self.timeout, 180.0)
            url = f"{self.base_url}/api/agent/register"
            headers = {
                "X-API-Key": self.api_key,
                "X-Ynosis-Image-Prepared": "1",
            }
            self._require_key()
            with upload_path.open("rb") as f:
                with self._httpx(timeout) as client:
                    res = client.post(
                        url,
                        headers=headers,
                        data={"payload": json.dumps(payload, ensure_ascii=False)},
                        files={
                            "file": (
                                upload_path.name,
                                f,
                                _image_content_type(upload_path),
                            )
                        },
                    )
            if res.is_error:
                detail = res.text
                try:
                    body = res.json()
                    if isinstance(body, dict) and "detail" in body:
                        detail = format_http_error_detail(body["detail"])
                except Exception:
                    pass
                raise AgentApiError(res.status_code, detail)
            return res.json()
        finally:
            if is_temp:
                cleanup_temp_image(upload_path)

    def create_audit_collection(self, name: str, file_path: str | Path) -> dict[str, Any]:
        """CSV/TSV からデータ確認コレクション（POST /api/agent/audit-collections）。"""
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"ファイルが見つかりません: {path}")
        url = f"{self.base_url}/api/agent/audit-collections"
        self._require_key()
        with path.open("rb") as f:
            with self._httpx(self.timeout) as client:
                res = client.post(
                    url,
                    headers={"X-API-Key": self.api_key},
                    data={"name": name},
                    files={"file": (path.name, f, "text/csv")},
                )
        if res.is_error:
            detail = res.text
            try:
                body = res.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = format_http_error_detail(body["detail"])
            except Exception:
                pass
            raise AgentApiError(res.status_code, detail)
        return res.json()

    def list_save_collections(self) -> list[dict[str, Any]]:
        """キー所有者の保存コレクション一覧（GET /api/agent/save-collections）。"""
        url = f"{self.base_url}/api/agent/save-collections"
        self._require_key()
        with self._httpx(self.timeout) as client:
            res = client.get(url, headers={"X-API-Key": self.api_key})
        if res.is_error:
            detail = res.text
            try:
                body = res.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = format_http_error_detail(body["detail"])
            except Exception:
                pass
            raise AgentApiError(res.status_code, detail)
        data = res.json()
        return data if isinstance(data, list) else []

    def get_save_collection(self, collection_id: int) -> dict[str, Any]:
        """保存コレクション 1 件（items 含む）。"""
        url = f"{self.base_url}/api/agent/save-collections/{collection_id}"
        self._require_key()
        with self._httpx(self.timeout) as client:
            res = client.get(url, headers={"X-API-Key": self.api_key})
        if res.is_error:
            detail = res.text
            try:
                body = res.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = format_http_error_detail(body["detail"])
            except Exception:
                pass
            raise AgentApiError(res.status_code, detail)
        return res.json()

    def delete_save_collection(self, collection_id: int) -> dict[str, Any]:
        """保存コレクションを削除（保存行は残る）。"""
        url = f"{self.base_url}/api/agent/save-collections/{collection_id}"
        self._require_key()
        with self._httpx(self.timeout) as client:
            res = client.delete(url, headers={"X-API-Key": self.api_key})
        if res.is_error:
            detail = res.text
            try:
                body = res.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = format_http_error_detail(body["detail"])
            except Exception:
                pass
            raise AgentApiError(res.status_code, detail)
        return res.json()

    def sync_collection_row_memos(self, collection_id: int, file_path: str | Path) -> dict[str, Any]:
        """CSV/TSV 行の日付をコレクション内 save メモに追記（POST .../sync-row-memos）。"""
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"ファイルが見つかりません: {path}")
        url = f"{self.base_url}/api/agent/save-collections/{collection_id}/sync-row-memos"
        self._require_key()
        with path.open("rb") as f:
            with self._httpx(self.timeout) as client:
                res = client.post(
                    url,
                    headers={"X-API-Key": self.api_key},
                    files={"file": (path.name, f, "text/csv")},
                )
        if res.is_error:
            detail = res.text
            try:
                body = res.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = format_http_error_detail(body["detail"])
            except Exception:
                pass
            raise AgentApiError(res.status_code, detail)
        return res.json()

    def update_save_memo(self, facility_id: int, memo: str | None) -> dict[str, Any]:
        """保存行のコレクション用メモを更新（PATCH /api/agent/facilities/{id}/save-memo）。"""
        url = f"{self.base_url}/api/agent/facilities/{facility_id}/save-memo"
        self._require_key()
        with self._httpx(self.timeout) as client:
            res = client.patch(
                url,
                headers={"X-API-Key": self.api_key, "Content-Type": "application/json"},
                json={"memo": memo},
            )
        if res.is_error:
            detail = res.text
            try:
                body = res.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = format_http_error_detail(body["detail"])
            except Exception:
                pass
            raise AgentApiError(res.status_code, detail)
        return res.json()

    def list_facility_articles(self, facility_id: int) -> dict[str, Any]:
        """施設記事一覧（GET /api/agent/facilities/{id}/articles）。"""
        res = self._request("GET", f"/api/agent/facilities/{facility_id}/articles")
        return res.json()

    def create_facility_article(
        self, facility_id: int, *, title: str, body: str
    ) -> dict[str, Any]:
        """施設ユーザー記事（POST /api/agent/facilities/{id}/articles）。Markdown サニタイズはサーバー。"""
        res = self._request(
            "POST",
            f"/api/agent/facilities/{facility_id}/articles",
            json={"title": title, "body": body},
        )
        return res.json()

    def delete_facility_article(self, facility_id: int, article_id: int) -> None:
        """施設ユーザー記事を削除（DELETE /api/agent/facilities/{id}/articles/{article_id}）。著者または admin。"""
        self._request(
            "DELETE",
            f"/api/agent/facilities/{facility_id}/articles/{article_id}",
        )

    def search_facility_note_links(self, facility_id: int, q: str) -> dict[str, Any]:
        """草子タイトル検索（GET .../articles/note-search）。admin/editor の Agent 主体。"""
        url = f"{self.base_url}/api/agent/facilities/{facility_id}/articles/note-search"
        self._require_key()
        with self._httpx() as client:
            res = client.get(url, headers={"X-API-Key": self.api_key}, params={"q": q})
        if res.is_error:
            detail = res.text
            try:
                body = res.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = format_http_error_detail(body["detail"])
            except Exception:
                pass
            raise AgentApiError(res.status_code, detail)
        return res.json()

    def link_facility_note(self, facility_id: int, note_id: str) -> dict[str, Any]:
        """草子ノートを施設に紐付け（POST /api/agent/facilities/{id}/note-links）。"""
        res = self._request(
            "POST",
            f"/api/agent/facilities/{facility_id}/note-links",
            json={"note_id": note_id},
        )
        return res.json()

    def unlink_facility_note(self, facility_id: int, note_id: str) -> None:
        """草子紐付け解除（DELETE .../note-links/{note_id}）。"""
        self._request("DELETE", f"/api/agent/facilities/{facility_id}/note-links/{note_id}")

    def register_visit(self, payload: dict[str, Any]) -> dict[str, Any]:
        """既存施設への訪問記録（POST /api/agent/visits）。facility_id 必須。"""
        url = f"{self.base_url}/api/agent/visits"
        self._require_key()
        with self._httpx(self.timeout) as client:
            res = client.post(
                url,
                headers={"X-API-Key": self.api_key, "Content-Type": "application/json"},
                json=payload,
            )
        if res.is_error:
            detail = res.text
            try:
                body = res.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = format_http_error_detail(body["detail"])
            except Exception:
                pass
            raise AgentApiError(res.status_code, detail)
        return res.json()

    def analyze_image(self, image_path: str | Path) -> dict[str, Any]:
        """Ynosis 本番 OCR + LLM パース（`POST /api/agent/analyze`）。DB 未書込。"""
        upload_path, is_temp = prepare_source_image_for_upload(Path(image_path))
        try:
            content_type = _image_content_type(upload_path)
            timeout = max(self.timeout, 180.0)
            url = f"{self.base_url}/api/agent/analyze"
            headers = {
                "X-API-Key": self.api_key,
                "X-Ynosis-Image-Prepared": "1",
            }
            self._require_key()
            with upload_path.open("rb") as f:
                with self._httpx(timeout) as client:
                    res = client.post(
                        url,
                        headers=headers,
                        files={"file": (upload_path.name, f, content_type)},
                    )
            if res.is_error:
                detail = res.text
                try:
                    body = res.json()
                    if isinstance(body, dict) and "detail" in body:
                        detail = format_http_error_detail(body["detail"])
                except Exception:
                    pass
                raise AgentApiError(res.status_code, detail)
            return res.json()
        finally:
            if is_temp:
                cleanup_temp_image(upload_path)

    def ocr_image(self, image_path: str | Path) -> dict[str, Any]:
        """Azure Document Intelligence のみ（`POST /api/agent/ocr`）。LLM パースなし。"""
        upload_path, is_temp = prepare_source_image_for_upload(Path(image_path))
        try:
            content_type = _image_content_type(upload_path)
            timeout = max(self.timeout, 180.0)
            url = f"{self.base_url}/api/agent/ocr"
            headers = {
                "X-API-Key": self.api_key,
                "X-Ynosis-Image-Prepared": "1",
            }
            self._require_key()
            with upload_path.open("rb") as f:
                with self._httpx(timeout) as client:
                    res = client.post(
                        url,
                        headers=headers,
                        files={"file": (upload_path.name, f, content_type)},
                    )
            if res.is_error:
                detail = res.text
                try:
                    body = res.json()
                    if isinstance(body, dict) and "detail" in body:
                        detail = format_http_error_detail(body["detail"])
                except Exception:
                    pass
                raise AgentApiError(res.status_code, detail)
            return res.json()
        finally:
            if is_temp:
                cleanup_temp_image(upload_path)

    def get_parse_prompt(self, raw_text: str) -> dict[str, Any]:
        """本番抽出と同一の system / user（`POST /api/agent/parse-prompt`）。LLM は呼ばない。"""
        res = self._request(
            "POST",
            "/api/agent/parse-prompt",
            json={"raw_text": raw_text},
        )
        return res.json()

    def parse_transcript(
        self,
        raw_text: str,
        llm_json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """書き起こし全文を parsed にする（`POST /api/agent/parse`）。DI は使わない。"""
        body: dict[str, Any] = {"raw_text": raw_text}
        if llm_json is not None:
            body["llm_json"] = llm_json
        timeout = max(self.timeout, 180.0)
        url = f"{self.base_url}/api/agent/parse"
        headers = self._headers(json_body=True)
        with self._httpx(timeout) as client:
            res = client.post(url, headers=headers, json=body)
        if res.is_error:
            detail = res.text
            try:
                parsed_err = res.json()
                if isinstance(parsed_err, dict) and "detail" in parsed_err:
                    detail = str(parsed_err["detail"])
            except Exception:
                pass
            raise AgentApiError(res.status_code, detail)
        return res.json()

    def find_similar_sources(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        res = self._request("POST", "/api/agent/sources/similar", json=payload)
        return res.json()

    def get_tag_options(self) -> list[str]:
        return list(FACILITY_TAG_OPTIONS)

    def get_certification_options(self) -> list[str]:
        from ynosis_agent.certifications import FACILITY_CERTIFICATION_OPTIONS

        return list(FACILITY_CERTIFICATION_OPTIONS)

    def upload_facility_photo(self, facility_id: int, image_path: str | Path) -> dict[str, Any]:
        """代表写真。呼び出しユーザーが編集者以上のときだけサーバーが受け付ける。"""
        upload_path, is_temp = prepare_source_image_for_upload(Path(image_path))
        try:
            content_type = _image_content_type(upload_path)
            with upload_path.open("rb") as f:
                res = self._request(
                    "POST",
                    f"/api/agent/facilities/{facility_id}/uploaded-photo",
                    files={"file": (upload_path.name, f, content_type)},
                )
            return res.json()
        finally:
            if is_temp:
                cleanup_temp_image(upload_path)

    def upload_source_image(self, source_id: int, image_path: str | Path) -> dict[str, Any]:
        upload_path, is_temp = prepare_source_image_for_upload(Path(image_path))
        try:
            content_type = _image_content_type(upload_path)
            with upload_path.open("rb") as f:
                res = self._request(
                    "POST",
                    f"/api/sources/{source_id}/image",
                    files={"file": (upload_path.name, f, content_type)},
                )
            return res.json()
        finally:
            if is_temp:
                cleanup_temp_image(upload_path)

    # --- 管理者 Agent 運用 API（/api/agent/admin/*。キー所有者が is_admin 必須） ---

    def _admin_query_params(self, params: dict[str, Any] | None) -> dict[str, Any]:
        if not params:
            return {}
        out: dict[str, Any] = {}
        for key, value in params.items():
            if value is None:
                continue
            if isinstance(value, bool):
                out[key] = str(value).lower()
            else:
                out[key] = value
        return out

    def _admin_get(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        res = self._request("GET", f"/api/agent/admin{path}", params=self._admin_query_params(params))
        return res.json()

    def _admin_post(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        res = self._request("POST", f"/api/agent/admin{path}", params=self._admin_query_params(params))
        return res.json()

    def _admin_post_json(self, path: str, body: dict[str, Any]) -> Any:
        res = self._request("POST", f"/api/agent/admin{path}", json=body)
        return res.json()

    def _admin_patch_json(self, path: str, body: dict[str, Any]) -> Any:
        res = self._request("PATCH", f"/api/agent/admin{path}", json=body)
        return res.json()

    def _admin_delete(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        res = self._request(
            "DELETE", f"/api/agent/admin{path}", params=self._admin_query_params(params)
        )
        return res.json()

    def admin_analytics_summary(self, **params: Any) -> dict[str, Any]:
        return self._admin_get("/analytics/summary", params=params)

    def admin_analytics_raw_logs(self, **params: Any) -> dict[str, Any]:
        return self._admin_get("/analytics/raw-logs", params=params)

    def admin_run_daily_aggregate(self, **params: Any) -> dict[str, Any]:
        clean = {k: v for k, v in params.items() if k != "purge_raw_logs" and v is not None and v != ""}
        return self._admin_post("/analytics/run-daily-aggregate", params=clean)

    def admin_facility_ranking(self, **params: Any) -> list[dict[str, Any]]:
        return self._admin_get("/analytics/facility-ranking", params=params)

    def admin_search_ranking(self, **params: Any) -> list[dict[str, Any]]:
        return self._admin_get("/analytics/search-ranking", params=params)

    def admin_analytics_report(self, **params: Any) -> dict[str, Any]:
        clean = {k: v for k, v in params.items() if v is not None and v != ""}
        return self._admin_get("/analytics/report", params=clean)

    def admin_analytics_facility_insights(self, **params: Any) -> dict[str, Any]:
        """非推奨: sections=facility_ranking,search_terms の report。"""
        facility_limit = params.get("facility_limit", params.get("limit", 50))
        search_limit = params.get("search_limit", 30)
        return self.admin_analytics_report(
            date_from=params.get("date_from"),
            date_to=params.get("date_to"),
            include_admins=params.get("include_admins"),
            include_bots=params.get("include_bots"),
            sections="facility_ranking,search_terms",
            limit=max(int(facility_limit), int(search_limit)),
        )

    def admin_registration_stats(self, **params: Any) -> dict[str, Any]:
        return self._admin_get("/registration-stats", params=params)

    def admin_usage_monthly(self, **params: Any) -> dict[str, Any]:
        return self._admin_get("/usage/monthly", params=params)

    def admin_notes_sync(self) -> dict[str, Any]:
        return self._admin_post("/notes/sync")

    def admin_notes_embed(self) -> dict[str, Any]:
        return self._admin_post("/notes/embed")

    def admin_notes_reindex(self) -> dict[str, Any]:
        return self._admin_post("/notes/reindex")

    def admin_notes_list(self, **params: Any) -> list[dict[str, Any]]:
        return self._admin_get("/notes", params=params)

    def admin_source_statistics_rebuild(self) -> dict[str, Any]:
        return self._admin_post("/source-statistics/rebuild")

    def list_review_queue(self, **params: Any) -> dict[str, Any]:
        return self._admin_get("/reviews/queue", params=params)

    def get_review_target(self, target_type: str, target_id: int) -> dict[str, Any]:
        return self._admin_get(f"/reviews/targets/{target_type}/{target_id}")

    def patch_review_source_display_flags(
        self,
        source_id: int,
        *,
        source_link_hidden: bool | None = None,
        source_image_hidden: bool | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if source_link_hidden is not None:
            body["source_link_hidden"] = source_link_hidden
        if source_image_hidden is not None:
            body["source_image_hidden"] = source_image_hidden
        return self._admin_patch_json(
            f"/reviews/targets/source/{source_id}/display-flags", body
        )

    def submit_review_ballot(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._admin_post_json("/reviews/ballots", body)

    def withdraw_review_ballot(
        self, target_type: str, target_id: int, *, mode: str = "live"
    ) -> dict[str, Any]:
        return self._admin_delete(
            f"/reviews/ballots/{target_type}/{target_id}",
            params={"mode": mode},
        )

    def get_review_ballot_status(
        self, *, target_type: str, target_id: int, mode: str = "live"
    ) -> dict[str, Any]:
        return self._admin_get(
            "/reviews/ballots/status",
            params={"target_type": target_type, "target_id": target_id, "mode": mode},
        )

    def execute_review_decision(self, *, target_type: str, target_id: int) -> dict[str, Any]:
        return self._admin_post_json(
            "/reviews/execute", {"target_type": target_type, "target_id": target_id}
        )

    def list_review_escalations(self, **params: Any) -> dict[str, Any]:
        return self._admin_get("/reviews/escalations", params=params)

    def get_reviewer_stats(self) -> dict[str, Any]:
        return self._admin_get("/reviews/stats")

    def record_review_owner_judgment(
        self, *, target_type: str, target_id: int, decision: str
    ) -> dict[str, Any]:
        return self._admin_post_json(
            "/reviews/owner-judgments",
            {"target_type": target_type, "target_id": target_id, "decision": decision},
        )

    def record_review_spot_check(
        self, decision_id: int, *, spot_check: str, note: str | None = None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"spot_check": spot_check}
        if note:
            body["note"] = note
        return self._admin_post_json(f"/reviews/decisions/{decision_id}/spot-check", body)

    def get_review_config(self) -> dict[str, Any]:
        return self._admin_get("/reviews/config")

    def patch_review_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        return self._admin_patch_json("/reviews/config", patch)

    def admin_list_agent_keys(self) -> dict[str, Any]:
        return self._admin_get("/keys")

    def admin_issue_agent_key(
        self, *, label: str, reviewer_role: str | None = None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"label": label}
        if reviewer_role:
            body["reviewer_role"] = reviewer_role
        return self._admin_post_json("/keys", body)

    def admin_revoke_agent_key(self, key_id: int) -> dict[str, Any]:
        return self._admin_post(f"/keys/{key_id}/revoke")

    def list_my_registrations(self, **params: Any) -> dict[str, Any]:
        res = self._request("GET", "/api/agent/reviews/my-registrations", params=params)
        return res.json()

    def list_my_edit_requests(self, **params: Any) -> list[dict[str, Any]]:
        clean = {k: v for k, v in params.items() if v is not None and v != ""}
        res = self._request("GET", "/api/agent/edit-requests", params=clean)
        return res.json()

    def get_my_edit_request(self, edit_request_id: int) -> dict[str, Any]:
        res = self._request("GET", f"/api/agent/edit-requests/{edit_request_id}")
        return res.json()

    def link_source_to_facility(
        self,
        facility_id: int,
        source_id: int,
        *,
        client_request_id: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] | None = None
        if client_request_id:
            body = {"client_request_id": client_request_id}
        res = self._request(
            "POST",
            f"/api/agent/facilities/{facility_id}/sources/{source_id}/link",
            json=body,
        )
        return res.json()

    def get_facility_work_queue(self, **params: Any) -> list[dict[str, Any]]:
        clean = {k: v for k, v in params.items() if v is not None and v != ""}
        res = self._request("GET", "/api/agent/facilities/work-queue", params=clean)
        return res.json()
