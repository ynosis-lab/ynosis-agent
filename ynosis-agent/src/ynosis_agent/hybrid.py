"""手元 Vision 文字起こし + Azure DI ハイブリッド OCR 支援。"""

from __future__ import annotations

import re
from typing import Any

# イオン名行（mg 数値が続く想定）
_ION_LABEL_RE = re.compile(
    r"(水素|リチウム|ナトリウム|カリウム|アンモニウム|マグネシウム|カルシウム|"
    r"ストロンチウム|バリウム|アルミニウム|マンガン|鉄|銅|亜鉛|"
    r"フッ化|ふっ化|塩化|臭化|ヨウ化|硫化|チオ硫酸|硫酸|硝酸|亜硝酸|"
    r"炭酸水素|炭酸|水酸化|リン酸|メタケイ酸|メタホウ酸|遊離二酸化炭素|遊離硫化水素)"
)

_MG_VALUE_RE = re.compile(r"\d+(?:\.\d+)?\s*mg", re.I)


def assess_transcript(text: str) -> dict[str, Any]:
    """手元 Vision 文字起こしの不足を判定。True なら Azure DI 補完を推奨。"""
    t = (text or "").strip()
    reasons: list[str] = []
    if not t:
        return {"needs_azure_di": True, "reasons": ["文字起こしが空"]}

    if not re.search(r"pH\s*[\d.]", t, re.I):
        reasons.append("pH 数値が見つかりません")
    if not re.search(r"泉温\s*[\d.]|温度\s*[\d.]", t):
        reasons.append("泉温の数値が見つかりません")
    if not re.search(r"泉質|温泉の成分", t):
        reasons.append("泉質・成分表の見出しが弱い")

    ion_without_mg = 0
    ion_with_mg = 0
    for line in t.splitlines():
        if not _ION_LABEL_RE.search(line):
            continue
        if _MG_VALUE_RE.search(line):
            ion_with_mg += 1
        else:
            ion_without_mg += 1
    if ion_without_mg >= 3 and ion_with_mg < ion_without_mg:
        reasons.append(
            f"イオン名行 {ion_without_mg + ion_with_mg} 件のうち "
            f"{ion_without_mg} 件に mg 数値が無い（小さい字・表 OCR 不足の疑い）"
        )

    mg_hits = len(_MG_VALUE_RE.findall(t))
    if re.search(r"溶存物質|成分総計|陽イオン\s*計|陰イオン\s*計", t) and mg_hits < 3:
        reasons.append("合計・溶存物質の記載はあるが数値行が不足")

    return {"needs_azure_di": bool(reasons), "reasons": reasons}


def merge_hybrid_transcript(vision_text: str, azure_di_text: str) -> str:
    """Vision と Azure DI の全文を LLM 抽出用に連結。"""
    v = (vision_text or "").strip()
    d = (azure_di_text or "").strip()
    if not d:
        return v
    if not v:
        return d
    return (
        "--- 手元 Vision ---\n"
        f"{v}\n\n"
        "--- Azure Document Intelligence ---\n"
        f"{d}"
    )
