"""food.categories 工具层过滤单测：纯促销规则不应作为分类展示给 LLM。

按 API_OVERVIEW 最新文档（type/type_value 枚举）：
- type=1 创建分类 → 保留
- type=2 内置分类：
    type_value=-1 推荐 / =5 套餐 → 保留（可下单实体/视图）
    type_value=1/2/3/4 → 丢（限时促销/买N件打折/第N件打折/满额立减 — 纯规则）
    type_value=6 → 丢（其他/噪声）
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from apps.moii.tools.food import _is_orderable_category, goods_categories


def _cat(id_: int, name: str, type_: int, type_value: int = 0) -> dict:
    return {"id": id_, "name": name, "type": type_, "type_value": type_value, "sort": id_}


# ── 纯函数 _is_orderable_category 单测 ─────────────────────────

def test_type1_is_orderable():
    """type=1（店家自建分类）→ 全部保留。"""
    assert _is_orderable_category(_cat(1, "饮料", type_=1)) is True
    assert _is_orderable_category(_cat(2, "零食", type_=1)) is True


def test_type2_with_type_value_5_combo_is_orderable():
    """type=2 type_value=5（商品套餐）→ 可下单实体，保留。"""
    assert _is_orderable_category(_cat(1, "商品套餐", type_=2, type_value=5)) is True


def test_type2_with_type_value_minus1_recommendation_is_orderable():
    """type=2 type_value=-1（推荐）→ 可下单视图，保留。"""
    assert _is_orderable_category(_cat(1, "推荐", type_=2, type_value=-1)) is True


def test_type2_promotion_rules_are_filtered():
    """type=2 type_value=1/2/3/4 → 纯促销规则，丢弃。"""
    assert _is_orderable_category(_cat(1, "限时促销", type_=2, type_value=1)) is False
    assert _is_orderable_category(_cat(2, "买N件打折", type_=2, type_value=2)) is False
    assert _is_orderable_category(_cat(3, "第N件打折", type_=2, type_value=3)) is False
    assert _is_orderable_category(_cat(4, "满额立减", type_=2, type_value=4)) is False


def test_type2_with_type_value_6_other_is_filtered():
    """type=2 type_value=6（其他）→ 噪声，丢弃。"""
    assert _is_orderable_category(_cat(1, "其他", type_=2, type_value=6)) is False


def test_unknown_type_is_kept_for_safety():
    """未知 type 值 → 保留（保守容错，不丢未来枚举扩展）。"""
    assert _is_orderable_category(_cat(1, "未来类型", type_=99)) is True


# ── 工具入口 goods_categories 集成单测 ─────────────────────────

@pytest.mark.asyncio
async def test_goods_categories_filters_upstream_response():
    """模拟真实上游返回（混合列表）→ 工具层过滤后只剩可下单分类。"""
    upstream_raw = {
        "code": 200,
        "msg": "success",
        "data": [
            _cat(916, "推荐", type_=2, type_value=-1),
            _cat(959, "限时促销", type_=2, type_value=1),
            _cat(960, "买N件打折", type_=2, type_value=2),
            _cat(961, "第N件打折", type_=2, type_value=3),
            _cat(962, "满额立减", type_=2, type_value=4),
            _cat(963, "商品套餐", type_=2, type_value=5),
            _cat(949, "其他", type_=2, type_value=6),
            _cat(951, "快餐", type_=1),
            _cat(923, "饮料", type_=1),
            _cat(922, "零食", type_=1),
        ],
    }
    with patch(
        "apps.moii.tools.food._get",
        new=AsyncMock(return_value=upstream_raw),
    ), patch("apps.moii.tools.food._site_id", return_value="5009992233"):
        result = await goods_categories({}, client=None)

    names = [c["name"] for c in result["data"]]
    # 保留：推荐 / 商品套餐 / 快餐 / 饮料 / 零食
    assert "推荐" in names
    assert "商品套餐" in names
    assert "快餐" in names
    assert "饮料" in names
    assert "零食" in names
    # 丢掉：限时促销 / 买N件打折 / 第N件打折 / 满额立减 / 其他
    assert "限时促销" not in names
    assert "买N件打折" not in names
    assert "第N件打折" not in names
    assert "满额立减" not in names
    assert "其他" not in names
    assert len(result["data"]) == 5


@pytest.mark.asyncio
async def test_goods_categories_passthrough_non_list_data():
    """上游返回非 list data（如 None 或 error）→ 工具层不动，避免引入意外异常。"""
    upstream_raw = {"code": 500, "msg": "upstream error", "data": None}
    with patch(
        "apps.moii.tools.food._get",
        new=AsyncMock(return_value=upstream_raw),
    ), patch("apps.moii.tools.food._site_id", return_value="5009992233"):
        result = await goods_categories({}, client=None)
    assert result["data"] is None  # 原样透传
    assert result["code"] == 500


@pytest.mark.asyncio
async def test_goods_categories_empty_list_returns_empty():
    """上游返回空 list → 工具层返回空 list（不报错）。"""
    with patch(
        "apps.moii.tools.food._get",
        new=AsyncMock(return_value={"code": 200, "msg": "ok", "data": []}),
    ), patch("apps.moii.tools.food._site_id", return_value="5009992233"):
        result = await goods_categories({}, client=None)
    assert result["data"] == []
