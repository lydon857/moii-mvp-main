from __future__ import annotations

from datetime import datetime
from typing import Any

from apps.bot8p.upstream import device_client


class UpstreamError(Exception):
    """U1/U2-h 5xx/超时/字段级缺失 —— skip 整店此 tick（核心数据缺失）。"""


async def load_snapshot(store_id: str, site_id: str, enabled_types: set[str],
                        in_business_hours: bool, now: datetime) -> dict[str, Any]:
    snap: dict[str, Any] = {"store_id": store_id, "in_business_hours": in_business_hours}
    if "device_offline" in enabled_types:
        try:
            resp = await device_client.get_devices_realtime(site_id)
        except Exception as e:
            raise UpstreamError(f"U1: {e}") from e
        _validate_devices(resp)  # 半残响应校验
        snap["devices"] = resp["devices"]
    return snap


def _validate_devices(resp: dict[str, Any]) -> None:
    if "devices" not in resp:
        raise UpstreamError("U1: missing 'devices'")
    for d in resp["devices"]:
        if "device_id" not in d or "status" not in d:
            raise UpstreamError("U1: device missing required field")
