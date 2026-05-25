"""DEC-A scope ctxmgr：set→current_operator() 命中→reset 干净；
C8 sentinel：role≠system 或多店 → AssertionError（防 human/多店越权混入背景链路）。

M1 reconcile：current_operator() 未 set 时抛 AssertionError（非返回 None），
故"干净"断言读底层 _CURRENT_OPERATOR.get() is None。
"""

from __future__ import annotations

import pytest

from apps.bot8p.auth_operator import _CURRENT_OPERATOR, OperatorScope, current_operator
from apps.bot8p.scope import operator_scope


@pytest.mark.asyncio
async def test_set_hit_reset_clean():
    assert _CURRENT_OPERATOR.get() is None
    async with operator_scope(OperatorScope("system:alert", ("A",), "system")):
        assert current_operator().store_ids == ("A",)
    assert _CURRENT_OPERATOR.get() is None


@pytest.mark.asyncio
async def test_non_system_role_rejected():
    with pytest.raises(AssertionError):
        async with operator_scope(OperatorScope("u1", ("A",), "human")):
            pass
    assert _CURRENT_OPERATOR.get() is None  # 拒绝时不得留下脏 scope


@pytest.mark.asyncio
async def test_multi_store_rejected():
    with pytest.raises(AssertionError):
        async with operator_scope(OperatorScope("system:alert", ("A", "B"), "system")):
            pass
    assert _CURRENT_OPERATOR.get() is None
