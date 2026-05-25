import json
from datetime import datetime
from pathlib import Path
from typing import Any

from ._mode import client_mode

_FIXTURE = Path(__file__).parent / "mock_fixtures" / "devices_realtime.json"


async def get_devices_realtime(site_id: str) -> dict[str, Any]:
    if client_mode("U1") == "mock":
        data = json.loads(_FIXTURE.read_text(encoding="utf-8"))
        return {**data, "site_id": site_id,
                "devices": [_parse(d) for d in data["devices"]]}
    raise NotImplementedError("U1 real mode: follow-up PR (BOT8P_U1_MODE=real)")


def _parse(d: dict[str, Any]) -> dict[str, Any]:
    hb = d.get("last_heartbeat_at")
    return {**d, "last_heartbeat_at": datetime.fromisoformat(hb) if hb else None}
