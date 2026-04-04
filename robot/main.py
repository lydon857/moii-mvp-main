#!/usr/bin/env python3
"""
Moii 桌面语音机器人 — 主程序

Mac 模拟模式：按回车唤醒 → 麦克风录音 → FunASR 识别 → Dify 对话 → TTS 播报

用法：
    cd robot/
    pip install -r requirements.txt
    export DIFY_API_KEY=app-xxx        # 可选，不设则使用模拟回复
    python main.py
"""

import sys
import os
import time

# 确保能 import 同目录模块
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
import led_controller as led
import display
from audio_capture import capture_until_silence
from stt_client import recognize
from chat_client import ChatSession
from tts_client import speak

# 全局会话
session = ChatSession()


def print_banner():
    print()
    print("=" * 56)
    print("  🐙 Moii 桌面语音机器人 — Mac 模拟模式")
    print("=" * 56)
    print(f"  STT:  {config.STT_MODE} (FunASR)")
    print(f"  TTS:  {config.TTS_MODE}")
    print(f"  Dify: {config.DIFY_API_URL}")
    print(f"  Key:  {'已设置' if config.DIFY_API_KEY else '未设置(模拟回复)'}")
    print("=" * 56)
    print()
    print("  按回车唤醒，说话后自动识别。输入 q 退出。")
    print()


def run_one_turn():
    """执行一轮对话：唤醒 → 录音 → STT → Chat → TTS"""

    # 1. 录音
    led.set_state("listening")
    print()
    audio, duration = capture_until_silence(
        on_silence_detected=lambda: print("\n    🔇 检测到静音，停止录音"),
    )

    if audio is None or duration < 0.3:
        print("    ⚠️  录音太短，跳过")
        led.set_state("idle")
        return

    print(f"    📊 录音 {duration:.1f} 秒")

    # 2. 语音识别
    led.set_state("thinking")
    display.show_face("thinking")
    print(" 识别中...")

    start = time.time()
    text = recognize(audio)
    stt_time = time.time() - start

    if not text:
        print("    ⚠️  未识别到有效语音")
        led.set_state("idle")
        return

    print(f"    📝 识别结果: 「{text}」 ({stt_time:.1f}s)")

    # 3. 调用 Dify
    print("    💬 请求 AI 回复...")
    start = time.time()
    reply = session.send(text)
    chat_time = time.time() - start

    print(f"    🤖 AI 回复 ({chat_time:.1f}s):")
    display.show_text(reply)

    # 4. TTS 播报
    led.set_state("speaking")
    display.show_face("speaking")
    print(" 播报中...")

    start = time.time()
    wav_path = speak(reply)
    tts_time = time.time() - start

    if wav_path:
        from audio_player import play_file
        play_file(wav_path)
        os.unlink(wav_path)

    print(f"    ⏱️  总耗时: STT {stt_time:.1f}s + Chat {chat_time:.1f}s + TTS {tts_time:.1f}s")
    led.set_state("idle")


def main():
    print_banner()

    led.set_state("idle")

    while True:
        try:
            user_input = input("\n  ⏎ 按回车开始说话 (q=退出, r=重置会话) > ")
        except (EOFError, KeyboardInterrupt):
            break

        if user_input.strip().lower() == "q":
            break
        elif user_input.strip().lower() == "r":
            session.reset()
            print("    🔄 会话已重置")
            continue

        try:
            run_one_turn()
        except KeyboardInterrupt:
            print("\n    ⏹️  中断当前轮次")
            led.set_state("idle")
        except Exception as e:
            print(f"\n    ❌ 错误: {e}")
            led.set_state("error")

    led.off()
    print("\n  👋 再见！\n")


if __name__ == "__main__":
    main()
