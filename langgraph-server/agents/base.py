"""
子 Agent 基类 — 快速路径 + ReAct 推理循环
借鉴 Claude Code: 简单查询直接调工具，复杂查询走 ReAct
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from llm import get_llm
from tools import execute_tool
from cost_tracker import set_path_type, set_intent, track_llm_call

logger = logging.getLogger(__name__)

# 按意图分化的最大轮次（简单意图少轮，复杂意图多轮）
MAX_ITERATIONS_MAP = {
    "billing": 3,   # 充值需要查余额+查套餐+生成建议
    "food": 3,      # 确认价格+下单+回复
    "faq": 2,
    "game": 3,
    "fault": 4,
}
MAX_ITERATIONS_DEFAULT = 3

# ── 快速路径：关键词 + 参数齐全 → 跳过 ReAct，直接调工具 ──
# ── FAQ 常见问题硬编码（零 LLM，零延迟）──
FAQ_INSTANT = {
    "通宵多少钱": "普通区30，电竞区45，比按小时算划算多了~",
    "包夜多少钱": "普通区30，电竞区45，比按小时算划算多了~",
    "wifi密码": "密码每天换，到前台问一下就行~",
    "wifi密码多少": "密码每天换，到前台问一下就行~",
    "几点关门": "24小时不关门，随时来~",
    "营业时间": "24小时营业，全年无休~",
    "可以抽烟吗": "室内不行哦，门口有吸烟区",
    "厕所在哪": "出门左转走到底就是~",
    "洗手间在哪": "出门左转走到底就是~",
    "怎么办卡": "到前台办就行，身份证带上，充100送20~",
    "充100送多少": "充100送20，充500送150最划算~",
    "多少钱一小时": "普通区5块，电竞区8块，VIP区12块~",
    "收费标准": "普通区5块/小时，电竞区8块/小时，VIP区12块/小时",
}

# 模糊匹配 FAQ 的关键词
FAQ_FUZZY = [
    (["通宵", "包夜", "包宿"], "普通区30，电竞区45，比按小时算划算多了~"),
    (["wifi", "无线密码", "网吧密码", "上网密码"], "密码每天换，到前台问一下就行~"),
    (["关门", "打烊", "营业"], "24小时不关门，随时来~"),
    (["抽烟", "吸烟"], "室内不行哦，门口有吸烟区"),
    (["厕所", "洗手间", "卫生间"], "出门左转走到底就是~"),
    (["办卡", "开卡"], "到前台办就行，身份证带上，充100送20~"),
    (["多少钱一小时", "一小时多少", "收费"], "普通区5块/小时，电竞区8块/小时，VIP区12块/小时~"),
    (["停车", "车位"], "门口有停车场，免费停~"),
    (["存包", "寄存"], "前台可以存包~"),
    (["锁屏", "离开一下"], "按 Win+L 锁屏就行，回来刷卡继续~"),
    # 故障自查已统一由 fault agent 处理，不在这里硬编码
]

# ── 游戏推荐硬编码（Top 场景，零延迟）──
GAME_INSTANT = [
    (["开黑", "朋友", "一起"], "开黑的话推荐：《英雄联盟》经典5v5，《APEX英雄》3人小队吃鸡节奏快，《永劫无间》近战格斗特刺激。喜欢什么类型我再帮你推~"),
    (["单机", "一个人", "剧情"], "单机推荐：《黑神话悟空》国产3A大作画面炸裂，《艾尔登法环》开放世界超耐玩，《赛博朋克2077》剧情沉浸感拉满。"),
    (["射击", "fps", "枪"], "FPS推荐：《CS2》经典竞技必玩，《VALORANT》技能+射击很有策略性，《APEX英雄》快节奏大逃杀。"),
    (["免费", "不花钱"], "免费好玩的：《英雄联盟》《VALORANT》《APEX英雄》《原神》，都不用花钱就能玩~"),
    (["推荐游戏", "推荐个游戏", "玩什么", "玩啥"], "现在热门的：《英雄联盟》开黑经典、《CS2》竞技射击、《黑神话悟空》单机大作。喜欢什么类型我再帮你推~"),
]


FAST_PATH_RULES = [
    # (消息关键词, 需要的 context 字段, 工具名, 参数映射)
    # ── billing ──
    (["余额", "还剩", "卡里", "多少钱"], ["paper_id"], "billing.balance", lambda ctx, msg: {"paper_id": ctx["paper_id"]}),
    (["消费记录", "花了多少", "消费流水"], ["paper_id"], "billing.consume", lambda ctx, msg: {"paper_id": ctx["paper_id"]}),
    (["套餐", "包时"], ["paper_id"], "billing.package", lambda ctx, msg: {"paper_id": ctx["paper_id"]}),
    # ── food（默认走 hot，只有"完整菜单"才走 menu）──
    (["有什么吃", "有什么喝", "饿了", "渴了", "推荐吃", "推荐喝", "热销"], [], "food.hot", lambda ctx, msg: {}),
    (["完整菜单", "全部菜单", "所有商品", "菜单"], [], "food.menu", lambda ctx, msg: {}),
    # ── fault（简单报障）──
    (["蓝屏", "黑屏", "死机", "蓝屏死机"], ["machine_id"], "fault.report",
     lambda ctx, msg: {"machine_id": ctx["machine_id"], "reason": msg}),
]


async def _try_fast_path(user_message: str, context: dict | None) -> dict | None:
    """尝试快速路径：工具直调（billing/food/fault）"""
    ctx = context or {}
    msg = user_message.lower()
    clean_msg = msg.split("[上下文")[0].strip() if "[上下文" in msg else msg

    # ── 纠正语气 → 跳过快速路径，让 ReAct 理解上下文 ──
    correction_patterns = ["不是", "说的是", "我是问", "我问的是", "我指的是"]
    if any(p in clean_msg for p in correction_patterns) and len(clean_msg) > 6:
        return None

    # ── 工具直调 ──
    for keywords, required_ctx, tool_name, args_fn in FAST_PATH_RULES:
        if any(kw in clean_msg for kw in keywords):
            if all(ctx.get(k) for k in required_ctx):
                args = args_fn(ctx, clean_msg)
                result = await execute_tool(tool_name, args)
                if result["success"]:
                    data = result["data"]

                    # 根据工具类型提取回复
                    if tool_name.startswith("rag."):
                        # RAG 返回 chunks，拼接内容
                        chunks = data.get("chunks", [])
                        if chunks:
                            answer = "\n".join(c["content"] for c in chunks[:3])
                            logger.info(f"快速路径命中: {tool_name} ({len(chunks)} chunks)")
                            # RAG 结果需要 LLM 格式化 → 返回 None，走 ReAct
                            # 但如果只有 1 个 chunk 且足够短，直接用
                            if len(chunks) == 1 and len(answer) < 200:
                                return {
                                    "answer": answer,
                                    "tool_calls": [{"tool": tool_name, "args": args, "result": result}],
                                    "success": True,
                                }
                            # 多 chunks → 让 ReAct 用 1 轮 LLM 格式化（但跳过工具调用轮）
                            return None
                        return None  # RAG 无结果，走正常 ReAct

                    elif tool_name == "fault.report":
                        # 报障返回工单号
                        summary = data.get("summary", "")
                        ticket = data.get("ticket_no", "")
                        answer = summary or f"已帮你报障，工单号 {ticket}，网管马上到"
                        logger.info(f"快速路径命中: {tool_name}")
                        return {
                            "answer": answer,
                            "tool_calls": [{"tool": tool_name, "args": args, "result": result}],
                            "success": True,
                        }

                    else:
                        # billing/food 等，adapter 已生成 summary
                        summary = data.get("summary", "")
                        if summary:
                            logger.info(f"快速路径命中: {tool_name}")
                            set_path_type("fast_path")
                            return {
                                "answer": summary,
                                "tool_calls": [{"tool": tool_name, "args": args, "result": result}],
                                "success": True,
                            }
    return None


async def _prefetch_context(user_message: str, available_tools: list[dict], context: dict | None) -> dict | None:
    """
    预取参考内容，注入单次推理。优先级：
    1. FAQ/Game 参考答案（本地知识）
    2. RAG 检索结果（Dify 知识库）
    """
    msg = user_message.lower().split("[上下文")[0].strip()

    # ── 1. FAQ 本地参考答案 ──
    ref = None
    if msg in FAQ_INSTANT:
        ref = FAQ_INSTANT[msg]
    else:
        for keywords, answer in FAQ_FUZZY:
            if any(kw in msg for kw in keywords):
                ref = answer
                break
    if not ref:
        for keywords, answer in GAME_INSTANT:
            if any(kw in msg for kw in keywords):
                ref = answer
                break

    if ref:
        logger.info(f"本地参考答案命中")
        return {"tool": "local_knowledge", "content": ref, "result": {"success": True, "data": {"source": "local"}}}

    # ── 2. RAG 检索 ──
    tool_names = [t["name"] for t in available_tools]
    rag_tool = None
    if "rag.game" in tool_names:
        rag_tool = "rag.game"
    elif "rag.faq" in tool_names:
        rag_tool = "rag.faq"

    if rag_tool:
        result = await execute_tool(rag_tool, {"query": msg})
        if result["success"]:
            chunks = result["data"].get("chunks", [])
            if chunks:
                content = "\n".join(f"- {c['content']}" for c in chunks[:3])
                logger.info(f"RAG 预取命中: {rag_tool} ({len(chunks)} chunks)")
                return {"tool": rag_tool, "content": content, "result": result}

    return None


async def _single_shot(
    system_prompt: str,
    user_message: str,
    context: dict | None,
    prefetch_data: dict,
) -> dict | None:
    """
    单次推理模式：RAG 预取有数据时，1 次 LLM 调用直接生成回复。
    不用 JSON mode，不走 ReAct，速度快 50-60%。
    """
    rag_content = prefetch_data["content"]
    rag_tool = prefetch_data["tool"]

    # 精简 prompt：人设 + 参考资料 + 直接回答
    compact_prompt = f"""{system_prompt}

