import { Header } from "@/components/layout/header";
import { KPICard } from "@/components/dashboard/kpi-card";
import { StoreCard } from "@/components/dashboard/store-card";
import { ServiceStatusCard } from "@/components/dashboard/service-status";
import { STORES, getSystemHealth } from "@/lib/mock-data";

export default function PlatformOverview() {
  const services = getSystemHealth();

  const onlineStores = STORES.filter((s) => s.status === "online");
  const totalMachines = STORES.reduce((sum, s) => sum + s.machines, 0);
  const onlineMachines = onlineStores.reduce((sum, s) => sum + s.machines, 0);
  const totalRevenue = onlineStores.reduce((sum, s) => sum + s.revenueToday, 0);
  const totalConversations = onlineStores.reduce((sum, s) => sum + s.conversationsToday, 0);
  const avgOccupancy = onlineStores.length > 0
    ? Math.round(onlineStores.reduce((sum, s) => sum + s.occupancy, 0) / onlineStores.length)
    : 0;

  return (
    <div className="pb-8">
      <Header title="全局概览" subtitle="8pclaw 平台运营总览" />

      {/* Global KPIs */}
      <div className="grid grid-cols-1 gap-5 px-8 sm:grid-cols-2 xl:grid-cols-4">
        <KPICard title="在线门店" value={`${onlineStores.length} / ${STORES.length}`} icon="storefront" />
        <KPICard title="平均上座率" value={`${avgOccupancy}%`} icon="event_seat" />
        <KPICard title="今日总营收" value={`¥${totalRevenue.toLocaleString()}`} icon="payments" trend={10.2} />
        <KPICard title="今日 AI 对话" value={String(totalConversations)} icon="smart_toy" trend={7.8} />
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
        <h2 className="mb-4 text-sm font-bold text-on-surface">系统健康</h2>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {services.map((service) => (
            <ServiceStatusCard key={service.name} service={service} />
          ))}
        </div>
      </div>

      {/* Machine Summary */}
      <div className="mt-8 px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">机位汇总</h3>
          <div className="grid grid-cols-2 gap-6 md:grid-cols-4">
            <div>
              <p className="text-[10px] tracking-wider text-on-surface-variant">总机位</p>
              <p className="text-2xl font-black text-on-surface">{totalMachines}</p>
            </div>
            <div>
              <p className="text-[10px] tracking-wider text-on-surface-variant">在线机位</p>
              <p className="text-2xl font-black text-on-surface">{onlineMachines}</p>
            </div>
            <div>
              <p className="text-[10px] tracking-wider text-on-surface-variant">总工单</p>
              <p className="text-2xl font-black text-on-surface">{STORES.reduce((sum, s) => sum + s.openTickets, 0)}</p>
            </div>
            <div>
              <p className="text-[10px] tracking-wider text-on-surface-variant">在线率</p>
              <p className="text-2xl font-black text-on-surface">{Math.round((onlineStores.length / STORES.length) * 100)}%</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
