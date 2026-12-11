import assert from "node:assert/strict";
import test from "node:test";

import { nameSimilarity, normalizeFacilityName } from "../src/facility_match.mjs";
import { filterValidTags, pickWaterTreatmentFields } from "../src/facility_prepare.mjs";
import { dualRouteLowConfidenceCount, prepareRegisterPayloadFromAnalyze } from "../src/analyze_register.mjs";
import { buildRegistrationWarnings, mergeAgentRegistrationWarnings } from "../src/registration_warnings.mjs";
import { prepareParsedForSave } from "../src/client.mjs";

/** Python dedup_service / ynosis_agent.facility_match と同期するベクトル。 */
const PARITY_CASES = [
  { a: "地獄原温泉", b: "地獄原(じごくばる)温泉", minSim: 0.9 },
  { a: "滝の湯", b: "滝の湯温泉", minSim: 0.9 },
  { a: "鶴の湯", b: "つるの湯", minSim: 0.9 },
];

test("name similarity parity vectors", async () => {
  for (const { a, b, minSim } of PARITY_CASES) {
    const sim = await nameSimilarity(a, b);
    assert.ok(sim >= minSim, `${a} vs ${b}: ${sim}`);
    const na = await normalizeFacilityName(a);
    const nb = await normalizeFacilityName(b);
    assert.equal(na, nb, `${a} (${na}) vs ${b} (${nb})`);
  }
});

test("filter_valid_tags drops unknown", () => {
  assert.deepEqual(filterValidTags(["秘湯", "存在しないタグ", "足元湧出"]), ["秘湯", "足元湧出"]);
});

test("pick_water_treatment rejects guess", () => {
  assert.deepEqual(pickWaterTreatmentFields({ added_water: "yes", added_heat: "maybe" }), {
    added_water: "yes",
  });
});

test("prepare_register_payload_from_analyze parity", () => {
  const analyzed = {
    raw_text: "t",
    parsed: { quality: "単純温泉", sodium: 1 },
    dual_route_differing_parsed_keys: ["sodium"],
    dual_route_source_name_diff: false,
    dual_route_spring_location_diff: false,
  };
  assert.equal(dualRouteLowConfidenceCount(analyzed), 1);
  const out = prepareRegisterPayloadFromAnalyze(analyzed, { name: "A", prefecture: "大分県" });
  assert.equal(out.dual_route_diff_count, 1);
  assert.ok(out.register_payload.registration_warnings?.custom?.[0]?.includes("信頼度が低い"));
  assert.deepEqual(out.register_payload.registration_warnings?.dual_route_differing_parsed_keys, ["sodium"]);
});

test("build_registration_warnings", () => {
  const warnings = buildRegistrationWarnings(
    { ion_total_warnings: { cations: true } },
    { custom: ["note"], ocr_route: "azure_di" },
  );
  assert.equal(warnings.ocr_route, "azure_di");
  assert.deepEqual(warnings.custom, ["note"]);
  const agentWarnings = buildRegistrationWarnings(
    {},
    { ocr_route: "vision", differing_parsed_keys: ["sodium"], source_name_diff: true },
  );
  assert.deepEqual(agentWarnings.dual_route_differing_parsed_keys, ["sodium"]);
  assert.equal(agentWarnings.dual_route_source_name_diff, true);
  const merged = mergeAgentRegistrationWarnings(
    { name: "A", registration_warnings: { custom: ["既存"] } },
    { differing_parsed_keys: ["ph"], custom: ["手元"] },
  );
  assert.deepEqual(merged.registration_warnings.dual_route_differing_parsed_keys, ["ph"]);
  assert.deepEqual(merged.registration_warnings.custom, ["既存", "手元"]);
});

test("prepareParsedForSave radon unknown drops value", () => {
  const out = prepareParsedForSave({ radon: 9.9, radon_unit: "unknown" });
  assert.equal(out.radon, undefined);
});
