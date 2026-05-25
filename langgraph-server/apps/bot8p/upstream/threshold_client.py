import json
from pathlib import Path
from typing import Any

from ._mode import client_mode

_FIXTURE = Path(__file__).parent / "mock_fixtures" / "anomaly_threshold.json"


async def get_thresholds(site_id: str) -> dict[str, Any]:
    """U3 GET /api/anomaly/threshold —— 3 规则默认阈值 + enabled（占用率口径用 drop_pp，非 zscore）。"""
    if client_mode("U3") == "mock":
        data: dict[str, Any] = json.loads(_FIXTURE.read_text(encoding="utf-8"))
        return {**data, "site_id": site_id}
    raise NotImplementedError("U3 real mode: follow-up PR (BOT8P_U3_MODE=real)")
