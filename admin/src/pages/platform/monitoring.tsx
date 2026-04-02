import { Header } from "@/components/layout/header";
import { useApi } from "@/hooks/use-api";
import { checkHealth } from "@/lib/api";
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip } from "recharts";

const tooltipStyle = {
  background: "#191f2f",
  border: "1px solid rgba(70,69,84,0.3)",
  borderRadius: "0.5rem",
  color: "#dce2f7",
  fontSize: 12,
};

// Mock latency history (暂无历史数据 API)
const latencyHistory = Array.from({ length: 24 }, (_, i) => ({
  time: `${i}:00`,
  ollama: Math.round(200 + Math.sin(i / 4) * 80 + Math.random() * 40),
  dify: Math.round(100 + Math.sin(i / 3) * 30 + Math.random() * 20),
}));

type HealthStatus = "healthy" | "degraded" | "down";

const statusDot: Record<HealthStatus, string> = {
  healthy: "bg-success",
  degraded: "bg-chart-1",
  down: "bg-destructive",
};

const statusLabel: Record<HealthStatus, string> = {
  healthy: "正常",
  degraded: "降级",
  down: "离线",
};

export default function MonitoringPage() {
  // 真实健康检查
  const health = useApi(async () => {
    const services = ["billing", "maintenance", "menu", "memory"] as const;
    const results = await Promise.allSettled(
      services.map(async (name) => {
        const start = Date.now();
        const data = await checkHealth(name);
        const latency = Date.now() - start;
        return { name, status: (data.status === "ok" ? "healthy" : "degraded") as HealthStatus, latency };
      })
    );

    return results.map((r, i) => {
      if (r.status === "fulfilled") return r.value;
      return { name: services[i], status: "down" as HealthStatus, latency: 0 };
    });
  });

  const services = health.data ?? [];

  return (
    <div className="pb-8">
      <Header title="服务监控" subtitle="后端服务运行状态" />

      {/* Service Cards */}
      <div className="grid grid-cols-1 gap-5 px-8 md:grid-cols-2 xl:grid-cols-4 mb-8">
        {health.loading ? (
          <div className="col-span-4 text-center text-sm text-on-surface-variant/40 py-8">检测服务状态中...</div>
        ) : (
          services.map((s) => (
            <div key={s.name} className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
              <div className="flex items-center justify-between mb-4">
                <span className="text-lg font-black text-on-surface">{s.name}</span>
                <span className={`h-3 w-3 rounded-full ${statusDot[s.status]}`} />
              </div>
              <div className="space-y-2">
                <div className="flex justify-between text-xs">
                  <span className="text-on-surface-variant">状态</span>
                  <span className="font-bold text-on-surface">{statusLabel[s.status]}</span>
                </div>
                <div className="flex justify-between text-xs">
                  <span className="text-on-surface-variant">延迟</span>
                  <span className="font-bold text-on-surface">{s.latency}ms</span>
                </div>
              </div>
            </div>
          ))
        )}
      </div>

      {health.error && (
        <div className="mx-8 mb-4 rounded-lg bg-destructive/10 px-4 py-2 text-xs text-destructive">
          健康检查失败: {health.error}
        </div>
      )}

      {/* Latency Chart */}
      <div className="px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">24 小时推理延迟（模拟）</h3>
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
