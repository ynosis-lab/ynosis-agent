/** FastAPI detail を MCP 向け文字列化（[object Object] 回避） */

export function formatHttpErrorDetail(raw) {
  if (raw == null) return "";
  if (typeof raw === "string") return raw;
  if (typeof raw === "number" || typeof raw === "boolean") return String(raw);
  if (Array.isArray(raw)) {
    return raw.map(formatHttpErrorDetail).filter(Boolean).join("; ");
  }
  if (typeof raw === "object") {
    if ("msg" in raw && Object.keys(raw).length <= 3) {
      const loc = raw.loc;
      const msg = raw.msg;
      if (loc) return `${loc.map(String).join(".")}: ${msg}`;
      return String(msg);
    }
    if ("code" in raw && "message" in raw) {
      return `${raw.code}: ${raw.message}`;
    }
    if (Object.keys(raw).length === 1 && "detail" in raw) {
      return formatHttpErrorDetail(raw.detail);
    }
    return JSON.stringify(raw);
  }
  return String(raw);
}
