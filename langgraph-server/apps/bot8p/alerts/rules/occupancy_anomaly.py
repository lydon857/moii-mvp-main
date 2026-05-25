from __future__ import annotations

from datetime import datetime
from typing import Any

from .base import AlertCandidate, RuleError
from .revenue_drop import _pick


class OccupancyAnomalyRule:
    type = "occupancy_anomaly"

    def evaluate(
        self, snapshot: dict[str, Any], thresholds: dict[str, Any], now: datetime
    ) -> list[AlertCandidate]:
        if not snapshot.get("in_business_hours", False):
            return []
        try:
            drop_pp = float(thresholds.get("drop_pp", 11))
            occ_floor = int(thresholds.get("occupancy_floor", 10))
            hour = snapshot["current_hour"]
            this_row = _pick(snapshot["hourly"], hour, lastweek=False, now=now)
            last_row = _pick(snapshot["hourly"], hour, lastweek=True, now=now)
            if this_row is None or last_row is None or not this_row.get("is_complete", False):
                return []
            if this_row["machine_count"] < occ_floor:
                return []
            if this_row["occupancy_rate"] < last_row["occupancy_rate"] - drop_pp / 100:
                bucket = now.strftime("%Y-%m-%d-%H")
                drop = round((last_row["occupancy_rate"] - this_row["occupancy_rate"]) * 100)
                return [AlertCandidate(
                    rule_type=self.type,
                    dedup_key=f"{snapshot['store_id']}:occupancy_anomaly:{bucket}",
                    severity="warning",
                    title=f"上座率较上周同时段下降{drop}个百分点",
                    body_template="本小时上座率较上周同时段下降{drop}个百分点，请关注。",
                    body_params={"drop": drop},
                    deeplink=f"/stores/{snapshot['store_id']}/kpi?hour={hour}",
                    snapshot={"this": this_row["occupancy_rate"], "baseline": last_row["occupancy_rate"]},
                )]
            return []
        except (KeyError, TypeError, ValueError) as e:
            raise RuleError(str(e)) from e
