/** MCP リソース本文（登録手順・泉質語彙）。社内 spec パスは載せない。 */

export const AGENT_REGISTRATION_GUIDE_TEXT = `# Ynosis Agent 登録手順（要点）

1. **重複確認**: \`find_existing_facility\` / \`find_existing_facility_candidates\`（未承認含む）
2. **新規施設**: 公式等で住所調査 → \`resolve_place_candidates\` → \`prepare_facility_for_register\` → \`register_facility\`（\`dry_run=true\` でサーバー検査）
3. **成分表**: \`analyze_source_image\` → \`prepare_register_payload_from_analyze\` → \`register_source\`（新規源泉は画像必須・20秒間隔）
4. **タグ・認定**: \`get_tag_options\` / \`get_certification_options\` のみ使用（推測タグ禁止）
5. **本番負荷**: register/analyze は 20 秒間隔・3 件ごと 60 秒休憩

詳細: 湯めぐり草子 usage-037 / docs/agent/getting-started.md
`;

export const SPRING_QUALITY_VOCABULARY_TEXT = `# 泉質語彙（検索・登録向けメモ）

- **表示**は \`sources.spring_type\`（成分表）・参考 \`spring_sources.spring_quality\`・掲示 \`facilities.onsen_type\` をそれぞれ保持（混同しない）
- **検索** \`spring_type=\` は ILIKE + コード内エイリアス（例: 炭酸 ↔ 二酸化炭素系）で OR
- **NLQ / 自由入力の分解**は MCP ツールではなく、エージェントが \`search_facilities\` の \`q\` / \`prefecture\` / \`spring_type\` 等を組み立てる
- 将来: マスタ \`spring_type_lexicon\` で語彙を共有する方針（提案段階）
`;
