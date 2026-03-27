import type {
  Store,
  DashboardKPI,
  HourlyData,
  RevenueBreakdown,
  PC,
  PCStatus,
  FaultTicket,
  ConversationLog,
  MenuItem,
  ServiceHealth,
  KnowledgeItem,
  StoreSettings,
  UserAccount,
  SystemLog,
} from "@/types";

export const STORES: Store[] = [
  { id: "store-01", name: "8圈电竞 · 观音桥店", city: "重庆", machines: 120, status: "online", occupancy: 78, revenueToday: 12580, conversationsToday: 342, openTickets: 3, lastHeartbeat: new Date().toISOString() },
  { id: "store-02", name: "8圈电竞 · 解放碑店", city: "重庆", machines: 80, status: "online", occupancy: 65, revenueToday: 8420, conversationsToday: 198, openTickets: 1, lastHeartbeat: new Date().toISOString() },
  { id: "store-03", name: "8圈电竞 · 沙坪坝店", city: "重庆", machines: 100, status: "online", occupancy: 82, revenueToday: 10350, conversationsToday: 276, openTickets: 2, lastHeartbeat: new Date().toISOString() },
  { id: "store-04", name: "8圈电竞 · 南坪店", city: "重庆", machines: 60, status: "maintenance", occupancy: 0, revenueToday: 0, conversationsToday: 0, openTickets: 0, lastHeartbeat: new Date(Date.now() - 3600000).toISOString() },
  { id: "store-05", name: "8圈电竞 · 杨家坪店", city: "重庆", machines: 90, status: "online", occupancy: 71, revenueToday: 9180, conversationsToday: 215, openTickets: 0, lastHeartbeat: new Date().toISOString() },
];

export function getDashboardKPI(): DashboardKPI {
  return { occupancyRate: 78, revenueToday: 12580, revenueTrend: 12.5, conversationsToday: 342, conversationsTrend: 8.3, openTickets: 3 };
}

export function getHourlyData(): HourlyData[] {
  const hours = [];
  for (let i = 8; i <= 23; i++) {
    hours.push({
      hour: `${i}:00`,
      occupancy: Math.min(100, Math.max(10, Math.round(30 + Math.sin((i - 8) / 3) * 40 + Math.random() * 15))),
      revenue: Math.round(400 + Math.sin((i - 8) / 3) * 600 + Math.random() * 200),
    });
  }
  return hours;
}

export function getRevenueBreakdown(): RevenueBreakdown[] {
  return [
    { category: "上机收入", amount: 8200 },
    { category: "商品销售", amount: 2880 },
    { category: "套餐/会员", amount: 1500 },
  ];
}

export function getFaultTickets(): FaultTicket[] {
  return [
    { id: "TK-001", machineId: "M042", seatNo: "5区2号", issue: "键盘空格键失灵", reportedAt: new Date(Date.now() - 1800000).toISOString(), status: "in_progress", assignee: "王师傅" },
    { id: "TK-002", machineId: "M087", seatNo: "9区7号", issue: "显示器闪屏", reportedAt: new Date(Date.now() - 3600000).toISOString(), status: "pending" },
    { id: "TK-003", machineId: "M015", seatNo: "2区5号", issue: "鼠标右键无响应", reportedAt: new Date(Date.now() - 7200000).toISOString(), status: "resolved", assignee: "李师傅" },
  ];
}

export function getConversationLogs(): ConversationLog[] {
  return [
    { id: "conv-001", userId: "U1023", seatNo: "3区8号", skill: "billing", summary: "查询余额，剩余38.5元", messageCount: 4, createdAt: new Date(Date.now() - 600000).toISOString(), satisfied: true },
    { id: "conv-002", userId: "U2045", seatNo: "5区2号", skill: "maintenance", summary: "报修键盘空格键失灵", messageCount: 6, createdAt: new Date(Date.now() - 1200000).toISOString(), satisfied: true },
    { id: "conv-003", userId: "U3067", seatNo: "7区1号", skill: "game", summary: "推荐FPS游戏，推荐了VALORANT和CS2", messageCount: 8, createdAt: new Date(Date.now() - 1800000).toISOString(), satisfied: true },
    { id: "conv-004", userId: "U4089", seatNo: "1区3号", skill: "food", summary: "点了炸鸡翅和可乐", messageCount: 5, createdAt: new Date(Date.now() - 2400000).toISOString(), satisfied: true },
    { id: "conv-005", userId: "U5011", seatNo: "8区6号", skill: "faq", summary: "询问WiFi密码和营业时间", messageCount: 3, createdAt: new Date(Date.now() - 3000000).toISOString(), satisfied: false },
  ];
}

