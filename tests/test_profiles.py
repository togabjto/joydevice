"""アプリごとの上書きを、実機とキー送信なしで確認する。"""
import json
import tempfile
import unittest
from pathlib import Path

from core.action_dispatcher import ActionDispatcher
from core.config_manager import ConfigManager
from tests.test_button_rumble import FakeExecutor
from web.server import _validate_settings

SETTINGS = {
    "buttons": {"L": {"keys": ["a"]}, "SL": {"keys": ["b"]}},
    "profiles": {
        "Preview": {
            "buttons": {"L": {"keys": ["x"]}, "minus": {"keys": ["y"]}, "SL": {"keys": [], "text": ""}},
        }
    },
}


class RecordingExecutor(FakeExecutor):
    def __init__(self):
        self.keys = []

    def execute(self, keys, delay=0):
        self.keys.append(keys)


class ProfileTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "settings.json"
        path.write_text(json.dumps(SETTINGS), encoding="utf-8")
        self.config = ConfigManager(path)
        self.app = "Preview"
        self.executor = RecordingExecutor()
        self.dispatcher = ActionDispatcher(self.config, executor=self.executor, app_provider=lambda: self.app)

    def _press(self, button):
        self.dispatcher.handle_event("button_down", {"name": button})

    def test_override_applies_only_to_that_app(self):
        self._press("L")
        self.app = "Finder"
        self._press("L")
        self.assertEqual(self.executor.keys, [["x"], ["a"]])

    def test_unset_slot_falls_back_to_common(self):
        self._press("SL")
        self.assertEqual(self.executor.keys, [["b"]])

    def test_mode_button_is_not_overridden(self):
        self.assertEqual(self.config.get_action("buttons", "minus", app="Preview")["mode"], "dial_toggle")
        self._press("minus")
        self.assertTrue(self.dispatcher.dial.enabled)
        self.assertEqual(self.executor.keys, [])

    def test_web_validation_keeps_profiles(self):
        cleaned, error = _validate_settings(self.config.get_settings())
        self.assertIsNone(error)
        self.assertEqual(cleaned["profiles"], self.config.get_settings()["profiles"])


if __name__ == "__main__":
    unittest.main()
