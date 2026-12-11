# Changelog

## 0.3.16 — 2026-12-08

- MCP: `link_source_to_facility`, `get_my_edit_request`。`prepare_register_payload_from_analyze` に `source_name`。`update_source` は source_link 省略可（変更時のみ必須）。register の `client_request_id` 冪等
- analyze 返却: pH 試験室/現地フィールド、ラドン `unknown` / `radon_unit_printed`
- npm `ynosis-agent-mcp@0.3.16` とパリティ

## 0.3.15 — 2026-12-05

- MCP `withdraw_edit_request`（`POST /api/agent/edit-requests/{id}/withdraw`）。PyPI 0.3.14 には未同梱だった分を反映
- 管理者 MCP: `patch_review_source_display_flags`（源泉リンク・証憑の公開抑制）
- `get_review_target` の提出者・登録キー表示フィールドに対応したクライアント
- npm `ynosis-agent-mcp@0.3.15` とパリティ

## 0.3.14 — 2026-12-03

- MCP `register_source` に `source_link_hidden` / `source_image_hidden` 引数追加（公開抑制フラグ。非公式出所は true 推奨）
- npm `ynosis-agent-mcp@0.3.14` とパリティ

## 0.3.13 — 2026-12-03

- Python MCP: Node と同一の reviews / agent-keys / `list_my_registrations` ツールを追加

## 0.3.12 — 2026-12-02

- 申請承認ギャップ対応: admin keys、reviews クライアント一式、my-registrations

## 0.3.11 — 2026-12-02

- 管理者 Agent: 申請承認アンサンブル API（`list_review_queue` / `submit_review_ballot` / `execute_review_decision` ほか `/api/agent/admin/reviews/*`）

## 0.3.10 — 2026-11-25

- `prepare_parsed_for_save` が `parsed.total_mg_excludes_gas` を保持（登録時のガス成分除く溶存物質フラグ）
- MCP: `register_source` / `prepare_parsed` / `update_source` の説明を更新
- npm `ynosis-agent-mcp@0.3.10` とパリティ

## 0.3.9 — 2026-11-25

- MCP `update_source`（`PUT /api/sources/{id}`。Agent キーは編集依頼。`updates.source_link` 必須）
- npm `ynosis-agent-mcp@0.3.9` とパリティ

## 0.3.8 — 2026-11-22

- `register_source` に `source_link`（参照サイト）。管理者の Agent キーだけ源泉に保存し、そのときは画像なしでも登録できる

## 0.3.7 — 2026-11-22

- `register_source` と `build_registration_warnings` に低信頼項目（`differing_parsed_keys` / 源泉名 / 湧出地）を渡せる。承認画面の `registration_warnings` に保存される
- `prepare_register_payload_from_analyze` は二段 OCR の差分キーも同じ警告に入れる

## 0.3.6 — 2026-11-22

- `upload_facility_photo` — 施設代表写真。編集者以上の Agent キー（画面と同じ権限）
- npm `ynosis-agent-mcp@0.3.6` とパリティ

## 0.3.5 — 2026-11-21

- 施設の代表写真の有無 `has_facility_photo` を MCP の `get_facility` / `search_facilities` / `find_existing_facility` の説明に追加（`fields=compact` にも含まれる）
- npm `ynosis-agent-mcp@0.3.5` とパリティ

## 0.3.4 — 2026-11-06

- `admin_analytics_report` / `GET …/analytics/report`（sections）
- npm `ynosis-agent-mcp@0.3.4` とパリティ（MCP リソース本文・raw_logs 日付・facility_insights ラッパ）

## 0.3.3 — 2026-11-06

- 上記 npm 0.3.1 とパリティ（分析ツール・dry_run API・JST 日次集計）

## 0.3.2 — 2026-11-05

- MCP **破壊的**: NLQ / 登録ガイド / 泉質ノート **ツール削除** → リソース `ynosis://agent/*`（npm `ynosis-agent-mcp@0.3.0` とパリティ）
- `register_facility(dry_run)` payload 確認、`list_my_edit_requests` クエリ転送、`resolve_facility_search_query` 削除
- `search_facilities` ツール説明更新

## 0.3.1 — 2026-11-05

- `search_facilities`: `fields` / `result` / `aggregate_by` / `missing` / `missing_match`（公開一覧 API と同契約）
- レスポンス正規化（`search_facilities_response.py`）、Agent 経路の `find_similar_sources`
- MCP: `search-meta` / `work-queue` / `resolve_facility_search_query`、`register_facility(dry_run)` 等（npm `ynosis-agent-mcp@0.2.8` とパリティ）
- HTTP エラー整形（`http_errors.py`）

## 0.3.0 — 2026-11-05

- MCP / クライアント: **管理者運用** `admin_*` ツール（管理者 `yna_` のみ）
- 保存コレクション・訪問・施設記事 / 草子紐付け・データ確認コレクション系（npm `ynosis-agent-mcp@0.2.7` とパリティ）
- `__version__` を `pyproject.toml` と一致

## 0.2.7 — 2026-10-03

- MCP: 成分表登録を二段 OCR（`analyze_source_image`）+ `prepare_register_payload_from_analyze` に統一。手元 Vision / ハイブリッド MCP ツールを削除
- `analyze_register`: Web 一括登録と同じ `dual_route_*` を registration_warnings に反映
- CLI `register-from-image` は上記 helper 経由

## 0.2.6 — 2026-09-17

- **本番 512MB 対策**: upload 前のクライアント JPEG 正規化（`image_prep`。`pip install 'ynosis-agent[images]'`）
- **ペーシング**: register/analyze/parse 間 **20 秒**既定（`throttle.py`）
- **CLI**: `register-from-transcript` / `register-batch`（3 件ごと 60 秒休憩）
- `register-from-image` に `--min-interval-seconds`（既定 20）
- upload 時 `X-Ynosis-Image-Prepared: 1`（サーバー再リサイズ省略）

## 0.2.5 — 2026-09-17

- MCP: `request_facility_deletion` / `request_source_deletion`（施設・源泉の削除依頼。`source_link` 必須）
- HTTP クライアント: 上記 API ラッパ

## 0.2.4 — 2026-09-10

- **Agent 既存ヒット**: サーバー側で認定・タグ・備考を追記提案（payload 丸ごと置換にしない）。本番 API デプロイ後に有効
- **`remediate_duplicate_facility`**: 正規施設を詳細取得してからマージ。差分なし時は warning を返す
- MCP: `withdraw_facility` / `remediate_duplicate_facility`（0.2.3 から継続）

## 0.2.3 — 2026-09-10

- `find_existing_facility` / `facility_match`（表記ゆれ・括弧読み除去）
- `prepare_facility_for_register` / `resolve_place_candidates`
- `merge_facility_updates`（認定・タグ追記）

## 0.2.0 — 2026-09-09

- Node MCP パリティ向け HTTP クライアント拡張

## 0.1.x

- 初回 PyPI 公開（CLI / MCP / parse-prompt）
