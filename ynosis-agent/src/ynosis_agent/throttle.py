"""本番 Render（512MB）向けの Agent クライアント側ペーシング。"""

from __future__ import annotations

import time

# OCR/analyze: サーバー 10/分
DEFAULT_OCR_MIN_INTERVAL_SECONDS = 6.0
# parse/register/upload: 画像デコード・GAS・embedding の RSS 積み上がり対策
DEFAULT_REGISTER_MIN_INTERVAL_SECONDS = 20.0
DEFAULT_BATCH_CHUNK_SIZE = 3
DEFAULT_BATCH_CHUNK_COOLDOWN_SECONDS = 60.0


def pace(last_start: float | None, min_interval: float) -> float:
    """前回開始から min_interval 秒空ける。戻り値は今回の開始 monotonic。"""
    now = time.monotonic()
    if last_start is not None and min_interval > 0:
        wait = min_interval - (now - last_start)
        if wait > 0:
            time.sleep(wait)
            now = time.monotonic()
    return now


def maybe_chunk_cooldown(
    index: int,
    *,
    chunk_size: int,
    cooldown_seconds: float,
) -> None:
    """chunk_size 件ごとに cooldown（index は 0 始まり。0 件目では sleep しない）。"""
    if chunk_size <= 0 or cooldown_seconds <= 0 or index <= 0:
        return
    if index % chunk_size == 0:
        time.sleep(cooldown_seconds)
