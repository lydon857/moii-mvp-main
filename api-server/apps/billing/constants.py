"""8圈计费接口的映射常量 — busi_type / account_type 中文化"""
from __future__ import annotations


BUSI_TYPE_CN: dict[int, str] = {
    1: "上机扣费",
    2: "商品消费",
    3: "套餐购买",
    6: "充值",
    7: "退款",
}


ACCOUNT_TYPE_CN: dict[int, str] = {
    0: "现金",
    1: "赠送",
    2: "网费",
}
