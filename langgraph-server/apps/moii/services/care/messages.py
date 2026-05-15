"""care_simple 提醒文案模板。

风格沿用现有 PERSONA "小墨"（口语化、贴心、不催）。
- 余额过低 + 无套餐：fallback 引导去前台
- 单档推荐：余额提醒 + 套餐 + 理由
- 双档推荐：余额提醒 + 主推 + 备选
"""

from __future__ import annotations


def _fmt_balance(balance: float) -> str:
    """余额格式化：整数显整数，否则保留 1 位小数。"""
    if abs(balance - round(balance)) < 0.05:
        return f"{int(round(balance))}"
    return f"{balance:.1f}"


def build_text(balance: float, packages: list[dict]) -> str:
    """拼提醒文案；packages 为空时 fallback 引导前台。"""
    bal = _fmt_balance(balance)

    if not packages:
        return f"余额{bal}元了，快没钱啦，要不要去前台问下套餐？"

    if len(packages) == 1:
        p = packages[0]
        return (
            f"余额{bal}元啦，快没钱啦～要不要充点？"
            f"{p['name']}（{p['reason']}），挺划算的。"
        )

    p1, p2 = packages[0], packages[1]
    return (
        f"余额{bal}元啦，快没钱啦～要不要充点？"
        f"{p1['name']}（{p1['reason']}），"
        f"也可以{p2['name']}（{p2['reason']}）。"
    )
