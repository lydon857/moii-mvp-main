"""
dispatcher 节点 — 根据意图分派 Agent
单意图 → 分派 1 个 Agent
多意图 → 解析出多个意图，分派多个 Agent 并行执行
替代原来的 planner + executor
"""

from __future__ import annotations

import asyncio
import json
import logging

from langchain_core.messages import HumanMessage, AIMessage

import random

from core.llm import get_llm
from core.state import MoiiState, get_last_user_message
from engine.skill_loader import run_skill_agent, list_skills, load_system_responses

logger = logging.getLogger(__name__)


async def _capture_unresolved(state: MoiiState, agent_results: list) -> None:
    """Issue #50 末端兜底采集；任何异常只打日志不传导到主流程。"""
    try:
        from memory.unresolved_store import save_unresolved_question, should_capture
    except Exception as e:
        logger.warning("unresolved_store import failed: %s", e)
        return

    site_id = state.get("site_id") or ""
    if not site_id:
        # 多店隔离硬约束：没 site_id 干脆不写
        return

    question = get_last_user_message(state)
    if not question:
        return

    for r in agent_results or []:
        intent = r.get("intent", "")
        result = r.get("result") or {}
        reason = should_capture(intent, result)
        if not reason:
            continue
        try:
            await save_unresolved_question(
                site_id=site_id,
                paper_id=state.get("paper_id") or None,
                conversation_id=state.get("conversation_id"),
                question=question,
                intent=intent,
                agent_name=intent,
                trigger_reason=reason,
                agent_response=result.get("answer"),
                tool_calls=result.get("tool_calls"),
            )
        except Exception as e:
            logger.warning("capture_unresolved write failed: %s", e)

import re as _re

# 复合任务连接词 — 命中即视为"非纯记忆指令"，short-circuit 退出让 skill agent 处理 actionable 部分
# review #121 P1（5/18 feiyu）：原 regex 要求前置标点，导致 "记住我喜欢辣然后推荐点零食"
# / "记住我喜欢辣 然后推荐点零食" / "记住我喜欢辣再来杯可乐" 被误判纯记忆吞掉后续。
# 修法：不再要求前置标点。over-catch 副作用可接受：用户在 "记住X" 上下文里说出"然后/
# 再/还/另外/..." 几乎 100% 是接下来要执行另一动作；偶尔单 statement 含"还/再"被
# 误判复合，最差结果是走 dispatcher 而非 short-circuit ack，functional 不损失。
_COMPOUND_TASK_RE = _re.compile(
    r"(?:然后呢|另外问下|顺道|然后|另外|顺便|接着|并且|对了|帮我|再|还)"
)


def _is_pure_memory_command(msg: str) -> bool:
    """判断 user message 是否是"只想让 AI 记住偏好"的纯记忆指令。

    Codex review #121 P2: 复合任务（如"记住我喜欢辣，再推荐点零食"）不能 short-circuit，
    否则 food 推荐请求被吞。

    review #121 P1（5/18 feiyu）：连接词不要求前置标点 — 兼容
    "记住我喜欢辣然后推荐点零食" / "记住我喜欢辣 然后推荐点零食" /
    "记住我喜欢辣再来杯可乐" 三种无标点形式。
    """
    if not msg:
        return True
    return _COMPOUND_TASK_RE.search(msg) is None


def _build_reverse_training_confirmation(facts: list[dict]) -> str:
    """根据 intake 写入的 facts 生成自然的确认话术（不调 LLM）。

    例：facts = [{food, taste_pref, ["辣"]}] → "好嘞，已记下你喜欢辣味~"
        facts = [{food, favorite_drinks, ["可乐","红牛"]}] → "好嘞，已记下你喜欢喝可乐和红牛~"
    """
    import json as _json
    if not facts:
        return "好的，已记下~"
    parts: list[str] = []
    for f in facts:
        category = f.get("category", "")
        key = f.get("key", "")
        raw_val = f.get("value", "")
        value_type = f.get("value_type", "string")
        try:
            val = _json.loads(raw_val) if value_type == "array" and isinstance(raw_val, str) else raw_val
        except (ValueError, TypeError):
            val = raw_val
        joined = "、".join(val) if isinstance(val, list) else str(val)

        if key == "taste_pref":
            parts.append(f"你喜欢{joined}味")
        elif key == "favorite_drinks":
            parts.append(f"你喜欢喝{joined}")
        elif key == "favorite_snacks":
            parts.append(f"你喜欢吃{joined}")
        elif key == "dislike_foods":
            parts.append(f"你不爱{joined}")
        elif key == "preferred_time":
            mapping = {"overnight": "通宵", "evening": "晚上来", "afternoon": "下午来"}
            parts.append(f"你{mapping.get(joined, joined)}的习惯")
        elif key == "main_game":
            parts.append(f"你主玩 {joined}")
        elif key == "preferred_seat":
            parts.append(f"你喜欢坐 {joined}")
        else:
            parts.append(f"{category}.{key}={joined}")
    body = "、".join(parts)
    return f"好嘞，已记下{body}~下次给你针对性的推荐"


