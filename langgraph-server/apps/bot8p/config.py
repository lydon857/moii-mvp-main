"""
8P 店长 Agent -- 专属配置
"""

import os

# 人设
PERSONA_NAME = "八哥"

# 服务端口
SERVER_PORT = int(os.getenv("SERVER_PORT", "8200"))

# Router 意图分类（8P 专属）
INTENT_CATEGORIES = [
    "revenue_query",       # 经营数据（营收/上座率/客流/会员）
    "shift_report",        # 交班报告（生成/查询历史）
    "escalate_manage",     # 升级事件（查看/标记/统计）
    "config_modify",       # 配置修改（价格/区域/时段）-- 需二次确认
    "device_status",       # 设备状态（在线率/离线诊断/巡检）
    "inventory_query",     # 库存/菜单/销量
    "device_operate",      # 网管操作（重启/清理）-- 需二次确认
    "chitchat",            # 闲聊/帮助/使用说明
]

# 危险操作类别（需二次确认）
DANGEROUS_INTENTS = {"config_modify", "device_operate"}
