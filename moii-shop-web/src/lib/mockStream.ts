/**
 * mockStream — 离线 / 演示模式
 *
 * 行为完全模拟后端 SSE：intent → tool_call_start → tool_call_result → token... → done
 * 数据严格按 langgraph-server/docs/店长端 API.md 真实 schema 构造（网吧业务）
 */

import type { ChatRequest, Intent } from '@/types/api'
import type { SSECallbacks } from './sse'
import type {
  ShiftSummaryData,
  StoreOverviewData,
  RevenueStatsData,
  MemberLevelsData,
  RechargeRankData,
  OrderListData,
  GoodsCategoriesData,
  GoodsListData,
  GoodsStockData,
  KnowledgeData,
} from '@/types/api'

// ── 真实形态的 mock 数据 ──────────────────────────────────────

const MOCK_SHIFT: ShiftSummaryData = {
  site_id: '5009992233',
  shift_count: 1,
  current_shifts: [
    {
      shift_id: 'EC6E7D6A-3C6D-4F8F',
      cashier_id: '1',
      operator: '李慧',
      operator_id: 'op-7821',
      next_operator: null,
      next_operator_id: '',
      next_shift_id: null,
      shift_second_num: 4 * 3600 + 28 * 60,
      shift_date_time: '0000-00-00 00:00:00',
      create_date_time: '2026-05-07 09:30:12',
      note: '',
      order_sn: null,
    },
  ],
  settlement_summary: {
    current_shift_revenue_amount: 384650,
    current_shift_revenue_amount_yuan: '3846.50元',
    current_shift_actual_paid_amount: 380000,
    current_shift_actual_paid_amount_yuan: '3800.00元',
    previous_shift_carryover_amount: 100000,
    previous_shift_carryover_amount_yuan: '1000.00元',
    current_shift_carryover_amount: 0,
    current_shift_carryover_amount_yuan: '0.00元',
    submitted_cash_amount: 0,
    submitted_cash_amount_yuan: '0.00元',
  },
  income_summary: {
    internet_fee_amount_yuan: '2480.00元',
    merchandise_amount_yuan: '866.50元',
    quda_group_buy_amount_yuan: '120.00元',
    douyin_tuangou_amount_yuan: '180.00元',
    coupon_amount_yuan: '0.00元',
    seat_reservation_amount_yuan: '60.00元',
    zulin_amount_yuan: '120.00元',
    staff_tip_amount_yuan: '20.00元',
    other_income_amount_yuan: '0.00元',
  },
  channel_summary: {
    cash_amount_yuan: '420.00元',
    online_amount_yuan: '2980.50元',
    third_party_channel_amount_yuan: '296.00元',
    member_account_amount_yuan: '150.00元',
  },
  payment_source_summary: {
    cashier_amount_yuan: '420.00元',
    client_amount_yuan: '2080.00元',
    robot_amount_yuan: '0.00元',
    mobile_app_amount_yuan: '900.50元',
    official_account_amount_yuan: '120.00元',
    quda_amount_yuan: '120.00元',
    alipay_mini_program_amount_yuan: '90.00元',
    wechat_mini_program_amount_yuan: '116.00元',
  },
}

