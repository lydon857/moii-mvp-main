"""bot8p 子 Agent 基类 — 店长场景下的 ReAct 推理循环。

# 当前状态（Phase 3.1）

⚠️ 此模块**当前未被 dispatcher 调用** — engine.skill_loader.run_skill_agent
直接 hardcode 引用 apps.moii.agents.base.run_react_agent（见
[engine/skill_loader.py:281](../../engine/skill_loader.py#L281)）。bot8p 实际
跑在 moii 的 agent 上，能跑通是因为 moii 的快速路径/_inject_context 都按工具
名前缀（food./billing.）匹配，bot8p 用 manager.* 不会触发。

## 为什么仍要建本文件（按规划 §4 目录结构）

1. **解耦准备**：moii.agents.base 含顾客端硬编码（_CATEGORY_KEYWORDS 饮料/零食、
   _NO_CACHE_KEYWORDS 下单/支付、food./billing.* 字段清理），不应跑在店长
   AI 里 — 只是当前因前缀不匹配，没造成可见 bug。
2. **店长侧定制**：bot8p 需要的钩子是「manager.* 报表 5 分钟缓存」「revenue
   分时段对比的工具结果保真」，跟 moii 不同。
3. **Phase 3.2 接管时机**：当 engine.skill_loader 改造为按 app 注册 runner
   （类似 register_app_router_config 已有的模式），main.py lifespan 即可注册
   本模块的 run_react_agent，把 bot8p 流量切过来，不动 moii。

# 设计差异 vs moii

- 不实现 _CATEGORY_KEYWORDS / _NO_CACHE_KEYWORDS — 店长不点单
- _inject_context 只清 LLM 误填的 site_id（manager.* / goods.* / order.* 都从 env 注入）
- 报表类查询缓存 5 分钟（store-overview 除外，需要实时）
- 兜底文案从 skills/{intent}/config.json::fallback_message 读
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from typing import Any

from core.cost_tracker import set_path_type, track_llm_call
from core.llm import get_llm
from engine.tool_registry import execute_tool

logger = logging.getLogger(__name__)

MAX_ITERATIONS_DEFAULT = 3
RESPONSE_CACHE_TTL = 300  # 5 分钟，店长报表场景合适

# 实时性敏感的工具：跳过响应缓存（即使同一 query 重复也要查最新数据）
_NO_CACHE_TOOLS: frozenset[str] = frozenset({
    "manager.overview",      # 上座率，每分钟变
    "manager.shift",         # 当班实时收入
    "manager.health",        # 探针不缓存
    "order.list",            # 最新订单流水
    "order.detail",          # 单号查询频率低，但状态会变
    "order.calc_price",      # 价格随活动可能变
})


def _response_cache_key(intent: str, query: str, context: dict[str, Any] | None) -> str | None:
    q = (query or "").strip().lower()
    normalized = re.sub(r"[^一-鿿\w]", "", q)
    ctx_key = ""
    if context:
        ctx_key = f"{context.get('site_id', '')}:{context.get('paper_id', '')}"
    raw = f"{intent}:{normalized}:{ctx_key}"
    return hashlib.md5(raw.encode()).hexdigest()


_response_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _get_response_cache(key: str) -> dict[str, Any] | None:
    if key in _response_cache:
        expire, result = _response_cache[key]
        if time.monotonic() < expire:
            return result
        del _response_cache[key]
    return None


def _set_response_cache(key: str, result: dict[str, Any]) -> None:
    if len(_response_cache) > 200:
        now = time.monotonic()
        for k in [k for k, (exp, _) in _response_cache.items() if now >= exp]:
            del _response_cache[k]
    _response_cache[key] = (time.monotonic() + RESPONSE_CACHE_TTL, result)


def _has_no_cache_tool(tool_calls: list[dict[str, Any]]) -> bool:
    return any(tc.get("tool") in _NO_CACHE_TOOLS for tc in tool_calls or [])


def _inject_context(tool_name: str, args: dict[str, Any], context: dict[str, Any] | None) -> None:
    """店长场景的可信参数注入。

    所有 manager.* / goods.* / order.* 工具内部都从 env 读 site_id，
    这里只负责剥掉 LLM 误填的 site_id（避免与 env 冲突或污染缓存 key）。
    confirm_token 等审计字段由二次确认链路注入，不在此处理。
    """
    if not context:
        return
    if tool_name.startswith(("manager.", "goods.", "order.", "config.")):
        args.pop("site_id", None)


async def run_react_agent(
    system_prompt: str,
    user_message: str,
    available_tools: list[dict[str, Any]],
    context: dict[str, Any] | None = None,
    intent: str = "",
    history: list[tuple[str, str]] | None = None,
    stream_queue: asyncio.Queue[Any] | None = None,
) -> dict[str, Any]:
    """店长端通用 ReAct 执行器。

    每轮：
    1. LLM 生成 thought + action（tool_call / parallel_tool_calls / final_answer）
    2. tool_call → 执行工具 → 结果追加到对话
    3. final_answer → 返回
    4. 超过 max_iterations → fallback_message 兜底

    max_iterations 与 fallback_message 从 skills/{intent}/config.json 读。
    """
    from engine.skill_loader import load_skill_config

    cfg = load_skill_config(intent) if intent else {}
    max_iter = cfg.get("max_iterations", MAX_ITERATIONS_DEFAULT)
    fallback_message = cfg.get(
        "fallback_message", "暂时拿不到数据，请稍后再试。"
    )

    # 响应缓存
    cache_key = _response_cache_key(intent, user_message, context)
    if cache_key:
        cached = _get_response_cache(cache_key)
        if cached:
            logger.info("bot8p 响应缓存命中: intent=%s", intent)
            set_path_type("response_cache")
            return cached

    def _maybe_cache(result: dict[str, Any]) -> dict[str, Any]:
        if (
            cache_key
            and result.get("success")
            and not _has_no_cache_tool(result.get("tool_calls") or [])
        ):
            _set_response_cache(cache_key, result)
        return result

    llm = await get_llm(temperature=0.2, json_mode=True)

    tools_desc = "\n".join(
        f"- {t['name']}({', '.join(t.get('params', []))}): {t['description']}"
        for t in available_tools
    )
    tool_names = [t["name"] for t in available_tools]

    react_system = f"""{system_prompt}

