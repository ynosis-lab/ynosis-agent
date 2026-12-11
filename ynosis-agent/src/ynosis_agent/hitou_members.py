"""日本秘湯を守る会 — 会員宿一覧の取得・パース。"""

from __future__ import annotations

import re
import unicodedata
from html import unescape
from typing import Any

import httpx

HITOU_LIST_URL = "https://www.hitou.or.jp/provider/list"
PREFECTURES = (
    "北海道",
    "青森県",
    "岩手県",
    "宮城県",
    "秋田県",
    "山形県",
    "福島県",
    "茨城県",
    "栃木県",
    "群馬県",
    "埼玉県",
    "東京都",
    "神奈川県",
    "新潟県",
    "富山県",
    "石川県",
    "福井県",
    "山梨県",
    "長野県",
    "岐阜県",
    "静岡県",
    "愛知県",
    "三重県",
    "滋賀県",
    "京都府",
    "大阪府",
    "兵庫県",
    "奈良県",
    "和歌山県",
    "鳥取県",
    "島根県",
    "岡山県",
    "広島県",
    "山口県",
    "徳島県",
    "香川県",
    "愛媛県",
    "高知県",
    "福岡県",
    "佐賀県",
    "長崎県",
    "熊本県",
    "大分県",
    "宮崎県",
    "鹿児島県",
    "沖縄県",
)

_PREF_PATTERN = re.compile("|".join(re.escape(p) for p in PREFECTURES))


def extract_prefecture(address: str) -> str | None:
    m = _PREF_PATTERN.search(unicodedata.normalize("NFKC", address or ""))
    return m.group(0) if m else None


def parse_hitou_member_html(html: str) -> list[dict[str, Any]]:
    """公式 HTML（defList05）から会員宿を抽出。"""
    facilities: list[dict[str, Any]] = []
    pattern = re.compile(
        r'defList05__link">([^<]+)</a>|defList05__defTtl">\s*([^<]+?)\s*</dt>'
        r'[\s\S]*?defList05__desc01">(〒[^<]+)</p>',
        re.MULTILINE,
    )
    for name_a, name_b, addr_raw in pattern.findall(html):
        name = unescape((name_a or name_b or "").replace("\u3000", " ").strip())
        if not name:
            continue
        address = unescape(addr_raw.replace("〒", "").strip())
        # 日帰りタグは直前の dd ブロック付近から推定（厳密でなくてよい）
        start = html.find(name)
        snippet = html[start : start + 800] if start >= 0 else ""
        day_use = "日帰り入浴：◯" in snippet
        pref = extract_prefecture(address)
        facilities.append(
            {
                "name": name,
                "prefecture": pref,
                "address": address,
                "day_use": day_use,
            }
        )
    return facilities


def parse_hitou_member_page(text: str) -> list[dict[str, Any]]:
    """公式 HTML または Markdown 風テキストから会員宿を抽出。"""
    if "<li class=\"defList05__item\">" in text or "defList05__link" in text:
        parsed = parse_hitou_member_html(text)
        if parsed:
            return parsed
    facilities: list[dict[str, Any]] = []
    current_pref: str | None = None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        m = re.match(r"^### (.+)$", stripped)
        if m:
            current_pref = m.group(1)
            i += 1
            continue
        if (
            stripped.startswith("- ")
            and i + 1 < len(lines)
            and lines[i + 1].strip().startswith(": -")
        ):
            name = stripped[2:].strip()
            address: str | None = None
            day_use: bool | None = None
            j = i + 2
            while j < len(lines):
                nl = lines[j].strip()
                if nl.startswith("- ") and j + 1 < len(lines) and lines[j + 1].strip().startswith(": -"):
                    break
                if nl.startswith("### "):
                    break
                if nl.startswith("〒"):
                    address = nl.replace("〒", "").strip()
                if "日帰り入浴" in nl:
                    day_use = "◯" in nl
                j += 1
            if address:
                pref = extract_prefecture(address) or current_pref
                facilities.append(
                    {
                        "name": name,
                        "prefecture": pref,
                        "address": address,
                        "day_use": day_use,
                    }
                )
            i = j
            continue
        i += 1
    return facilities


def fetch_hitou_members(*, timeout: float = 30.0) -> list[dict[str, Any]]:
    """公式会員宿一覧を HTTP 取得してパース。"""
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        res = client.get(HITOU_LIST_URL, headers={"User-Agent": "ynosis-agent/1.0"})
        res.raise_for_status()
        return parse_hitou_member_page(res.text)