const MOCK_OVERVIEW: StoreOverviewData = {
  site_id: '5009992233',
  total_clients: 142,
  online_clients: 96,
  online_users: 88,
  empty_seats: 46,
  seat_occupancy_rate: 6760,
  seat_occupancy_rate_percent: 67.6,
  terminal_online_rate: 6760,
  terminal_online_rate_percent: 67.6,
  upclient_num: 32,
  area_count: 5,
  last_create_time: 1715040000,
  last_create_datetime: '2026-05-07 14:00:00',
  areas: [
    { area_id: 'A1', area_name: '黑金电竞区', area_type: 1, total_clients: 32, online_clients: 28, online_users: 26, empty_seats: 4, seat_occupancy_rate: 8125, seat_occupancy_rate_percent: 81.3, terminal_online_rate: 8750, terminal_online_rate_percent: 87.5, upclient_num: 9, create_time: null, create_datetime: '2026-05-07 14:00:00' },
    { area_id: 'A2', area_name: '钻石包间', area_type: 2, total_clients: 24, online_clients: 18, online_users: 16, empty_seats: 6, seat_occupancy_rate: 6667, seat_occupancy_rate_percent: 66.7, terminal_online_rate: 7500, terminal_online_rate_percent: 75.0, upclient_num: 5, create_time: null, create_datetime: '2026-05-07 14:00:00' },
    { area_id: 'A3', area_name: '休闲卡座', area_type: 1, total_clients: 40, online_clients: 22, online_users: 20, empty_seats: 18, seat_occupancy_rate: 5000, seat_occupancy_rate_percent: 50.0, terminal_online_rate: 5500, terminal_online_rate_percent: 55.0, upclient_num: 8, create_time: null, create_datetime: '2026-05-07 14:00:00' },
    { area_id: 'A4', area_name: '主播专区', area_type: 1, total_clients: 18, online_clients: 14, online_users: 12, empty_seats: 4, seat_occupancy_rate: 6667, seat_occupancy_rate_percent: 66.7, terminal_online_rate: 7778, terminal_online_rate_percent: 77.8, upclient_num: 4, create_time: null, create_datetime: '2026-05-07 14:00:00' },
    { area_id: 'A5', area_name: '青春区', area_type: 1, total_clients: 28, online_clients: 14, online_users: 14, empty_seats: 14, seat_occupancy_rate: 5000, seat_occupancy_rate_percent: 50.0, terminal_online_rate: 5000, terminal_online_rate_percent: 50.0, upclient_num: 6, create_time: null, create_datetime: '2026-05-07 14:00:00' },
  ],
}

const MOCK_REVENUE: RevenueStatsData = {
  site_id: '5009992233',
  range_type: 'today',
  start_datetime: '2026-05-07 00:00:00',
  end_datetime: '2026-05-07 14:00:00',
  sales_amount: 1234567,
  sales_amount_yuan: '12345.67元',
  expend_amount: 86200,
  expend_amount_yuan: '862.00元',
  net_revenue: 1148367,
  net_revenue_yuan: '11483.67元',
  sales_count: 184,
  expend_count: 12,
  business_type_count: 6,
  sales_by_type: [
    { business_type_id: 'BT1', business_type_name: '网费', amount: 824000, amount_yuan: '8240.00元', transaction_count: 96 },
    { business_type_id: 'BT2', business_type_name: '商品', amount: 246800, amount_yuan: '2468.00元', transaction_count: 58 },
    { business_type_id: 'BT3', business_type_name: '团购核销', amount: 80000, amount_yuan: '800.00元', transaction_count: 12 },
    { business_type_id: 'BT4', business_type_name: '订座', amount: 48000, amount_yuan: '480.00元', transaction_count: 10 },
    { business_type_id: 'BT5', business_type_name: '租赁', amount: 24000, amount_yuan: '240.00元', transaction_count: 6 },
    { business_type_id: 'BT6', business_type_name: '其他', amount: 11767, amount_yuan: '117.67元', transaction_count: 2 },
  ],
  expend_by_type: [
    { business_type_id: 'EX1', business_type_name: '退单', amount: 86200, amount_yuan: '862.00元', transaction_count: 12 },
  ],
}

const MOCK_MEMBER_LEVELS: MemberLevelsData = {
  site_id: '5009992233',
  range_type: 'month',
  start_datetime: '2026-05-01 00:00:00',
  end_datetime: '2026-05-07 14:00:00',
  total_member_count: 1284,
  new_member_count: 56,
  levels: [
    { account_level: 1, level_name: '普通会员', total_member_count: 740, new_member_count: 36 },
    { account_level: 2, level_name: '银卡', total_member_count: 312, new_member_count: 12 },
    { account_level: 3, level_name: '金卡', total_member_count: 168, new_member_count: 6 },
    { account_level: 4, level_name: '钻石', total_member_count: 48, new_member_count: 2 },
    { account_level: 5, level_name: '黑金', total_member_count: 16, new_member_count: 0 },
  ],
}

