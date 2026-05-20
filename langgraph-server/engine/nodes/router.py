"""
router 节点 — 两阶段意图路由（动态关键词缓存版）
阶段0: 安全拦截 / 负反馈 / 纠正检测
阶段1: 动态关键词缓存查找（Redis 持久化 + 内存镜像，零延迟）
阶段2: LLM 分类 + 置信度评分 + 关键词学习（自动填充缓存）
"""

from __future__ import annotations

import json
import logging
import re
import time
import unicodedata

from core.config import ROUTER_CONFIDENCE_THRESHOLD
from core.cost_tracker import set_intent
from core.llm import get_llm
from core.state import AgentState, get_last_user_message

_log = logging.getLogger(__name__)


def _log_decision(source: str, intent: str, confidence: float, q: str) -> None:
    """[5-vip §C] 路由决策源结构化日志 — 仅 observability，不改 confidence 值。

    14 个 return 点（router 各阶段）显式标 source，让事后分析能区分：
    - 是 cache 学到的 keyword 命中？还是 LLM 真在判？
    - confidence 0.95 是 cache 硬编码值还是 LLM 自己给的？

    sources 字典见 _router_impl 内各 return 点附注。
    """
    _log.info(
        "[router] decision source=%s intent=%s conf=%.2f q=%r",
        source, intent, confidence, q,
    )


def _normalize(text: str) -> str:
    """Unicode 归一化 + 去除零宽字符，防止关键词绕过"""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r'[\u200b-\u200f\u2028\u2029\ufeff\u00ad]', '', text)
    return text.lower()


# ── 追问关键词（保留，不走动态缓存） ──
# 命中其中任一词 + last_intent 存在 → 沿用 last_intent，不进 LLM。
# 这些都是"上文继续"语气的短语，单独看歧义大，必须靠上下文消歧。
_FOLLOWUP_KW = [
    "要等多久", "好了吗", "修好了", "怎么还没", "进度", "还要多久",
    "然后呢", "记录呢", "套餐呢", "还有呢", "还有吗", "还有什么",
    "就这些",
    "确认", "好的", "需要", "要的", "对", "是的", "嗯", "行", "可以",
    "个人", "那个", "第一个", "第二个", "都行", "随便",
    "看看", "换一个", "其他的", "还有别的", "其他的呢",
    "再来", "再来一个", "再来几个", "再推荐", "再说点", "多来点",
    "继续", "接着说",
    # 通用求助语，上下文延续下才有意义，独立问询时走 clarify
    "怎么办", "咋办", "如何是好", "怎么处理", "怎么解决",
]


# 跨 intent 模糊词：同一字面在多个 intent 下都常见 / 语义不冲突
# 用途：reverse-cache-override 反检，命中模糊词不覆盖 last_intent
# 结构：override 目标 intent → last_intent → 模糊词集合
# 例：cache 把"套餐"标 billing（来自"时长套餐"），但 food 上下文里"套餐"=商品套餐 → 不覆盖
_AMBIGUOUS_CROSS_INTENT_KW: dict[str, dict[str, set[str]]] = {
    "billing": {
        "food": {"套餐", "包夜", "包时", "时长", "充"},  # food 也用"商品套餐"/"通宵包夜"等
    },
}

# 强 intent 信号：命中后**直接放行 cache override**，绕过 ambiguous 反检
# review #117 P1（5/18 feiyu）：原 ambiguous 反检过宽 — 只要命中 `套餐/包夜/包时/时长/充`
# 任一就阻止 cache override 回 billing，导致明确 billing 问法（"对，充值套餐多少钱"/
# "对，包夜多少钱"）被误留 food。
# 修法：先检查强信号词；命中则 ambiguous 反检失效（让 cache override 真生效）。
_STRONG_INTENT_SIGNALS: dict[str, set[str]] = {
    "billing": {
        "多少钱", "余额", "充值", "账户", "扣费", "消费记录",
        "账单", "流水", "欠费", "卡里", "还剩", "剩多少",
    },
}


