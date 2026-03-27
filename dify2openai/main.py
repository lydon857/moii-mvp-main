"""
dify2openai adapter — 将 Dify Chat API 转换为 OpenAI 兼容的 /v1/chat/completions 接口
LobeChat 通过此 adapter 与 Dify Chatflow 通信
"""

import json
import time
import os
import uuid
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse, JSONResponse

app = FastAPI(title="dify2openai adapter")

# 配置
DIFY_API_BASE = os.getenv("DIFY_API_BASE", "http://localhost/v1")
DIFY_API_KEY = os.getenv("DIFY_API_KEY")
if not DIFY_API_KEY:
    raise RuntimeError("环境变量 DIFY_API_KEY 未设置，请在 docker-compose.yaml 或 .env 中配置")
# 默认 inputs（生产环境由前端通过 session API 获取后传入）
DEFAULT_INPUTS = {
    "machine_id": os.getenv("DEFAULT_MACHINE_ID", ""),
    "card_id": os.getenv("DEFAULT_CARD_ID", ""),
    "username": os.getenv("DEFAULT_USERNAME", ""),
}

# 用户会话映射：openai user → dify conversation_id
conversation_store: dict[str, str] = {}


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    """OpenAI 兼容的 chat completions 接口"""
    body = await request.json()

    # 解析 OpenAI 格式的请求
    messages = body.get("messages", [])
    stream = body.get("stream", False)
    user = body.get("user", f"lobechat-{uuid.uuid4().hex[:8]}")

    # 提取最后一条用户消息作为 query
    query = ""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            content = msg.get("content", "")
            if isinstance(content, list):
                # 处理多模态消息格式
                query = " ".join(
                    part.get("text", "") for part in content if part.get("type") == "text"
                )
            else:
                query = content
            break

    if not query:
        return JSONResponse(
            status_code=400,
            content={"error": {"message": "No user message found", "type": "invalid_request_error"}},
        )

    # 构建 inputs（可从请求头或 body 中获取前端传入的用户信息）
    inputs = {**DEFAULT_INPUTS}
    # 支持通过 header 传入 inputs
    if request.headers.get("X-Machine-Id"):
        inputs["machine_id"] = request.headers["X-Machine-Id"]
    if request.headers.get("X-Card-Id"):
        inputs["card_id"] = request.headers["X-Card-Id"]
    if request.headers.get("X-Username"):
        inputs["username"] = request.headers["X-Username"]

    # 获取或创建 conversation_id（多轮对话）
    conversation_id = conversation_store.get(user, "")

    # 构建 Dify 请求
    dify_payload = {
        "inputs": inputs,
        "query": query,
        "response_mode": "streaming" if stream else "blocking",
        "conversation_id": conversation_id,
        "user": user,
    }

    dify_headers = {
        "Authorization": f"Bearer {DIFY_API_KEY}",
        "Content-Type": "application/json",
    }

    if stream:
        return StreamingResponse(
            _stream_dify_response(dify_payload, dify_headers, user),
            media_type="text/event-stream",
        )
    else:
        return await _blocking_dify_response(dify_payload, dify_headers, user)


async def _blocking_dify_response(payload: dict, headers: dict, user: str) -> JSONResponse:
    """非流式：调用 Dify blocking 模式，转换为 OpenAI 格式返回。失败自动重试 1 次。"""
    max_retries = 2
    last_error = ""

    for attempt in range(max_retries):
        async with httpx.AsyncClient(timeout=300.0) as client:
            try:
                resp = await client.post(
                    f"{DIFY_API_BASE}/chat-messages",
                    json=payload,
                    headers=headers,
                )
            except (httpx.TimeoutException, httpx.ConnectError) as e:
                last_error = str(e)
                if attempt < max_retries - 1:
                    continue
                return JSONResponse(
                    status_code=503,
                    content={"error": {"message": f"Dify 服务超时: {last_error}", "type": "timeout"}},
                )

            if resp.status_code != 200:
                last_error = resp.text[:500]
                # 5xx 错误重试，4xx 不重试
                if resp.status_code >= 500 and attempt < max_retries - 1:
                    continue
                return JSONResponse(
                    status_code=resp.status_code,
                    content={"error": {"message": last_error, "type": "dify_error"}},
                )

            break  # 成功，跳出重试循环

        data = resp.json()

        # 保存 conversation_id
        if data.get("conversation_id"):
            conversation_store[user] = data["conversation_id"]

        # 转换为 OpenAI 格式
        return JSONResponse(content={
            "id": f"chatcmpl-{data.get('message_id', uuid.uuid4().hex[:12])}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": "8PClaw-v5",
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": data.get("answer", ""),
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": data.get("metadata", {}).get("usage", {}).get("prompt_tokens", 0),
                "completion_tokens": data.get("metadata", {}).get("usage", {}).get("completion_tokens", 0),
                "total_tokens": data.get("metadata", {}).get("usage", {}).get("total_tokens", 0),
            },
        })


async def _stream_dify_response(payload: dict, headers: dict, user: str):
    """流式：调用 Dify streaming 模式，转换为 OpenAI SSE 格式"""
    async with httpx.AsyncClient(timeout=300.0) as client:
        async with client.stream(
            "POST",
            f"{DIFY_API_BASE}/chat-messages",
            json=payload,
            headers=headers,
        ) as resp:
            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue

                raw = line[6:]  # 去掉 "data: "
                if not raw:
                    continue

                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                event_type = event.get("event")

                if event_type == "message":
                    # Dify 的增量文本
                    chunk = {
                        "id": f"chatcmpl-{event.get('message_id', '')}",
                        "object": "chat.completion.chunk",
                        "created": int(time.time()),
                        "model": "8PClaw-v5",
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": event.get("answer", "")},
                                "finish_reason": None,
                            }
                        ],
                    }
                    yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"

                elif event_type == "message_end":
                    # 保存 conversation_id
                    if event.get("conversation_id"):
                        conversation_store[user] = event["conversation_id"]

                    # 发送结束标记
                    chunk = {
                        "id": f"chatcmpl-{event.get('message_id', '')}",
                        "object": "chat.completion.chunk",
                        "created": int(time.time()),
                        "model": "8PClaw-v5",
                        "choices": [
                            {
                                "index": 0,
                                "delta": {},
                                "finish_reason": "stop",
                            }
                        ],
                    }
                    yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
                    yield "data: [DONE]\n\n"

                elif event_type == "error":
                    error_chunk = {
                        "id": "chatcmpl-error",
                        "object": "chat.completion.chunk",
                        "created": int(time.time()),
                        "model": "8PClaw-v5",
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": "系统暂时繁忙，请稍后再试。"},
                                "finish_reason": "stop",
                            }
                        ],
                    }
                    yield f"data: {json.dumps(error_chunk, ensure_ascii=False)}\n\n"
                    yield "data: [DONE]\n\n"


@app.get("/v1/models")
async def list_models():
    """OpenAI 兼容的 models 列表接口"""
    return {
        "object": "list",
        "data": [
            {
                "id": "8PClaw-v5",
                "object": "model",
                "created": int(time.time()),
                "owned_by": "8PClaw",
            }
        ],
    }


@app.get("/health")
async def health():
    """健康检查"""
    return {"status": "ok", "service": "dify2openai"}