const MOCK_RECHARGE: RechargeRankData = {
  site_id: '5009992233',
  range_type: 'month',
  start_datetime: '2026-05-01 00:00:00',
  end_datetime: '2026-05-07 14:00:00',
  limit: 10,
  recharge_user_count: 124,
  total_recharge_amount: 5680000,
  total_recharge_amount_yuan: '56800.00元',
  total_recharge_count: 162,
  rankings: [
    { rank: 1, user_id: 9001, user_name: '张越', card_no: 'C001284', user_card_last6: '298274', account_level: 5, level_name: '黑金', recharge_amount: 200000, recharge_amount_yuan: '2000.00元', recharge_count: 4, last_recharge_datetime: '2026-05-06 21:14:00' },
    { rank: 2, user_id: 9002, user_name: '陈昊', card_no: 'C001152', user_card_last6: '110293', account_level: 4, level_name: '钻石', recharge_amount: 180000, recharge_amount_yuan: '1800.00元', recharge_count: 3, last_recharge_datetime: '2026-05-05 19:48:00' },
    { rank: 3, user_id: 9003, user_name: '王煜', card_no: 'C000984', user_card_last6: '776520', account_level: 4, level_name: '钻石', recharge_amount: 150000, recharge_amount_yuan: '1500.00元', recharge_count: 2, last_recharge_datetime: '2026-05-04 22:01:00' },
    { rank: 4, user_id: 9004, user_name: '刘菲', card_no: 'C000824', user_card_last6: '441021', account_level: 3, level_name: '金卡', recharge_amount: 120000, recharge_amount_yuan: '1200.00元', recharge_count: 4, last_recharge_datetime: '2026-05-07 11:22:00' },
    { rank: 5, user_id: 9005, user_name: '赵磊', card_no: 'C000702', user_card_last6: '335812', account_level: 3, level_name: '金卡', recharge_amount: 100000, recharge_amount_yuan: '1000.00元', recharge_count: 2, last_recharge_datetime: '2026-05-03 15:09:00' },
    { rank: 6, user_id: 9006, user_name: '孙琳', card_no: 'C000661', user_card_last6: '882016', account_level: 3, level_name: '金卡', recharge_amount: 80000, recharge_amount_yuan: '800.00元', recharge_count: 2, last_recharge_datetime: '2026-05-02 23:30:00' },
    { rank: 7, user_id: 9007, user_name: '吴桐', card_no: 'C000545', user_card_last6: '027184', account_level: 2, level_name: '银卡', recharge_amount: 60000, recharge_amount_yuan: '600.00元', recharge_count: 3, last_recharge_datetime: '2026-05-06 09:15:00' },
    { rank: 8, user_id: 9008, user_name: '周墨', card_no: 'C000412', user_card_last6: '551239', account_level: 2, level_name: '银卡', recharge_amount: 50000, recharge_amount_yuan: '500.00元', recharge_count: 1, last_recharge_datetime: '2026-05-01 18:42:00' },
  ],
}

