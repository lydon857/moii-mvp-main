"""
8P 店长 Agent -- 专属配置
"""

import os

PERSONA_NAME = "八哥"

SERVER_PORT = int(os.getenv("SERVER_PORT", "8200"))

# 意图分类（按规划 §6.3，命名后缀区分类型：_report/_query/_modify/faq/chitchat）
# 这里的名字同时也是 skills/ 下的目录名，engine.skill_loader 直接按名匹配。
INTENT_CATEGORIES = [
    "shift_report",     # 当班概况（交班汇总）
    "revenue_query",    # 营收报表（日/周/月）
    "member_query",     # 会员统计（等级分布/充值排行）
    "inventory_query",  # 商品 / 库存 / 规格
    "order_query",      # 订单查询（P1）
    "insight_query",    # 经营洞察（P1）
    "faq",              # 业务规则问答（P1）
    "config_modify",    # 配置修改（P2，blocked）— 需二次确认
    "chitchat",         # 闲聊兜底
]

# 危险意图：触发二次确认链路（confirm_token + audit）
DANGEROUS_INTENTS = {"config_modify"}

# ── Router 配置（bot8p 专属，在 main.py lifespan 注册到引擎）──

BOT8P_SEED_KEYWORDS: list[tuple[str, list[str]]] = [
    ("shift_report", [
        "当班总结", "交班", "交班汇报", "班次汇总", "当班数据",
        "今天上午卖", "今天下午卖", "本班", "开班以来", "班上情况",
    ]),
    ("revenue_query", [
        "营收", "收入多少", "营业额", "销售额", "经营报表",
        "今天收入", "昨天收入", "本周收入", "本月收入",
        "上周对比", "上月对比", "周报", "月报", "日报",
    ]),
    ("member_query", [
        "会员统计", "会员分布", "会员等级", "充值排行", "充值排名",
        "充值top", "充值 top", "黄金会员", "白银会员", "钻石会员",
        "沉睡用户", "会员有多少", "会员人数",
    ]),
    ("inventory_query", [
        "库存", "还有多少", "有货吗", "套餐列表", "商品列表",
        "当前套餐", "有哪些商品", "商品查询", "可乐还有", "存货",
    ]),
    ("order_query", [
        "最近订单", "订单流水", "订单详情", "订单号", "查订单",
        "试算", "合计多少", "未完成订单", "异常订单",
    ]),
    ("insight_query", [
        "环比", "同比", "对比", "vs", "趋势", "渠道占比",
        "三方占比", "现金占比", "品类贡献", "时段对比", "分时段",
    ]),
    ("faq", [
        "团购怎么", "怎么核销", "会员升级规则", "故障排查",
        "操作指南", "怎么开班", "怎么充值", "扣费规则", "时段计费",
    ]),
    ("config_modify", [
        "改价", "改成", "调整为", "改单价", "下架", "上架",
        "改阈值", "改时段", "改区域单价", "改会员",
    ]),
    ("chitchat", ["闲聊", "没什么事", "你能干啥", "你都会啥"]),
]

BOT8P_ROUTER_SYSTEM_HEADER = (
    "你是八哥，店长 AI 助手的意图分类器。"
    "服务对象是店长（不是顾客），意图都围绕经营管理。"
    "完整意图说明见 apps/bot8p/prompts/router.md。"
)
