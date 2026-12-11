import { File } from "node:buffer";

import { formatHttpErrorDetail } from "./http_errors.mjs";
import { parseAgentSearchFacilitiesResponse } from "./search_facilities_response.mjs";

const DEFAULT_BASE = "https://ynosis.jp";
const DEFAULT_REGISTER_MIN_INTERVAL_MS = 20_000;

function resolveKey() {
  return process.env.YNOSIS_AGENT_API_KEY || process.env.AGENT_API_KEY || "";
}

function resolveBase() {
  const raw =
    process.env.YNOSIS_AGENT_API_BASE ||
    process.env.AGENT_API_BASE ||
    process.env.API_BASE ||
    DEFAULT_BASE;
  return raw.replace(/\/$/, "");
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** @type {number | null} */
let lastRegisterRelatedAt = null;

export async function paceRegisterRelated(minIntervalMs = DEFAULT_REGISTER_MIN_INTERVAL_MS) {
  const now = Date.now();
  if (lastRegisterRelatedAt != null && minIntervalMs > 0) {
    const wait = minIntervalMs - (now - lastRegisterRelatedAt);
    if (wait > 0) await sleep(wait);
  }
  lastRegisterRelatedAt = Date.now();
}

function appendUploadFile(form, fieldName, buf, filename, contentType) {
  form.append(fieldName, new File([buf], filename, { type: contentType }));
}

function imageContentType(filePath) {
  const suffix = filePath.toLowerCase().split(".").pop();
  if (suffix === "png") return "image/png";
  if (["webp", "bmp", "tif", "tiff"].includes(suffix)) return `image/${suffix}`;
  if (suffix === "heic" || suffix === "heif") return "image/heic";
  if (suffix === "pdf") return "application/pdf";
  return "image/jpeg";
}

function preparedImageHeaders(filePath) {
  const suffix = filePath.toLowerCase().split(".").pop();
  if (suffix === "jpg" || suffix === "jpeg") {
    return { "X-Ynosis-Image-Prepared": "1" };
  }
  return {};
}

export class AgentApiError extends Error {
  constructor(statusCode, detail) {
    super(`HTTP ${statusCode}: ${detail}`);
    this.statusCode = statusCode;
    this.detail = detail;
  }
}

export class AgentApiClient {
  constructor({ baseUrl, apiKey, timeoutMs = 120_000 } = {}) {
    this.baseUrl = (baseUrl || resolveBase()).replace(/\/$/, "");
    this.apiKey = apiKey ?? resolveKey();
    this.timeoutMs = timeoutMs;
  }

  requireKey() {
    if (!this.apiKey) {
      throw new Error(
        "API キーが未設定です。YNOSIS_AGENT_API_KEY または AGENT_API_KEY に yna_… を設定してください"
      );
    }
  }

  headers(jsonBody = true) {
    this.requireKey();
    const headers = { "X-API-Key": this.apiKey };
    if (jsonBody) headers["Content-Type"] = "application/json";
    return headers;
  }

  async request(method, path, { json, form, extraHeaders, params } = {}) {
    let url = `${this.baseUrl}${path}`;
    if (params && Object.keys(params).length) {
      const qs = new URLSearchParams();
      for (const [k, v] of Object.entries(params)) {
        if (v === undefined || v === null) continue;
        qs.set(k, String(v));
      }
      const q = qs.toString();
      if (q) url += (url.includes("?") ? "&" : "?") + q;
    }
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), form ? Math.max(this.timeoutMs, 180_000) : this.timeoutMs);
    try {
      const formHeaders = { "X-API-Key": this.apiKey, ...(extraHeaders || {}) };
      const init = {
        method,
        headers: form ? formHeaders : this.headers(json != null),
        signal: ctrl.signal,
      };
      if (form) init.body = form;
      else if (json != null) init.body = JSON.stringify(json);
      const res = await fetch(url, init);
      const text = await res.text();
      if (!res.ok) {
        let detail = text;
        try {
          const body = JSON.parse(text);
          if (body && typeof body === "object" && "detail" in body) {
            detail = formatHttpErrorDetail(body.detail);
          }
        } catch {
          /* keep text */
        }
        throw new AgentApiError(res.status, detail);
      }
      if (!text) return { status: res.status, json: null, headers: res.headers };
      return { status: res.status, json: JSON.parse(text), headers: res.headers };
    } finally {
      clearTimeout(timer);
    }
  }

  async registerFacility(payload, options = {}) {
    if (options.dryRun) {
      const res = await this.request("POST", "/api/agent/facilities", {
        json: payload,
        params: { dry_run: "true" },
      });
      return res.json;
    }
    const res = await this.request("POST", "/api/agent/facilities", { json: payload });
    return { status_code: res.status, facility: res.json };
  }

  async searchFacilities(params = {}) {
    const clean = Object.fromEntries(
      Object.entries(params).filter(([, v]) => v != null && v !== "")
    );
    const qs = new URLSearchParams(clean).toString();
    const path = `/api/agent/facilities/search${qs ? `?${qs}` : ""}`;
    const res = await this.request("GET", path);
    return parseAgentSearchFacilitiesResponse(res.json, res.headers.get("X-Total-Count"), {
      resultParam: clean.result ?? null,
    });
  }

  async getFacility(facilityId) {
    const res = await this.request("GET", `/api/agent/facilities/${facilityId}`);
    return res.json;
  }

  async findExistingFacility(name, prefecture = null, options = {}) {
    const { findExistingFacility: findExisting } = await import("./facility_match.mjs");
    return findExisting(this, name, prefecture, options);
  }

  async findExistingFacilityCandidates(name, prefecture = null, options = {}) {
    const { findExistingFacilityCandidates: findCandidates } = await import("./facility_match.mjs");
    return findCandidates(this, name, prefecture, options);
  }

  async listMyEditRequests(params = {}) {
    const res = await this.request("GET", "/api/agent/edit-requests", { params });
    return res.json;
  }

  async getMyEditRequest(editRequestId) {
    const res = await this.request("GET", `/api/agent/edit-requests/${editRequestId}`);
    return res.json;
  }

  async linkSourceToFacility(facilityId, sourceId, { client_request_id: clientRequestId } = {}) {
    const body = clientRequestId ? { client_request_id: clientRequestId } : undefined;
    const res = await this.request(
      "POST",
      `/api/agent/facilities/${facilityId}/sources/${sourceId}/link`,
      body ? { json: body } : {},
    );
    return res.json;
  }

  async getFacilityWorkQueue(params = {}) {
    const res = await this.request("GET", "/api/agent/facilities/work-queue", { params });
    return res.json;
  }

  async withdrawFacility(facilityId) {
    const res = await this.request("POST", `/api/agent/facilities/${facilityId}/withdraw`);
    return res.json;
  }

  async withdrawSource(sourceId) {
    const res = await this.request("POST", `/api/agent/sources/${sourceId}/withdraw`);
    return res.json;
  }

  async withdrawEditRequest(editRequestId) {
    const res = await this.request(
      "POST",
      `/api/agent/edit-requests/${editRequestId}/withdraw`,
    );
    return res.json;
  }

  async requestFacilityDeletion(facilityId, { reason, sourceLink }) {
    const res = await this.request("POST", `/api/agent/facilities/${facilityId}/deletion-requests`, {
      json: { reason, source_link: sourceLink },
    });
    return res.json;
  }

  async requestSourceDeletion(sourceId, { reason, sourceLink }) {
    const res = await this.request("POST", `/api/agent/sources/${sourceId}/deletion-requests`, {
      json: { reason, source_link: sourceLink },
    });
    return res.json;
  }

  async remediateDuplicateFacility(duplicateId, { canonicalId = null, dryRun = false } = {}) {
    const { remediateDuplicateFacility: remediate } = await import("./facility_remediate.mjs");
    return remediate(this, duplicateId, { canonicalId, dryRun });
  }

  async prepareFacilityPayload(payload, { place = null, maxResults = 5 } = {}) {
    const { filterValidTags, resolvePlaceForPayload } = await import("./facility_prepare.mjs");
    const prepared = { ...payload };
    if (prepared.tags) prepared.tags = filterValidTags(prepared.tags);
    const { payload: out, status, detail } = await resolvePlaceForPayload(prepared, {
      place,
      maxResults,
    });
    return { payload: out, place_status: status, detail };
  }

  async registerFacilitiesBatch(facilities, { continueOnError = true } = {}) {
    const results = [];
    let created = 0;
    let updated = 0;
    let failed = 0;
    for (let i = 0; i < facilities.length; i += 1) {
      const payload = facilities[i];
      try {
        const one = await this.registerFacility(payload);
        const statusCode = Number(one.status_code);
        if (statusCode === 201) {
          created += 1;
        } else {
          updated += 1;
        }
        results.push({
          index: i,
          ok: true,
          action: statusCode === 201 ? "created" : "updated",
          status_code: statusCode,
          facility_id: one.facility?.id,
          name: one.facility?.name,
        });
      } catch (e) {
        failed += 1;
        results.push({
          index: i,
          ok: false,
          error: e instanceof AgentApiError ? e.detail : String(e),
          status_code: e instanceof AgentApiError ? e.statusCode : undefined,
          name: payload?.name,
        });
        if (!continueOnError) break;
      }
    }
    return { created, updated, failed, results };
  }

  async updateFacility(facilityId, payload) {
    const res = await this.request("PUT", `/api/facilities/${facilityId}`, { json: payload });
    return res.json;
  }

  async updateSource(sourceId, payload) {
    const res = await this.request("PUT", `/api/sources/${sourceId}`, { json: payload });
    return res.json;
  }

  async registerSource(payload, imagePath) {
    const { readFile } = await import("node:fs/promises");
    const { basename } = await import("node:path");
    if (!imagePath) {
      const res = await this.request("POST", "/api/agent/register", { json: payload });
      return res.json;
    }
    await paceRegisterRelated();
    const buf = await readFile(imagePath);
    const form = new FormData();
    form.append("payload", JSON.stringify(payload));
    const name = basename(imagePath);
    appendUploadFile(form, "file", buf, name, imageContentType(imagePath));
    const res = await this.request("POST", "/api/agent/register", {
      form,
      extraHeaders: preparedImageHeaders(imagePath),
    });
    return res.json;
  }

  async createAuditCollection(name, filePath) {
    const { readFile } = await import("node:fs/promises");
    const { basename } = await import("node:path");
    const buf = await readFile(filePath);
    const form = new FormData();
    form.append("name", name);
    appendUploadFile(form, "file", buf, basename(filePath), "text/csv");
    const res = await this.request("POST", "/api/agent/audit-collections", { form });
    return res.json;
  }

  async listSaveCollections() {
    const res = await this.request("GET", "/api/agent/save-collections");
    return res.json;
  }

  async getSaveCollection(collectionId) {
    const res = await this.request("GET", `/api/agent/save-collections/${collectionId}`);
    return res.json;
  }

  async deleteSaveCollection(collectionId) {
    const res = await this.request("DELETE", `/api/agent/save-collections/${collectionId}`);
    return res.json;
  }

  async syncCollectionRowMemos(collectionId, filePath) {
    const { readFile } = await import("node:fs/promises");
    const { basename } = await import("node:path");
    const buf = await readFile(filePath);
    const form = new FormData();
    form.append("file", new Blob([buf]), basename(filePath));
    const res = await this.request("POST", `/api/agent/save-collections/${collectionId}/sync-row-memos`, {
      form,
    });
    return res.json;
  }

  async updateSaveMemo(facilityId, memo) {
    const res = await this.request("PATCH", `/api/agent/facilities/${facilityId}/save-memo`, {
      json: { memo: memo?.trim() ? memo.trim() : null },
    });
    return res.json;
  }

  async registerVisit(payload) {
    const res = await this.request("POST", "/api/agent/visits", { json: payload });
    return res.json;
  }

  async listFacilityArticles(facilityId) {
    const res = await this.request("GET", `/api/agent/facilities/${facilityId}/articles`);
    return res.json;
  }

  async createFacilityArticle(facilityId, { title, body }) {
    const res = await this.request("POST", `/api/agent/facilities/${facilityId}/articles`, {
      json: { title, body },
    });
    return res.json;
  }

  async deleteFacilityArticle(facilityId, articleId) {
    await this.request(
      "DELETE",
      `/api/agent/facilities/${facilityId}/articles/${articleId}`
    );
  }

  async searchFacilityNoteLinks(facilityId, q) {
    const res = await this.request(
      "GET",
      `/api/agent/facilities/${facilityId}/articles/note-search?q=${encodeURIComponent(q)}`
    );
    return res.json;
  }

  async linkFacilityNote(facilityId, noteId) {
    const res = await this.request("POST", `/api/agent/facilities/${facilityId}/note-links`, {
      json: { note_id: noteId },
    });
    return res.json;
  }

  async unlinkFacilityNote(facilityId, noteId) {
    await this.request(
      "DELETE",
      `/api/agent/facilities/${facilityId}/note-links/${encodeURIComponent(noteId)}`
    );
  }

  async analyzeImage(imagePath) {
    const { readFile } = await import("node:fs/promises");
    const { basename } = await import("node:path");
    await paceRegisterRelated();
    const buf = await readFile(imagePath);
    const form = new FormData();
    const name = basename(imagePath);
    appendUploadFile(form, "file", buf, name, imageContentType(imagePath));
    const res = await this.request("POST", "/api/agent/analyze", {
      form,
      extraHeaders: preparedImageHeaders(imagePath),
    });
    return res.json;
  }

  async ocrImage(imagePath) {
    const { readFile } = await import("node:fs/promises");
    const { basename } = await import("node:path");
    await paceRegisterRelated();
    const buf = await readFile(imagePath);
    const form = new FormData();
    const name = basename(imagePath);
    appendUploadFile(form, "file", buf, name, imageContentType(imagePath));
    const res = await this.request("POST", "/api/agent/ocr", {
      form,
      extraHeaders: preparedImageHeaders(imagePath),
    });
    return res.json;
  }

  async getParsePrompt(rawText) {
    const res = await this.request("POST", "/api/agent/parse-prompt", { json: { raw_text: rawText } });
    return res.json;
  }

  async parseTranscript(rawText, llmJson) {
    await paceRegisterRelated();
    const body = { raw_text: rawText };
    if (llmJson != null) body.llm_json = llmJson;
    const res = await this.request("POST", "/api/agent/parse", { json: body });
    return res.json;
  }

  async findSimilarSources(payload) {
    const res = await this.request("POST", "/api/agent/sources/similar", { json: payload });
    return res.json;
  }

  async getFacilitiesSearchMeta() {
    const res = await this.request("GET", "/api/agent/facilities/search-meta");
    return res.json;
  }

  async uploadFacilityPhoto(facilityId, imagePath) {
    const { readFile } = await import("node:fs/promises");
    const { basename } = await import("node:path");
    const buf = await readFile(imagePath);
    const form = new FormData();
    const name = basename(imagePath);
    appendUploadFile(form, "file", buf, name, imageContentType(imagePath));
    const res = await this.request("POST", `/api/agent/facilities/${facilityId}/uploaded-photo`, {
      form,
    });
    return res.json;
  }

  async uploadSourceImage(sourceId, imagePath) {
    const { readFile } = await import("node:fs/promises");
    const { basename } = await import("node:path");
    await paceRegisterRelated();
    const buf = await readFile(imagePath);
    const form = new FormData();
    const name = basename(imagePath);
    appendUploadFile(form, "file", buf, name, imageContentType(imagePath));
    const res = await this.request("POST", `/api/sources/${sourceId}/image`, { form });
    return res.json;
  }

  /** 管理者 Agent 運用（キー所有者 is_admin 必須） */
  async adminGet(path, params = {}) {
    const res = await this.request("GET", `/api/agent/admin${path}`, { params });
    return res.json;
  }

  async adminPost(path, params = {}) {
    const res = await this.request("POST", `/api/agent/admin${path}`, { params });
    return res.json;
  }

  async adminPostJson(path, json) {
    const res = await this.request("POST", `/api/agent/admin${path}`, { json });
    return res.json;
  }

  async adminPatchJson(path, json) {
    const res = await this.request("PATCH", `/api/agent/admin${path}`, { json });
    return res.json;
  }

  async adminDelete(path, params = {}) {
    const res = await this.request("DELETE", `/api/agent/admin${path}`, { params });
    return res.json;
  }

  adminAnalyticsSummary(params = {}) {
    return this.adminGet("/analytics/summary", params);
  }

  adminAnalyticsRawLogs(params = {}) {
    return this.adminGet("/analytics/raw-logs", params);
  }

  adminRunDailyAggregate(params = {}) {
    const clean = { ...params };
    delete clean.purge_raw_logs;
    return this.adminPost("/analytics/run-daily-aggregate", clean);
  }

  adminFacilityRanking(params = {}) {
    return this.adminGet("/analytics/facility-ranking", params);
  }

  adminSearchRanking(params = {}) {
    return this.adminGet("/analytics/search-ranking", params);
  }

  adminAnalyticsReport(params = {}) {
    const clean = Object.fromEntries(
      Object.entries(params).filter(([, v]) => v != null && v !== "")
    );
    return this.adminGet("/analytics/report", clean);
  }

  /** @deprecated 互換。sections=facility_ranking,search_terms の report 相当 */
  async adminAnalyticsFacilityInsights(params = {}) {
    const facilityLimit = params.facility_limit ?? params.limit ?? 50;
    const searchLimit = params.search_limit ?? 30;
    return this.adminAnalyticsReport({
      date_from: params.date_from,
      date_to: params.date_to,
      include_admins: params.include_admins,
      include_bots: params.include_bots,
      sections: "facility_ranking,search_terms",
      limit: Math.max(facilityLimit, searchLimit),
    });
  }

  adminRegistrationStats(params = {}) {
    return this.adminGet("/registration-stats", params);
  }

  adminUsageMonthly(params = {}) {
    return this.adminGet("/usage/monthly", params);
  }

  adminNotesSync() {
    return this.adminPost("/notes/sync");
  }

  adminNotesEmbed() {
    return this.adminPost("/notes/embed");
  }

  adminNotesReindex() {
    return this.adminPost("/notes/reindex");
  }

  adminNotesList(params = {}) {
    return this.adminGet("/notes", params);
  }

  adminSourceStatisticsRebuild() {
    return this.adminPost("/source-statistics/rebuild");
  }

  listReviewQueue(params = {}) {
    return this.adminGet("/reviews/queue", params);
  }

  getReviewTarget(targetType, targetId) {
    return this.adminGet(`/reviews/targets/${targetType}/${targetId}`);
  }

  patchReviewSourceDisplayFlags(sourceId, { sourceLinkHidden, sourceImageHidden } = {}) {
    const json = {};
    if (sourceLinkHidden !== undefined) json.source_link_hidden = sourceLinkHidden;
    if (sourceImageHidden !== undefined) json.source_image_hidden = sourceImageHidden;
    return this.adminPatchJson(`/reviews/targets/source/${sourceId}/display-flags`, json);
  }

  submitReviewBallot(body) {
    return this.adminPostJson("/reviews/ballots", body);
  }

  withdrawReviewBallot(targetType, targetId, { mode = "live" } = {}) {
    return this.adminDelete(`/reviews/ballots/${targetType}/${targetId}`, { mode });
  }

  executeReviewDecision({ target_type, target_id }) {
    return this.adminPostJson("/reviews/execute", { target_type, target_id });
  }

  getReviewBallotStatus(params) {
    return this.adminGet("/reviews/ballots/status", params);
  }

  listReviewEscalations(params = {}) {
    return this.adminGet("/reviews/escalations", params);
  }

  getReviewerStats() {
    return this.adminGet("/reviews/stats");
  }

  recordReviewOwnerJudgment(body) {
    return this.adminPostJson("/reviews/owner-judgments", body);
  }

  recordReviewSpotCheck(decisionId, body) {
    return this.adminPostJson(`/reviews/decisions/${decisionId}/spot-check`, body);
  }

  getReviewConfig() {
    return this.adminGet("/reviews/config");
  }

  patchReviewConfig(patch) {
    return this.adminPatchJson("/reviews/config", patch);
  }

  adminListAgentKeys() {
    return this.adminGet("/keys");
  }

  adminIssueAgentKey(body) {
    return this.adminPostJson("/keys", body);
  }

  adminRevokeAgentKey(keyId) {
    return this.adminPost(`/keys/${keyId}/revoke`);
  }

  listMyRegistrations(params = {}) {
    return this.request("GET", "/api/agent/reviews/my-registrations", { params }).then(
      (res) => res.json
    );
  }
}

