from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .base import AlertCandidate, RuleError

# revenue_floor 单位：元；fixture revenue_cents 单位：分
_CENTS_PER_YUAN = 100


class RevenueDropRule:
    type = "revenue_drop"

    def evaluate(
        self, snapshot: dict[str, Any], thresholds: dict[str, Any], now: datetime
    ) -> list[AlertCandidate]:
        if not snapshot.get("in_business_hours", False):
            return []
        try:
            drop_ratio = float(thresholds.get("drop_ratio", 0.10))
            floor_cents = int(thresholds.get("revenue_floor", 200)) * _CENTS_PER_YUAN
            hour = snapshot["current_hour"]
            this_row = _pick(snapshot["hourly"], hour, lastweek=False, now=now)
            last_row = _pick(snapshot["hourly"], hour, lastweek=True, now=now)
            if this_row is None or last_row is None:
                return []                                 # 无基线
            if not this_row.get("is_complete", False):
                return []                                 # 本小时未完整
            baseline = last_row["revenue_cents"]
            if baseline < floor_cents:
                return []                                 # 基线 < 地板
            if this_row["revenue_cents"] < baseline * (1 - drop_ratio):
                bucket = now.strftime("%Y-%m-%d-%H")
                pct = round((1 - this_row["revenue_cents"] / baseline) * 100)
                return [AlertCandidate(
                    rule_type=self.type,
                    dedup_key=f"{snapshot['store_id']}:revenue_drop:{bucket}",
                    severity="warning",
                    title=f"营收较上周同时段下降{pct}%",
                    body_template="本小时营收{rev}元，较上周同时段下降{pct}%，请关注。",
                    body_params={"rev": this_row["revenue_cents"] // _CENTS_PER_YUAN, "pct": pct},
                    deeplink=f"/stores/{snapshot['store_id']}/kpi?hour={hour}",
                    snapshot={"this_cents": this_row["revenue_cents"], "baseline_cents": baseline},
                )]
            return []
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as e:
            raise RuleError(str(e)) from e


def _pick(
    hourly: list[dict[str, Any]], hour: int, lastweek: bool, now: datetime
) -> dict[str, Any] | None:
    target_date = (
        (now - timedelta(days=7)).strftime("%Y-%m-%d") if lastweek else now.strftime("%Y-%m-%d")
    )
    for row in hourly:
        if row["hour"] == hour and row["date"] == target_date:
            return row
    return None
