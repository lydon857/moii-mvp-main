"""W4 food guard 三道闸单测 + aggregator wiring 验证。

review #91 5-12 03:20 follow-up：本来 0 覆盖，加最小用例锁 _PRICE_PATTERN /
列举闸 / 相关性闸，防下次有人改正则就直接漏。完整覆盖（_MODIFIER_PREFIX /
_collect_food_whitelist 边界）留下个 PR。
"""

from __future__ import annotations

import pytest

from engine.food_hallucination_guard import validate_food_answer


def _tool_calls(goods: list[dict] | None = None, success: bool = True) -> list:
    """构造 food tool 调用结果"""
    return [
        {
            "tool": "food.list",
            "result": {
                "success": success,
                "data": {"goods": goods or []},
            },
        }
    ]


# ── 闸 1：价格 token ───────────────────────────────────


def test_price_gate_allows_legal_price():
    """tool 返回 goods_name=可乐 sale_price=8元 → 答 '可乐 8 元' 通过"""
    answer = "可乐 8 元"
    tools = _tool_calls([{"goods_name": "可乐", "sale_price": "8 元"}])
    out = validate_food_answer(answer, "food", tools, user_query="多少钱")
    assert "8 元" in out


def test_price_gate_blocks_invented_price():
    """tool 返回 goods_name=可乐 sale_price=8元，答 '可乐 15 元' → 被拦换兜底

    review #91 5-13 P1 核心场景：真实商品名 + 假价格。修前 ctx 含合法 goods_name
    "可乐" 即放行；修后必须校验"可乐"对应的真实价格集 {"8元"} 是否含 "15元"。
    """
    answer = "可乐 15 元"
    tools = _tool_calls([{"goods_name": "可乐", "sale_price": "8 元"}])
    out = validate_food_answer(answer, "food", tools, user_query="可乐多少钱")
    assert "15 元" not in out


def test_price_gate_blocks_invented_price_via_price_info():
    """tool 返回 goods_name=可乐 price_info=[{sale_price=8元}]，答 '可乐 15 元' → 被拦

    food.py:146 实际字段 price_info 是 list[dict]，校验该路径也走真实价格集匹配。
    """
    answer = "可乐 15 元"
    tools = _tool_calls([
        {"goods_name": "可乐", "price_info": [{"sale_price": "8 元"}]},
    ])
    out = validate_food_answer(answer, "food", tools, user_query="可乐多少钱")
    assert "15 元" not in out


def test_price_gate_allows_multi_price_via_price_info():
    """同商品多规格：price_info 列出 [8元, 12元]，答 '可乐 12 元' 通过"""
    answer = "可乐 12 元"
    tools = _tool_calls([
        {"goods_name": "可乐", "price_info": [
            {"sale_price": "8 元"},
            {"sale_price": "12 元"},
        ]},
    ])
    out = validate_food_answer(answer, "food", tools, user_query="多少钱")
    assert "12 元" in out


def test_price_gate_blocks_cross_goods_price_swap():
    """跨商品错配：tool 返回可乐+雪碧两个商品，answer 用雪碧的价格答可乐 → 必须拦。

    review #91 5-13 第二轮 P1 场景：
      - tool: [{goods_name: 可乐, sale_price: 8元}, {goods_name: 雪碧, sale_price: 15元}]
      - LLM: "可乐 15 元"
    修前 `if token in legal_prices` 直接放行（15 元在全局集合里），导致跨商品价格
    错配漏拦。修后必须严格校验"可乐"对应的真实价格集 {"8元"} 是否含 "15元"。
    """
    answer = "可乐 15 元"
    tools = _tool_calls([
        {"goods_name": "可乐", "sale_price": "8 元"},
        {"goods_name": "雪碧", "sale_price": "15 元"},
    ])
    out = validate_food_answer(answer, "food", tools, user_query="可乐多少钱")
    assert "15 元" not in out


def test_price_gate_allows_correct_pairing_in_multi_goods():
    """跨商品场景下，正确配对的"商品+真实价格"仍要放行。

    回归测试：防止"严格校验"过严，把合法答复也拦了。
    """
    answer = "可乐 8 元"
    tools = _tool_calls([
        {"goods_name": "可乐", "sale_price": "8 元"},
        {"goods_name": "雪碧", "sale_price": "15 元"},
    ])
    out = validate_food_answer(answer, "food", tools, user_query="可乐多少钱")
    assert "8 元" in out


