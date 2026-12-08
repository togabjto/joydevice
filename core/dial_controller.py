"""
ダイヤルモードの状態管理。

回転の検出は DialDetector に任せ、ここでは「モードのON/OFF」「目盛りごとの振動」
「割り当てたキーの送信」「ログ」を担当する。振動は入力監視ループを止めないよう、
待ち時間を入れずに送る。キーは送信待ちに積み、ループ1周につき1回ずつ送る。
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable

from core import input_log
from core.dial_detector import DialDetector

logger = logging.getLogger(__name__)

# 振動の値は実機で調整する前の仮の値。
CLICK_RUMBLE = (0.8, 0.8, 20)  # (低音の強さ, 高音の強さ, 長さms)
SUCCESS_RUMBLE = (1.0, 1.0, 90)
# これより短い間隔では振動を省く(目盛りの数え落としはしない)。
MIN_CLICK_INTERVAL_S = 0.04
# モード切り替えを手で区別するためのパターン: [(開始までの秒数, 低音, 高音, 長さms), ...]
ENTER_PATTERN = [(0.0, 0.8, 0.8, 60), (0.15, 0.8, 0.8, 60)]  # ON: 短く2回
EXIT_PATTERN = [(0.0, 0.8, 0.8, 250)]  # OFF: 長く1回

# 送信待ちの上限。速く回しすぎた分は捨て、手を止めた後もキーが送られ続けないようにする。
MAX_PENDING_SENDS = 5

Haptic = Callable[[float, float, int], bool]


class DialController:
    def __init__(
        self,
        haptic: Haptic | None = None,
        clock: Callable[[], float] = time.monotonic,
        step_provider: Callable[[], float] = lambda: 24,
        keys_provider: Callable[[str], list[str]] = lambda slot: [],
        send_keys: Callable[[list[str]], None] = lambda keys: None,
    ) -> None:
        self._keys_provider = keys_provider
        self._send_keys = send_keys
        self._pending_slot = "cw"
        self._pending_count = 0
        self._haptic = haptic
        self._clock = clock
        self._step_provider = step_provider
        self._detector = DialDetector(step_provider())
        self._enabled = False
        self._total = 0
        self._last_click = float("-inf")
        self._scheduled: list[tuple[float, float, float, int]] = []

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_haptic(self, haptic: Haptic) -> None:
        self._haptic = haptic

    def toggle(self) -> bool:
        """モードを反転し、反転後の状態を返す。"""
        self._enabled = not self._enabled
        self.reset()
        self._total = 0
        now = self._clock()
        pattern = ENTER_PATTERN if self._enabled else EXIT_PATTERN
        self._scheduled = [(now + delay, low, high, ms) for delay, low, high, ms in pattern]
        self.tick()
        message = f"ダイヤルモード: {'ON' if self._enabled else 'OFF'}"
        input_log.add("action", message)
        logger.info(message)
        return self._enabled

    def reset(self) -> None:
        """回転の基準と送信待ちを捨てる(ZL操作や再接続の後に持ち越さないため)。"""
        self._detector.reset()
        self._pending_count = 0

    def on_stick_move(self, x: float, y: float) -> int:
        if not self._enabled:
            return 0
        step_deg = self._step_provider()
        if step_deg != self._detector.step_deg:
            # 設定が変わったら、前の角度で溜めた端数は捨てる
            self._detector.step_deg = step_deg
            self._detector.reset()
        steps = self._detector.update(x, y)
        if steps == 0:
            return 0
        self._total += steps
        now = self._clock()
        clicked = not self._scheduled and now - self._last_click >= MIN_CLICK_INTERVAL_S
        if clicked:
            self._last_click = now
            self._send(*CLICK_RUMBLE)
        slot = "cw" if steps > 0 else "ccw"
        keys = self._keys_provider(slot)
        if slot != self._pending_slot:
            self._pending_slot = slot
            self._pending_count = 0  # 逆に回したら、前の向きの残りは送らない
        if keys:
            self._pending_count = min(self._pending_count + abs(steps), MAX_PENDING_SENDS)
        message = f"ダイヤル {steps:+d} (合計 {self._total:+d})"
        message += f" → {' + '.join(keys)}" if keys else " (未割り当て)"
        message += "" if clicked else " 振動省略"
        input_log.add("dial", message)
        logger.info(message)
        return steps

    def click(self) -> None:
        """ボタン操作用に、目盛りと同じ「カチッ」を1回鳴らす(モードのON/OFFに関係なく使える)。"""
        now = self._clock()
        # 切り替えの振動パターン中は重ねない。境目で細かく往復しても連続振動にしない。
        if not self._scheduled and now - self._last_click >= MIN_CLICK_INTERVAL_S:
            self._last_click = now
            self._send(*CLICK_RUMBLE)

    def success(self) -> None:
        """入力が確定して実行できたことを知らせる(カチッより強く長い1回)。"""
        self._send(*SUCCESS_RUMBLE)

    def tick(self) -> None:
        """入力監視ループから毎周期呼び、予定時刻になった振動と、送信待ちのキーを送る。"""
        while self._scheduled and self._scheduled[0][0] <= self._clock():
            _due, low, high, duration_ms = self._scheduled.pop(0)
            self._send(low, high, duration_ms)
        if self._pending_count > 0:
            self._pending_count -= 1
            try:
                self._send_keys(self._keys_provider(self._pending_slot))
            except Exception:
                # ここで例外を出すと入力監視ループごと止まるので、記録して続ける
                logger.exception("ダイヤルのキー送信に失敗しました")

    def _send(self, low: float, high: float, duration_ms: int) -> None:
        if self._haptic is not None and not self._haptic(low, high, duration_ms):
            logger.warning("振動の指令に失敗しました")
