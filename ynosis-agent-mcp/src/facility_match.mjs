/** 施設名類似度・既存照合（Python ynosis_agent.facility_match と同期）。 */

import { toRomajiHepburn } from "./kuroshiro_romaji.mjs";
import { sequenceRatio } from "./sequence_ratio.mjs";

export const NEARBY_RADIUS_METERS = 50;
export const NAME_SIMILARITY_HIGH = 0.8;
export const NAME_SIMILARITY_LOW_WITH_LOCATION_HINT = 0.5;
export const MATCH_SCORE_MIN = 85;

export async function normalizeFacilityName(name) {
  let text = String(name || "").normalize("NFKC");
  text = text.replace(/[\s・･\-‐‑–—_/]+/g, "");
  text = text.replace(/[（(][^）)]*[）)]/g, "");
  text = text.replace(/(温泉|旅館|ホテル)$/, "");
  if (!text) return "";
  return toRomajiHepburn(text);
}

export async function nameSimilarity(a, b) {
  const normA = await normalizeFacilityName(a);
  const normB = await normalizeFacilityName(b);
  if (!normA || !normB) return 0;
  return sequenceRatio(normA, normB);
}

export function haversineDistanceMeters(lat1, lng1, lat2, lng2) {
  const r = 6371000;
  const phi1 = (lat1 * Math.PI) / 180;
  const phi2 = (lat2 * Math.PI) / 180;
  const dPhi = ((lat2 - lat1) * Math.PI) / 180;
  const dLambda = ((lng2 - lng1) * Math.PI) / 180;
  const a =
    Math.sin(dPhi / 2) ** 2 +
    Math.cos(phi1) * Math.cos(phi2) * Math.sin(dLambda / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(a));
}

export function compoundFacilityNameVariants(full) {
  const text = String(full || "").trim();
  if (!text) return [];
  /** @type {string[]} */
  const out = [];
  const add = (s) => {
    const t = String(s || "").trim();
    if (t && !out.includes(t)) out.push(t);
  };
  add(text);
  const spaced = text.replace(/[　・･/／]/g, " ");
  for (const part of spaced.split(/\s+/)) add(part);
  const m = spaced.match(/^(.+?温泉)\s+(.+)$/);
  if (m) {
    add(m[1].trim());
    add(m[2].trim());
  }
  return out;
}

export function facilitySearchQueries(name) {
  const clean = String(name || "").trim();
  if (!clean) return [];
  /** @type {string[]} */
  const queries = [];
  for (const variant of compoundFacilityNameVariants(clean)) {
    if (!queries.includes(variant)) queries.push(variant);
  }
  const noParen = clean.replace(/[（(].*?[）)]/g, "").trim();
  if (noParen && !queries.includes(noParen)) queries.push(noParen);
  return queries;
}

function compoundOnsenInnParts(full) {
  const spaced = String(full || "")
    .trim()
    .replace(/[　・･/／]/g, " ");
  const m = spaced.match(/^(.+?温泉)\s+(.+)$/);
  if (!m) return [null, null];
  return [m[1].trim(), m[2].trim()];
}

async function matchInnNameWithOnsenTag(csvLabel, dbName, onsenName) {
  if (!onsenName || !dbName) return false;
  const spaced = String(csvLabel || "")
    .trim()
    .replace(/[　・･/／]/g, " ");
  const m = spaced.match(/^(.+?温泉)\s+(.+)$/);
  if (!m) return false;
  const onsenPart = m[1].trim();
  const innPart = m[2].trim();
  if (innPart.length < 2) return false;
  return (
    (await nameSimilarity(innPart, dbName)) >= NAME_SIMILARITY_HIGH &&
    (await nameSimilarity(onsenPart, onsenName)) >= NAME_SIMILARITY_HIGH
  );
}

async function coreNameInFacilityName(query, facilityName) {
  const core = await normalizeFacilityName(query);
  const normDb = await normalizeFacilityName(facilityName);
  if (core.length < 2) return false;
  return normDb.includes(core);
}