async def _fetch_user_facts(paper_id: str | None, site_id: str | None = None) -> dict:
    """[D1+] 拉用户画像 facts dict {category: {key: value}}。

    site_id 传给 memory.get_facts → local scope facts（preferred_seat /
    preferred_zone / demographics）按 site 隔离，防 A 店 fact 泄漏到 B 店
    （PR #128 codex 复审 P1 修复点）；不传则跳过过滤（兼容老 caller）。

    no-op 安全：paper_id 空 / DB 异常 → 返 {}。
    """
    if not paper_id:
        return {}
    try:
        from engine.tool_registry import execute_tool
        args = {"paper_id": paper_id}
        if site_id:
            args["site_id"] = site_id
        result = await execute_tool("memory.get_facts", args)
        if result.get("success"):
            return (result.get("data") or {}).get("facts") or {}
    except Exception as e:
        logger.warning("_fetch_user_facts failed paper_id=%s: %s", paper_id, e)
    return {}


def _format_food_prefs(facts: dict) -> str:
    """[D2] 把 food category facts 拼成短文本，供 food agent prompt 注入。

    返回示例：'口味偏好: 辣味；爱喝: 可乐、红牛；不喜欢: 香菜'
    facts 空或无 food → 返空串。
    """
    food = facts.get("food", {}) or {}
    if not food:
        return ""
    parts: list[str] = []
    mapping = [
        ("taste_pref", "口味偏好"),
        ("favorite_drinks", "爱喝"),
        ("favorite_snacks", "爱吃"),
        ("dislike_foods", "不喜欢"),
    ]
    for key, label in mapping:
        val = food.get(key)
        if not val:
            continue
        if isinstance(val, list):
            val = "、".join(str(v) for v in val)
        parts.append(f"{label}: {val}")
    return "；".join(parts)


def _extract_food_lists(facts: dict) -> tuple[list[str], list[str]]:
    """[D2] 从 facts 拆 (likes, dislikes) — 给 base.py food.list 工具结果硬过滤用。

    likes 含 favorite_snacks + favorite_drinks；dislikes 含 dislike_foods。
    每项保证是 str。空 facts → ([], [])。
    """
    food = facts.get("food", {}) or {}
    def _to_list(v) -> list[str]:
        if not v:
            return []
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
        return [str(v).strip()] if str(v).strip() else []
    likes = _to_list(food.get("favorite_snacks")) + _to_list(food.get("favorite_drinks"))
    dislikes = _to_list(food.get("dislike_foods"))
    return likes, dislikes


async def _inject_food_prefs(context: dict, paper_id: str | None) -> dict:
    """[D2] 给 context 注入 food 画像驱动 filter + 排序所需字段。

    - `user_food_prefs`: 字符串，base.py 会拼进 `[上下文信息]` 段给 LLM 看（软提示）。
    - `_user_food_likes` / `_user_food_dislikes`: list，base.py inject_list 处理
      food.list 工具结果时硬 filter+排序用（下划线开头不暴露给 LLM）。

    food 偏好属 syncable scope（跨店共享），site_id 主要影响 local scope facts
    （preferred_seat 等）；这里传 site_id 不改变 food 行为，但保持调用一致。

    no-op 安全：facts 拉空 / 没 food 维度 → 返原 context 不动。
    """
    if not paper_id:
        return context
    site_id = context.get("site_id", "") if isinstance(context, dict) else ""
    facts = await _fetch_user_facts(paper_id, site_id)
    prefs_text = _format_food_prefs(facts)
    if not prefs_text:
        return context
    likes, dislikes = _extract_food_lists(facts)
    return {
        **context,
        "user_food_prefs": prefs_text,
        "_user_food_likes": likes,
        "_user_food_dislikes": dislikes,
    }


# ── Q9 #498 game RAG 画像驱动 改写+重排 ─────────────────────


