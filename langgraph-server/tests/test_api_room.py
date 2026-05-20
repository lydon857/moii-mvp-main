"""api_room /v1/room/{id}/ack 端点单测

用 FastAPI TestClient 跑独立 app（绕开 main.py 的 lifespan 副作用），
mock 掉 room_store / guidance_fsm / fault_yaml_loader 这三层依赖。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.moii.api_room import router as room_router
from engine.guidance_fsm import (
    GuidanceFSMError,
    InvalidAckResultError,
    StepMismatchError,
)
from engine.fault_yaml_loader import FaultYAMLNotFound


@pytest.fixture
def client() -> TestClient:
    """裸 app，只挂 room router；不走 main 的 auth 中间件。"""
    app = FastAPI()
    app.include_router(room_router)
    return TestClient(app)


def _fake_room(state: dict | None = None) -> dict:
    return {
        "session_id": 7,
        "room_id": "room-PC017-c1",
        "machine_id": "PC017",
        "conversation_id": "c1",
        "guidance_state": state or {"fault_id": "fault-01", "fsm_state": "waiting_user"},
    }


def test_ack_advances_returns_next_step(client: TestClient):
    next_payload = {
        "type": "guidance",
        "intent": "fault",
        "session_id": "c1",
        "room_id": "room-PC017-c1",
        "payload": {"step_id": "step-2", "step_index": 2},
    }
    with patch("apps.moii.api_room.room_store.get_room_by_id",
               new=AsyncMock(return_value=_fake_room())), \
         patch("apps.moii.api_room.load_fault_yaml",
               return_value={"id": "fault-01", "steps": [{"id": "step-1"}, {"id": "step-2"}]}), \
         patch("apps.moii.api_room.guidance_fsm.handle_ack",
               new=AsyncMock(return_value=next_payload)) as mock_ack:
        r = client.post(
            "/v1/room/room-PC017-c1/ack",
            json={"step_id": "step-1", "attempt_id": "att-1", "result": "success"},
        )

    assert r.status_code == 200
    body = r.json()
    assert body["room_id"] == "room-PC017-c1"
    assert body["next"]["payload"]["step_id"] == "step-2"
    # FSM 收到了 machine_no（来自 row.machine_id）
    kwargs = mock_ack.await_args.kwargs
    assert kwargs["machine_no"] == "PC017"
    assert kwargs["fault_yaml"]["id"] == "fault-01"


def test_ack_room_not_found_returns_404(client: TestClient):
    with patch("apps.moii.api_room.room_store.get_room_by_id",
               new=AsyncMock(return_value=None)):
        r = client.post(
            "/v1/room/room-missing/ack",
            json={"step_id": "step-1", "attempt_id": "a", "result": "success"},
        )
    assert r.status_code == 404
    assert r.json()["error"] == "room_not_found"


def test_ack_no_active_guidance_returns_404(client: TestClient):
    row = _fake_room()
    row["guidance_state"] = None
    with patch("apps.moii.api_room.room_store.get_room_by_id",
               new=AsyncMock(return_value=row)):
        r = client.post(
            "/v1/room/room-x/ack",
            json={"step_id": "step-1", "attempt_id": "a", "result": "success"},
        )
    assert r.status_code == 404
    assert r.json()["error"] == "no_active_guidance"


def test_ack_step_mismatch_returns_409_with_current(client: TestClient):
    with patch("apps.moii.api_room.room_store.get_room_by_id",
               new=AsyncMock(return_value=_fake_room())), \
         patch("apps.moii.api_room.load_fault_yaml",
               return_value={"id": "fault-01", "steps": [{"id": "step-1"}]}), \
         patch("apps.moii.api_room.guidance_fsm.handle_ack",
               new=AsyncMock(side_effect=StepMismatchError("step-3", "step-1"))):
        r = client.post(
            "/v1/room/room-x/ack",
            json={"step_id": "step-1", "attempt_id": "a", "result": "success"},
        )
    assert r.status_code == 409
    body = r.json()
    assert body["error"] == "step_mismatch"
    assert body["current_step_id"] == "step-3"


def test_ack_invalid_result_returns_400(client: TestClient):
    with patch("apps.moii.api_room.room_store.get_room_by_id",
               new=AsyncMock(return_value=_fake_room())), \
         patch("apps.moii.api_room.load_fault_yaml",
               return_value={"id": "fault-01", "steps": [{"id": "step-1"}]}), \
         patch("apps.moii.api_room.guidance_fsm.handle_ack",
               new=AsyncMock(side_effect=InvalidAckResultError("bogus"))):
        # AckRequest.result 现在是 Literal[...]，"bogus" 会先被 pydantic 拦成 422，
        # 走不到 handler 的 InvalidAckResultError 分支。用合法值让请求进 handler，
        # 由 patch 出的 handle_ack 抛错来验证 400 路径。
        r = client.post(
            "/v1/room/room-x/ack",
            json={"step_id": "step-1", "attempt_id": "a", "result": "success"},
        )
    assert r.status_code == 400
    assert r.json()["error"] == "invalid_result"


def test_ack_missing_fields_returns_400(client: TestClient):
    # step_id 空
    with patch("apps.moii.api_room.room_store.get_room_by_id",
               new=AsyncMock(return_value=_fake_room())):
        r = client.post(
            "/v1/room/room-x/ack",
            json={"step_id": "", "attempt_id": "a", "result": "success"},
        )
    assert r.status_code == 400


def test_ack_pydantic_validation_returns_422(client: TestClient):
    """缺 result 字段 → pydantic 422（FastAPI 默认行为）"""
    r = client.post(
        "/v1/room/room-x/ack",
        json={"step_id": "step-1", "attempt_id": "a"},
    )
    assert r.status_code == 422


def test_ack_yaml_missing_returns_500(client: TestClient):
    with patch("apps.moii.api_room.room_store.get_room_by_id",
               new=AsyncMock(return_value=_fake_room())), \
         patch("apps.moii.api_room.load_fault_yaml",
               side_effect=FaultYAMLNotFound("fault-99")):
        r = client.post(
            "/v1/room/room-x/ack",
            json={"step_id": "step-1", "attempt_id": "a", "result": "success"},
        )
    assert r.status_code == 500
    body = r.json()
    assert body["error"] == "fault_yaml_missing"
    assert body["fault_id"] == "fault-01"  # 来自 state.fault_id


def test_ack_no_active_via_fsm_error_returns_404(client: TestClient):
    """FSM 抛 GuidanceFSMError("no_active_guidance") 兜底 404（理论上 row 检查已先拦）"""
    with patch("apps.moii.api_room.room_store.get_room_by_id",
               new=AsyncMock(return_value=_fake_room())), \
         patch("apps.moii.api_room.load_fault_yaml",
               return_value={"id": "fault-01", "steps": [{"id": "step-1"}]}), \
         patch("apps.moii.api_room.guidance_fsm.handle_ack",
               new=AsyncMock(side_effect=GuidanceFSMError("no_active_guidance"))):
        r = client.post(
            "/v1/room/room-x/ack",
            json={"step_id": "step-1", "attempt_id": "a", "result": "success"},
        )
    assert r.status_code == 404
    assert r.json()["error"] == "no_active_guidance"


def test_ack_terminal_response_passthrough(client: TestClient):
    """ended/escalate 终态 payload 也被透明转发"""
    end_payload = {
        "type": "escalate",
        "intent": "fault",
        "payload": {"escalate_event_id": 0, "fault_id": "fault-01"},
    }
    with patch("apps.moii.api_room.room_store.get_room_by_id",
               new=AsyncMock(return_value=_fake_room())), \
         patch("apps.moii.api_room.load_fault_yaml",
               return_value={"id": "fault-01", "steps": [{"id": "step-1"}]}), \
         patch("apps.moii.api_room.guidance_fsm.handle_ack",
               new=AsyncMock(return_value=end_payload)):
        r = client.post(
            "/v1/room/room-x/ack",
            json={"step_id": "step-1", "attempt_id": "a", "result": "escalate"},
        )
    assert r.status_code == 200
    assert r.json()["next"]["type"] == "escalate"
