from __future__ import annotations

from datetime import datetime
from typing import Any

from apps.bot8p.upstream import device_client, kpi_hourly_client

# 依赖 U2-h 小时级快照的规则（共享一次拉取）
_U2H_RULES = {"revenue_drop", "occupancy_anomaly"}


class UpstreamError(Exception):
    """U1/U2-h 5xx/超时/字段级缺失 —— skip 整店此 tick（核心数据缺失）。"""


async def load_snapshot(store_id: str, site_id: str, enabled_types: set[str],
                        in_business_hours: bool, now: datetime) -> dict[str, Any]:
    # current_hour 规则纯函数恒依赖，与启用规则集无关，故无条件填充。
    snap: dict[str, Any] = {"store_id": store_id, "in_business_hours": in_business_hours,
                            "current_hour": now.hour}
    if "device_offline" in enabled_types:
        try:
            resp = await device_client.get_devices_realtime(site_id)
        except Exception as e:
            raise UpstreamError(f"U1: {e}") from e
        _validate_devices(resp)  # 半残响应校验
        snap["devices"] = resp["devices"]
    if enabled_types & _U2H_RULES:
        # revenue_drop / occupancy_anomaly 共享同一份 U2-h，仅拉一次（N3 省成本）。
        try:
            resp = await kpi_hourly_client.get_kpi_hourly(site_id)
        except Exception as e:
            raise UpstreamError(f"U2-h: {e}") from e
        _validate_hourly(resp)  # 半残响应校验
        snap["hourly"] = resp["hourly"]
    return snap


def _validate_devices(resp: dict[str, Any]) -> None:
    if "devices" not in resp:
        raise UpstreamError("U1: missing 'devices'")
    for d in resp["devices"]:
        if "device_id" not in d or "status" not in d:
            raise UpstreamError("U1: device missing required field")


# date 也是必需：_pick 用 row["date"] 做同 weekday 同 hour 比对，缺失须在边界拒（UpstreamError
# → skip 整店），而非漏到规则内 KeyError → RuleError（错误的失败路由）。
_HOURLY_REQUIRED = ("date", "hour", "revenue_cents", "occupancy_rate", "machine_count")


def _validate_hourly(resp: dict[str, Any]) -> None:
    if "hourly" not in resp:
        raise UpstreamError("U2-h: missing 'hourly'")
    for row in resp["hourly"]:
        for key in _HOURLY_REQUIRED:
            if key not in row:
                raise UpstreamError(f"U2-h: hourly row missing '{key}'")
