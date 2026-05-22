"""
SkillLoader — 借鉴 Claude Code SKILL.md 模式
将 Agent 的系统提示词、工具列表从 Python 代码中剥离到独立文件。

目录结构：
  skills/
  ├── billing/
  │   ├── description.txt       ← 1-2行触发条件（router 元数据）
  │   ├── skill.md              ← 系统提示词（运营直接编辑，热更新）
  │   ├── tools.json            ← 工具列表（含 required_context）
  │   ├── config.json           ← max_iterations, fallback_message
  │   ├── fast_paths.json       ← 快速路径规则（可选）
  │   └── instant_answers.json  ← 零延迟回答（可选，faq/game）
  └── ...

核心接口：
  run_skill_agent(intent, user_message, context, history)
    → 动态加载 skill，调通用执行器，无需单独 Agent 文件

添加新技能：在 skills/ 下新建目录，写配置文件，零 Python 代码。
"""

from __future__ import annotations

import json
import logging
import os
import time
from contextvars import ContextVar
from importlib import import_module
from pathlib import Path

logger = logging.getLogger("skill_loader")

# 当前请求所属 app（"moii" / "bot8p" / ...）。
# ContextVar 是 asyncio 任务作用域的，每个请求各自独立，互不污染。
# 默认值保持 "moii" 以兼容历史调用方未注入时的行为。
_current_app: ContextVar[str] = ContextVar("current_app", default="moii")


def set_current_app(name: str) -> None:
    """请求入口处调用，把当前 app 名注入 ContextVar，供 run_skill_agent 路由。"""
    _current_app.set(name)


def get_current_app() -> str:
    return _current_app.get()


# 各 app 在 lifespan 注册自己的 fallback 人设描述。
# 缺 skill.md 时 load_skill 走这里兜底，避免硬编码 "小墨" 漂到 bot8p 等其他 app。
# 默认 moii 的人设保留为最终兜底，无注册时不变历史行为。
_app_personas: dict[str, str] = {
    "moii": "你是小墨，网吧 AI 助手。请帮助用户解决{intent}相关问题。",
}


def register_app_persona(app_name: str, persona_template: str) -> None:
    """注册 app 的 fallback 人设模板（含 {intent} 占位符）。app 在 lifespan 中调用一次即可。"""
    _app_personas[app_name] = persona_template


def _persona_fallback(intent: str) -> str:
    template = _app_personas.get(_current_app.get(), _app_personas["moii"])
    return template.format(intent=intent)

# engine 不应硬编码 app skills 路径。优先 SKILLS_DIR 环境变量；
# 否则等 app 在启动时调 set_skills_dir() 注入。
_SKILLS_DIR = Path(os.getenv("SKILLS_DIR", "")) if os.getenv("SKILLS_DIR") else None
_RELOAD_INTERVAL = float(os.getenv("SKILL_RELOAD_INTERVAL", "30"))


def set_skills_dir(path: Path) -> None:
    global _SKILLS_DIR
    _SKILLS_DIR = Path(path)


def _skills_dir() -> Path:
    if _SKILLS_DIR is None:
        raise RuntimeError("skill_loader: SKILLS_DIR not set; call set_skills_dir() at app startup or set SKILLS_DIR env")
    return _SKILLS_DIR

# 缓存：intent → (content, mtime, loaded_at)
_prompt_cache:   dict[str, tuple[str, float, float]] = {}
_tools_cache:    dict[str, tuple[list, float, float]] = {}
_config_cache:   dict[str, tuple[dict, float, float]] = {}
_instant_cache:  dict[str, tuple[dict, float, float]] = {}
_fp_cache:       dict[str, tuple[list, float, float]] = {}
_system_cache:   dict[str, tuple[dict, float, float]] = {}


# ─────────────────────────────────────────────
# 内部：带 mtime 热更新的文件读取
# ─────────────────────────────────────────────

