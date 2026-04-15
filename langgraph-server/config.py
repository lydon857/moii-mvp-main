"""
MOOI v8 — 集中配置，所有参数从环境变量读取
"""

import logging
import os

_logger = logging.getLogger(__name__)

# ── LLM（主: 本地 Ollama，备: DeepSeek 云端） ─────────────
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b-moii")
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.3"))
# 主提供方: ollama | deepseek;失败会自动 fallback 到另一方
LLM_PRIMARY = os.getenv("LLM_PRIMARY", "ollama").lower()
# 单次 LLM 请求超时(秒),超时触发熔断器失败计数
LLM_REQUEST_TIMEOUT = float(os.getenv("LLM_REQUEST_TIMEOUT", "5"))
# router/分类场景强制走本地 Ollama(降低云端成本)
ROUTER_USE_LOCAL = os.getenv("ROUTER_USE_LOCAL", "1") == "1"

# DeepSeek 云端兜底
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

# ── Dify RAG ────────────────────────────────────────────
DIFY_API_BASE = os.getenv("DIFY_API_BASE", "http://nginx/v1")
DIFY_DATASET_API_KEY = os.getenv("DIFY_DATASET_API_KEY", "")
if not DIFY_DATASET_API_KEY:
    _logger.warning("DIFY_DATASET_API_KEY 未设置，RAG 功能将不可用")
DIFY_GAME_KB_ID = os.getenv("DIFY_GAME_KB_ID", "")
if not DIFY_GAME_KB_ID:
    _logger.warning("DIFY_GAME_KB_ID 未设置，Game-RAG 知识库查询将不可用")
DIFY_FAQ_KB_ID = os.getenv("DIFY_FAQ_KB_ID", "")
if not DIFY_FAQ_KB_ID:
    _logger.warning("DIFY_FAQ_KB_ID 未设置，FAQ-RAG 知识库查询将不可用")
DIFY_RAG_TOP_K = int(os.getenv("DIFY_RAG_TOP_K", "5"))
DIFY_RAG_SCORE_THRESHOLD = float(os.getenv("DIFY_RAG_SCORE_THRESHOLD", "0.4"))

# ── Redis（意图关键词缓存） ─────────────────────────────
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "")
REDIS_INTENT_DB = int(os.getenv("REDIS_INTENT_DB", "2"))  # DB2 专用，不与 Dify(DB0)/Celery(DB1) 冲突

# ── Mock APIs ───────────────────────────────────────────
BILLING_API_URL = os.getenv("BILLING_API_URL", "http://mock-api-billing:8001")
MAINTENANCE_API_URL = os.getenv("MAINTENANCE_API_URL", "http://mock-api-maintenance:8002")
MENU_API_URL = os.getenv("MENU_API_URL", "http://mock-api-menu:8003")
MEMORY_API_URL = os.getenv("MEMORY_API_URL", "http://mock-api-memory:8004")
USER_API_URL = os.getenv("USER_API_URL", "http://mock-api-user:8005")

# ── PostgreSQL (状态持久化) ──────────────────────────────
DB_HOST = os.getenv("DB_HOST", "db_postgres")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
if not DB_PASSWORD:
    _logger.warning("DB_PASSWORD 未设置，数据库连接可能失败")
DB_NAME = os.getenv("DB_NAME", "dify")
# 注意：不在模块级别构造 DB_URI，避免密码明文驻留内存
# 各服务用 DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/DB_NAME 独立连接

# ── Server ──────────────────────────────────────────────
SERVER_HOST = os.getenv("SERVER_HOST", "0.0.0.0")
SERVER_PORT = int(os.getenv("SERVER_PORT", "8100"))

# ── 平台同步（Issue #50 预留，默认关闭；W4+ 平台侧真实开发） ──────
PLATFORM_SYNC_ENABLED = os.getenv("PLATFORM_SYNC_ENABLED", "false").lower() == "true"
PLATFORM_SYNC_URL = os.getenv("PLATFORM_SYNC_URL", "")
PLATFORM_SIGN_KEY = os.getenv("PLATFORM_SIGN_KEY", "")
PLATFORM_SYNC_INTERVAL_SEC = int(os.getenv("PLATFORM_SYNC_INTERVAL_SEC", "300"))
PLATFORM_SYNC_BATCH_SIZE = int(os.getenv("PLATFORM_SYNC_BATCH_SIZE", "100"))
if PLATFORM_SYNC_ENABLED and (not PLATFORM_SYNC_URL or not PLATFORM_SIGN_KEY):
    _logger.warning(
        "PLATFORM_SYNC_ENABLED=true 但 PLATFORM_SYNC_URL/PLATFORM_SIGN_KEY 未配置，同步将跳过"
    )

# ── 业务常量 ────────────────────────────────────────────
PERSONA_NAME = "小八"
MAX_PLAN_STEPS = 5
ROUTER_CONFIDENCE_THRESHOLD = 0.7   # 低于此值触发 planner 或反问
EXECUTOR_TIMEOUT = 10               # 单个工具调用超时秒数
SESSION_TTL_HOURS = max(1, min(int(os.getenv("SESSION_TTL_HOURS", "24")), 720))  # 1~720h
