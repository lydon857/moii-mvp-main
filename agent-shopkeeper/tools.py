"""
店长 Agent 工具集 — 调用下游 Mock API 并聚合数据

每个工具包含:
  - TOOL_DEF: Ollama function calling 格式的工具定义
  - 异步执行函数: 实际调用 API 并返回结果
"""

import random
from datetime import datetime, timedelta

import httpx

from config import BILLING_API, MAINTENANCE_API, MENU_API, MEMORY_API

# ── HTTP 客户端 ──────────────────────────────────────

_client: httpx.AsyncClient | None = None


async def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=10, transport=httpx.AsyncHTTPTransport())
    return _client


# ══════════════════════════════════════════════════════
# Tool 1: 营收查询
# ══════════════════════════════════════════════════════

REVENUE_DEF = {
    "type": "function",
    "function": {
        "name": "query_revenue",
        "description": "查询门店营收数据，支持今日、昨日、本周的营收统计和对比",
        "parameters": {
            "type": "object",
            "properties": {
                "period": {
                    "type": "string",
                    "enum": ["today", "yesterday", "this_week"],
                    "description": "查询时段：today=今天, yesterday=昨天, this_week=本周",
                },
            },
            "required": ["period"],
        },
    },
}


async def query_revenue(period: str = "today") -> dict:
    """查询营收数据（MVP 返回模拟聚合数据，后续对接真实计费系统）"""
    now = datetime.now()
    hour = now.hour

    if period == "today":
        # 基于当前时间模拟实时营收
        base = 180 * min(hour, 18)  # 约180元/小时
        internet_fee = round(base * 0.65 + random.uniform(-200, 200))
        food_fee = round(base * 0.30 + random.uniform(-100, 100))
        other_fee = round(base * 0.05 + random.uniform(-20, 20))
        total = internet_fee + food_fee + other_fee
        return {
            "period": "今日",
            "total_revenue": total,
            "breakdown": {
                "上网费": internet_fee,
                "餐饮": food_fee,
                "其他": other_fee,
            },
            "vs_yesterday": "+12.5%",
            "peak_hour": "14:00-16:00",
            "summary": f"今日截至{hour}时，总营收 ¥{total}（上网费 ¥{internet_fee}，餐饮 ¥{food_fee}，其他 ¥{other_fee}），较昨日同期 +12.5%",
        }

    elif period == "yesterday":
        return {
            "period": "昨日",
            "total_revenue": 8650,
            "breakdown": {"上网费": 5500, "餐饮": 2700, "其他": 450},
            "vs_last_week": "+8.3%",
            "peak_hour": "19:00-22:00",
            "summary": "昨日总营收 ¥8,650（上网费 ¥5,500，餐饮 ¥2,700，其他 ¥450），较上周同日 +8.3%",
        }

    else:  # this_week
        return {
            "period": "本周",
            "total_revenue": 52800,
            "daily_avg": 7543,
            "breakdown": {"上网费": 34320, "餐饮": 15840, "其他": 2640},
            "vs_last_week": "+5.2%",
            "best_day": "周六（¥12,300）",
            "summary": "本周总营收 ¥52,800，日均 ¥7,543，较上周 +5.2%。最佳单日：周六 ¥12,300",
        }


# ══════════════════════════════════════════════════════
# Tool 2: 上座率查询
# ══════════════════════════════════════════════════════

OCCUPANCY_DEF = {
    "type": "function",
    "function": {
        "name": "query_occupancy",
        "description": "查询门店上座率，包括当前实时上座率、今日趋势、各区域分布",
        "parameters": {
            "type": "object",
            "properties": {
                "time_range": {
                    "type": "string",
                    "enum": ["now", "today", "this_week"],
                    "description": "查询范围：now=当前实时, today=今日趋势, this_week=本周趋势",
                },
            },
            "required": ["time_range"],
        },
    },
}


