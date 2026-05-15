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

# ── RAG 后端选择 ────────────────────────────────────────
# RAG_BACKEND: dify(本地无 docker 兜底) | lightrag(生产主路径) | dual(灰度双跑)
# 生产切换节奏：W1-W2 dify → W2 dual → W3+ lightrag
RAG_BACKEND = os.getenv("RAG_BACKEND", "dify").lower()
if RAG_BACKEND not in ("dify", "lightrag", "dual"):
    _logger.warning("RAG_BACKEND=%s 非法，fallback 为 dify", RAG_BACKEND)
    RAG_BACKEND = "dify"
_RAG_USES_DIFY = RAG_BACKEND in ("dify", "dual")

# ── Dify RAG ────────────────────────────────────────────
DIFY_API_BASE = os.getenv("DIFY_API_BASE", "http://nginx/v1")
DIFY_DATASET_API_KEY = os.getenv("DIFY_DATASET_API_KEY", "")
if _RAG_USES_DIFY and not DIFY_DATASET_API_KEY:
    _logger.warning("DIFY_DATASET_API_KEY 未设置，RAG 功能将不可用")
DIFY_GAME_KB_ID = os.getenv("DIFY_GAME_KB_ID", "")
if _RAG_USES_DIFY and not DIFY_GAME_KB_ID:
    _logger.warning("DIFY_GAME_KB_ID 未设置，Game-RAG 知识库查询将不可用")
DIFY_FAQ_KB_ID = os.getenv("DIFY_FAQ_KB_ID", "")
if _RAG_USES_DIFY and not DIFY_FAQ_KB_ID:
    _logger.warning("DIFY_FAQ_KB_ID 未设置，FAQ-RAG 知识库查询将不可用")
# 计费/会员规则 KB（运营建好后填）
DIFY_BILLING_KB_ID = os.getenv("DIFY_BILLING_KB_ID", "")
if _RAG_USES_DIFY and not DIFY_BILLING_KB_ID:
    _logger.info("DIFY_BILLING_KB_ID 未设置，rag.billing 工具将无内容返回（暂用 skill prompt 兜底）")
# 故障排查 KB（运营建好后填）
DIFY_TROUBLE_KB_ID = os.getenv("DIFY_TROUBLE_KB_ID", "")
if _RAG_USES_DIFY and not DIFY_TROUBLE_KB_ID:
    _logger.info("DIFY_TROUBLE_KB_ID 未设置，rag.trouble 工具将无内容返回（暂用 skill prompt 兜底）")
DIFY_RAG_TOP_K = int(os.getenv("DIFY_RAG_TOP_K", "5"))
DIFY_RAG_SCORE_THRESHOLD = float(os.getenv("DIFY_RAG_SCORE_THRESHOLD", "0.4"))
# Dify 检索方式: keyword_search(默认) / semantic_search / hybrid_search / full_text_search
# 默认 keyword_search：旧部署 KB 没配 embedding 也能跑；要切 hybrid_search 需先在 Dify 给
# FAQ / game KB 都配好 embedding 模型，否则上游会返 400
# "Default model not found for text-embedding"
DIFY_RAG_SEARCH_METHOD = os.getenv("DIFY_RAG_SEARCH_METHOD", "keyword_search")

# ── LightRAG (moii naive 模式) ─────────────────────────────
LIGHTRAG_BASE_URL = os.getenv("LIGHTRAG_BASE_URL", "http://lightrag:9621")
LIGHTRAG_MODE = os.getenv("LIGHTRAG_MODE", "naive")      # 当前固定 naive，图谱能力留未来
LIGHTRAG_TOP_K = int(os.getenv("LIGHTRAG_TOP_K", "5"))   # 与 DIFY_RAG_TOP_K 对齐，便于对比
LIGHTRAG_TIMEOUT = float(os.getenv("LIGHTRAG_TIMEOUT", "8"))
LIGHTRAG_API_KEY = os.getenv("LIGHTRAG_API_KEY", "")

