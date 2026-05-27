/**
 * Widget 分发器 — 根据 message 的 intent + tool_calls.data 渲染对应组件。
 *
 * 关键约定：每个 widget 直接读 ToolCallRecord.data（上游 {code,msg,data} 中的 data 部分）。
 * 后端协议已升级（main.py L338/L405）保证 tool_call_result 事件携带 data 字段。
 */

import type { ChatMessage, ToolCallRecord } from '@/store/chat'
import type { ToolName } from '@/types/api'
import { ShiftWidget } from './ShiftWidget'
import { OverviewWidget } from './OverviewWidget'
import { RevenueWidget } from './RevenueWidget'
import { MemberLevelsWidget } from './MemberLevelsWidget'
import { RechargeRankWidget } from './RechargeRankWidget'
import { OrderListWidget } from './OrderListWidget'
import {
  GoodsCategoriesWidget,
  GoodsListWidget,
  GoodsStockWidget,
} from './InventoryWidget'
import { KnowledgeWidget } from './KnowledgeWidget'

function findCall(msg: ChatMessage, tool: ToolName): ToolCallRecord | undefined {
  return msg.toolCalls.find((c) => c.tool === tool && c.success !== false)
}

/**
 * 兼容性脱信封：
 * - graph 路径已经剥过一层，data 直接是业务对象
 * - fast_path 路径未剥，data = {code, msg, data: 业务对象}
 * 统一往里钻到第一个不像信封的对象为止。
 */
function unwrap(raw: unknown): unknown {
  if (
    raw !== null &&
    typeof raw === 'object' &&
    'code' in (raw as Record<string, unknown>) &&
    'data' in (raw as Record<string, unknown>) &&
    typeof (raw as { code: unknown }).code === 'number'
  ) {
    return unwrap((raw as { data: unknown }).data)
  }
  return raw
}

function callData(msg: ChatMessage, tool: ToolName): unknown {
  const c = findCall(msg, tool)
  return c ? unwrap(c.data) : undefined
}

export function renderWidget(msg: ChatMessage): React.ReactNode {
  if (!msg.toolCalls.length) return null
  const widgets: React.ReactNode[] = []

  // 当班
  const shift = callData(msg, 'manager.shift')
  if (shift) widgets.push(<ShiftWidget key="shift" data={shift as never} />)

  // 概览
  const overview = callData(msg, 'manager.overview')
  if (overview) widgets.push(<OverviewWidget key="overview" data={overview as never} />)

  // 营收
  const revenue = callData(msg, 'manager.revenue')
  if (revenue) widgets.push(<RevenueWidget key="revenue" data={revenue as never} />)

  // 会员等级
  const memberLevels = callData(msg, 'manager.member_levels')
  if (memberLevels) widgets.push(<MemberLevelsWidget key="member_levels" data={memberLevels as never} />)

  // 充值排行
  const recharge = callData(msg, 'manager.recharge_rank')
  if (recharge) widgets.push(<RechargeRankWidget key="recharge" data={recharge as never} />)

  // 订单
  const orderList = callData(msg, 'order.list')
  if (orderList) widgets.push(<OrderListWidget key="order_list" data={orderList as never} />)

  // 商品
  const cats = callData(msg, 'goods.categories')
  if (cats) widgets.push(<GoodsCategoriesWidget key="cats" data={cats as never} />)

  const goods = callData(msg, 'goods.list')
  if (goods) widgets.push(<GoodsListWidget key="goods" data={goods as never} />)

  const stock = callData(msg, 'goods.stock')
  if (stock) widgets.push(<GoodsStockWidget key="stock" data={stock as never} />)

  // 复合查询：先 list 再 stock。返回 schema 与 goods.stock 兼容（额外含 goods_name / matched_count）
  const stockByName = callData(msg, 'goods.stock_by_name')
  if (stockByName) widgets.push(<GoodsStockWidget key="stock_by_name" data={stockByName as never} />)

  // 知识库
  const kb = callData(msg, 'knowledge.retrieve')
  if (kb) widgets.push(<KnowledgeWidget key="kb" data={kb as never} />)

  if (widgets.length === 0) return null
  return <div className="flex flex-col gap-3">{widgets}</div>
}
