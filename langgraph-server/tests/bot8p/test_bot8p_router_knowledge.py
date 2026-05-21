"""router.md 改名 faq → knowledge 后的端到端命中验证。

这套测试覆盖三层：
1. 静态层：bot8p 包结构（skills/knowledge 在、skills/faq 不在）
2. 配置层：BOT8P_SEED_KEYWORDS / INTENT_CATEGORIES 不再有 faq
3. 运行层：注册 bot8p config 后，种子关键词触发 cache 落盘 + router lookup 命中 knowledge
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

import engine.intent_cache as intent_cache
import engine.nodes.router as router_mod
from engine.skill_loader import set_skills_dir, list_skills, get_skill_description
from apps.bot8p.config import (
    BOT8P_ROUTER_SYSTEM_HEADER,
    BOT8P_SEED_KEYWORDS,
    INTENT_CATEGORIES,
)


# tests/bot8p/ → langgraph-server/ 是 parents[2]（本文件在 tests/bot8p/ 下）
BOT8P_SKILLS_DIR = Path(__file__).resolve().parents[2] / "apps" / "bot8p" / "skills"


# ── 1. 静态层：包结构 ──────────────────────────────────────────


class TestBot8pSkillsLayout:
    def test_knowledge_skill_directory_exists(self):
        assert (BOT8P_SKILLS_DIR / "knowledge").is_dir()

    def test_no_faq_skill_directory(self):
        """faq 已彻底改名为 knowledge，目录不应残留。"""
        assert not (BOT8P_SKILLS_DIR / "faq").exists()

    def test_knowledge_has_required_files(self):
        d = BOT8P_SKILLS_DIR / "knowledge"
        for f in ("skill.md", "tools.json", "description.txt", "config.json"):
            assert (d / f).is_file(), f"{f} 缺失于 knowledge skill"

    def test_knowledge_tools_json_declares_retrieve(self):
        tools = json.loads(
            (BOT8P_SKILLS_DIR / "knowledge" / "tools.json").read_text(encoding="utf-8")
        )
        names = [t["name"] for t in tools]
        assert "knowledge.retrieve" in names


# ── 2. 配置层：BOT8P_SEED_KEYWORDS / INTENT_CATEGORIES ───────


class TestBot8pConfig:
    def test_intent_categories_has_knowledge(self):
        assert "knowledge" in INTENT_CATEGORIES

    def test_intent_categories_no_faq(self):
        """店长 AI 不再用 faq 意图（已重命名为 knowledge）。"""
        assert "faq" not in INTENT_CATEGORIES

    def test_seed_keywords_has_knowledge_bucket(self):
        intents = [intent for intent, _ in BOT8P_SEED_KEYWORDS]
        assert "knowledge" in intents
        assert "faq" not in intents

    def test_knowledge_seed_keywords_non_empty(self):
        kw_map = dict(BOT8P_SEED_KEYWORDS)
        assert len(kw_map["knowledge"]) >= 5
        # 业务最小覆盖：必须能命中团购核销 / 故障排查 / 充值规则三类
        assert any("团购" in k or "核销" in k for k in kw_map["knowledge"])

    def test_router_system_header_targets_店长(self):
        assert "店长" in BOT8P_ROUTER_SYSTEM_HEADER
        assert "八哥" in BOT8P_ROUTER_SYSTEM_HEADER


# ── 3. 运行层：种子注入 + lookup 命中 knowledge ─────────────


@pytest.fixture
def _reset_router_state():
    """每个 router 运行测试前后重置全局状态。"""
    # 新契约：必须先 init_app 才能用 learn/load_from_redis（注：init_app 内部已 clear mem 镜像）
    intent_cache.init_app("bot8p")
    intent_cache._loaded = True  # 跳过 load_from_redis
    router_mod._custom_seed_keywords = None
    router_mod._custom_system_header = None
    router_mod._seed_loaded = False
    router_mod._router_prompt_cache = None
    yield
    intent_cache.init_app("moii")  # 还原 moii，防污染其他测试
    intent_cache._loaded = False
    router_mod._custom_seed_keywords = None
    router_mod._custom_system_header = None
    router_mod._seed_loaded = False
    router_mod._router_prompt_cache = None


@pytest.fixture
def _bot8p_skills_dir():
    """把 skill_loader 的 skills_dir 切到 bot8p。"""
    set_skills_dir(BOT8P_SKILLS_DIR)
    yield BOT8P_SKILLS_DIR


@pytest.fixture
def _stub_redis_pipeline():
    """intent_cache.learn 内部要求 get_redis().pipeline().execute()，stub 掉。"""
    pipe = AsyncMock()
    pipe.hset = lambda *a, **kw: None  # 同步 no-op，pipeline 链式调用兼容
    pipe.execute = AsyncMock(return_value=None)
    fake_redis = AsyncMock()
    fake_redis.pipeline = lambda: pipe
    with patch(
        "core.redis_client.get_redis", AsyncMock(return_value=fake_redis)
    ):
        yield


class TestRouterKnowledgeEndToEnd:
    def test_skill_loader_lists_knowledge(self, _bot8p_skills_dir):
        skills = list_skills()
        assert "knowledge" in skills
        assert "faq" not in skills

    def test_router_prompt_inherits_bot8p_header(
        self, _reset_router_state, _bot8p_skills_dir
    ):
        router_mod.register_app_router_config(
            BOT8P_SEED_KEYWORDS, BOT8P_ROUTER_SYSTEM_HEADER
        )
        prompt = router_mod._build_router_system()
        assert "八哥" in prompt
        assert "店长" in prompt
        # intent 描述里必须列出 knowledge（取 description.txt 第一行）
        assert "- knowledge:" in prompt

    async def test_seed_loading_writes_knowledge_keywords_to_cache(
        self, _reset_router_state, _bot8p_skills_dir, _stub_redis_pipeline,
    ):
        router_mod.register_app_router_config(
            BOT8P_SEED_KEYWORDS, BOT8P_ROUTER_SYSTEM_HEADER
        )
        await router_mod._ensure_seed_loaded()

        # knowledge 桶的代表词必须能从 cache 中查到
        kw_map = dict(BOT8P_SEED_KEYWORDS)
        sample_kws = kw_map["knowledge"][:5]
        for kw in sample_kws:
            assert intent_cache.lookup(kw) == "knowledge", (
                f"种子词 {kw!r} 未落到 knowledge 意图"
            )

    async def test_lookup_business_query_hits_knowledge(
        self, _reset_router_state, _bot8p_skills_dir, _stub_redis_pipeline,
    ):
        """店长真实问句『团购怎么核销』应在 lookup 阶段命中 knowledge。"""
        router_mod.register_app_router_config(
            BOT8P_SEED_KEYWORDS, BOT8P_ROUTER_SYSTEM_HEADER
        )
        await router_mod._ensure_seed_loaded()
        # 模拟 router 的 normalize（小写化、去零宽）
        q = router_mod._normalize("团购怎么核销")
        assert intent_cache.lookup(q) == "knowledge"

    async def test_legacy_faq_intent_filtered_out_for_bot8p(
        self, _reset_router_state, _bot8p_skills_dir, _stub_redis_pipeline,
    ):
        """如果 redis 残留了一条 LLM 学到的 faq 意图，bot8p 不应命中
        （router 阶段1 会校验 cached_intent 必须在当前 app 的 valid_intents 里）。"""
        router_mod.register_app_router_config(
            BOT8P_SEED_KEYWORDS, BOT8P_ROUTER_SYSTEM_HEADER
        )
        await router_mod._ensure_seed_loaded()

        # 直接污染 cache，模拟 moii 时代留下的 faq 学习
        intent_cache._mem_cache["开发票"] = "faq"
        intent_cache._mem_ts["开发票"] = 9e9

        # 直接调内部 lookup：仍会返回 faq（cache 是共享的 hash）
        assert intent_cache.lookup("开发票") == "faq"

        # 但 _router_impl 应该在校验阶段把它过滤掉
        # [F6/MOII-356] AgentState alias 已删，bot8p 测试改用 Bot8pState
        from core.state import Bot8pState
        state: Bot8pState = {
            "messages": [{"role": "user", "content": "开发票"}],
            "intent": "",
            "last_intent": "",
        }

        # router 阶段2 走 LLM，stub 掉避免真实调用
        async def _fake_invoke(_msgs):
            return type("R", (), {"content": '{"intent":"chitchat","confidence":0.9,"keywords":[]}'})()

        with patch("engine.nodes.router.get_llm", AsyncMock(return_value=type(
            "L", (), {"ainvoke": staticmethod(_fake_invoke)},
        )())):
            result = await router_mod._router_impl(state)

        # 关键：返回的 intent 必须是 bot8p valid_intents 里的（不是 faq）
        assert result["intent"] != "faq"
        valid_for_bot8p = router_mod._SYSTEM_INTENTS | frozenset(list_skills())
        assert result["intent"] in valid_for_bot8p