def _load_with_cache(
    intent: str,
    filename: str,
    cache: dict,
    parse,
    fallback,
):
    path = _skills_dir() / intent / filename
    now = time.monotonic()

    if intent in cache:
        cached_val, cached_mtime, loaded_at = cache[intent]
        if now - loaded_at < _RELOAD_INTERVAL:
            return cached_val
        try:
            if path.stat().st_mtime == cached_mtime:
                cache[intent] = (cached_val, cached_mtime, now)
                return cached_val
            logger.info("skill reloaded: %s/%s", intent, filename)
        except FileNotFoundError:
            return cached_val

    try:
        content = path.read_text(encoding="utf-8").strip()
        mtime = path.stat().st_mtime
        val = parse(content)
        cache[intent] = (val, mtime, now)
        return val
    except FileNotFoundError:
        logger.debug("skill file not found (optional): %s/%s", intent, filename)
        return fallback(intent)
    except Exception as e:
        logger.error("skill file load error %s/%s: %s", intent, filename, e)
        return fallback(intent)


# ─────────────────────────────────────────────
# 公开接口
# ─────────────────────────────────────────────

def load_skill(intent: str) -> str:
    """加载系统提示词（skill.md），支持热更新"""
    return _load_with_cache(
        intent, "skill.md", _prompt_cache,
        parse=lambda s: s,
        fallback=_persona_fallback,
    )


def load_skill_tools(intent: str) -> list[dict]:
    """加载工具列表（tools.json），支持热更新"""
    return _load_with_cache(
        intent, "tools.json", _tools_cache,
        parse=json.loads,
        fallback=lambda _: [],
    )


def load_skill_config(intent: str) -> dict:
    """加载运行配置（config.json）：max_iterations, fallback_message"""
    return _load_with_cache(
        intent, "config.json", _config_cache,
        parse=json.loads,
        fallback=lambda _: {},
    )


def load_instant_answers(intent: str) -> dict:
    """加载零延迟回答（instant_answers.json）：exact + fuzzy 两段"""
    return _load_with_cache(
        intent, "instant_answers.json", _instant_cache,
        parse=json.loads,
        fallback=lambda _: {},
    )


def load_fast_paths(intent: str) -> list[dict]:
    """加载快速路径规则（fast_paths.json）"""
    return _load_with_cache(
        intent, "fast_paths.json", _fp_cache,
        parse=json.loads,
        fallback=lambda _: [],
    )


def load_system_responses() -> dict:
    """
    加载系统内置回复（_system/responses.json），支持热更新。
    用于 dispatcher 里 greeting / complaint / clarify 等无需调 Agent 的意图。
    """
    return _load_with_cache(
        "_system", "responses.json", _system_cache,
        parse=json.loads,
        fallback=lambda _: {},
    )


def get_skill_description(intent: str) -> str:
    """读取触发条件描述（description.txt），不缓存（仅 router 启动时读一次）"""
    path = _skills_dir() / intent / "description.txt"
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


def list_skills() -> list[str]:
    """列出 skills/ 下所有已定义的技能名称"""
    base = _skills_dir()
    if not base.exists():
        return []
    return [
        d.name for d in sorted(base.iterdir())
        if d.is_dir() and (d / "skill.md").exists()
    ]


# ─────────────────────────────────────────────
# 校验
# ─────────────────────────────────────────────