def test_price_gate_overlapping_goods_names_picks_closest_longest():
    """商品名包含关系：tool 同时有"可乐"和"可口可乐"两个商品 + 各自不同价格，
    answer "可口可乐 6 元" 必须放行（不能因为 ctx 同时包含"可乐"被短名误拦）。

    review #91 5-13 第三轮 P1 场景（feiyu）：
      - tool: [{goods_name: 可乐, sale_price: 8元}, {goods_name: 可口可乐, sale_price: 6元}]
      - LLM: "可口可乐 6 元"
    修前 `for gn in goods_prices: if gn in ctx: matched_gn = gn` 由 dict 插入序决定
    matched_gn，可能落到"可乐"，用 {"8元"} 校验 "6元" → 误拦合法答案。
    修后按 ctx.rfind(gn) 选最靠近价格的，同位置取最长名 → 选中"可口可乐"，{"6元"} 含
    "6元"，放行。
    """
    answer = "可口可乐 6 元"
    tools = _tool_calls([
        {"goods_name": "可乐", "sale_price": "8 元"},
        {"goods_name": "可口可乐", "sale_price": "6 元"},
    ])
    out = validate_food_answer(answer, "food", tools, user_query="可口可乐多少钱")
    assert "6 元" in out


def test_price_gate_overlapping_goods_names_blocks_swapped_price():
    """商品名包含关系下，"长名 + 短名的价格"组合必须拦：answer "可口可乐 8 元"
    （tool 里"可口可乐"=6元 / "可乐"=8元）跨商品错配 → 必须拦。

    review #91 5-13 第三轮 P1 反向回归：确认"选最靠近 + 最长"不会反过来让错配漏拦。
    """
    answer = "可口可乐 8 元"
    tools = _tool_calls([
        {"goods_name": "可乐", "sale_price": "8 元"},
        {"goods_name": "可口可乐", "sale_price": "6 元"},
    ])
    out = validate_food_answer(answer, "food", tools, user_query="可口可乐多少钱")
    assert "8 元" not in out


def test_price_gate_allows_non_food_amount_without_goods_context():
    """无商品上下文（如"消费 20 元"这种非商品金额）回退到全局 legal_prices 放行。

    回归测试：tool 返回 sale_price=20 元，answer "消费 20 元" 前 60 字无 goods_name，
    走全局 legal_prices 放行（无商品上下文场景）。
    """
    answer = "消费 20 元"
    tools = _tool_calls([
        {"goods_name": "充值卡", "sale_price": "20 元"},
    ])
    out = validate_food_answer(answer, "food", tools, user_query="充值多少")
    assert "20 元" in out


# ── 闸 2：列举闸 ──────────────────────────────────────


def test_enum_gate_blocks_fake_items():
    """tool 只返回 可乐，答 '有可乐、雪碧、芬达' → 雪碧/芬达伪商品被拦"""
    answer = "我们这儿饮料有可乐、雪碧、芬达"
    tools = _tool_calls([{"goods_name": "可乐"}])
    out = validate_food_answer(answer, "food", tools, user_query="有什么饮料")
    # guard 命中应替换为兜底
    assert "雪碧" not in out or "芬达" not in out or out != answer


# ── 闸 3：相关性闸 ────────────────────────────────────


def test_relevance_gate_catches_off_topic():
    """user 问 '汉堡多少钱'，answer 答 '果缤纷 2 块' → 没接 query 主题 → 拦"""
    answer = "果缤纷 2 元"
    tools = _tool_calls([{"goods_name": "果缤纷", "sale_price": "2 元"}])
    out = validate_food_answer(answer, "food", tools, user_query="汉堡多少钱")
    # 答非所问被拦
    assert out != answer


# ── 边界：空 / 无关 intent ────────────────────────────


def test_empty_answer_returns_empty():
    out = validate_food_answer("", "food", [], user_query="")
    assert out == ""


def test_no_tool_calls_lets_pass():
    """无 tool 返回数据 → guard 无白名单，答非价/列举/相关性强 token 时放行"""
    answer = "你好"
    out = validate_food_answer(answer, "greeting", [], user_query="你好")
    assert out == answer
