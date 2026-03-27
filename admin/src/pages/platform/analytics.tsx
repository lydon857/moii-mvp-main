import { Header } from "@/components/layout/header";
import { STORES } from "@/lib/mock-data";
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip } from "recharts";

const tooltipStyle = {
  background: "#191f2f",
  border: "1px solid rgba(70,69,84,0.3)",
  borderRadius: "0.5rem",
  color: "#dce2f7",
  fontSize: 12,
};

const storeData = STORES.filter((s) => s.status === "online").map((s) => ({
  name: s.name.split("·")[1]?.trim() || s.name,
  revenue: s.revenueToday,
  conversations: s.conversationsToday,
  occupancy: s.occupancy,
}));

const weeklyTrend = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"].map((day, i) => ({
  day,
  revenue: Math.round(25000 + Math.sin(i / 2) * 8000 + (i >= 5 ? 10000 : 0) + Math.random() * 3000),
}));

export default function AnalyticsPage() {
  const totalRevenue = STORES.reduce((s, st) => s + st.revenueToday, 0);
  const totalConv = STORES.reduce((s, st) => s + st.conversationsToday, 0);

  return (
    <div className="pb-8">
      <Header title="数据分析" subtitle="跨门店经营数据" />

      {/* Revenue comparison */}
      <div className="px-8 mb-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-1 text-sm font-bold text-on-surface">门店营收对比</h3>
          <p className="mb-4 text-xs text-on-surface-variant">今日总营收 ¥{totalRevenue.toLocaleString()}</p>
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

      {/* AI Conversations comparison */}
      <div className="px-8 mb-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-1 text-sm font-bold text-on-surface">AI 对话量对比</h3>
          <p className="mb-4 text-xs text-on-surface-variant">今日总对话 {totalConv} 次</p>
          <ResponsiveContainer width="100%" height={280}>
            <BarChart data={storeData} barSize={32}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(70,69,84,0.2)" />
              <XAxis dataKey="name" tick={{ fill: "#c7c4d7", fontSize: 11 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: "#c7c4d7", fontSize: 11 }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={tooltipStyle} />
              <Bar dataKey="conversations" fill="#adc6ff" radius={[6, 6, 0, 0]} name="对话数" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Weekly Trend */}
      <div className="px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">本周营收趋势（全平台）</h3>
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
