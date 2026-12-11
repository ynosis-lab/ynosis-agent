/** Agent 重複誤登録の整理（Python ynosis_agent.facility_remediate と同期）。 */

import { MATCH_SCORE_MIN, facilitySearchQueries, scoreFacilityItem } from "./facility_match.mjs";
import { mergeFacilityUpdates } from "./facility_prepare.mjs";

function appendNote(existing, line) {
  const base = String(existing || "").trim();
  if (base.includes(line)) return base;
  return base ? `${base}\n${line}` : line;
}

export async function findCanonicalFacility(client, duplicate, { searchLimit = 30 } = {}) {
  const dupId = Number(duplicate.id);
  const name = String(duplicate.name || "").trim();
  const prefecture = duplicate.prefecture;
  if (!name) return null;

  let bestScore = 0;
  let bestItem = null;
  const queries = facilitySearchQueries(name);

  for (const q of queries) {
    const params = { q, limit: searchLimit };
    if (prefecture) params.prefecture = prefecture;
    let res;
    try {
      res = await client.searchFacilities(params);
    } catch {
      continue;
    }
    for (const item of res.items || []) {
      if (Number(item.id) === dupId) continue;
      if (prefecture && (item.prefecture || "") !== prefecture) continue;
      const sc = await scoreFacilityItem(name, item);
      if (sc > bestScore) {
        bestScore = sc;
        bestItem = item;
      }
    }
  }

  if (bestScore < MATCH_SCORE_MIN || !bestItem) return null;
  return bestItem;
}

export async function remediateDuplicateFacility(
  client,
  duplicateId,
  { canonicalId = null, dryRun = false } = {}
) {
  const duplicate = await client.getFacility(duplicateId);
  if (duplicate.is_agent_approved) {
    return { ok: false, error: "承認済みのため取り下げ不可", duplicate_id: duplicateId };
  }

  let canonical = canonicalId != null ? await client.getFacility(canonicalId) : await findCanonicalFacility(client, duplicate);
  if (!canonical) {
    return {
      ok: false,
      action: "no_canonical",
      duplicate_id: duplicateId,
      duplicate_name: duplicate.name,
    };
  }

  const canonId = Number(canonical.id);
  canonical = await client.getFacility(canonId);
  const marker =
    `[Agent重複整理] 未承認ID ${duplicateId}「${duplicate.name}」は` +
    ` 当施設（ID ${canonId}）と同一の誤登録。Agent 側で取り下げ${dryRun ? "予定" : "済み"}。`;
  const proposed = { ...duplicate, notes: appendNote(canonical.notes, marker) };
  const updates = mergeFacilityUpdates(canonical, proposed) || {};
  if (proposed.notes !== canonical.notes) updates.notes = proposed.notes;

  const result = {
    ok: true,
    action: "remediate",
    duplicate_id: duplicateId,
    duplicate_name: duplicate.name,
    canonical_id: canonId,
    canonical_name: canonical.name,
    updates,
    dry_run: dryRun,
  };

  if (dryRun) return result;

  let editRequestId = null;
  if (!Object.keys(updates).length) {
    result.warning = "正規施設への追記差分なし（認定・タグは既に付与済みの可能性）";
  } else {
    const resp = await client.updateFacility(canonId, updates);
    editRequestId = resp.edit_request_id;
    if (!editRequestId) {
      result.warning = "編集依頼が作成されなかった（差分なし扱い）";
    }
  }
  const withdraw = await client.withdrawFacility(duplicateId);
  result.edit_request_id = editRequestId;
  result.withdraw = withdraw;
  return result;
}
