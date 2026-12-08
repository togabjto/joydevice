"""ボタンを押したときの振動ON/OFFを、実機とキー送信なしで確認する。"""
import json
import tempfile
import unittest
from pathlib import Path

from core.action_dispatcher import ActionDispatcher
from core.config_manager import ConfigManager


class FakeExecutor:
    def execute(self, keys, delay=0):
        pass

    def paste_text(self, text, delay=0):
        pass


class ButtonRumbleTest(unittest.TestCase):
    def _press(self, button: str, buttons: dict) -> list:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"buttons": buttons}), encoding="utf-8")
            dispatcher = ActionDispatcher(ConfigManager(path), executor=FakeExecutor())
            sent = []
            dispatcher.dial.set_haptic(lambda *a: sent.append(a) or True)
            dispatcher.handle_event("button_down", {"name": button})
            dispatcher.handle_event("button_up", {"name": button})
            return sent

    def test_enabled_button_vibrates_once(self):
        for button in ("L", "ZL"):
            self.assertEqual(len(self._press(button, {button: {"rumble": True}})), 1)

    def test_disabled_by_default(self):
        self.assertEqual(self._press("L", {"L": {"keys": ["a"]}}), [])

    def test_dial_toggle_keeps_its_own_pattern(self):
        sent = self._press("minus", {"minus": {"rumble": True}})
        self.assertEqual([s[2] for s in sent], [60])  # ONパターンの1回目だけ


if __name__ == "__main__":
    unittest.main()
