"""bot8p L3 intake 节点单元测试 — bot8p_auth_level + bot8p_intake_node。"""

from __future__ import annotations

import pytest

from apps.bot8p.nodes.intake import bot8p_auth_level, bot8p_intake_node


class TestBot8pAuthLevel:
    def test_identified_when_operator_and_store_present(self):
        state = {"operator_id": "op1", "store_id": "s1"}
        assert bot8p_auth_level(state) == "identified"

    def test_unauth_when_empty(self):
        assert bot8p_auth_level({}) == "unauth"


class TestBot8pIntakeNode:
    @pytest.mark.asyncio
    async def test_returns_auth_level_and_empty_facts(self):
        # IntakeBase.intake 返 partial updates dict（非完整 state）：
        # auth_level（来自 bot8p_auth_level）+ bot8p_facts（M1 facts_loader 返 {}）
        updates = await bot8p_intake_node({"operator_id": "op1", "store_id": "s1"})

        # auth-level 结果在返回的 state（partial updates）里
        assert updates["auth_level"] == "identified"
        # M1: facts_loader 返 {} → namespaced key 注入空 dict
        assert updates["bot8p_facts"] == {}
