const PARSE_WARNING_KEYS = [
  "ion_total_warnings",
  "bisulfate_keyword_detected",
  "metasilicate_ion_keyword_detected",
  "metaborate_ion_keyword_detected",
  "trace_quantified_detected",
];

/**
 * @param {Record<string, unknown> | null | undefined} parsed
 * @param {{ custom?: string[], ocr_route?: string, differing_parsed_keys?: string[], source_name_diff?: boolean, spring_location_diff?: boolean }} [opts]
 */
export function buildRegistrationWarnings(
  parsed,
  { custom, ocr_route: ocrRoute, differing_parsed_keys: differingParsedKeys, source_name_diff: sourceNameDiff, spring_location_diff: springLocationDiff } = {},
) {
  const out = {};
  const src = parsed || {};
  for (const key of PARSE_WARNING_KEYS) {
    const val = src[key];
    if (val == null || val === false || (typeof val === "object" && !Array.isArray(val) && Object.keys(val).length === 0)) {
      continue;
    }
    if (Array.isArray(val) && val.length === 0) continue;
    out[key] = val;
  }
  const cleaned = (custom || []).filter((s) => typeof s === "string" && s.trim()).map((s) => s.trim());
  if (cleaned.length) out.custom = cleaned;
  if (ocrRoute && ["vision", "azure_di", "hybrid"].includes(ocrRoute)) {
    out.ocr_route = ocrRoute;
  }
  const keys = (differingParsedKeys || []).filter((key) => typeof key === "string" && key.trim()).map((key) => key.trim());
  if (keys.length) out.dual_route_differing_parsed_keys = keys;
  if (sourceNameDiff) out.dual_route_source_name_diff = true;
  if (springLocationDiff) out.dual_route_spring_location_diff = true;
  if (src.radon_unit === "unknown") {
    const line = "ラドン単位不明（印字単位を確認してください。数値は登録しません）";
    const custom = Array.isArray(out.custom) ? [...out.custom] : [];
    if (!custom.includes(line)) custom.push(line);
    out.custom = custom;
  }
  return Object.keys(out).length ? out : null;
}

/** register payload に低信頼項目を registration_warnings へ足す。引数が無ければ payload をそのまま返す。 */
export function mergeAgentRegistrationWarnings(payload, opts = {}) {
  const {
    custom,
    ocr_route: ocrRoute,
    differing_parsed_keys: differingParsedKeys,
    source_name_diff: sourceNameDiff,
    spring_location_diff: springLocationDiff,
  } = opts;
  if (
    !(differingParsedKeys && differingParsedKeys.length) &&
    !sourceNameDiff &&
    !springLocationDiff &&
    !(custom && custom.length) &&
    !ocrRoute
  ) {
    return payload;
  }
  const parsed = payload?.parsed && typeof payload.parsed === "object" ? payload.parsed : {};
  const built = buildRegistrationWarnings(parsed, opts) || {};
  const base = payload?.registration_warnings && typeof payload.registration_warnings === "object"
    ? payload.registration_warnings
    : {};
  const merged = { ...base, ...built };
  const customLines = [];
  for (const source of [base.custom, built.custom]) {
    if (!Array.isArray(source)) continue;
    for (const line of source) {
      if (typeof line === "string" && line.trim() && !customLines.includes(line.trim())) {
        customLines.push(line.trim());
      }
    }
  }
  if (customLines.length) merged.custom = customLines;
  return { ...payload, registration_warnings: merged };
}