工具: {tools_desc}

JSON格式三选一:
调工具: {{"thought":"想法","action":"tool_call","tool":"工具名","args":{{"参数":"值"}}}}
并行调多个工具: {{"thought":"想法","action":"parallel_tool_calls","calls":[{{"tool":"工具名1","args":{{}}}},{{"tool":"工具名2","args":{{}}}}]}}
最终回复: {{"thought":"想法","action":"final_answer","answer":"回复内容"}}

规则: 用真实数据，最多{max_iter}轮。结论先行、数字精确、汇报式语气，不暴露工具名/JSON。"""

    messages: list[dict[str, Any]] = [{"role": "system", "content": react_system}]

    if context:
        ctx_items = {
            k: v for k, v in context.items()
            if v and not k.startswith("_") and k != "site_id"
        }
        ctx_str = "\n".join(f"- {k}: {v}" for k, v in ctx_items.items())
        if ctx_str:
            messages.append({"role": "user", "content": f"[上下文信息]\n{ctx_str}"})

    if history:
        for role, content in history[-6:]:
            messages.append({"role": role, "content": content})

    messages.append({"role": "user", "content": user_message})

    tool_calls_log: list[dict[str, Any]] = []
    set_path_type("react")

    for i in range(max_iter):
        t0 = time.monotonic()
        resp = await llm.ainvoke(messages)
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        raw = resp.content

        usage = resp.response_metadata.get("usage", {}) if hasattr(resp, "response_metadata") else {}
        track_llm_call(
            model=getattr(llm, "model", ""),
            provider="ollama" if hasattr(llm, "base_url") else "deepseek",
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            duration_ms=elapsed_ms,
            purpose=f"bot8p_react_round_{i+1}",
        )

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return _maybe_cache(
                {"answer": raw, "tool_calls": tool_calls_log, "success": True}
            )

        action = parsed.get("action", "final_answer")

        if action == "final_answer":
            answer = parsed.get("answer", parsed.get("thought", ""))
            if stream_queue and answer:
                for char in answer:
                    await stream_queue.put(char)
            return _maybe_cache(
                {"answer": answer, "tool_calls": tool_calls_log, "success": True}
            )

        if action == "tool_call":
            tool_name = parsed.get("tool", "")
            args = parsed.get("args", {}) or {}
            if tool_name not in tool_names:
                messages.append({"role": "assistant", "content": raw})
                messages.append({
                    "role": "user",
                    "content": f"工具 {tool_name} 不存在。可用工具: {tool_names}",
                })
                continue

            _inject_context(tool_name, args, context)
            # F5：LLM 路径透传 intent 走 intent_categories 校验；intent="" 归一成 None
            # → legacy/internal 放行（不强制，与改造前行为一致）。app 显式传不依赖 env。
            result = await execute_tool(tool_name, args, intent=intent or None, app="bot8p")
            tool_calls_log.append({"tool": tool_name, "args": args, "result": result})

            messages.append({"role": "assistant", "content": raw})
            result_str = json.dumps(result, ensure_ascii=False, default=str)
            if len(result_str) > 4000:
                result_str = result_str[:4000] + "..."
            messages.append({
                "role": "user",
                "content": f"[工具 {tool_name} 返回]\n{result_str}",
            })
            continue

        if action == "parallel_tool_calls":
            calls = parsed.get("calls", []) or []
            valid: list[tuple[str, dict[str, Any]]] = []
            for c in calls:
                tn = c.get("tool", "")
                ta = c.get("args", {}) or {}
                if tn in tool_names:
                    _inject_context(tn, ta, context)
                    valid.append((tn, ta))

            if valid:
                results = await asyncio.gather(
                    # F5：并行调用同样透传 intent（见上单调用注释）
                    *(execute_tool(tn, ta, intent=intent or None, app="bot8p") for tn, ta in valid)
                )
                messages.append({"role": "assistant", "content": raw})
                combined: list[str] = []
                for (tn, ta), r in zip(valid, results):
                    tool_calls_log.append({"tool": tn, "args": ta, "result": r})
                    rs = json.dumps(r, ensure_ascii=False, default=str)
                    if len(rs) > 4000:
                        rs = rs[:4000] + "..."
                    combined.append(f"[工具 {tn} 返回]\n{rs}")
                messages.append({"role": "user", "content": "\n\n".join(combined)})
            continue

        # 未知 action — 当 final_answer 处理
        return _maybe_cache({
            "answer": parsed.get("answer", parsed.get("thought", raw)),
            "tool_calls": tool_calls_log,
            "success": True,
        })

    # 超出最大轮次 — 给 LLM 最后一次机会基于已有数据回答
    successful = [tc for tc in tool_calls_log if tc.get("result", {}).get("success")]
    if successful:
        messages.append({
            "role": "user",
            "content": (
                "已超过最大推理轮次。请基于已经拿到的工具结果直接给店长回复，"
                "不要再调用工具。用 {\"action\":\"final_answer\",\"answer\":\"...\"} 格式。"
            ),
        })
        try:
            final = await llm.ainvoke(messages)
            parsed = json.loads(final.content)
            if parsed.get("action") == "final_answer" and parsed.get("answer"):
                logger.warning("bot8p ReAct 超轮(%d)，用兜底轮生成回复", max_iter)
                return _maybe_cache({
                    "answer": parsed["answer"],
                    "tool_calls": tool_calls_log,
                    "success": True,
                })
        except Exception:
            pass

    logger.warning("bot8p ReAct 超轮(%d)，使用 fallback_message: %s", max_iter, intent)
    return {
        "answer": fallback_message,
        "tool_calls": tool_calls_log,
        "success": False,
    }
