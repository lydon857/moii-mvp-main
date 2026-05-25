"""Phase 3.2 §5 — 预路由级 fast_paths 直达。

设计：
- 在 router/dispatcher 之前，从 skills/*/fast_paths.json 聚合所有规则
- 命中关键词 → 直接 `execute_tool` → 用 `reply_template` 渲染或交给轻量
  summarizer 生成短答 → 返回 reply
- 不经 router LLM、不经 ReAct，延迟 < 1 秒（不含上游耗时）
- 仍写审计（手动构造 final_state-like 结构交给 audit.schedule_audit）

与 moii agents/base._try_fast_path 的区别：
- moii 的 fast_path 在 ReAct 内部（router 之后），仍要先做意图分类
- 本模块在 router **之前** ——绕过 LLM 全链路，仅适用 3-5 个超高频话术
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any

from engine.skill_loader import list_skills, load_fast_paths
from engine.tool_registry import execute_tool

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FastPathHit:
    intent: str           # skill 名（用于审计/state.intent 写入）
    reply: str            # 直接返回给店长的文本
    tool_name: str
    args: dict[str, Any]
    result: dict[str, Any]
    latency_ms: int


# 纠正语气 / 多意图关键词 → 跳过 fast_path
_CORRECTION_KW = ("不是", "说的是", "我是问", "我问的是", "我指的是")
_MULTI_KW = ("再", "顺便", "还要", "另外", "对了")


def _is_correction_or_multi(query: str) -> bool:
    """命中纠正语气或多意图标记 → 让 router/LLM 处理。"""
    if any(kw in query for kw in _CORRECTION_KW) and len(query) > 6:
        return True
    if sum(1 for kw in _MULTI_KW if kw in query) >= 2 and len(query) > 12:
        # 至少两个多意图关键词且消息长 — 才跳过 fast_path
        return True
    return False


def _resolve_args(template: dict[str, Any], ctx: dict[str, Any], msg: str) -> dict[str, Any]:
    """模板变量替换：以 `$` 开头的字符串值会被替换。
    `$msg` → 用户消息原文；其他 `$key` → ctx[key]。
    """
    out: dict[str, Any] = {}
    for k, v in template.items():
        if isinstance(v, str) and v.startswith("$"):
            field = v[1:]
            out[k] = msg if field == "msg" else ctx.get(field, "")
        else:
            out[k] = v
    return out


def _render_template(template: str, data: dict[str, Any], args: dict[str, Any]) -> str:
    """简单模板渲染：支持 `{path.to.field}` 取值，缺字段保留占位。"""

    def _lookup(path: str) -> str:
        parts = path.split(".")
        node: object = {"data": data, "args": args}
        for p in parts:
            if isinstance(node, dict) and p in node:
                node = node[p]
            else:
                return "{" + path + "}"
        if isinstance(node, (dict, list)):
            return json.dumps(node, ensure_ascii=False, default=str)
        return str(node)

    return re.sub(r"\{([^{}]+)\}", lambda m: _lookup(m.group(1).strip()), template)


def _summarize_default(tool_name: str, data: object, label: str = "") -> str:
    """没配置 reply_template 时的兜底简报：用工具返回里最显著的字段拼一句。

    label：可选语义标签（如「未完成」），拼到订单/班次/营收等概述前面，
    让店长一眼看清这是哪个过滤维度的结果。
    """
    prefix = f"{label}订单：" if (label and tool_name.startswith("order.")) else (f"{label}：" if label else "")

    # ── list 数据：按 tool_name 区分订单 / 商品 / 分类 ─────
    if isinstance(data, list):
        if tool_name.startswith("order."):
            return f"{prefix}已查到 {len(data)} 条订单，详细见列表。"
        if tool_name == "goods.categories":
            return f"已查到 {len(data)} 个商品分类，详细见右侧。"
        if tool_name == "goods.list":
            return f"已查到 {len(data)} 个商品，详细见列表（含售价、热销/推荐标签）。"
        return f"已查到 {len(data)} 条 {tool_name} 数据。"

    if not isinstance(data, dict):
        return f"已查到 {tool_name} 数据。"

    # ── goods.stock / goods.stock_by_name ──────────
    if tool_name in ("goods.stock", "goods.stock_by_name"):
        name = data.get("goods_name") or f"#{data.get('goods_id', '?')}"
        total = data.get("total_inventory_num", "?")
        warehouses = data.get("warehouse_stocks") or []
        wh_str = "、".join(
            f"仓 #{w.get('warehouse_id', '?')} {w.get('inventory_num', '?')} 件"
            for w in warehouses
        )
        matched = data.get("matched_count")
        match_note = f"（匹配 {matched} 个商品）" if matched and matched > 1 else ""
        return f"{name} 当前库存 {total} 件{match_note}。" + (f" 仓库分布：{wh_str}。" if wh_str else "")

    # ── knowledge.retrieve ────────────────────────
    if tool_name == "knowledge.retrieve":
        chunks = data.get("chunks") or []
        if chunks:
            return f"已找到 {len(chunks)} 条相关知识，详见右侧引用。"
        return "未在知识库中找到相关条目。"

    # 班次类（manager.shift）
    settlement = data.get("settlement_summary") or {}
    if settlement:
        revenue = settlement.get("current_shift_revenue_amount_yuan", "?")
        prev = settlement.get("previous_shift_carryover_amount_yuan", "?")
        carry = settlement.get("current_shift_carryover_amount_yuan", "?")
        cash = settlement.get("submitted_cash_amount_yuan", "?")
        channel = data.get("channel_summary") or {}
        ch_str = ""
        if channel:
            ch_str = (
                f"现金 {channel.get('cash_amount_yuan', '?')}、"
                f"在线 {channel.get('online_amount_yuan', '?')}、"
                f"三方 {channel.get('third_party_channel_amount_yuan', '?')}、"
                f"会员账户 {channel.get('member_account_amount_yuan', '?')}"
            )
        op = ""
        shifts = data.get("current_shifts") or []
        if shifts:
            op = shifts[0].get("operator") or ""
        return (
            f"当前班次{('（'+op+'）') if op else ''}：本班收入 {revenue}，"
            f"上班留下 {prev}，本班留下 {carry}，已上交现金 {cash}。"
            + (f" 渠道：{ch_str}。" if ch_str else "")
        )

    # 营收类（manager.revenue）
    sales_yuan = data.get("sales_amount_yuan") or data.get("net_revenue_yuan")
    if sales_yuan:
        rng = data.get("range_type", "")
        rng_label = {"today": "今天", "week": "本周", "month": "本月"}.get(rng, "")
        net = data.get("net_revenue_yuan", sales_yuan)
        return f"{rng_label}营收 {sales_yuan}，净营收 {net}（共 {data.get('sales_count', '?')} 笔）。"

    # 概览类（manager.overview）
    if "online_users" in data:
        on = data.get("online_users", "?")
        empty = data.get("empty_seats", "?")
        rate = data.get("seat_occupancy_rate_percent", "?")
        return f"实时上座：在线 {on} 人，空位 {empty}，上座率 {rate}%。"

    return f"已查到 {tool_name} 数据。"


async def try_fast_path(
    query: str, ctx: dict[str, Any] | None = None
) -> FastPathHit | None:
    """尝试预路由级 fast_path 命中。

    返回 None 表示未命中，调用方继续走完整 router/dispatcher 流程。
    """
    if not query:
        return None
    q = query.lower().strip()
    q = re.sub(r"\s+", "", q)
    if _is_correction_or_multi(query):
        return None

    ctx = ctx or {}

    for intent in list_skills():
        rules = load_fast_paths(intent)
        if not rules:
            continue
        for rule in rules:
            keywords = rule.get("keywords") or []
            if not any(kw.lower() in q for kw in keywords):
                continue

            tool_name = rule.get("tool")
            if not tool_name:
                continue

            args = _resolve_args(rule.get("args") or {}, ctx, query)
            t0 = time.monotonic()
            # 系统直达路径：显式声明 app + system_caller，准入由 bot8p allowlist 决定，
            # 不依赖运行时环境变量 APP（避免环境错配时绕过或误拦）。
            result = await execute_tool(
                tool_name, args, app="bot8p", system_caller=True
            )
            elapsed_ms = int((time.monotonic() - t0) * 1000)

            if not result.get("success"):
                logger.warning(
                    "fast_path tool 失败 intent=%s tool=%s err=%s",
                    intent, tool_name, result.get("error"),
                )
                # 工具失败时不命中 fast_path，让 LLM 走兜底文案
                return None

            template = rule.get("reply_template")
            data = result.get("data")
            if template:
                reply = _render_template(template, data if isinstance(data, dict) else {}, args)
            else:
                # 上游统一封装 {code, msg, data}，再剥一层
                payload = data
                if isinstance(payload, dict) and "data" in payload and "code" in payload:
                    payload = payload.get("data")
                reply = _summarize_default(tool_name, payload, label=rule.get("summary_label", ""))

            logger.info(
                "fast_path 命中 intent=%s tool=%s latency=%dms",
                intent, tool_name, elapsed_ms,
            )
            return FastPathHit(
                intent=intent,
                reply=reply,
                tool_name=tool_name,
                args=args,
                result=result,
                latency_ms=elapsed_ms,
            )

    return None


def build_audit_state(
    hit: FastPathHit, site_id: str
) -> dict[str, Any]:
    """把 fast_path 命中包装成 audit.schedule_audit 期望的 state 结构。"""
    return {
        "site_id": site_id,
        "agent_results": [
            {
                "intent": hit.intent,
                "result": {
                    "answer": hit.reply,
                    "tool_calls": [
                        {
                            "tool": hit.tool_name,
                            "args": hit.args,
                            "result": hit.result,
                        }
                    ],
                    "success": True,
                },
            }
        ],
    }


# ── F5：fast_path 系统直达工具白名单 ────────────────────────
# try_fast_path 以 system_caller=True 调 execute_tool，须命中 SYSTEM_TOOL_ALLOWLIST["bot8p"]
# 才放行；下列工具即 fast_paths.json 可能直达的高频查询工具。
#
# 注册不靠模块 import 副作用（否则 import 顺序决定安全策略，测试也得手工复刻时序），
# 而由 main.py lifespan 显式调 register_fast_path_system_callers()。
FAST_PATH_SYSTEM_TOOLS: tuple[str, ...] = (
    "manager.revenue",
    "manager.overview",
    "manager.shift",
    "goods.stock",
    "goods.stock_by_name",
)


def register_fast_path_system_callers() -> None:
    """把 fast_path 直达工具登记到 bot8p SYSTEM_TOOL_ALLOWLIST（显式 bootstrap）。"""
    from engine.tool_registry import register_system_caller

    for tool_name in FAST_PATH_SYSTEM_TOOLS:
        register_system_caller("bot8p", tool_name)
