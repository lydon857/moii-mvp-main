import json
from pathlib import Path
from typing import Any

from ._mode import client_mode

_FIXTURE = Path(__file__).parent / "mock_fixtures" / "kpi_hourly.json"


async def get_kpi_hourly(site_id: str, date_range: str = "7d") -> dict[str, Any]:
    """U2-h GET /api/kpi/hourly?date_range=7d —— 返回今日已过小时 + 上周同期小时切片。"""
    if client_mode("U2H") == "mock":
        data: dict[str, Any] = json.loads(_FIXTURE.read_text(encoding="utf-8"))
        return {**data, "site_id": site_id}
    raise NotImplementedError("U2-h real mode: follow-up PR (BOT8P_U2H_MODE=real)")
