import { z } from "zod";

function dump(data) {
  return JSON.stringify(data, null, 2);
}

function errText(e) {
  return JSON.stringify({ error: e instanceof Error ? e.message : String(e) }, null, 2);
}

function textResult(text) {
  return { content: [{ type: "text", text }] };
}

/**
 * @param {import("@modelcontextprotocol/sdk/server/mcp.js").McpServer} server
 * @param {() => import("./client.mjs").AgentApiClient} getClient
 */
export function registerAdminAgentTools(server, getClient) {
  server.tool(
    "admin_analytics_summary",
    "管理者 Agent のみ。アクセス分析 PV/UU 推移（/api/agent/admin/analytics/summary）。",
    {
      date_from: z.string().optional(),
      date_to: z.string().optional(),
      include_admins: z.boolean().optional(),
      include_bots: z.boolean().optional(),
    },
    async (params) => {
      try {
        return textResult(dump(await getClient().adminAnalyticsSummary(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "admin_analytics_raw_logs",
    "管理者 Agent のみ。event_log 一覧（PII マスク済み）。",
    {
      page: z.number().optional(),
      page_size: z.number().optional(),
      event_type: z.string().optional(),
      date_from: z.string().optional(),
      date_to: z.string().optional(),
    },
    async (params) => {
      try {
        return textResult(dump(await getClient().adminAnalyticsRawLogs(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "admin_analytics_report",
    "管理者 Agent のみ。期間（JST）のアクセス分析レポート。sections で totals/daily/facility_ranking/page_types/notes/referrer_domains/referrer_components/search_terms/search_zero_hits/location/search_prefecture/search_tags を選択（省略時は全件）。include_admins/include_bots でボット・管理者を含める。",
    {
      date_from: z.string().optional(),
      date_to: z.string().optional(),
      sections: z.string().optional().describe("カンマ区切りまたは all。省略時は全セクション"),
      limit: z.number().optional().describe("各ランキングの上限 1–200 既定 50"),
      include_admins: z.boolean().optional(),
      include_bots: z.boolean().optional(),
    },
    async (params) => {
      try {
        return textResult(dump(await getClient().adminAnalyticsReport(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "admin_analytics_facility_insights",
    "（非推奨）admin_analytics_report の sections=facility_ranking,search_terms 相当。",
    {
      date_from: z.string().optional(),
      date_to: z.string().optional(),
      facility_limit: z.number().optional(),
      search_limit: z.number().optional(),
      include_admins: z.boolean().optional(),
      include_bots: z.boolean().optional(),
    },
    async (params) => {
      try {
        return textResult(dump(await getClient().adminAnalyticsFacilityInsights(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "admin_run_daily_aggregate",
    "管理者 Agent のみ。1 日分のアクセス分析日次集計（JST 日付）。生ログは削除しない（スナップショットのみ更新）。",
    {
      date: z.string().optional().describe("JST YYYY-MM-DD。省略時は JST 前日"),
    },
    async ({ date }) => {
      try {
        const params = date ? { date } : {};
        return textResult(dump(await getClient().adminRunDailyAggregate(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "admin_registration_stats",
    "管理者 Agent のみ。施設・成分等の登録推移（JST）。",
    {
      date_from: z.string().optional(),
      date_to: z.string().optional(),
      omit_zero_days: z.boolean().optional().describe("true で新規 0 の日を points から省略"),
    },
    async (params) => {
      try {
        return textResult(dump(await getClient().adminRegistrationStats(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "admin_usage_monthly",
    "管理者 Agent のみ。LLM トークン利用（機能別）。",
    {
      year: z.number().optional(),
      month: z.number().optional(),
    },
    async (params) => {
      try {
        return textResult(dump(await getClient().adminUsageMonthly(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "admin_notes_sync",
    "管理者 Agent のみ。草子 Markdown を DB に同期（embedding なし）。",
    {},
    async () => {
      try {
        return textResult(dump(await getClient().adminNotesSync()));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "admin_notes_embed",
    "管理者 Agent のみ。未生成 note_chunks の embedding を実行（コストあり）。",
    {},
    async () => {
      try {
        return textResult(dump(await getClient().adminNotesEmbed()));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "admin_notes_list",
    "管理者 Agent のみ。取り込み済み草子一覧と閲覧統計。",
    { stats_days: z.number().optional(), limit: z.number().optional(), offset: z.number().optional(), min_view_count: z.number().optional() },
    async (params) => {
      try {
        return textResult(dump(await getClient().adminNotesList(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "admin_source_statistics_rebuild",
    "管理者 Agent のみ。源泉統計スナップショットを再集計（重い）。",
    {},
    async () => {
      try {
        return textResult(dump(await getClient().adminSourceStatisticsRebuild()));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "list_review_queue",
    "管理者 Agent（判定・ランナー用キー）。承認待ち ER・成分表・施設のキュー。skip でページ送り。",
    {
      target_type: z.enum(["edit_request", "source", "facility"]).optional(),
      limit: z.number().optional(),
      skip: z.number().optional(),
    },
    async (params) => {
      try {
        return textResult(dump(await getClient().listReviewQueue(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "withdraw_review_ballot",
    "管理者 Agent。自分の判定票を撤回する。修正したい場合は withdraw → submit_review_ballot の順。",
    {
      target_type: z.string(),
      target_id: z.number(),
      mode: z.enum(["shadow", "live"]).optional(),
    },
    async ({ target_type, target_id, mode }) => {
      try {
        return textResult(
          dump(await getClient().withdrawReviewBallot(target_type, target_id, { mode: mode ?? "live" }))
        );
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "submit_review_ballot",
    "管理者 Agent。判定票を1件提出（A/B キー。詳細は approval_ensemble 仕様）。",
    {
      target_type: z.string(),
      target_id: z.number(),
      verdict: z.enum(["approve", "reject", "hold"]),
      checklist: z.record(z.string()),
      evidence_quotes: z.array(z.record(z.string())).optional(),
      pages_checked: z.array(z.string()).optional(),
      reject_category: z.string().optional(),
      reason: z.string(),
      mode: z.enum(["shadow", "live"]).optional(),
    },
    async (body) => {
      try {
        return textResult(dump(await getClient().submitReviewBallot(body)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "execute_review_decision",
    "管理者 Agent（ランナーキーまたは管理画面実行）。集計条件を満たす対象の自動承認/却下を実行（ER・成分表・施設。単独席 B 時は tally 次第）。",
    { target_type: z.string(), target_id: z.number() },
    async ({ target_type, target_id }) => {
      try {
        return textResult(
          dump(await getClient().executeReviewDecision({ target_type, target_id }))
        );
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "get_review_ballot_status",
    "管理者 Agent。自分の票・pair_complete・state（awaiting/ready/executed/escalated）。他者の票は封印。",
    {
      target_type: z.string(),
      target_id: z.number(),
      mode: z.enum(["shadow", "live"]).optional(),
    },
    async (params) => {
      try {
        return textResult(dump(await getClient().getReviewBallotStatus(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "list_review_escalations",
    "管理者 Agent。票割れ・滞留のエスカレーション一覧（ここでのみ他者票の理由が見える）。",
    { limit: z.number().optional() },
    async (params) => {
      try {
        return textResult(dump(await getClient().listReviewEscalations(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "get_reviewer_stats",
    "管理者 Agent。成績のサマリ（自動処理率・spot_check NG など）。",
    {},
    async () => {
      try {
        return textResult(dump(await getClient().getReviewerStats()));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "record_owner_judgment",
    "管理者 Agent。段階1の答え合わせ用にオーナー判断を先に記録。",
    {
      target_type: z.string(),
      target_id: z.number(),
      decision: z.enum(["approved", "rejected"]),
    },
    async (body) => {
      try {
        return textResult(dump(await getClient().recordReviewOwnerJudgment(body)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "record_spot_check",
    "管理者 Agent。自動承認後の抜き取り ok/ng を確定記録へ。",
    {
      decision_id: z.number(),
      spot_check: z.enum(["ok", "ng"]),
      note: z.string().optional(),
    },
    async ({ decision_id, spot_check, note }) => {
      try {
        return textResult(
          dump(await getClient().recordReviewSpotCheck(decision_id, { spot_check, note }))
        );
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "list_agent_keys",
    "管理者 Agent。自分のキー一覧（平文は返さない）。assigned_role は reviews 設定と対応。",
    {},
    async () => {
      try {
        return textResult(dump(await getClient().adminListAgentKeys()));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "issue_agent_key",
    "管理者 Agent。用途別キーを追加発行（平文は1回だけ）。reviewer_role は A/B/runner で役キーを設定に割当可。",
    {
      label: z.string(),
      reviewer_role: z.enum(["A", "B", "runner"]).optional(),
    },
    async (body) => {
      try {
        return textResult(dump(await getClient().adminIssueAgentKey(body)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "revoke_agent_key",
    "管理者 Agent。自分のキーを失効。",
    { key_id: z.number() },
    async ({ key_id }) => {
      try {
        return textResult(dump(await getClient().adminRevokeAgentKey(key_id)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "get_review_target",
    "管理者 Agent。ER・成分表・施設の判定用詳細。target_id は登録番号（ER/成分表/施設の #id）。edit_request は facility/source 特定＋提出キー。source は紐付け用のみ（ph・warnings・画像パスなし）＋登録キー。",
    { target_type: z.enum(["edit_request", "source", "facility"]), target_id: z.number() },
    async ({ target_type, target_id }) => {
      try {
        return textResult(dump(await getClient().getReviewTarget(target_type, target_id)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "patch_review_source_display_flags",
    "管理者 Agent（判定者）。Agent 登録源泉の source_link_hidden / source_image_hidden を直接更新（ER 不要）。応答に更新後の両フラグ。",
    {
      source_id: z.number(),
      source_link_hidden: z.boolean().optional(),
      source_image_hidden: z.boolean().optional(),
    },
    async ({ source_id, source_link_hidden, source_image_hidden }) => {
      try {
        return textResult(
          dump(
            await getClient().patchReviewSourceDisplayFlags(source_id, {
              sourceLinkHidden: source_link_hidden,
              sourceImageHidden: source_image_hidden,
            })
          )
        );
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );

  server.tool(
    "list_my_registrations",
    "Agent キー本人の施設・成分表登録の pending/approved/rejected（却下理由含む）。",
    { limit: z.number().optional() },
    async (params) => {
      try {
        return textResult(dump(await getClient().listMyRegistrations(params)));
      } catch (e) {
        return textResult(errText(e));
      }
    }
  );
}
