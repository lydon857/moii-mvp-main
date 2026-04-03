"""文本转语音客户端 — 支持 macOS say / ChatTTS 服务"""

import subprocess
import tempfile
import os
import requests
import numpy as np
import soundfile as sf

from config import TTS_MODE, CHATTTS_URL, SAMPLE_RATE


def speak(text: str) -> str | None:
    """
    文本转语音。
    返回生成的 wav 文件路径（ChatTTS 模式），或 None（macOS say 直接播放）。
    """
    if TTS_MODE == "macos":
        return _speak_macos(text)
    else:
        return _speak_chattts(text)


def _speak_macos(text: str) -> None:
    """用 macOS 内置 say 命令直接播放（开发用）"""
    # 使用中文语音（如果系统有的话）
    # say -v ? 可以列出所有可用语音
    try:
        # 先试中文语音
        subprocess.run(
            ["say", "-v", "Tingting", "-r", "200", text],
            check=True,
            capture_output=True,
        )
    except subprocess.CalledProcessError:
        # 回退到默认语音
        subprocess.run(["say", text], check=True, capture_output=True)
    return None


def _speak_chattts(text: str) -> str:
    """调用 ChatTTS HTTP 服务，返回 wav 文件路径"""
    try:
        resp = requests.post(CHATTTS_URL, json={
            "text": text,
            "voice": "default",
        }, timeout=30)
        resp.raise_for_status()

        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.write(resp.content)
        tmp.close()
        return tmp.name
    except requests.RequestException as e:
        print(f"    ⚠️  ChatTTS 服务不可用，回退到 macOS say: {e}")
        _speak_macos(text)
        return None
