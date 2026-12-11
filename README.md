# ynosis-agent（公開パッケージ）

Ynosis Agent API 用クライアント。組織 **[ynosis-lab](https://github.com/ynosis-lab)** で管理する正本リポジトリです。

| ディレクトリ | 配布 |
|---|---|
| [ynosis-agent/](ynosis-agent/) | PyPI `ynosis-agent` |
| [ynosis-agent-mcp/](ynosis-agent-mcp/) | npm `ynosis-agent-mcp` |

本体アプリ（Ynosis）は別リポジトリ（非公開モノレポ）です。パッケージの編集・公開はこのリポジトリで行います。

## 開発

```bash
# Python
cd ynosis-agent && python -m build

# Node MCP
cd ynosis-agent-mcp && npm install && npm test
```

環境変数: `YNOSIS_AGENT_API_KEY` / `AGENT_API_KEY`、任意で `GOOGLE_MAPS_API_KEY`。

## LobeHub

ルートの `lhm.plugin.json` は草稿。`lhm plugin init` 後に突き合わせて更新する。