/** 施設登録前 payload 整形（Python ynosis_agent.facility_prepare と同期）。 */

import { FACILITY_TAG_OPTIONS } from "./client.mjs";
import {
  attachPlaceToPayload,
  buildPlaceQuery,
  fetchPlaceCandidatesAddressFirst,
  isGoogleMapsKeyMissingError,
  pickPlaceCandidate,
  placeFieldsFromCandidate,
  placeKeyMissingResponse,
  resolvePlaceCandidates,
} from "./places.mjs";

export const WATER_TREATMENT_FIELDS = ["added_water", "added_heat", "circulation", "disinfection"];
const TERNARY_STATES = new Set(["yes", "no", "unknown"]);

export function filterValidTags(tags) {
  if (!tags?.length) return [];
  const allowed = new Set(FACILITY_TAG_OPTIONS);
  const out = [];
  for (const tag of tags) {
    const t = String(tag || "").trim();
    if (t && allowed.has(t) && !out.includes(t)) out.push(t);
  }
  return out;
}

export function pickWaterTreatmentFields(payload) {
  const out = {};
  for (const key of WATER_TREATMENT_FIELDS) {
    const val = payload?.[key];
    if (val == null) continue;
    const s = String(val).trim().toLowerCase();
    if (TERNARY_STATES.has(s)) out[key] = s;
  }
  return out;
}

export function mergeFacilityUpdates(existing, proposed, { mergeTags = true } = {}) {
  const updates = {};

  for (const key of ["hours", "price", "price_detail", "area", "address", "onsen_name", "notes"]) {
    const val = proposed?.[key];
    if (val != null && String(val).trim() && existing?.[key] !== val) updates[key] = val;
  }

  for (const [key, val] of Object.entries(pickWaterTreatmentFields(proposed))) {
    if (existing?.[key] !== val) updates[key] = val;
  }

  const certs = [...(existing?.certifications || [])];
  const newCerts = proposed?.certifications;
  if (Array.isArray(newCerts)) {
    const mergedCerts = [...certs];
    let changed = false;
    for (const c of newCerts) {
      if (c && !mergedCerts.includes(c)) {
        mergedCerts.push(c);
        changed = true;
      }
    }
    if (changed) updates.certifications = mergedCerts;
  }

  const propUrls = proposed?.certification_urls;
  if (propUrls && typeof propUrls === "object") {
    const urls = { ...(existing?.certification_urls || {}) };
    let urlChanged = false;
    for (const [cert, url] of Object.entries(propUrls)) {
      if (url && urls[cert] !== url) {
        urls[cert] = url;
        urlChanged = true;
      }
    }
    if (urlChanged) updates.certification_urls = urls;
  }

  if (mergeTags) {
    const newTags = filterValidTags(proposed?.tags);
    if (newTags.length) {
      const merged = [...(existing?.tags || [])];
      let changed = false;
      for (const t of newTags) {
        if (!merged.includes(t)) {
          merged.push(t);
          changed = true;
        }
      }
      if (changed) updates.tags = merged;
    }
  }

  return Object.keys(updates).length ? updates : null;
}

export async function resolvePlaceForPayload(payload, { place = null, maxResults = 5 } = {}) {
  if (place) {
    return { payload: attachPlaceToPayload(payload, place), status: "attached_given", detail: place };
  }
  if (payload?.lat != null && payload?.lng != null) {
    return { payload, status: "skipped_has_location", detail: null };
  }

  const name = String(payload?.name || "").trim();
  const prefecture = String(payload?.prefecture || "").trim();
  const address = String(payload?.address || "").trim();

  let candidates;
  try {
    if (address) {
      ({ candidates } = await fetchPlaceCandidatesAddressFirst(name, prefecture, address, { maxResults }));
    } else {
      const query = buildPlaceQuery({
        name,
        prefecture: prefecture || undefined,
        address: undefined,
        onsen_name: payload?.onsen_name,
      });
      candidates = await resolvePlaceCandidates(query, { maxResults });
    }
  } catch (e) {
    if (isGoogleMapsKeyMissingError(e)) {
      return { payload, status: "places_key_missing", detail: placeKeyMissingResponse() };
    }
    return { payload, status: "places_error", detail: e instanceof Error ? e.message : String(e) };
  }

  const picked = pickPlaceCandidate(name, prefecture, candidates);
  if (picked) {
    return {
      payload: attachPlaceToPayload(payload, picked),
      status: "attached_picked",
      detail: picked,
    };
  }
  return { payload, status: "needs_llm", detail: candidates };
}

export async function resolvePlaceUpdatesForFacility(facility, { maxResults = 5 } = {}) {
  if (facility?.lat != null && facility?.lng != null) {
    return { updates: null, status: "skipped_has_location", detail: null };
  }

  const name = String(facility?.name || "").trim();
  const prefecture = String(facility?.prefecture || "").trim();
  const address = String(facility?.address || "").trim();

  let candidates;
  try {
    if (address) {
      ({ candidates } = await fetchPlaceCandidatesAddressFirst(name, prefecture, address, { maxResults }));
    } else {
      const query = buildPlaceQuery({
        name,
        prefecture: prefecture || undefined,
        address: undefined,
        onsen_name: facility?.onsen_name,
      });
      candidates = await resolvePlaceCandidates(query, { maxResults });
    }
  } catch (e) {
    if (isGoogleMapsKeyMissingError(e)) {
      return { updates: null, status: "places_key_missing", detail: placeKeyMissingResponse() };
    }
    return { updates: null, status: "places_error", detail: e instanceof Error ? e.message : String(e) };
  }

  const picked = pickPlaceCandidate(name, prefecture, candidates);
  if (!picked) return { updates: null, status: "needs_llm", detail: candidates };
  return { updates: placeFieldsFromCandidate(picked), status: "attached_picked", detail: picked };
}
