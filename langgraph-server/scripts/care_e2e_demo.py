"""主动余额关怀（v0.4.1 极简版）端到端 mock demo。

直接在本进程内：
  1) 用 monkeypatch 替换 execute_tool（mock billing.session / balance / package / consume）
  2) 直接调 api_care.stream() 拿到 StreamingResponse，
     再读它的 body_iterator —— 等价于真实 SSE 端点的产出，
     但跳过 ASGITransport / httpx 的响应缓冲（SSE 永不结束的场景下它们会卡住）
  3) 真实建立 SSE 长连接，按时间轴改 mock state，模拟：
        上机 → 余额低首推 → keepalive → 模拟充值 → 余额回落再推 → 用户下机
  4) 把收到的 SSE 行实时打印（: keepalive 用灰色，event/data 高亮）

跑法（在 langgraph-server 目录下）：
    .venv/bin/python scripts/care_e2e_demo.py

不依赖任何外部服务、Docker、Redis、上游 8 圈接口。
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

# 让脚本能从 langgraph-server 目录直接跑
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# ── 必须在 import config 之前设环境变量 ─────────────────
os.environ["CARE_ENABLED"] = "true"
os.environ["CARE_RECHECK_INTERVAL_MINUTES"] = "0.0167"   # 1s 一次复查
os.environ["CARE_BUFFER_MINUTES"] = "99999"              # delay 永远夹到 recheck 下限
os.environ["CARE_SSE_KEEPALIVE_SEC"] = "2"               # 2s 一个 keepalive
os.environ["CARE_FIRE_THRESHOLD_YUAN"] = "25"            # 高于 25 视为充值过

# ── 颜色 ────────────────────────────────────────────────
GREY = "\033[90m"
GREEN = "\033[32m"
CYAN = "\033[36m"
YELLOW = "\033[33m"
BOLD = "\033[1m"
RST = "\033[0m"


def ts() -> str:
    return time.strftime("%H:%M:%S")


def log(tag: str, msg: str, color: str = "") -> None:
    print(f"{GREY}[{ts()}]{RST} {color}{tag:<14}{RST} {msg}", flush=True)


# ── mock billing 工具 ───────────────────────────────────


def make_mock_state():
    """会话共享的 mutable state；可在时间轴中切换"""
    return {
        "online_status": 1,     # 1=上机 2=挂机 0=未上机
        "balance": 12.0,
        "online": True,
        "area_name": "电竞区",
        "area_id": "a1",
    }


def make_mock_execute_tool(state: dict, calls: list):
    """返回一个 async fn 替换 engine.tool_registry.execute_tool"""

    async def mock_execute_tool(name, args):
        calls.append((name, dict(args or {}), time.time()))
        if name == "billing.session":
            return {"success": True, "data": {
                "paper_id": "M_DEMO",
                "online_status": state["online_status"],
                "area_name": state["area_name"],
                "client_name": "PC017",
            }}
        if name == "billing.balance":
            return {"success": True, "data": {
                "total_balance": state["balance"],
                "area_name": state["area_name"],
                "area_id": state["area_id"],
                "online": state["online"],
            }}
        if name == "billing.package":
            return {"success": True, "data": {"data": [
                {"name": "充100送20", "amount": 100},
                {"name": "充200送50", "amount": 200},
                {"name": "充500送150", "amount": 500},
            ]}}
        if name == "billing.consume":
            return {"success": True, "data": {"data": [
                # 近 30 天 4 次 200 元充值 → 推荐器应优先 200 档
                {"type": "recharge", "amount": 200},
                {"type": "recharge", "amount": 200},
                {"type": "recharge", "amount": 200},
                {"type": "recharge", "amount": 200},
                {"type": "consume", "amount": 8},
            ]}}
        return {"success": False, "error": f"unknown tool {name}"}

    return mock_execute_tool


# ── SSE 解析 + 实时打印 ─────────────────────────────────


async def consume_sse(body_iter, received: list) -> None:
    """读 SSE 流（StreamingResponse.body_iterator），每收到一个完整事件就打印。"""
    buf = ""
    try:
        async for raw in body_iter:
            chunk = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw
            buf += chunk
            # SSE 帧以空行分隔
            while "\n\n" in buf:
                block, buf = buf.split("\n\n", 1)
                lines = [ln for ln in block.split("\n") if ln]
                if not lines:
                    continue
                # 只有 ":" 开头的注释行 → keepalive
                if all(ln.startswith(":") for ln in lines):
                    log("sse<-keep", ": keepalive", GREY)
                    continue
                event_name = "message"
                data_lines = []
                for ln in lines:
                    if ln.startswith("event:"):
                        event_name = ln[6:].strip()
                    elif ln.startswith("data:"):
                        data_lines.append(ln[5:].strip())
                data_str = "".join(data_lines)
                try:
                    payload = json.loads(data_str)
                except Exception:
                    payload = {"_raw": data_str}
                received.append((event_name, payload))
                _print_notification(event_name, payload)
    except asyncio.CancelledError:
        log("sse", "SSE 消费协程被 cancel", CYAN)
        raise


def _print_notification(event: str, payload: dict) -> None:
    log(f"sse<-{event}", "", GREEN)
    if event == "care_notification":
        text = payload.get("text", "")
        facts = payload.get("facts", {})
        pkgs = payload.get("packages", [])
        print(f"   {BOLD}id{RST}     : {payload.get('id', '')[:12]}…")
        print(f"   {BOLD}type{RST}   : {payload.get('type')}")
        print(f"   {BOLD}facts{RST}  : balance={facts.get('current_balance')} area={facts.get('area')!r}")
        print(f"   {BOLD}text{RST}   : {text}")
        for i, p in enumerate(pkgs, 1):
            print(f"   {BOLD}pkg{i}{RST}   : name={p.get('name')!r} amount={p.get('amount')} reason={p.get('reason')!r}")
    else:
        print(f"   payload: {json.dumps(payload, ensure_ascii=False)[:400]}")


# ── 主流程：跑一条时间轴 ─────────────────────────────────


async def main() -> None:
    # 用 monkey-patch 替换 execute_tool 之前先 import 一下让模块初始化
    from apps.moii.services.care import handler as care_handler
    from apps.moii.services.care import notification as care_notification
    from apps.moii import api_care

    state = make_mock_state()
    calls: list = []
    mock = make_mock_execute_tool(state, calls)

    # 在 handler 与 notification 两处替换（execute_tool 是按模块别名 import 进来的）
    care_handler.execute_tool = mock
    care_notification.execute_tool = mock

    received: list = []

    log("scenario", "============ care 端到端 demo ============", BOLD)
    log("config", "recheck=1s buffer=99999min sse-keepalive=2s fire-threshold=25.0", CYAN)
    log("state", f"初始: balance={state['balance']} online_status={state['online_status']} online={state['online']}", CYAN)

    # 直接调端点函数（绕过 ASGITransport buffering）
    log("sse", "调用 /v1/care/stream?client_id=PC017", CYAN)
    response = await api_care.stream(client_id="PC017")
    log("sse",
        f"StreamingResponse status={response.status_code} "
        f"content-type={response.headers.get('content-type')}", CYAN)
    if response.status_code != 200:
        body = b"".join([c async for c in response.body_iterator])
        log("sse", f"非 200 响应体: {body.decode(errors='ignore')}", YELLOW)
        return

    sse_task = asyncio.create_task(consume_sse(response.body_iterator, received))

    # ─── T0..T2：等首次推送（balance=12 < 25 → 1~2s 内推一次）
    log("scenario", "▶ 阶段 1：余额 12 元，等首次推送…", YELLOW)
    await asyncio.sleep(2.5)

    # ─── T2..T5：保持低余额，验证「不重复推」 + keepalive 出现
    log("scenario", "▶ 阶段 2：保持低余额 8 元，确认不重复推送（同时观察 keepalive）", YELLOW)
    state["balance"] = 8.0
    await asyncio.sleep(3.0)

    # ─── T5..T7：模拟充值 → balance 跳到 100 → recheck 后 last_pushed 清零
    log("scenario", "▶ 阶段 3：模拟用户充值，balance → 100", YELLOW)
    state["balance"] = 100.0
    await asyncio.sleep(2.5)

    # ─── T7..T10：玩到又低 → 应再推一次
    log("scenario", "▶ 阶段 4：又玩低，balance → 11，期望第二次推送", YELLOW)
    state["balance"] = 11.0
    await asyncio.sleep(2.5)

    # ─── T10..T13：模拟下机（balance.online=false）→ handle_session return
    log("scenario", "▶ 阶段 5：模拟用户下机（balance.online=false）→ 协程退出", YELLOW)
    state["online"] = False
    await asyncio.sleep(2.0)

    log("scenario", "▶ 全部阶段完成，关闭 SSE", BOLD)
    sse_task.cancel()
    try:
        await sse_task
    except (asyncio.CancelledError, Exception):
        pass

    # ─── 汇总 ───
    notif = [p for ev, p in received if ev == "care_notification"]
    keepalives_seen = "见日志中 sse<-keep 行"
    log("summary", f"care_notification 总数: {len(notif)}", BOLD)
    for i, p in enumerate(notif, 1):
        print(f"   #{i} balance={p['facts']['current_balance']} packages={[x['name'] for x in p['packages']]}")
    log("summary", f"keepalive: {keepalives_seen}", BOLD)
    log("summary", f"upstream calls: {len(calls)} 次（billing.session / balance / package / consume）", BOLD)

    # ─── 期望断言（自检） ───
    assert len(notif) >= 2, f"期望至少 2 次推送（首推 + 充值后再推），实际 {len(notif)}"
    assert notif[0]["facts"]["current_balance"] in (12.0, 8.0), "首次推送余额异常"
    assert notif[-1]["facts"]["current_balance"] == 11.0, "第二次推送余额应该 = 11.0"
    log("PASS", "全部断言通过 ✓", GREEN + BOLD)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n中断退出")
