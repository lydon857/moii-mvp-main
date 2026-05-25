"""DEC-A：跨 M2/M3/M4 共享的 operator scope ctxmgr。
wrap M1 auth_operator.set_operator/reset_operator（同一 ContextVar _CURRENT_OPERATOR）。
背景告警单店 scope = OperatorScope("system:alert", (store_id,), "system")。

本模块置于 L3 apps/bot8p/scope.py（非 engine/scope.py）：它 import L3 auth_operator，
放 L1 会造成 L1→L3 反向依赖，import-linter 拒收。
"""
from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator

from apps.bot8p.auth_operator import OperatorScope, reset_operator, set_operator


@contextlib.asynccontextmanager
async def operator_scope(scope: OperatorScope) -> AsyncIterator[None]:
    # C8 sentinel：背景调用必须 system 角色 + 单店（防 human/多店越权混入背景链路）
    assert scope.role == "system", "C8: background scope must be role=system"
    assert len(scope.store_ids) == 1, "C8: background scope must be single-store"
    token = set_operator(scope)
    try:
        yield
    finally:
        reset_operator(token)