def _format_game_prefs(facts: dict) -> str:
    """[Q9] 把 game category facts 拼成短文本，给 game agent prompt 注入。

    返回示例：'主玩: CS2；玩过: APEX、Valorant'
    facts 空或无 game → 返空串。
    """
    game = facts.get("game", {}) or {}
    if not game:
        return ""
    parts: list[str] = []
    mapping = [
        ("main_game", "主玩"),
        ("played_games", "玩过"),
        ("preferred_genre", "偏好类型"),
    ]
    for key, label in mapping:
        val = game.get(key)
        if not val:
            continue
        if isinstance(val, list):
            val = "、".join(str(v) for v in val)
        parts.append(f"{label}: {val}")
    return "；".join(parts)


def _extract_game_lists(facts: dict) -> tuple[list[str], list[str]]:
    """[Q9] 从 facts 拆 (main_games, preferred_genres) — 给 base.py rag.game
    query 改写 + chunk 重排用。

    main_games 含 main_game + played_games（去重保序）；preferred_genres
    含 preferred_genre 字段。每项保证 str。空 facts → ([], [])。
    """
    game = facts.get("game", {}) or {}

    def _to_list(v) -> list[str]:
        if not v:
            return []
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
        return [str(v).strip()] if str(v).strip() else []

    main_games: list[str] = []
    seen: set[str] = set()
    for name in _to_list(game.get("main_game")) + _to_list(game.get("played_games")):
        if name not in seen:
            main_games.append(name)
            seen.add(name)
    genres = _to_list(game.get("preferred_genre"))
    return main_games, genres


async def _inject_game_prefs(context: dict, paper_id: str | None) -> dict:
    """[Q9] 给 context 注入 game 画像驱动 query 改写 + chunk 重排所需字段。

    - `user_game_prefs`: 字符串，base.py 拼进 `[上下文信息]` 段（软提示）。
    - `_user_main_games` / `_user_preferred_genres`: list，base.py 在 rag.game
      调用前拼到 query、拿到 chunks 后按 substring 重排（下划线开头不暴露给 LLM）。

    no-op 安全：facts 拉空 / 没 game 维度 → 返原 context 不动。
    """
    if not paper_id:
        return context
    site_id = context.get("site_id", "") if isinstance(context, dict) else ""
    facts = await _fetch_user_facts(paper_id, site_id)
    prefs_text = _format_game_prefs(facts)
    if not prefs_text:
        return context
    main_games, genres = _extract_game_lists(facts)
    return {
        **context,
        "user_game_prefs": prefs_text,
        "_user_main_games": main_games,
        "_user_preferred_genres": genres,
    }


def _personalized_greeting(base: str, facts: dict) -> str:
    """[D3] 按 demographics / food / game / style 画像 8 规则拼个性化开场。

    facts 结构：{category: {key: value}}（同 memory.get_facts 返回）
    no-op 安全：facts 空 → 原 base 返回。

    8 规则（按命中优先级，最多取 2 条避免冗长）：
    1. 通宵党（style.preferred_time=overnight）→ "又来通宵啊~"
    2. 下午茶（style.preferred_time=afternoon）→ "下午茶时间~"
    3. 喜欢饮料（food.favorite_drinks）→ "老样子来{drink}？"
    4. 主玩游戏（game.main_game）→ "今天继续 {game}？"
    5. 男+年轻+通宵（demographics.sex=male + age_range 18-34 + 通宵）→ 推能量饮料
    6. 女+下午（sex=female + afternoon）→ 推奶茶
    7. 金卡/钻石会员（account_level）→ 待遇问候
    8. 电竞区/VIP 区（area_name）→ 区域专属问候
    """
    if not facts:
        return base

    demo = facts.get("demographics", {}) or {}
    food = facts.get("food", {}) or {}
    game = facts.get("game", {}) or {}
    style = facts.get("style", {}) or {}

    sex = demo.get("sex", "")
    age_range = demo.get("age_range", "")
    account_level = demo.get("account_level", "")
    area_name = demo.get("area_name", "")
    preferred_time = style.get("preferred_time", "")
    main_game = game.get("main_game", "")
    favorite_drinks = food.get("favorite_drinks") or []
    if isinstance(favorite_drinks, str):
        favorite_drinks = [favorite_drinks]

    hints: list[str] = []

    # 规则 1-2: 时段
    if preferred_time == "overnight":
        hints.append("又来通宵啊~")
    elif preferred_time == "afternoon":
        hints.append("下午茶时间~")

    # 规则 3: 喜欢饮料（取第一个）
    if favorite_drinks:
        hints.append(f"老样子来{favorite_drinks[0]}？")

    # 规则 4: 主玩游戏
    if main_game:
        hints.append(f"今天继续 {main_game}？")

    # 规则 5: 男+年轻+通宵 → 能量饮料
    if (sex == "male" and age_range in ("18-24", "25-34")
            and preferred_time == "overnight" and not favorite_drinks):
        hints.append("熬夜来罐红牛？")

    # 规则 6: 女+下午 → 奶茶
    if sex == "female" and preferred_time == "afternoon" and not favorite_drinks:
        hints.append("下午来杯奶茶？")

    # 规则 7: 高级会员
    if "金卡" in account_level or "钻石" in account_level:
        hints.append(f"{account_level}今天来玩点啥？")

    # 规则 8: 区域
    if "电竞" in area_name:
        hints.append("电竞区开黑爽~")
    elif "VIP" in area_name:
        hints.append("VIP 包间已就绪~")

    if not hints:
        return base
    # 最多取 2 条避免啰嗦；规则编号顺序天然就是优先级（时段 > 饮料 > 游戏 > 会员 > 区域）
    # 用确定性切片避免 demo 录视频时同一用户同一句"你好"输出每次不一样
    selected = hints[:2]
    return base + " " + "，".join(selected)