const MOCK_ORDERS: OrderListData = [
  { order_code: 'A20260507001824', order_status: 2, total_price: '128.00元', pay_time: '2026-05-07 13:42:11', user_name: '张越', goods: [{ goods_id: 1, goods_name: '可口可乐 330ml', goods_images: null, price_id: 11, num: 4, sale_price: '8.00元', total_price: '32.00元' }, { goods_id: 12, goods_name: '泡椒凤爪', goods_images: null, price_id: 21, num: 2, sale_price: '16.00元', total_price: '32.00元' }], packages: [{ package_id: 'P01', package_name: '夜场套餐', num: 1, total_price: '64.00元', goods: [] }] },
  { order_code: 'A20260507001823', order_status: 2, total_price: '46.00元', pay_time: '2026-05-07 13:38:02', user_name: '李翊', goods: [{ goods_id: 5, goods_name: '泡面 + 香肠', goods_images: null, price_id: 18, num: 1, sale_price: '14.00元', total_price: '14.00元' }, { goods_id: 9, goods_name: '红牛', goods_images: null, price_id: 22, num: 4, sale_price: '8.00元', total_price: '32.00元' }], packages: [] },
  { order_code: 'A20260507001822', order_status: 1, total_price: '24.00元', pay_time: null, user_name: '陈昊', goods: [{ goods_id: 3, goods_name: '能量棒', goods_images: null, price_id: 14, num: 2, sale_price: '12.00元', total_price: '24.00元' }], packages: [] },
  { order_code: 'A20260507001821', order_status: 2, total_price: '320.00元', pay_time: '2026-05-07 12:52:18', user_name: '王煜', goods: [], packages: [{ package_id: 'P02', package_name: '黑金月卡', num: 1, total_price: '320.00元', goods: [] }] },
  { order_code: 'A20260507001820', order_status: 2, total_price: '18.00元', pay_time: '2026-05-07 12:31:47', user_name: '匿名', goods: [{ goods_id: 7, goods_name: '矿泉水 550ml', goods_images: null, price_id: 19, num: 6, sale_price: '3.00元', total_price: '18.00元' }], packages: [] },
  { order_code: 'A20260507001819', order_status: 2, total_price: '88.00元', pay_time: '2026-05-07 12:08:55', user_name: '刘菲', goods: [{ goods_id: 22, goods_name: '炸鸡拼盘', goods_images: null, price_id: 30, num: 1, sale_price: '88.00元', total_price: '88.00元' }], packages: [] },
]

const MOCK_CATEGORIES: GoodsCategoriesData = [
  { id: 1, name: '饮料', sort: 10, parent_id: 0, type_id: 1, type: 1, type_value: 1 },
  { id: 2, name: '零食', sort: 20, parent_id: 0, type_id: 1, type: 1, type_value: 2 },
  { id: 3, name: '泡面/速食', sort: 30, parent_id: 0, type_id: 1, type: 1, type_value: 3 },
  { id: 4, name: '热食', sort: 40, parent_id: 0, type_id: 1, type: 1, type_value: 4 },
  { id: 5, name: '套餐', sort: 50, parent_id: 0, type_id: 2, type: 2, type_value: 1 },
  { id: 6, name: '会员卡', sort: 60, parent_id: 0, type_id: 3, type: 3, type_value: 1 },
]

const MOCK_GOODS_LIST: GoodsListData = [
  { id: 1, goods_name: '可口可乐 330ml', goods_images: null, type_id: 1, select_num: 0, category_info: { id: 1, name: '饮料' }, sale_address: null, is_hote: 1, is_recomme: 0, sale_price: '8.00元', price_info: [{ id: 11, specification: '罐装', sale_price: '8.00元' }] },
  { id: 2, goods_name: '雪碧 330ml', goods_images: null, type_id: 1, select_num: 0, category_info: { id: 1, name: '饮料' }, sale_address: null, is_hote: 0, is_recomme: 0, sale_price: '8.00元', price_info: [{ id: 12, specification: '罐装', sale_price: '8.00元' }] },
  { id: 3, goods_name: '能量棒', goods_images: null, type_id: 1, select_num: 0, category_info: { id: 2, name: '零食' }, sale_address: null, is_hote: 0, is_recomme: 1, sale_price: '12.00元', price_info: [] },
  { id: 5, goods_name: '泡面 + 香肠', goods_images: null, type_id: 1, select_num: 0, category_info: { id: 3, name: '泡面/速食' }, sale_address: null, is_hote: 1, is_recomme: 0, sale_price: '14.00元', price_info: [] },
  { id: 7, goods_name: '矿泉水 550ml', goods_images: null, type_id: 1, select_num: 0, category_info: { id: 1, name: '饮料' }, sale_address: null, is_hote: 0, is_recomme: 0, sale_price: '3.00元', price_info: [] },
  { id: 9, goods_name: '红牛', goods_images: null, type_id: 1, select_num: 0, category_info: { id: 1, name: '饮料' }, sale_address: null, is_hote: 1, is_recomme: 0, sale_price: '8.00元', price_info: [] },
  { id: 22, goods_name: '炸鸡拼盘', goods_images: null, type_id: 1, select_num: 0, category_info: { id: 4, name: '热食' }, sale_address: null, is_hote: 1, is_recomme: 1, sale_price: '88.00元', price_info: [] },
]

