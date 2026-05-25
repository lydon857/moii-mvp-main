"""C8 隔离：背景告警链路共享 operator_scope（DEC-A），每店串行 set→reset 不串台。

M1 reconcile：auth_operator.current_operator() 在未 set 时 `assert scope is not None`
会抛 AssertionError（签名 -> OperatorScope，非 Optional）。plan 文本假定其返回 None；
实际 M1 不返回 None。故"scope 干净"断言直接读底层 ContextVar `_CURRENT_OPERATOR.get()
is None`（不改 M1 代码），有 scope 时才调 current_operator()。
"""

from __future__ import annotations

import pytest

from apps.bot8p.auth_operator import (
    _CURRENT_OPERATOR,
    OperatorScope,
    current_operator,
)
from apps.bot8p.scope import operator_scope


def _sys(store_id: str) -> OperatorScope:
    return OperatorScope(operator_id="system:alert", store_ids=(store_id,), role="system")


@pytest.mark.asyncio
async def test_scope_set_and_reset():
    assert _CURRENT_OPERATOR.get() is None
    async with operator_scope(_sys("A")):
        scope = current_operator()
        assert scope.operator_id == "system:alert" and scope.store_ids == ("A",)
        assert scope.role == "system"
    assert _CURRENT_OPERATOR.get() is None  # reset 后干净


@pytest.mark.asyncio
async def test_serial_stores_no_cross_leak():
    seen = []
    for store in ("A", "B"):
        async with operator_scope(_sys(store)):
            seen.append(current_operator().store_ids[0])
        assert _CURRENT_OPERATOR.get() is None  # 每店结束必 reset
    assert seen == ["A", "B"]


@pytest.mark.asyncio
async def test_background_scope_is_single_store_system_role():
    async with operator_scope(_sys("A")):
        scope = current_operator()
        assert len(scope.store_ids) == 1 and scope.role == "system"
        assert scope.operator_id.startswith("system:")