def _build_decompose_system() -> str:
    """动态构建多意图分解 prompt，可用意图列表从 list_skills() 生成。"""
    available = ", ".join(list_skills())
    return f"""你是意图分解器。把用户的多意图消息拆分成独立的子任务。

输出严格JSON数组，每个元素是一个子任务：
[{{"intent": "意图类别", "sub_query": "这部分要做什么"}}]

可用意图: {available}

示例：
用户: "CARD001查余额，顺便推荐个通宵游戏"
→ [{{"intent": "billing", "sub_query": "CARD001查余额"}}, {{"intent": "game", "sub_query": "推荐个通宵游戏"}}]

用户: "PC003电脑卡了，再来杯可乐"
→ [{{"intent": "fault", "sub_query": "PC003电脑卡了"}}, {{"intent": "food", "sub_query": "来杯可乐"}}]"""


def _extract_history(messages: list, n: int = 6) -> list[tuple[str, str]]:
    """
    从 state.messages 提取最近 N 轮对话（不含当前轮），
    返回 [(role, content), ...] 供 run_react_agent 注入。
    """
    history = []
    for msg in messages:
        if isinstance(msg, HumanMessage):
            history.append(("user", msg.content))
        elif isinstance(msg, AIMessage):
            history.append(("assistant", msg.content))
    # 去掉最后一条（当前用户消息，dispatcher 会单独传），取最近 n 条
    if history and history[-1][0] == "user":
        history = history[:-1]
    return history[-n:]


async def _maybe_attach_policy(context: dict, last_msg: str, intent: str) -> dict | None:
    """S1 同问异答：开关开 + 命中可选 intent → 生成 3 候选 + 选 1，把 policy_id 写进 context。

    无副作用上限：失败 / 关闭 / 非 skill 类 intent → 返回 None 表示不修改 context。
    """
    import core.config  # 通过模块属性读，保证测试 `patch("core.config.S1_MULTI_POLICY_ENABLED")` 永远生效
    if not core.config.S1_MULTI_POLICY_ENABLED:
        return None
    # 多策略只对走 skill_agent 的真实问答 intent 起作用；
    # greeting/complaint/clarify 等系统回复模板没意义切换风格
    # 注：新增 skill 时需同步本集合（不从 list_skills() 派生是因为 "multi" 是聚合 intent 不在 skills/ 目录）
    _SKILL_INTENTS = {"food", "game", "fault", "faq", "billing", "multi"}
    if intent not in _SKILL_INTENTS:
        return None
    try:
        from engine.multi_policy.candidates import generate_candidates
        from engine.multi_policy.selector import select_policy
    except Exception as e:
        logger.warning("multi_policy import failed: %s", e)
        return None

    candidates = generate_candidates(last_msg)
    paper_id = context.get("paper_id", "")
    user_memory = context.get("user_memory", "")
    try:
        policy_id, _cached = await select_policy(paper_id, last_msg, candidates, user_memory=user_memory)
    except Exception as e:
        logger.warning("multi_policy select failed: %s", e)
        return None

    return {"policy_id": policy_id, "candidates": candidates}


