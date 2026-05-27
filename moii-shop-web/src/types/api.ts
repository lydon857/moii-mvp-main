/**
 * Bot8p API 类型 — 严格对齐 langgraph-server/docs/bot8p-api.md
 * + 上游 langgraph-server/docs/店长端 API.md 真实 schema
 *
 * 金额字段处理规则（重要）：
 * - manager.* 工具走 _enrich_fen_fields：保留分整数 + 添加同名 _yuan 字符串
 *   例：current_shift_revenue_amount: 50000, current_shift_revenue_amount_yuan: "500.00元"
 * - order.* / goods.* 工具走 _format_prices：直接把整数替换成 "X.XX元" 字符串
 *   例：total_price: "12.34元"  ← 注意是 string 不是 number
 *
 * bot8p 是面向网吧店长的（site_id = 网吧编号、internet_fee 网费、empty_seats 空位、
 * upclient_num 上机人次、zulin_amount 租赁等）。
 */

// ── Intent 枚举 ──────────────────────────────────────────────

export type Intent =
  | 'shift_report'
  | 'revenue_query'
  | 'member_query'
  | 'order_query'
  | 'inventory_query'
  | 'insight_query'
  | 'knowledge'
  | 'config_modify'
  | 'chitchat'
  | 'greeting'
  | 'clarify'
  | 'security_denial'
  | 'out_of_scope'
  | 'unknown'
  | 'error'

export type ToolName =
  | 'manager.shift'
  | 'manager.overview'
  | 'manager.revenue'
  | 'manager.member_levels'
  | 'manager.recharge_rank'
  | 'manager.health'
  | 'goods.categories'
  | 'goods.list'
  | 'goods.stock'
  | 'order.list'
  | 'order.detail'
  | 'order.calc_price'
  | 'knowledge.retrieve'
  | (string & {})

// ── SSE 事件 payload ────────────────────────────────────────

export interface IntentEvent {
  intent: Intent
  confidence: number
  fast_path: boolean
}

export interface ToolCallStartEvent {
  tool: ToolName
  args: Record<string, unknown>
}

export interface ToolCallResultEvent {
  tool: ToolName
  success: boolean
  error: string | null
  /** 上游 {code,msg,data} 信封中的 data 部分。后端 tool_call_result 现已携带此字段。 */
  data?: unknown
}

export interface DoneEvent {
  latency_ms?: number
  session_id: string
  intent?: Intent
  fast_path?: boolean
  error?: string | null
}

// ── 请求 / 同步响应 ─────────────────────────────────────────

export interface ChatRequest {
  query: string
  user_id?: string
  session_id?: string
}

export interface ChatResponse {
  reply: string
  intent: Intent
  tool_calls: ToolName[]
  session_id: string
}

// ── 上游真实 schema (店长端 API.md) ────────────────────────

/** #9 manager.shift — 当前班次汇总 */
export interface CurrentShift {
  shift_id: string
  cashier_id: string
  operator: string
  operator_id: string
  next_operator: string | null
  next_operator_id: string
  next_shift_id: string | null
  shift_second_num: number
  shift_date_time: string
  create_date_time: string
  note: string
  order_sn: string | null
}

export interface SettlementSummary {
  current_shift_revenue_amount: number
  current_shift_revenue_amount_yuan: string
  current_shift_actual_paid_amount: number
  current_shift_actual_paid_amount_yuan: string
  previous_shift_carryover_amount: number
  previous_shift_carryover_amount_yuan: string
  current_shift_carryover_amount: number
  current_shift_carryover_amount_yuan: string
  submitted_cash_amount: number
  submitted_cash_amount_yuan: string
}

export interface IncomeSummary {
  internet_fee_amount_yuan: string         // 网费
  merchandise_amount_yuan: string          // 商品
  quda_group_buy_amount_yuan: string       // 去哒团购
  douyin_tuangou_amount_yuan: string       // 抖音团购
  coupon_amount_yuan: string               // 券售卖
  seat_reservation_amount_yuan: string     // 订座
  zulin_amount_yuan: string                // 租赁
  staff_tip_amount_yuan: string            // 员工打赏
  other_income_amount_yuan: string         // 其他
}

export interface ChannelSummary {
  cash_amount_yuan: string
  online_amount_yuan: string
  third_party_channel_amount_yuan: string
  member_account_amount_yuan: string
}

export interface PaymentSourceSummary {
  cashier_amount_yuan: string
  client_amount_yuan: string
  robot_amount_yuan: string
  mobile_app_amount_yuan: string
  official_account_amount_yuan: string
  quda_amount_yuan: string
  alipay_mini_program_amount_yuan?: string
  wechat_mini_program_amount_yuan?: string
}

export interface ShiftSummaryData {
  site_id: string
  shift_count: number
  current_shifts: CurrentShift[]
  settlement_summary: SettlementSummary
  income_summary: IncomeSummary
  channel_summary: ChannelSummary
  payment_source_summary: PaymentSourceSummary
}

