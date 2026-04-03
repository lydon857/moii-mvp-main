"""
MOOI MCP Server — 聆思硬件机器人接入网关

传输协议: Streamable HTTP (聆思 LSPlatform 要求)
端口: 8006

将 MOOI 的经营管理能力通过 MCP 协议暴露给外部 Agent，
聆思硬件机器人可通过语音触发调用这些 Tools。
"""

import json
import logging
from datetime import datetime

import httpx
from mcp.server.fastmcp import FastMCP

from config import (
    BILLING_API,
    MAINTENANCE_API,
    MENU_API,
    SHOPKEEPER_API,
    DIFY_API_URL,
    DIFY_API_KEY,
    MCP_HOST,
    MCP_PORT,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
logger = logging.getLogger("mcp-server")

mcp = FastMCP(
    "MOOI",
    instructions="MOOI 电竞馆智能助手 MCP 服务。提供门店经营数据查询、设备管理、商品菜单、对话交互等能力。",
    host=MCP_HOST,
    port=MCP_PORT,
)

# -- HTTP 客户端 --

_client: httpx.AsyncClient | None = None


async def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=15, transport=httpx.AsyncHTTPTransport())
    return _client


async def _api_get(url: str) -> dict:
    client = await get_client()
    resp = await client.get(url)
    resp.raise_for_status()
    return resp.json()


async def _api_post(url: str, json_data: dict | None = None, headers: dict | None = None) -> dict:
    client = await get_client()
    resp = await client.post(url, json=json_data or {}, headers=headers or {})
    resp.raise_for_status()
    return resp.json()


# ══════════════════════════════════════════════════════
# Tool 1: 营收查询
# ══════════════════════════════════════════════════════

@mcp.tool()
async def query_revenue(period: str = "today") -> str:
    """查询门店营收数据。

    Args:
        period: 查询时段 - today(今天), yesterday(昨天), this_week(本周)
    """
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
            logger.warning(f"获取 {card_id} 消费记录失败: {e}")

    period_labels = {"today": "今日", "yesterday": "昨日", "this_week": "本周"}
    label = period_labels.get(period, period)

    return json.dumps({
        "period": label,
        "total_revenue": round(total_amount, 2),
        "breakdown": {
            "上网费": round(internet_fee, 2),
            "餐饮": round(food_fee, 2),
            "其他": round(other_fee, 2),
        },
        "record_count": record_count,
        "summary": f"{label}总营收 ¥{total_amount:.0f}（上网费 ¥{internet_fee:.0f}，餐饮 ¥{food_fee:.0f}），共 {record_count} 笔",
    }, ensure_ascii=False)


# ══════════════════════════════════════════════════════
# Tool 2: 上座率查询
# ══════════════════════════════════════════════════════

@mcp.tool()
async def query_occupancy(time_range: str = "now") -> str:
    """查询门店上座率，包括各区域实时在座情况。

    Args:
        time_range: 查询范围 - now(当前实时), today(今日趋势), this_week(本周趋势)
    """
    zones = {
        "普通区": [f"PC{i:03d}" for i in range(1, 61)],
        "电竞区": [f"PC{i:03d}" for i in range(61, 101)],
        "VIP包间": [f"PC{i:03d}" for i in range(101, 121)],
    }

    zone_stats = {}
    total_seats = 0
    total_occupied = 0

    for zone_name, machines in zones.items():
        sample_ids = machines[:5]
        sample_online = 0
        for mid in sample_ids:
            try:
                session = await _api_get(f"{BILLING_API}/api/session/{mid}")
                if session.get("status") == "online":
                    sample_online += 1
            except Exception:
                pass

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

    return json.dumps({
        "time": datetime.now().strftime("%H:%M"),
        "total_seats": total_seats,
        "occupied": total_occupied,
        "available": total_seats - total_occupied,
        "occupancy_rate": f"{overall_rate}%",
        "zones": zone_stats,
        "summary": f"当前上座率 {overall_rate}%（{total_occupied}/{total_seats}），"
                   + "、".join(f"{k} {v['rate']}" for k, v in zone_stats.items()),
    }, ensure_ascii=False)


# ══════════════════════════════════════════════════════
# Tool 3: 设备状态
# ══════════════════════════════════════════════════════