const MOCK_STOCK: GoodsStockData = {
  goods_id: 1,
  goods_name: '可口可乐 330ml',
  type_id: 1,
  total_inventory_num: 184,
  warehouse_stocks: [
    { warehouse_id: 1, inventory_num: 120 },
    { warehouse_id: 2, inventory_num: 64 },
  ],
}

const MOCK_KNOWLEDGE: KnowledgeData = {
  chunks: [
    { content: '会员卡到期前 7 天系统会推送续费提醒；如需手动续费，店长在收银台扫卡 → "会员管理" → "续费" 即可。', score: 0.92, source: '会员管理 V2.4 §3.2' },
    { content: '退款政策：会员充值 24 小时内未消费可全额退款；超过 24 小时仅退余额，已发放赠送金额不退。', score: 0.81, source: '财务规则 V1.7' },
    { content: '夜场（22:00 - 次日 6:00）网费按 1.5 倍计算，会员价不上浮。订座费在夜场期间统一 +20%。', score: 0.74, source: '价格策略 §2.5' },
  ],
}

// ── 关键字匹配 → 选 mock 响应 ───────────────────────────────

interface MockHit {
  intent: Intent
  fastPath: boolean
  tools: Array<{ tool: string; args: Record<string, unknown>; data: unknown }>
  reply: string
}