/** #10 manager.overview — 全店在线概览 */
export interface AreaOverview {
  area_id: string
  area_name: string
  area_type: number | null
  total_clients: number
  online_clients: number
  online_users: number
  empty_seats: number
  seat_occupancy_rate: number       // ×10000
  seat_occupancy_rate_percent: number
  terminal_online_rate: number
  terminal_online_rate_percent: number
  upclient_num: number
  create_time: number | null
  create_datetime: string | null
}

export interface StoreOverviewData {
  site_id: string
  total_clients: number
  online_clients: number
  online_users: number
  empty_seats: number
  seat_occupancy_rate: number
  seat_occupancy_rate_percent: number
  terminal_online_rate: number
  terminal_online_rate_percent: number
  upclient_num: number
  area_count: number
  last_create_time: number | null
  last_create_datetime: string | null
  areas: AreaOverview[]
}

/** #11 manager.revenue — 营收统计 */
export type RangeType = 'today' | 'week' | 'month' | 'custom'

export interface RevenueByType {
  business_type_id: string
  business_type_name: string
  amount: number
  amount_yuan?: string         // _enrich_fen_fields 自动追加
  transaction_count: number
}

export interface RevenueStatsData {
  site_id: string
  range_type: RangeType
  start_datetime: string
  end_datetime: string
  sales_amount: number
  sales_amount_yuan: string
  expend_amount: number
  expend_amount_yuan: string
  net_revenue: number
  net_revenue_yuan: string
  sales_count: number
  expend_count: number
  business_type_count: number
  sales_by_type: RevenueByType[]
  expend_by_type: RevenueByType[]
}

/** #12 manager.member_levels — 会员等级分布 */
export interface MemberLevel {
  account_level: number
  level_name: string
  total_member_count: number
  new_member_count: number
}

export interface MemberLevelsData {
  site_id: string
  range_type: RangeType
  start_datetime: string
  end_datetime: string
  total_member_count: number
  new_member_count: number
  levels: MemberLevel[]
}

/** #13 manager.recharge_rank — 充值排行 */
export interface RechargeRankItem {
  rank: number
  user_id: number
  user_name: string
  card_no: string | null
  user_card_last6: string | null
  account_level: number | null
  level_name: string | null
  recharge_amount: number
  recharge_amount_yuan: string
  recharge_count: number
  last_recharge_datetime: string | null
}

export interface RechargeRankData {
  site_id: string
  range_type: RangeType
  start_datetime: string
  end_datetime: string
  limit: number
  recharge_user_count: number
  total_recharge_amount: number
  total_recharge_amount_yuan: string
  total_recharge_count: number
  rankings: RechargeRankItem[]
}

/** #5 order.list — data 是 array 直接（_format_prices 把 *_price 替换成 "X.XX元" 字符串）*/
export type OrderStatus = 1 | 2
export const ORDER_STATUS_TEXT: Record<number, string> = {
  1: '未完成',
  2: '已完成',
}

export interface OrderGoodsItem {
  goods_id: number | string
  goods_name: string
  goods_images: string | null
  price_id: number | string | null
  num: number
  sale_price: string         // ← 已替换为元字符串
  total_price: string        // ← 已替换为元字符串
}

export interface OrderPackageItem {
  package_id: string | null
  package_name: string
  num: number
  total_price: string
  goods: OrderGoodsItem[]
}

export interface OrderListItem {
  order_code: string
  order_status: OrderStatus
  total_price: string         // ← 已替换为元字符串
  pay_time: string | null
  user_name: string | null
  goods: OrderGoodsItem[]
  packages: OrderPackageItem[]
}

export type OrderListData = OrderListItem[]

export type OrderDetailData = OrderListItem

/** #1 goods.categories — data 是 array 直接 */
export interface GoodsCategoryItem {
  id: number
  name: string | null
  sort: number
  parent_id: number
  type_id: number
  type: number
  type_value: number
}

export type GoodsCategoriesData = GoodsCategoryItem[]

/** #3 goods.list */
export interface GoodsListItem {
  id: number
  goods_name: string
  goods_images: string | null
  type_id: number
  select_num: number
  category_info: { id: number; name: string | null } | null
  sale_address: string | null
  is_hote: number
  is_recomme: number
  sale_price: string | null     // ← _format_prices 替换后是元字符串
  price_info: Array<{
    id: number
    specification: string
    sale_price: string | null
    activity_info?: unknown
  }>
}

export type GoodsListData = GoodsListItem[]

/** #2 goods.stock */
export interface GoodsStockData {
  goods_id: number
  goods_name: string | null
  type_id: number
  total_inventory_num: number
  warehouse_stocks: Array<{ warehouse_id: number; inventory_num: number }>
}

/** knowledge.retrieve（LightRAG）*/
export interface KnowledgeChunk {
  content: string
  score?: number
  source?: string
}

export interface KnowledgeData {
  chunks: KnowledgeChunk[]
}

/** 上游统一信封 */
export interface ApiEnvelope<T> {
  code: number
  msg?: string
  data: T
}
