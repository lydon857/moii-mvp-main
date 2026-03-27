import type {
  Store,
  DashboardKPI,
  HourlyData,
  RevenueBreakdown,
  FaultTicket,
  ConversationLog,
  ServiceHealth,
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