# ── LightRAG (bot8p 店长知识库 RAG) ────────────────────────
# bot8p 跑独立 lightrag-bot8p 容器（端口 9622），与 moii 的 lightrag(9621) 物理 + 端口隔离。
# 与上方 moii 用的 LIGHTRAG_* 独立命名，避免共享 config 时默认值互相覆盖。
# 后期若两个 KB 收敛同义，可以合并到同一服务，再把这组配置归并回上面那段。
LIGHTRAG_BOT8P_BASE_URL = os.getenv("LIGHTRAG_BOT8P_BASE_URL", "http://lightrag-bot8p:9622")
LIGHTRAG_BOT8P_API_KEY = os.getenv("LIGHTRAG_BOT8P_API_KEY", "")  # 可选；服务端开启鉴权时必填
# LightRAG 查询模式：naive(纯向量) / local(实体邻域) / global(社区) / hybrid(local+global) / mix
LIGHTRAG_BOT8P_QUERY_MODE = os.getenv("LIGHTRAG_BOT8P_QUERY_MODE", "naive")
LIGHTRAG_BOT8P_TOP_K = int(os.getenv("LIGHTRAG_BOT8P_TOP_K", "5"))
LIGHTRAG_BOT8P_TIMEOUT = float(os.getenv("LIGHTRAG_BOT8P_TIMEOUT", "20"))

# ── Redis（意图关键词缓存） ─────────────────────────────
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "")
REDIS_INTENT_DB = int(os.getenv("REDIS_INTENT_DB", "2"))  # DB2 专用，不与 Dify(DB0)/Celery(DB1) 冲突

# ── API Server ──────────────────────────────────────────
BILLING_API_URL = os.getenv("BILLING_API_URL", "http://api-server-billing:8001")
MAINTENANCE_API_URL = os.getenv("MAINTENANCE_API_URL", "http://api-server-maintenance:8002")
MENU_API_URL = os.getenv("MENU_API_URL", "http://api-server-menu:8003")
UPSTREAM_AUTH_USERNAME = os.getenv("UPSTREAM_AUTH_USERNAME", "")  # = site_id
UPSTREAM_AUTH_PASSWORD = os.getenv("UPSTREAM_AUTH_PASSWORD", "")  # 明文，运行时加密
UPSTREAM_AUTH_ENABLED = bool(UPSTREAM_AUTH_USERNAME and UPSTREAM_AUTH_PASSWORD)
MEMORY_API_URL = os.getenv("MEMORY_API_URL", "http://api-server-memory:8004")
USER_API_URL = os.getenv("USER_API_URL", "http://api-server-user:8005")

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

# ── 语音代理（W4 2026-04-22：Whisper 升为默认 STT） ──────────────────
# STT/TTS provider 选择；实现见 providers/*.py
# W4: 默认 whisper（faster-whisper small int8 ~466MB），开箱即用免凭证；aliyun/tencent 留作流式备选
STT_PROVIDER = os.getenv("STT_PROVIDER", "whisper").lower()  # whisper(默认) | aliyun | tencent
TTS_PROVIDER = os.getenv("TTS_PROVIDER", "edge").lower()     # edge | aliyun

# 阿里云 ASR/TTS（NLS）
ALIYUN_NLS_APPKEY = os.getenv("ALIYUN_NLS_APPKEY", "")
ALIYUN_NLS_TOKEN = os.getenv("ALIYUN_NLS_TOKEN", "")          # 预签发 token，由运维定期刷新
ALIYUN_NLS_REGION = os.getenv("ALIYUN_NLS_REGION", "shanghai")

# 腾讯云 ASR（备选）
TENCENT_ASR_APPID = os.getenv("TENCENT_ASR_APPID", "")
TENCENT_ASR_SECRET_ID = os.getenv("TENCENT_ASR_SECRET_ID", "")
TENCENT_ASR_SECRET_KEY = os.getenv("TENCENT_ASR_SECRET_KEY", "")

# 本地 Whisper（faster-whisper）— W4 升为默认；small int8 ≈ 466MB，CPU 跑得动
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")             # tiny/base/small/medium
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")             # cpu / cuda
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
WHISPER_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "zh")