@mcp.tool()
async def get_device_overview(status_filter: str = "all") -> str:
    """查看门店电脑设备运行状态，包括在线/离线/故障数量。

    Args:
        status_filter: 筛选 - all(全部概况), fault(仅故障设备), offline(仅离线设备)
    """
    all_machines = [f"PC{i:03d}" for i in range(1, 121)]
    online_list = []
    offline_list = []
    fault_list = []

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
                })
            else:
                offline_list.append({"machine_id": mid, "status": status})
        except Exception:
            offline_list.append({"machine_id": mid, "status": "查询失败"})

    total = len(all_machines)
    online = len(online_list)
    offline = len(offline_list)
    fault = len(fault_list)

    if status_filter == "fault":
        return json.dumps({
            "fault_count": fault,
            "fault_devices": fault_list,
            "summary": f"当前 {fault} 台设备故障",
        }, ensure_ascii=False)
    elif status_filter == "offline":
        return json.dumps({
            "offline_count": offline,
            "offline_devices": offline_list[:20],
            "summary": f"当前 {offline} 台设备离线",
        }, ensure_ascii=False)

    return json.dumps({
        "total": total,
        "online": online,
        "offline": offline,
        "fault": fault,
        "online_rate": f"{round(online / total * 100)}%",
        "fault_devices": fault_list[:5],
        "summary": f"共 {total} 台，{online} 在线（{round(online / total * 100)}%），{fault} 故障，{offline} 离线",
    }, ensure_ascii=False)


# ══════════════════════════════════════════════════════
# Tool 4: 告警信息
# ══════════════════════════════════════════════════════

@mcp.tool()
async def get_alerts() -> str:
    """获取当前所有待处理告警，包括设备故障、库存预警等。"""
    alerts = []

    # 设备故障告警
    try:
        all_machines = [f"PC{i:03d}" for i in range(1, 121)]
        for mid in all_machines:
            try:
                info = await _api_get(f"{MAINTENANCE_API}/api/machine/{mid}")
                if info.get("status") == "fault":
                    alerts.append({
                        "level": "error",
                        "type": "设备故障",
                        "message": f"{mid} {info.get('summary', '异常')}",
                        "action": "建议立即安排维修",
                    })
            except Exception:
                pass
    except Exception as e:
        logger.warning(f"获取设备告警失败: {e}")

    # 热销商品提醒
    try:
        hot = await _api_get(f"{MENU_API}/api/menu/hot/all")
        hot_products = hot.get("products", [])
        if hot_products:
            names = "、".join(p["name"] for p in hot_products[:3])
            alerts.append({
                "level": "info",
                "type": "运营提醒",
                "message": f"热销商品：{names}，注意库存备货",
                "action": "确认库存充足",
            })
    except Exception as e:
        logger.warning(f"获取商品信息失败: {e}")

    errors = [a for a in alerts if a["level"] == "error"]
    warnings = [a for a in alerts if a["level"] == "warning"]

    return json.dumps({
        "total": len(alerts),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "alerts": alerts,
        "summary": f"当前 {len(alerts)} 条告警（{len(errors)} 紧急）"
                   + (f"，最紧急：{errors[0]['message']}" if errors else ""),
    }, ensure_ascii=False)


# ══════════════════════════════════════════════════════
# Tool 5: 热销商品排行
# ══════════════════════════════════════════════════════

@mcp.tool()
async def get_top_products(period: str = "today", limit: int = 5) -> str:
    """查询热销商品排行榜。

    Args:
        period: 统计周期 - today(今日), this_week(本周)
        limit: 返回前几名，默认5
    """
    menu_data = await _api_get(f"{MENU_API}/api/menu/list/all")
    products = {p["name"]: p for p in menu_data.get("products", [])}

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

    rankings = []
    for name, qty in sorted(sales.items(), key=lambda x: x[1], reverse=True)[:limit]:
        product = products.get(name, {})
        price = product.get("price", 0)
        rankings.append({
            "rank": len(rankings) + 1,
            "name": name,
            "quantity": qty,
            "revenue": round(qty * price, 2),
        })

    if len(rankings) < limit:
        try:
            hot_data = await _api_get(f"{MENU_API}/api/menu/hot/all")
            for p in hot_data.get("products", []):
                if p["name"] not in sales and len(rankings) < limit:
                    rankings.append({
                        "rank": len(rankings) + 1,
                        "name": p["name"],
                        "quantity": 0,
                        "note": "热门推荐",
                    })
        except Exception:
            pass

    period_label = "今日" if period == "today" else "本周"
    return json.dumps({
        "period": period_label,
        "rankings": rankings,
        "summary": (period_label + " TOP" + str(limit) + "：" +
                    "、".join(f"{r['name']}({r['quantity']}份)" for r in rankings)) if rankings else "暂无销售数据",
    }, ensure_ascii=False)


# ══════════════════════════════════════════════════════
# Tool 6: 经营简报
# ══════════════════════════════════════════════════════

