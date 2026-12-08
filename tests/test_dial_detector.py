"""実機なしでダイヤルの回転検出と振動の間引きを確認する。

実行: python3 -m unittest discover -s tests -t .
"""
import math
import unittest

from core.dial_controller import DialController
from core.dial_detector import DialDetector


def stick(deg: float, magnitude: float = 1.0) -> tuple[float, float]:
    """画面上の角度(右=0°, 上=90°)を、joycon_listenerの座標(xが左右逆)にする。"""
    rad = math.radians(deg)
    return -magnitude * math.cos(rad), magnitude * math.sin(rad)


def turn(detector, start: float, end: float, increment: float = 3.0) -> int:
    count = int(abs(end - start) / increment)
    sign = 1 if end > start else -1
    return sum(detector.update(*stick(start + sign * increment * i)) for i in range(count + 1))


class DialDetectorTest(unittest.TestCase):
    def test_clockwise_is_plus_and_counterclockwise_is_minus(self):
        self.assertEqual(turn(DialDetector(24), 90, -270), 15)
        self.assertEqual(turn(DialDetector(24), 90, 450), -15)

    def test_crossing_zero_degrees(self):
        self.assertEqual(turn(DialDetector(15), 30, -30), 4)

    def test_small_tilt_is_ignored(self):
        detector = DialDetector(15)
        self.assertEqual(sum(detector.update(*stick(d, 0.6)) for d in range(0, 360, 5)), 0)

    def test_jitter_does_not_fire_back_and_forth(self):
        detector = DialDetector(24)
        turn(detector, 90, 66)  # ちょうど1目盛り
        self.assertEqual(sum(detector.update(*stick(d)) for d in [68, 65, 69, 66] * 5), 0)

    def test_jump_across_center_is_ignored(self):
        detector = DialDetector(15)
        detector.update(*stick(0))
        self.assertEqual(detector.update(*stick(170)), 0)

    def test_releasing_resets_reference(self):
        detector = DialDetector(15)
        detector.update(*stick(90))
        detector.update(0.0, 0.0)
        self.assertEqual(detector.update(*stick(20)), 0)


class DialControllerTest(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.sent = []
        self.dial = DialController(lambda *a: self.sent.append(a) or True, clock=lambda: self.now)

    def _enter(self):
        self.dial.toggle()
        self.now = 1.0
        self.dial.tick()
        self.sent.clear()

    def test_enter_pattern_is_two_pulses_without_blocking(self):
        self.dial.toggle()
        self.assertEqual(len(self.sent), 1)
        self.now = 0.2
        self.dial.tick()
        self.assertEqual(len(self.sent), 2)

    def test_fast_rotation_skips_rumble_but_counts_steps(self):
        self._enter()
        self.dial.on_stick_move(*stick(90))
        steps = 0
        for i in range(1, 5):
            self.now += 0.01
            steps += self.dial.on_stick_move(*stick(90 - 24 * i))
        self.assertEqual(steps, 4)
        self.assertEqual(len(self.sent), 1)

    def test_step_angle_change_applies_immediately(self):
        step = [24]
        dial = DialController(clock=lambda: self.now, step_provider=lambda: step[0])
        dial.toggle()
        dial.on_stick_move(*stick(90))
        self.assertEqual(dial.on_stick_move(*stick(60)), 1)
        step[0] = 45
        dial.on_stick_move(*stick(60))  # 変更直後は基準を取り直す
        self.assertEqual(dial.on_stick_move(*stick(30)), 0)
        self.assertEqual(dial.on_stick_move(*stick(15)), 1)

    def _assigned(self):
        keys = []
        dial = DialController(
            clock=lambda: self.now,
            keys_provider=lambda slot: [slot],
            send_keys=keys.extend,
        )
        dial.toggle()
        dial.on_stick_move(*stick(90))
        return dial, keys

    def test_assigned_keys_are_sent_one_per_tick(self):
        dial, keys = self._assigned()
        dial.on_stick_move(*stick(42))  # 時計回りに2目盛り
        dial.tick()
        self.assertEqual(keys, ["cw"])
        dial.tick()
        dial.tick()
        self.assertEqual(keys, ["cw", "cw"])

    def test_reversing_discards_unsent_keys(self):
        dial, keys = self._assigned()
        dial.on_stick_move(*stick(18))  # 時計回りに3目盛り(未送信)
        dial.on_stick_move(*stick(42))  # 反時計回りに1目盛り
        for _ in range(5):
            dial.tick()
        self.assertEqual(keys, ["ccw"])

    def test_backlog_is_limited(self):
        dial, keys = self._assigned()
        for i in range(1, 13):
            dial.on_stick_move(*stick(90 - 24 * i))
        for _ in range(20):
            dial.tick()
        self.assertEqual(len(keys), 5)

    def test_disabled_mode_does_nothing(self):
        self.assertEqual(turn(DialDetector(24), 90, 66), 1)
        self.assertEqual(self.dial.on_stick_move(*stick(90)), 0)
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
