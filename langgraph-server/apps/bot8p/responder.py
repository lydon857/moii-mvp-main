"""bot8p M1 后置 responder（PRD §10.2 + §3.1.x）
- Schema 校验：按 tool_name 逐条（SCHEMA_BY_TOOL，见 M1-T1 切片决策）
- 数字幻觉校验：关键数字必须在工具返回中出现
- PII 脱敏：手机号 / 身份证号
- chitchat 60 字硬截断
"""
from __future__ import annotations
import re
from typing import Any
from core.pii import mask_pii_for_reply

_NUMBER_RE = re.compile(r"-?\d+(?:[\.,]\d+)?%?")

def _unwrap_upstream(payload: Any) -> Any:
    """剥掉 bot8p 工具 handler 的上游包裹 ``{code, msg, data}``，交出业务内层。

    manager.* / order.* 工具 handler 直接返回上游原始包裹 ``{code, msg, data: <内层>}``
    （见 apps/bot8p/tools/manager.py、order.py）；schema 守卫要校验的是**内层业务数据**
    （sales_amount / settlement_summary / rankings …），不是包裹层。若不剥这一层，
    schema 永远只看到 {code,msg,data} 三个键 → 正常返回被误杀成"数据格式异常"
    （PR156 P1，feiyu9090 review）。

    knowledge.retrieve 等工具不走上游包裹（直接返回 {chunks,total}）→ 无 code/data
    签名，原样返回，不误剥。
    """
    if isinstance(payload, dict) and "code" in payload and "data" in payload:
        return payload.get("data")
    return payload


def collect_tool_results(agent_results: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """从 agent_results[].result.tool_calls 抽出 responder 需要的 [{tool, data}]。

    v8.1 图无 executor 节点，state["tool_results"] 恒为 []；真实工具结果在
    agent_results 里，每条 tool_call 形如 {"tool", "args", "result": {"success", "data"}}，
    其中 result["data"] 是 handler 返回值（manager/order 为上游包裹 {code,msg,data}）。
    这里统一剥一层上游包裹，让下游 schema / 数字校验拿到业务内层数据。
    """
    out: list[dict[str, Any]] = []
    for r in agent_results or []:
        for tc in (r.get("result") or {}).get("tool_calls", []) or []:
            handler_ret = (tc.get("result") or {}).get("data")
            out.append({"tool": tc.get("tool"), "data": _unwrap_upstream(handler_ret)})
    return out

def truncate_chitchat(text: str, intent: str) -> str:
    if intent == "chitchat" and len(text) > 60:
        return text[:57] + "..."
    return text

def validate_numbers(rendered: str, tool_results: list[dict[str, Any]]) -> bool:
    """关键数字必须出现在 tool_results.data 里"""
    nums_in_reply = set(_extract_normalized_numbers(rendered))
    if not nums_in_reply:
        return True
    nums_in_results = set()
    for tr in tool_results:
        nums_in_results.update(_extract_normalized_numbers(_flatten(tr.get("data", {}))))
    return nums_in_reply.issubset(nums_in_results)

def _flatten(v: Any) -> str:
    if isinstance(v, dict):
        return " ".join(_flatten(x) for x in v.values())
    if isinstance(v, list):
        return " ".join(_flatten(x) for x in v)
    return str(v)

def _extract_normalized_numbers(text: str) -> list[str]:
    out = []
    for m in _NUMBER_RE.finditer(text):
        s = m.group(0)
        pct = s.endswith("%")
        core = s.rstrip("%").replace(",", "")          # 去千分位
        try:
            v = float(core)
        except ValueError:
            continue
        # 整数精确比较（金额/数量/ID 常 >4 位，.4g 会坍塌成 1.234e+04 导致误判）；
        # 仅小数才 .4g 归一化以容忍格式差异。
        if "." not in core and v == int(v):
            norm = str(int(v))
        else:
            norm = f"{v:.4g}"
        out.append(norm + ("%" if pct else ""))
    return out

def validate_tool_outputs(tool_results: list[dict[str, Any]]) -> bool:
    """逐条按 tool_name 选 schema 校验；无契约的工具放行。"""
    from apps.bot8p.skills.schemas import SCHEMA_BY_TOOL
    for tr in tool_results:
        # tr.get("tool") 默认 "" 而非 None：缺 tool 名时按"未映射"放行（同 None 语义），同时满足 .get(str)
        schema = SCHEMA_BY_TOOL.get(tr.get("tool", ""))
        if schema is None:
            continue                       # 未映射工具 → 放行（保守，不误杀）
        data = tr.get("data")
        if data is None:
            continue                       # 上游 data:null（无数据）→ 非格式错误，放行交模板兜底
        try:
            schema.model_validate(data)
        except Exception:
            return False
    return True

async def responder_post_hook(state: dict[str, Any]) -> dict[str, Any]:
    """挂在 aggregator 之后；apps/bot8p/main.py 在 build_graph 后注入"""
    intent = state.get("intent", "")
    rendered = state.get("response", "")
    tool_results = state.get("tool_results", [])

    # 1. schema 校验失败 → 模板兜底（按 tool_name 逐条，不再传 intent）
    if not validate_tool_outputs(tool_results):
        state["response"] = "数据格式异常，请稍后再试。"
        return state
    # 2. 数字幻觉
    if not validate_numbers(rendered, tool_results):
        state["response"] = "结果中存在不一致的数字，请重问。"
        return state
    # 3. PII 脱敏
    rendered = mask_pii_for_reply(rendered)
    # 4. chitchat 截断
    rendered = truncate_chitchat(rendered, intent)
    state["response"] = rendered
    return state
