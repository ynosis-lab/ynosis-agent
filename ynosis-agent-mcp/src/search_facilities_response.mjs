/** Agent 施設検索 GET のレスポンス正規化 */

export function parseAgentSearchFacilitiesResponse(body, totalHeader, { resultParam = null } = {}) {
  let mode = "items";
  if (resultParam && String(resultParam).trim()) {
    const raw = String(resultParam).trim().toLowerCase();
    if (raw === "items" || raw === "count" || raw === "aggregate") mode = raw;
  }

  let totalCount = null;
  if (totalHeader != null && totalHeader !== "") {
    const n = Number(totalHeader);
    if (Number.isFinite(n)) totalCount = n;
  }

  if (mode === "count") {
    if (body && typeof body === "object" && "total" in body) totalCount = Number(body.total);
    return {
      result: "count",
      total_count: totalCount ?? 0,
      data: body,
      items: [],
    };
  }

  if (mode === "aggregate") {
    if (body && typeof body === "object" && "total" in body) totalCount = Number(body.total);
    return {
      result: "aggregate",
      total_count: totalCount ?? 0,
      data: body,
      items: [],
    };
  }

  if (!Array.isArray(body)) {
    throw new Error(
      "施設検索のレスポンスが配列ではありません。result=count または result=aggregate を確認してください。"
    );
  }
  if (totalCount == null) totalCount = body.length;
  return { result: "items", total_count: totalCount, data: null, items: body };
}
