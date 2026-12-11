# ynosis-agent-mcp

Ynosis Agent API 用の **MCP（stdio）**。Cursor など Node がある環境向け。

ソース clone は不要です。CLI は別パッケージ [ynosis-agent](https://pypi.org/project/ynosis-agent/)（PyPI）。

## 前提

- Node.js 18 以降（`npx` が付属）
- プロフィール（… → Agent API）で発行した `yna_…` キー

`uv` / `uvx` は不要です。

## Cursor（mcp.json）

```json
{
  "mcpServers": {
    "ynosis-agent": {
      "command": "npx",
      "args": ["-y", "ynosis-agent-mcp"],
      "env": {
        "YNOSIS_AGENT_API_KEY": "yna_REPLACE_ME",
        "YNOSIS_AGENT_API_BASE": "https://ynosis.jp"
      }
    }
  }
}
```

保存後 **Cursor を再起動**し、Customize → MCPs で有効か、チャットのツールに `search_facilities` が出るかを確認してください。`npx` が Cursor から見えないときは `command` を `which npx` の絶対パスにします。

接続先の既定は `https://ynosis.jp`（リダイレクトを追います）。

## 施設登録フロー（Python MCP と同一）

```
find_existing_facility → update_facility（既存・認定・タグ不足時も編集依頼）
                      → resolve_place_candidates → prepare_facility_for_register → register_facility（新規）
誤登録整理: remediate_duplicate_facility（正規へ依頼 + withdraw）
```

主要ツール: `find_existing_facility`, `prepare_facility_for_register`, `resolve_place_candidates`, `withdraw_facility`, `remediate_duplicate_facility`, `get_tag_options`

## 運営: npm 公開

リポジトリ内手順: [docs/agent/publishing.md](../../docs/agent/publishing.md#npmynosis-agent-mcp)

```bash
cd packages/ynosis-agent-mcp
npm install && npm test
npm publish --access public
```

公開前に Python パッケージ（`ynosis-agent`）との MCP パリティを確認: `.cursor/rules/ynosis-agent-mcp-parity.mdc`  
**PyPI は必須ではない**（npm だけ先に `0.2.9` を出す運用可）。Python MCP を使う人は `uvx` 経路は PyPI 版数に依存。

手順の詳細（利用者向け）: <https://ynosis.jp/notes/usage-037>
