import json
from pathlib import Path

from ._mode import client_mode

_FIXTURE = Path(__file__).parent / "mock_fixtures" / "notification_push.json"


async def push(payload: dict) -> dict:
    """U4 POST /api/notification/push —— alert_id 作幂等键。"""
    if client_mode("U4") == "mock":
        return json.loads(_FIXTURE.read_text(encoding="utf-8"))
    raise NotImplementedError("U4 real mode: follow-up PR (BOT8P_U4_MODE=real)")