参考资料（必须使用，不要编造不同的数字或价格）:
{rag_content}

规则:
- 参考资料里有数字/价格的，必须原样使用，不能编造
- 用"你"不用"您"，口语化，简洁
- 不超过3句话"""

    ctx_str = ""
    if context:
        ctx_str = "\n".join(f"- {k}: {v}" for k, v in context.items() if v)

    messages = [
        {"role": "system", "content": compact_prompt},
    ]
    if ctx_str:
        messages.append({"role": "user", "content": f"[上下文]\n{ctx_str}"})
    messages.append({"role": "user", "content": user_message})

    try:
        llm = await get_llm(temperature=0.3, json_mode=False)  # 非 JSON mode，更快
        t0 = time.monotonic()
        resp = await llm.ainvoke(messages)
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        answer = resp.content.strip()
        usage = resp.response_metadata.get("usage", {}) if hasattr(resp, "response_metadata") else {}
        track_llm_call(
            model=getattr(llm, "model", ""),
            provider="ollama" if hasattr(llm, "base_url") else "deepseek",
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            duration_ms=elapsed_ms,
            purpose="single_shot",
        )
        if answer:
            logger.info(f"单次推理模式: {rag_tool}")
            set_path_type("single_shot")
            return {
                "answer": answer,
                "tool_calls": [{"tool": rag_tool, "args": {"query": user_message}, "result": prefetch_data["result"]}],
                "success": True,
            }
    except Exception as e:
        logger.warning(f"单次推理失败，回退 ReAct: {e}")

    return None  # 失败则回退 ReAct


async def run_react_agent(
    system_prompt: str,
    user_message: str,
    available_tools: list[dict],
    context: dict | None = None,
    intent: str = "",
) -> dict:
    """
    通用 ReAct Agent 执行器。

    每轮：
    1. LLM 生成 thought + action (tool_call 或 final_answer)
    2. 如果是 tool_call → 执行工具 → 将结果追加到对话
    3. 如果是 final_answer → 返回结果
    4. 超过 MAX_ITERATIONS 轮 → 强制返回

    Returns:
        {"answer": str, "tool_calls": list[dict], "success": bool}
    """

    # ── 快速路径：跳过 ReAct，直接调工具 ──
    fast_result = await _try_fast_path(user_message, context)
    if fast_result:
        return fast_result

    # ── 预取路径：参考答案/RAG 结果，注入单次推理 ──
    prefetch_data = await _prefetch_context(user_message, available_tools, context)

    # ── 单次推理模式：预取有数据时跳过 ReAct，1 次 LLM 直接生成回复 ──
    if prefetch_data:
        single_result = await _single_shot(system_prompt, user_message, context, prefetch_data)
        if single_result:
            return single_result

    # ── 正常 ReAct 路径 ──
    max_iter = MAX_ITERATIONS_MAP.get(intent, MAX_ITERATIONS_DEFAULT)
    llm = await get_llm(temperature=0.2, json_mode=True)

    # 构建工具描述
    tools_desc = "\n".join(
        f"- {t['name']}({', '.join(t.get('params', []))}): {t['description']}"
        for t in available_tools
    )

    tool_names = [t["name"] for t in available_tools]

    react_system = f"""{system_prompt}

