"""W4 D1 — Room ack 端点

POST /v1/room/{room_id}/ack
  端侧（桌宠 / chatmoii）按 guidance 步骤 ack 服务端，服务端转 FSM 后回推下一步 / 终态 / escalate。

协议：docs/architecture/room_and_guidance_protocol.md §3
依赖：engine.guidance_fsm (C1) / memory.room_store (B1) / engine.fault_yaml_loader

错误码：
  400  字段缺失 / result 非法
  404  room_id 不存在 / 无活跃 guidance
  409  step_id 与服务端 current_step_id 不匹配（带 current_step_id 帮端纠偏）
  500  YAML 缺 / 解析失败 / 其他内部错误

Auth + rate limit 走 main.py 中间件（/v1/room 归 chat 桶；见 api_routing.py）。
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from fastapi import APIRouter, Path
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from engine import guidance_fsm
from engine.fault_yaml_loader import (
    FaultYAMLInvalid,
    FaultYAMLNotFound,
    load_fault_yaml,
)
from engine.guidance_fsm import (
    GuidanceFSMError,
    InvalidAckResultError,
    InvalidStateError,
    StepMismatchError,
)
from memory import room_store

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/room", tags=["Room"])


# ── Pydantic ──────────────────────────────────────

class AckMetadata(BaseModel):
    client_ts: str = ""
    client_version: str = ""


class AckRequest(BaseModel):
    step_id: str
    attempt_id: str
    # Literal 强校验：pydantic 在 parse 阶段就拒非法 result，省去下游 FSM 验证
    result: Literal["success", "failed", "skipped", "timeout", "escalate"]
    user_input: str | None = None
    metadata: AckMetadata = Field(default_factory=AckMetadata)


# ── 端点 ──────────────────────────────────────────

@router.post("/{room_id}/ack")
async def post_room_ack(
    req: AckRequest,
    room_id: str = Path(..., min_length=4, max_length=256),
) -> Any:
    """收 guidance ack → 转 FSM → 回推 A1 协议响应（GuidanceStep / Ended / Escalate）。

    返回结构：
      {
        "room_id": "<room_id>",
        "next": { ...A1 payload... }
      }
    """
    if not req.step_id or not req.attempt_id:
        return JSONResponse({"error": "missing step_id or attempt_id"}, status_code=400)

    # 取 room → 拿 fault_id 反查 YAML（FSM 需要 YAML 算转移）
    row = await room_store.get_room_by_id(room_id)
    if row is None:
        return JSONResponse({"error": "room_not_found"}, status_code=404)
    state = row.get("guidance_state")
    if not state:
        return JSONResponse({"error": "no_active_guidance"}, status_code=404)

    fault_id = state.get("fault_id") or ""
    machine_no = row.get("machine_id") or ""
    outer_session_id = row.get("conversation_id") or ""

    try:
        fault_yaml = load_fault_yaml(fault_id)
    except FaultYAMLNotFound:
        logger.error("ack: fault YAML 不存在 fault_id=%s room=%s", fault_id, room_id)
        return JSONResponse(
            {"error": "fault_yaml_missing", "fault_id": fault_id},
            status_code=500,
        )
    except FaultYAMLInvalid as e:
        logger.error("ack: fault YAML 不合法 fault_id=%s err=%s", fault_id, e)
        return JSONResponse(
            {"error": "fault_yaml_invalid", "detail": str(e)},
            status_code=500,
        )

    try:
        next_payload = await guidance_fsm.handle_ack(
            room_id=room_id,
            step_id=req.step_id,
            attempt_id=req.attempt_id,
            result=req.result,
            machine_no=machine_no,
            fault_yaml=fault_yaml,
            outer_session_id=outer_session_id,
        )
    except StepMismatchError as e:
        return JSONResponse(
            {"error": "step_mismatch", "current_step_id": e.expected},
            status_code=409,
        )
    except InvalidAckResultError as e:
        return JSONResponse({"error": "invalid_result", "detail": str(e)}, status_code=400)
    except InvalidStateError as e:
        logger.error("ack: 服务端 state 损坏 room=%s err=%s", room_id, e)
        return JSONResponse({"error": "invalid_state"}, status_code=500)
    except GuidanceFSMError as e:
        # GuidanceFSMError 是基类：已知子类 (StepMismatch/InvalidAckResult/InvalidState) 上面都窄化过了
        # 到这里的只能是 no_active_guidance 或未来新增但未分类的子类 → 500 + 日志，避免误判 404
        msg = str(e)
        if msg == "no_active_guidance":
            return JSONResponse({"error": msg}, status_code=404)
        # 未分类子类可能带内部 state（fault_id/step_index/fsm_state）→ 原文入日志，响应体不外泄
        logger.error("ack: 未分类 FSM 错误 room=%s err=%s", room_id, e, exc_info=True)
        return JSONResponse({"error": "fsm_error"}, status_code=500)

    return {"room_id": room_id, "next": next_payload}
