"""店长 Agent 配置"""

import os

# ── LLM ──────────────────────────────────────────────
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
OLLAMA_TIMEOUT = int(os.getenv("OLLAMA_TIMEOUT", "120"))

# ── 下游服务 ─────────────────────────────────────────
BILLING_API = os.getenv("BILLING_API", "http://localhost:8001")
MAINTENANCE_API = os.getenv("MAINTENANCE_API", "http://localhost:8002")
MENU_API = os.getenv("MENU_API", "http://localhost:8003")
MEMORY_API = os.getenv("MEMORY_API", "http://localhost:8004")

# ── Agent ────────────────────────────────────────────
MAX_TOOL_ROUNDS = int(os.getenv("MAX_TOOL_ROUNDS", "5"))
MAX_HISTORY_TURNS = int(os.getenv("MAX_HISTORY_TURNS", "20"))

# ── 服务 ─────────────────────────────────────────────
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8005"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3001,http://localhost").split(",")
