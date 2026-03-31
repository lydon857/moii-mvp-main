"""
router 节点 — 两阶段意图路由
阶段1: 关键词硬匹配（从 v7 node_code_keyword 移植，零延迟）
阶段2: LLM 分类 + 置信度评分（仅关键词未命中时触发）
"""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage

from config import ROUTER_CONFIDENCE_THRESHOLD
from llm import get_llm
from state import AgentState

# ── 关键词表（从 v7 node_code_keyword 移植） ──────────────

_KEYWORD_MAP: list[tuple[str, list[str]]] = [
    ("billing", [
        "余额", "还剩", "卡里", "消费记录", "花了多少", "充值", "查余额", "剩多少钱",
    ]),
    ("fault", [
        "蓝屏", "死机", "卡了", "卡顿", "黑屏", "断网", "没网", "打不开",
        "重启", "坏了", "报障", "鼠标", "键盘", "显示器", "没声音", "很慢", "卡死",
    ]),
    ("food", [
        "菜单", "吃的", "喝的", "点餐", "下单", "确认下单", "泡面", "可乐",
        "红牛", "薯片", "辣条", "零食", "饮料", "雪碧", "好吃",
        "来份", "来瓶", "来包", "来杯", "饿了", "渴了",
    ]),
    ("game", [
        "游戏", "好玩", "推荐游戏", "fps", "moba", "吃鸡", "英雄联盟",
        "lol", "cs", "好耍", "打游戏", "开黑", "rpg", "通宵玩什么",
    ]),
    ("faq", [
        "wifi", "密码", "营业", "关门", "几点", "地址", "在哪", "办卡",
        "会员", "包间", "打印", "抽烟", "规则", "包夜", "通宵",
        "收费", "多少钱一小时", "价格", "学生", "身份证",
    ]),
]

_FOLLOWUP_KW = [
    "要等多久", "好了吗", "修好了", "怎么还没", "进度", "还要多久",
    "然后呢", "记录呢", "套餐呢", "还有呢", "就这些",
    "确认", "好的", "需要", "要的", "对", "是的", "嗯", "行", "可以",
    "个人", "那个", "第一个", "第二个", "都行", "随便",
    "看看", "换一个", "其他的", "还有别的",
]

# ── LLM Router Prompt ────────────────────────────────────

_ROUTER_SYSTEM = """你是8PClaw网吧AI助手的意图分类器。根据用户消息判断意图类别。

分类规则：
- billing: 问余额、消费记录、充值、卡里的钱
- fault: 电脑故障、蓝屏、卡顿、没声音、报障、重启
- food: 点餐、要吃喝、看菜单、下单
- game: 游戏推荐、问玩什么、开黑建议
- faq: WiFi、营业时间、价格、规则、设施、其他问答
- multi: 同时涉及以上多个类别（如"查余额顺便推荐个游戏"）

输出严格JSON格式（不要输出其他内容）：
{"intent": "类别", "confidence": 0.0-1.0, "reasoning": "简短原因"}

示例：
用户: "我还剩多少钱" → {"intent": "billing", "confidence": 0.95, "reasoning": "查余额"}
用户: "查余额再推荐个通宵游戏" → {"intent": "multi", "confidence": 0.85, "reasoning": "余额+游戏推荐两个意图"}
用户: "你好啊" → {"intent": "faq", "confidence": 0.9, "reasoning": "闲聊/打招呼"}"""


async def router_node(state: AgentState) -> dict:
    # 取最后一条用户消息
    last_msg = ""
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, HumanMessage):
            last_msg = msg.content
            break

    q = last_msg.strip().lower()
    last_intent = state.get("last_intent", "")

    # ── 阶段1: 关键词硬匹配 ──
    matched_intents = []
    for intent, keywords in _KEYWORD_MAP:
        for kw in keywords:
            if kw in q:
                matched_intents.append(intent)
                break

    # 多意图命中 → 标记为 multi
    if len(matched_intents) > 1:
        return {
            "intent": "multi",
            "confidence": 0.85,
        }

    # 单一意图命中，但检查是否有连接词暗示多意图
    if len(matched_intents) == 1:
        multi_connectors = [
            "再", "还有", "另外", "顺便", "然后", "同时",
            "对了", "还要", "还想", "以及", "并且",
            "...的话", "如果", "够的话",
        ]
        has_connector = any(c in q for c in multi_connectors)
        if has_connector and len(q) > 15:
            # 有连接词且消息较长 → 可能是多意图，交给 LLM 判断
            pass  # 落入阶段2 LLM 分类
        else:
            return {
                "intent": matched_intents[0],
                "confidence": 0.95,
            }

    # 追问检测（增强：短消息+数量回复也算追问）
    if last_intent:
        for kw in _FOLLOWUP_KW:
            if kw in q:
                return {
                    "intent": last_intent,
                    "confidence": 0.8,
                }
        # 短消息兜底：<=15字且有上轮意图，大概率是追问（如"4个人""射击类""便宜的"）
        if len(q) <= 15:
            return {
                "intent": last_intent,
                "confidence": 0.75,
            }

    # ── 阶段2: LLM 分类 ──
    llm = await get_llm(temperature=0.1, json_mode=True)

    resp = await llm.ainvoke([
        {"role": "system", "content": _ROUTER_SYSTEM},
        {"role": "user", "content": last_msg},
    ])

    try:
        result = json.loads(resp.content)
        intent = result.get("intent", "faq")
        confidence = float(result.get("confidence", 0.5))
    except (json.JSONDecodeError, ValueError):
        intent = "faq"
        confidence = 0.3

    # 有效性校验
    valid_intents = {"billing", "fault", "food", "game", "faq", "multi"}
    if intent not in valid_intents:
        intent = "faq"
        confidence = 0.3

    return {
        "intent": intent,
        "confidence": confidence,
    }