# Edge-TTS 人设（zh-CN-XiaoyiNeural 女声活泼 / zh-CN-YunxiNeural 男声年轻）
EDGE_TTS_VOICE = os.getenv("EDGE_TTS_VOICE", "zh-CN-XiaoyiNeural")
EDGE_TTS_RATE = os.getenv("EDGE_TTS_RATE", "+0%")

# TTS 文本缓存（Redis），高频短句复用
TTS_CACHE_TTL = int(os.getenv("TTS_CACHE_TTL", str(7 * 24 * 3600)))   # 默认 7 天
TTS_CACHE_MAX_TEXT = int(os.getenv("TTS_CACHE_MAX_TEXT", "120"))       # 超过 N 字不缓存（长文本命中率低）

# 音频体积上限（防止被当存储后端滥用）
AUDIO_MAX_UPLOAD_BYTES = int(os.getenv("AUDIO_MAX_UPLOAD_BYTES", str(4 * 1024 * 1024)))  # 4MB
AUDIO_REQUEST_TIMEOUT = float(os.getenv("AUDIO_REQUEST_TIMEOUT", "15"))

# 语音回复压缩（input_modality=voice 时启用）
VOICE_REPLY_MAX_CHARS = int(os.getenv("VOICE_REPLY_MAX_CHARS", "80"))

# ── W4 H0 (#94) LiveKit 服务配置 ────────────────────────
# LiveKit 语音房总开关；关闭时 H0 端点返回 503 由桌宠回退 HTTP
LIVEKIT_ENABLED = os.getenv("LIVEKIT_ENABLED", "false").lower() == "true"

# LiveKit server 凭证
# - URL 是给客户端 connect 用的（ws://... 或 wss://...）
# - API_KEY/SECRET 是给 server 签 token 用的（不下发客户端）
# - DEFAULT_ROOM_PREFIX 多店隔离 / 调试可读 room id 用
LIVEKIT_URL = os.getenv("LIVEKIT_URL", "ws://livekit:7880")
LIVEKIT_API_KEY = os.getenv("LIVEKIT_API_KEY", "")
LIVEKIT_API_SECRET = os.getenv("LIVEKIT_API_SECRET", "")
LIVEKIT_DEFAULT_ROOM_PREFIX = os.getenv("LIVEKIT_DEFAULT_ROOM_PREFIX", "moii")
# 单 token 有效期（秒）；默认 1 小时，桌宠端 reconnect 自动续签
LIVEKIT_TOKEN_TTL_SEC = int(os.getenv("LIVEKIT_TOKEN_TTL_SEC", "3600"))

# ── W4 F1 (#96) Feature flags ───────────────────────────
# Guidance FSM 总开关；关闭时 dispatcher fault 走原 skill，不挂 room/起 FSM。
# 默认 false：生产上线需部署侧显式 `GUIDANCE_ENABLED=true` 灰度开启，避免首次部署直接全量暴露未验证逻辑。
GUIDANCE_ENABLED = os.getenv("GUIDANCE_ENABLED", "false").lower() == "true"

# action_script（auto 型故障）总开关；关闭时 auto YAML 降级 guided 走人工 ack。
# 默认 false，同 GUIDANCE_ENABLED：灰度开启，不全量默认。
ACTION_SCRIPT_ENABLED = os.getenv("ACTION_SCRIPT_ENABLED", "false").lower() == "true"

# 启动时把 flag 状态 WARN 出来，避免 demo 日 / dev 本地忘配 .env 还以为是 bug
# 只在 flag=false 时打（on 是正常生产路径无噪音）
# LIVEKIT_ENABLED 的 INFO 日志已在文件前面 LiveKit 块输出，此处不重复。
if not GUIDANCE_ENABLED:
    _logger.warning(
        "GUIDANCE_ENABLED=false，fault 走旧 skill 不起 FSM；"
        "若你在本地 dev / demo 期望走新流程，请 export GUIDANCE_ENABLED=true 后重启"
    )
if not ACTION_SCRIPT_ENABLED:
    _logger.warning(
        "ACTION_SCRIPT_ENABLED=false，auto YAML 降级 guided；"
        "export ACTION_SCRIPT_ENABLED=true 开启自动执行"
    )

