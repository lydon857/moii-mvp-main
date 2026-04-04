"""MOII 桌面语音机器人 — 配置"""

import os

# ===== Dify API =====
DIFY_API_URL = os.environ.get("DIFY_API_URL", "http://localhost/v1/chat-messages")
DIFY_API_KEY = os.environ.get("DIFY_API_KEY", "")

# ===== FunASR =====
# "local" = 本地加载模型（Mac 开发用）
# "websocket" = 连接 funasr-runtime 服务（生产部署用）
STT_MODE = os.environ.get("STT_MODE", "local")
FUNASR_WS_URL = os.environ.get("FUNASR_WS_URL", "ws://localhost:10095")

# ===== TTS =====
# "macos" = macOS say 命令（开发用）
# "chattts" = ChatTTS HTTP 服务（生产用）
TTS_MODE = os.environ.get("TTS_MODE", "macos")
CHATTTS_URL = os.environ.get("CHATTTS_URL", "http://localhost:9966/tts")

# ===== 音频参数 =====
SAMPLE_RATE = 16000
CHANNELS = 1
VAD_SILENCE_THRESHOLD = 1.5  # 静音多少秒判定说话结束
VAD_ENERGY_THRESHOLD = 0.02  # 音量阈值（低于此视为静音）

# ===== 唤醒 =====
# "keyboard" = 按回车唤醒（Mac 开发用）
# "wake_word" = 语音唤醒词（树莓派用）
WAKE_MODE = os.environ.get("WAKE_MODE", "keyboard")

# ===== 用户标识 =====
ROBOT_USER_ID = os.environ.get("ROBOT_USER_ID", "robot-desk-01")