工具: {tools_desc}

JSON格式二选一:
调工具: {{"thought":"想法","action":"tool_call","tool":"工具名","args":{{"参数":"值"}}}}
最终回复: {{"thought":"想法","action":"final_answer","answer":"回复内容"}}

规则: 用真实数据，最多{max_iter}轮。用"你"不用"您"，口语化，不暴露工具名/JSON。"""

    messages = [
        {"role": "system", "content": react_system},
    ]

    # 注入上下文
    if context:
        ctx_str = "\n".join(f"- {k}: {v}" for k, v in context.items() if v)
        if ctx_str:
            messages.append({"role": "user", "content": f"[上下文信息]\n{ctx_str}"})

    messages.append({"role": "user", "content": user_message})

    tool_calls_log = []

    # 如果有预取的 RAG 结果，直接注入，跳过工具调用轮
    if prefetch_data:
        rag_tool = prefetch_data["tool"]
        rag_content = prefetch_data["content"]
        # 模拟工具调用结果，让 LLM 直接生成 final_answer
        fake_call = json.dumps(
            {"thought": f"已有 {rag_tool} 检索结果", "action": "tool_call", "tool": rag_tool, "args": {"query": user_message}},
            ensure_ascii=False,
        )
        messages.append({"role": "assistant", "content": fake_call})
        messages.append({"role": "user", "content": f"[工具 {rag_tool} 返回]\n{rag_content}"})
        tool_calls_log.append({
            "tool": rag_tool,
            "args": {"query": user_message},
            "result": prefetch_data["result"],
        })

    set_path_type("react" if not prefetch_data else "react_prefetch")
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
            purpose=f"agent_react_round_{i+1}",
        )

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            # LLM 没返回合法 JSON，当作最终回复
            return {"answer": raw, "tool_calls": tool_calls_log, "success": True}

        action = parsed.get("action", "final_answer")
        thought = parsed.get("thought", "")

        if action == "final_answer":
            return {
                "answer": parsed.get("answer", thought),
                "tool_calls": tool_calls_log,
                "success": True,
            }

        elif action == "tool_call":
            tool_name = parsed.get("tool", "")
            args = parsed.get("args", {})

            if tool_name not in tool_names:
                messages.append({"role": "assistant", "content": raw})
                messages.append({
                    "role": "user",
                    "content": f"工具 {tool_name} 不存在。可用工具: {tool_names}",
                })
                continue

            # ── 安全：身份参数只用可信 context，忽略 LLM 从消息提取的 ──
            if context and tool_name.startswith("billing."):
                if "paper_id" in args and context.get("paper_id"):
                    args["paper_id"] = context["paper_id"]
                if "client_id" in args and context.get("machine_id"):
                    args["client_id"] = context["machine_id"]

            # 执行工具
            result = await execute_tool(tool_name, args)
            tool_calls_log.append({
                "tool": tool_name,
                "args": args,
                "result": result,
            })

            # 将结果追加到对话
            messages.append({"role": "assistant", "content": raw})
            result_str = json.dumps(result, ensure_ascii=False, default=str)
            if len(result_str) > 1500:
                result_str = result_str[:1500] + "..."
            messages.append({
                "role": "user",
                "content": f"[工具 {tool_name} 返回]\n{result_str}",
            })
        else:
            # 未知 action，当最终回复
            return {
                "answer": parsed.get("answer", thought or raw),
                "tool_calls": tool_calls_log,
                "success": True,
            }

    # 超过最大轮次
    return {
        "answer": "抱歉，处理时间太长了，你去前台问一下吧",
        "tool_calls": tool_calls_log,
        "success": False,
    }
