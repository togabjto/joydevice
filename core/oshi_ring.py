"""
「オキニリング」機能の状態管理。

ZLボタンがホールドされている間だけ、Lスティックを倒した8方向を判定し、
方向ごとに独立したアクションを発火させる。

挙動:
- ZLを押している間にスティックを倒しても、その場では発火しない。
  スティックを中央に戻す（またはZLを離す）と、直前まで倒していた方向のアクションが1回発火する
  （倒す方向を切り替えても、最後に倒していた方向だけが対象になる）。
- ZLを押してから、一度もリングの方向を発火させずにZLを離した場合は「タップ」とみなし、
  通常のZL単体アクション（ZLボタン自体に割り当てたショートカット）を発火する。
  リングを1回でも使った場合は、離したときの誤爆を防ぐためZL単体アクションは発火しない。
"""
from __future__ import annotations

import math
from collections.abc import Callable

# 8方向の名前。config_manager.RING_DIRECTIONS と対応させること。
_DIRECTIONS = [
    "right", "up_right", "up", "up_left",
    "left", "down_left", "down", "down_right",
]


# 4方向モードの名前(角度0度=右から反時計回りに90度刻み)
_DIRECTIONS_4 = ["right", "up", "left", "down"]


def angle_to_direction(x: float, y: float, ring_mode: int = 8) -> str | None:
    """スティック座標(x: 右+, y: 上+)を8方向(または4方向)名に変換する。原点付近はNoneを返す。"""
    if x == 0 and y == 0:
        return None
    # このJoy-Con(L)は生のx軸が物理的な左右と逆向きのため-xで補正する。
    angle = math.degrees(math.atan2(y, -x)) % 360
    if ring_mode == 4:
        # 上下左右それぞれ90度の扇形。斜めに倒しても必ずどれかの方向に振り分けられる
        return _DIRECTIONS_4[int((angle + 45) / 90) % 4]
    # 各45度の範囲を正確に判定（round()の偶数丸めの問題を回避）
    index = int((angle + 22.5) / 45) % 8
    return _DIRECTIONS[index]


class OshiRingState:
    def __init__(
        self,
        on_ring_action: Callable[[str], None],
        on_zl_tap: Callable[[], None],
        deadzone: float = 0.5,
        ring_mode_provider: Callable[[], int] | None = None,
        on_direction_enter: Callable[[str], None] | None = None,
    ) -> None:
        self._on_direction_enter = on_direction_enter
        self._ring_mode_provider = ring_mode_provider or (lambda: 8)
        self._on_ring_action = on_ring_action
        self._on_zl_tap = on_zl_tap
        self._deadzone = deadzone
        self._active = False
        self._ring_used = False
        self._current_direction: str | None = None

    @property
    def is_active(self) -> bool:
        return self._active

    def on_zl_down(self) -> None:
        self._active = True
        self._ring_used = False
        self._current_direction = None

    def on_zl_up(self) -> None:
        if self._active:
            if self._current_direction is not None:
                self._ring_used = True
                self._on_ring_action(self._current_direction)
            elif not self._ring_used:
                self._on_zl_tap()
        self._active = False
        self._current_direction = None

    def on_stick_move(self, x: float, y: float) -> None:
        if not self._active:
            return

        magnitude = math.hypot(x, y)
        direction = angle_to_direction(x, y, self._ring_mode_provider()) if magnitude >= self._deadzone else None

        if direction == self._current_direction:
            return

        previous_direction = self._current_direction
        self._current_direction = direction
        # 閾値を超えて方向が決まった瞬間と、隣の方向へ境界を越えた瞬間を知らせる
        if direction is not None and self._on_direction_enter is not None:
            self._on_direction_enter(direction)
        if direction is None and previous_direction is not None:
            self._ring_used = True
            self._on_ring_action(previous_direction)