async def query_occupancy(time_range: str = "now") -> dict:
    """查询上座率数据"""
    now = datetime.now()
    hour = now.hour

    if time_range == "now":
        # 基于时段模拟实时上座率
        if 0 <= hour < 8:
            rate = random.randint(15, 30)
        elif 8 <= hour < 12:
            rate = random.randint(30, 50)
        elif 12 <= hour < 18:
            rate = random.randint(55, 80)
        elif 18 <= hour < 22:
            rate = random.randint(70, 95)
        else:
            rate = random.randint(40, 60)

        total_seats = 120
        occupied = round(total_seats * rate / 100)
        return {
            "time": now.strftime("%H:%M"),
            "total_seats": total_seats,
            "occupied": occupied,
            "available": total_seats - occupied,
            "occupancy_rate": f"{rate}%",
            "zones": {
                "普通区": {"total": 60, "occupied": round(60 * rate / 100 * 0.9), "rate": f"{round(rate * 0.9)}%"},
                "电竞区": {"total": 40, "occupied": round(40 * rate / 100 * 1.1), "rate": f"{min(round(rate * 1.1), 100)}%"},
                "VIP包间": {"total": 20, "occupied": round(20 * rate / 100 * 0.7), "rate": f"{round(rate * 0.7)}%"},
            },
            "summary": f"当前上座率 {rate}%（{occupied}/{total_seats}），电竞区最火，VIP 包间有空位",
        }

    elif time_range == "today":
        hourly = []
        for h in range(24):
            if h < 8:
                r = random.randint(15, 30)
            elif h < 12:
                r = random.randint(30, 55)
            elif h < 18:
                r = random.randint(55, 80)
            elif h < 22:
                r = random.randint(70, 95)
            else:
                r = random.randint(35, 55)
            hourly.append({"hour": f"{h:02d}:00", "rate": r})

        avg = round(sum(h["rate"] for h in hourly[:hour+1]) / max(hour+1, 1))
        peak = max(hourly[:hour+1], key=lambda x: x["rate"]) if hour > 0 else hourly[0]
        return {
            "date": now.strftime("%Y-%m-%d"),
            "avg_rate": f"{avg}%",
            "peak_hour": peak["hour"],
            "peak_rate": f"{peak['rate']}%",
            "hourly_data": hourly[:hour+1],
            "summary": f"今日平均上座率 {avg}%，高峰在 {peak['hour']}（{peak['rate']}%）",
        }

    else:  # this_week
        days = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        weekly = [{"day": d, "avg_rate": random.randint(40, 55) if i < 5 else random.randint(65, 85)} for i, d in enumerate(days)]
        avg = round(sum(d["avg_rate"] for d in weekly) / 7)
        best = max(weekly, key=lambda x: x["avg_rate"])
        return {
            "week_avg": f"{avg}%",
            "best_day": f"{best['day']}（{best['avg_rate']}%）",
            "daily_data": weekly,
            "summary": f"本周平均上座率 {avg}%，{best['day']}最高（{best['avg_rate']}%），工作日偏低",
        }


# ══════════════════════════════════════════════════════
# Tool 3: 设备概况
# ══════════════════════════════════════════════════════

DEVICE_DEF = {
    "type": "function",
    "function": {
        "name": "get_device_overview",
        "description": "查看门店所有电脑设备的运行状态概况，包括在线/离线/故障数量和故障详情",
        "parameters": {
            "type": "object",
            "properties": {
                "status_filter": {
                    "type": "string",
                    "enum": ["all", "fault", "offline"],
                    "description": "筛选：all=全部概况, fault=仅故障设备, offline=仅离线设备",
                },
            },
            "required": [],
        },
    },
}


async def get_device_overview(status_filter: str = "all") -> dict:
    """获取设备状态概况"""
    total = 120
    online = 98
    offline = 15
    fault = 7

    fault_list = [
        {"machine_id": "PC023", "issue": "蓝屏死机", "reported_at": "10:30", "status": "维修中"},
        {"machine_id": "PC067", "issue": "网络断连", "reported_at": "11:15", "status": "待处理"},
        {"machine_id": "PC089", "issue": "显示器无信号", "reported_at": "13:20", "status": "待处理"},
        {"machine_id": "PC045", "issue": "键盘故障", "reported_at": "14:00", "status": "已派单"},
        {"machine_id": "PC102", "issue": "鼠标不灵", "reported_at": "14:45", "status": "已派单"},
        {"machine_id": "PC011", "issue": "开机无反应", "reported_at": "09:00", "status": "维修中"},
        {"machine_id": "PC078", "issue": "声卡异常", "reported_at": "15:30", "status": "待处理"},
    ]

    offline_list = [
        {"machine_id": f"PC{i:03d}", "last_online": f"{random.randint(1, 7)}天前", "reason": random.choice(["计划停机", "硬件更换", "未知"])}
        for i in [5, 18, 29, 33, 41, 56, 64, 77, 85, 91, 99, 103, 110, 115, 118]
    ]

    if status_filter == "fault":
        pending = [f for f in fault_list if f["status"] == "待处理"]
        return {
            "fault_count": fault,
            "pending_count": len(pending),
            "fault_devices": fault_list,
            "summary": f"当前 {fault} 台设备故障，其中 {len(pending)} 台待处理。最严重：{fault_list[0]['machine_id']} {fault_list[0]['issue']}",
        }

    elif status_filter == "offline":
        return {
            "offline_count": offline,
            "offline_devices": offline_list,
            "summary": f"当前 {offline} 台设备离线",
        }

    return {
        "total": total,
        "online": online,
        "offline": offline,
        "fault": fault,
        "online_rate": f"{round(online / total * 100)}%",
        "fault_devices": fault_list[:3],
        "summary": f"共 {total} 台设备，{online} 台在线（{round(online / total * 100)}%），{fault} 台故障，{offline} 台离线。待处理故障：{', '.join(f['machine_id'] for f in fault_list if f['status'] == '待处理')}",
    }