export async function scoreFacilityItem(candidateName, item) {
  const dbName = item?.name || "";
  const onsenName = String(item?.onsen_name || "").trim();
  if (onsenName && (await matchInnNameWithOnsenTag(candidateName, dbName, onsenName))) {
    return 95;
  }

  const [onsenPart, innPart] = compoundOnsenInnParts(candidateName);
  let best = 0;
  for (const label of compoundFacilityNameVariants(candidateName)) {
    if (onsenPart && innPart && label === onsenPart) continue;
    let score = await nameSimilarity(label, dbName);
    let contains = await coreNameInFacilityName(label, dbName);
    for (const alias of item?.aliases || []) {
      const aliasName = typeof alias === "object" ? alias?.name : alias;
      if (aliasName) {
        const aliasStr = String(aliasName);
        score = Math.max(score, await nameSimilarity(label, aliasStr));
        if (await coreNameInFacilityName(label, aliasStr)) contains = true;
      }
    }
    if (contains) best = Math.max(best, score >= 0.95 ? 100 : 95);
    else if (score >= 0.95) best = Math.max(best, 100);
    else if (score >= NAME_SIMILARITY_HIGH) best = Math.max(best, 90);
  }
  return best;
}

async function scoreWithLocation(compareNames, item, lat, lng) {
  let base = 0;
  for (const cn of compareNames) {
    base = Math.max(base, await scoreFacilityItem(cn, item));
  }
  if (base >= MATCH_SCORE_MIN) return base;
  if (lat == null || lng == null) return base;
  const itemLat = item?.lat;
  const itemLng = item?.lng;
  if (itemLat == null || itemLng == null) return base;
  const distance = haversineDistanceMeters(lat, lng, Number(itemLat), Number(itemLng));
  if (distance > NEARBY_RADIUS_METERS) return base;
  let sim = 0;
  for (const cn of compareNames) {
    sim = Math.max(sim, await nameSimilarity(cn, item?.name || ""));
  }
  if (sim >= NAME_SIMILARITY_LOW_WITH_LOCATION_HINT) return Math.max(base, 85);
  return base;
}

export async function findExistingFacility(
  client,
  name,
  prefecture = null,
  {
    compareNames = null,
    queries = null,
    lat = null,
    lng = null,
    searchLimit = 30,
    expectedAreas = null,
  } = {}
) {
  const primary = String(name || "").trim();
  if (!primary) return null;

  const names = compareNames ? [...compareNames] : [primary];
  if (!names.includes(primary)) names.unshift(primary);

  const searchQs = [];
  if (queries) {
    for (const q of queries) {
      const s = String(q || "").trim();
      if (s && !searchQs.includes(s)) searchQs.push(s);
    }
  }
  for (const cn of names) {
    for (const q of facilitySearchQueries(cn)) {
      if (!searchQs.includes(q)) searchQs.push(q);
    }
  }

  /** @type {Array<[number, number, object]>} */
  const candidates = [];

  for (const q of searchQs) {
    const params = { q, limit: searchLimit };
    if (prefecture) params.prefecture = prefecture;
    let res;
    try {
      res = await client.searchFacilities(params);
    } catch {
      continue;
    }
    for (const item of res.items || []) {
      if (prefecture && (item.prefecture || "") !== prefecture) continue;
      if (expectedAreas) {
        const area = String(item.area || "").trim();
        if (area && !expectedAreas.has(area)) continue;
      }
      const sc = await scoreWithLocation(names, item, lat, lng);
      if (sc < MATCH_SCORE_MIN) continue;
      let sim = 0;
      for (const cn of names) {
        sim = Math.max(sim, await nameSimilarity(cn, item.name || ""));
      }
      candidates.push([sc, sim, item]);
    }
  }

  if (!candidates.length) return null;

  const rank = ([sc, sim, item]) => {
    const unapprovedAgent = item.is_agent_registered && !item.is_agent_approved;
    return [sc - (unapprovedAgent ? 15 : 0), sim, unapprovedAgent ? 0 : 1];
  };
  candidates.sort((a, b) => {
    const ra = rank(a);
    const rb = rank(b);
    for (let i = 0; i < 3; i += 1) {
      if (ra[i] !== rb[i]) return rb[i] - ra[i];
    }
    return 0;
  });
  const [bestScore, bestSim, bestItem] = candidates[0];
  return { facility: bestItem, match_score: bestScore, name_similarity: bestSim };
}

