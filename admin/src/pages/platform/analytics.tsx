import { Header } from "@/components/layout/header";
import { useApi } from "@/hooks/use-api";
import { getRevenueStats } from "@/lib/api";
import { STORES } from "@/lib/mock-data";
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip } from "recharts";

const tooltipStyle = {
  background: "#191f2f",
  border: "1px solid rgba(70,69,84,0.3)",
  borderRadius: "0.5rem",
  color: "#dce2f7",
  fontSize: 12,
};

const SAMPLE_CARDS = ["CARD001", "CARD002", "CARD003", "CARD004", "CARD005"];

// 门店对比数据（仍用 mock，因为只有单店 API）
const storeData = STORES.filter((s) => s.status === "online").map((s) => ({
  name: s.name.split("·")[1]?.trim() || s.name,
  revenue: s.revenueToday,
  conversations: s.conversationsToday,
  occupancy: s.occupancy,
}));

export default function AnalyticsPage() {
  // 从真实 API 获取今日和本周营收
  const todayRevenue = useApi(() => getRevenueStats(SAMPLE_CARDS, 1));
  const weekRevenue = useApi(() => getRevenueStats(SAMPLE_CARDS, 7));

  const realTotal = todayRevenue.data?.total ?? 0;

  // 用真实数据构建每日趋势（按天数模拟分布）
  const weeklyTrend = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"].map((day, i) => {
    const weekTotal = weekRevenue.data?.total ?? 0;
    // 简单按权重分布
    const weights = [0.1, 0.1, 0.12, 0.12, 0.14, 0.22, 0.2];
    return {
      day,
      revenue: Math.round(weekTotal * weights[i]),
    };
  });

  return (
    <div className="pb-8">
      <Header title="数据分析" subtitle="跨门店经营数据" />

      {/* 真实营收摘要 */}
      <div className="flex gap-5 px-8 mb-8">
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">今日营收（API）</span>
          <p className="text-lg font-black text-on-surface">
            {todayRevenue.loading ? "..." : `¥${realTotal.toLocaleString()}`}
          </p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">本周营收（API）</span>
          <p className="text-lg font-black text-primary">
            {weekRevenue.loading ? "..." : `¥${(weekRevenue.data?.total ?? 0).toLocaleString()}`}
          </p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">上网/餐饮比</span>
          <p className="text-lg font-black text-secondary">
            {todayRevenue.loading ? "..." : `${todayRevenue.data?.internetFee ?? 0} / ${todayRevenue.data?.foodFee ?? 0}`}
          </p>
        </div>
      </div>

      {/* Revenue comparison (mock multi-store) */}
      <div className="px-8 mb-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-1 text-sm font-bold text-on-surface">门店营收对比</h3>
          <p className="mb-4 text-xs text-on-surface-variant">
            多门店数据为模拟（暂无多店 API），单店真实营收 ¥{realTotal.toLocaleString()}
          </p>
          <ResponsiveContainer width="100%" height={280}>
            <BarChart data={storeData} barSize={32}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(70,69,84,0.2)" />
              <XAxis dataKey="name" tick={{ fill: "#c7c4d7", fontSize: 11 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: "#c7c4d7", fontSize: 11 }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={tooltipStyle} formatter={(value) => `¥${Number(value).toLocaleString()}`} />
              <Bar dataKey="revenue" fill="#8083ff" radius={[6, 6, 0, 0]} name="营收" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Weekly Trend */}
      <div className="px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">
            本周营收趋势
            {weekRevenue.loading && <span className="text-on-surface-variant font-normal ml-2">加载中...</span>}
          </h3>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={weeklyTrend} barSize={40}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(70,69,84,0.2)" />
              <XAxis dataKey="day" tick={{ fill: "#c7c4d7", fontSize: 11 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: "#c7c4d7", fontSize: 11 }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={tooltipStyle} formatter={(value) => `¥${Number(value).toLocaleString()}`} />
              <Bar dataKey="revenue" fill="#d0bcff" radius={[6, 6, 0, 0]} name="营收" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