async def _record_policy_history(context: dict, last_msg: str, policy_id: str) -> None:
    """异步写 policy_history；失败仅 warn 不阻断主流程。"""
    paper_id = context.get("paper_id", "")
    if not paper_id:
        return
    try:
        from engine.multi_policy.policy_history import record_policy_choice
        from engine.multi_policy.same_question import hash_question
        await record_policy_choice(paper_id, policy_id, hash_question(last_msg))
    except Exception as e:
        logger.warning("record_policy_history failed: %s", e)


async def dispatcher_node(state: MoiiState) -> dict:
    intent = state.get("intent", "faq")
    last_msg = get_last_user_message(state)

    # ── S4 反向训练 short-circuit（#426）：intake 已写 facts → 直接返回确认 ──
    # intake 检测到"记住 X"等触发并成功写 memory_facts → state.explicit_memory_written 非空
    # 直接生成确认话术，不走 skill agent（省一次 LLM）
    #
    # Codex review #121 P2 (5/15)：旧无条件 short-circuit 丢弃复合任务 —
    # "记住我喜欢辣，再推荐点零食" 只 ack 不跑 food 推荐。
    # 现仅在"纯记忆指令"（无 ，再/，然后/...等连接词）时 short-circuit；
    # 复合任务继续 dispatch 让 skill agent 处理（写入仍持久化，ack 由 skill 顺带带）。
    if state.get("explicit_memory_written") and _is_pure_memory_command(last_msg):
        confirmation = _build_reverse_training_confirmation(state["explicit_memory_written"])
        return {
            "agent_results": [{
                "intent": "reverse_training_ack",
                "result": {"answer": confirmation, "tool_calls": [], "success": True},
            }],
            "last_intent": "reverse_training_ack",
        }

    # ── [MOII-365 P2#1] 触发词命中但 fact 抽不到 → 反问澄清 ──
    # intake 标记 awaiting_memory_fact = True 时（如"记住我家有只猫"匹配"记住"但
    # 抽不出 category/key/value），dispatcher 直接走 clarify 反问，不进 skill agent
    if state.get("awaiting_memory_fact"):
        return {
            "agent_results": [{
                "intent": "clarify",
                "result": {
                    # [陈洪印 review #157 P1] 提示只用白名单内字段（food/game/seat/style），
                    # 不提 pet/name 等当前不支持的场景，避免用户按提示回答后仍失败
                    "answer": "我想记住，能再说清楚点吗？比如「我喜欢辣」「常玩 LOL」「喜欢坐角落」这样具体一点～",
                    "tool_calls": [], "success": True,
                },
            }],
            "last_intent": "clarify",
            "last_clarify_query": last_msg,
        }

    # ── [MOII-365 P2#2] 复合任务同轮推荐立即用新写入的 memory ──
    # 场景："记住我喜欢辣，再推荐点零食" → intake 写入「辣」偏好；本轮 dispatcher
    # 应让 food skill 读到这条新 fact，而不是等下一轮。
    # 实现：复合任务路径上 reload user_memory（intake 已 save_facts，DB 写完）
    if state.get("explicit_memory_written") and not _is_pure_memory_command(last_msg):
        paper_id_for_reload = state.get("paper_id", "")
        if paper_id_for_reload:
            try:
                from engine.tool_registry import execute_tool
                result = await execute_tool(
                    "memory.get",
                    {"paper_id": paper_id_for_reload, "site_id": state.get("site_id", "") or ""},
                )
                if result.get("success"):
                    data = result.get("data") or {}
                    fresh_memory = data.get("profile") or ""
                    if not fresh_memory and data.get("facts"):
                        from engine.nodes.intake import _facts_to_summary
                        fresh_memory = _facts_to_summary(data["facts"])
                    if fresh_memory:
                        # 直接改 state，后续 context 构造时会读到新 user_memory
                        state["user_memory"] = fresh_memory
                        logger.info(
                            "复合任务同轮 reload user_memory paper_id=%s (新写入 %d 条 fact)",
                            paper_id_for_reload, len(state["explicit_memory_written"]),
                        )
            except Exception as e:
                logger.warning(
                    "复合任务 reload user_memory 失败（不阻塞，下一轮仍生效）: %s", e,
                )

    # 构建 Agent 上下文
    context = {
        "paper_id": state.get("paper_id", ""),
        "machine_id": state.get("machine_id", ""),
        "site_id": state.get("site_id", ""),
        "user_memory": state.get("user_memory", ""),
    }

    # A: 提取多轮历史，传给 agent
    history = _extract_history(state.get("messages", []))

    auth_level = state.get("auth_level", "anonymous")

    # ── 需要身份的意图：未识别时降级引导，不调 Agent ──
    # billing FAQ（充值优惠、怎么查消费、办卡）不需要身份，正常走 agent
    _BILLING_FAQ_KW = ["充100", "充值", "优惠", "怎么查", "怎么办", "办卡", "多少钱一小时", "怎么收费"]
    is_billing_faq = intent == "billing" and any(kw in last_msg for kw in _BILLING_FAQ_KW) and not any(
        kw in last_msg for kw in ["余额", "还剩", "卡里", "消费记录", "花了多少", "流水", "扣费", "账单", "剩多少"]
    )

    r = load_system_responses()

    if intent == "billing" and auth_level == "anonymous" and not is_billing_faq:
        agent_results = [{"intent": intent, "result": {
            "answer": r.get("billing_auth_required", "请先确认身份~"),
            "tool_calls": [], "success": True,
        }}]
        return {"agent_results": agent_results}

    if intent == "fault" and auth_level == "anonymous":
        agent_results = [{"intent": intent, "result": {
            "answer": r.get("fault_machine_required", "告诉我机器编号就行~"),
            "tool_calls": [], "success": True,
        }}]
        return {"agent_results": agent_results}

    # ── C2 (#91): fault + 有 machine_no + 命中 trigger → 起 guidance FSM ──
    # 嵌入 guidance_payload 到 agent_result，由 aggregator/responder（后续 PR）
    # 转 A1 envelope。当前 PR 不动 aggregator，先把数据流通起来。
    if intent == "fault" and context.get("machine_id"):
        guidance_result = await _try_start_guidance(state, last_msg, context)
        if guidance_result is not None:
            return {"agent_results": [{"intent": "fault", "result": guidance_result}]}

    # ── S1 同问异答（#424/#425）：选 1 个 policy_id 注入 context，供 skill agent 用 ──
    # review #111 P2：record_policy_history 延后到 will_run_skill 路径（见文件下方）。
    # §七 E3（PR #126 P2 残留）：_maybe_attach_policy → select_policy 每次调用都写 policy
    #   cache（刷 TTL，是 select_policy 的有意契约，见 test_multi_policy_selector）。所以本
    #   调用必须放在所有早返回（billing 匿名 / fault 匿名 / guidance）之后 —— 否则早返回会
    #   写下一个从未真正使用的 policy，重试拿到陈旧 policy，且与 record_policy_history 不对称
    #   地污染 #426 实验数据。
    #   第二道闸门：下方不跑 skill 的模板分支（security_denial/greeting/complaint/...）也会
    #   经过本调用，靠 `_maybe_attach_policy` 内 `intent not in _SKILL_INTENTS → return None`
    #   兜底不写 cache。若未来把某模板 intent 加进 _SKILL_INTENTS，会无声破防（写 cache 但
    #   不跑 skill），届时需另行 gate。
    #   ⚠️ 任何新增早返回必须加在本调用之上，否则重新污染 policy cache。
    policy_meta = await _maybe_attach_policy(context, last_msg, intent)
    if policy_meta:
        context["policy_id"] = policy_meta["policy_id"]
    will_run_skill = False  # 见下方 elif/else 分支：跑 skill 才 record + 写 cache

    if intent == "security_denial":
        agent_results = [{"intent": "security_denial", "result": {
            "answer": r.get("security_denial", "抱歉，没有权限执行这个操作~"),
            "tool_calls": [], "success": True,
        }}]
    elif intent == "negative_feedback":
        agent_results = [{"intent": "negative_feedback", "result": {
            "answer": r.get("negative_feedback", "好的，不推了~"),
            "tool_calls": [], "success": True,
        }}]
    elif intent == "greeting":
        # owner 5/19 feedback：不要 "小李/小王来了~" 这种"大小+姓"格式（像保安记录），
        # 老用户直接 "你又来啦~" 更自然。
        # 路由（rebase 后与 #130 D3 facts dict 路径合并）：
        # - has facts（老用户，paper_id 有画像数据）→ greeting_returning 随机 + D3 8 规则 hint
        # - else（无 facts，匿名 / 首次进店）→ greeting list 随机
        # 用 facts 而不是 user_name 判定（与 #130 D3 8 规则信号一致）。
        facts = await _fetch_user_facts(state.get("paper_id"))
        if facts:
            returning = r.get("greeting_returning", ["你又来啦~有什么需要帮的？"])
            answer = random.choice(returning)
            # D3 8 规则个性化 hint 加到末尾（"又来通宵啊~"等），用 facts dict 新签名
            answer = _personalized_greeting(answer, facts)
        else:
            greetings = r.get("greeting", ["你好~有什么需要帮的？"])
            answer = random.choice(greetings)
        agent_results = [{"intent": "greeting", "result": {
            "answer": answer, "tool_calls": [], "success": True,
        }}]
    elif intent == "complaint":
        agent_results = [{"intent": "complaint", "result": {
            "answer": r.get("complaint", "非常抱歉，我已记录你的反馈~"),
            "tool_calls": [], "success": True,
        }}]
    elif intent == "followup_order":
        # C: 追单：复用 food agent，查询最近订单状态
        will_run_skill = True
        food_context = await _inject_food_prefs(context, state.get("paper_id"))  # [D2] food 偏好注入
        result = await run_skill_agent("food", "查询我最近的订单状态，用户刚才下了单，现在问到了没", food_context, history=history)
        agent_results = [{"intent": "followup_order", "result": result}]
    elif intent == "out_of_scope":
        out_of_scope_list = r.get("out_of_scope", ["这个超出我的能力范围了，不过网吧相关的问题尽管问~"])
        agent_results = [{"intent": "out_of_scope", "result": {
            "answer": random.choice(out_of_scope_list),
            "tool_calls": [], "success": True,
        }}]
    elif intent == "clarify":
        last_intent = state.get("last_intent", "")
        clarify_by_intent = r.get("clarify_by_intent", {})
        clarify_default = r.get("clarify_default", "说具体点我好帮你~")
        clarify_msg = clarify_by_intent.get(last_intent, clarify_default)
        agent_results = [{"intent": "clarify", "result": {
            "answer": clarify_msg,
            "tool_calls": [], "success": True,
        }}]
    elif intent == "multi":
        # ── 多意图：先分解，再并行分派 ──
        will_run_skill = True
        sub_tasks = await _decompose_intents(last_msg)
        # [D2] multi 可能含 food sub_task — 提前 inject food 偏好
        # [Q9] multi 也可能含 game sub_task — 同时注入 game 偏好（同 paper_id 一次拉，两次写）
        enriched_context = await _inject_food_prefs(context, state.get("paper_id"))
        enriched_context = await _inject_game_prefs(enriched_context, state.get("paper_id"))
        agent_results = await _run_agents_parallel(sub_tasks, enriched_context, history=history)
    else:
        # ── 单意图：直接分派，传入多轮历史 ──
        will_run_skill = True
        # [D2] food 意图注入用户食物偏好
        # [Q9] game 意图注入用户游戏偏好（main_games / preferred_genres）
        if intent == "food":
            run_context = await _inject_food_prefs(context, state.get("paper_id"))
        elif intent == "game":
            run_context = await _inject_game_prefs(context, state.get("paper_id"))
        else:
            run_context = context
        result = await run_skill_agent(intent, last_msg, run_context, history=history)
        agent_results = [{"intent": intent, "result": result}]

    # #425 持久化：只在真跑 skill 的路径上 record（避免 review #111 P2 污染训练数据）
    if will_run_skill and policy_meta:
        await _record_policy_history(context, last_msg, policy_meta["policy_id"])

    # Issue #50：末端采集答不上来的问题。内部已 try/except 兜底，
    # 不用 create_task 避免 task 被 GC 或连接池在任务跑完前关闭。
    await _capture_unresolved(state, agent_results)

    out: dict = {"agent_results": agent_results}
    if policy_meta:
        out["policy_id"] = policy_meta["policy_id"]
    return out


