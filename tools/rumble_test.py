"""
ダイヤルモード用の振動実験ツール（段階0）

「カチッ」と感じる振動の長さ・種類と、連続で鳴らしても潰れない最短間隔を
実機で確かめる。main.py は止めてから実行すること（振動指令が混ざるのを防ぐ）。

使い方:
    python3 tools/rumble_test.py
    python3 tools/rumble_test.py --strength 0.5
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# pygame.event を使うための初期化でウィンドウが出ないようにする
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from core.config_manager import load_joycon_map  # noqa: E402

DURATIONS_MS = (10, 20, 30, 50)
INTERVALS_MS = (100, 70, 50, 40, 30, 20)
PULSE_COUNT = 10


def find_joystick(hint: str):
    # 別のコントローラーを震わせないよう、名前が一致するものだけを対象にする
    for i in range(pygame.joystick.get_count()):
        js = pygame.joystick.Joystick(i)
        if hint.lower() in js.get_name().lower():
            return js
    return None


def wait_ms(ms: float) -> None:
    """SDLは振動の停止や保留分の送信をイベント処理の中で行うため、待つ間も回し続ける。"""
    end = time.monotonic() + ms / 1000
    while True:
        pygame.event.pump()
        if time.monotonic() >= end:
            return
        time.sleep(0.001)


def burst(joystick, low: float, high: float, duration_ms: int, interval_ms: int, count: int) -> None:
    failed = 0
    slowest = 0.0
    for _ in range(count):
        start = time.monotonic()
        if not joystick.rumble(low, high, duration_ms):
            failed += 1
        elapsed = (time.monotonic() - start) * 1000
        slowest = max(slowest, elapsed)
        wait_ms(interval_ms - elapsed)
    wait_ms(200)
    print(f"    送信 {count}回 / 失敗 {failed}回 / rumble()の最長処理時間 {slowest:.1f}ms")


def pause(message: str) -> None:
    input(f"\n{message}  [Enterで実行] ")


def main() -> None:
    parser = argparse.ArgumentParser(description="Joy-Con振動の実験ツール")
    parser.add_argument("--strength", type=float, default=0.8, help="振動の強さ 0.0〜1.0")
    args = parser.parse_args()
    s = min(max(args.strength, 0.0), 1.0)

    pygame.init()
    joystick = find_joystick(load_joycon_map().get("device_name_hint", ""))
    if joystick is None:
        raise SystemExit("Joy-Con(L)が見つかりません。Bluetooth接続を確認してください。")
    print(f"対象: {joystick.get_name()} / 強さ {s}")

    kinds = {"A:低音のみ": (s, 0.0), "B:高音のみ": (0.0, s), "C:両方": (s, s)}

    print("\n=== テスト1: 種類と長さ（各3回、ゆっくり鳴らします） ===")
    for kind, (low, high) in kinds.items():
        for duration in DURATIONS_MS:
            pause(f"{kind} / {duration}ms")
            burst(joystick, low, high, duration, 500, 3)

    print("\n=== テスト2: 連続で鳴らす（何回に感じたか数えてください） ===")
    choice = input("テスト1で一番「カチッ」とした種類 (A/B/C) [C]: ").strip().upper() or "C"
    low, high = next((v for k, v in kinds.items() if k.startswith(choice)), (s, s))
    raw = input("一番「カチッ」とした長さms [20]: ").strip()
    duration = int(raw) if raw.isdigit() else 20

    for interval in INTERVALS_MS:
        # 間隔より長い振動は次の指令とつながるので、間隔の半分までに抑える
        used = min(duration, interval // 2)
        pause(f"間隔{interval}ms / 長さ{used}ms を{PULSE_COUNT}回")
        burst(joystick, low, high, used, interval, PULSE_COUNT)

    joystick.stop_rumble()
    print("\n終了です。次の3つを教えてください:")
    print("  1. 一番「カチッ」とした種類と長さ")
    print(f"  2. {PULSE_COUNT}回すべて別々に感じられた最短の間隔")
    print("  3. 振動の遅れが気になったかどうか")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\n中断しました。")
