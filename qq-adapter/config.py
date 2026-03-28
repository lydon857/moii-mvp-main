"""QQ 机器人适配层配置"""

import os

# ── go-cqhttp ────────────────────────────────────────
CQHTTP_API = os.getenv("CQHTTP_API", "http://localhost:5700")
CQHTTP_TOKEN = os.getenv("CQHTTP_TOKEN", "")  # go-cqhttp access_token

# ── Dify ─────────────────────────────────────────────
DIFY_API_URL = os.getenv("DIFY_API_URL", "http://localhost/v1/chat-messages")
DIFY_API_KEY = os.getenv("DIFY_API_KEY", "app-xxxxxxxxxxxxxxxxxxxx")

# ── QQ Bot ───────────────────────────────────────────
BOT_QQ_ID = os.getenv("BOT_QQ_ID", "3889000000")  # 机器人 QQ 号
BOT_NAME = os.getenv("BOT_NAME", "小助手")  # 触发名称
ALLOWED_GROUPS = os.getenv("ALLOWED_GROUPS", "")  # 逗号分隔的群号，空=全部允许

# ── 会话 ─────────────────────────────────────────────
SESSION_TIMEOUT = int(os.getenv("SESSION_TIMEOUT", "1800"))  # 30 分钟无活动清除会话

# ── 服务 ─────────────────────────────────────────────
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8006"))
