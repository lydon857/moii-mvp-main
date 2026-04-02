"""QQ 机器人适配层配置"""

import os

# ── go-cqhttp ────────────────────────────────────────
CQHTTP_API = os.getenv("CQHTTP_API", "http://localhost:5700")
CQHTTP_TOKEN = os.getenv("CQHTTP_TOKEN", "")  # go-cqhttp access_token

# ── 后端模式 ─────────────────────────────────────────
# "dify" = 调 Dify Chatflow（生产）
# "agent" = 调 agent-shopkeeper（本地测试，不需要 Dify）
BACKEND_MODE = os.getenv("BACKEND_MODE", "agent")

# ── Dify ─────────────────────────────────────────────
DIFY_API_URL = os.getenv("DIFY_API_URL", "http://localhost/v1/chat-messages")
DIFY_API_KEY = os.getenv("DIFY_API_KEY", "app-xxxxxxxxxxxxxxxxxxxx")

# ── Agent (本地模式) ─────────────────────────────────
AGENT_API_URL = os.getenv("AGENT_API_URL", "http://localhost:8005")

# ── QQ Bot ───────────────────────────────────────────
BOT_QQ_ID = os.getenv("BOT_QQ_ID", "3889000000")  # 机器人 QQ 号
BOT_NAME = os.getenv("BOT_NAME", "小助手")  # 触发名称
ALLOWED_GROUPS = os.getenv("ALLOWED_GROUPS", "")  # 逗号分隔的群号，空=全部允许

# ── 会话 ─────────────────────────────────────────────
SESSION_TIMEOUT = int(os.getenv("SESSION_TIMEOUT", "1800"))  # 30 分钟无活动清除会话

# ── 服务 ─────────────────────────────────────────────
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8006"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3001,http://localhost").split(",")

# ── 管理 API 鉴权 ──────────────────────────────────
ADMIN_TOKEN = os.getenv("QQ_ADAPTER_ADMIN_TOKEN", "")
