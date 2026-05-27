/**
 * Intent / Tool 中文显示与分组映射
 */
import type { Intent, ToolName } from '@/types/api'

export const INTENT_LABEL: Record<Intent, string> = {
  shift_report: '当班汇总',
  revenue_query: '营收',
  member_query: '会员',
  order_query: '订单',
  inventory_query: '商品库存',
  insight_query: '经营洞察',
  knowledge: '知识库',
  config_modify: '配置修改',
  chitchat: '闲聊',
  greeting: '招呼',
  clarify: '澄清',
  security_denial: '受限',
  out_of_scope: '超出范围',
  unknown: '未识别',
  error: '错误',
}

/** 哪些 intent 应该渲染 widget */
export const INTENT_HAS_WIDGET: Set<Intent> = new Set<Intent>([
  'shift_report',
  'revenue_query',
  'member_query',
  'order_query',
  'inventory_query',
  'insight_query',
  'knowledge',
])

export const TOOL_LABEL: Record<string, string> = {
  'manager.shift': '当班汇总',
  'manager.overview': '门店概览',
  'manager.revenue': '营收统计',
  'manager.member_levels': '会员等级',
  'manager.recharge_rank': '充值排行',
  'manager.health': '健康检查',
  'goods.categories': '商品分类',
  'goods.list': '商品列表',
  'goods.stock': '库存查询',
  'order.list': '订单列表',
  'order.detail': '订单详情',
  'order.calc_price': '价格试算',
  'knowledge.retrieve': '知识检索',
}

export function toolLabel(tool: ToolName): string {
  return TOOL_LABEL[tool] || tool
}
