"""food intent 反幻觉护栏 — 商品名+价格白名单校验

W4 实测：本地弱 LLM 会无视 prompt 硬规则吐出工具 data 里不存在的商品+价格，例：
  - data 没有"烤鸡翅" 但 LLM 答"咱这儿有烤鸡翅，10块一份"
  - data 没有"绿茶/乌龙茶/茉莉花茶" 但 LLM 用它们顶替"桂花龙井茶"
  - data 没有"炸鸡块/甜筒" 但 LLM 用它们回答"想吃肯德基"

这种"X元/X块"+伪商品名 是付错钱的硬伤。在 aggregator 收尾做后置校验：
扫 LLM 回复里的 "X元/X块" token，前 18 字内必须出现工具返回 data 里的真实
goods_name；不匹配就替换为兜底回复，不让幻觉传给客户。

仅对 intent=food 启用。
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger("food_guard")

# 兜底回复：既不暴露 LLM 幻觉，又引导用户去明确类别 / 前台
_FALLBACK = "具体商品和价格我得让你去前台问下，或者告诉我你想要啥类别（饮料/零食/快餐），我帮你看看~"

# 价格 token：数字 + 元/块。**不能用 \b**：中文字符之间没有 word boundary，
# "15元一份" 里 "元"+"一" 都是非 ASCII 字符 \b 不成立 → 整条不匹配 → guard 漏。
# 也认中文模糊数字，防 LLM 用"十几块/几十块/几块"绕 guard 编伪价格。
_PRICE_PATTERN = re.compile(
    r"((?:\d+(?:\.\d+)?|十几|几十|几|十|百|千)+)\s*(?:元|块)"
)

# 价格前的"商品名 ctx 窗口"长度。LLM 答"可口可乐 3.5元一小瓶，还有888ml装的，
# 6元一瓶"时 "6元" 前面 18 字不够回到"可口可乐"，扩到 60 覆盖一两句话。
_NAME_LOOKBEHIND = 60


def _collect_food_whitelist(tool_calls: list) -> set[str]:
    """从 food.* 工具返回里递归收集所有 goods_name 作为白名单。

    工具返回是双层包装：{success, data: {code, msg, data: [items]}}。
    简单读 result.data 拿到的是 {code, msg, data}（dict），不是商品 list，会漏所有商品。
    所以 walk 整棵树找 goods_name 字段。

    只用 goods_name：不混入 specification（"大杯/小杯"）或 category 名（"饮料/奶茶"），
    否则 LLM 编"金桔奶茶大杯21元"时 ctx 含"大杯"会误判通过。
    """
    return set(_collect_goods_price_map(tool_calls).keys())


def _collect_goods_price_map(tool_calls: list) -> dict[str, set[str]]:
    """{goods_name: 该商品对应的合法价格 token 集}。

    review #91 5-13 P1：仅看 goods_name 在 ctx 不够，必须校验"该商品的真实 sale_price"
    是否含当前价格 token；否则 LLM 答"可乐 15元"在 ctx 含合法 goods_name "可乐" 时被
    放行（漏 "真商品 + 假价格"）。

    在每个含 goods_name 的 node 上提取同级 sale_price / total_price / subtotal +
    price_info[*].sale_price（食物工具 food.py:146 实际字段；price_info 也可能是 list[dict]）。
    """
    mapping: dict[str, set[str]] = {}
    if not tool_calls:
        return mapping

    def _extract_prices(v) -> set[str]:
        out: set[str] = set()
        if isinstance(v, str):
            for m in _PRICE_PATTERN.finditer(v):
                out.add(m.group(0).replace(" ", ""))
        return out

    def _walk(node):
        if isinstance(node, dict):
            n = node.get("goods_name")
            if isinstance(n, str) and n.strip():
                gn = n.strip()
                prices: set[str] = set()
                for fld in ("sale_price", "total_price", "subtotal"):
                    prices |= _extract_prices(node.get(fld))
                pi = node.get("price_info")
                if isinstance(pi, list):
                    for p in pi:
                        if isinstance(p, dict):
                            for fld in ("sale_price", "total_price"):
                                prices |= _extract_prices(p.get(fld))
                elif isinstance(pi, dict):
                    for fld in ("sale_price", "total_price"):
                        prices |= _extract_prices(pi.get(fld))
                mapping.setdefault(gn, set()).update(prices)
            for v in node.values():
                _walk(v)
        elif isinstance(node, list):
            for x in node:
                _walk(x)

    for tc in tool_calls:
        if not isinstance(tc, dict):
            continue
        if not tc.get("tool", "").startswith("food."):
            continue
        _walk(tc.get("result"))
    return mapping


# "有 X、Y、Z" 句式的列表抽取：动词触发 + 中文 token 序列（顿号/还有 分隔）
# **不允许"，"在列表里**：中文逗号是分句符，跨逗号会把"大杯 21元/你要啥"等
# 当 token 误判。商品列举一般只用顿号"、"分隔。
_OFFER_PATTERN = re.compile(
    r"(?:咱这儿|我们这儿|这儿|店里)?\s*(?:有|卖)\s*([一-龥A-Za-z0-9 、]{2,80}?)(?:[，。！？\n;；]|$)"
)
_TOKEN_SPLIT = re.compile(r"、| 还有 |还有|和")

# 用户提问里的问询/连接/否定助词（不是商品名），从 query token 里剔除
# 注意：是 NLP 通用助词（中文连词/否定/疑问），不是商品分类枚举
_QUESTION_WORDS = {
    # 询问
    "多少", "多少钱", "几钱", "几块", "有没有", "有什么", "什么",
    "怎么", "怎么样", "能不能", "可以", "卖不卖", "推荐", "几款",
    "几个", "几种", "哪个", "哪些", "哪里", "在哪", "啥", "啥意思",
    "什么样", "好不好", "贵不贵", "划不划算",
    # 礼貌词
    "请问", "麻烦", "辛苦", "谢谢",
    # 主观意愿（否定/想要）
    "想要", "我要", "我想", "想问", "想问问", "不要", "想吃", "想喝",
    "看看", "想看", "尝尝", "试试", "听听",
    # 范围/对比
    "随便", "一下", "一些", "不一样", "便宜", "贵的", "便宜的",
    "除了", "之外", "别的", "其他", "另外", "还有", "还是",
    # 连接词（防"可乐和薯片"作为整段不命中 known）
    "和", "或", "或者",
    # 商品属性问询（不是具体商品）
    "规格", "尺寸", "口味", "口感", "味道", "份量", "大小",
    "数量", "种类", "类型", "类别", "牌子", "品牌",
}
# 修饰前缀（剥掉后看核心 token 是否在 known 里）
_MODIFIER_PREFIX = ("咱这儿", "我们这儿", "这儿", "店里")


def validate_food_answer(
    answer: str,
    intent: str,
    tool_calls: list,
    user_query: str = "",
) -> str:
    """对回复做"商品+价格+相关性"白名单后置校验；命中幻觉则替换为兜底。

    **不限 intent**：实测 router 会把"三明治多少钱"判成 billing，但 LLM 仍然吐
    "三明治 15元" 的伪商品+假价格。所以任何 intent 下都校验。

    三道闸：
    1. **价格闸**：扫 "X元/X块" token，前 18 字必须有真实 goods_name 或 token 本身
       在 tool 工具返回里。否则拦。
    2. **列举闸**：扫 "有 X、Y、Z" 句式中的 X/Y/Z，每项必须是 tool 数据里出现过的
       字符串。否则拦。防 LLM 编"有美式咖啡、拿铁"等伪商品列举。
    3. **相关性闸**：用户 query 里的具体商品 token（不在 known_terms 也不是问询词）
       必须出现在 answer 里；否则视为答非所问（如"汉堡多少钱"答"果缤纷 2块"），拦。
    """
    if not answer:
        return answer

    goods_prices = _collect_goods_price_map(tool_calls)
    names = set(goods_prices.keys())
    legal_prices = _collect_price_tokens(tool_calls)
    known_terms = _collect_all_known_terms(tool_calls)

    # ── 闸 1：价格 token ──
    # review #91 5-13 第二轮 P1：仅 `if token in legal_prices: continue` 全局放行
    # 会让"真商品 + 其他商品价格"错配漏拦（tool 返可乐 8 元 / 雪碧 15 元，LLM 答
    # "可乐 15 元"会过 — 15 元在全局 legal_prices）。
    # 改成：先看 ctx 是否匹配到真实 goods_name；有商品上下文必须严格校验该商品
    # 的真实价格集；只有无商品上下文（如"消费 20 元"这种非商品金额表达）才回退
    # 到全局 legal_prices。
    bad_price: list = []
    for m in _PRICE_PATTERN.finditer(answer):
        token = m.group(0).replace(" ", "")
        ctx = answer[max(0, m.start() - _NAME_LOOKBEHIND): m.start()]
        # 找 ctx 里出现的真实 goods_name：以"末字距价格 token 最近"为准（pos+len 越大越近），
        # 末字同位置时选更长（更具体）的商品名。
        # review #91 5-13 第三轮 P1：商品名包含关系（"可乐" vs "可口可乐"）下，dict 迭代序覆
        # 盖会让 matched_gn 不稳定；且单看 rfind(start) 会让 "可乐"(start=2) 击败 "可口可乐"(start=0)
        # 而错选短名 — 改用末字位置（end=start+len）比较：两者末字都在 4，取长者 → "可口可乐"。
        matched_gn: str | None = None
        matched_end: int = -1
        for gn in goods_prices:
            if len(gn) < 2:
                continue
            pos = ctx.rfind(gn)
            if pos < 0:
                continue
            end = pos + len(gn)
            if end > matched_end or (end == matched_end and matched_gn is not None and len(gn) > len(matched_gn)):
                matched_end = end
                matched_gn = gn

        if matched_gn:
            # 有商品上下文 → 必须查该商品的真实价格集（防"真商品 + 错商品价格"）
            if token in goods_prices[matched_gn]:
                continue
            bad_price.append({
                "price_token": m.group(0),
                "ctx_before": ctx,
                "matched_goods": matched_gn,
                "reason": "price_not_in_matched_goods_prices",
            })
        else:
            # 无商品上下文 → 全局 legal_prices 放行（如"消费 20 元"这种非商品金额）
            if token in legal_prices:
                continue
            bad_price.append({
                "price_token": m.group(0),
                "ctx_before": ctx,
                "matched_goods": None,
                "reason": "price_not_in_legal_prices",
            })

    # ── 闸 2：商品列举 ──
    bad_offered: list = []
    if known_terms:
        for m in _OFFER_PATTERN.finditer(answer):
            seg = m.group(1)
            tokens = [t.strip() for t in _TOKEN_SPLIT.split(seg)]
            tokens = [t for t in tokens if 2 <= len(t) <= 15 and re.search(r"[一-龥]", t)]
            if len(tokens) < 2:
                continue
            for tok in tokens:
                stripped = re.sub(r"^\d+(?:\.\d+)?[元块]?(?:钱|的)?", "", tok).strip()
                if not stripped:
                    continue
                if any(stripped in t or t in stripped for t in known_terms if 2 <= len(t) <= 30):
                    continue
                bad_offered.append({"token": tok, "stripped": stripped})

    # ── 闸 3：query 相关性（仅当 answer 含价格时才校验，避免误伤纯反问）──
    bad_query_relevance: list = []
    if user_query and _PRICE_PATTERN.search(answer):
        # 先按问询词切 query（避免"冰红茶多少钱"作为整段不匹配 known），再提中文 token
        qw_re = "|".join(re.escape(w) for w in _QUESTION_WORDS)
        chunks = re.split(qw_re, user_query) if qw_re else [user_query]
        candidates: list[str] = []
        for ch in chunks:
            candidates.extend(re.findall(r"[一-龥]{2,}", ch))
        # 排除 known_terms 子串（用户问的是真实商品/分类 → 这条闸不参与）
        unknown_in_query = [
            t for t in candidates
            if not any(t in kt or kt in t for kt in known_terms if 2 <= len(kt) <= 30)
        ]
        # 用户问了具体不存在的词（如"汉堡""披萨"）但 answer 没复述 → 答非所问，拦
        if unknown_in_query:
            mentioned = [t for t in unknown_in_query if t in answer]
            if not mentioned:
                bad_query_relevance = unknown_in_query

    if bad_price or bad_offered or bad_query_relevance:
        logger.warning(
            "hallucination intercepted intent=%s bad_price=%s bad_offered=%s bad_relevance=%s "
            "query=%s answer=%s",
            intent, bad_price[:3], bad_offered[:5], bad_query_relevance[:3],
            user_query[:60], answer[:160],
        )
        return _FALLBACK
    return answer


def _collect_all_known_terms(tool_calls: list) -> set[str]:
    """收集 tool 返回里所有字符串值（去标点），作为 LLM 输出可引用的合法集。

    包含 goods_name / category name / 套餐名 / activity_text 等。这些都来自上游真实
    数据，不需要硬编码品类/枚举词。
    """
    terms: set[str] = set()

    def _walk(node):
        if isinstance(node, dict):
            for v in node.values():
                _walk(v)
        elif isinstance(node, list):
            for x in node:
                _walk(x)
        elif isinstance(node, str):
            t = node.strip()
            if 2 <= len(t) <= 30:
                terms.add(t)

    for tc in tool_calls or []:
        if isinstance(tc, dict):
            _walk(tc.get("result"))
    return terms


def _collect_price_tokens(tool_calls: list) -> set[str]:
    """从工具返回里收集所有价格 token（数字+元/块）作为合法价格集。

    例如 billing.package 返回里有"充100送20元"字样、food.list 里有 sale_price='5.55元'。
    LLM 复述这些数字时不应被拦截（即便不带商品名前缀）。
    """
    prices: set[str] = set()

    def _walk(node):
        if isinstance(node, dict):
            for v in node.values():
                _walk(v)
        elif isinstance(node, list):
            for x in node:
                _walk(x)
        elif isinstance(node, str):
            for m in _PRICE_PATTERN.finditer(node):
                prices.add(m.group(0).replace(" ", ""))
        elif isinstance(node, (int, float)):
            # 工具有时直接返回数字 sale_price（单位:分），原样不算价格 token
            pass

    for tc in tool_calls or []:
        if isinstance(tc, dict):
            _walk(tc.get("result"))
    return prices
