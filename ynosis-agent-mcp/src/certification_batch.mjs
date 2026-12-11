/** 認定タグ付き施設の一括登録・編集依頼（Python certification_batch と同期）。 */

import { mergeFacilityUpdates } from "./facility_prepare.mjs";
import { resolveExistingFacility } from "./facility_match.mjs";
import { fetchPlaceCandidatesAddressFirst } from "./places.mjs";

export const DEFAULT_INTERVAL_SEC = 20;

function normalizeMemberAddress(addr) {
  return String(addr || "")
    .normalize("NFKC")
    .trim()
    .replace(/^〒?\d{3}-?\d{4}\s*/, "");
}

function pickPlace(candidates, address) {
  const norm = normalizeMemberAddress(address).replace(/\s+/g, "");
  for (const c of candidates) {
    const fa = String(c.formatted_address || c.formattedAddress || "").replace(/\s+/g, "");
    if (fa && norm.slice(-8) && fa.includes(norm.slice(-8))) return c;
  }
  return null;
}

export function buildRegistrationPayload(
  member,
  { certification, sourceLink, certificationUrl = null, place = null }
) {
  const tags = [...(member.tags || [])];
  if (member.day_use && !tags.includes("日帰り入浴可")) tags.push("日帰り入浴可");
  const certUrl = certificationUrl || sourceLink;
  const payload = {
    name: member.name,
    prefecture: member.prefecture,
    address: normalizeMemberAddress(member.address || ""),
    certifications: [certification],
    certification_urls: { [certification]: certUrl },
    source_link: sourceLink,
    tags,
  };
  if (member.onsen_name) payload.onsen_name = member.onsen_name;
  if (place) {
    payload.place_id = place.place_id || place.id;
    const loc = place.location || {};
    if (loc.latitude != null) {
      payload.lat = loc.latitude;
      payload.lng = loc.longitude;
    } else if (place.lat != null) {
      payload.lat = place.lat;
      payload.lng = place.lng;
    }
  }
  return payload;
}

export async function scanMember(client, member, { certification }) {
  const { facility, matchedBy, match } = await resolveExistingFacility(
    client,
    member.name,
    member.prefecture,
    { address: member.address }
  );
  return {
    name: member.name,
    prefecture: member.prefecture,
    existing_id: facility?.id ?? null,
    existing_name: facility?.name ?? null,
    match_score: match?.match_score ?? null,
    matched_by: matchedBy,
    has_certification: facility ? (facility.certifications || []).includes(certification) : false,
  };
}

export async function processMember(
  client,
  member,
  { certification, sourceLink, certificationUrl = null, dryRun = false, resolvePlaces = true }
) {
  const certUrl = certificationUrl || sourceLink;
  const result = { name: member.name, prefecture: member.prefecture };
  const { facility, matchedBy, match } = await resolveExistingFacility(
    client,
    member.name,
    member.prefecture,
    { address: member.address }
  );
  if (matchedBy) result.matched_by = matchedBy;
  if (match) result.match_score = match.match_score;

  if (facility) {
    result.action = "existing";
    result.facility_id = facility.id;
    if ((facility.certifications || []).includes(certification)) {
      result.status = "skip_has_cert";
      return result;
    }
    const updates = mergeFacilityUpdates(facility, {
      certifications: [certification],
      certification_urls: { [certification]: certUrl },
    });
    if (!updates) {
      result.status = "skip_no_updates";
      return result;
    }
    updates.source_link = sourceLink;
    if (dryRun) {
      result.status = "would_edit_request";
      result.updates = updates;
      return result;
    }
    try {
      const resp = await client.updateFacility(facility.id, updates);
      result.status = "edit_request";
      result.edit_request_id = resp.edit_request_id;
      return result;
    } catch (e) {
      result.status = "error";
      result.error = String(e);
      return result;
    }
  }

  let place = null;
  const addr = normalizeMemberAddress(member.address || "");
  if (resolvePlaces && addr) {
    try {
      const fetched = await fetchPlaceCandidatesAddressFirst(
        member.name,
        member.prefecture || "",
        addr,
        { maxResults: 5 }
      );
      place = pickPlace(fetched.candidates || [], addr);
    } catch {
      place = null;
    }
  }

  const payload = buildRegistrationPayload(member, {
    certification,
    sourceLink,
    certificationUrl: certUrl,
    place,
  });
  const { payload: prepared } = await client.prepareFacilityPayload(payload, { place });

  if (dryRun) {
    result.action = "new";
    result.status = "would_register";
    result.address = prepared.address;
    result.has_coords = prepared.lat != null;
    return result;
  }

  try {
    const resp = await client.registerFacility(prepared);
    const body = resp.facility && typeof resp.facility === "object" ? resp.facility : resp;
    result.action = "new";
    if (body.edit_request_id) {
      result.status = "edit_request";
      result.facility_id = body.id;
      result.edit_request_id = body.edit_request_id;
    } else {
      result.status = "registered";
      result.facility_id = body.id;
    }
    return result;
  } catch (e) {
    result.action = "new";
    result.status = "error";
    result.error = String(e);
    return result;
  }
}

export async function processQueue(
  client,
  members,
  {
    certification,
    sourceLink,
    certificationUrl = null,
    dryRun = false,
    scanOnly = false,
    intervalSec = DEFAULT_INTERVAL_SEC,
    offset = 0,
    limit = null,
  }
) {
  let items = members.slice(offset);
  if (limit != null && limit > 0) items = items.slice(0, limit);

  const log = [];
  const counts = {};

  for (let i = 0; i < items.length; i += 1) {
    const member = items[i];
    let row;
    if (scanOnly) {
      row = await scanMember(client, member, { certification });
      log.push(row);
      const key = row.existing_id ? "existing" : "new";
      counts[key] = (counts[key] || 0) + 1;
      continue;
    }
    row = await processMember(client, member, {
      certification,
      sourceLink,
      certificationUrl,
      dryRun,
    });
    log.push(row);
    const status = row.status || "?";
    counts[status] = (counts[status] || 0) + 1;
    if (!dryRun && !scanOnly && i < items.length - 1) {
      await new Promise((r) => setTimeout(r, intervalSec * 1000));
    }
  }

  return {
    summary: {
      counts,
      total: items.length,
      dry_run: dryRun,
      scan_only: scanOnly,
      offset,
      certification,
    },
    log,
  };
}
