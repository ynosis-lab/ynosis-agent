/** 日本秘湯を守る会 — 会員宿一覧（Python hitou_members と同期）。 */

export const HITOU_LIST_URL = "https://www.hitou.or.jp/provider/list";

const PREFECTURES = [
  "北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県",
  "茨城県", "栃木県", "群馬県", "埼玉県", "東京都", "神奈川県", "新潟県",
  "富山県", "石川県", "福井県", "山梨県", "長野県", "岐阜県", "静岡県",
  "愛知県", "三重県", "滋賀県", "京都府", "大阪府", "兵庫県", "奈良県",
  "和歌山県", "鳥取県", "島根県", "岡山県", "広島県", "山口県", "徳島県",
  "香川県", "愛媛県", "高知県", "福岡県", "佐賀県", "長崎県", "熊本県",
  "大分県", "宮崎県", "鹿児島県", "沖縄県",
];

const prefPattern = new RegExp(PREFECTURES.map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"));

export function extractPrefecture(address) {
  const m = String(address || "").normalize("NFKC").match(prefPattern);
  return m ? m[0] : null;
}

export function parseHitouMemberHtml(html) {
  const facilities = [];
  const re =
    /defList05__link">([^<]+)<\/a>|defList05__defTtl">\s*([^<]+?)\s*<\/dt>[\s\S]*?defList05__desc01">(〒[^<]+)<\/p>/g;
  let m;
  while ((m = re.exec(html)) !== null) {
    const name = (m[1] || m[2] || "").replace(/\u3000/g, " ").trim();
    if (!name) continue;
    const address = m[3].replace("〒", "").trim();
    const start = html.indexOf(name);
    const snippet = start >= 0 ? html.slice(start, start + 800) : "";
    facilities.push({
      name,
      prefecture: extractPrefecture(address),
      address,
      day_use: snippet.includes("日帰り入浴：◯"),
    });
  }
  return facilities;
}

export function parseHitouMemberPage(text) {
  if (text.includes("defList05__item") || text.includes("defList05__link")) {
    const parsed = parseHitouMemberHtml(text);
    if (parsed.length) return parsed;
  }
  const facilities = [];
  let currentPref = null;
  const lines = String(text).split("\n");
  let i = 0;
  while (i < lines.length) {
    const stripped = lines[i].trim();
    const hm = stripped.match(/^### (.+)$/);
    if (hm) {
      currentPref = hm[1];
      i += 1;
      continue;
    }
    if (stripped.startsWith("- ") && i + 1 < lines.length && lines[i + 1].trim().startsWith(": -")) {
      const name = stripped.slice(2).trim();
      let address = null;
      let dayUse = null;
      let j = i + 2;
      while (j < lines.length) {
        const nl = lines[j].trim();
        if (nl.startsWith("- ") && j + 1 < lines.length && lines[j + 1].trim().startsWith(": -")) break;
        if (nl.startsWith("### ")) break;
        if (nl.startsWith("〒")) address = nl.replace("〒", "").trim();
        if (nl.includes("日帰り入浴")) dayUse = nl.includes("◯");
        j += 1;
      }
      if (address) {
        facilities.push({
          name,
          prefecture: extractPrefecture(address) || currentPref,
          address,
          day_use: dayUse,
        });
      }
      i = j;
      continue;
    }
    i += 1;
  }
  return facilities;
}

export async function fetchHitouMembers({ timeoutMs = 30000 } = {}) {
  const res = await fetch(HITOU_LIST_URL, {
    headers: { "User-Agent": "ynosis-agent-mcp/1.0" },
    signal: AbortSignal.timeout(timeoutMs),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return parseHitouMemberPage(await res.text());
}