export function getSystemHealth(): ServiceHealth[] {
  return [
    { name: "Ollama", status: "healthy", latency: 245, detail: "Qwen2.5-7B 运行中" },
    { name: "Dify", status: "healthy", latency: 120, detail: "v1.0 · 5 Workflows" },
    { name: "PostgreSQL", status: "healthy", latency: 8, detail: "连接数 12/100" },
    { name: "Redis", status: "healthy", latency: 2, detail: "内存 128MB/512MB" },
  ];
}

// ============ PC Grid ============
export function generatePCGrid(count: number = 120): PC[] {
  const statuses: PCStatus[] = ["available", "occupied", "fault", "offline"];
  const weights = [0.2, 0.65, 0.05, 0.1];

  return Array.from({ length: count }, (_, i) => {
    const rand = Math.random();
    let cumulative = 0;
    let status: PCStatus = "available";
    for (let j = 0; j < weights.length; j++) {
      cumulative += weights[j];
      if (rand < cumulative) { status = statuses[j]; break; }
    }
    const pc: PC = {
      id: `pc-${String(i + 1).padStart(3, "0")}`,
      machineId: `M${String(i + 1).padStart(3, "0")}`,
      seatNo: `${Math.floor(i / 10) + 1}区${(i % 10) + 1}号`,
      status,
    };
    if (status === "occupied") {
      pc.currentUser = `玩家${Math.floor(Math.random() * 9000) + 1000}`;
      pc.sessionStart = new Date(Date.now() - Math.random() * 14400000).toISOString();
      pc.cpu = Math.round(30 + Math.random() * 60);
      pc.memory = Math.round(40 + Math.random() * 50);
      pc.ip = `192.168.1.${i + 10}`;
    }
    return pc;
  });
}

// ============ Menu Items ============
export function getMenuItems(): MenuItem[] {
  return [
    { id: "m-01", name: "冰红茶", category: "饮料", price: 5, isHot: true, available: true },
    { id: "m-02", name: "可口可乐", category: "饮料", price: 5, isHot: true, available: true },
    { id: "m-03", name: "美式咖啡", category: "饮料", price: 12, isHot: false, available: true },
    { id: "m-04", name: "红牛", category: "饮料", price: 8, isHot: true, available: true },
    { id: "m-05", name: "雪碧", category: "饮料", price: 5, isHot: false, available: true },
    { id: "m-06", name: "炸鸡翅", category: "食品", price: 18, isHot: true, available: true },
    { id: "m-07", name: "烤肠", category: "食品", price: 5, isHot: false, available: true },
    { id: "m-08", name: "泡面套餐", category: "食品", price: 12, isHot: true, available: true },
    { id: "m-09", name: "鸡肉卷", category: "食品", price: 15, isHot: false, available: false },
    { id: "m-10", name: "炒饭", category: "食品", price: 18, isHot: false, available: true },
    { id: "m-11", name: "薯片", category: "零食", price: 8, isHot: false, available: true },
    { id: "m-12", name: "辣条", category: "零食", price: 3, isHot: true, available: true },
    { id: "m-13", name: "巧克力", category: "零食", price: 10, isHot: false, available: true },
    { id: "m-14", name: "口香糖", category: "零食", price: 3, isHot: false, available: true },
  ];
}