async def _try_start_guidance(
    state: MoiiState, query: str, context: dict
) -> dict | None:
    """C2 (#91): 命中 fault trigger → attach_room + start_guidance。

    成功返回 agent_result.result（含 guidance_payload + answer 兜底文案）；
    没命中 / room 起失败 → 返回 None，让 dispatcher 走原 fault skill 兜底。

    任何异常都吞掉只打日志：guidance 是增强能力，挂了不能阻塞 fault skill。
    F1 (#96)：GUIDANCE_ENABLED=false 时整段跳过，走原 fault skill。
    """
    from core.config import GUIDANCE_ENABLED
    if not GUIDANCE_ENABLED:
        return None

    try:
        from engine import fault_router
        from engine.fault_yaml_loader import (
            FaultYAMLInvalid,
            FaultYAMLNotFound,
            load_fault_yaml,
        )
        from engine.guidance_fsm import start_guidance
        from memory import room_store
    except Exception as e:  # 生产环境模块缺失是部署事故，不是"正常迁移期" → ERROR 级，保留 traceback
        logger.error("guidance import failed, fallback to skill: %s", e, exc_info=True)
        return None

    fault_id = fault_router.match_fault(query)
    if not fault_id:
        return None

    session_id = state.get("session_id")
    conversation_id = state.get("conversation_id") or ""
    machine_no = context.get("machine_id") or ""
    if not session_id or not conversation_id or not machine_no:
        logger.info(
            "guidance skip: 缺 session/conv/machine sid=%s conv=%s mac=%s",
            session_id, conversation_id, machine_no,
        )
        return None

    # session_id 在上游是 int（DB autoincrement），但 state 里类型不保证；
    # 非数字字符串强行 int() 会抛 ValueError 到 dispatcher 整条链路。
    try:
        session_id_int = int(session_id)
    except (ValueError, TypeError) as e:
        logger.warning("guidance skip: session_id 非 int sid=%r err=%s", session_id, e)
        return None

    try:
        fault_yaml = load_fault_yaml(fault_id)
    except (FaultYAMLNotFound, FaultYAMLInvalid) as e:
        logger.warning("guidance YAML load failed fault=%s: %s", fault_id, e)
        return None

    try:
        room_id = await room_store.attach_room(
            session_id=session_id_int,
            machine_no=machine_no,
            conversation_id=conversation_id,
        )
    except Exception as e:
        logger.warning("attach_room failed: %s", e, exc_info=True)
        return None
    if not room_id:
        return None

    try:
        payload = await start_guidance(
            room_id=room_id,
            fault_yaml=fault_yaml,
            yaml_path=f"apps/moii/skills/fault/yamls/{fault_id}.yaml",
            outer_session_id=str(session_id),
        )
    except Exception as e:
        logger.warning("start_guidance failed room=%s: %s", room_id, e, exc_info=True)
        return None

    # answer 给 aggregator 当兜底文本，guidance_payload 是端侧实际渲染的来源
    step = (payload.get("data") or {}).get("step") or {}
    answer = step.get("instruction") or "我帮你一步步排查下，跟着提示来~"

    return {
        "answer": answer,
        "tool_calls": [],
        "success": True,
        "guidance_payload": payload,  # ← 标记键，后续 A1 wire-up PR 会读它
    }


