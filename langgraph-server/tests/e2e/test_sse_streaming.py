"""streaming SSE e2e（§七 E5）— 模拟客户端订阅 SSE，验证流式是"全合成后逐字 yield"而非 token 级真分片。

走 ASGITransport `client.stream()`（实测不死锁）增量消费 SSE，进程内 + stub LLM + 进 CI。

双重职责：
1. 守住"streaming 返真答案"——曾因 action_flow 空更新→None→`accumulated.update(None)` 崩，
   降级成"系统开小差了"兜底（每个 streaming 请求都中招）。本测试断言真答案 → 防回归。
2. 特征化"假流式"——逐字符 + 首字符延迟≈完整 LLM 时延（全合成后才逐字 replay）。
   架构上真分片做不到（ReAct-JSON 要完整 JSON 取 answer + 后置护栏要完整答案校验）。

注：stub 的 FakeLLM 无 astream，只能特征化当前（假流式）；若将来真做 token 流，
    test② 的时序断言会红 → 那时更新本测试。
"""
from __future__ import annotations

import json
import time

import pytest

pytestmark = pytest.mark.asyncio


async def _stream_message_chars(e2e_client, chat_payload, query: str, paper: str) -> list[tuple[float, str]]:
    """订阅 SSE，增量收集每个 message 事件的 (相对时刻, answer 片段)。"""
    payload = chat_payload(query, paper)
    payload["response_mode"] = "streaming"
    t0 = time.monotonic()
    out: list[tuple[float, str]] = []
    async with e2e_client.stream("POST", "/v1/chat-messages", json=payload) as resp:
        assert resp.status_code == 200, resp.status_code
        async for line in resp.aiter_lines():
            if not line.startswith("data:"):
                continue
            try:
                d = json.loads(line[5:].strip())
            except json.JSONDecodeError:
                continue
            if d.get("event") == "message":
                out.append((time.monotonic() - t0, d.get("answer", "")))
    return out


async def test_streaming_yields_real_answer_char_by_char(e2e_client, fake_llm, mock_upstream, chat_payload):
    """流式吐出 skill 真答案的逐字流（非"系统开小差了"兜底）+ 每事件恰 1 字符。
    守 action_flow 空更新→流式降级 的回归 + 特征化逐字。"""
    fake_llm.set_final_answer("可乐薯片真不错")
    chars = await _stream_message_chars(e2e_client, chat_payload, "推荐个吃的", "E2E_SSE_REAL")
    answer = "".join(c for _, c in chars)
    assert "系统开小差" not in answer, f"streaming 降级成错误兜底了：{answer!r}"
    assert answer == "可乐薯片真不错", f"流式拼接答案不对：{answer!r}"
    assert {len(c) for _, c in chars} == {1}, f"应逐字符（每事件 1 字），实际长度集={set(len(c) for _, c in chars)}"


async def test_streaming_is_synthesize_then_yield_not_realtime(e2e_client, fake_llm, mock_upstream, chat_payload):
    """非真分片：注入 LLM 时延 0.6s → 首字符也要等完整答案算完才出（全合成后才逐字 replay）。
    若将来改真 token 流，首字符应 ≪0.6s，本断言会红 → 届时更新本测试（那是好事）。"""
    fake_llm.latency = 0.6
    fake_llm.set_final_answer("可乐薯片")
    chars = await _stream_message_chars(e2e_client, chat_payload, "推荐个吃的", "E2E_SSE_TIMING")
    assert chars, "没收到任何字符流"
    # 内容自检：降级兜底("系统开小差了")同样在 await graph_task 之后才逐字发，首字符也会 >0.6s，
    # 仅凭时序会假绿；故先确认拿到的是真答案，再断言时序。
    answer = "".join(c for _, c in chars)
    assert "系统开小差" not in answer, f"streaming 降级成错误兜底了：{answer!r}"
    assert answer == "可乐薯片", f"流式拼接答案不对：{answer!r}"
    first_char_t = chars[0][0]
    assert first_char_t >= 0.6 * 0.8, (
        f"首字符 {first_char_t:.3f}s < LLM 时延 0.6s → 疑似已变真分片，请更新本测试"
    )
