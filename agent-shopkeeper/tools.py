from __future__ import annotations

"""
店长 Agent 工具集 — 调用下游 Mock API 并聚合数据

每个工具包含:
  - TOOL_DEF: Ollama function calling 格式的工具定义
  - 异步执行函数: 实际调用 API 并返回结果
"""

import logging
from datetime import datetime

import httpx

from config import BILLING_API, MAINTENANCE_API, MENU_API

log = logging.getLogger("tools")

# ── HTTP 客户端 ──────────────────────────────────────

_client: httpx.AsyncClient | None = None


async def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=10, transport=httpx.AsyncHTTPTransport())
    return _client


async def _api_get(url: str) -> dict:
    """统一 GET 请求，带错误处理"""
    client = await get_client()
    resp = await client.get(url)
    resp.raise_for_status()
    return resp.json()


async def _api_post(url: str, json: dict | None = None) -> dict:
    """统一 POST 请求，带错误处理"""
    client = await get_client()
    resp = await client.post(url, json=json or {})
    resp.raise_for_status()
    return resp.json()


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
    """查询营收数据 — 从计费系统获取消费记录并聚合"""
    try:
        # 从计费系统获取多个会员卡的消费记录
        sample_cards = ["CARD001", "CARD002", "CARD003", "CARD004", "CARD005"]
        days = 1 if period in ("today", "yesterday") else 7

        total_amount = 0.0
        internet_fee = 0.0
        food_fee = 0.0
        other_fee = 0.0
        record_count = 0

        for card_id in sample_cards:
            try:
                data = await _api_get(f"{BILLING_API}/api/consume/{card_id}?days={days}&limit=50")
                for record in data.get("records", []):
                    amount = record.get("amount", 0)
                    category = record.get("category", "")
                    total_amount += amount
                    record_count += 1
                    if category == "上网":
                        internet_fee += amount
                    elif category == "餐饮":
                        food_fee += amount
                    else:
                        other_fee += amount
            except Exception as e:
                log.warning(f"获取 {card_id} 消费记录失败: {e}")

        # 获取套餐价格信息作为参考
        try:
            packages = await _api_get(f"{BILLING_API}/api/package/default")
        except Exception:
            packages = {}

        period_labels = {"today": "今日", "yesterday": "昨日", "this_week": "本周"}
        label = period_labels.get(period, period)

        return {
            "period": label,
            "total_revenue": round(total_amount, 2),
            "breakdown": {
                "上网费": round(internet_fee, 2),
                "餐饮": round(food_fee, 2),
                "其他": round(other_fee, 2),
            },
            "record_count": record_count,
            "packages_info": packages.get("summary", ""),
            "summary": f"{label}总营收 ¥{total_amount:.0f}（上网费 ¥{internet_fee:.0f}，餐饮 ¥{food_fee:.0f}，其他 ¥{other_fee:.0f}），共 {record_count} 笔消费",
        }
    except Exception as e:
        return {"error": f"查询营收失败: {e}", "summary": f"查询营收失败: {e}"}


# ══════════════════════════════════════════════════════
# Tool 2: 上座率查询
# ══════════════════════════════════════════════════════