# ══════════════════════════════════════════════════════
# Tool 4: 告警信息
# ══════════════════════════════════════════════════════

ALERTS_DEF = {
    "type": "function",
    "function": {
        "name": "get_alerts",
        "description": "获取当前所有待处理的告警信息，包括设备故障、服务异常、库存预警等",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
}


async def get_alerts() -> dict:
    """获取当前活跃告警"""
    now = datetime.now()
    alerts = [
        {
            "level": "error",
            "type": "设备故障",
            "message": "PC023 蓝屏死机，已持续 2 小时",
            "time": (now - timedelta(hours=2)).strftime("%H:%M"),
            "action": "建议立即安排维修",
        },
        {
            "level": "error",
            "type": "设备故障",
            "message": "PC067 网络断连",
            "time": (now - timedelta(hours=1)).strftime("%H:%M"),
            "action": "检查网线和交换机",
        },
        {
            "level": "warning",
            "type": "库存预警",
            "message": "可乐库存仅剩 5 瓶，预计今晚售罄",
            "time": (now - timedelta(minutes=30)).strftime("%H:%M"),
            "action": "建议紧急补货",
        },
        {
            "level": "warning",
            "type": "服务异常",
            "message": "Ollama 推理延迟升高至 3.2s（阈值 3s）",
            "time": (now - timedelta(minutes=15)).strftime("%H:%M"),
            "action": "观察中，若持续升高考虑切换云端",
        },
        {
            "level": "info",
            "type": "运营提醒",
            "message": "今日为周五，预计晚间上座率将超 90%",
            "time": now.strftime("%H:%M"),
            "action": "提前检查设备，确保全部就绪",
        },
    ]

    errors = [a for a in alerts if a["level"] == "error"]
    warnings = [a for a in alerts if a["level"] == "warning"]

    return {
        "total": len(alerts),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "alerts": alerts,
        "summary": f"当前 {len(alerts)} 条告警（{len(errors)} 个紧急、{len(warnings)} 个警告）。最紧急：{errors[0]['message'] if errors else '无'}",
    }


# ══════════════════════════════════════════════════════
# Tool 5: 热销商品排行
# ══════════════════════════════════════════════════════

TOP_PRODUCTS_DEF = {
    "type": "function",
    "function": {
        "name": "get_top_products",
        "description": "查询热销商品排行榜，包括销量、营收和趋势",
        "parameters": {
            "type": "object",
            "properties": {
                "period": {
                    "type": "string",
                    "enum": ["today", "this_week"],
                    "description": "统计周期：today=今日, this_week=本周",
                },
                "limit": {
                    "type": "integer",
                    "description": "返回前几名，默认 5",
                },
            },
            "required": [],
        },
    },
}


async def get_top_products(period: str = "today", limit: int = 5) -> dict:
    """获取热销商品排行"""
    # 先从 menu API 拉商品列表
    client = await get_client()
    try:
        resp = await client.get(f"{MENU_API}/api/menu/list/all")
        products = resp.json().get("products", [])
    except Exception:
        products = [
            {"name": "可乐", "price": 6.0, "category": "饮料"},
            {"name": "泡面", "price": 8.0, "category": "食品"},
            {"name": "红牛", "price": 10.0, "category": "饮料"},
            {"name": "薯片", "price": 8.0, "category": "零食"},
            {"name": "雪碧", "price": 6.0, "category": "饮料"},
        ]

    # 模拟销量数据
    multiplier = 1 if period == "today" else 7
    rankings = []
    for i, p in enumerate(products[:limit]):
        qty = round((50 - i * 8) * multiplier + random.randint(-5, 5))
        revenue = round(qty * p["price"])
        rankings.append({
            "rank": i + 1,
            "name": p["name"],
            "category": p.get("category", ""),
            "quantity": qty,
            "revenue": revenue,
        })

    rankings.sort(key=lambda x: x["quantity"], reverse=True)
    for i, r in enumerate(rankings):
        r["rank"] = i + 1

    period_label = "今日" if period == "today" else "本周"
    top = rankings[0] if rankings else None
    return {
        "period": period_label,
        "rankings": rankings,
        "summary": f"{period_label}热销 TOP{limit}：{'、'.join(f'{r['name']}({r['quantity']}份)' for r in rankings)}。冠军：{top['name']}，卖了 {top['quantity']} 份" if top else "暂无销售数据",
    }


# ══════════════════════════════════════════════════════
# Tool 6: 经营简报
# ══════════════════════════════════════════════════════

REPORT_DEF = {
    "type": "function",
    "function": {
        "name": "generate_report",
        "description": "生成门店经营简报，汇总营收、上座率、设备、商品等关键指标",
        "parameters": {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "enum": ["daily", "weekly"],
                    "description": "报告类型：daily=日报, weekly=周报",
                },
            },
            "required": [],
        },
    },
}


