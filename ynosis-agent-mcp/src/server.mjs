#!/usr/bin/env node
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";
import {
  AgentApiClient,
  AgentApiError,
  FACILITY_TAG_OPTIONS,
  prepareParsedForSave,
} from "./client.mjs";
import { rowToFacilityPayload } from "./csv_import.mjs";
import {
  PLACE_RESOLVE_LLM_HINT,
  buildPlaceQuery,
  fetchPlaceCandidatesAddressFirst,
  googleMapsApiKeyConfigured,
  isGoogleMapsKeyMissingError,
  placeKeyMissingResponse,
  resolvePlaceCandidates,
} from "./places.mjs";
import { prepareRegisterPayloadFromAnalyze } from "./analyze_register.mjs";
import { buildRegistrationWarnings, mergeAgentRegistrationWarnings } from "./registration_warnings.mjs";
import { processQueue } from "./certification_batch.mjs";
import { fetchHitouMembers, HITOU_LIST_URL } from "./hitou_members.mjs";
import { FACILITY_CERTIFICATION_OPTIONS } from "./certifications.mjs";
import { searchFacilitiesToolDescription } from "./search_facilities_tool.mjs";
import { registerAdminAgentTools } from "./admin_agent_tools.mjs";
import { AGENT_REGISTRATION_GUIDE_TEXT, SPRING_QUALITY_VOCABULARY_TEXT } from "./mcp_resources.mjs";

function client() {
  return new AgentApiClient();
}

function dump(data) {
  return JSON.stringify(data, null, 2);
}

function errText(e) {
  return dump({ error: e instanceof Error ? e.message : String(e) });
}

function textResult(text) {
  return { content: [{ type: "text", text }] };
}

const server = new McpServer({
  name: "ynosis-agent",
  version: "0.3.15",
  instructions:
    "Ynosis（温泉データベース）への施設・成分表登録・検索用ツール。" +
    "新規施設登録前: find_existing_facility で重複確認 → 既存なら update_facility、" +
    "新規のみ 公式等で住所調査 → （任意）resolve_place_candidates（要 GOOGLE_MAPS_API_KEY）→ キーなしは address/google_maps_url で register_facility 可。" +
    "検索は search_facilities / get_facility / find_existing_facility。" +
    "施設登録は register_facilities_batch または register_facility。" +
    "成分表一括は CLI register-batch 推奨（3件ごと60秒休憩）。MCP は1件ずつ。" +
    "成分表は analyze_source_image（本番二段 OCR・Web upload 同等）→ prepare_register_payload_from_analyze → register_source。" +
    "新規源泉は image_path 必須。ツール呼び出し間隔20秒以上。" +
    "並列禁止。本番512MBのため4件以上を休憩なしで連打しない。" +
    "YNOSIS_AGENT_API_KEY 必須。GOOGLE_MAPS_API_KEY は resolve_place_candidates 用（任意・register はキーなし可）。" +
    "CLI は PyPI ynosis-agent 0.2.6+。CSV 一括は CLI / MCP。" +
    "管理者運用: admin_* ツール（管理者 yna_ キーのみ）。" +
    "登録手順: リソース ynosis://agent/registration-guide。泉質語彙: ynosis://agent/spring-quality-vocabulary。",
});

registerAdminAgentTools(server, client);

server.resource(
  "agent-registration-guide",
  "ynosis://agent/registration-guide",
  { mimeType: "text/markdown", description: "施設・成分表の Agent 登録手順（要点）" },
  async () => ({
    contents: [{ uri: "ynosis://agent/registration-guide", mimeType: "text/markdown", text: AGENT_REGISTRATION_GUIDE_TEXT }],
  })
);

server.resource(
  "spring-quality-vocabulary",
  "ynosis://agent/spring-quality-vocabulary",
  { mimeType: "text/markdown", description: "泉質語彙・検索正規化のメモ（社内パスなし）" },
  async () => ({
    contents: [
      {
        uri: "ynosis://agent/spring-quality-vocabulary",
        mimeType: "text/markdown",
        text: SPRING_QUALITY_VOCABULARY_TEXT,
      },
    ],
  })
);

