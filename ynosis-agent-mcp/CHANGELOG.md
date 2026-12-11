# Changelog

## 0.3.16 — 2026-12-08

- MCP: `link_source_to_facility`, `get_my_edit_request`。`source_name` on prepare。`update_source` の source_link 省略可。register 冪等 `client_request_id`
- PyPI `ynosis-agent@0.3.16` とパリティ

## 0.3.15 — 2026-12-05

- MCP `withdraw_edit_request`（未確定 Agent 編集依頼の取り下げ）
- 管理者 MCP: `patch_review_source_display_flags`
- PyPI `ynosis-agent@0.3.15` とパリティ（0.3.14 公開ビルドに無かった Python MCP ツールを含む）

## 0.3.14 — 2026-12-03

- MCP `register_source` に `source_link_hidden` / `source_image_hidden` 引数追加（公開抑制フラグ。非公式出所は true 推奨）
- PyPI `ynosis-agent@0.3.14` とパリティ（Python MCP の `register_source` にも同引数）

## 0.3.13 — 2026-12-03

- 版数同期（Python MCP に reviews / agent-keys / `list_my_registrations` ツール追加）

## 0.3.12 — 2026-12-02

- reviews MCP 拡充（keys / ballot_status / escalations / spot_check / my-registrations 等）
- PyPI `ynosis-agent@0.3.12` とパリティ

## 0.3.11 — 2026-12-02

- 管理者向け MCP: `list_review_queue` / `submit_review_ballot` / `execute_review_decision`（申請承認アンサンブル）
- PyPI `ynosis-agent@0.3.11` とパリティ

## 0.3.9 — 2026-11-25

- MCP `update_source`（源泉の編集依頼。`updates.source_link` 必須）
- PyPI `ynosis-agent@0.3.9` とパリティ（0.3.7–0.3.8 の `register_source` の `source_link` を含む）

## 0.3.6 — 2026-11-22

- `upload_facility_photo` — 施設代表写真。編集者以上の Agent キー（画面と同じ権限）
- PyPI `ynosis-agent@0.3.6` とパリティ

## 0.3.5 — 2026-11-21

- 施設の代表写真の有無 `has_facility_photo` を `get_facility` / `search_facilities` / `find_existing_facility` の説明に追加
- PyPI `ynosis-agent@0.3.5` とパリティ

## 0.3.4 — 2026-11-06

- PyPI `ynosis-agent@0.3.4` と MCP パリティ（`admin_analytics_report` 説明・リソース本文・facility_insights → report マッピング）
- `admin_analytics_report` + `GET /api/agent/admin/analytics/report`（sections 指定）
- `admin_analytics_facility_insights` は非推奨ラッパ

## 0.3.2 — 2026-11-06

- （内容は 0.3.4 に統合。未公開 tarball の版数整理）

## 0.3.1 — 2026-11-06

- `admin_analytics_facility_insights`（施設 PV・流入元 + 検索語）
- `admin_run_daily_aggregate` から `purge_raw_logs` 削除（生ログ削除不可）
- `register_facility(dry_run)` サーバー検査連携

## 0.3.0 — 2026-11-05

- **破壊的**: `resolve_facility_search_query` / `get_agent_registration_guide` / `get_spring_quality_vocabulary_note` ツール削除
- MCP **リソース** `ynosis://agent/registration-guide` / `ynosis://agent/spring-quality-vocabulary`
- `register_facility(dry_run)` — payload 確認のみ（誤 POST 防止。サーバー検査は API 側対応後）
- `list_my_edit_requests`: `limit` / `offset` / `fields` クエリ転送（API ページング対応後に有効）
- `search_facilities` 説明に組み合わせ例・ローマ字 `q` 注記

## 0.2.9 — 2026-11-05

- 依存: `npm audit fix` + **`zod@^4.6.7`**（`npm audit` **0 vulnerabilities**）
- `@modelcontextprotocol/sdk` ^1.32.2（lock 更新）

## 0.2.8 — 2026-11-05

- `search_facilities`: `fields` / `result` / `aggregate_by` / `missing` / `missing_match`（公開一覧 API と同契約）
- `search_facilities` / `find_existing_facility`: count・aggregate レスポンス正規化（`search_facilities_response.mjs`）
- Agent API 経路の `find_similar_sources`、HTTP エラー整形（`http_errors.mjs`）
- MCP ツール: `search-meta` / `work-queue` / `resolve_facility_search_query` 等（Python MCP とパリティ）
- `register_facility` の `dry_run`、拡張 `search_facilities` zod パラメータ

## 0.2.7 — 2026-11-05

- **管理者運用** `admin_*` ツール（管理者 `yna_` キーのみ。一般キーは API 403）
- 保存コレクション・訪問登録・施設記事 / 草子紐付け・データ確認コレクション系ツール
- `register_visit` / `create_facility_article` / `link_facility_note` 等（Python MCP とパリティ）
- `server.mjs` の McpServer `version` を package.json と一致

## 0.2.6 — 2026-10-xx

- 施設記事タブ・名湯検索連携向け Agent ツール追加（本番 API 依存）

## 0.2.5 — 2026-10-xx

- 保存コレクション一覧・メモ同期・`list_save_collections` 等

## 0.2.4 — 2026-10-03

- MCP 成分表: 二段 OCR（`analyze_source_image`）+ `prepare_register_payload_from_analyze` のみ
- 削除: `get_parse_prompt`, `parse_transcript`, `ocr_source_image`, `assess_transcript`, `merge_hybrid_transcript`（CLI 向けは PyPI `ynosis-agent` に残す）

## 0.2.3 — 2026-09-17

- multipart upload を `File`（`node:buffer`）に修正（analyze/register の HTTP 400 対策）
- parse/register/analyze 間 **20 秒**ペーシング（本番 512MB 対策）
- JPEG upload 時 `X-Ynosis-Image-Prepared: 1`（サーバー再リサイズ省略）
- Python `ynosis-agent` 0.2.6 と MCP パリティ

## 0.2.2 — 2026-09-17

- `request_facility_deletion` / `request_source_deletion`（施設・源泉の削除依頼。`source_link` 必須）
- Python `ynosis-agent` 0.2.5 と MCP パリティ維持

## 0.2.1 — 2026-09-10

- **`remediate_duplicate_facility`**: 正規施設を `get_facility` で再取得してからマージ（認定追記の取りこぼし防止）
- Python `ynosis-agent` 0.2.4 と MCP パリティ維持

## 0.2.0 — 2026-09-10

- `find_existing_facility` / `prepare_facility_for_register` / `resolve_place_candidates`
- `withdraw_facility` / `remediate_duplicate_facility`
- `facility_match.mjs`（kuroshiro ローマ字化）

## 0.1.x

- 初回 npm 公開
