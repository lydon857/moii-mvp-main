"""care 极简版单元测试：recommend / messages / 公式。"""

from __future__ import annotations

import os
os.environ.setdefault("CARE_ENABLED", "true")


# ── recommend 分档 ──────────────────────────────────────


def test_recommend_no_history():
    from apps.moii.services.care.recommend import match_packages
    res = match_packages(12.0, [], [])
    assert len(res) == 1
    assert res[0]["amount"] == 100
    assert res[0]["reason"] == "新会员推荐"


def test_recommend_daily_tier():
    from apps.moii.services.care.recommend import match_packages
    res = match_packages(12.0, [{"type": "recharge", "amount": 80}], [])
    assert res[0]["reason"] == "日常档"


def test_recommend_medium_tier():
    from apps.moii.services.care.recommend import match_packages
    res = match_packages(12.0, [{"type": "recharge", "amount": 200}], [])
    assert len(res) == 2
    assert res[0]["amount"] == 200
    assert res[0]["reason"] == "你常充档位"


def test_recommend_heavy_tier():
    from apps.moii.services.care.recommend import match_packages
    res = match_packages(12.0, [{"type": "recharge", "amount": 500}], [])
    assert len(res) == 2
    assert res[0]["amount"] == 300
    assert res[0]["reason"] == "你常充档位"


def test_recommend_nearest_package():
    from apps.moii.services.care.recommend import match_packages
    upstream = [
        {"name": "充50送5", "amount": 50},
        {"name": "充150送30", "amount": 150},
    ]
    res = match_packages(12.0, [{"type": "recharge", "amount": 200}], upstream)
    assert res[0]["name"] == "充150送30"   # 离 200 最近


# ── messages 文案 ─────────────────────────────────────


def test_messages_no_package_fallback():
    from apps.moii.services.care.messages import build_text
    txt = build_text(12.0, [])
    assert "12" in txt
    assert "前台" in txt


def test_messages_single_package():
    from apps.moii.services.care.messages import build_text
    txt = build_text(12.0, [{"name": "充100送20", "amount": 100, "reason": "日常档"}])
    assert "充100送20" in txt
    assert "日常档" in txt


def test_messages_two_packages():
    from apps.moii.services.care.messages import build_text
    txt = build_text(12.0, [
        {"name": "充200送50", "amount": 200, "reason": "你常充档位"},
        {"name": "充100送20", "amount": 100, "reason": "灵活小档"},
    ])
    assert "充200送50" in txt
    assert "充100送20" in txt


def test_messages_balance_integer_format():
    from apps.moii.services.care.messages import build_text
    txt = build_text(12.0, [])
    assert "12.0" not in txt   # 整数显整数
    assert "12" in txt


# ── area_price 反查 ───────────────────────────────────


def test_area_price_lookup():
    from apps.moii.services.care.handler import _area_price_for
    assert _area_price_for("普通区") == 5.0
    assert _area_price_for("电竞区") == 8.0
    assert _area_price_for("VIP区") == 12.0
    assert _area_price_for("未知区") == 8.0   # default


def test_area_price_fuzzy_match():
    """P2#11：area_name 含 VIP / 电竞 / 普通 关键词应模糊命中对应单价。"""
    from apps.moii.services.care.handler import _area_price_for
    # 上游业务名变体
    assert _area_price_for("VIP包间(2楼)") == 12.0
    assert _area_price_for("vip01") == 12.0       # 大小写不敏感（通过 upper）
    assert _area_price_for("电竞A区") == 8.0
    assert _area_price_for("电竞包间-3") == 8.0
    assert _area_price_for("普通-15") == 5.0
    # 仍走默认的兜底
    assert _area_price_for("奇葩名") == 8.0
    assert _area_price_for("") == 8.0
    assert _area_price_for(None) == 8.0


def test_fen2yuan():
    from apps.moii.services.care.handler import _fen2yuan
    assert _fen2yuan(3000) == 30.0


# ── P2#7 防御性 round 验证 ───────────────────────────────


def test_recommend_amount_round_normalization():
    """近 30 天充值流水里如果出现 float 漂移值，分档判断应稳定。"""
    from apps.moii.services.care.recommend import _max_recharge_amount
    # 0.1 + 0.2 = 0.30000000004 这种典型漂移
    res = _max_recharge_amount([
        {"type": "recharge", "amount": 0.1 + 0.2},
        {"type": "recharge", "amount": 199.99999999998},
    ])
    # round(2) 后应是 200.0（200 档触发中等档）
    assert res == 200.0


# ── P2#8 _extract 共享 helper 行为 ──────────────────────


def test_extract_data_flat():
    """billing.balance 平结构 → 返本层 dict。"""
    from apps.moii.services.care._internal import extract_data
    res = {"success": True, "data": {"total_balance": 12.0, "online": True}}
    assert extract_data(res) == {"total_balance": 12.0, "online": True}


def test_extract_data_nested():
    """billing.consume 嵌套结构 → 返外层（含 data 子字段供 unwrap）。"""
    from apps.moii.services.care._internal import extract_data
    res = {"success": True, "data": {"data": [{"type": "recharge", "amount": 100}]}}
    out = extract_data(res)
    assert "data" in out and isinstance(out["data"], list)


def test_extract_data_failed():
    """success=False / 缺字段 → 返 {}。"""
    from apps.moii.services.care._internal import extract_data
    assert extract_data({"success": False, "error": "x"}) == {}
    assert extract_data({}) == {}
    assert extract_data(None) == {}    # type: ignore[arg-type]