async def _decompose_intents(message: str) -> list[dict]:
    """用 LLM 将多意图消息拆分成子任务(分类场景,强制本地)"""
    from core.config import ROUTER_USE_LOCAL
    llm = await get_llm(temperature=0.1, json_mode=True, prefer="ollama" if ROUTER_USE_LOCAL else None)

    resp = await llm.ainvoke([
        {"role": "system", "content": _build_decompose_system()},
        {"role": "user", "content": message},
    ])

    try:
        tasks = json.loads(resp.content)
        if not isinstance(tasks, list):
            tasks = [tasks]
        # 校验格式
        valid = []
        for t in tasks:
            if isinstance(t, dict) and "intent" in t and "sub_query" in t:
                if t["intent"] in list_skills():
                    valid.append(t)
        return valid if valid else [{"intent": "faq", "sub_query": message}]
    except (json.JSONDecodeError, ValueError):
        return [{"intent": "faq", "sub_query": message}]


async def _run_agents_parallel(
    sub_tasks: list[dict], context: dict, history=None
) -> list[dict]:
    """并行运行多个 Agent"""

    async def _run_one(task: dict) -> dict:
        intent = task["intent"]
        sub_query = task["sub_query"]
        result = await run_skill_agent(intent, sub_query, context, history=history)
        return {"intent": intent, "sub_query": sub_query, "result": result}

    results = await asyncio.gather(
        *[_run_one(t) for t in sub_tasks],
        return_exceptions=True,
    )

    agent_results = []
    for r in results:
        if isinstance(r, Exception):
            agent_results.append({
                "intent": "error",
                "result": {"answer": f"Agent 执行出错: {r}", "success": False},
            })
        else:
            agent_results.append(r)

    return agent_results
