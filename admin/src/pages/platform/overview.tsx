import { Header } from "@/components/layout/header";
import { KPICard } from "@/components/dashboard/kpi-card";
import { StoreCard } from "@/components/dashboard/store-card";
import { useApi } from "@/hooks/use-api";
import { checkHealth, getRevenueStats, getOccupancyStats } from "@/lib/api";
import { STORES } from "@/lib/mock-data";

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

const SAMPLE_CARDS = ["CARD001", "CARD002", "CARD003", "CARD004", "CARD005"];
const SAMPLE_MACHINES = Array.from({ length: 20 }, (_, i) => `PC${String(i + 1).padStart(3, "0")}`);

export default function PlatformOverview() {
  // 真实数据
  const revenue = useApi(() => getRevenueStats(SAMPLE_CARDS, 1));
  const occupancy = useApi(() => getOccupancyStats(SAMPLE_MACHINES));
  const health = useApi(async () => {
    const services = ["billing", "maintenance", "menu", "memory"] as const;
    const results = await Promise.allSettled(
      services.map(async (name) => {
        const start = Date.now();
        const data = await checkHealth(name);
        const latency = Date.now() - start;
        return {
          name,
          status: (data.status === "ok" ? "healthy" : "degraded") as HealthStatus,
          latency,
          detail: data.service,
        };
      })
    );
    return results.map((r, i) => {
      if (r.status === "fulfilled") return r.value;
      return { name: services[i], status: "down" as HealthStatus, latency: 0, detail: "无法连接" };
    });
  });

  const totalRevenue = revenue.data?.total ?? 0;
  const occRate = occupancy.data?.rate ?? 0;
  const services = health.data ?? [];
  const healthyCount = services.filter((s) => s.status === "healthy").length;

  return (
    <div className="pb-8">
      <Header title="全局概览" subtitle="8pclaw 平台运营总览" />

      {/* Global KPIs */}
      <div className="grid grid-cols-1 gap-5 px-8 sm:grid-cols-2 xl:grid-cols-4">
        <KPICard title="在线门店" value={`${STORES.filter((s) => s.status === "online").length} / ${STORES.length}`} icon="storefront" />
        <KPICard title="上座率" value={occupancy.loading ? "..." : `${occRate}%`} icon="event_seat" />
        <KPICard title="今日营收" value={revenue.loading ? "..." : `¥${totalRevenue.toLocaleString()}`} icon="payments" />
        <KPICard
          title="服务状态"
          value={health.loading ? "..." : `${healthyCount}/${services.length} 正常`}
          icon="monitor_heart"
          alert={healthyCount < services.length}
        />
      </div>

      {/* Store Grid */}
      <div className="mt-8 px-8">
        <h2 className="mb-4 text-sm font-bold text-on-surface">门店状态</h2>
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
          {STORES.map((store) => (
            <StoreCard key={store.id} store={store} />
          ))}
        </div>
      </div>

      {/* System Health */}
      <div className="mt-8 px-8">
        <h2 className="mb-4 text-sm font-bold text-on-surface">后端服务健康</h2>
        {health.loading ? (
          <div className="text-sm text-on-surface-variant/40 py-4">检测中...</div>
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
            {services.map((s) => (
              <div key={s.name} className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-5">
                <div className="flex items-center justify-between mb-3">
                  <span className="text-sm font-black text-on-surface">{s.name}</span>
                  <span className={`h-3 w-3 rounded-full ${statusDot[s.status]}`} />
                </div>
                <div className="flex justify-between text-xs">
                  <span className="text-on-surface-variant">状态</span>
                  <span className="font-bold text-on-surface">{statusLabel[s.status]}</span>
                </div>
                <div className="flex justify-between text-xs mt-1">
                  <span className="text-on-surface-variant">延迟</span>
                  <span className="font-bold text-on-surface">{s.latency}ms</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Machine Summary */}
      <div className="mt-8 px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">机位汇总</h3>
          <div className="grid grid-cols-2 gap-6 md:grid-cols-4">
            <div>
              <p className="text-[10px] tracking-wider text-on-surface-variant">总机位</p>
              <p className="text-2xl font-black text-on-surface">{STORES.reduce((sum, s) => sum + s.machines, 0)}</p>
            </div>
            <div>
              <p className="text-[10px] tracking-wider text-on-surface-variant">抽样在线</p>
              <p className="text-2xl font-black text-on-surface">{occupancy.data?.online ?? "..."}</p>
            </div>
            <div>
              <p className="text-[10px] tracking-wider text-on-surface-variant">今日消费笔数</p>
              <p className="text-2xl font-black text-on-surface">{revenue.data?.totalRecords ?? "..."}</p>
            </div>
            <div>
              <p className="text-[10px] tracking-wider text-on-surface-variant">在线率</p>
              <p className="text-2xl font-black text-on-surface">{occupancy.loading ? "..." : `${occRate}%`}</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