function pickMock(query: string): MockHit {
  const q = query.trim()

  // 1) 当班（"本班"也归这里：本班次新增会员、本班营业等）
  if (/(交班|当班|这班|本班)/.test(q)) {
    return {
      intent: 'shift_report',
      fastPath: true,
      tools: [{ tool: 'manager.shift', args: {}, data: MOCK_SHIFT }],
      reply: '本班小结：总营收 3846.50 元（网费 2480 + 商品 866.50 + 团购 300 + 其他 200）；当班操作人 李慧，已 4 时 28 分；现金 420 元、在线 2980.50 元，待上缴现金 0 元。',
    }
  }

  // 2) 经营洞察 — 在 revenue 之前判定，避免"哪个时段营收最高"被吞
  if (/(经营亮点|亮点|环比|上周表现|哪个时段|时段.*最高|实时|上座率|空位|在线人数|门店概览)/.test(q)) {
    return {
      intent: 'insight_query',
      fastPath: true,
      tools: [{ tool: 'manager.overview', args: {}, data: MOCK_OVERVIEW }],
      reply: '本周经营亮点：上座率 67.6%（黑金电竞区 81.3% 最热），空位 46 个；环比上周整体 +4.2 个百分点，午晚高峰拉动明显。',
    }
  }

  // 3) 充值排行 — 在 member 通用之前
  if (/(充值|排名|排行|大客户)/.test(q)) {
    return {
      intent: 'member_query',
      fastPath: true,
      tools: [{ tool: 'manager.recharge_rank', args: { range_type: 'month' }, data: MOCK_RECHARGE }],
      reply: '本月充值排行：张越 2,000 元领跑，陈昊 1,800 元、王煜 1,500 元紧随其后；前 8 名累计 9,400 元，占整月充值 16.6%。',
    }
  }

  // 4) 会员等级
  if (/(会员等级|多少会员|会员分布)/.test(q)) {
    return {
      intent: 'member_query',
      fastPath: true,
      tools: [{ tool: 'manager.member_levels', args: { range_type: 'month' }, data: MOCK_MEMBER_LEVELS }],
      reply: '本月会员 1284 人，新增 56 人；黑金 16 人占比 1.2%，钻石 48 人 3.7%，金卡 168 人 13.1%，银卡 312 人 24.3%，普通 740 人 57.6%。',
    }
  }

  // 5) 订单
  if (/(订单|流水|未付款|最近订单)/.test(q)) {
    return {
      intent: 'order_query',
      fastPath: true,
      tools: [{ tool: 'order.list', args: { limit: 6 }, data: MOCK_ORDERS }],
      reply: '最近 6 单：5 单已完成，1 单未完成（A20260507001822 张越 24 元）；客单价集中在 18-128 元区间。',
    }
  }

  // 6) 商品库存（先单品 stock — 含"可乐"或"还剩多少"才走这条；
  //    "热销商品列表"等不在这条命中）
  if (/(可乐|还剩多少|某商品.*库存)/.test(q)) {
    return {
      intent: 'inventory_query',
      fastPath: false,
      tools: [{ tool: 'goods.stock', args: { goods_id: 1 }, data: MOCK_STOCK }],
      reply: '可口可乐 330ml 当前总库存 184 罐，1 号仓 120 罐、2 号仓 64 罐，库存安全。',
    }
  }

  // 7) 商品分类 / 列表 — "热销"/"商品列表"/"分类" 都进这里
  if (/(商品|分类|有什么卖|商品列表|热销|库存)/.test(q)) {
    return {
      intent: 'inventory_query',
      fastPath: false,
      tools: [
        { tool: 'goods.categories', args: {}, data: MOCK_CATEGORIES },
        { tool: 'goods.list', args: { category_id: 0 }, data: MOCK_GOODS_LIST },
      ],
      reply: '商品共 6 大类，热销 TOP3：可口可乐、泡面+香肠、炸鸡拼盘；当前推荐：能量棒、炸鸡拼盘。',
    }
  }

  // 8) 知识库 — 政策/夜场/计价 都收进这里
  if (/(知识|怎么.*续费|怎么.*退款|政策|规则|策略|夜场|计价)/.test(q)) {
    return {
      intent: 'knowledge',
      fastPath: false,
      tools: [{ tool: 'knowledge.retrieve', args: { query: q }, data: MOCK_KNOWLEDGE }],
      reply: '已找到 3 条相关条目：会员续费操作步骤、退款政策、夜场计价规则。详见右侧引用。',
    }
  }

  // 9) 营收 — 放在最后，避免抢洞察/排行/会员的关键词
  if (/(营业额|营收|收入|今天.*多少)/.test(q)) {
    return {
      intent: 'revenue_query',
      fastPath: true,
      tools: [{ tool: 'manager.revenue', args: { range_type: 'today' }, data: MOCK_REVENUE }],
      reply: '今日营收 12,345.67 元（截至 14:00），其中网费 8,240 元为主力，扣除支出 862 元后净营收 11,483.67 元。',
    }
  }

  return {
    intent: 'chitchat',
    fastPath: false,
    tools: [],
    reply: '我是八哥，主要回答门店经营相关问题：营收、班次、会员、订单、库存。试试问我"今天营业额多少"。',
  }
}

// ── 入口 ─────────────────────────────────────────────────────

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms))

export async function mockChatStream(
  req: ChatRequest,
  cb: SSECallbacks,
): Promise<void> {
  const t0 = performance.now()
  const hit = pickMock(req.query)

  await sleep(180)
  cb.onIntent?.({ intent: hit.intent, confidence: hit.fastPath ? 1 : 0.86, fast_path: hit.fastPath })

  for (const t of hit.tools) {
    await sleep(120)
    cb.onToolCallStart?.({ tool: t.tool, args: t.args })
    await sleep(160)
    cb.onToolCallResult?.({ tool: t.tool, success: true, error: null, data: t.data })
  }

  await sleep(120)
  for (const ch of hit.reply) {
    cb.onToken?.(ch)
    // 标点轻微停顿，呈现自然节奏
    if (/[，。：；！？、]/.test(ch)) await sleep(80)
    else await sleep(18)
  }

  cb.onDone?.({
    latency_ms: Math.round(performance.now() - t0),
    session_id: req.session_id || `mock-${Date.now()}`,
    intent: hit.intent,
    fast_path: hit.fastPath,
    error: null,
  })
}