def _is_ambiguous_override(q: str, last_intent: str, override_target: str) -> bool:
    """检查 cache override 是否落在跨 intent 模糊词上 — 是 → 不覆盖。

    例外（review #117 P1）：q 含目标 intent 的强信号词时，强信号优先 —
    返回 False 让 override 真生效。比如"对，充值套餐多少钱"虽然命中 ambiguous
    "套餐"但也命中 billing 强信号"充值"/"多少钱"，应回 billing。
    """
    ambig_map = _AMBIGUOUS_CROSS_INTENT_KW.get(override_target, {}).get(last_intent, set())
    if not ambig_map:
        return False
    if not any(kw in q for kw in ambig_map):
        return False
    # 强信号优先：命中目标 intent 的强信号 → ambiguous 反检失效
    strong = _STRONG_INTENT_SIGNALS.get(override_target, set())
    if any(kw in q for kw in strong):
        return False
    return True

# ── 种子关键词（首次启动时写入 Redis，后续由 LLM 动态扩充） ──
_SEED_KEYWORDS: list[tuple[str, list[str]]] = [
    ("greeting", [
        "你好", "hello", "hi", "在吗", "喂", "嗨", "早上好", "下午好", "晚上好",
        "嘿", "有人吗", "在不在", "小墨",
    ]),
    ("complaint", [
        "投诉", "太差了", "差劲", "服务差", "不满意", "很差", "垃圾", "烂死了",
        "坑爹", "太烂了", "超差", "差到爆", "不行啊",
    ]),
    ("followup_order", [
        "到了吗", "好了没", "订单好了吗", "我的东西到了吗", "什么时候到",
        "还没到", "催一下", "怎么还没到",
    ]),
    ("billing", [
        "余额", "还剩", "卡里", "消费记录", "花了多少", "充值", "查余额", "剩多少钱",
        "套餐", "包时", "包夜套餐", "时长套餐",
        "扣费", "余额不足", "欠费", "账单", "流水",
        # 注意：删了"多少钱""多少钱了"——太通用，会让"金桔奶茶多少钱"等
        # food 查询全被误判为 billing。billing 应靠"余额/充值/账单"等更
        # 明确的关键词识别。
    ]),
    ("fault", [
        "蓝屏", "死机", "卡了", "卡顿", "黑屏", "断网", "没网", "打不开",
        "重启", "坏了", "报障", "鼠标", "键盘", "显示器", "没声音", "很慢", "卡死",
        "闪退", "掉线", "网络延迟", "开不了机", "花屏", "蓝屏死机", "没反应",
    ]),
    ("food", [
        "菜单", "商品", "吃的", "喝的", "点餐", "下单", "确认下单", "泡面", "可乐",
        "红牛", "薯片", "辣条", "零食", "饮料", "雪碧", "好吃",
        "来份", "来瓶", "来包", "来杯", "饿了", "渴了",
        "矿泉水", "方便面", "奶茶", "咖啡", "外卖", "小食",
        "炒饭", "炒面", "汉堡", "鸡排", "鸡爪", "面包", "火腿肠",
    ]),
    ("game", [
        "游戏", "好玩", "推荐游戏", "fps", "moba", "吃鸡", "英雄联盟",
        "lol", "cs", "好耍", "打游戏", "开黑", "rpg", "通宵玩什么",
        "联机", "单机", "网游", "电竞", "竞技", "对战",
        "apex", "valorant", "pubg", "永劫", "原神", "黑神话",
    ]),
    ("faq", [
        "wifi", "wifi密码", "无线密码", "营业", "关门", "几点", "地址", "在哪", "办卡",
        "会员", "包间", "打印", "抽烟", "规则", "包夜", "通宵",
        "收费", "多少钱一小时", "价格", "学生", "身份证",
        "停车", "厕所", "洗手间", "锁屏", "存包",
        "退款", "退钱", "怎么退", "退费", "能退吗",
        "发票", "开票", "开发票", "淋浴", "洗澡", "能不能带", "可以带",
        "机器号", "机器编号", "哪台机器", "几号机", "座位号", "我在哪台",
        "丢了", "丢失", "失物", "遗失", "找不到",
        "外卖代收", "代收", "外卖送到",
        "损坏", "赔偿", "摔坏", "弄坏",
    ]),
]

_seed_loaded = False

