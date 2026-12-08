"""
Web UI設定プログラム (Config Server & UI)

ブラウザからJoy-Con(L)の各ボタン・オキニリング(ZL+スティック8方向)に
割り当てるショートカットを設定するためのFlaskサーバー。

設定は core.config_manager 経由で config/settings.json に保存され、
実行中の main.py (ActionDispatcher) はファイルの更新を検知して自動的に再読込する。
"""
from __future__ import annotations

import json
import logging
import socket

from flask import Flask, jsonify, render_template, request

from bridge.rumble_patterns import SOCKET_PATH, STATUS_COMMAND
from core import active_app, device_status, input_log
from core.config_manager import (
    BUTTON_SLOTS,
    DEFAULT_DIAL_STEP_DEG,
    DIAL_STEP_DEG_MAX,
    DIAL_STEP_DEG_MIN,
    DIAL_SLOTS,
    is_valid_dial_step,
    MAX_APP_NAME_LENGTH,
    MAX_PROFILES,
    normalize_profiles,
    DEFAULT_RING_MODE,
    RING_MODES,
    DISPLAY_NAMES,
    MODE_SLOTS,
    RING_DIRECTIONS,
    ConfigManager,
)

logger = logging.getLogger(__name__)

MAX_KEYS_PER_ACTION = 5
MAX_TEXT_LENGTH = 2000


def _validate_settings(payload: dict) -> tuple[dict | None, str | None]:
    if not isinstance(payload, dict):
        return None, "設定データはオブジェクトである必要があります"

    ring_mode = payload.get("ring_mode", DEFAULT_RING_MODE)
    if ring_mode not in RING_MODES or isinstance(ring_mode, bool):
        return None, f"'ring_mode' は {list(RING_MODES)} のいずれかである必要があります"

    dial = payload.get("dial", {})
    if not isinstance(dial, dict):
        return None, "'dial' はオブジェクトである必要があります"
    step_deg = dial.get("step_deg", DEFAULT_DIAL_STEP_DEG)
    if not is_valid_dial_step(step_deg):
        return None, f"'dial.step_deg' は {DIAL_STEP_DEG_MIN}〜{DIAL_STEP_DEG_MAX} の整数である必要があります"

    cleaned = {"buttons": {}, "oshi_ring": {}, "dial_actions": {}, "ring_mode": ring_mode, "dial": {"step_deg": step_deg}}
    sections = {"buttons": BUTTON_SLOTS, "oshi_ring": RING_DIRECTIONS, "dial_actions": DIAL_SLOTS}

    for section, valid_slots in sections.items():
        raw_section = payload.get(section, {})
        if not isinstance(raw_section, dict):
            return None, f"'{section}' はオブジェクトである必要があります"

        for slot in valid_slots:
            action = raw_section.get(slot, {})
            if not isinstance(action, dict):
                return None, f"'{section}.{slot}' はオブジェクトである必要があります"

            label = action.get("label", "")
            keys = action.get("keys", [])
            text = action.get("text", "")
            if not isinstance(label, str):
                return None, f"'{section}.{slot}.label' は文字列である必要があります"
            if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
                return None, f"'{section}.{slot}.keys' は文字列の配列である必要があります"
            if len(keys) > MAX_KEYS_PER_ACTION:
                return None, f"'{section}.{slot}.keys' は最大{MAX_KEYS_PER_ACTION}個までです"
            if not isinstance(text, str):
                return None, f"'{section}.{slot}.text' は文字列である必要があります"
            if len(text) > MAX_TEXT_LENGTH:
                return None, f"'{section}.{slot}.text' は最大{MAX_TEXT_LENGTH}文字までです"

            cleaned[section][slot] = {"label": label[:100], "keys": keys, "text": text}
            if section == "buttons":
                rumble = action.get("rumble", False)
                if not isinstance(rumble, bool):
                    return None, f"'{section}.{slot}.rumble' は true/false である必要があります"
                cleaned[section][slot]["rumble"] = rumble
            if section == "buttons" and slot in MODE_SLOTS:
                mode = action.get("mode", MODE_SLOTS[slot][0])
                if mode not in MODE_SLOTS[slot]:
                    return None, f"'{section}.{slot}.mode' は {list(MODE_SLOTS[slot])} のいずれかである必要があります"
                cleaned[section][slot]["mode"] = mode

    profiles = payload.get("profiles", {})
    if not isinstance(profiles, dict) or len(profiles) > MAX_PROFILES:
        return None, f"'profiles' は最大{MAX_PROFILES}件のオブジェクトである必要があります"
    for app, profile in profiles.items():
        if not app or len(app) > MAX_APP_NAME_LENGTH or not isinstance(profile, dict):
            return None, f"アプリ名は1〜{MAX_APP_NAME_LENGTH}文字である必要があります"
        for section, actions in profile.items():
            if not isinstance(actions, dict):
                return None, f"'profiles.{app}.{section}' はオブジェクトである必要があります"
            for slot, action in actions.items():
                if not isinstance(action, dict):
                    return None, f"'profiles.{app}.{section}.{slot}' はオブジェクトである必要があります"
                if len(action.get("keys") or []) > MAX_KEYS_PER_ACTION:
                    return None, f"キーは最大{MAX_KEYS_PER_ACTION}個までです"
                if len(str(action.get("text", ""))) > MAX_TEXT_LENGTH:
                    return None, f"テキストは最大{MAX_TEXT_LENGTH}文字までです"
    cleaned["profiles"] = normalize_profiles(profiles)

    return cleaned, None