OCCUPANCY_DEF = {
    "type": "function",
    "function": {
        "name": "query_occupancy",
        "description": "查询门店上座率，包括当前实时上座率、各区域在线机器数",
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
    """查询上座率 — 通过查询各机器在线会话来统计"""
    try:
        # 查询一批机器的会话状态来判断上座率
        zones = {
            "普通区": [f"PC{i:03d}" for i in range(1, 61)],
            "电竞区": [f"PC{i:03d}" for i in range(61, 101)],
            "VIP包间": [f"PC{i:03d}" for i in range(101, 121)],
        }

        zone_stats = {}
        total_seats = 0
        total_occupied = 0

        for zone_name, machines in zones.items():
            occupied = 0
            # 抽样查询（每个区查几台代表性机器，按比例推算）
            sample_ids = machines[:5]  # 每区抽样5台
            sample_online = 0
            for mid in sample_ids:
                try:
                    session = await _api_get(f"{BILLING_API}/api/session/{mid}")
                    if session.get("status") == "online":
                        sample_online += 1
                except Exception:
                    pass

            # 按抽样比例推算整个区域
            rate = sample_online / len(sample_ids) if sample_ids else 0
            occupied = round(len(machines) * rate)
            zone_total = len(machines)

            zone_stats[zone_name] = {
                "total": zone_total,
                "occupied": occupied,
                "rate": f"{round(rate * 100)}%",
            }
            total_seats += zone_total
            total_occupied += occupied

        overall_rate = round(total_occupied / total_seats * 100) if total_seats > 0 else 0

        return {
            "time": datetime.now().strftime("%H:%M"),
            "total_seats": total_seats,
            "occupied": total_occupied,
            "available": total_seats - total_occupied,
            "occupancy_rate": f"{overall_rate}%",
            "zones": zone_stats,
            "summary": f"当前上座率 {overall_rate}%（{total_occupied}/{total_seats}），"
                       + "、".join(f"{k} {v['rate']}" for k, v in zone_stats.items()),
        }
    except Exception as e:
        return {"error": f"查询上座率失败: {e}", "summary": f"查询上座率失败: {e}"}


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
    """获取设备状态概况 — 从维护系统批量查询机器状态"""
    try:
        all_machines = [f"PC{i:03d}" for i in range(1, 121)]
        online_list = []
        offline_list = []
        fault_list = []

        # 批量查询机器状态
        for mid in all_machines:
            try:
                info = await _api_get(f"{MAINTENANCE_API}/api/machine/{mid}")
                status = info.get("status", "unknown")
                if status == "online":
                    online_list.append(mid)
                elif status == "fault":
                    fault_list.append({
                        "machine_id": mid,
                        "issue": info.get("summary", "未知故障"),
                        "cpu": info.get("cpu", ""),
                        "memory": info.get("memory", ""),
                        "status": "待处理",
                    })
                else:
                    offline_list.append({
                        "machine_id": mid,
                        "ip": info.get("ip", ""),
                        "status": status,
                    })
            except Exception:
                offline_list.append({"machine_id": mid, "status": "查询失败"})

        total = len(all_machines)
        online = len(online_list)
        offline = len(offline_list)
        fault = len(fault_list)

        if status_filter == "fault":
            return {
                "fault_count": fault,
                "fault_devices": fault_list,
                "summary": f"当前 {fault} 台设备故障" + (f"，最严重：{fault_list[0]['machine_id']} {fault_list[0]['issue']}" if fault_list else ""),
            }
        elif status_filter == "offline":
            return {
                "offline_count": offline,
                "offline_devices": offline_list[:20],
                "summary": f"当前 {offline} 台设备离线",
            }

        return {
            "total": total,
            "online": online,
            "offline": offline,
            "fault": fault,
            "online_rate": f"{round(online / total * 100)}%",
            "fault_devices": fault_list[:5],
            "summary": f"共 {total} 台设备，{online} 台在线（{round(online / total * 100)}%），{fault} 台故障，{offline} 台离线",
        }
    except Exception as e:
        return {"error": f"查询设备状态失败: {e}", "summary": f"查询设备状态失败: {e}"}


# ══════════════════════════════════════════════════════
# Tool 4: 告警信息
# ══════════════════════════════════════════════════════

ALERTS_DEF = {
    "type": "function",
    "function": {
        "name": "get_alerts",
        "description": "获取当前所有待处理的告警信息，包括设备故障、库存预警等",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
}


async def get_alerts() -> dict:
    """获取告警 — 聚合设备故障 + 商品库存等信息"""
    alerts = []

    # 1) 从设备概况获取故障告警
    try:
        devices = await get_device_overview("fault")
        for dev in devices.get("fault_devices", []):
            alerts.append({
                "level": "error",
                "type": "设备故障",
                "message": f"{dev['machine_id']} {dev.get('issue', '异常')}",
                "time": datetime.now().strftime("%H:%M"),
                "action": "建议立即安排维修",
            })
    except Exception as e:
        log.warning(f"获取设备告警失败: {e}")

    # 2) 从菜单系统检查是否有热销商品（作为库存参考）
    try:
        hot = await _api_get(f"{MENU_API}/api/menu/hot/all")
        hot_products = hot.get("products", [])
        if hot_products:
            names = "、".join(p["name"] for p in hot_products[:3])
            alerts.append({
                "level": "info",
                "type": "运营提醒",
                "message": f"当前热销商品：{names}，注意库存备货",
                "time": datetime.now().strftime("%H:%M"),
                "action": "确认库存充足",
            })
    except Exception as e:
        log.warning(f"获取商品信息失败: {e}")

    errors = [a for a in alerts if a["level"] == "error"]
    warnings = [a for a in alerts if a["level"] == "warning"]

    return {
        "total": len(alerts),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "alerts": alerts,
        "summary": f"当前 {len(alerts)} 条告警（{len(errors)} 个紧急、{len(warnings)} 个警告）"
                   + (f"。最紧急：{errors[0]['message']}" if errors else ""),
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
    """获取热销商品排行 — 从菜单API获取商品 + 从计费API获取消费记录统计"""
    try:
        # 1) 获取商品目录
        menu_data = await _api_get(f"{MENU_API}/api/menu/list/all")
        products = {p["name"]: p for p in menu_data.get("products", [])}

        # 2) 从消费记录统计各商品销量
        sales: dict[str, int] = {}
        sample_cards = ["CARD001", "CARD002", "CARD003", "CARD004", "CARD005"]
        days = 1 if period == "today" else 7

        for card_id in sample_cards:
            try:
                data = await _api_get(f"{BILLING_API}/api/consume/{card_id}?days={days}&limit=50")
                for record in data.get("records", []):
                    if record.get("category") == "餐饮":
                        item = record.get("item", "")
                        sales[item] = sales.get(item, 0) + 1
            except Exception:
                pass

        # 3) 构建排行榜
        rankings = []
        for name, qty in sorted(sales.items(), key=lambda x: x[1], reverse=True)[:limit]:
            product = products.get(name, {})
            price = product.get("price", 0)
            rankings.append({
                "rank": len(rankings) + 1,
                "name": name,
                "category": product.get("category", ""),
                "quantity": qty,
                "revenue": round(qty * price, 2),
            })

        # 如果消费记录不够，用热销API补充
        if len(rankings) < limit:
            try:
                hot_data = await _api_get(f"{MENU_API}/api/menu/hot/all")
                for p in hot_data.get("products", []):
                    if p["name"] not in sales and len(rankings) < limit:
                        rankings.append({
                            "rank": len(rankings) + 1,
                            "name": p["name"],
                            "category": p.get("category", ""),
                            "quantity": 0,
                            "revenue": 0,
                            "note": "热门推荐（暂无销量数据）",
                        })
            except Exception:
                pass

        period_label = "今日" if period == "today" else "本周"
        top = rankings[0] if rankings else None
        return {
            "period": period_label,
            "rankings": rankings,
            "summary": (period_label + "热销 TOP" + str(limit) + "：" + "、".join(f"{r['name']}({r['quantity']}份)" for r in rankings)) if rankings else "暂无销售数据",
        }
    except Exception as e:
        return {"error": f"查询热销商品失败: {e}", "summary": f"查询热销商品失败: {e}"}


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
        occupancy = await query_occupancy("now")
        devices = await get_device_overview("all")
        alerts = await get_alerts()
        products = await get_top_products("today", 3)

        report = f"""📊 今日经营日报
━━━━━━━━━━━━━━━━━━━━
💰 营收：¥{revenue.get('total_revenue', 0):,.0f}
  · 上网费 ¥{revenue.get('breakdown', {}).get('上网费', 0):,.0f} / 餐饮 ¥{revenue.get('breakdown', {}).get('餐饮', 0):,.0f}

📈 上座率：{occupancy.get('occupancy_rate', 'N/A')}（{occupancy.get('occupied', 0)}/{occupancy.get('total_seats', 0)}）

🖥️ 设备：{devices.get('online', 0)}/{devices.get('total', 0)} 在线，{devices.get('fault', 0)} 台故障

🏆 热销：{' > '.join(r['name'] for r in products.get('rankings', [])[:3])}

⚠️ 告警：{alerts.get('error_count', 0)} 紧急 / {alerts.get('warning_count', 0)} 警告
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
        occupancy = await query_occupancy("now")

        report = f"""📊 本周经营周报
━━━━━━━━━━━━━━━━━━━━
💰 总营收：¥{revenue.get('total_revenue', 0):,.0f}
  · 上网费 ¥{revenue.get('breakdown', {}).get('上网费', 0):,.0f} / 餐饮 ¥{revenue.get('breakdown', {}).get('餐饮', 0):,.0f}

📈 当前上座率：{occupancy.get('occupancy_rate', 'N/A')}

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