@mcp.tool()
async def generate_report(report_type: str = "daily") -> str:
    """生成门店经营简报，汇总营收、上座率、设备、商品等关键指标。

    Args:
        report_type: 报告类型 - daily(日报), weekly(周报)
    """
    revenue_data = json.loads(await query_revenue("today" if report_type == "daily" else "this_week"))
    occupancy_data = json.loads(await query_occupancy("now"))

    if report_type == "daily":
        devices_data = json.loads(await get_device_overview("all"))
        alerts_data = json.loads(await get_alerts())
        products_data = json.loads(await get_top_products("today", 3))

        report = (
            f"今日经营日报\n"
            f"营收：¥{revenue_data.get('total_revenue', 0):,.0f}\n"
            f"  上网费 ¥{revenue_data.get('breakdown', {}).get('上网费', 0):,.0f} / "
            f"餐饮 ¥{revenue_data.get('breakdown', {}).get('餐饮', 0):,.0f}\n"
            f"上座率：{occupancy_data.get('occupancy_rate', 'N/A')}\n"
            f"设备：{devices_data.get('online', 0)}/{devices_data.get('total', 0)} 在线，"
            f"{devices_data.get('fault', 0)} 台故障\n"
            f"热销：{'、'.join(r['name'] for r in products_data.get('rankings', [])[:3])}\n"
            f"告警：{alerts_data.get('error_count', 0)} 紧急 / {alerts_data.get('warning_count', 0)} 警告"
        )
    else:
        report = (
            f"本周经营周报\n"
            f"总营收：¥{revenue_data.get('total_revenue', 0):,.0f}\n"
            f"  上网费 ¥{revenue_data.get('breakdown', {}).get('上网费', 0):,.0f} / "
            f"餐饮 ¥{revenue_data.get('breakdown', {}).get('餐饮', 0):,.0f}\n"
            f"当前上座率：{occupancy_data.get('occupancy_rate', 'N/A')}"
        )

    return json.dumps({
        "type": "日报" if report_type == "daily" else "周报",
        "report": report,
        "summary": report,
    }, ensure_ascii=False)


# ══════════════════════════════════════════════════════
# Tool 7: 用户余额查询
# ══════════════════════════════════════════════════════

@mcp.tool()
async def query_balance(card_id: str) -> str:
    """查询用户会员卡余额和基本信息。

    Args:
        card_id: 会员卡号，如 CARD001
    """
    data = await _api_get(f"{BILLING_API}/api/balance/{card_id}")
    return json.dumps(data, ensure_ascii=False)


# ══════════════════════════════════════════════════════
# Tool 8: 菜单查询
# ══════════════════════════════════════════════════════

@mcp.tool()
async def get_menu(category: str = "all") -> str:
    """查询门店商品菜单，支持按分类筛选。

    Args:
        category: 商品分类 - all(全部), 饮品, 小食, 泡面, 套餐 等
    """
    data = await _api_get(f"{MENU_API}/api/menu/list/{category}")
    products = data.get("products", [])
    summary_items = [f"{p['name']} ¥{p.get('price', '?')}" for p in products[:10]]
    return json.dumps({
        "category": category,
        "count": len(products),
        "products": products,
        "summary": f"共 {len(products)} 款商品：" + "、".join(summary_items),
    }, ensure_ascii=False)


# ══════════════════════════════════════════════════════
# Tool 9: 智能对话（Dify）
# ══════════════════════════════════════════════════════

@mcp.tool()
async def chat(message: str, conversation_id: str = "") -> str:
    """与 MOOI AI 助手对话，可处理复杂问题和闲聊。

    Args:
        message: 用户消息
        conversation_id: 对话ID（留空则新建对话）
    """
    if not DIFY_API_KEY:
        return json.dumps({"error": "Dify API Key 未配置"}, ensure_ascii=False)

    payload = {
        "inputs": {},
        "query": message,
        "response_mode": "blocking",
        "user": "listenai-robot",
    }
    if conversation_id:
        payload["conversation_id"] = conversation_id

    data = await _api_post(
        f"{DIFY_API_URL}/chat-messages",
        json_data=payload,
        headers={"Authorization": f"Bearer {DIFY_API_KEY}"},
    )

    return json.dumps({
        "answer": data.get("answer", ""),
        "conversation_id": data.get("conversation_id", ""),
    }, ensure_ascii=False)


# ══════════════════════════════════════════════════════
# 启动入口
# ══════════════════════════════════════════════════════

if __name__ == "__main__":
    logger.info(f"MOOI MCP Server starting on {MCP_HOST}:{MCP_PORT}")
    mcp.run(transport="streamable-http")
