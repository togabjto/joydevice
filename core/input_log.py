"""
Joy-Conの入力ログを、プロセス内で共有するための小さなモジュール。

入力監視側(ActionDispatcher)が書き込み、Web UIのサーバー(同一プロセスの別スレッド)が
/api/log で読み出す。ログはメモリ上だけに持ち、ファイルには保存しない。
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from typing import Any

from core.config_manager import DISPLAY_NAMES
from core.oshi_ring import angle_to_direction

MAX_ENTRIES = 200

_lock = threading.Lock()
_entries: deque[dict[str, Any]] = deque(maxlen=MAX_ENTRIES)
_next_id = 1
_stick: dict[str, Any] = {"x": 0.0, "y": 0.0, "angle": None, "magnitude": 0.0}
_stick_direction: str | None = None
# サーバーを再起動するとidが1に戻るので、画面側が気づけるように起動ごとの値を持たせる
_SESSION = time.time()


def add(kind: str, message: str) -> None:
    global _next_id
    with _lock:
        _entries.append({"id": _next_id, "time": time.time(), "kind": kind, "message": message})
        _next_id += 1


def update_stick(x: float, y: float) -> None:
    """現在値は毎回更新し、ログの行は8方向が変わったときだけ追加する(行が流れ過ぎるのを防ぐ)。"""
    global _stick_direction
    direction = angle_to_direction(x, y)
    # 画面に出す座標は「右+ / 上+」。生のx軸は物理的な左右と逆なので反転する(oshi_ringと同じ補正)
    screen_x = -x if x else 0.0
    angle = round(math.degrees(math.atan2(y, screen_x)) % 360, 1) if direction else None
    with _lock:
        _stick.update(x=round(screen_x, 2), y=round(y, 2), angle=angle, magnitude=round(math.hypot(x, y), 2))
        changed = direction != _stick_direction
        _stick_direction = direction
    if changed:
        label = f"{DISPLAY_NAMES[direction]} ({angle}°)" if direction else "中央"
        add("stick", f"スティック: {label}")


def snapshot(after: int = 0) -> dict[str, Any]:
    """idが after より大きい行と、スティックの現在値を返す。"""
    with _lock:
        return {
            "session": _SESSION,
            "entries": [dict(e) for e in _entries if e["id"] > after],
            "stick": dict(_stick),
        }
