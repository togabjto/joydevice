"""
Joy-Conの接続状態を、プロセス内で共有するための小さなモジュール。

入力監視(main.pyのJoyConListener)が状態を書き込み、Web UIのサーバー(同一プロセスの
別スレッド)が /api/status で読み出す。`python -m web.server` を単独で起動した場合は
入力監視が動いていないので、monitoring=False のまま「状態不明」として扱われる。
"""
from __future__ import annotations

import threading
import time
from typing import Any

_lock = threading.Lock()
_state: dict[str, Any] = {
    "monitoring": False,  # 入力監視(main.py)が動いているか
    "connected": False,  # Joy-Conが接続されているか
    "message": "",
    "updated_at": None,  # 最後に接続/切断が変化した時刻(epoch秒)
}


def set_monitoring(running: bool) -> None:
    with _lock:
        _state["monitoring"] = running


def update_connection(connected: bool, message: str = "") -> None:
    with _lock:
        if _state["connected"] != connected or _state["updated_at"] is None:
            _state["updated_at"] = time.time()
        _state["connected"] = connected
        _state["message"] = message


def snapshot() -> dict[str, Any]:
    with _lock:
        return dict(_state)
