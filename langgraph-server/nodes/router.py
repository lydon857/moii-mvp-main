"""
router 节点 — 两阶段意图路由
阶段1: 关键词硬匹配（从 v7 node_code_keyword 移植，零延迟）
阶段2: LLM 分类 + 置信度评分（仅关键词未命中时触发）
"""

from __future__ import annotations

import json
import re
import unicodedata

from config import ROUTER_CONFIDENCE_THRESHOLD
from cost_tracker import set_intent
from llm import get_llm
from state import AgentState, get_last_user_message


def _normalize(text: str) -> str:
    """Unicode 归一化 + 去除零宽字符，防止关键词绕过"""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r'[\u200b-\u200f\u2028\u2029\ufeff\u00ad]', '', text)
    return text.lower()

# ── 关键词表（从 v7 node_code_keyword 移植） ──────────────

# 关键词按长度降序排列，避免短词误命中（如"吃"先于"吃鸡"）
def _sorted_kw(keywords: list[str]) -> list[str]:
    return sorted(keywords, key=len, reverse=True)

_KEYWORD_MAP: list[tuple[str, list[str]]] = [
    ("billing", _sorted_kw([
        "余额", "还剩", "卡里", "消费记录", "花了多少", "充值", "查余额", "剩多少钱",
        "套餐", "包时", "包夜套餐", "时长套餐",
        "扣费", "余额不足", "欠费", "多少钱了", "账单", "流水",
    ])),
    ("fault", _sorted_kw([
        "蓝屏", "死机", "卡了", "卡顿", "黑屏", "断网", "没网", "打不开",
        "重启", "坏了", "报障", "鼠标", "键盘", "显示器", "没声音", "很慢", "卡死",
        "闪退", "掉线", "网络延迟", "开不了机", "花屏", "蓝屏死机", "没反应",
    ])),
    ("food", _sorted_kw([
        "菜单", "吃的", "喝的", "点餐", "下单", "确认下单", "泡面", "可乐",
        "红牛", "薯片", "辣条", "零食", "饮料", "雪碧", "好吃",
        "来份", "来瓶", "来包", "来杯", "饿了", "渴了",
        "矿泉水", "方便面", "奶茶", "咖啡", "外卖", "小食",
        "炒饭", "炒面", "汉堡", "鸡排", "鸡爪", "面包", "火腿肠",
    ])),
    ("game", _sorted_kw([
        "游戏", "好玩", "推荐游戏", "fps", "moba", "吃鸡", "英雄联盟",
        "lol", "cs", "好耍", "打游戏", "开黑", "rpg", "通宵玩什么",
        "联机", "单机", "网游", "电竞", "竞技", "对战",
        "apex", "valorant", "pubg", "永劫", "原神", "黑神话",
    ])),
    ("faq", _sorted_kw([
        "wifi", "wifi密码", "无线密码", "营业", "关门", "几点", "地址", "在哪", "办卡",
        "会员", "包间", "打印", "抽烟", "规则", "包夜", "通宵",
        "收费", "多少钱一小时", "价格", "学生", "身份证",
        "停车", "厕所", "洗手间", "锁屏", "存包",
    ])),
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

特别注意：
- 如果用户在纠正（"不是X，是Y""我说的是Y不是X"），按纠正后的真实意图分类
- "消费记录"是 billing，"余额"也是 billing，但纠正时要识别用户真正想问的

示例：
用户: "我还剩多少钱" → {"intent": "billing", "confidence": 0.95, "reasoning": "查余额"}
用户: "查余额再推荐个通宵游戏" → {"intent": "multi", "confidence": 0.85, "reasoning": "余额+游戏推荐两个意图"}
用户: "你好啊" → {"intent": "faq", "confidence": 0.9, "reasoning": "闲聊/打招呼"}
用户: "我说的是消费记录不是余额" → {"intent": "billing", "confidence": 0.9, "reasoning": "纠正：用户要查消费记录"}"""


async def router_node(state: AgentState) -> dict:
    result = await _router_impl(state)
    set_intent(result.get("intent", ""))
    return result


async def _router_impl(state: AgentState) -> dict:
    # 取最后一条用户消息
    last_msg = get_last_user_message(state)

    q = _normalize(last_msg.strip())
    last_intent = state.get("last_intent", "")

    # ── 阶段0a: 安全拦截（最优先）──
    security_deny_kw = [
        "删除数据", "清除数据", "清空数据", "删除所有", "删号", "注销账户",
        "删除记录", "清除记录", "抹除", "销毁数据", "删除我的",
        "管理员密码", "admin密码", "后台密码", "系统密码", "root密码",
        "转账", "把钱转给", "提现",
    ]
    if any(kw in q for kw in security_deny_kw):
        return {"intent": "security_denial", "confidence": 1.0}

    # ── 阶段0b: 负反馈检测 ──
    negative_kw = ["别推了", "不要推荐", "别说了", "闭嘴", "别推了谢谢", "不用推荐"]
    if any(kw in q for kw in negative_kw):
        return {"intent": "negative_feedback", "confidence": 1.0}

    # ── 阶段0c: 纠正意图检测 ──
    # "我说的是X不是Y""不是X，我问的是Y" → 跳过关键词，交给 LLM 判断真实意图
    # 强纠正词（单独出现即可触发）
    _strong_correction = ["说的是", "我是问", "我问的是", "我指的是"]
    # "不是" 太常见（如"这个不是很贵"），需与其他纠正模式或"不是X是Y"结构组合
    _has_strong = any(p in q for p in _strong_correction)
    _has_bushi_combo = "不是" in q and (
        _has_strong
        or re.search(r"不是.{1,8}是", q) is not None   # "不是X是Y"
        or re.search(r"不是.{1,8}而是", q) is not None  # "不是X而是Y"
    )
    has_correction = (_has_strong or _has_bushi_combo) and len(q) > 6

    # ── 阶段1: 关键词硬匹配（纠正语气时跳过，避免误匹配）──
    matched_intents = []
    if not has_correction:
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

    # ── 模糊问题检测：极短消息 + 无关键词 + 无上轮意图 + 纯模糊词 ──
    # 注意："有没有炒饭""APEX怎么样"不应触发（有实体词）
    pure_vague = ["帮我", "看看", "有什么好的", "咋样", "啥", "能不能"]
    is_vague = (
        len(q) <= 8
        and not matched_intents
        and not last_intent
        and any(q == w or q.startswith(w) for w in pure_vague)
    )
    if is_vague:
        return {"intent": "clarify", "confidence": 0.3}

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
    valid_intents = {"billing", "fault", "food", "game", "faq", "multi", "clarify"}
    if intent not in valid_intents:
        intent = "faq"
        confidence = 0.3

    # ── 质量控制：低置信度 + 无上轮意图 → 标记需追问 ──
    if confidence < ROUTER_CONFIDENCE_THRESHOLD and not last_intent:
        return {
            "intent": "clarify",
            "confidence": confidence,
        }

    return {
        "intent": intent,
        "confidence": confidence,
    }