async def generate_report(type: str = "daily") -> dict:
    """生成经营简报 — 聚合调用其他工具"""
    if type == "daily":
        revenue = await query_revenue("today")
        occupancy = await query_occupancy("today")
        devices = await get_device_overview("all")
        alerts = await get_alerts()
        products = await get_top_products("today", 3)

        report = f"""📊 今日经营日报
━━━━━━━━━━━━━━━━━━━━
💰 营收：¥{revenue['total_revenue']:,}（{revenue['vs_yesterday']} vs 昨日）
  · 上网费 ¥{revenue['breakdown']['上网费']:,} / 餐饮 ¥{revenue['breakdown']['餐饮']:,}

📈 上座率：平均 {occupancy['avg_rate']}，高峰 {occupancy['peak_hour']}（{occupancy['peak_rate']}）

🖥️ 设备：{devices['online']}/{devices['total']} 在线，{devices['fault']} 台故障

🏆 热销：{' > '.join(r['name'] for r in products['rankings'][:3])}

⚠️ 告警：{alerts['error_count']} 紧急 / {alerts['warning_count']} 警告
━━━━━━━━━━━━━━━━━━━━"""

        return {
            "type": "日报",
            "report": report,
            "data": {
                "revenue": revenue,
                "occupancy": occupancy,
                "devices": devices,
                "alerts": alerts,
                "top_products": products,
            },
            "summary": report,
        }
    else:
        revenue = await query_revenue("this_week")
        occupancy = await query_occupancy("this_week")

        report = f"""📊 本周经营周报
━━━━━━━━━━━━━━━━━━━━
💰 总营收：¥{revenue['total_revenue']:,}（日均 ¥{revenue['daily_avg']:,}，{revenue['vs_last_week']} vs 上周）
  · 最佳单日：{revenue['best_day']}

📈 平均上座率：{occupancy['week_avg']}
  · 最佳日：{occupancy['best_day']}
  · 工作日 vs 周末差异明显，建议工作日增加促销活动

💡 建议：
  1. 周末高峰时段可考虑溢价
  2. 工作日下午时段可推学生优惠
  3. 关注设备故障率，及时维护
━━━━━━━━━━━━━━━━━━━━"""

        return {
            "type": "周报",
            "report": report,
            "data": {"revenue": revenue, "occupancy": occupancy},
            "summary": report,
        }


# ══════════════════════════════════════════════════════
# 工具注册表
# ══════════════════════════════════════════════════════

# Ollama tools 参数（传给 LLM）
TOOL_DEFS = [
    REVENUE_DEF,
    OCCUPANCY_DEF,
    DEVICE_DEF,
    ALERTS_DEF,
    TOP_PRODUCTS_DEF,
    REPORT_DEF,
]

# 名称 → 执行函数映射
TOOL_EXECUTORS = {
    "query_revenue": query_revenue,
    "query_occupancy": query_occupancy,
    "get_device_overview": get_device_overview,
    "get_alerts": get_alerts,
    "get_top_products": get_top_products,
    "generate_report": generate_report,
}