export function prepareParsedForSave(parsed) {
  const out = { ...parsed };
  const unit = out.dissolved_material_unit || "mg";
  const dm = out.dissolved_material;
  if (typeof dm === "number") {
    out.dissolved_material = unit === "g" ? Math.round(dm * 1000 * 10) / 10 : Math.round(dm * 10) / 10;
  }
  delete out.dissolved_material_unit;
  delete out.dissolved_material_printed;
  const radonUnit = out.radon_unit;
  if (radonUnit === "unknown") {
    delete out.radon;
  } else if (typeof out.radon === "number" && radonUnit === "me") {
    out.radon = Math.round(out.radon * (30.0 / 8.25) * 100) / 100;
  }
  delete out.radon_unit;
  delete out.radon_unit_printed;
  for (const key of [
    "is_composition_table",
    "ion_total_warnings",
    "bisulfate_keyword_detected",
    "metasilicate_ion_keyword_detected",
    "metaborate_ion_keyword_detected",
    "trace_quantified_detected",
    "name",
    "address",
    "prefecture",
  ]) {
    delete out[key];
  }
  return out;
}

export const FACILITY_TAG_OPTIONS = [
  "足元湧出",
  "掛け流し",
  "秘湯",
  "野湯",
  "露天あり",
  "貸切湯あり",
  "日帰り入浴可",
  "飲泉可",
  "共同浴場",
  "造成泉",
  "モール泉",
  "混浴",
  "ぬる湯",
  "冷鉱泉",
  "スパ",
];
