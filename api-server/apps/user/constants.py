"""8圈客户机用户接口字段中文化"""
from __future__ import annotations


GENDER_CN: dict[int, str] = {0: "女", 1: "男"}


LEVEL_CN: dict[int, str] = {
    0: "临时卡",
    1: "普通会员",
    2: "银卡会员",
    3: "金卡会员",
    4: "钻石会员",
}


ONLINE_STATUS_CN: dict[int, str] = {
    0: "激活",
    1: "上机中",
    2: "挂机中",
}