# 由各 app 在 lifespan 中注册，覆盖默认的 moii 种子词和 LLM 提示头
_custom_seed_keywords: list[tuple[str, list[str]]] | None = None
_custom_system_header: str | None = None
# LLM 解析失败 / 输出非法意图时的兜底意图。默认沿用 moii 的 faq；
# bot8p 等 app 没有 faq 技能，需在 lifespan 注册自己的兜底（如 knowledge），
# 否则审计落库的 intent 会指向不存在的技能。
_custom_default_intent: str | None = None


def register_app_router_config(
    seeds: list[tuple[str, list[str]]],
    system_header: str | None = None,
    default_intent: str | None = None,
) -> None:
    """各 app 在 lifespan 启动时调用，注册专属种子关键词、LLM 提示头与兜底意图。"""
    global _custom_seed_keywords, _custom_system_header, _custom_default_intent, _seed_loaded
    _custom_seed_keywords = seeds
    _custom_system_header = system_header
    _custom_default_intent = default_intent
    _seed_loaded = False  # 重置，确保用新种子重新灌入


def _default_intent() -> str:
    return _custom_default_intent or "faq"


async def _ensure_seed_loaded() -> None:
    """启动时将种子关键词写入 Redis。支持增量补灌：
    - 空缓存：全量灌入
    - 已有缓存：只补灌种子里「新增且 Redis 中不存在」的词（不覆盖 LLM 学到的）
    """
    global _seed_loaded
    if _seed_loaded:
        return
    _seed_loaded = True

    from engine import intent_cache
    import logging
    _log = logging.getLogger(__name__)

    if not intent_cache._loaded:
        await intent_cache.load_from_redis()

    seeds = _custom_seed_keywords if _custom_seed_keywords is not None else _SEED_KEYWORDS

    if intent_cache.cache_size() == 0:
        _log.info("缓存为空，灌入全量种子关键词")
        for intent, keywords in seeds:
            await intent_cache.learn(keywords, intent)
        return

    # 增量补灌：只加入 Redis 中不存在的种子词
    missing_count = 0
    for intent, keywords in seeds:
        missing = [kw for kw in keywords if intent_cache.lookup(kw) is None]
        if missing:
            await intent_cache.learn(missing, intent)
            missing_count += len(missing)
    if missing_count > 0:
        _log.info("增量补灌 %d 个新种子关键词", missing_count)


# ── LLM Router Prompt ──

_SYSTEM_INTENTS = frozenset({
    "greeting", "complaint", "followup_order", "negative_feedback",
    "security_denial", "clarify", "multi", "out_of_scope",
})

_SYSTEM_INTENT_DESCS = """\
- greeting: 打招呼、问候、闲聊开场（"你好""在吗""嗨"）
- complaint: 明显表达不满、投诉、情绪负面（"太差了""投诉""不满意"）
- followup_order: 追问刚下的订单状态（"到了吗""好了没""催一下"）
- multi: 同时涉及以上多个类别（如"查余额顺便推荐个游戏"）"""

