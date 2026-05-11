"""user adapter 业务逻辑 — /queryClientUser 原始响应 → Agent 友好 dict"""
from __future__ import annotations

from .constants import GENDER_CN, LEVEL_CN, ONLINE_STATUS_CN


def build_client_user_summary(raw: dict, client_id: str) -> dict:
    """把 8 圈 queryClientUser 响应拼成 Agent 友好格式。

    - 失败或数据空：返回 online=False 降级响应
    - 成功：解 sex/level/status 中文化 + 人话 summary
    """
    if raw["code"] != 200 or not raw.get("data"):
        msg = raw.get("msg", "查询失败")
        return {
            "summary": f"客户机 {client_id} 查询失败：{msg}",
            "client_id": client_id,
            "online": False,
        }

    d = raw["data"]
    gender = GENDER_CN.get(d.get("is_male"), "未知")
    level = LEVEL_CN.get(d.get("account_level", 0), f"等级{d.get('account_level')}")
    status = ONLINE_STATUS_CN.get(d.get("online_status"), "未知")
    name = d.get("real_name", "未知")
    age = d.get("age", 0)
    area = d.get("area_name", "")

    summary_parts = [f"{name}（{gender}，{age}岁）", level]
    if area:
        summary_parts.append(f"在{area}")
    summary_parts.append(f"状态：{status}")

    return {
        "summary": "，".join(summary_parts),
        "client_id": client_id,
        "client_name": d.get("client_name", client_id),
        "online": True,
        "paper_id": d.get("paper_id", ""),
        "real_name": name,
        "gender": gender,
        "age": age,
        "birthday": d.get("birthday", ""),
        "account_level": d.get("account_level", 0),
        "level_name": level,
        "area_name": area,
        "online_status": d.get("online_status"),
        "status_name": status,
    }