# F3 孤儿 session GC 阈值（秒）— guidance.last_ack_at 超过此值未推进 → abandoned
GUIDANCE_ORPHAN_TIMEOUT_SEC = int(os.getenv("GUIDANCE_ORPHAN_TIMEOUT_SEC", "300"))

# ── W3 S1 (#424/#425) 同问异答多策略路由开关 ───────────
# 关闭：dispatcher 直接跑 skill_agent，不挂 policy_id（旧行为）
# 开启：dispatcher 经 multi_policy.selector 选 1 个 policy_id 注入 system prompt 风格
S1_MULTI_POLICY_ENABLED = os.getenv("S1_MULTI_POLICY_ENABLED", "false").lower() == "true"
if not S1_MULTI_POLICY_ENABLED:
    _logger.warning(
        "S1_MULTI_POLICY_ENABLED=false，dispatcher 走单策略；"
        "export S1_MULTI_POLICY_ENABLED=true 开启同问异答"
    )
# RAG_BACKEND 已在文件前面定义（完整 dify|lightrag|dual 校验 + _RAG_USES_DIFY 派生量），
# 不在此处重复定义。


# ── v0.4.1 patch (care 极简版) 余额型主动关怀 ────────────
# 详细方案：docs/project-management/v0.4/v0.4_patch_care_simple_实施计划.md
# 总开关；默认 false；测试服灰度时设 true
CARE_ENABLED = os.getenv("CARE_ENABLED", "false").lower() == "true"
# trigger_at 公式中的"目标低额"——预估余额跌到此值前 BUFFER_MINUTES 触发
CARE_TARGET_YUAN = float(os.getenv("CARE_TARGET_YUAN", "15"))
# 首次 trigger 提前量（分钟）
CARE_BUFFER_MINUTES = float(os.getenv("CARE_BUFFER_MINUTES", "30"))
# 复查时余额 ≤ 此值才推送；> 此值视为充值过，重置 last_pushed
CARE_FIRE_THRESHOLD_YUAN = float(os.getenv("CARE_FIRE_THRESHOLD_YUAN", "25"))
# 推送后等待用户充值的复查周期，也作为 sleep delay 下限（防 balance≈0 时疯狂 fire）
CARE_RECHECK_INTERVAL_MINUTES = float(os.getenv("CARE_RECHECK_INTERVAL_MINUTES", "10"))
# SSE 注释行心跳周期（防 nginx idle timeout）
CARE_SSE_KEEPALIVE_SEC = int(os.getenv("CARE_SSE_KEEPALIVE_SEC", "30"))
# 单 SSE 连接的 Queue 容量（已满时拒绝新消息）
CARE_SSE_QUEUE_MAXSIZE = int(os.getenv("CARE_SSE_QUEUE_MAXSIZE", "10"))
# inspect 端点鉴权 token；测试服注入；生产留空 + nginx 直接 deny
CARE_DEBUG_TOKEN = os.getenv("CARE_DEBUG_TOKEN", "")
# 单价反查表：area_name → 元/小时；当前与 reply_enhancer.py:94 保持一致；
# v0.5 多 site_id 框架时改为 site_config 表
CARE_AREA_PRICES = {"普通区": 5.0, "电竞区": 8.0, "VIP区": 12.0}
CARE_AREA_PRICE_DEFAULT = 8.0

if CARE_ENABLED and not CARE_DEBUG_TOKEN:
    _logger.info("CARE_ENABLED=true 但 CARE_DEBUG_TOKEN 未设置；/v1/care/inspect 将不可用")


# ── 业务常量 ────────────────────────────────────────────
PERSONA_NAME = "小墨"
MAX_PLAN_STEPS = 5
ROUTER_CONFIDENCE_THRESHOLD = 0.7   # 低于此值触发 planner 或反问
EXECUTOR_TIMEOUT = 10               # 单个工具调用超时秒数
SESSION_TTL_HOURS = max(1, min(int(os.getenv("SESSION_TTL_HOURS", "24")), 720))  # 1~720h