const dict = z.record(z.any());

server.tool(
  "resolve_place_candidates",
  "Google Places で座標候補を返す。要 GOOGLE_MAPS_API_KEY（yna_ とは別）。未設定時はキーなし登録の代替手順を返す。",
  {
    query: z.string().optional(),
    name: z.string().optional(),
    prefecture: z.string().optional(),
    address: z.string().optional(),
    onsen_name: z.string().optional(),
    max_results: z.number().optional(),
  },
  async ({ query, name, prefecture, address, onsen_name, max_results }) => {
    if (!googleMapsApiKeyConfigured()) {
      return textResult(dump(placeKeyMissingResponse()));
    }
    try {
      const q = query?.trim();
      const limit = max_results ?? 5;
      if (q) {
        const candidates = await resolvePlaceCandidates(q, { maxResults: limit });
        return textResult(dump({ query: q, candidates, llm_hint: PLACE_RESOLVE_LLM_HINT }));
      }
      const addr = address?.trim();
      const regName = name?.trim();
      const pref = prefecture?.trim();
      if (addr && regName) {
        return textResult(
          dump(await fetchPlaceCandidatesAddressFirst(regName, pref, addr, { maxResults: limit }))
        );
      }
      const built = buildPlaceQuery({ name: regName, prefecture: pref, address: addr, onsen_name });
      const candidates = await resolvePlaceCandidates(built, { maxResults: limit });
      let hint = PLACE_RESOLVE_LLM_HINT;
      if (!addr) {
        hint += " 住所未知: 公式等で調べてから address を渡すこと（name+県だけの一括検索は不可）。";
      }
      return textResult(dump({ query: built, candidates, llm_hint: hint }));
    } catch (e) {
      if (isGoogleMapsKeyMissingError(e)) {
        return textResult(dump(placeKeyMissingResponse()));
      }
      return textResult(errText(e));
    }
  }
);

