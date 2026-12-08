"""
スティックを円状に回した量を「目盛り」に変換する。

ハードウェアや画面に依存しない計算だけを持つ(tests/test_dial_detector.py で確認できる)。
"""
from __future__ import annotations

import math

# 回転とみなし始める倒し量と、回転をやめたとみなす倒し量。
# 2段階にすることで、境目付近で開始と終了を繰り返さないようにする。
ENGAGE_MAGNITUDE = 0.7
RELEASE_MAGNITUDE = 0.5
# 1回の更新でこれ以上角度が飛んだら、中央を横切った等とみなして数えない
MAX_DELTA_DEG = 90.0


class DialDetector:
    def __init__(self, step_deg: float = 24.0) -> None:
        self.step_deg = step_deg
        self._last_angle: float | None = None
        self._accumulated = 0.0

    def reset(self) -> None:
        self._last_angle = None
        self._accumulated = 0.0

    def update(self, x: float, y: float) -> int:
        """joycon_listenerの座標を受け取り、進んだ目盛り数を返す(時計回りが+)。"""
        magnitude = math.hypot(x, y)
        threshold = ENGAGE_MAGNITUDE if self._last_angle is None else RELEASE_MAGNITUDE
        if magnitude < threshold:
            self.reset()
            return 0

        # このJoy-Con(L)は生のx軸が物理的な左右と逆向きのため-xで補正する(oshi_ringと同じ)
        angle = math.degrees(math.atan2(y, -x))
        previous, self._last_angle = self._last_angle, angle
        if previous is None:
            return 0  # 倒し始めは基準の角度を覚えるだけ

        # 差を -180〜180 に収めることで、0°/360°の境目をまたいでも正しい差になる。
        # atan2は反時計回りが+なので、時計回りを+にするため引く向きを逆にしている。
        delta = (previous - angle + 180.0) % 360.0 - 180.0
        if abs(delta) > MAX_DELTA_DEG:
            return 0

        self._accumulated += delta
        # 0に向かって切り捨てる。端数が残るので、境目の小さなブレでは往復して発火しない。
        # 1e-6は小数の計算誤差で目盛りが1つ遅れるのを防ぐための余裕。
        steps = int((self._accumulated + math.copysign(1e-6, self._accumulated)) / self.step_deg)
        self._accumulated -= steps * self.step_deg
        return steps
