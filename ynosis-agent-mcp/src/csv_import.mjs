/** 調査 CSV → FacilityCreate（Python ynosis_agent.csv_import と同期）。 */

const STATUS_MAP = {
  営業中: "active",
  休業: "dormant",
  閉業: "closed",
  不明: "unknown",
};

function splitTags(raw) {
  if (!raw?.trim()) return [];
  return raw
    .replace(/，/g, ",")
    .split(";")
    .map((t) => t.trim())
    .filter(Boolean);
}

function buildNotes(row) {
  const parts = [];
  for (const key of ["湧出タイプ", "利用形態", "備考", "情報源"]) {
    const val = (row[key] || "").trim();
    if (val) parts.push(key === "備考" ? val : `${key}: ${val}`);
  }
  return parts.length ? parts.join("\n") : null;
}

function facilityName(row) {
  const base = (row["施設名"] || "").trim();
  const bath = (row["浴場名"] || "").trim();
  if (base && bath) return `${base} ${bath}`;
  return base || bath;
}

export function rowToFacilityPayload(row) {
  const name = facilityName(row);
  if (!name) throw new Error("施設名・浴場名のいずれかが必要です");

  const prefecture = (row["都道府県"] || "").trim() || null;
  const onsenName = (row["温泉地名"] || "").trim() || null;
  const statusRaw = (row["営業状況(営業中/休業/閉業/不明)"] || row["営業状況"] || "").trim();
  const status = STATUS_MAP[statusRaw] || (statusRaw ? "unknown" : "active");

  const payload = {
    name,
    prefecture,
    onsen_name: onsenName,
    status_operational: status,
    tags: splitTags(row["タグ(;区切り)"] || row["タグ"]),
  };
  const notes = buildNotes(row);
  if (notes) payload.notes = notes;
  return payload;
}