server.tool(
  "prepare_facility_for_register",
  "register 前にタグ整理・座標候補付与。place は LLM が resolve_place_candidates から選んだ1件。",
  { facility: dict, place: dict.optional() },
  async ({ facility, place }) => {
    try {
      return textResult(dump(await client().prepareFacilityPayload(facility, { place })));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "withdraw_facility",
  "未承認 Agent 新規施設を取り下げ（削除）。重複誤登録の整理用。",
  { facility_id: z.number() },
  async ({ facility_id }) => {
    try {
      return textResult(dump(await client().withdrawFacility(facility_id)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "withdraw_source",
  "未承認 Agent 新規源泉を取り下げ（削除）。空欄誤登録の整理用。",
  { source_id: z.number() },
  async ({ source_id }) => {
    try {
      return textResult(dump(await client().withdrawSource(source_id)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "withdraw_edit_request",
  "未確定の Agent 編集依頼を提出者が取り下げる（出し直し用）。",
  { edit_request_id: z.number() },
  async ({ edit_request_id }) => {
    try {
      return textResult(dump(await client().withdrawEditRequest(edit_request_id)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "request_facility_deletion",
  "施設の削除依頼（管理者承認後に削除）。source_link 必須。",
  {
    facility_id: z.number(),
    reason: z.string(),
    source_link: z.string(),
  },
  async ({ facility_id, reason, source_link }) => {
    try {
      return textResult(
        dump(await client().requestFacilityDeletion(facility_id, { reason, sourceLink: source_link }))
      );
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "request_source_deletion",
  "源泉の削除依頼（管理者承認後に削除）。source_link 必須。",
  {
    source_id: z.number(),
    reason: z.string(),
    source_link: z.string(),
  },
  async ({ source_id, reason, source_link }) => {
    try {
      return textResult(
        dump(await client().requestSourceDeletion(source_id, { reason, sourceLink: source_link }))
      );
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "remediate_duplicate_facility",
  "正規施設へ編集依頼（備考に重複整理メモ）→ 誤登録を withdraw。",
  {
    duplicate_id: z.number(),
    canonical_id: z.number().optional(),
    dry_run: z.boolean().optional(),
  },
  async ({ duplicate_id, canonical_id, dry_run }) => {
    try {
      return textResult(
        dump(
          await client().remediateDuplicateFacility(duplicate_id, {
            canonicalId: canonical_id ?? null,
            dryRun: dry_run ?? false,
          })
        )
      );
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "find_existing_facility",
  "登録前に既存施設を照合（未承認含む）。ヒット時は update_facility、無ければ新規 register_facility。facility.has_facility_photo が代表写真の有無。",
  {
    name: z.string(),
    prefecture: z.string().optional(),
    lat: z.number().optional(),
    lng: z.number().optional(),
    search_limit: z.number().optional(),
  },
  async ({ name, prefecture, lat, lng, search_limit }) => {
    try {
      const result = await client().findExistingFacility(name, prefecture, {
        lat,
        lng,
        searchLimit: search_limit ?? 30,
      });
      if (!result) {
        return textResult(
          dump({
            match: null,
            hint: "既存施設なし。resolve_place_candidates の後 register_facility。",
          })
        );
      }
      return textResult(dump({ match: result }));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "register_facility",
  "施設を1件登録する（FacilityCreate 形式）。dry_run でサーバー側検査（必須・重複・タグ）。新規前に find_existing_facility → prepare_facility_for_register 推奨。",
  { facility: dict, dry_run: z.boolean().optional() },
  async ({ facility, dry_run }) => {
    try {
      if (dry_run) {
        return textResult(dump(await client().registerFacility(facility, { dryRun: true })));
      }
      return textResult(dump(await client().registerFacility(facility)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "find_existing_facility_candidates",
  "重複候補をスコア順に複数返す（find_existing_facility の上位 N 件版）。",
  {
    name: z.string(),
    prefecture: z.string().optional(),
    max_candidates: z.number().optional(),
    search_limit: z.number().optional(),
  },
  async ({ name, prefecture, max_candidates, search_limit }) => {
    try {
      const candidates = await client().findExistingFacilityCandidates(name, prefecture ?? null, {
        maxCandidates: max_candidates ?? 10,
        searchLimit: search_limit ?? 30,
      });
      return textResult(dump({ candidates }));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "get_facilities_search_options",
  "施設検索の has_analysis / status / sort / limit 上限と tags AND 条件の説明。",
  {},
  async () => {
    try {
      return textResult(dump(await client().getFacilitiesSearchMeta()));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "list_my_edit_requests",
  "自分の編集依頼と承認状況。省略時 fields=compact（軽量）。",
  {
    status: z.enum(["pending", "approved", "rejected", "resolved"]).optional(),
    limit: z.number().optional(),
    offset: z.number().optional(),
    fields: z.string().optional(),
  },
  async ({ status: statusFilter, limit, offset, fields }) => {
    try {
      const params = {};
      if (statusFilter) params.status = statusFilter;
      if (limit != null) params.limit = limit;
      if (offset != null) params.offset = offset;
      if (fields) params.fields = fields;
      return textResult(dump(await client().listMyEditRequests(params)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "get_my_edit_request",
  "自分が提出した編集依頼の詳細（proposed_changes・base_snapshot）。",
  { edit_request_id: z.number() },
  async ({ edit_request_id }) => {
    try {
      return textResult(dump(await client().getMyEditRequest(edit_request_id)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "link_source_to_facility",
  "既存成分表を施設に紐付ける（複製しない・冪等）。client_request_id で再送時は初回と同じ応答。",
  {
    facility_id: z.number(),
    source_id: z.number(),
    client_request_id: z.string().max(128).optional(),
  },
  async ({ facility_id, source_id, client_request_id }) => {
    try {
      return textResult(
        dump(
          await client().linkSourceToFacility(facility_id, source_id, {
            client_request_id,
          })
        )
      );
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "get_facility_work_queue",
  "一次情報不足の未承認 Agent 施設キュー（住所・座標優先。営業時間は対象外）。",
  { limit: z.number().optional() },
  async ({ limit }) => {
    try {
      return textResult(dump(await client().getFacilityWorkQueue({ limit: limit ?? 50 })));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "search_facilities",
  searchFacilitiesToolDescription(),
  {
    q: z.string().optional(),
    prefecture: z.string().optional(),
    area: z.string().optional(),
    onsen_name: z.string().optional(),
    spring_type: z.string().optional(),
    tags: z.string().optional(),
    tags_match: z.enum(["all", "any"]).optional(),
    certifications: z.string().optional(),
    certifications_match: z.enum(["all", "any"]).optional(),
    has_analysis: z.string().optional(),
    status: z.string().optional(),
    origin_prefecture: z.string().optional(),
    origin_lat: z.number().optional(),
    origin_lng: z.number().optional(),
    max_distance_km: z.number().optional(),
    max_travel_hours: z.number().optional(),
    limit: z.number().optional(),
    skip: z.number().optional(),
    sort: z.string().optional(),
    sort_dir: z.enum(["asc", "desc"]).optional(),
    fields: z.string().optional(),
    result: z.enum(["items", "count", "aggregate"]).optional(),
    aggregate_by: z.enum(["prefecture", "missing"]).optional(),
    missing: z.string().optional(),
    missing_match: z.enum(["all", "any"]).optional(),
  },
  async (args) => {
    try {
      return textResult(
        dump(
          await client().searchFacilities({
            q: args.q,
            prefecture: args.prefecture,
            area: args.area,
            onsen_name: args.onsen_name,
            spring_type: args.spring_type,
            tags: args.tags,
            tags_match: args.tags_match,
            certifications: args.certifications,
            certifications_match: args.certifications_match,
            has_analysis: args.has_analysis,
            status: args.status,
            origin_prefecture: args.origin_prefecture,
            origin_lat: args.origin_lat,
            origin_lng: args.origin_lng,
            max_distance_km: args.max_distance_km,
            max_travel_hours: args.max_travel_hours,
            limit: args.limit ?? 20,
            skip: args.skip ?? 0,
            sort: args.sort ?? "default",
            sort_dir: args.sort_dir ?? "asc",
            fields: args.fields,
            result: args.result,
            aggregate_by: args.aggregate_by,
            missing: args.missing,
            missing_match: args.missing_match,
          })
        )
      );
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool("get_facility", "施設詳細を取得する（未承認可）。has_facility_photo が代表写真の有無。", { facility_id: z.number() }, async ({ facility_id }) => {
  try {
    return textResult(dump(await client().getFacility(facility_id)));
  } catch (e) {
    return textResult(errText(e));
  }
});

server.tool(
  "register_facilities_batch",
  "施設を一括登録する（JSON 配列。CSV ファイルは ynosis-agent CLI）。",
  {
    facilities: z.array(dict).optional(),
    continue_on_error: z.boolean().optional(),
    dry_run: z.boolean().optional(),
  },
  async ({ facilities, continue_on_error, dry_run }) => {
    try {
      if (!facilities?.length) {
        return textResult(dump({ error: "facilities 配列を指定してください。CSV は ynosis-agent CLI を使ってください" }));
      }
      if (dry_run) {
        return textResult(dump({ dry_run: true, count: facilities.length, facilities }));
      }
      return textResult(
        dump(await client().registerFacilitiesBatch(facilities, { continueOnError: continue_on_error ?? true }))
      );
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "update_facility",
  "既存施設を部分更新する（Agent キー時は編集依頼）。updates に source_link（根拠 URL・http/https）必須。",
  { facility_id: z.number(), updates: dict },
  async ({ facility_id, updates }) => {
    try {
      return textResult(dump(await client().updateFacility(facility_id, updates)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "update_source",
  "既存源泉を部分更新する（Agent キー時は編集依頼。マスタは即時変更しない）。source_link は変更するときだけ updates に含める。total_mg_excludes_gas は bool 可。現値と同じ項目だけのときは edit_request_id は返らない。",
  { source_id: z.number(), updates: dict },
  async ({ source_id, updates }) => {
    try {
      return textResult(dump(await client().updateSource(source_id, updates)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "register_source",
  "成分表付きで施設・源泉を登録する。一般キーは新規源泉に image_path 必須。管理者キーは画像省略可。payload.client_request_id で冪等再送可。応答不明時は list_my_registrations で確認。source_link（参照サイト）は任意。source_link_hidden / source_image_hidden で公開抑制（非公式出所は true 推奨）。parsed.total_mg_excludes_gas で溶存物質総量がガス成分を除いた値であることを明示可。differing_parsed_keys 等は registration_warnings にマージする。3件以上は60秒休憩。HEICは事前JPEG化推奨。",
  {
    payload: dict,
    image_path: z.string().optional(),
    differing_parsed_keys: z.array(z.string()).optional(),
    source_name_diff: z.boolean().optional(),
    spring_location_diff: z.boolean().optional(),
    custom: z.array(z.string()).optional(),
    ocr_route: z.enum(["vision", "azure_di", "hybrid"]).optional(),
    source_link: z.string().optional(),
    source_link_hidden: z.boolean().optional(),
    source_image_hidden: z.boolean().optional(),
  },
  async ({
    payload,
    image_path,
    differing_parsed_keys,
    source_name_diff,
    spring_location_diff,
    custom,
    ocr_route,
    source_link,
    source_link_hidden,
    source_image_hidden,
  }) => {
    const body = mergeAgentRegistrationWarnings(payload, {
      differing_parsed_keys,
      source_name_diff,
      spring_location_diff,
      custom,
      ocr_route,
    });
    if (source_link && !body.source_link) body.source_link = source_link;
    if (source_link_hidden !== undefined) body.source_link_hidden = source_link_hidden;
    if (source_image_hidden !== undefined) body.source_image_hidden = source_image_hidden;
    try {
      return textResult(dump(await client().registerSource(body, image_path)));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "create_audit_collection_from_file",
  "CSV/TSV から Ynosis 照合用のデータ確認コレクション（kind=audit）を作成する。",
  { name: z.string(), file_path: z.string() },
  async ({ name, file_path }) => {
    try {
      return textResult(dump(await client().createAuditCollection(name, file_path)));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "list_save_collections",
  "Agent キー所有者の保存コレクション一覧を返す。",
  {},
  async () => {
    try {
      return textResult(dump(await client().listSaveCollections()));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "get_save_collection",
  "保存コレクション 1 件（items・unmatched_rows 含む）。",
  { collection_id: z.number().int().positive() },
  async ({ collection_id }) => {
    try {
      return textResult(dump(await client().getSaveCollection(collection_id)));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "delete_save_collection",
  "保存コレクションを削除。施設の「保存」は残りコレクション紐付けのみ解除。",
  { collection_id: z.number().int().positive() },
  async ({ collection_id }) => {
    try {
      return textResult(dump(await client().deleteSaveCollection(collection_id)));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "sync_collection_row_memos",
  "CSV/TSV の各行日付をコレクション内 save メモに追記（既存 save のみ）。",
  { collection_id: z.number().int().positive(), file_path: z.string() },
  async ({ collection_id, file_path }) => {
    try {
      return textResult(dump(await client().syncCollectionRowMemos(collection_id, file_path)));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "update_save_memo",
  "保存行のコレクション用メモを更新。空文字でクリア。",
  { facility_id: z.number().int().positive(), memo: z.string() },
  async ({ facility_id, memo }) => {
    try {
      return textResult(dump(await client().updateSaveMemo(facility_id, memo)));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "create_facility_article",
  "施設に Markdown 記事を投稿（ynosis 内リンクのみ）。",
  {
    facility_id: z.number().int().positive(),
    title: z.string().min(1).max(200),
    body: z.string().min(1),
  },
  async ({ facility_id, title, body }) => {
    try {
      return textResult(dump(await client().createFacilityArticle(facility_id, { title, body })));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "delete_facility_article",
  "施設ユーザー記事を削除（著者または admin Agent）。",
  {
    facility_id: z.number().int().positive(),
    article_id: z.number().int().positive(),
  },
  async ({ facility_id, article_id }) => {
    try {
      await client().deleteFacilityArticle(facility_id, article_id);
      return textResult(dump({ ok: true, facility_id, article_id }));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "link_facility_note",
  "草子 note_id を施設記事タブに紐付け（admin/editor Agent）。",
  {
    facility_id: z.number().int().positive(),
    note_id: z.string().min(1),
  },
  async ({ facility_id, note_id }) => {
    try {
      return textResult(dump(await client().linkFacilityNote(facility_id, note_id)));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "search_facility_notes_for_link",
  "施設への草子紐付け前にタイトル検索。",
  {
    facility_id: z.number().int().positive(),
    q: z.string().min(1),
  },
  async ({ facility_id, q }) => {
    try {
      return textResult(dump(await client().searchFacilityNoteLinks(facility_id, q)));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "register_visit",
  "既存施設に訪問（行った）記録を登録。visit_date は YYYY-MM-DD。",
  {
    facility_id: z.number().int().positive(),
    visit_date: z.string(),
    visit_count: z.number().int().min(1).optional(),
    rating: z.number().optional(),
    memo: z.string().optional(),
    memo_visibility: z.enum(["public", "private"]).optional(),
  },
  async ({ facility_id, visit_date, visit_count, rating, memo, memo_visibility }) => {
    try {
      const payload = {
        facility_id,
        visit_date,
        visit_count: visit_count ?? 1,
        memo_visibility: memo_visibility ?? "public",
      };
      if (rating != null) payload.rating = rating;
      if (memo != null) payload.memo = memo;
      return textResult(dump(await client().registerVisit(payload)));
    } catch (e) {
      return textResult(e instanceof AgentApiError ? dump({ error: String(e) }) : errText(e));
    }
  }
);

server.tool(
  "analyze_source_image",
  "成分表画像を Ynosis 二段 OCR で解析する（POST /api/agent/analyze・DB 未書込）。並列禁止。連続呼び出しは20秒以上空ける。一括は CLI register-batch 推奨。",
  { image_path: z.string() },
  async ({ image_path }) => {
    try {
      return textResult(dump(await client().analyzeImage(image_path)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "prepare_register_payload_from_analyze",
  "analyze_source_image の JSON から register_source 用 payload を組み立てる（二段 OCR 差分を registration_warnings に反映）。",
  {
    analyzed: dict,
    name: z.string(),
    prefecture: z.string(),
    facility_id: z.number().optional(),
    source_id: z.number().optional(),
    source_name: z.string().optional(),
    extra: dict.optional(),
  },
  async ({ analyzed, name, prefecture, facility_id, source_id, source_name, extra }) => {
    try {
      return textResult(
        dump(
          prepareRegisterPayloadFromAnalyze(analyzed, {
            name,
            prefecture,
            facility_id,
            source_id,
            source_name,
            extra,
          }),
        ),
      );
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "build_registration_warnings",
  "register 用 registration_warnings を組み立てる。手元 OCR でも differing_parsed_keys で低信頼項目を渡せる。",
  {
    parsed: dict,
    custom: z.array(z.string()).optional(),
    ocr_route: z.enum(["vision", "azure_di", "hybrid"]).optional(),
    differing_parsed_keys: z.array(z.string()).optional(),
    source_name_diff: z.boolean().optional(),
    spring_location_diff: z.boolean().optional(),
  },
  async ({ parsed, custom, ocr_route, differing_parsed_keys, source_name_diff, spring_location_diff }) => {
    try {
      return textResult(
        dump(
          buildRegistrationWarnings(parsed, {
            custom,
            ocr_route,
            differing_parsed_keys,
            source_name_diff,
            spring_location_diff,
          }),
        ),
      );
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "prepare_parsed",
  "register_source 用に dissolved_material を mg 換算する。total_mg_excludes_gas はそのまま残す。",
  { parsed: dict },
  async ({ parsed }) => {
  try {
    return textResult(dump(prepareParsedForSave(parsed)));
  } catch (e) {
    return textResult(errText(e));
  }
});

server.tool("find_similar_sources", "登録前に成分が近い既存源泉を検索する。", { source: dict }, async ({ source }) => {
  try {
    return textResult(dump(await client().findSimilarSources(source)));
  } catch (e) {
    return textResult(errText(e));
  }
});

server.tool(
  "get_tag_options",
  "登録可能な施設タグ一覧を返す（search_facilities の tags に使う）。",
  {},
  async () => textResult(dump({ tags: FACILITY_TAG_OPTIONS }))
);

server.tool(
  "get_certification_options",
  "登録・検索可能な認定・選定一覧を返す（search_facilities の certifications に使う）。",
  {},
  async () => textResult(dump({ certifications: FACILITY_CERTIFICATION_OPTIONS }))
);

server.tool(
  "preview_csv_row",
  "調査 CSV の1行を FacilityCreate にマッピングした結果をプレビューする。",
  { row: z.record(z.string()) },
  async ({ row }) => {
    try {
      return textResult(dump(rowToFacilityPayload(row)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "upload_facility_photo",
  "施設の代表写真をアップロードする。画面と同じく編集者以上の Agent キーが必要。",
  { facility_id: z.number(), image_path: z.string() },
  async ({ facility_id, image_path }) => {
    try {
      return textResult(dump(await client().uploadFacilityPhoto(facility_id, image_path)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "upload_source_image",
  "成分表の証憑画像をアップロードする。",
  { source_id: z.number(), image_path: z.string() },
  async ({ source_id, image_path }) => {
    try {
      return textResult(dump(await client().uploadSourceImage(source_id, image_path)));
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "fetch_hitou_members",
  "日本秘湯を守る会の会員宿一覧を公式サイトから取得する（登録キュー作成用）。",
  {},
  async () => {
    try {
      const members = await fetchHitouMembers();
      return textResult(
        dump({
          count: members.length,
          source_url: HITOU_LIST_URL,
          members,
        })
      );
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

server.tool(
  "process_facility_registration_queue",
  "施設キュー（JSON 配列）を重複確認→登録/編集依頼。20秒間隔。scan_only / dry_run 可。編集依頼・サーバー dedup 時は source_link 必須。",
  {
    members: z.array(dict),
    certification: z.string(),
    source_link: z.string(),
    certification_url: z.string().optional(),
    scan_only: z.boolean().optional(),
    dry_run: z.boolean().optional(),
    interval_seconds: z.number().optional(),
    offset: z.number().optional(),
    limit: z.number().optional(),
  },
  async ({
    members,
    certification,
    source_link,
    certification_url,
    scan_only,
    dry_run,
    interval_seconds,
    offset,
    limit,
  }) => {
    try {
      return textResult(
        dump(
          await processQueue(client(), members, {
            certification,
            sourceLink: source_link,
            certificationUrl: certification_url,
            scanOnly: scan_only ?? false,
            dryRun: dry_run ?? false,
            intervalSec: interval_seconds ?? 20,
            offset: offset ?? 0,
            limit: limit ?? null,
          })
        )
      );
    } catch (e) {
      return textResult(errText(e));
    }
  }
);

const transport = new StdioServerTransport();
await server.connect(transport);