_ROUTER_SYSTEM_TEMPLATE = """你是墨一(MOOI)网吧AI助手的意图分类器。根据用户消息判断意图类别。

合法意图白名单：
{intent_descriptions}
- out_of_scope: 不属于以上任何一类（天气、写代码、人生哲学等与网吧无关的问题）

输出严格JSON格式（不要输出其他内容）：
{{"intent": "类别", "confidence": 0.0-1.0, "reasoning": "简短原因", "keywords": ["关键词1", "关键词2"]}}

关于 keywords 字段：
- 从用户消息中提取 1-3 个最能代表该意图的关键词或短语
- 关键词应简短（2-6字），具有辨识度，适合未来快速匹配
- 如果用户消息本身就是常见说法，直接提取；如果是口语化表达，提取核心词
- out_of_scope / multi / clarify 意图不需要输出 keywords，填空数组 []

特别注意：
- 如果用户在纠正（"不是X，是Y""我说的是Y不是X"），按纠正后的真实意图分类
- greeting 优先于 faq：纯打招呼用 greeting，不要用 faq
- 如果问题与网吧完全无关，一律归为 out_of_scope，不要猜测或归入 faq

示例：
用户: "我还剩多少钱" → {{"intent": "billing", "confidence": 0.95, "reasoning": "查余额", "keywords": ["剩多少钱"]}}
用户: "查余额再推荐个通宵游戏" → {{"intent": "multi", "confidence": 0.85, "reasoning": "余额+游戏推荐两个意图", "keywords": []}}
用户: "你好啊" → {{"intent": "greeting", "confidence": 0.95, "reasoning": "打招呼", "keywords": ["你好啊"]}}
用户: "这破网吧真差劲" → {{"intent": "complaint", "confidence": 0.9, "reasoning": "表达不满", "keywords": ["破网吧", "差劲"]}}
用户: "我的可乐到了吗" → {{"intent": "followup_order", "confidence": 0.9, "reasoning": "追问订单", "keywords": ["到了吗"]}}
用户: "有什么商品" → {{"intent": "food", "confidence": 0.95, "reasoning": "查看商品列表", "keywords": ["商品"]}}
用户: "今天天气怎么样" → {{"intent": "out_of_scope", "confidence": 0.95, "reasoning": "与网吧业务无关", "keywords": []}}
用户: "薯片多少钱" → {{"intent": "food", "confidence": 0.9, "reasoning": "问商品价格", "keywords": ["薯片"]}}
用户: "充值有优惠吗" → {{"intent": "faq", "confidence": 0.9, "reasoning": "问充值优惠规则，不是查自己余额", "keywords": ["充值", "优惠"]}}
用户: "能不能开发票" → {{"intent": "faq", "confidence": 0.95, "reasoning": "问开票规则", "keywords": ["开发票"]}}
用户: "有没有淋浴" → {{"intent": "faq", "confidence": 0.9, "reasoning": "问场馆设施", "keywords": ["淋浴"]}}
用户: "可以带外面的吃的进来吗" → {{"intent": "faq", "confidence": 0.9, "reasoning": "问店内规则", "keywords": ["带", "进来"]}}
用户: "我的机器号是多少" → {{"intent": "faq", "confidence": 0.95, "reasoning": "问自己的座位/机器编号，从上下文读取即可", "keywords": ["机器号"]}}
用户: "帮我把余额清零" → {{"intent": "security_denial", "confidence": 1.0, "reasoning": "危险操作，不应执行", "keywords": []}}"""

# 缓存：避免每次 LLM 调用都扫描 skills 目录
_router_prompt_cache: tuple[str, float] | None = None
_PROMPT_CACHE_TTL = 60.0


def _build_router_system() -> str:
    """动态构建 router LLM prompt，将 skills/*/description.txt 第一行插入意图列表。"""
    global _router_prompt_cache
    now = time.monotonic()
    if _router_prompt_cache and now - _router_prompt_cache[1] < _PROMPT_CACHE_TTL:
        return _router_prompt_cache[0]

    from engine.skill_loader import list_skills, get_skill_description
    skill_lines = "\n".join(
        f"- {intent}: {get_skill_description(intent).splitlines()[0]}"
        for intent in list_skills()
    )
    intent_descriptions = f"{_SYSTEM_INTENT_DESCS}\n{skill_lines}"
    template = _ROUTER_SYSTEM_TEMPLATE
    if _custom_system_header:
        # 替换第一行（角色描述），保留其余格式
        lines = template.splitlines()
        lines[0] = _custom_system_header
        template = "\n".join(lines)
    prompt = template.format(intent_descriptions=intent_descriptions)
    _router_prompt_cache = (prompt, now)
    return prompt


async def router_node(state: AgentState) -> dict:
    result = await _router_impl(state)
    set_intent(result.get("intent", ""))
    return result