export async function findExistingFacilityCandidates(
  client,
  name,
  prefecture = null,
  { compareNames = null, queries = null, lat = null, lng = null, searchLimit = 30, expectedAreas = null, maxCandidates = 10 } = {}
) {
  const primary = String(name || "").trim();
  if (!primary) return [];

  const names = compareNames ? [...compareNames] : [primary];
  if (!names.includes(primary)) names.unshift(primary);

  const searchQs = [];
  if (queries) {
    for (const q of queries) {
      const s = String(q || "").trim();
      if (s && !searchQs.includes(s)) searchQs.push(s);
    }
  }
  for (const cn of names) {
    for (const q of facilitySearchQueries(cn)) {
      if (!searchQs.includes(q)) searchQs.push(q);
    }
  }

  /** @type {Map<number, [number, number, object]>} */
  const byId = new Map();

  for (const q of searchQs) {
    const params = { q, limit: searchLimit };
    if (prefecture) params.prefecture = prefecture;
    let res;
    try {
      res = await client.searchFacilities(params);
    } catch {
      continue;
    }
    for (const item of res.items || []) {
      const fid = item?.id;
      if (fid == null) continue;
      if (prefecture && (item.prefecture || "") !== prefecture) continue;
      if (expectedAreas) {
        const area = String(item.area || "").trim();
        if (area && !expectedAreas.has(area)) continue;
      }
      const sc = await scoreWithLocation(names, item, lat, lng);
      if (sc < MATCH_SCORE_MIN) continue;
      let sim = 0;
      for (const cn of names) {
        sim = Math.max(sim, await nameSimilarity(cn, item.name || ""));
      }
      const prev = byId.get(fid);
      if (!prev || sc > prev[0] || (sc === prev[0] && sim > prev[1])) {
        byId.set(fid, [sc, sim, item]);
      }
    }
  }

  const ranked = [...byId.values()].sort((a, b) => {
    const rank = ([sc, sim, item]) => {
      const unapprovedAgent = item.is_agent_registered && !item.is_agent_approved;
      return sc - (unapprovedAgent ? 15 : 0) + sim / 100;
    };
    return rank(b) - rank(a);
  });

  return ranked.slice(0, Math.max(1, maxCandidates)).map(([sc, sim, item]) => ({
    facility: item,
    match_score: sc,
    name_similarity: sim,
  }));
}

export function unwrapFacilityMatch(match) {
  if (!match) return null;
  if (match.facility) return match.facility;
  return match.id != null ? match : null;
}

export function normalizeAddressForMatch(addr) {
  let a = String(addr || "").normalize("NFKC").trim();
  a = a.replace(/^〒?\d{3}-?\d{4}\s*/, "");
  a = a.replace(/番地/g, "");
  return a.replace(/\s+/g, "");
}

export function addressesMatch(a, b) {
  const na = normalizeAddressForMatch(a);
  const nb = normalizeAddressForMatch(b);
  if (!na || !nb) return false;
  if (na === nb) return true;
  const tail = Math.min(na.length, nb.length, 12);
  return na.slice(-tail) === nb.slice(-tail);
}

export async function findFacilityByAddress(client, address, prefecture, { searchLimit = 15 } = {}) {
  const norm = normalizeAddressForMatch(address);
  if (norm.length < 8) return null;
  const query = norm.slice(-16);
  const params = { q: query, limit: searchLimit };
  if (prefecture) params.prefecture = prefecture;
  let res;
  try {
    res = await client.searchFacilities(params);
  } catch {
    return null;
  }
  for (const item of res.items || []) {
    if (prefecture && (item.prefecture || "") !== prefecture) continue;
    if (addressesMatch(address, item.address || "")) return item;
  }
  return null;
}

export async function resolveExistingFacility(
  client,
  name,
  prefecture,
  { address = null, lat = null, lng = null, searchLimit = 30 } = {}
) {
  const match = await findExistingFacility(client, name, prefecture, {
    lat,
    lng,
    searchLimit,
  });
  const facility = unwrapFacilityMatch(match);
  if (facility) return { facility, matchedBy: "name", match };
  if (address) {
    const byAddr = await findFacilityByAddress(client, address, prefecture, { searchLimit });
    if (byAddr) return { facility: byAddr, matchedBy: "address", match: null };
  }
  return { facility: null, matchedBy: null, match };
}
