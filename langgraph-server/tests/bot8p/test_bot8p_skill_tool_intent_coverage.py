"""F5 follow-up：skill tools.json 声明的工具必须能在该 skill 的 intent 路径下被调用。

背景：run_skill_agent 把 effective_intent（= skill 目录名）透传给 bot8p agent，
agent 再用 execute_tool(tool, args, intent=<skill>, app="bot8p") 调工具。
execute_tool 按 intent_categories 校验：若工具的 intent_categories 不含该 skill 名，
LLM/router 路径会返回 tool_intent_mismatch，导致 skill.md 声明的能力运行时不可用。

本测试静态保证：每个 bot8p skill 在 tools.json 里声明的每个工具，
其 intent_categories 都包含该 skill 名（且不是 system_only）。
并对 insight_query 做一次 execute_tool 端到端放行断言。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

# 触发工具注册（import 副作用：把所有 bot8p 工具登记进 TOOL_REGISTRY）
import apps.bot8p.tools  # noqa: F401
import apps.bot8p  # noqa: F401  用于定位 skills 目录
from engine.tool_registry import TOOL_REGISTRY, execute_tool

_SKILLS_DIR = Path(apps.bot8p.__file__).parent / "skills"


def _skill_tool_pairs() -> list[tuple[str, str]]:
    """展开成 (skill_intent, tool_name) 列表，供参数化。"""
    pairs: list[tuple[str, str]] = []
    for skill_dir in sorted(_SKILLS_DIR.iterdir()):
        tools_file = skill_dir / "tools.json"
        if not skill_dir.is_dir() or not tools_file.exists():
            continue
        tools = json.loads(tools_file.read_text(encoding="utf-8"))
        for t in tools:
            pairs.append((skill_dir.name, t["name"]))
    return pairs


@pytest.mark.parametrize("intent,tool_name", _skill_tool_pairs())
def test_declared_tool_callable_under_skill_intent(intent: str, tool_name: str):
    """skill 声明的工具必须在该 skill intent 路径下可调用。"""
    assert tool_name in TOOL_REGISTRY, (
        f"skill '{intent}' 声明的工具 '{tool_name}' 未注册"
    )
    tool = TOOL_REGISTRY[tool_name]
    assert not tool.system_only, (
        f"skill '{intent}' 声明了 system_only 工具 '{tool_name}'，"
        f"LLM intent 路径无法调用（会返回 tool_is_system_only）"
    )
    assert intent in tool.intent_categories, (
        f"工具 '{tool_name}' 的 intent_categories={tool.intent_categories} "
        f"不含 skill '{intent}'，运行时会被 execute_tool 拦为 tool_intent_mismatch"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool_name",
    [t for s, t in _skill_tool_pairs() if s == "insight_query"],
)
async def test_insight_query_tools_pass_intent_guard(tool_name: str):
    """insight_query 声明的每个工具，走 execute_tool intent 路径都不被拦截。

    用 mock client 让 handler 不发真实请求；只验证 intent guard 放行
    （不返回 tool_intent_mismatch / tool_is_system_only），不校验上游返回内容。
    """
    from unittest.mock import AsyncMock, patch

    fake_resp = {"code": 200, "data": {}}
    with (
        patch("apps.bot8p.tools.manager.auth_request", AsyncMock(return_value=fake_resp)),
        patch("apps.bot8p.tools.utils.UPSTREAM_AUTH_USERNAME", "test-site-001"),
    ):
        r = await execute_tool(tool_name, {}, intent="insight_query", app="bot8p")

    assert r.get("error") not in ("tool_intent_mismatch", "tool_is_system_only"), (
        f"insight_query 调 '{tool_name}' 被 intent guard 拦截：{r.get('error')}"
    )
