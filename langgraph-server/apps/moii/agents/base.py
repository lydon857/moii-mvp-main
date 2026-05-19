"""
子 Agent 基类 — 快速路径 + ReAct 推理循环
借鉴 Claude Code: 简单查询直接调工具，复杂查询走 ReAct

业务规则（快速路径关键词、零延迟回答、最大迭代数、兜底文案）
全部从 skills/{intent}/ 配置文件加载，本文件不含任何业务硬编码。
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from core.llm import get_llm
from engine.tool_registry import execute_tool
from core.cost_tracker import set_path_type, set_intent, track_llm_call

logger = logging.getLogger(__name__)

# ── 流式输出上下文（通过 contextvars 传递 stream queue）──
from contextvars import ContextVar
_stream_queue_var: ContextVar[asyncio.Queue | None] = ContextVar("_stream_queue", default=None)


def set_stream_queue(q: asyncio.Queue | None):
    _stream_queue_var.set(q)


def get_stream_queue() -> asyncio.Queue | None:
    return _stream_queue_var.get()

MAX_ITERATIONS_DEFAULT = 3

# ─────────────────────────────────────────────
# 响应级缓存（完整 agent 回复缓存）
# ─────────────────────────────────────────────

import hashlib
import random
import re


def _pick_answer(ans: Any) -> str:
    """instant_answers 的 answer 可为 str（固定）或 list[str]（随机挑一条避免死板）"""
    if isinstance(ans, list):
        return random.choice(ans) if ans else ""
    return ans or ""


# ─────────────────────────────────────────────
# ReAct JSON 解析 + CoT 漏出检测
# qwen2.5:7b 偶发 json_mode 失灵吐自然语言 reasoning，agent 层挡一刀
# ─────────────────────────────────────────────

_COT_LEAK_PATTERNS = [
    r"让我(先|再|看|调|想)",
    r"我(先|要|需要)(调|看|先|想|根据)",
    r"根据(规则|对话|上下文)",
    r"调用\s*\w+\s*工具",
    r"不过根据",
    r"看起来用户",
]
_COT_LEAK_RE = re.compile(r"^(?:" + "|".join(_COT_LEAK_PATTERNS) + ")")


# ─────────────────────────────────────────────
# 追问场景识别 + RAG query rewrite + 已推荐项提取
# history 非空 + 短语 → 判定追问；RAG 用改写后的自包含 query 查；
# prompt 显式列出已推荐项供 LLM 避让。
# ─────────────────────────────────────────────

_FOLLOWUP_CONTINUE_PATTERNS = [
    "还有吗", "还有没有", "还有什么", "还有别", "别的", "其他", "其它",
    "再推", "再来", "换一个", "换个", "不要这些", "重推",
]
_FOLLOWUP_EXCLUDE_PATTERNS = ["除了", "不要", "不想要", "不喜欢", "不是"]

# 限定词（用户补类型）→ RAG rewrite 主题词
_FOLLOWUP_REFINE_KEYWORDS: dict[str, str] = {
    "联机": "联机 开黑",
    "单机": "单机 剧情",
    "开黑": "联机 开黑",
    "fps": "FPS 射击",
    "射击": "FPS 射击",
    "rpg": "RPG 剧情",
    "roguelike": "roguelike 肉鸽",
    "肉鸽": "roguelike 肉鸽",
    "二次元": "二次元",
    "moba": "MOBA 竞技",
    "竞技": "MOBA 竞技",
    "休闲": "休闲 轻松",
    "剧情": "单机 剧情",
}

# ─────────────────────────────────────────────
# game catalog：skill.md 不再列游戏名，数据源唯一权威是 catalog.json
# 运营改游戏库存只动这一份 JSON；skill.md 只写业务规则 + prompt engineering
# 未来迁 Dify KB 时只需要换 _load_catalog 的来源实现
# ─────────────────────────────────────────────

_CATALOG_PATH = (
    __import__("pathlib").Path(__file__).resolve().parent.parent
    / "skills" / "game" / "catalog.json"
)


@__import__("functools").lru_cache(maxsize=1)
def _load_catalog() -> dict:
    """加载游戏目录，含 categories + aliases。缺失/损坏返回空字典让上层降级。"""
    import json
    try:
        with open(_CATALOG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        logger.warning("catalog.json 加载失败，game skill 退回 RAG-only 模式", exc_info=True)
        return {"categories": {}, "aliases": {}}


def _catalog_resolve_category(keyword: str) -> str | None:
    """把用户类型词（"联机"/"开黑"/"单机"/"剧情类"/"RPG 的"）映射到 catalog 标准类目名。

    匹配优先级：
    1. 完全相等（精准命中类目名或 alias）
    2. substring 双向（用户词包含 alias 或反之，覆盖 "剧情类"/"RPG 的"/"联机类" 等口语变体）
    """
    kw = (keyword or "").strip().lower()
    if not kw:
        return None
    cat = _load_catalog()

    # 1. 完全相等（类目名）
    for name in cat.get("categories", {}):
        if kw == name.lower():
            return name
    # 1. 完全相等（alias）
    aliases = cat.get("aliases", {})
    for alias, target in aliases.items():
        if kw == alias.lower():
            return target

    # 2. substring 双向（仅对长度 >=2 的 alias 生效，避免单字误匹配）
    for alias, target in aliases.items():
        a = alias.lower()
        if len(a) >= 2 and (a in kw or kw in a):
            return target
    for name in cat.get("categories", {}):
        n = name.lower()
        if len(n) >= 2 and (n in kw or kw in n):
            return name

    return None


def _catalog_games(category: str, exclude: list[str] | None = None) -> dict:
    """返回类目的 primary + backup，可选排除已推过的。"""
    exclude_lower = {e.lower() for e in (exclude or [])}
    cat = _load_catalog()
    node = cat.get("categories", {}).get(category, {})
    primary = [g for g in node.get("primary", []) if g.lower() not in exclude_lower]
    backup = [g for g in node.get("backup", []) if g.lower() not in exclude_lower]
    return {"primary": primary, "backup": backup}


def _catalog_all_names() -> list[str]:
    """扁平化 catalog 所有游戏名（primary + backup），用作白名单。
    长名优先排序避免"巫师3"被"巫师"吃掉。
    """
    cat = _load_catalog()
    names: set[str] = set()
    for node in cat.get("categories", {}).values():
        names.update(node.get("primary", []))
        names.update(node.get("backup", []))
    return sorted(names, key=len, reverse=True)


# 游戏名白名单：供 _extract_already_recommended 从 history 抓已推项
# 和 _scrub_game_names 从 RAG content 屏蔽已推名。数据源 = catalog.json
_GAME_NAMES = _catalog_all_names()
_GAME_NAME_RE = (
    re.compile("|".join(re.escape(n) for n in _GAME_NAMES), re.IGNORECASE)
    if _GAME_NAMES else re.compile(r"(?!)")  # 空 catalog 时不匹配任何字符
)


def _is_followup_query(user_message: str, history: list | None) -> bool:
    """history 非空 + 短句/关键词命中 → 判定追问。

    长句（>20 字）通常是自成 query，不算追问，避免误判把独立问题当追问。
    """
    if not history:
        return False
    msg = (user_message or "").strip()
    if not msg or len(msg) > 20:
        return False
    if any(p in msg for p in _FOLLOWUP_CONTINUE_PATTERNS):
        return True
    if any(msg.startswith(p) for p in _FOLLOWUP_EXCLUDE_PATTERNS):
        return True
    trimmed = msg.lower().rstrip("的呢吧啊？?。 ")
    if trimmed in _FOLLOWUP_REFINE_KEYWORDS:
        return True
    return False


def _rewrite_rag_query(user_message: str, history: list | None, intent: str) -> str:
    """追问场景把短语改写成自包含 RAG query。非追问返回原 message。

    规则优先级：限定词 > 排除模式 > 继续模式 > 原文。
    主题锚来自 history 里最近一条"非追问"的 user query。
    """
    msg = (user_message or "").strip()
    if not _is_followup_query(msg, history):
        return msg

    trimmed = msg.lower().rstrip("的呢吧啊？?。 ")

    theme = ""
    if history:
        for role, content in reversed(history):
            if role == "user" and not _is_followup_query(content, [("assistant", "")]):
                # 传 fake non-empty history 让 _is_followup_query 能判定 content 本身是否追问
                theme = content.strip()
                break

    if trimmed in _FOLLOWUP_REFINE_KEYWORDS:
        return f"推荐 {_FOLLOWUP_REFINE_KEYWORDS[trimmed]} 游戏"

    for excl in _FOLLOWUP_EXCLUDE_PATTERNS:
        if msg.startswith(excl):
            rest = msg[len(excl):].lstrip(" 的呢吧啊？?。").rstrip("的呢吧啊？?。 ").lower()
            refined = _FOLLOWUP_REFINE_KEYWORDS.get(rest, rest or "")
            return f"{theme or '推荐游戏'} 非{refined}" if refined else (theme or "推荐游戏")

    if any(p in msg for p in _FOLLOWUP_CONTINUE_PATTERNS):
        return f"{theme} 其他推荐" if theme else "网吧热门 其他推荐"

    return msg


def _personalize_game_query(query: str, main_games: list[str], genres: list[str]) -> str:
    """[Q9 #498] 拼用户画像到 game RAG query，让 LightRAG embedding 命中
    user 兴趣相关 chunks。

    - 仅当 query 不含 main_games 任一 substring 时才拼（避免用户已说 "推荐 CS2 类游戏"
      重复 noise）
    - genres 拼 "喜欢 {genre1}{genre2}"
    - main_games 截前 3 个 + genres 截前 2 个，避免 query 过长触发 LightRAG 500
      字符截断
    """
    if not main_games and not genres:
        return query
    q = query or ""
    fragments: list[str] = []
    if main_games:
        if not any(g and g in q for g in main_games):
            fragments.append("主玩 " + " ".join(main_games[:3]))
    if genres:
        fragments.append("喜欢 " + "".join(genres[:2]))
    if not fragments:
        return query
    return f"{q} " + " ".join(fragments)


def _rerank_game_chunks(chunks: list[dict], main_games: list[str], genres: list[str]) -> list[dict]:
    """[Q9 #498] 按用户画像稳定重排 rag.game 召回 chunks。

    打分（越大越前）：
      - 命中任一 main_games substring：+10
      - 命中任一 genres substring：+1
    chunks 顺序保留（同分按原顺序）。
    """
    if not chunks or (not main_games and not genres):
        return chunks

    def _score(c: dict) -> int:
        text = (c.get("content") or "") + " " + (c.get("source") or "")
        s = 0
        if main_games:
            if any(g and g in text for g in main_games):
                s += 10
        if genres:
            if any(g and g in text for g in genres):
                s += 1
        return s

    # 稳定 sort：Python sorted 默认稳定，按 -score 排
    indexed = [(i, _score(c), c) for i, c in enumerate(chunks)]
    indexed.sort(key=lambda x: (-x[1], x[0]))
    return [c for _, _, c in indexed]


def _detect_game_category(
    user_message: str, intent: str, history: list | None = None
) -> str | None:
    """从 user_message + history 推断 catalog 类目。仅 game intent 生效。

    规则（优先级降序）：
    1. 当前消息直接匹配类目/alias（"联机"/"开黑"/"RPG"）→ 对应类目
    2. 当前消息是抽象默认询问（"推荐""什么游戏""随便"）→ "网吧默认"
    3. 追问场景（含继续'还有吗'/排除'除了 X'/'不要 X'）→ 从 history 最近一条
       非追问 user 消息推断类目；找不到也返 "网吧默认"（兜底注入候选）
    4. 都不命中 → None（让 LLM 走 RAG / skill.md 兜底）
    """
    if intent != "game":
        return None
    msg = (user_message or "").strip()
    if not msg:
        return None

    trimmed = msg.lower().rstrip("的呢吧啊？?。 ")

    # 1. 直接类目/alias 命中（优先；排除句不算直接命中）
    is_exclude = any(msg.startswith(p) for p in _FOLLOWUP_EXCLUDE_PATTERNS)
    if not is_exclude:
        cat = _catalog_resolve_category(trimmed)
        if cat:
            return cat

    # 2. 抽象默认询问
    if _is_abstract_game_query(msg):
        return "网吧默认"

    # 3. 追问场景（包括排除/继续/限定）→ 从 history 推主题；兜底 "网吧默认"
    is_followup = _is_followup_query(msg, history)
    if is_exclude or is_followup:
        if history:
            for role, content in reversed(history):
                if role != "user" or not content:
                    continue
                # 跳过 history 里本身是追问的 user 消息，找真正主题句
                if _is_followup_query(content, [("assistant", "")]):
                    continue
                content_trimmed = content.strip().lower().rstrip("的呢吧啊？?。 ")
                theme_cat = _catalog_resolve_category(content_trimmed)
                if theme_cat:
                    return theme_cat
                if _is_abstract_game_query(content):
                    return "网吧默认"
        return "网吧默认"

    return None


def _extract_already_recommended(history: list | None) -> list[str]:
    """从 history assistant 回复里提取已推荐的游戏名，去重保持首次出现顺序。"""
    if not history:
        return []
    seen: list[str] = []
    lowered: set[str] = set()
    for role, content in history:
        if role != "assistant" or not content:
            continue
        for m in _GAME_NAME_RE.finditer(content):
            name = m.group(0)
            key = name.lower()
            if key not in lowered:
                lowered.add(key)
                seen.append(name)
    return seen


def _scrub_game_names(text: str, names: list[str]) -> str:
    """把文本里指定游戏名统一替换成 [已推过]，让 LLM 看不到原名就不会复读。"""
    if not names or not text:
        return text
    for name in names:
        text = re.sub(re.escape(name), "[已推过]", text, flags=re.IGNORECASE)
    return text


def _looks_like_cot(text: str) -> bool:
    """答案首部像 LLM 内部 reasoning 漏出（避免 CoT 被当成回复）。"""
    if not text:
        return False
    return bool(_COT_LEAK_RE.match(text.lstrip()[:40]))


def _extract_json_object(raw: str) -> dict | None:
    """json_mode 失效时兜底：从混杂文本里抓第一个平衡的 {...} 块再 parse。"""
    if not raw:
        return None
    depth = 0
    start = -1
    in_str = False
    escape = False
    for i, ch in enumerate(raw):
        if escape:
            escape = False
            continue
        if ch == "\\":
            escape = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}" and depth > 0:
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    return json.loads(raw[start:i + 1])
                except json.JSONDecodeError:
                    start = -1
    return None

# ─────────────────────────────────────────────
# 工具结果压缩（注入 LLM 前裁剪噪声字段，保真价格/规格）
# ─────────────────────────────────────────────

def _compact_goods_item(item: dict) -> dict:
    """food.list 单品裁剪：只保留名称 + 价格相关字段。

    去掉 goods_images/feature_info/material_infos/goods_infos 等对 LLM 无用的长字段。
    关键：有 price_info 规格价时**不**返回 item 级 sale_price（LLM 容易把它当成某个规格价）。
    """
    compact: dict = {"goods_name": item.get("goods_name"), "id": item.get("id")}
    pi = item.get("price_info")
    has_specs = isinstance(pi, list) and len(pi) > 0
    if has_specs:
        compact["price_info"] = [
            {
                "specification": p.get("specification"),
                "sale_price": p.get("sale_price"),
                **(
                    {"activity_text": p["activity_info"]["activity_text"]}
                    if isinstance(p.get("activity_info"), dict) and p["activity_info"].get("activity_text")
                    else {}
                ),
            }
            for p in pi
        ]
    else:
        # 无规格时才透出 item 级 sale_price
        if item.get("sale_price") not in (None, ""):
            compact["sale_price"] = item.get("sale_price")
    ai = item.get("activity_info")
    if isinstance(ai, dict) and ai.get("activity_text"):
        compact["activity_text"] = ai["activity_text"]
    return compact


def _compact_tool_result(tool_name: str, result: Any) -> Any:
    """按工具名裁剪注入给 LLM 的结果，保留语义关键字段。

    注意 tool_registry 会把 tool 返回包成 {success: true, data: <raw>}，
    而 raw 自己又是 {code, msg, data: [...]} 的上游包装，所以需要递归到真正的 goods 列表。
    """
    if tool_name != "food.list" or not isinstance(result, dict):
        return result

    def _walk(node):
        if isinstance(node, list):
            return [
                _compact_goods_item(x) if isinstance(x, dict) and "goods_name" in x else _walk(x)
                for x in node
            ]
        if isinstance(node, dict):
            if "goods_name" in node:
                return _compact_goods_item(node)
            return {k: _walk(v) for k, v in node.items()}
        return node

    return _walk(result)


def _filter_food_by_prefs(result: Any, likes: list[str], dislikes: list[str]) -> Any:
    """[D2] 按用户画像硬过滤 food.list 结果。

    - dislikes: goods_name 含任一 substring → 剔除
    - likes:    goods_name 含任一 substring → 排到列表前面（稳定排序）

    不动结构，只动 goods 列表。likes 和 dislikes 都空 → no-op 返原 result。
    """
    if not likes and not dislikes:
        return result
    if not isinstance(result, dict):
        return result

    def _match(name: str, keys: list[str]) -> bool:
        return any(k and k in name for k in keys)

    def _walk(node):
        if isinstance(node, list):
            # 只 sort/filter 含 goods_name 的同质 list
            if node and all(isinstance(x, dict) and "goods_name" in x for x in node):
                kept = [x for x in node if not _match(x.get("goods_name", ""), dislikes)]
                kept.sort(key=lambda x: 0 if _match(x.get("goods_name", ""), likes) else 1)
                return kept
            return [_walk(x) for x in node]
        if isinstance(node, dict):
            return {k: _walk(v) for k, v in node.items()}
        return node

    return _walk(result)


_response_cache: dict[str, tuple[float, dict]] = {}  # key → (expire_time, result)
_inflight_locks: dict[str, asyncio.Event] = {}  # key → event (并发去重)
RESPONSE_CACHE_TTL = 300  # 5 分钟

# 不缓存的关键词（涉及下单、支付等状态变更操作）
_NO_CACHE_KEYWORDS = ["下单", "点单", "支付", "买", "购买", "取消", "退款", "报障", "充值"]

# 不缓存的意图（创意类回复，同一问题期望有变化，避免死板）
_NO_CACHE_INTENTS = {"game", "greeting", "out_of_scope", "negative_feedback", "clarify"}


def _response_cache_key(intent: str, query: str, context: dict | None) -> str | None:
    """生成响应缓存 key。创意类意图/含状态变更关键词的查询不缓存，返回 None。"""
    if intent in _NO_CACHE_INTENTS:
        return None
    q = query.strip().lower()
    if any(kw in q for kw in _NO_CACHE_KEYWORDS):
        return None
    # 归一化：去除标点空格
    normalized = re.sub(r"[^\u4e00-\u9fff\w]", "", q)
    ctx_key = ""
    if context:
        ctx_key = f"{context.get('site_id', '')}:{context.get('paper_id', '')}"
    raw = f"{intent}:{normalized}:{ctx_key}"
    return hashlib.md5(raw.encode()).hexdigest()


def _get_response_cache(key: str) -> dict | None:
    if key in _response_cache:
        expire, result = _response_cache[key]
        if time.monotonic() < expire:
            return result
        del _response_cache[key]
    return None


async def _wait_inflight(key: str, timeout: float = 60) -> dict | None:
    """等待同 key 的在途请求完成，返回缓存结果或 None（超时）"""
    event = _inflight_locks.get(key)
    if not event:
        return None
    try:
        await asyncio.wait_for(event.wait(), timeout=timeout)
    except asyncio.TimeoutError:
        return None
    return _get_response_cache(key)


def _set_response_cache(key: str, result: dict):
    # 限制缓存大小
    if len(_response_cache) > 200:
        now = time.monotonic()
        expired = [k for k, (exp, _) in _response_cache.items() if now >= exp]
        for k in expired:
            del _response_cache[k]
    _response_cache[key] = (time.monotonic() + RESPONSE_CACHE_TTL, result)


# ─────────────────────────────────────────────
# 内部工具：fast_paths.json args 模板解析
# ─────────────────────────────────────────────

def _resolve_args(args_template: dict, ctx: dict, msg: str) -> dict:
    """
    将 fast_paths.json 的 args 模板展开为实际参数。
    约定：字符串值以 "$" 开头表示变量替换：
      "$paper_id"  → ctx["paper_id"]
      "$machine_id" → ctx["machine_id"]
      "$msg"       → 用户消息（已去除上下文标注）
    """
    result = {}
    for k, v in args_template.items():
        if isinstance(v, str) and v.startswith("$"):
            field = v[1:]
            result[k] = msg if field == "msg" else ctx.get(field, "")
        else:
            result[k] = v
    return result


# ─────────────────────────────────────────────
# 安全上下文注入
# ─────────────────────────────────────────────

def _inject_context(tool_name: str, args: dict, context: dict | None) -> None:
    """将可信的 context 参数注入工具调用，覆盖 LLM 伪造的身份参数"""
    if not context:
        return
    if tool_name.startswith("billing."):
        if "paper_id" in args and context.get("paper_id"):
            args["paper_id"] = context["paper_id"]
        if "client_id" in args and context.get("machine_id"):
            args["client_id"] = context["machine_id"]
    if tool_name.startswith("food."):
        # site_id 不暴露给 LLM；工具层从 env (UPSTREAM_AUTH_USERNAME) 自注入。
        # 这里把 LLM 误填的 site_id 清掉，避免污染缓存 key 和上游参数。
        args.pop("site_id", None)
        # calc_price/create_order: 清理 LLM 瞎猜的身份参数，只保留商品信息
        if tool_name in ("food.calc_price", "food.create_order"):
            for k in ("client_id", "area_id", "user_card_md5", "shift_id",
                       "user_level", "level_id", "from_type", "order_type",
                       "sale_address", "paper_id", "user_name", "operator_name"):
                args.pop(k, None)


# ─────────────────────────────────────────────
# 快速路径
# ─────────────────────────────────────────────

# 用户消息关键词 → 分类名子串（按顺序优先匹配）
# 值用"子串列表"而非精确名，支持"饮品"匹配"自制饮品"/"饮料"匹配"限时促销饮料"等
_CATEGORY_KEYWORDS = {
    "饮料":   (["饮料", "喝的", "可乐", "雪碧", "芬达", "汽水", "矿泉水", "水", "东方树叶"], ["饮料"]),
    "饮品":   (["饮品", "奶茶", "咖啡", "果汁", "牛奶", "酸奶", "安慕希"], ["自制饮品", "饮品"]),
    "零食":   (["零食", "吃的", "小吃", "薯片", "辣条", "果冻", "糖"], ["零食"]),
    "面包":   (["面包"], ["面包"]),
    "套餐":   (["套餐"], ["商品套餐", "套餐"]),
    "快餐":   (["快餐", "饭", "简餐"], ["快餐"]),
}


def _match_categories(msg: str, categories: list[dict]) -> list[int]:
    """根据用户消息匹配分类 ID 列表（按分类名子串模糊匹配）"""
    active_cats = [c for c in categories if c.get("id") and c.get("name")]
    matched_ids: list[int] = []
    seen: set[int] = set()

    for _, (trigger_words, cat_substrs) in _CATEGORY_KEYWORDS.items():
        if not any(kw in msg for kw in trigger_words):
            continue
        # 匹配所有分类名里含任一子串的分类（捕获 "自制饮品" 和 "饮品" 两个同时存在的情况）
        for c in active_cats:
            if any(sub in c["name"] for sub in cat_substrs):
                cid = c["id"]
                if cid not in seen:
                    seen.add(cid)
                    matched_ids.append(cid)

    # "菜单"/"所有商品"/"饿了"/"渴了" → 取所有实体商品分类（type=1 的）
    broad_kw = ["菜单", "所有商品", "全部", "饿了", "渴了", "有什么吃", "有什么喝", "想要外卖", "点外卖"]
    if not matched_ids and any(kw in msg for kw in broad_kw):
        matched_ids = [c["id"] for c in active_cats if c.get("type") == 1]

    return matched_ids


def _render_goods_answer(goods_list: list[dict]) -> str:
    """从精确匹配商品列表直接代码渲染回复，跳过 LLM。

    单商品 + 多规格 → 列各规格价；
    单商品 + 无规格 → 一行价格；
    多商品 → 列每个商品+价格。

    sale_price / price_info[].sale_price 上游已被 _format_prices 转成 "X.XX元" 字符串，
    直接拼即可。
    """
    if not goods_list:
        return ""
    # 单商品
    if len(goods_list) == 1:
        g = goods_list[0]
        name = (g.get("goods_name") or "").strip()
        pi = g.get("price_info") or []
        sp = (g.get("sale_price") or "").strip() if isinstance(g.get("sale_price"), str) else ""
        if pi:
            specs = []
            for p in pi:
                if not isinstance(p, dict):
                    continue
                spec = (p.get("specification") or "").strip()
                price = p.get("sale_price")
                price = price.strip() if isinstance(price, str) else ""
                if spec and price:
                    specs.append(f"{spec} {price}")
                elif price:
                    specs.append(price)
            if specs:
                return f"咱这儿的{name}：" + "、".join(specs) + "，你要哪种？"
        if name and sp:
            return f"咱这儿的{name} {sp}，要试试吗？"
        return ""
    # 多商品（最多列 5 个）
    parts = []
    for g in goods_list[:5]:
        if not isinstance(g, dict):
            continue
        name = (g.get("goods_name") or "").strip()
        sp = g.get("sale_price")
        sp = sp.strip() if isinstance(sp, str) else ""
        if name and sp:
            parts.append(f"{name} {sp}")
    if not parts:
        return ""
    return "咱这儿有" + "、".join(parts) + "，你要哪个？"


async def _match_goods_by_name(msg: str, categories: list[dict]) -> tuple[list[int], list[dict]]:
    """按消息中文 token 扫所有 cat 的 goods_name，返回 (匹配 cat_id 列表, 精确匹配商品列表)。

    用途：上游数据"在哪个分类就是哪个分类"——可乐若放在"零食"分类，按分类名
    映射查不到，但按 goods_name 扫能命中。**不假设任何语义映射**，从真实 data 派生。

    返回的"精确匹配商品列表"用于 inject 给 LLM，让它一眼看到答案而不必在大
    list 里再搜（实测大 list 里 LLM 漏率高）。

    遍历每个 cat 调 execute_tool('food.list',...) 命中预热的 _tool_cache，
    没有新增上游请求。
    """
    # stop 词包含问询助词 + "和/或"等连接词。
    # "和" 必须切：用户问"可乐和薯片多少钱"时，"可乐和薯片"作为整段不是任何
    # goods_name 的子串，必须切成 ["可乐", "薯片"] 才能分别命中可口可乐 / 乐事薯片。
    stop = (
        "多少钱", "多少", "有没有", "怎么", "什么", "推荐", "吃的", "喝的", "在哪",
        "和", "或", "或者", "还是", "还有",
    )
    qw_re = "|".join(re.escape(w) for w in stop)
    chunks = re.split(qw_re, msg or "")
    tokens: list[str] = []
    for ch in chunks:
        tokens.extend(re.findall(r"[一-鿿]{2,}", ch))
    tokens = [t for t in tokens if t not in stop]
    if not tokens:
        return [], []

    matched_cats: list[int] = []
    matched_goods: list[dict] = []
    seen_cids: set[int] = set()
    seen_gids: set = set()
    for cat in categories:
        cid = cat.get("id")
        if not cid:
            continue
        try:
            r = await execute_tool("food.list", {"category_id": cid})
        except Exception:
            continue
        items = (r.get("data") or {}).get("data") or [] if isinstance(r, dict) else []
        cat_has_match = False
        for it in items:
            if not isinstance(it, dict):
                continue
            gn = (it.get("goods_name") or "").strip()
            if not gn or not any(t in gn for t in tokens):
                continue
            cat_has_match = True
            gid = it.get("id")
            if gid in seen_gids:
                continue
            seen_gids.add(gid)
            matched_goods.append({
                "category_id": cid,
                "category_name": cat.get("name"),
                "goods_id": gid,
                "goods_name": gn,
                "sale_price": it.get("sale_price"),
                "price_info": it.get("price_info") or [],
            })
        if cat_has_match and cid not in seen_cids:
            seen_cids.add(cid)
            matched_cats.append(cid)
    return matched_cats, matched_goods


async def _try_fast_path(user_message: str, context: dict | None, intent: str) -> dict | None:
    """
    尝试快速路径：从 skills/{intent}/fast_paths.json 加载规则，直调工具。
    """
    from engine.skill_loader import load_fast_paths
    fast_path_rules = load_fast_paths(intent)
    if not fast_path_rules:
        return None

    ctx = context or {}
    msg = user_message.lower()
    clean_msg = msg.split("[上下文")[0].strip() if "[上下文" in msg else msg

    # 纠正语气 → 跳过快速路径，让 ReAct 理解上下文
    correction_patterns = ["不是", "说的是", "我是问", "我问的是", "我指的是"]
    if any(p in clean_msg for p in correction_patterns) and len(clean_msg) > 6:
        return None

    for rule in fast_path_rules:
        keywords = rule.get("keywords", [])
        required_ctx = rule.get("required_context", [])
        tool_name = rule.get("tool", "")
        args_template = rule.get("args", {})

        if any(kw in clean_msg for kw in keywords):
            if all(ctx.get(k) for k in required_ctx):
                args = _resolve_args(args_template, ctx, clean_msg)
                result = await execute_tool(tool_name, args)
                if result["success"]:
                    data = result["data"]
                    result_type = rule.get("result_type", "summary")

                    if result_type == "rag":
                        # RAG chunk 结果：单条且够短才直接返回，否则落回 ReAct
                        chunks = data.get("chunks", [])
                        if chunks:
                            answer = "\n".join(c["content"] for c in chunks[:3])
                            logger.info(f"快速路径命中: {tool_name} ({len(chunks)} chunks)")
                            if len(chunks) == 1 and len(answer) < 200:
                                return {
                                    "answer": answer,
                                    "tool_calls": [{"tool": tool_name, "args": args, "result": result}],
                                    "success": True,
                                }
                        return None

                    elif result_type == "ticket":
                        # 工单类结果：优先用 summary，没有则用 ticket_no 拼接
                        summary = data.get("summary", "")
                        ticket = data.get("ticket_no", "")
                        answer = summary or f"已帮你报障，工单号 {ticket}，网管马上到"
                        logger.info(f"快速路径命中: {tool_name}")
                        return {
                            "answer": answer,
                            "tool_calls": [{"tool": tool_name, "args": args, "result": result}],
                            "success": True,
                        }

                    elif result_type == "inject":
                        # 注入型：预取 categories 后自动匹配分类并预取 food.list
                        single_turn = bool(rule.get("single_turn", False))
                        inject_items = [{"tool": tool_name, "args": args, "result": result}]
                        upgraded_by_profile = False
                        categories = data.get("data", []) if tool_name == "food.categories" else []
                        # ── 过滤空分类（list 商品数为 0 的 cat 当不存在）──
                        # mock 数据里"饮料/自制饮料/饮料1" 等 cat 为空，LLM 列举时
                        # 把它们当真分类容易让用户期望落空（"有啥饮料？"答出来一查没货）。
                        # 过滤掉空 cat 后 LLM 看到的就是真有商品的分类。
                        if categories and tool_name == "food.categories":
                            list_results = await asyncio.gather(*[
                                execute_tool("food.list", {"category_id": c["id"]})
                                for c in categories if c.get("id")
                            ], return_exceptions=True)
                            non_empty: list[dict] = []
                            for c, lr in zip(categories, list_results):
                                if isinstance(lr, Exception):
                                    continue
                                items = (lr.get("data") or {}).get("data") or [] if isinstance(lr, dict) else []
                                if items:
                                    non_empty.append(c)
                            if len(non_empty) < len(categories):
                                logger.info(f"过滤空分类: {len(categories)} → {len(non_empty)}")
                                # 替换 inject 的 categories 工具结果（避免污染 cache，深拷贝）
                                import copy as _copy
                                filtered_result = _copy.deepcopy(result)
                                fd = filtered_result.get("data") if isinstance(filtered_result, dict) else None
                                if isinstance(fd, dict):
                                    fd["data"] = non_empty
                                inject_items[0] = {"tool": tool_name, "args": args, "result": filtered_result}
                                categories = non_empty
                        if categories:
                            # 1) 从用户消息匹配分类（原逻辑，non-single_turn）
                            match_src = clean_msg
                            matched_cats = _match_categories(match_src, categories) if not single_turn else []
                            # 1.5) 按真实 goods_name 扫描精确匹配商品（独立于 _match_categories
                            #      的语义映射）。即便 _match_categories 命中分类，那分类的
                            #      cat name 跟 goods 实际所在 cat 也常不一致（如 mock 把可乐
                            #      放在"零食"，但 _CATEGORY_KEYWORDS 把"可乐"映射到"饮料"
                            #      分类，inject 出来的是错的 cat list）。
                            #      这里从真实 data 派生 cat + 精确匹配商品，inject 给 LLM
                            #      让它一眼看到答案。
                            extra_matched_goods: list = []
                            if not single_turn:
                                extra_cats, extra_matched_goods = await _match_goods_by_name(match_src, categories)
                                # 合并 extra_cats 到 matched_cats（去重）
                                _existing = set(matched_cats)
                                for ec in extra_cats:
                                    if ec not in _existing:
                                        matched_cats.append(ec)
                                        _existing.add(ec)
                                if extra_matched_goods:
                                    logger.info(
                                        f"按商品名补匹配 {len(extra_cats)} 个分类 / "
                                        f"{len(extra_matched_goods)} 个商品"
                                    )
                            # 2) single_turn 场景：如果画像里有具体商品词，按画像匹配分类，追加 list
                            #    避免画像提 "可乐/薯片" 却只 inject categories 让 LLM 编价格
                            if single_turn and not matched_cats:
                                user_memory = (ctx.get("user_memory") or "").strip()
                                # 修：_CATEGORY_KEYWORDS.values() 是 (triggers, substrs) tuple
                                # 取 triggers 段做匹配（之前 `for kw in kws` 会把 list 当 str 比较 raise TypeError）
                                if user_memory and any(
                                    kw in user_memory
                                    for triggers, _ in _CATEGORY_KEYWORDS.values()
                                    for kw in triggers
                                ):
                                    matched_cats = _match_categories(user_memory, categories)
                                    if matched_cats:
                                        upgraded_by_profile = True
                                        single_turn = False
                            if matched_cats:
                                list_tasks = [
                                    execute_tool("food.list", {"category_id": cid})
                                    for cid in matched_cats
                                ]
                                list_results = await asyncio.gather(*list_tasks)
                                for cid, lr in zip(matched_cats, list_results):
                                    inject_items.append({
                                        "tool": "food.list",
                                        "args": {"category_id": cid},
                                        "result": lr,
                                    })
                                logger.info(f"快速路径追加预取: {len(matched_cats)} 个分类商品")
                            # 把精确匹配商品列表也 inject——LLM 一眼看到答案，
                            # 不需要再在大 list 里搜（实测 LLM 在长 list 漏率高）
                            if extra_matched_goods:
                                inject_items.append({
                                    "tool": "food.find_by_name",
                                    "args": {"name": match_src},
                                    "result": {
                                        "success": True,
                                        "data": {"data": extra_matched_goods},
                                    },
                                })
                                logger.info(
                                    f"快速路径精确匹配商品 inject: {len(extra_matched_goods)} 个"
                                )

                            # ── 代码层模板渲染（终极反幻觉）──
                            # 价格问询句式 + 匹配到精确商品 → 直接代码拼 answer，跳过 LLM。
                            # 防 LLM 在数据上自由发挥（漏答 / 加修饰词 / 编规格）。
                            is_price_query = any(
                                kw in clean_msg for kw in ("多少钱", "多少", "几钱", "几块")
                            )
                            if is_price_query and extra_matched_goods:
                                rendered = _render_goods_answer(extra_matched_goods)
                                if rendered:
                                    logger.info(
                                        f"快速路径模板渲染: {len(extra_matched_goods)} 个商品"
                                    )
                                    set_path_type("fast_path_template")
                                    return {
                                        "answer": rendered,
                                        "tool_calls": [{
                                            "tool": "food.find_by_name",
                                            "args": {"name": match_src},
                                            "result": {
                                                "success": True,
                                                "data": {"data": extra_matched_goods},
                                            },
                                        }],
                                        "success": True,
                                    }
                        logger.info(
                            f"快速路径预注入: {tool_name}"
                            + (" [single_turn]" if single_turn else "")
                            + (" [profile_upgraded]" if upgraded_by_profile else "")
                        )
                        return {"_inject_list": inject_items, "_single_turn": single_turn}

                    else:
                        # "summary"（默认）：adapter 已生成 summary 字段
                        summary = data.get("summary", "")
                        if summary:
                            logger.info(f"快速路径命中: {tool_name}")
                            set_path_type("fast_path")
                            return {
                                "answer": summary,
                                "tool_calls": [{"tool": tool_name, "args": args, "result": result}],
                                "success": True,
                            }
    return None


# ─────────────────────────────────────────────
# 预取：零延迟回答 + RAG
# ─────────────────────────────────────────────

async def _prefetch_context(
    user_message: str, available_tools: list[dict], context: dict | None, intent: str,
    history: list[tuple[str, str]] | None = None,
) -> dict | None:
    """
    预取参考内容，注入单次推理。优先级：
    1. instant_answers.json 本地参考答案（零 LLM 延迟）
    2. RAG 检索结果（Dify 知识库）

    追问场景下（history 非空 + 短语命中），RAG query 改写成自包含形式，
    避免 "还有吗" / "联机的" 这类单独做 query 召回质量差。
    """
    from engine.skill_loader import load_instant_answers
    ia = load_instant_answers(intent)

    msg = user_message.lower().split("[上下文")[0].strip()

    # ── 1. 本地参考答案 ──
    ref = None
    if ia:
        exact = ia.get("exact", {})
        if msg in exact:
            ref = _pick_answer(exact[msg])
        else:
            for entry in ia.get("fuzzy", []):
                if "keywords_all" in entry:
                    slots = entry["keywords_all"]
                    if slots and all(any(kw in msg for kw in slot) for slot in slots):
                        ref = _pick_answer(entry.get("answer"))
                        break
                elif any(kw in msg for kw in entry.get("keywords", [])):
                    ref = _pick_answer(entry.get("answer"))
                    break

    if ref:
        logger.info("本地参考答案命中")
        return {"tool": "local_knowledge", "content": ref, "result": {"success": True, "data": {"source": "local"}}}

    # ── 2. RAG 检索 ──
    tool_names = [t["name"] for t in available_tools]
    rag_tool = next((n for n in ["rag.game", "rag.faq"] if n in tool_names), None)

    # 追问 query 改写（history 非空 + 短语匹配时触发）
    rag_query = _rewrite_rag_query(user_message, history, intent)
    if rag_query != user_message.strip():
        logger.info(f"追问 query rewrite: {user_message!r} → {rag_query!r}")

    # [Q9 #498] game RAG 画像驱动：用 user_memory 的 main_games / preferred_genres
    # 改写 query，提升 LightRAG 召回 user 兴趣相关 chunks 的几率（典型例：
    # 原 query "推荐个游戏" → "推荐个游戏 主玩 CS2 喜欢 FPS"）。
    if rag_tool == "rag.game" and context:
        rag_query = _personalize_game_query(
            rag_query,
            context.get("_user_main_games") or [],
            context.get("_user_preferred_genres") or [],
        )

    if rag_tool:
        result = await execute_tool(rag_tool, {"query": rag_query})
        chunks: list = []
        if result["success"]:
            chunks = result["data"].get("chunks", []) or []
            # [Q9 #498] 拿到 chunks 后按用户兴趣硬重排：content 命中 main_games
            # 或 preferred_genres 任一 substring → 排前（稳定排序）
            if rag_tool == "rag.game" and chunks and context:
                chunks = _rerank_game_chunks(
                    chunks,
                    context.get("_user_main_games") or [],
                    context.get("_user_preferred_genres") or [],
                )

        # 兜底：game 意图抽象 query（"推荐个游戏""有啥好玩的"等）原 query 无命中时，
        # 换广义 query 再查一次，让 single_shot 有内容可用，避免掉进 ReAct 返空。
        if rag_tool == "rag.game" and not chunks and _is_abstract_game_query(msg):
            fb_query = "网吧热门排行"
            fb_result = await execute_tool(rag_tool, {"query": fb_query})
            if fb_result["success"]:
                fb_chunks = fb_result["data"].get("chunks", []) or []
                if fb_chunks:
                    chunks = fb_chunks
                    result = fb_result
                    logger.info(f"RAG 预取兜底: rag.game 原 query 空，换 '{fb_query}' 命中 {len(fb_chunks)} chunks")

        # 二级兜底：追问 rewrite 后仍然空，换广义 query（追问本身就意味着用户还在聊同主题）
        if rag_tool == "rag.game" and not chunks and rag_query != msg:
            fb_query = "网吧热门排行"
            fb_result = await execute_tool(rag_tool, {"query": fb_query})
            if fb_result["success"]:
                fb_chunks = fb_result["data"].get("chunks", []) or []
                if fb_chunks:
                    chunks = fb_chunks
                    result = fb_result
                    logger.info(f"RAG 追问兜底: rewrite {rag_query!r} 空，换 '{fb_query}' 命中 {len(fb_chunks)} chunks")

        if chunks:
            parts = []
            for c in chunks[:3]:
                src = c.get("source", "")
                text = c["content"]
                parts.append(f"[来源: {src}]\n{text}" if src else text)
            content = "\n\n".join(parts)
            logger.info(f"RAG 预取命中: {rag_tool} ({len(chunks)} chunks)")
            return {"tool": rag_tool, "content": content, "result": result}

        # game 兜底：RAG 全空但能识别到 catalog 类目（"肉鸽类"/"剧情类" 等），
        # 用 catalog 伪装成 prefetch content，让 _single_shot 接管走 catalog 注入路径，
        # 避免回退 ReAct 时没有 catalog_block → LLM 走 skill.md "我不太确定" 兜底。
        if rag_tool == "rag.game" and intent == "game":
            cat_for_fallback = _detect_game_category(user_message, intent, history)
            if cat_for_fallback:
                logger.info(f"RAG 空但 catalog 识别到类目 {cat_for_fallback}，走 catalog-only 兜底")
                return {
                    "tool": rag_tool,
                    "content": f"[本地知识库未召回相关 chunks，但已识别用户类目意图: {cat_for_fallback}，按 catalog 推荐]",
                    "result": {"success": True, "data": {"chunks": [], "source": "catalog_fallback"}},
                }

    return None


_ABSTRACT_GAME_PATTERNS = (
    "推荐", "好玩", "什么游戏", "啥游戏", "随便", "看你的",
    "打点什么", "玩点什么", "来点", "有啥可以", "有什么可以",
)


def _is_abstract_game_query(msg: str) -> bool:
    """抽象游戏 query：用户没给类型、等 AI 兜底推荐。
    命中则启用 rag.game 广义兜底查询。"""
    return any(p in msg for p in _ABSTRACT_GAME_PATTERNS)


# ─────────────────────────────────────────────
# 单次推理模式
# ─────────────────────────────────────────────

async def _single_shot(
    system_prompt: str,
    user_message: str,
    context: dict | None,
    prefetch_data: dict,
    intent: str = "",
    history: list[tuple[str, str]] | None = None,
) -> dict | None:
    """
    RAG 预取有数据时，1 次 LLM 调用直接生成回复（跳过 ReAct）。
    """
    rag_content = prefetch_data["content"]
    rag_tool = prefetch_data["tool"]

    # 有历史 / 追问 → 宽松 prompt：数值类严格 + 推荐类走 skill.md 规则 + 不重复历史
    # 首次问 → 严格 prompt：RAG 数据权威（防 LLM 用训练数据答配置/价格）
    is_followup = _is_followup_query(user_message, history)
    already_recommended: list[str] = (
        _extract_already_recommended(history) if intent == "game" and history else []
    )

    # 同时屏蔽 RAG content 和 history 里的游戏名。单看硬约束 prompt 压不住
    # LLM 从 RAG chunks / 历史对话中抄名字的冲动。
    rag_content = _scrub_game_names(rag_content, already_recommended)

    # game intent：从 catalog 动态注入本轮候选游戏（skill.md 不再列游戏名）
    catalog_block = ""
    if intent == "game":
        detected = _detect_game_category(user_message, intent, history)
        if detected:
            games = _catalog_games(detected, exclude=already_recommended)
            in_cat = games["primary"] + games["backup"]  # 类目内剩余
            # 跨类目兜底：类目内不够 3 款时从其他类目 primary 补齐
            cross = []
            if len(in_cat) < 3:
                seen_lower = {n.lower() for n in in_cat} | {r.lower() for r in already_recommended}
                for cat_name, cat_data in _load_catalog().get("categories", {}).items():
                    if cat_name == detected:
                        continue
                    for g in cat_data.get("primary", []):
                        if g.lower() not in seen_lower:
                            cross.append(g)
                            seen_lower.add(g.lower())
                            if len(cross) >= 6:
                                break
                    if len(cross) >= 6:
                        break

            in_cat_str = "、".join(in_cat) or "（类目内耗尽）"
            cross_str = "、".join(cross) or ""
            catalog_block = (
                f"\n\n[本轮候选游戏｜类目: {detected}]\n"
                f"可选（优先从这里选 3 款）：{in_cat_str}"
                + (f"\n跨类目兜底（类目内凑不齐 3 款时用）：{cross_str}" if cross_str else "")
                + "\n**硬性规则**：\n"
                "1. 本轮推的 3 款游戏名只能从上面『可选』或『跨类目兜底』里挑\n"
                "2. 绝不自己编造名字（像『暗魂：不朽』『死神来了：审判者』这种拼副标的都是假的）\n"
                "3. 用户若说『除了 X』则避开 X 同类"
            )

    dedup_block = ""
    if (history or is_followup) and already_recommended:
        dedup_block = (
            "\n\n**硬性约束（最高优先级）**：本次对话已经推荐过"
            f" {'、'.join(already_recommended)}。"
            "禁止在本轮回复中再次出现这些名字。若用户在追问（'还有吗'/'再来 3 个'/'别的'），"
            "必须给全新的、不在上面列表里的游戏。"
        )

    # catalog_block 有 → game 推荐类：只用 catalog 做权威，RAG 内容丢弃
    # （本地/噪声 KB 的 chunks 会含大量编造游戏名，prompt 再强也压不住 LLM 抄袭，
    #  釜底抽薪直接不给 LLM 看）
    # catalog_block 无 → 其他 intent（faq/billing/etc）走 RAG 权威
    if catalog_block:
        compact_prompt = f"""{system_prompt}
{catalog_block}

规则:
- **游戏名只能**从"本轮候选游戏"的主推/备选里选 3 款，别的游戏名一律不许出现
- 一句话推一款，3 款连成串，不列表
- 用"你"不用"您"，口语化{dedup_block}"""
    elif history or is_followup:
        compact_prompt = f"""{system_prompt}

以下是本店知识库检索到的参考资料:
{rag_content}

规则:
- 配置/价格/版本/型号/数值 等**具体数据**必须原样用上面资料，不得改数字
- 推荐类按 skill 提示里的业务规则 + 对话历史回答；若历史已聊过主题，本轮是追问，直接补新内容，别反问
- 若用户说"除了 X"，本轮推荐绝不能包含 X 或同类
- 用"你"不用"您"，口语化，简洁{dedup_block}"""
    else:
        compact_prompt = f"""{system_prompt}

以下是本店知识库提供的权威资料，所有数据以此为准:
{rag_content}

规则:
- 回答只能基于上面的资料，其中的型号、数字、配置、价格等必须原样引用
- 你的训练数据可能有不同的数值，忽略它们，只用上面资料里的
- 如果资料中没有相关信息，就说"这个我不太确定，你可以问前台"
- 用"你"不用"您"，口语化，简洁，不超过3句话"""

    ctx_parts: list[str] = []
    if context:
        # site_id 不暴露给 LLM（工具层从 env 自注入）
        ctx_parts.extend(
            f"- {k}: {v}" for k, v in context.items() if v and k != "site_id"
        )
    ctx_str = "\n".join(ctx_parts)

    messages = [{"role": "system", "content": compact_prompt}]
    if ctx_str:
        messages.append({"role": "user", "content": f"[上下文]\n{ctx_str}"})
    if history:
        # 注意：不 scrub history 里的游戏名。尝试过 v4 scrub 后 LLM 把占位符
        # "[已推过]" 当游戏名复读到回复里（"《[已推过]》是一款..."）。
        # 只 scrub rag_content + 硬约束 prompt 列出已推名，体验更稳。
        for role, content in history[-6:]:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_message})

    try:
        # 默认创意类提高 temp；但 game + catalog 场景强制低 temp，
        # 让 LLM 严格 follow 候选列表而不是自由发挥编游戏名
        if intent == "game" and catalog_block:
            temp = 0.2
        elif intent in _NO_CACHE_INTENTS:
            temp = 0.7
        else:
            temp = 0.3
        llm = await get_llm(temperature=temp, json_mode=False)
        t0 = time.monotonic()
        resp = await llm.ainvoke(messages)
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        answer = resp.content.strip()
        usage = resp.response_metadata.get("usage", {}) if hasattr(resp, "response_metadata") else {}
        track_llm_call(
            model=getattr(llm, "model", ""),
            provider="ollama" if hasattr(llm, "base_url") else "deepseek",
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            duration_ms=elapsed_ms,
            purpose="single_shot",
        )
        # Post-processing：game + catalog 场景下 LLM 必须推至少 1 款真实游戏名，
        # 否则短 query（"有啥游戏"/"联机"）下 LLM 会复读 skill.md 尾巴反问跳过推荐。
        # 未命中白名单 → 触发一轮 nudge 强制重试（只针对 game+catalog 场景）。
        def _has_any_game_name(text: str) -> bool:
            return bool(_GAME_NAME_RE.search(text)) if text else False

        if answer and not _looks_like_cot(answer):
            if intent == "game" and catalog_block and not _has_any_game_name(answer):
                logger.warning(
                    f"single_shot LLM 未推任何白名单游戏（仅反问/复读？）answer={answer!r}，"
                    "注入 nudge 强制重试一轮"
                )
                messages.append({"role": "assistant", "content": answer})
                messages.append({
                    "role": "user",
                    "content": (
                        "你刚才没推荐具体游戏，只说反问句。这不允许。"
                        "现在严格按上面 [本轮候选游戏] 里的名字选 3 款，"
                        "按 `{游戏A} 适合 {理由A}，{游戏B} 适合 {理由B}，还有 {游戏C}` 格式输出，"
                        "游戏名从候选里原样取，不编，不列表，不加副标。"
                    ),
                })
                resp2 = await llm.ainvoke(messages)
                answer2 = resp2.content.strip()
                if answer2 and not _looks_like_cot(answer2) and _has_any_game_name(answer2):
                    logger.info("single_shot nudge 重试成功")
                    answer = answer2

            logger.info(f"单次推理模式: {rag_tool}")
            set_path_type("single_shot")
            return {
                "answer": answer,
                "tool_calls": [{"tool": rag_tool, "args": {"query": user_message}, "result": prefetch_data["result"]}],
                "success": True,
            }
        if answer:
            logger.warning(
                f"单次推理 answer 疑似 CoT 漏出：{answer[:40]!r}，回退 ReAct"
            )
    except Exception as e:
        logger.warning(f"单次推理失败，回退 ReAct: {e}")

    return None


# ─────────────────────────────────────────────
# ReAct 主循环
# ─────────────────────────────────────────────

async def run_react_agent(
    system_prompt: str,
    user_message: str,
    available_tools: list[dict],
    context: dict | None = None,
    intent: str = "",
    history: list[tuple[str, str]] | None = None,
    stream_queue: "asyncio.Queue | None" = None,
) -> dict:
    """
    通用 ReAct Agent 执行器。

    每轮：
    1. LLM 生成 thought + action (tool_call 或 final_answer)
    2. 如果是 tool_call → 执行工具 → 将结果追加到对话
    3. 如果是 final_answer → 返回结果
    4. 超过 max_iterations 轮 → 强制返回

    max_iterations 和 fallback_message 从 skills/{intent}/config.json 加载。

    Args:
        history: 最近 N 轮对话，格式 [("user", "..."), ("assistant", "..."), ...]

    Returns:
        {"answer": str, "tool_calls": list[dict], "success": bool}
    """
    from engine.skill_loader import load_skill_config

    cfg = load_skill_config(intent) if intent else {}
    max_iter = cfg.get("max_iterations", MAX_ITERATIONS_DEFAULT)
    fallback_message = cfg.get("fallback_message", "稍等一下，有点忙，你也可以去前台问~")

    # ── 响应级缓存 + 并发去重 ──
    resp_cache_key = _response_cache_key(intent, user_message, context)
    if resp_cache_key:
        cached = _get_response_cache(resp_cache_key)
        if cached:
            logger.info(f"响应缓存命中: intent={intent}")
            set_path_type("response_cache")
            return cached
        # 并发去重：如果有相同请求正在处理，等它完成后直接用缓存
        if resp_cache_key in _inflight_locks:
            logger.info(f"并发去重: 等待同 key 在途请求完成 intent={intent}")
            dedup_result = await _wait_inflight(resp_cache_key)
            if dedup_result:
                set_path_type("response_cache")
                return dedup_result
        # 标记当前请求为在途
        _inflight_locks[resp_cache_key] = asyncio.Event()

    def _cache_and_return(result: dict) -> dict:
        if resp_cache_key and result.get("success"):
            # billing 不在线结果不缓存（临时状态，缓存会导致恢复后仍返回旧结果）
            tool_calls = result.get("tool_calls", [])
            has_offline = any(
                tc.get("tool", "").startswith("billing.") and
                tc.get("result", {}).get("data", {}).get("online") is False
                for tc in tool_calls
            )
            if not has_offline:
                _set_response_cache(resp_cache_key, result)
        # 通知等待的并发请求
        if resp_cache_key and resp_cache_key in _inflight_locks:
            _inflight_locks[resp_cache_key].set()
            _inflight_locks.pop(resp_cache_key, None)
        return result

    # ── 快速路径 ──
    inject_list = None
    single_turn_inject = False
    fast_result = await _try_fast_path(user_message, context, intent)
    if fast_result:
        if fast_result.get("_inject_list"):
            inject_list = fast_result["_inject_list"]
            single_turn_inject = bool(fast_result.get("_single_turn"))
        elif fast_result.get("_inject"):
            inject_list = [{"tool": fast_result["tool"], "args": fast_result["args"], "result": fast_result["result"]}]
        else:
            return _cache_and_return(fast_result)

    # ── 预取路径 ──
    prefetch_data = await _prefetch_context(user_message, available_tools, context, intent, history)

    # ── 本地参考答案直接返回（不经 LLM 改写，避免篡改数据）──
    if prefetch_data and prefetch_data.get("tool") == "local_knowledge":
        logger.info("本地参考答案直出")
        set_path_type("instant_answer")
        return _cache_and_return({
            "answer": prefetch_data["content"],
            "tool_calls": [{"tool": "local_knowledge", "args": {}, "result": prefetch_data["result"]}],
            "success": True,
        })

    # ── 单次推理模式（RAG 内容需 LLM 生成回复）──
    if prefetch_data:
        single_result = await _single_shot(system_prompt, user_message, context, prefetch_data, intent, history)
        if single_result:
            return _cache_and_return(single_result)

    # ── 正常 ReAct 路径 ──
    # 创意类意图略微提升 temperature（但 json_mode 下不能太高，避免 JSON 格式坏）
    react_temp = 0.5 if intent in _NO_CACHE_INTENTS else 0.2
    llm = await get_llm(temperature=react_temp, json_mode=True)

    tools_desc = "\n".join(
        f"- {t['name']}({', '.join(t.get('params', []))}): {t['description']}"
        for t in available_tools
    )
    tool_names = [t["name"] for t in available_tools]

    react_system = f"""{system_prompt}

工具: {tools_desc}

JSON格式三选一:
调工具: {{"thought":"想法","action":"tool_call","tool":"工具名","args":{{"参数":"值"}}}}
并行调多个工具: {{"thought":"想法","action":"parallel_tool_calls","calls":[{{"tool":"工具名1","args":{{}}}},{{"tool":"工具名2","args":{{}}}}]}}
最终回复: {{"thought":"想法","action":"final_answer","answer":"回复内容"}}

规则: 用真实数据，最多{max_iter}轮。用"你"不用"您"，口语化，不暴露工具名/JSON。"""

    messages = [{"role": "system", "content": react_system}]

    if context:
        # site_id 不暴露给 LLM（工具层从 env 自注入），上下文里也别透出去
        ctx_items = {k: v for k, v in context.items()
                     if v and not k.startswith("_") and k != "site_id"}
        ctx_str = "\n".join(f"- {k}: {v}" for k, v in ctx_items.items())
        if ctx_str:
            messages.append({"role": "user", "content": f"[上下文信息]\n{ctx_str}"})

    if history:
        for role, content in history[-6:]:
            messages.append({"role": role, "content": content})

    messages.append({"role": "user", "content": user_message})

    tool_calls_log = []

    # 快速路径注入：把已执行的工具结果直接注入上下文，省一轮 LLM
    if inject_list:
        for inj in inject_list:
            inj_tool = inj["tool"]
            inj_args = inj["args"]
            inj_result = inj["result"]
            # [D2] food.list 工具结果按用户画像硬 filter+排序（剔除 dislike、likes 排前）
            if inj_tool == "food.list" and context:
                _likes = context.get("_user_food_likes") or []
                _dislikes = context.get("_user_food_dislikes") or []
                if _likes or _dislikes:
                    inj_result = _filter_food_by_prefs(inj_result, _likes, _dislikes)
            fake_call = json.dumps(
                {"thought": f"已预取 {inj_tool} 结果", "action": "tool_call", "tool": inj_tool, "args": inj_args},
                ensure_ascii=False,
            )
            messages.append({"role": "assistant", "content": fake_call})
            # 先按工具名裁剪噪声字段，再按上限截断；避免截断切掉价格 JSON 导致幻觉
            compact_result = _compact_tool_result(inj_tool, inj_result)
            result_str = json.dumps(compact_result, ensure_ascii=False, default=str)
            if len(result_str) > 6000:
                result_str = result_str[:6000] + "..."
            messages.append({"role": "user", "content": f"[工具 {inj_tool} 返回]\n{result_str}"})
            tool_calls_log.append({"tool": inj_tool, "args": inj_args, "result": inj_result})

    # 有预取 RAG 结果，注入后直接走 final_answer 轮
    if prefetch_data:
        rag_tool = prefetch_data["tool"]
        rag_content = prefetch_data["content"]
        fake_call = json.dumps(
            {"thought": f"已有 {rag_tool} 检索结果", "action": "tool_call", "tool": rag_tool, "args": {"query": user_message}},
            ensure_ascii=False,
        )
        messages.append({"role": "assistant", "content": fake_call})
        messages.append({"role": "user", "content": f"[工具 {rag_tool} 返回]\n{rag_content}"})
        tool_calls_log.append({
            "tool": rag_tool,
            "args": {"query": user_message},
            "result": prefetch_data["result"],
        })

    if inject_list:
        set_path_type("react_inject_single" if single_turn_inject else "react_inject")
    elif prefetch_data:
        set_path_type("react_prefetch")
    else:
        set_path_type("react")

    # 所有 inject 路径都加反幻觉锚点：LLM 只能用工具返回里真实存在的商品
    if inject_list:
        def _inject_has_items(inj: dict) -> bool:
            if inj.get("tool") != "food.list":
                return False
            # execute_tool 包一层: {"success": True, "data": {raw_upstream}}
            # raw_upstream 一般是 {"code":200, "data":[items]} 或直接 [items]
            outer = inj.get("result", {})
            if not isinstance(outer, dict):
                return False
            payload = outer.get("data")
            if isinstance(payload, list):
                return len(payload) > 0
            if isinstance(payload, dict):
                inner = payload.get("data")
                if isinstance(inner, list):
                    return len(inner) > 0
            return False

        has_items = any(_inject_has_items(inj) for inj in inject_list)
        anti_halluc_common = (
            "【硬规则】回复必须严格对应上面工具返回的 data：\n"
            "1) 只能列出 data 里**实际出现**的 goods_name 和 category.name，"
            "不要补充其他品牌/口味/分类。data 里没出现的商品名（比如'绿茶''桂花乌龙''薯片''红豆包'等）"
            "**一个字也不许写**，违反就是幻觉。\n"
            "2) 禁止把'A 的价格'说成'B 的价格'。用户问某个商品（比如'汽水多少钱'），"
            "data 里没有精确同名的就老实说'没看到汽水，饮料里有 X 和 Y，要哪个'，"
            "绝对不要拿个不相关的商品（阳光橙、碳酸饮料、其他品牌）顶上，"
            "也不要编'冰镇/常温'这类 data 里没有的规格。\n"
            "3) 不要写编号列表（1. / 2. / 3.），改口语连贯叙述。\n"
        )
        if has_items:
            anti_halluc = anti_halluc_common + (
                "4) 每件商品的 sale_price **必须紧挨着它自己的 goods_name 出现在回复里**，"
                "像'公仔面 5.69元、果冻 10元、益达 10元'这样逐件写全。\n"
                "   — 禁止把几件商品合并成同一个价格（'都是 X 元'/'也是 X 元'）；\n"
                "   — 禁止只写活动文案省略价格（'都是满10减1.1活动'不带单价是不够的）；\n"
                "   — 禁止四舍五入、换算或发明价格；\n"
                "   — activity_text 必须绑在它所属的那一件 goods_name 后面，不要拿出来当多件的共同属性。\n"
                "5) 有 price_info 时，规格价来自 price_info 里的 specification+sale_price 对，"
                "整类商品的规格价都要列全（别只报其中一两个）。\n"
                "6) **数量要求**：data 里返回几件就列几件，**严格按 data 的顺序从第 1 件开始挨个列**，一件也不许漏、不许跳。"
                "用户问分类清单（'有零食吗'/'有什么饮料'），回复的是商品而不是分类。\n"
                "违反任一条即为幻觉。"
            )
        else:
            # 只有 categories 没有商品：禁止任何价格/商品名
            anti_halluc = anti_halluc_common + (
                "4) 这次工具只返回了**分类列表**，没有具体商品数据。回复**只能列分类名**，"
                "**绝对禁止**写任何价格数字或具体商品名——写了就是幻觉。\n"
                "   正确示范：'咱这儿有饮料、零食、面包，你想看哪个？'\n"
                "   错误示范（不许）：'咱这儿有绿茶 5元、薯片 7元'——data 里没有这些数据。\n"
                "违反任一条即为幻觉。"
            )
        if single_turn_inject:
            messages.append({
                "role": "user",
                "content": (
                    "基于以上工具结果直接给用户回复（必须 action=final_answer），禁止再调工具。"
                    + anti_halluc
                ),
            })
            effective_max_iter = 1
        else:
            messages.append({"role": "user", "content": anti_halluc})
            effective_max_iter = max_iter
    else:
        effective_max_iter = max_iter

    for i in range(effective_max_iter):
        t0 = time.monotonic()
        resp = await llm.ainvoke(messages)
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        raw = resp.content
        usage = resp.response_metadata.get("usage", {}) if hasattr(resp, "response_metadata") else {}
        track_llm_call(
            model=getattr(llm, "model", ""),
            provider="ollama" if hasattr(llm, "base_url") else "deepseek",
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            duration_ms=elapsed_ms,
            purpose=f"agent_react_round_{i+1}",
        )

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = _extract_json_object(raw)
            if parsed is None:
                # LLM 吐了自然语言/CoT（非 JSON）→ 伪造空 final_answer 走下面 nudge 分支，
                # 绝不把 raw 原文当成回复返给用户
                logger.warning(
                    f"ReAct 第 {i+1} 轮未产出合法 JSON（raw 首 80: {raw[:80]!r}），走 nudge"
                )
                parsed = {"action": "final_answer", "answer": ""}

        action = parsed.get("action", "final_answer")
        thought = parsed.get("thought", "")

        if action == "final_answer":
            answer = parsed.get("answer", "") or ""
            # 防御：answer 字段本身是 CoT 漏出（thought 串进 answer），视为空走 nudge
            if _looks_like_cot(answer):
                logger.warning(
                    f"ReAct 第 {i+1} 轮 answer 疑似 CoT 漏出：{answer[:40]!r}，视为空"
                )
                answer = ""
            # 空 final_answer 在本轮未达 max_iter 时，强制再试一轮：
            # LLM（尤其是 rag 返空 + 7B 本地模型组合下）容易产出 {"action":"final_answer","answer":""}
            # 让下游 should_capture() 误判为 empty_answer 兜底。
            # 注入 nudge 要求必须有实际内容，再给一次机会。
            if (not answer or not answer.strip()) and i < effective_max_iter - 1:
                logger.warning(f"ReAct 第 {i+1} 轮返空 final_answer，注入 nudge 重试")
                messages.append({"role": "assistant", "content": raw})
                messages.append({
                    "role": "user",
                    "content": (
                        "你的 answer 字段为空。这不允许。"
                        "用你 system prompt 里的业务规则（比如推荐列表、默认兜底）"
                        "或已有工具结果直接给用户实际内容。"
                        "严格 JSON：{\"action\":\"final_answer\",\"answer\":\"实际内容\"}"
                    ),
                })
                continue
            sq = stream_queue or get_stream_queue()
            if sq and answer:
                for char in answer:
                    await sq.put(char)
                # 不推 None sentinel：多 Agent 共享同一队列时，任一 agent 结束
                # 都会让 handle_chat_streaming 提前退出并丢失后续 agent 输出。
                # 队列关闭由 _run_graph() 的 finally 统一处理。
            return _cache_and_return({
                "answer": answer,
                "tool_calls": tool_calls_log,
                "success": True,
            })

        elif action == "tool_call":
            tool_name = parsed.get("tool", "")
            args = parsed.get("args", {})

            if tool_name not in tool_names:
                messages.append({"role": "assistant", "content": raw})
                messages.append({
                    "role": "user",
                    "content": f"工具 {tool_name} 不存在。可用工具: {tool_names}",
                })
                continue

            _inject_context(tool_name, args, context)

            result = await execute_tool(tool_name, args)
            tool_calls_log.append({"tool": tool_name, "args": args, "result": result})

            messages.append({"role": "assistant", "content": raw})
            result_str = json.dumps(result, ensure_ascii=False, default=str)
            if len(result_str) > 1500:
                result_str = result_str[:1500] + "..."
            messages.append({
                "role": "user",
                "content": f"[工具 {tool_name} 返回]\n{result_str}",
            })

        elif action == "parallel_tool_calls":
            calls = parsed.get("calls", [])
            valid_calls = []
            for call in calls:
                tn = call.get("tool", "")
                ta = call.get("args", {})
                if tn in tool_names:
                    _inject_context(tn, ta, context)
                    valid_calls.append((tn, ta))

            if valid_calls:
                results = await asyncio.gather(
                    *(execute_tool(tn, ta) for tn, ta in valid_calls)
                )
                messages.append({"role": "assistant", "content": raw})
                combined_results = []
                for (tn, ta), result in zip(valid_calls, results):
                    tool_calls_log.append({"tool": tn, "args": ta, "result": result})
                    result_str = json.dumps(result, ensure_ascii=False, default=str)
                    if len(result_str) > 1500:
                        result_str = result_str[:1500] + "..."
                    combined_results.append(f"[工具 {tn} 返回]\n{result_str}")
                messages.append({
                    "role": "user",
                    "content": "\n\n".join(combined_results),
                })
        else:
            # 未识别 action：拒绝 thought/raw 兜底（CoT 漏出风险）
            safe_answer = parsed.get("answer", "") or ""
            if _looks_like_cot(safe_answer):
                safe_answer = ""
            if not safe_answer:
                if i < effective_max_iter - 1:
                    logger.warning(
                        f"ReAct 第 {i+1} 轮 action={action!r} 不合法且无干净 answer，nudge 重试"
                    )
                    messages.append({"role": "assistant", "content": raw})
                    messages.append({
                        "role": "user",
                        "content": (
                            f"action={action!r} 不合法。严格用 "
                            "{\"action\":\"final_answer\",\"answer\":\"实际内容\"} 格式直接回复。"
                        ),
                    })
                    continue
                break  # 耗尽 → 下方"超出最大轮次"路径兜底
            return _cache_and_return({
                "answer": safe_answer,
                "tool_calls": tool_calls_log,
                "success": True,
            })

    # 超出最大轮次 → 降级兜底
    last_success = next(
        (tc for tc in reversed(tool_calls_log) if tc.get("result", {}).get("success")),
        None,
    )
    if last_success:
        summary = last_success["result"].get("data", {}).get("summary", "")
        if summary:
            logger.warning(f"ReAct 超出最大轮次({max_iter})，用最后工具结果兜底")
            return _cache_and_return({"answer": summary, "tool_calls": tool_calls_log, "success": True})

    # 有成功的工具数据时，给 LLM 一次额外机会用已有数据生成回复
    successful_tools = [tc for tc in tool_calls_log if tc.get("result", {}).get("success")]
    if successful_tools:
        logger.info(f"ReAct 超出最大轮次({max_iter})，尝试用 {len(successful_tools)} 个成功结果生成回复")
        messages.append({
            "role": "user",
            "content": "部分工具调用失败，但已有一些成功的结果。请根据已有的数据直接回复用户，不要再调用工具。用 {\"action\": \"final_answer\", \"answer\": \"...\"} 格式回复。",
        })
        try:
            resp = await llm.ainvoke(messages)
            parsed = json.loads(resp.content)
            if parsed.get("action") == "final_answer" and parsed.get("answer"):
                logger.warning(f"ReAct 超出最大轮次({max_iter})，用额外一轮生成回复成功")
                return _cache_and_return({"answer": parsed["answer"], "tool_calls": tool_calls_log, "success": True})
        except Exception:
            pass

    logger.warning(f"ReAct 超出最大轮次({max_iter})，使用 config 兜底: {intent}")
    # 兜底也需要释放 inflight 锁（不缓存失败结果）
    if resp_cache_key and resp_cache_key in _inflight_locks:
        _inflight_locks[resp_cache_key].set()
        _inflight_locks.pop(resp_cache_key, None)
    return {
        "answer": fallback_message,
        "tool_calls": tool_calls_log,
        "success": False,
    }
