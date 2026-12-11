/** POST /api/agent/analyze 結果 → register payload（Python analyze_register.py と同期） */

import { prepareParsedForSave } from "./client.mjs";
import { buildRegistrationWarnings } from "./registration_warnings.mjs";

/** @param {Record<string, unknown>} analyzed */
export function dualRouteLowConfidenceCount(analyzed) {
  const keys = /** @type {string[]} */ (analyzed.dual_route_differing_parsed_keys || []);
  let n = keys.length;
  if (analyzed.dual_route_source_name_diff) n += 1;
  if (analyzed.dual_route_spring_location_diff) n += 1;
  return n;
}

/**
 * @param {Record<string, unknown>} analyzed
 * @param {{ name: string, prefecture: string, facility_id?: number, source_id?: number, source_name?: string, extra?: Record<string, unknown> }} opts
 */
export function prepareRegisterPayloadFromAnalyze(
  analyzed,
  { name, prefecture, facility_id, source_id, source_name, extra },
) {
  const rawParsed = { ...(analyzed.parsed || {}) };
  const diffN = dualRouteLowConfidenceCount(analyzed);
  const custom = [];
  if (diffN) {
    custom.push(`信頼度が低い項目が${diffN}件（Azure DI と LLM 前段の読み取り差）`);
  }
  const warnings = buildRegistrationWarnings(rawParsed, {
    custom,
    ocr_route: "azure_di",
    differing_parsed_keys: analyzed.dual_route_differing_parsed_keys || [],
    source_name_diff: Boolean(analyzed.dual_route_source_name_diff),
    spring_location_diff: Boolean(analyzed.dual_route_spring_location_diff),
  }) || {};
  let parsed = prepareParsedForSave(rawParsed);
  const trimmedSourceName = (source_name || "").trim();
  if (trimmedSourceName && !(parsed.source_name || "").toString().trim()) {
    parsed = { ...parsed, source_name: trimmedSourceName };
  }
  /** @type {Record<string, unknown>} */
  const payload = {
    name,
    prefecture,
    raw_text: analyzed.raw_text || "",
    parsed,
  };
  if (trimmedSourceName && !(rawParsed.source_name || "").toString().trim()) {
    payload.source_name = trimmedSourceName;
  }
  if (facility_id != null) payload.facility_id = facility_id;
  if (source_id != null) payload.source_id = source_id;
  if (warnings) payload.registration_warnings = warnings;
  if (extra) Object.assign(payload, extra);
  return {
    register_payload: payload,
    dual_route_diff_count: diffN,
    dual_route_differing_parsed_keys: analyzed.dual_route_differing_parsed_keys || [],
    dual_route_source_name_diff: Boolean(analyzed.dual_route_source_name_diff),
    dual_route_spring_location_diff: Boolean(analyzed.dual_route_spring_location_diff),
  };
}
