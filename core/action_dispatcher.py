"""
アクション実行モジュール (Action Dispatcher)

joycon_listener が発する正規化イベント(button_down/up, stick_move)を受け取り、
ConfigManager が保持する設定(settings.json)と突き合わせて、対応するショートカット
コマンドを shortcut_executor 経由で実行する。

「オキニリング」機能は oshi_ring.OshiRingState に状態管理を委譲し、
このクラスは「どのボタン/方向にどのアクションを結びつけるか」だけを担当する。
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from bridge.rumble_patterns import RECONNECT_COMMAND, send_to_daemon

from core import active_app, device_status, input_log
from core.config_manager import (
    DIAL_TOGGLE_SLOT,
    DISPLAY_NAMES,
    MODE_CURSOR_TOGGLE,
    MODE_DIAL_TOGGLE,
    ConfigManager,
)
from core.cursor_mover import CursorMover
from core.dial_controller import DialController
from core.oshi_ring import OshiRingState
from core.shortcut_executor import ShortcutExecutor

logger = logging.getLogger(__name__)

# ZL自体はオキニリングのトリガーとして特別扱いするため、
# 単純な「押したら即発火」ボタンの対象から除外する。
_RING_TRIGGER_BUTTON = "ZL"
_DIAL_KEY_DELAY = 0.005
# スティック選択は反応の速さを優先して、ボタン操作(executorの初期値)より短くする
_RING_KEY_DELAY = 0.005


class ActionDispatcher:
    def __init__(
        self,
        config_manager: ConfigManager,
        deadzone: float = 0.5,
        executor: ShortcutExecutor | None = None,
        app_provider: Callable[[], str | None] = active_app.frontmost_app,
    ) -> None:
        self._config = config_manager
        self._app_provider = app_provider
        self._executor = executor or ShortcutExecutor()
        self._cursor = CursorMover(deadzone=deadzone)
        self._last_stick = (0.0, 0.0)
        self.dial = DialController(
            step_provider=config_manager.get_dial_step_deg,
            keys_provider=lambda slot: self._resolve("dial_actions", slot).get("keys") or [],
            # 連続で送るので、ボタン操作より短い間隔にして入力監視を止める時間を抑える
            send_keys=lambda keys: self._executor.execute(keys, delay=_DIAL_KEY_DELAY),
        )
        self._ring = OshiRingState(
            on_ring_action=self._fire_ring_action,
            on_zl_tap=self._fire_zl_tap,
            deadzone=deadzone,
            ring_mode_provider=self._config.get_ring_mode,
            on_direction_enter=lambda direction: self.dial.click(),
        )

    def handle_event(self, name: str, data: dict[str, Any]) -> None:
        # Web UIでの変更をポーリングなしで反映するため、イベントの度に軽量チェックする。
        self._config.reload()
        # 切り替えボタンの設定を変えられたら、抜けられなくならないようにダイヤルモードを終了する
        if self.dial.enabled and self._config.get_action("buttons", DIAL_TOGGLE_SLOT).get("mode") != MODE_DIAL_TOGGLE:
            self.dial.toggle()

        if name in ("button_down", "button_up"):
            state = "押した" if name == "button_down" else "離した"
            input_log.add("button", f"{DISPLAY_NAMES.get(data['name'], data['name'])} を{state}")
        elif name == "stick_move":
            input_log.update_stick(data["x"], data["y"])
        elif name == "device_status":
            input_log.add("device", data.get("message", ""))

        if name == "button_down":
            button = data["name"]
            action = self._config.get_action("buttons", button)
            # ダイヤル切り替えは専用の振動パターンがあるので、カチッは重ねない。
            # キー送信には時間がかかるため、先に振動させる。
            if action.get("rumble") and action.get("mode") != MODE_DIAL_TOGGLE:
                self.dial.click()
            if button == _RING_TRIGGER_BUTTON:
                self._ring.on_zl_down()
                self.dial.reset()  # リング操作中の動きは回転として数えない
                self._cursor.set_stick(0.0, 0.0)  # リング操作中はカーソルを止める
            else:
                self._fire_button_action(button)
        elif name == "button_up":
            if data["name"] == _RING_TRIGGER_BUTTON:
                self._ring.on_zl_up()
                # 倒したままZLを離しても勝手に動き出さないよう、次のスティック操作まで止めておく
                self._cursor.set_stick(0.0, 0.0)
        elif name == "stick_move":
            self._last_stick = (data["x"], data["y"])
            self._ring.on_stick_move(data["x"], data["y"])
            if not self._ring.is_active:
                if self.dial.enabled:
                    self.dial.on_stick_move(*self._last_stick)
                else:
                    self._cursor.set_stick(*self._last_stick)
        elif name == "device_status":
            self.dial.reset()
            device_status.update_connection(bool(data.get("connected")), data.get("message", ""))
            if data.get("connected"):
                # 接続直後は一時的なエラーが出やすいので、少し待ってから振動デーモンに掴み直させる
                threading.Timer(1.0, send_to_daemon, args=(RECONNECT_COMMAND,)).start()
            logger.info(data.get("message", ""))

    def _resolve(self, section: str, slot: str) -> dict[str, Any]:
        """手前のアプリに応じたアクションを返す。プロファイルが無ければアプリは調べない。"""
        app = self._app_provider() if self._config.has_profiles() else None
        return self._config.get_action(section, slot, app=app)

    def _fire_button_action(self, slot: str) -> None:
        action = self._resolve("buttons", slot)
        # カーソル移動とダイヤルはどちらもスティックを使うので、同時にはONにしない
        if action.get("mode") == MODE_DIAL_TOGGLE:
            if self.dial.toggle() and self._cursor.enabled:
                self._cursor.toggle()
            self._cursor.set_stick(0.0, 0.0)
            return
        if action.get("mode") == MODE_CURSOR_TOGGLE:
            if not self._cursor.enabled and self.dial.enabled:
                self.dial.toggle()
            enabled = self._cursor.toggle()
            input_log.add("action", f"実行: カーソル移動モード {'ON' if enabled else 'OFF'}")
            return
        self._run(action, context=f"button:{slot}")

    def _fire_zl_tap(self) -> None:
        action = self._resolve("buttons", _RING_TRIGGER_BUTTON)
        self._run(action, context="button:ZL(tap)")

    def _fire_ring_action(self, direction: str) -> None:
        action = self._resolve("oshi_ring", direction)
        self._run(action, context=f"oshi_ring:{direction}", delay=_RING_KEY_DELAY)
        # 未設定の方向では「成功」を返さない。実行中は入力監視が止まり振動が伸びるので、実行後に送る。
        if action.get("text") or action.get("keys"):
            self.dial.success()

    def _run(self, action: dict[str, Any], context: str, delay: float | None = None) -> None:
        # delay を指定しないときは executor の初期値を使う
        timing = {} if delay is None else {"delay": delay}
        if action.get("app"):
            context = f"[{action['app']}] {context}"
        text = action.get("text") or ""
        if text:
            logger.debug("実行: %s -> テキスト貼り付け (%s)", context, action.get("label", ""))
            # 貼り付ける本文はログに残さない
            input_log.add("action", f"実行: {context} → テキスト貼り付け")
            self._executor.paste_text(text, **timing)
            return

        keys = action.get("keys") or []
        if not keys:
            input_log.add("action", f"{context} は未設定")
            return
        input_log.add("action", f"実行: {context} → {' + '.join(keys)}")
        logger.debug("実行: %s -> %s (%s)", context, keys, action.get("label", ""))
        self._executor.execute(keys, **timing)
