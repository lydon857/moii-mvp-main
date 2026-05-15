"""care 模块内部共享辅助。

抽离自 handler.py / notification.py，避免双源漂移。
"""

from __future__ import annotations


def extract_data(result: dict) -> dict:
    """从 execute_tool 的 wrapper 里取 data。

    上游 billing.* 工具有两类返回：
      - 平：{"success": True, "data": {"total_balance": 12.0, ...}}
        → 返 data 本身（含字段），调用方直接 data.get("total_balance")
      - 嵌套：{"success": True, "data": {"data": [...records]}}
        → 返外层 data（保留 data 子字段），调用方按需 data.get("data") 取内层

    NOTE：这种"嵌套返外层、平的返本层"的双行为是为了兼容上游契约差异，
    上游契约变化（例如 billing.balance 改成嵌套）时本函数会 silent fail，
    需配合 fetch_balance 等的 fallback 路径。

    失败 / 类型不符返 {}。
    """
    if not isinstance(result, dict) or not result.get("success"):
        return {}
    data = result.get("data") or {}
    if isinstance(data, dict) and "data" in data and isinstance(data["data"], (dict, list)):
        return data
    return data