def validate_skill(intent: str) -> list[str]:
    """
    校验 skill 配置完整性，返回错误列表（空列表 = 通过）。
    检查：skill.md 存在且非空、tools.json 合法 JSON、
    每个 tool name 在 registry 中已注册。
    """
    errors: list[str] = []
    base = _skills_dir() / intent

    # skill.md
    skill_file = base / "skill.md"
    if not skill_file.exists():
        errors.append("missing skill.md")
    elif not skill_file.read_text(encoding="utf-8").strip():
        errors.append("skill.md is empty")

    # tools.json
    tools_file = base / "tools.json"
    if tools_file.exists():
        try:
            tools = json.loads(tools_file.read_text(encoding="utf-8"))
            if not isinstance(tools, list):
                errors.append("tools.json must be a JSON array")
            else:
                try:
                    from engine.tool_registry import TOOL_REGISTRY
                    for t in tools:
                        name = t.get("name", "")
                        if name not in TOOL_REGISTRY:
                            errors.append(f"tool '{name}' not registered in TOOL_REGISTRY")
                except ImportError:
                    pass  # registry 未加载时跳过（测试环境）
        except json.JSONDecodeError as e:
            errors.append(f"tools.json invalid JSON: {e}")

    # fast_paths.json（可选）
    fp_file = base / "fast_paths.json"
    if fp_file.exists():
        try:
            fps = json.loads(fp_file.read_text(encoding="utf-8"))
            if not isinstance(fps, list):
                errors.append("fast_paths.json must be a JSON array")
            else:
                for i, fp in enumerate(fps):
                    for required in ("keywords", "tool", "args"):
                        if required not in fp:
                            errors.append(f"fast_paths[{i}] missing '{required}'")
        except json.JSONDecodeError as e:
            errors.append(f"fast_paths.json invalid JSON: {e}")

    # instant_answers.json（可选）
    ia_file = base / "instant_answers.json"
    if ia_file.exists():
        try:
            json.loads(ia_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            errors.append(f"instant_answers.json invalid JSON: {e}")

    return errors


def preload_all():
    """启动时预加载所有 skill 及系统配置，校验配置，避免首次请求延迟"""
    load_system_responses()  # 系统回复配置不属于任何 skill，单独预加载
    skills = list_skills()
    has_error = False
    for intent in skills:
        load_skill(intent)
        load_skill_tools(intent)
        load_skill_config(intent)
        load_instant_answers(intent)
        load_fast_paths(intent)
        errors = validate_skill(intent)
        if errors:
            has_error = True
            for e in errors:
                logger.error(f"skill '{intent}' validation: {e}")
    if has_error:
        logger.warning("Some skills failed validation — check logs above")
    else:
        logger.info(f"skills preloaded and validated: {skills}")


# ─────────────────────────────────────────────
# 通用子 Agent 执行器（替代各个 xxx_agent 函数）
# ─────────────────────────────────────────────

async def run_skill_agent(
    intent: str,
    user_message: str,
    context: dict,
    history=None,
    stream_queue=None,
) -> dict:
    """
    通用子 Agent 执行器。
    动态加载 skills/{intent}/ 的 skill.md + tools.json，
    调用 run_react_agent，无需单独 Agent 文件。

    添加新技能：在 skills/ 新建目录 + 配置文件，此函数自动支持。
    """
    # 按 ContextVar 中的当前 app 名动态选择 run_react_agent 实现，
    # 让不同 app（moii/bot8p/...）跑各自的 ReAct 循环，互不耦合。
    app_name = _current_app.get()
    try:
        agent_module = import_module(f"apps.{app_name}.agents.base")
        run_react_agent = agent_module.run_react_agent
    except (ImportError, AttributeError) as e:
        # 不回退到某个具体 app（旧代码静态 `from apps.moii.agents.base import ...`
        # 违反 bot8p ↛ moii 边界契约，且对非 moii app 会静默跑错实现）。每个 app 都自带
        # agents.base.run_react_agent；加载不到 = 部署/配置错，应 fail-loud。
        raise RuntimeError(
            f"skill_loader: 无法加载 apps.{app_name}.agents.base.run_react_agent ({e})"
        ) from e
    from engine.multi_policy.templates import apply_policy

    # 未知意图兜底：优先 faq → knowledge → chitchat → list_skills 第一个
    skills = list_skills()
    effective_intent = intent
    if effective_intent not in skills:
        for fallback in ("faq", "knowledge", "chitchat"):
            if fallback in skills:
                effective_intent = fallback
                break
        else:
            effective_intent = skills[0] if skills else intent
        logger.warning("unknown skill '%s', fallback to %s", intent, effective_intent)

    # S1 多策略：context.policy_id 有值时拼风格 prefix（None / 非法 → 原样返回）
    policy_id = (context or {}).get("policy_id") if context else None
    system_prompt = apply_policy(load_skill(effective_intent), policy_id)

    return await run_react_agent(
        system_prompt=system_prompt,
        user_message=user_message,
        available_tools=load_skill_tools(effective_intent),
        context=context,
        intent=effective_intent,
        history=history,
        stream_queue=stream_queue,
    )
