"""ZL+スティックの振動(段差と成功)を、実機とキー送信なしで確認する。"""
import json
import math
import tempfile
import unittest
from pathlib import Path

from core.action_dispatcher import ActionDispatcher
from core.config_manager import ConfigManager
from core.dial_controller import CLICK_RUMBLE, SUCCESS_RUMBLE, DialController
from tests.test_button_rumble import FakeExecutor


def stick(deg: float, magnitude: float = 1.0) -> dict:
    rad = math.radians(deg)
    return {"x": -magnitude * math.cos(rad), "y": magnitude * math.sin(rad)}


class RingRumbleTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "settings.json"
        path.write_text(json.dumps({"ring_mode": 8, "oshi_ring": {"up": {"keys": ["a"]}}}), encoding="utf-8")
        self.dispatcher = ActionDispatcher(ConfigManager(path), executor=FakeExecutor())
        self.now = 0.0
        self.sent = []
        self.dispatcher.dial = DialController(lambda *a: self.sent.append(a) or True, clock=lambda: self.now)
        self.dispatcher.handle_event("button_down", {"name": "ZL"})

    def _move(self, data: dict):
        self.now += 0.1
        self.dispatcher.handle_event("stick_move", data)

    def test_threshold_and_boundary_click_then_success(self):
        self._move({"x": 0.0, "y": 0.0})
        self._move(stick(45))  # 閾値を超える(右上)
        self._move(stick(50))  # 同じ方向内は鳴らない
        self._move(stick(90))  # 境界を越える(上)
        self.assertEqual(self.sent, [CLICK_RUMBLE] * 2)
        self._move({"x": 0.0, "y": 0.0})  # 中央に戻して確定
        self.assertEqual(self.sent, [CLICK_RUMBLE] * 2 + [SUCCESS_RUMBLE])

    def test_unassigned_direction_has_no_success(self):
        self._move(stick(0))
        self._move({"x": 0.0, "y": 0.0})
        self.assertEqual(self.sent, [CLICK_RUMBLE])


if __name__ == "__main__":
    unittest.main()
