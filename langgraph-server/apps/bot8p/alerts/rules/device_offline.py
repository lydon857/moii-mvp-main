from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .base import AlertCandidate, RuleError


class DeviceOfflineRule:
    type = "device_offline"

    def evaluate(
        self, snapshot: dict[str, Any], thresholds: dict[str, Any], now: datetime
    ) -> list[AlertCandidate]:
        if not snapshot.get("in_business_hours", False):
            return []
        try:
            offline_minutes = int(thresholds.get("offline_minutes", 120))
            cutoff = now - timedelta(minutes=offline_minutes)
            out: list[AlertCandidate] = []
            for d in snapshot.get("devices", []):
                if d.get("status") == "maintenance":
                    continue
                hb = d.get("last_heartbeat_at")
                if hb is None:
                    continue
                if hb < cutoff:
                    bucket = now.strftime("%Y-%m-%d-%H")
                    out.append(AlertCandidate(
                        rule_type=self.type,
                        dedup_key=f"{snapshot['store_id']}:device_offline:{d['device_id']}:{bucket}",
                        severity="warning",
                        title=f"{d['device_no']}已离线",
                        body_template="{device_no}已超过{minutes}分钟无心跳，请检查。",
                        body_params={"device_no": d["device_no"], "minutes": offline_minutes},
                        deeplink=f"/stores/{snapshot['store_id']}/devices/{d['device_id']}",
                        snapshot={"device_id": d["device_id"], "last_heartbeat_at": str(hb)},
                    ))
            return out
        except (KeyError, TypeError, ValueError) as e:
            raise RuleError(str(e)) from e
