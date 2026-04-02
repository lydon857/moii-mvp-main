import { Header } from "@/components/layout/header";
import { KPICard } from "@/components/dashboard/kpi-card";
import { useApi } from "@/hooks/use-api";
import { getRevenueStats, getOccupancyStats, getMenuList } from "@/lib/api";
import { getFaultTickets, getConversationLogs } from "@/lib/mock-data";
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, PieChart, Pie, Cell,
} from "recharts";

const COLORS = ["#c0c1ff", "#d0bcff", "#adc6ff"];
const SAMPLE_CARDS = ["CARD001", "CARD002", "CARD003", "CARD004", "CARD005"];
const SAMPLE_MACHINES = Array.from({ length: 20 }, (_, i) => `PC${String(i + 1).padStart(3, "0")}`);

const skillLabels: Record<string, string> = {
  billing: "余额查询",
  maintenance: "故障报修",
  game: "游戏推荐",
  food: "在线点餐",
  faq: "场馆FAQ",
};

const tooltipStyle = {
  background: "#191f2f",
  border: "1px solid rgba(70,69,84,0.3)",
  borderRadius: "0.5rem",
  color: "#dce2f7",
  fontSize: 12,
};

export default function ShopDashboard() {
  // 真实 API 数据
  const revenue = useApi(() => getRevenueStats(SAMPLE_CARDS, 1));
  const occupancy = useApi(() => getOccupancyStats(SAMPLE_MACHINES));

  // 仍用 mock（暂无对应 API）
  const conversations = getConversationLogs();
  const tickets = getFaultTickets();

  const revenueBreakdown = revenue.data
    ? [
        { category: "上网费", amount: revenue.data.internetFee },
        { category: "餐饮", amount: revenue.data.foodFee },
        { category: "其他", amount: revenue.data.otherFee },
      ]
    : [];

  const totalRevenue = revenue.data?.total ?? 0;
  const occRate = occupancy.data?.rate ?? 0;

  return (
    <div className="pb-8">
      <Header title="仪表盘" subtitle="观音桥店 · 今日运营概览" />

      {/* KPI Cards */}
      <div className="grid grid-cols-1 gap-5 px-8 sm:grid-cols-2 xl:grid-cols-4">
        <KPICard
          title="上座率"
          value={occupancy.loading ? "..." : `${occRate}%`}
          icon="event_seat"
        />
        <KPICard
          title="今日营收"
          value={revenue.loading ? "..." : `¥${totalRevenue.toLocaleString()}`}
          icon="payments"
        />
        <KPICard title="AI 对话数" value={String(conversations.length)} icon="smart_toy" />
        <KPICard title="待处理工单" value={String(tickets.filter((t) => t.status !== "resolved").length)} icon="build" alert={tickets.some((t) => t.status === "pending")} />
      </div>

      {/* Error banner */}
      {(revenue.error || occupancy.error) && (
        <div className="mx-8 mt-4 rounded-lg bg-destructive/10 px-4 py-2 text-xs text-destructive">
          {revenue.error && <p>营收数据加载失败: {revenue.error}</p>}
          {occupancy.error && <p>上座率数据加载失败: {occupancy.error}</p>}
        </div>
      )}

      {/* Charts Row */}
      <div className="mt-8 grid grid-cols-1 gap-5 px-8 lg:grid-cols-3">
        {/* Occupancy info */}
        <div className="neon-path glass col-span-1 overflow-hidden rounded-2xl bg-surface-mid/60 p-6 lg:col-span-2">
          <h3 className="mb-4 text-sm font-bold text-on-surface">上座概况</h3>
          {occupancy.data ? (
            <div className="grid grid-cols-3 gap-4">
              <div className="rounded-lg bg-surface-low/50 p-4 text-center">
                <p className="text-2xl font-black text-primary">{occupancy.data.online}</p>
                <p className="text-xs text-on-surface-variant mt-1">在线机器</p>
              </div>
              <div className="rounded-lg bg-surface-low/50 p-4 text-center">
                <p className="text-2xl font-black text-on-surface">{occupancy.data.total - occupancy.data.online}</p>
                <p className="text-xs text-on-surface-variant mt-1">空闲机器</p>
              </div>
              <div className="rounded-lg bg-surface-low/50 p-4 text-center">
                <p className="text-2xl font-black text-secondary">{occRate}%</p>
                <p className="text-xs text-on-surface-variant mt-1">上座率</p>
              </div>
            </div>
          ) : (
            <div className="flex h-40 items-center justify-center text-sm text-on-surface-variant/40">
              {occupancy.loading ? "加载中..." : "暂无数据"}
            </div>
          )}
        </div>

        {/* Revenue Pie Chart */}
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">营收构成</h3>
          {revenueBreakdown.length > 0 && totalRevenue > 0 ? (
            <>
              <ResponsiveContainer width="100%" height={180}>
                <PieChart>
                  <Pie data={revenueBreakdown} dataKey="amount" nameKey="category" cx="50%" cy="50%" innerRadius={50} outerRadius={75} strokeWidth={0}>
                    {revenueBreakdown.map((_, index) => (
                      <Cell key={index} fill={COLORS[index % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={tooltipStyle} formatter={(value) => `¥${Number(value).toLocaleString()}`} />
                </PieChart>
              </ResponsiveContainer>
              <div className="mt-2 space-y-2">
                {revenueBreakdown.map((item, i) => (
                  <div key={item.category} className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2">
                      <span className="inline-block h-2 w-2 rounded-full" style={{ background: COLORS[i] }} />
                      <span className="text-on-surface-variant">{item.category}</span>
                    </div>
                    <span className="font-bold text-on-surface">¥{item.amount.toLocaleString()}</span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="flex h-40 items-center justify-center text-sm text-on-surface-variant/40">
              {revenue.loading ? "加载中..." : "暂无营收数据"}
            </div>
          )}
        </div>
      </div>

      {/* Activity Feed */}
      <div className="mt-8 grid grid-cols-1 gap-5 px-8 lg:grid-cols-2">
        {/* Recent Conversations */}
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">最近 AI 对话</h3>
          <div className="space-y-3">
            {conversations.map((conv) => (
              <div key={conv.id} className="flex items-center gap-3 rounded-lg bg-surface-low/50 p-3">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10">
                  <span className="material-symbols-outlined text-[16px] text-primary">smart_toy</span>
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-bold text-on-surface">{conv.seatNo}</span>
                    <span className="rounded-full bg-secondary/10 px-2 py-0.5 text-[10px] font-medium text-secondary">
                      {skillLabels[conv.skill]}
                    </span>
                  </div>
                  <p className="mt-0.5 truncate text-xs text-on-surface-variant">{conv.summary}</p>
                </div>
                <span className="shrink-0 text-[10px] text-on-surface-variant/60">
                  {new Date(conv.createdAt).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })}
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* Fault Tickets */}
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">故障工单</h3>
          <div className="space-y-3">
            {tickets.map((ticket) => {
              const isResolved = ticket.status === "resolved";
              const isProgress = ticket.status === "in_progress";
              return (
                <div key={ticket.id} className="flex items-center gap-3 rounded-lg bg-surface-low/50 p-3">
                  <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${isResolved ? "bg-success/10" : isProgress ? "bg-chart-5/10" : "bg-destructive/10"}`}>
                    <span className={`material-symbols-outlined text-[16px] ${isResolved ? "text-success" : isProgress ? "text-chart-5" : "text-destructive"}`}>
                      {isResolved ? "check_circle" : isProgress ? "autorenew" : "error"}
                    </span>
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-bold text-on-surface">{ticket.seatNo}</span>
                      <span className="text-[10px] text-on-surface-variant">{ticket.machineId}</span>
                    </div>
                    <p className="mt-0.5 text-xs text-on-surface-variant">{ticket.issue}</p>
                  </div>
                  {ticket.assignee && (
                    <span className="shrink-0 text-[10px] text-on-surface-variant">{ticket.assignee}</span>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
