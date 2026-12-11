const TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText";
const FIELD_MASK = "places.id,places.displayName,places.formattedAddress,places.location";

export const PLACE_KEY_MISSING_CODE = "google_maps_api_key_required";

export function googleMapsApiKeyConfigured() {
  return Boolean(process.env.GOOGLE_MAPS_API_KEY?.trim());
}

export function placeKeyMissingResponse() {
  return {
    error:
      "GOOGLE_MAPS_API_KEY が未設定です。resolve_place_candidates は Google Maps API キーがないと実行できません。",
    code: PLACE_KEY_MISSING_CODE,
    required_env: "GOOGLE_MAPS_API_KEY",
    note:
      "Ynosis の Agent キー（yna_）とは別です。Ynosis は利用者に Google キーを配布しません。" +
      "各自の Google Cloud でキーを発行するか、下記のキーなし手順で register_facility してください。",
    alternatives_without_key: [
      {
        step: 1,
        action: "find_existing_facility(name, prefecture) で重複確認（未承認含む）",
      },
      {
        step: 2,
        action:
          "公式サイト・観光協会等から住所（都道府県+市町村+番地）を調べ、register_facility の payload.address に文字列として入れる",
      },
      {
        step: 3,
        action:
          "ブラウザの Google マップで施設を開き、「共有」URL（/maps/place/… 形式）を google_maps_url に入れる（/maps/search/ だけでは不可）",
      },
      {
        step: 4,
        action:
          "lat / lng / place_id は省略可。name + prefecture（+ address または google_maps_url）で register_facility → 管理者が承認時に位置を整える",
      },
    ],
    docs: "docs/agent/facility-registration.md#google-キーなしの施設登録",
  };
}

export function isGoogleMapsKeyMissingError(e) {
  const msg = e instanceof Error ? e.message : String(e);
  return msg.includes(PLACE_KEY_MISSING_CODE) || msg.includes("GOOGLE_MAPS_API_KEY が未設定");
}

function resolveGoogleMapsApiKey() {
  const key = process.env.GOOGLE_MAPS_API_KEY || "";
  if (!key) {
    throw new Error(
      `${PLACE_KEY_MISSING_CODE}: GOOGLE_MAPS_API_KEY が未設定です。座標候補の取得には Google Maps API キーが必要です。`
    );
  }
  return key;
}

export const PLACE_RESOLVE_LLM_HINT =
  "候補から同一施設を1件選び、register_facility の payload に lat/lng/place_id/address を含める。" +
  "調査した公式住所と formatted_address の番地が一致すること。" +
  "番地 POI のみのときは name+address 再検索結果を優先。曖昧・隣接別店・番地不一致なら座標は付けない。";

export function buildPlaceQuery({ name, prefecture, address, onsen_name }) {
  const parts = [String(name || "").trim()];
  if (address?.trim()) parts.push(address.trim());
  else if (prefecture?.trim()) parts.push(prefecture.trim());
  if (onsen_name?.trim() && !parts.includes(onsen_name.trim())) parts.push(onsen_name.trim());
  return parts.filter(Boolean).join(" ");
}

/** 住所 → name+住所 の順で候補をマージ（agent-api 住所優先）。 */
export async function fetchPlaceCandidatesAddressFirst(name, prefecture, address, { maxResults = 5 } = {}) {
  const addr = String(address || "").trim();
  const regName = String(name || "").trim();
  if (!addr) throw new Error("address が空です（住所優先 Places にはフル住所が必要）");

  const queries = [addr];
  const combo = `${regName} ${addr}`.trim();
  if (combo !== addr) queries.push(combo);

  const merged = [];
  const seen = new Set();
  for (const q of queries) {
    for (const c of await resolvePlaceCandidates(q, { maxResults })) {
      const pid = c.place_id;
      if (pid && seen.has(pid)) continue;
      if (pid) seen.add(pid);
      merged.push({ ...c, query: q });
    }
  }
  return { queries, candidates: merged, llm_hint: PLACE_RESOLVE_LLM_HINT };
}

/** Text Search で候補を返す。採用は LLM / 人間が行う。 */
export async function resolvePlaceCandidates(query, { maxResults = 5 } = {}) {
  const q = String(query || "").trim();
  if (!q) throw new Error("query が空です");
  const key = resolveGoogleMapsApiKey();
  const limit = Math.max(1, Math.min(maxResults, 10));

  const res = await fetch(TEXT_SEARCH_URL, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Goog-Api-Key": key,
      "X-Goog-FieldMask": FIELD_MASK,
    },
    body: JSON.stringify({
      textQuery: q,
      languageCode: "ja",
      regionCode: "JP",
      maxResultCount: limit,
    }),
  });
  const text = await res.text();
  if (!res.ok) {
    throw new Error(`Places Text Search 失敗: HTTP ${res.status} ${text.slice(0, 200)}`);
  }
  const body = JSON.parse(text);
  const places = body.places || [];
  return places.slice(0, limit).map((place) => {
    const loc = place.location || {};
    return {
      place_id: place.id,
      name: place.displayName?.text,
      formatted_address: place.formattedAddress,
      lat: loc.latitude,
      lng: loc.longitude,
    };
  });
}

function normName(s) {
  return String(s || "")
    .normalize("NFKC")
    .replace(/\s+/g, "")
    .toLowerCase();
}

export function placeFieldsFromCandidate(candidate) {
  const out = {};
  if (candidate?.place_id) out.place_id = candidate.place_id;
  if (candidate?.lat != null) out.lat = candidate.lat;
  if (candidate?.lng != null) out.lng = candidate.lng;
  if (candidate?.formatted_address) out.address = candidate.formatted_address;
  return out;
}

export function acceptPlaceCandidate(facilityName, prefecture, candidate) {
  const addr = candidate?.formatted_address || "";
  if (prefecture && !addr.includes(prefecture)) return false;
  const fn = normName(facilityName);
  const cn = normName(candidate?.name || "");
  if (!fn || !cn) return false;
  if (fn === cn) return true;
  if (fn.includes(cn) || cn.includes(fn)) return Math.min(fn.length, cn.length) >= 4;
  return false;
}

export function pickPlaceCandidate(facilityName, prefecture, candidates) {
  if (!candidates?.length) return null;
  const accepted = candidates.filter((c) => acceptPlaceCandidate(facilityName, prefecture, c));
  return accepted.length === 1 ? accepted[0] : null;
}

export function attachPlaceToPayload(payload, candidate) {
  return { ...payload, ...placeFieldsFromCandidate(candidate) };
}
