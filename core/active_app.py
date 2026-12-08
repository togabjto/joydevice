"""
手前にあるアプリの名前を調べる(macOS専用。他のOSでは常に不明)。

NSWorkspaceの「最前面アプリ」は、イベントループを回さない常駐プロセスでは古い値のままに
なることがあるため、画面上のウィンドウ一覧(手前から順に並ぶ)を使う。
"""
from __future__ import annotations

import logging
import time

try:
    import Quartz
except ImportError:  # pragma: no cover - 非macOS
    Quartz = None

logger = logging.getLogger(__name__)

# ダイヤルは短い間隔で何度も問い合わせるため、この秒数だけ結果を使い回す
_CACHE_SECONDS = 0.25
_cache: tuple[float, str | None] = (float("-inf"), None)


def list_apps() -> list[str]:
    """通常のウィンドウを表示しているアプリ名を、手前にある順に返す。"""
    if Quartz is None:
        return []
    try:
        windows = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID,
        )
        names: list[str] = []
        for window in windows or []:
            # layer 0 が通常のウィンドウ(メニューバーやDockなどは除く)
            name = window.get("kCGWindowOwnerName")
            if window.get("kCGWindowLayer") == 0 and window.get("kCGWindowAlpha", 1) > 0 and name:
                if str(name) not in names:
                    names.append(str(name))
        return names
    except Exception:
        logger.exception("アプリ一覧の取得に失敗しました")
        return []


def frontmost_app() -> str | None:
    global _cache
    now = time.monotonic()
    if now - _cache[0] >= _CACHE_SECONDS:
        apps = list_apps()
        _cache = (now, apps[0] if apps else None)
    return _cache[1]
