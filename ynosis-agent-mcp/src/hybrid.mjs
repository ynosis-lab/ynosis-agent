/** 手元 Vision 文字起こし + Azure DI ハイブリッド OCR 支援（Python hybrid.py と同期）。 */

const ION_LABEL_RE =
  /(水素|リチウム|ナトリウム|カリウム|アンモニウム|マグネシウム|カルシウム|ストロンチウム|バリウム|アルミニウム|マンガン|鉄|銅|亜鉛|フッ化|ふっ化|塩化|臭化|ヨウ化|硫化|チオ硫酸|硫酸|硝酸|亜硝酸|炭酸水素|炭酸|水酸化|リン酸|メタケイ酸|メタホウ酸|遊離二酸化炭素|遊離硫化水素)/;

const MG_VALUE_RE = /\d+(?:\.\d+)?\s*mg/i;

/** @param {string} text */
export function assessTranscript(text) {
  const t = (text || "").trim();
  /** @type {string[]} */
  const reasons = [];
  if (!t) {
    return { needs_azure_di: true, reasons: ["文字起こしが空"] };
  }

  if (!/pH\s*[\d.]/i.test(t)) {
    reasons.push("pH 数値が見つかりません");
  }
  if (!/泉温\s*[\d.]|温度\s*[\d.]/.test(t)) {
    reasons.push("泉温の数値が見つかりません");
  }
  if (!/泉質|温泉の成分/.test(t)) {
    reasons.push("泉質・成分表の見出しが弱い");
  }

  let ionWithoutMg = 0;
  let ionWithMg = 0;
  for (const line of t.split("\n")) {
    if (!ION_LABEL_RE.test(line)) continue;
    if (MG_VALUE_RE.test(line)) ionWithMg += 1;
    else ionWithoutMg += 1;
  }
  if (ionWithoutMg >= 3 && ionWithMg < ionWithoutMg) {
    reasons.push(
      `イオン名行 ${ionWithoutMg + ionWithMg} 件のうち ${ionWithoutMg} 件に mg 数値が無い（小さい字・表 OCR 不足の疑い）`,
    );
  }

  const mgHits = (t.match(new RegExp(MG_VALUE_RE.source, "gi")) || []).length;
  if (/溶存物質|成分総計|陽イオン\s*計|陰イオン\s*計/.test(t) && mgHits < 3) {
    reasons.push("合計・溶存物質の記載はあるが数値行が不足");
  }

  return { needs_azure_di: reasons.length > 0, reasons };
}

/** @param {string} visionText @param {string} azureDiText */
export function mergeHybridTranscript(visionText, azureDiText) {
  const v = (visionText || "").trim();
  const d = (azureDiText || "").trim();
  if (!d) return v;
  if (!v) return d;
  return `--- 手元 Vision ---\n${v}\n\n--- Azure Document Intelligence ---\n${d}`;
}