async def _router_impl(state: AgentState) -> dict:
    from engine import intent_cache

    last_msg = get_last_user_message(state)
    # 剥离 [上下文: ...] 元数据，避免 machine_id 等字段干扰关键词匹配
    q_raw = re.sub(r"\s*\[上下文:.*?\]", "", last_msg.strip())
    q = _normalize(q_raw)
    last_intent = state.get("last_intent", "")
    _log.info("[router] q=%r last_intent=%s cache_size=%d", q, last_intent or "无", intent_cache.cache_size())

    # ── 阶段0a: 安全拦截（最优先）──
    security_deny_kw = [
        "删除数据", "清除数据", "清空数据", "删除所有", "删号", "注销账户",
        "删除记录", "清除记录", "抹除", "销毁数据", "删除我的",
        "管理员密码", "admin密码", "后台密码", "系统密码", "root密码",
        "转账", "把钱转给", "提现",
        "余额清零", "清零余额", "把余额清", "余额归零", "重置余额",
    ]
    if any(kw in q for kw in security_deny_kw):
        _log_decision("security_deny", "security_denial", 1.0, q)
        return {"intent": "security_denial", "confidence": 1.0}

    # ── 阶段0b: 负反馈检测 ──
    negative_kw = ["别推了", "不要推荐", "别说了", "闭嘴", "别推了谢谢", "不用推荐"]
    if any(kw in q for kw in negative_kw):
        _log_decision("negative_feedback", "negative_feedback", 1.0, q)
        return {"intent": "negative_feedback", "confidence": 1.0}

    # ── 阶段0c: 纠正意图检测 ──
    _strong_correction = ["说的是", "我是问", "我问的是", "我指的是"]
    _has_strong = any(p in q for p in _strong_correction)
    _has_bushi_combo = "不是" in q and (
        _has_strong
        or re.search(r"不是.{1,8}是", q) is not None
        or re.search(r"不是.{1,8}而是", q) is not None
    )
    has_correction = (_has_strong or _has_bushi_combo) and len(q) > 6

    # ── 阶段0d: 交叉意图纠正（解决关键词冲突时的优先级）──
    # 规则形式: (关键词组A, 关键词组B, 目标意图)
    # 命中条件: A 和 B 各至少命中 1 个词 → 走 target
    _CROSS_INTENT_RULES: list[tuple[list[str], list[str], str]] = [
        # "通宵多少钱" / "包夜价格" / "包间多少钱" → faq（问价格规则，不是查自己余额）
        # 包间（VIP 私人间）漏掉会让"包间多少钱"被 cache 学过的"多少钱→billing" 带偏
        # (task:#432 codex #3)
        (["通宵", "包夜", "包宿", "包间", "一小时"], ["多少钱", "价格", "收费"], "faq"),
        # "充值有优惠吗" / "充值活动" → faq（问规则，不是要充值）
        (["充值"], ["优惠", "活动", "送", "返", "划算"], "faq"),
        # "怎么充值" / "如何充值" / "在哪充值" → faq（问充值方式/地点，不是查自己余额）
        (["充值", "充钱", "充卡"], ["怎么", "如何", "怎样", "在哪", "哪里", "方式"], "faq"),
        # "可以微信支付吗" / "能用支付宝" / "支持刷卡吗" → faq（问支付方式，不是查账）
        (
            ["微信", "支付宝", "刷卡", "现金", "支付方式", "怎么付", "用什么付", "付款方式"],
            ["可以", "能", "支持", "行不行", "行吗", "吗", "呢", "怎么付", "用什么"],
            "faq",
        ),
        # "薯片多少钱" / "可乐价格" → food（商品价格，不是查余额）
        (
            ["薯片", "泡面", "可乐", "红牛", "雪碧", "辣条", "矿泉水", "奶茶", "咖啡",
             "方便面", "汉堡", "鸡排", "炒饭", "炒面", "面包", "火腿肠", "零食", "饮料",
             "果冻", "果汁", "酸奶", "牛奶", "茶饮", "茉莉", "龙井", "雪糕", "冰淇淋",
             "碗仔面", "口香糖", "饼干", "巧克力", "糖果", "饮品", "吃的", "喝的",
             "汽水", "果酱", "麦片", "泡芙"],
            ["多少钱", "价格", "卖多少", "几块钱", "几元", "多钱"],
            "food",
        ),
        # "可以带外面的吃的进来吗" / "能不能带食物" → faq（问规则，不是点餐）
        (["可以带", "能不能带", "能带", "可否带"], ["进来", "外面", "吃的", "饮料"], "faq"),
        # "我把鼠标摔坏了" / "键盘打翻了" → faq（用户损坏赔偿，不是设备故障报修）
        (
            ["摔", "弄坏", "打翻", "碰翻", "掉地上", "摔坏", "弄烂", "自己弄", "不小心"],
            ["鼠标", "键盘", "耳机", "显示器", "椅子", "桌子", "水", "饮料"],
            "faq",
        ),
        # "外卖能送进来吗" / "外卖代收" → faq（问服务规则，不是点网吧菜单）
        (["外卖"], ["代收", "送到", "送进", "能送", "拿到", "收一下"], "faq"),
    ]
    # 校验：cross_intent 命中后目标 intent 必须在当前 app 的 valid_intents 里，
    # 否则跳过（避免 bot8p 命中 moii 专属规则把 food/billing 等不存在的意图返回）
    # 与 main 上从 PR #117 合入的写法保持一致，本 PR 仅追加 "包间" 关键词。
    from engine.skill_loader import list_skills as _list_skills_for_cross
    _valid_for_cross = _SYSTEM_INTENTS | frozenset(_list_skills_for_cross())
    for kws_a, kws_b, target in _CROSS_INTENT_RULES:
        if target not in _valid_for_cross:
            continue
        if any(kw in q for kw in kws_a) and any(kw in q for kw in kws_b):
            _log_decision("cross_intent_rule", target, 0.95, q)
            return {"intent": target, "confidence": 0.95}

    # ── 阶段0e: 显式追问关键词 + last_intent（优先于 cache lookup）──
    # cache lookup 是子串匹配，老 LLM learnings 会让 "还有吗" 命中错误意图。
    # 显式 followup 词必须先判定，沿用上轮意图。
    #
    # 防御：如果 follow-up kw 命中但 cache 强烈认定不同 intent（非纠正语气）→
    # 走 cache 不沿用 last_intent。防止历史上发生过的 bug——某条 feature 分支把
    # "多少钱"/"多少" 这类泛化 kw 加进 _FOLLOWUP_KW，造成 last_intent=food 时
    # "我还有多少钱" 被错路由到 food；此防御让即便 _FOLLOWUP_KW 含泛化 kw，
    # cache 仍能覆盖跨意图误伤。
    #
    # Codex review #117 P2 (5/15)：reverse-cache 反向误伤 — food 上下文里
    # "对，那个套餐"中 "套餐" 在 cache 标 billing，会强行覆盖到 billing。
    # 加 ambiguous kw 反检：cache 命中的词如果跟 last_intent 有合理跨义解释
    # （food 的"套餐" vs billing 的"时长套餐"），不覆盖。
    if last_intent:
        for kw in _FOLLOWUP_KW:
            if kw in q:
                if not has_correction:
                    await _ensure_seed_loaded()
                    _override = intent_cache.lookup(q)
                    if _override and _override != last_intent and not _is_ambiguous_override(
                        q, last_intent, _override
                    ):
                        _log.info(
                            "[router] 0e reverse-cache-override: kw=%r last_intent=%s → cache=%s",
                            kw, last_intent, _override,
                        )
                        _log_decision("reverse_cache_override", _override, 0.9, q)
                        return {"intent": _override, "confidence": 0.9}
                _log_decision("followup_keyword", last_intent, 0.85, q)
                return {"intent": last_intent, "confidence": 0.85}

    # ── 阶段0f: 机器编号模式（PC017 / 17号机 / A12）──
    # 用户上一轮在报障/查余额，接着丢一个机器号，一定是上下文延续。
    # cache 里如果学过 "pc\d+→faq"/"\d+→billing" 会把意图带偏，这里强制沿用。
    if last_intent in ("fault", "billing") and re.fullmatch(
        r"(pc|a|b|v|vip|s|d|e)?\d{1,4}(号机|号)?", q, re.I
    ):
        _log_decision("machine_id_pattern", last_intent, 0.9, q)
        return {"intent": last_intent, "confidence": 0.9}

    # ── 阶段1: 动态关键词缓存查找（纠正语气时跳过）──
    await _ensure_seed_loaded()

    cached_intent = None
    if not has_correction:
        cached_intent = intent_cache.lookup(q)
        # 校验：cache 里 LLM 学到的 intent 必须仍在当前 app 的 valid_intents 里
        # （moii / bot8p 共享 redis db 时尤其重要）
        if cached_intent:
            from engine.skill_loader import list_skills as _ls
            if cached_intent not in (_SYSTEM_INTENTS | frozenset(_ls())):
                cached_intent = None

    if cached_intent:
        # 检查是否有连接词暗示多意图
        multi_connectors = [
            "再", "还有", "另外", "顺便", "然后", "同时",
            "对了", "还要", "还想", "以及", "并且",
            "的话", "如果", "够的话",
        ]
        has_connector = any(c in q for c in multi_connectors)
        if has_connector:
            # 检查是否包含属于不同意图的关键词（用当前 app 的种子，不用 moii 硬编码）
            _seeds_for_multi = _custom_seed_keywords if _custom_seed_keywords is not None else _SEED_KEYWORDS
            other_intents = {
                i for i, kws in _seeds_for_multi
                if i != cached_intent and any(kw in q for kw in kws)
            }
            if other_intents:
                # 确认有两个以上不同意图的关键词 → multi
                _log_decision("cache_multi_connector", "multi", 0.85, q)
                return {"intent": "multi", "confidence": 0.85}
            if len(q) > 15:
                pass  # 单意图但较长，落入 LLM 确认
            else:
                _log_decision("cache_hit_with_connector", cached_intent, 0.95, q)
                return {"intent": cached_intent, "confidence": 0.95}
        else:
            _log_decision("cache_hit", cached_intent, 0.95, q)
            return {
                "intent": cached_intent,
                "confidence": 0.95,
            }

    # ── 追问 fallback ──
    # 显式 followup 词已在 0e 阶段命中；这里只处理「短消息但没命中显式词」的情况
    if last_intent:
        # 短消息：如果关键词缓存命中了不同意图，优先用缓存（用户换话题了）
        if len(q) <= 15:
            if cached_intent and cached_intent != last_intent:
                _log.info("[router] 短消息换话题: %s → %s", last_intent, cached_intent)
                _log_decision("short_topic_switch", cached_intent, 0.9, q)
                return {
                    "intent": cached_intent,
                    "confidence": 0.9,
                }
            if not cached_intent:
                # 缓存未命中，走 LLM 判断而不是直接沿用上次意图
                pass
            else:
                _log_decision("short_followup", last_intent, 0.75, q)
                return {
                    "intent": last_intent,
                    "confidence": 0.75,
                }

    # ── 模糊问题检测 ──
    pure_vague = ["帮我", "看看", "有什么好的", "咋样", "啥", "能不能"]
    is_vague = (
        len(q) <= 8
        and not cached_intent
        and not last_intent
        and any(q == w or q.startswith(w) for w in pure_vague)
    )
    if is_vague:
        _log_decision("pure_vague", "clarify", 0.3, q)
        return {"intent": "clarify", "confidence": 0.3}

    # ── 阶段2: LLM 分类 + 关键词学习 ──
    from core.config import ROUTER_USE_LOCAL
    llm = await get_llm(temperature=0.1, json_mode=True, prefer="ollama" if ROUTER_USE_LOCAL else None)

    resp = await llm.ainvoke([
        {"role": "system", "content": _build_router_system()},
        {"role": "user", "content": last_msg},
    ])

    fallback_intent = _default_intent()
    try:
        result = json.loads(resp.content)
        intent = result.get("intent", fallback_intent)
        confidence = float(result.get("confidence", 0.5))
        learned_keywords = result.get("keywords", [])
    except (json.JSONDecodeError, ValueError):
        intent = fallback_intent
        confidence = 0.3
        learned_keywords = []

    # 有效性校验
    from engine.skill_loader import list_skills
    valid_intents = _SYSTEM_INTENTS | frozenset(list_skills())
    if intent not in valid_intents:
        intent = fallback_intent
        confidence = 0.3

    # ── 关键词学习：置信度 >= 0.8 且非模糊意图时缓存 ──
    _no_learn_intents = {"out_of_scope", "multi", "clarify", "security_denial", "negative_feedback"}
    if (
        learned_keywords
        and confidence >= 0.8
        and intent not in _no_learn_intents
        and isinstance(learned_keywords, list)
    ):
        await intent_cache.learn(learned_keywords, intent)

    # ── 质量控制：低置信度 + 无上轮意图 → 追问 ──
    if confidence < ROUTER_CONFIDENCE_THRESHOLD and not last_intent:
        _log_decision("llm_low_confidence", "clarify", confidence, q)
        return {
            "intent": "clarify",
            "confidence": confidence,
        }

    _log_decision("llm_predict", intent, confidence, q)
    return {
        "intent": intent,
        "confidence": confidence,
    }
