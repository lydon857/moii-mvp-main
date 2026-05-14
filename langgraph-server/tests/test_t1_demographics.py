"""T1 (#96) demographics 4 key 单测

覆盖：
- memory_keys 4 个新 key 已注册 + KEY_META 元信息正确
- _bucket_age 区间边界
- _build_demographics_facts 从 **user.info** 返回构造 facts list 正确
- _build_demographics_facts 从 user.init 真实响应构造 → 0 facts（回归 review 第三轮 P1）
- save_facts 公共 API 接受 facts list 调用 _upsert_fact

不在此覆盖（W2 隐私 doc 过审后补）：
- 5 个 health key（HEIGHT_CM/WEIGHT_KG/BODY_FAT_PCT/HEALTH_TAGS/DIETARY_PREF）
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from memory.memory_keys import MemoryKey, KEY_META, VALID_KEYS


# ── memory_keys 注册 ──────────────────────────────────


def test_demographics_keys_registered_in_enum():
    assert MemoryKey.SEX.value == "sex"
    assert MemoryKey.AGE_RANGE.value == "age_range"
    assert MemoryKey.ACCOUNT_LEVEL.value == "account_level"
    assert MemoryKey.AREA_NAME.value == "area_name"


def test_demographics_keys_in_valid_set():
    for k in ("sex", "age_range", "account_level", "area_name"):
        assert k in VALID_KEYS


def test_demographics_key_meta_category_local_scope():
    for k in (MemoryKey.SEX, MemoryKey.AGE_RANGE,
              MemoryKey.ACCOUNT_LEVEL, MemoryKey.AREA_NAME):
        meta = KEY_META[k]
        assert meta["category"] == "demographics"
        assert meta["scope"] == "local"
        assert meta["value_type"] == "string"


# ── _bucket_age 区间 ──────────────────────────────────


def test_bucket_age_boundaries():
    from engine.nodes.intake import _bucket_age
    assert _bucket_age(None) == ""
    assert _bucket_age(0) == ""
    assert _bucket_age(-1) == ""
    assert _bucket_age(16) == "16-17"
    assert _bucket_age(17) == "16-17"
    assert _bucket_age(18) == "18-24"
    assert _bucket_age(24) == "18-24"
    assert _bucket_age(25) == "25-34"
    assert _bucket_age(34) == "25-34"
    assert _bucket_age(35) == "35-44"
    assert _bucket_age(45) == "45-54"
    assert _bucket_age(55) == "55+"
    assert _bucket_age(99) == "55+"


# ── _build_demographics_facts ─────────────────────────


def test_build_demographics_full():
    """user.info 返回完整数据 → 4 facts 全产出

    参照 api-server/apps/user/services.py:34 build_client_user_summary 真实返回 shape：
    gender(中文)/age(int)/level_name(中文)/area_name(string)。
    """
    from engine.nodes.intake import _build_demographics_facts
    data = {
        "gender": "男",
        "age": 28,
        "account_level": 3,
        "level_name": "金卡会员",
        "area_name": "上海",
    }
    facts = _build_demographics_facts(data)
    assert len(facts) == 4
    by_key = {f["key"]: f for f in facts}
    assert by_key["sex"]["value"] == "male"
    assert by_key["age_range"]["value"] == "25-34"
    assert by_key["account_level"]["value"] == "金卡会员"
    assert by_key["area_name"]["value"] == "上海"
    # source/scope 元信息
    for f in facts:
        assert f["category"] == "demographics"
        assert f["source"] == "explicit"
        assert f["scope"] == "local"
        assert f["value_type"] == "string"


def test_build_demographics_real_user_init_response_returns_empty():
    """回归：把 **真实 user.init 响应 shape** 喂给 builder → 必须返回 [] 而非"成功"。

    review #96 第三轮 P1（5/13 feiyu）根因：旧代码 `_build_demographics_facts(init_data)`
    用错了数据源 — user.init（/api/user/init → memory/main.py:131-139）只返回 summary/
    paper_id/user_name/site_id/session_id/is_new_user/total_visits，不含 gender/age/
    level_name/area_name。这个 case 锚定：以后如果有人误把 init_data 接回去，单测立刻
    炸出 no-op 链路。

    数据源以仓库内 api-server/apps/memory/main.py 真实接口契约为准。
    """
    from engine.nodes.intake import _build_demographics_facts
    real_user_init_response = {
        "summary": "张三 18-24 岁 金卡会员",
        "paper_id": "CARD123",
        "user_name": "张三",
        "site_id": "5009992233",
        "session_id": "sess-xyz",
        "is_new_user": False,
        "total_visits": 5,
    }
    assert _build_demographics_facts(real_user_init_response) == []


def test_build_demographics_none_input_returns_empty():
    """user_info 可能为 None（直接给 paper_id 且无 machine_id 触发 user.info）→ []。"""
    from engine.nodes.intake import _build_demographics_facts
    assert _build_demographics_facts(None) == []


def test_build_demographics_female():
    from engine.nodes.intake import _build_demographics_facts
    facts = _build_demographics_facts({"gender": "女", "age": 22})
    sex_fact = next(f for f in facts if f["key"] == "sex")
    assert sex_fact["value"] == "female"


def test_build_demographics_unknown_gender_skipped():
    """gender 不在男/女 → 不写 sex fact"""
    from engine.nodes.intake import _build_demographics_facts
    facts = _build_demographics_facts({"gender": "未知", "age": 30, "level_name": "银卡会员"})
    keys = {f["key"] for f in facts}
    assert "sex" not in keys
    assert "age_range" in keys
    assert "account_level" in keys


def test_build_demographics_empty_data():
    from engine.nodes.intake import _build_demographics_facts
    assert _build_demographics_facts({}) == []
    assert _build_demographics_facts(None) == []


def test_build_demographics_missing_fields_partial():
    """只有部分字段 → 只写有数据的 facts"""
    from engine.nodes.intake import _build_demographics_facts
    facts = _build_demographics_facts({"area_name": "北京"})
    assert len(facts) == 1
    assert facts[0]["key"] == "area_name"
    assert facts[0]["value"] == "北京"


def test_build_demographics_level_name_temp_card_filtered():
    """临时卡（account_level=0 default 兜底）→ 不写 account_level

    services.py `d.get("account_level", 0)` 上游缺字段 / 真实 0 都会落
    "临时卡"，无法区分，保守跳过。
    """
    from engine.nodes.intake import _build_demographics_facts
    facts = _build_demographics_facts({"level_name": "临时卡", "area_name": "上海"})
    keys = {f["key"] for f in facts}
    assert "account_level" not in keys
    assert "area_name" in keys


def test_build_demographics_level_name_fallback_filtered():
    """LEVEL_CN.get fallback 出 '等级N' 字符串 → 不写（脏数据）"""
    from engine.nodes.intake import _build_demographics_facts
    facts = _build_demographics_facts({"level_name": "等级99"})
    assert facts == []


def test_build_demographics_level_name_valid_levels_all_accepted():
    """白名单 4 档真实级别全部接受（普通/银卡/金卡/钻石）"""
    from engine.nodes.intake import _build_demographics_facts
    for level in ("普通会员", "银卡会员", "金卡会员", "钻石会员"):
        facts = _build_demographics_facts({"level_name": level})
        assert len(facts) == 1
        assert facts[0]["key"] == "account_level"
        assert facts[0]["value"] == level


def test_build_demographics_empty_level_name_filtered():
    """level_name 为空字符串 / None → 跳过"""
    from engine.nodes.intake import _build_demographics_facts
    assert _build_demographics_facts({"level_name": ""}) == []
    assert _build_demographics_facts({"level_name": None}) == []


# ── save_facts 公共 API ───────────────────────────────


@pytest.mark.asyncio
async def test_save_facts_empty_returns_zero():
    from memory.memory_writer import save_facts
    n = await save_facts(paper_id="p1", facts=[])
    assert n == 0


@pytest.mark.asyncio
async def test_save_facts_no_paper_id_returns_zero():
    from memory.memory_writer import save_facts
    n = await save_facts(paper_id="", facts=[{"category": "demographics", "key": "sex", "value": "male"}])
    assert n == 0


@pytest.mark.asyncio
async def test_save_facts_calls_upsert_per_fact():
    """4 facts → _upsert_fact 被 await 4 次"""
    from contextlib import asynccontextmanager
    from unittest.mock import MagicMock
    from memory import memory_writer

    facts = [
        {"category": "demographics", "key": "sex", "value": "male", "value_type": "string", "source": "explicit", "scope": "local"},
        {"category": "demographics", "key": "age_range", "value": "25-34", "value_type": "string", "source": "explicit", "scope": "local"},
        {"category": "demographics", "key": "account_level", "value": "金卡", "value_type": "string", "source": "explicit", "scope": "local"},
        {"category": "demographics", "key": "area_name", "value": "上海", "value_type": "string", "source": "explicit", "scope": "local"},
    ]

    # fake conn 含 transaction() 返回 async context manager
    fake_conn = MagicMock()
    @asynccontextmanager
    async def _txn():
        yield None
    fake_conn.transaction = MagicMock(return_value=_txn())
    # 需要每次调用产生新的 cm（避免 second await 上同一个 cm 报错）
    fake_conn.transaction = MagicMock(side_effect=lambda *a, **kw: _txn())

    # fake pool.acquire() 返回 async context manager
    fake_pool = MagicMock()
    @asynccontextmanager
    async def _acq():
        yield fake_conn
    fake_pool.acquire = MagicMock(side_effect=lambda *a, **kw: _acq())

    with patch.object(memory_writer, "get_pool", new=AsyncMock(return_value=fake_pool)), \
         patch.object(memory_writer, "_upsert_fact", new=AsyncMock()) as mock_upsert:
        n = await memory_writer.save_facts(paper_id="p1", facts=facts, site_id="5009992233")

    assert n == 4
    assert mock_upsert.await_count == 4
