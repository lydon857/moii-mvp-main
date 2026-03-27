import { Header } from "@/components/layout/header";
import { getSystemHealth } from "@/lib/mock-data";
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip } from "recharts";

const tooltipStyle = {
  background: "#191f2f",
  border: "1px solid rgba(70,69,84,0.3)",
  borderRadius: "0.5rem",
  color: "#dce2f7",
  fontSize: 12,
};

// Mock latency history
const latencyHistory = Array.from({ length: 24 }, (_, i) => ({
  time: `${i}:00`,
  ollama: Math.round(200 + Math.sin(i / 4) * 80 + Math.random() * 40),
  dify: Math.round(100 + Math.sin(i / 3) * 30 + Math.random() * 20),
}));

const statusDot = {
  healthy: "bg-success",
  degraded: "bg-chart-1",
  down: "bg-destructive",
};

export default function MonitoringPage() {
  const services = getSystemHealth();

  return (
    <div className="pb-8">
      <Header title="模型监控" subtitle="AI 服务运行状态" />

      {/* Service Cards */}
      <div className="grid grid-cols-1 gap-5 px-8 md:grid-cols-2 xl:grid-cols-4 mb-8">
        {services.map((s) => (
          <div key={s.name} className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
            <div className="flex items-center justify-between mb-4">
              <span className="text-lg font-black text-on-surface">{s.name}</span>
              <span className={`h-3 w-3 rounded-full ${statusDot[s.status]}`} />
            </div>
            <div className="space-y-2">
              <div className="flex justify-between text-xs">
                <span className="text-on-surface-variant">延迟</span>
                <span className="font-bold text-on-surface">{s.latency}ms</span>
              </div>
              <div className="flex justify-between text-xs">
                <span className="text-on-surface-variant">详情</span>
                <span className="text-on-surface">{s.detail}</span>
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* Latency Chart */}
      <div className="px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">24 小时推理延迟</h3>
          <ResponsiveContainer width="100%" height={300}>
            <AreaChart data={latencyHistory}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(70,69,84,0.2)" />
              <XAxis dataKey="time" tick={{ fill: "#c7c4d7", fontSize: 11 }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fill: "#c7c4d7", fontSize: 11 }} axisLine={false} tickLine={false} />
              <Tooltip contentStyle={tooltipStyle} />
              <Area type="monotone" dataKey="ollama" stroke="#8083ff" fill="#8083ff" fillOpacity={0.1} strokeWidth={2} name="Ollama (ms)" />
              <Area type="monotone" dataKey="dify" stroke="#adc6ff" fill="#adc6ff" fillOpacity={0.1} strokeWidth={2} name="Dify (ms)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Model Info */}
      <div className="mt-8 px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">模型配置</h3>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="rounded-lg bg-surface-low/50 p-4">
              <p className="text-[10px] text-on-surface-variant mb-2">本地模型</p>
              <p className="text-sm font-bold text-on-surface">Qwen2.5-7B</p>
              <p className="text-xs text-on-surface-variant mt-1">Ollama · 7B 参数 · Q4_K_M 量化</p>
              <p className="text-xs text-on-surface-variant">显存占用 ~5.2GB</p>
            </div>
            <div className="rounded-lg bg-surface-low/50 p-4">
              <p className="text-[10px] text-on-surface-variant mb-2">云端备用</p>
              <p className="text-sm font-bold text-on-surface">通义千问 API</p>
              <p className="text-xs text-on-surface-variant mt-1">当本地模型响应超时时自动切换</p>
              <p className="text-xs text-on-surface-variant">超时阈值：3000ms</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
