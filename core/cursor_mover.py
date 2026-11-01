"""
カーソル移動モード。

Joy-Conのスティックの傾きに応じてマウスカーソルを動かす。スティックイベントは
傾きが変わった時にしか届かないため、倒している間ずっと動かし続けるよう、
一定周期で現在の傾きを読んでカーソルを相対移動するスレッドを別に持つ。

- モードのオン/オフは toggle() で切り替える(スティック押し込みに割り当て)。
- ZLを押している間はオキニリングが優先されるので、呼び出し側が set_stick(0, 0) で止める。
"""
from __future__ import annotations

import logging
import threading
import time

from pynput.mouse import Controller

try:  # macOSのディスプレイ領域の取得に使う(pynputの依存として入っている)
    import Quartz
except ImportError:  # pragma: no cover - 非macOS
    Quartz = None

logger = logging.getLogger(__name__)

# スティックを最大まで倒したときのカーソル速度(px/秒)。好みで調整する。
MAX_SPEED_PX_PER_S = 1500.0
# 傾きに対する速度カーブの指数。1=比例、2=微調整しやすい(小さい傾きで遅く、大きい傾きで速く)。
SPEED_CURVE_POWER = 2.0
UPDATE_HZ = 100.0


def get_display_rects() -> list[tuple[float, float, float, float]]:
    """接続中の全ディスプレイの領域 (x_min, y_min, x_max, y_max) を、マウス座標系(左上原点)で返す。"""
    if Quartz is None:
        return []
    try:
        err, ids, count = Quartz.CGGetActiveDisplayList(16, None, None)
        if err != 0:
            return []
        rects = []
        for display_id in ids[:count]:
            b = Quartz.CGDisplayBounds(display_id)
            # 右端/下端の1px外は画面外なので含めない
            rects.append((b.origin.x, b.origin.y, b.origin.x + b.size.width - 1, b.origin.y + b.size.height - 1))
        return rects
    except Exception:
        logger.exception("ディスプレイ情報の取得に失敗しました")
        return []


def clamp_to_displays(x: float, y: float, rects: list[tuple[float, float, float, float]]) -> tuple[float, float]:
    """点 (x, y) を、いずれかのディスプレイの内側のうち最も近い点へ丸める。
    ディスプレイが複数あっても、画面の無い領域には出ないようにする。"""
    if not rects:
        return x, y
    best, best_dist = (x, y), None
    for x0, y0, x1, y1 in rects:
        cx, cy = min(max(x, x0), x1), min(max(y, y0), y1)
        dist = (cx - x) ** 2 + (cy - y) ** 2
        if best_dist is None or dist < best_dist:
            best, best_dist = (cx, cy), dist
    return best


class CursorMover:
    def __init__(self, deadzone: float = 0.5) -> None:
        self._mouse = Controller()
        self._deadzone = deadzone
        self._lock = threading.Lock()
        self._stick = (0.0, 0.0)
        self._enabled = False
        self._thread: threading.Thread | None = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    def toggle(self) -> bool:
        """モードを反転し、反転後の状態を返す。"""
        self._enabled = not self._enabled
        logger.info("カーソル移動モード: %s", "ON" if self._enabled else "OFF")
        if self._enabled:
            self._ensure_thread()
        return self._enabled

    def set_stick(self, x: float, y: float) -> None:
        """スティックの傾き(joycon_listenerと同じ座標系)を更新する。"""
        with self._lock:
            self._stick = (x, y)

    def compute_velocity(self, x: float, y: float) -> tuple[float, float]:
        """スティックの傾き -> 画面上の速度(px/秒, 右+/下+)。"""
        import math

        magnitude = math.hypot(x, y)
        if magnitude < self._deadzone or magnitude == 0:
            return 0.0, 0.0
        # デッドゾーン端で0、最大傾きで1になるよう正規化してからカーブをかける
        scaled = min(1.0, (magnitude - self._deadzone) / (1.0 - self._deadzone))
        speed = MAX_SPEED_PX_PER_S * (scaled ** SPEED_CURVE_POWER)
        # このJoy-Con(L)は生のx軸が物理的な左右と逆(oshi_ringと同じ補正)。
        # yは上が+なので、画面座標(下が+)に合わせて反転する。
        dir_x = -x / magnitude
        dir_y = -y / magnitude
        return dir_x * speed, dir_y * speed

    def _ensure_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="cursor-mover")
        self._thread.start()

    def _loop(self) -> None:
        interval = 1.0 / UPDATE_HZ
        remainder_x = remainder_y = 0.0
        last = time.monotonic()
        while True:
            time.sleep(interval)
            now = time.monotonic()
            dt, last = now - last, now
            if not self._enabled:
                return  # オフになったらスレッドを終了(次のtoggleで再生成)
            with self._lock:
                x, y = self._stick
            vx, vy = self.compute_velocity(x, y)
            if vx == 0 and vy == 0:
                remainder_x = remainder_y = 0.0
                continue
            # 1フレームの移動量は小数になるので、端数を持ち越して整数pxで動かす
            remainder_x += vx * dt
            remainder_y += vy * dt
            dx, dy = int(remainder_x), int(remainder_y)
            remainder_x -= dx
            remainder_y -= dy
            if dx or dy:
                try:
                    # 相対移動(move)だと画面端を超えた分がOS内部に積み重なり、引き返したときに
                    # しばらく端に張り付いてしまう。移動後の位置を画面内に丸めてから絶対位置で設定する。
                    px, py = self._mouse.position
                    self._mouse.position = clamp_to_displays(px + dx, py + dy, get_display_rects())
                except Exception:
                    logger.exception("カーソル移動に失敗しました")