// ============ Knowledge Base ============
export function getKnowledgeItems(): KnowledgeItem[] {
  return [
    { id: "kb-01", title: "FPS 射击游戏推荐", category: "game", itemCount: 12, updatedAt: "2026-03-25" },
    { id: "kb-02", title: "MOBA 对战游戏推荐", category: "game", itemCount: 8, updatedAt: "2026-03-25" },
    { id: "kb-03", title: "RPG 角色扮演推荐", category: "game", itemCount: 10, updatedAt: "2026-03-24" },
    { id: "kb-04", title: "竞速/体育游戏推荐", category: "game", itemCount: 6, updatedAt: "2026-03-24" },
    { id: "kb-05", title: "热门网游推荐", category: "game", itemCount: 15, updatedAt: "2026-03-26" },
    { id: "kb-06", title: "收费标准与会员政策", category: "faq", itemCount: 8, updatedAt: "2026-03-20" },
    { id: "kb-07", title: "场馆设施与规则", category: "faq", itemCount: 12, updatedAt: "2026-03-18" },
    { id: "kb-08", title: "服务与活动", category: "faq", itemCount: 6, updatedAt: "2026-03-22" },
  ];
}

// ============ Store Settings ============
export function getStoreSettings(): StoreSettings {
  return {
    name: "8圈电竞 · 观音桥店",
    address: "重庆市江北区观音桥步行街88号3楼",
    phone: "023-88888888",
    wifiName: "8pclaw-5G",
    wifiPassword: "8pclaw2026",
    openHours: "08:00 - 次日 02:00",
    normalPrice: 5,
    vipPrice: 4,
    nightPackage: 30,
    nightHours: "22:00 - 08:00",
  };
}

// ============ User Accounts (Platform) ============
export function getUserAccounts(): UserAccount[] {
  return [
    { id: "u-01", name: "肖仕华", role: "platform_admin", email: "xiao@8pclaw.com", storeId: null, lastLogin: "2026-03-27 14:30", status: "active" },
    { id: "u-02", name: "张经理", role: "shop_manager", email: "zhang@8pclaw.com", storeId: "store-01", lastLogin: "2026-03-27 09:15", status: "active" },
    { id: "u-03", name: "李经理", role: "shop_manager", email: "li@8pclaw.com", storeId: "store-02", lastLogin: "2026-03-26 18:42", status: "active" },
    { id: "u-04", name: "王经理", role: "shop_manager", email: "wang@8pclaw.com", storeId: "store-03", lastLogin: "2026-03-27 10:05", status: "active" },
    { id: "u-05", name: "赵经理", role: "shop_manager", email: "zhao@8pclaw.com", storeId: "store-04", lastLogin: "2026-03-25 16:20", status: "inactive" },
    { id: "u-06", name: "刘经理", role: "shop_manager", email: "liu@8pclaw.com", storeId: "store-05", lastLogin: "2026-03-27 08:30", status: "active" },
  ];
}

// ============ System Logs (Platform) ============
export function getSystemLogs(): SystemLog[] {
  return [
    { id: "log-01", level: "info", source: "Dify", message: "Workflow 'billing_query' 执行成功", timestamp: new Date(Date.now() - 120000).toISOString() },
    { id: "log-02", level: "info", source: "Ollama", message: "模型推理完成，耗时 1.2s", timestamp: new Date(Date.now() - 300000).toISOString() },
    { id: "log-03", level: "warn", source: "Dify", message: "Workflow 'game_recommend' 响应超时，已重试", timestamp: new Date(Date.now() - 600000).toISOString() },
    { id: "log-04", level: "error", source: "Mock-API", message: "mock-api-billing 连接被拒绝 (ECONNREFUSED)", timestamp: new Date(Date.now() - 900000).toISOString() },
    { id: "log-05", level: "info", source: "System", message: "store-03 心跳正常", timestamp: new Date(Date.now() - 1200000).toISOString() },
    { id: "log-06", level: "info", source: "Dify", message: "Workflow 'food_order' 执行成功", timestamp: new Date(Date.now() - 1500000).toISOString() },
    { id: "log-07", level: "warn", source: "Redis", message: "内存使用率超过 60%", timestamp: new Date(Date.now() - 1800000).toISOString() },
    { id: "log-08", level: "info", source: "Ollama", message: "模型热加载完成 Qwen2.5-7B", timestamp: new Date(Date.now() - 3600000).toISOString() },
    { id: "log-09", level: "error", source: "Dify", message: "知识库索引更新失败：weaviate 超时", timestamp: new Date(Date.now() - 5400000).toISOString() },
    { id: "log-10", level: "info", source: "System", message: "每日备份完成", timestamp: new Date(Date.now() - 7200000).toISOString() },
  ];
}