def _query_rumble_status() -> dict:
    """振動デーモンに状態を問い合わせ、振動できるかを分類して返す。

    state: ready(振動できる) / failed(掴んでいるが指令が通らない) / no_handle(Joy-Conを掴めていない) /
           no_daemon(デーモン未起動。初回の振動は自動起動のぶん遅れるが、振動自体はできる) /
           busy(振動中で応答待ちのため判定を見送り)
    """
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.5)
            sock.connect(str(SOCKET_PATH))
            sock.sendall(STATUS_COMMAND.encode("utf-8"))
            raw = sock.recv(1024)
    except socket.timeout:
        return {"state": "busy"}
    except OSError:
        return {"state": "no_daemon"}

    try:
        info = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {"state": "no_daemon"}
    if not info.get("joystick"):
        return {"state": "no_handle"}
    if not info.get("probe_ok") or info.get("last_ok") is False:
        return {"state": "failed"}
    return {"state": "ready"}


def create_app() -> Flask:
    app = Flask(__name__)
    config_manager = ConfigManager()

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            button_slots=BUTTON_SLOTS,
            ring_directions=RING_DIRECTIONS,
            display_names=DISPLAY_NAMES,
        )

    @app.get("/api/schema")
    def get_schema():
        return jsonify(
            {
                "button_slots": BUTTON_SLOTS,
                "ring_directions": RING_DIRECTIONS,
                "display_names": DISPLAY_NAMES,
                "mode_slots": {slot: list(modes) for slot, modes in MODE_SLOTS.items()},
            }
        )

    @app.get("/api/status")
    def get_status():
        status = device_status.snapshot()
        # 振動の可否は、Joy-Conが接続中のときだけ調べる
        if status["monitoring"] and status["connected"]:
            status["rumble"] = _query_rumble_status()
        return jsonify(status)

    @app.get("/api/log")
    def get_log():
        return jsonify(input_log.snapshot(request.args.get("after", 0, type=int)))

    @app.get("/api/apps")
    def get_apps():
        return jsonify({"apps": active_app.list_apps()})

    @app.get("/api/config")
    def get_config():
        config_manager.reload()
        return jsonify(config_manager.get_settings())

    @app.post("/api/config")
    def post_config():
        payload = request.get_json(silent=True)
        cleaned, error = _validate_settings(payload or {})
        if error:
            return jsonify({"ok": False, "error": error}), 400

        config_manager.save_settings(cleaned)
        logger.info("設定を保存しました")
        return jsonify({"ok": True, "settings": cleaned})

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    create_app().run(host="127.0.0.1", port=5001, debug=True)
