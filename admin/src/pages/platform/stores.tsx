import { Header } from "@/components/layout/header";
import { STORES } from "@/lib/mock-data";

const statusStyle = {
  online: { label: "运行中", dot: "bg-success", badge: "bg-success/10 text-success" },
  offline: { label: "离线", dot: "bg-on-surface-variant", badge: "bg-on-surface-variant/10 text-on-surface-variant" },
  maintenance: { label: "维护中", dot: "bg-chart-5", badge: "bg-chart-5/10 text-chart-5" },
};

export default function StoresPage() {
  return (
    <div className="pb-8">
      <Header title="门店管理" subtitle="5 家门店部署状态" />

      <div className="px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-outline-variant/10 text-left text-xs text-on-surface-variant">
                  <th className="pb-3 pr-4">门店名称</th>
                  <th className="pb-3 pr-4">城市</th>
                  <th className="pb-3 pr-4">机位数</th>
                  <th className="pb-3 pr-4">上座率</th>
                  <th className="pb-3 pr-4">今日营收</th>
                  <th className="pb-3 pr-4">AI 对话</th>
                  <th className="pb-3 pr-4">工单</th>
                  <th className="pb-3 pr-4">状态</th>
                  <th className="pb-3">最后心跳</th>
                </tr>
              </thead>
              <tbody>
                {STORES.map((store) => {
                  const s = statusStyle[store.status];
                  return (
                    <tr key={store.id} className="border-b border-outline-variant/5">
                      <td className="py-4 pr-4">
                        <div className="flex items-center gap-2">
                          <span className={`h-2 w-2 rounded-full ${s.dot}`} />
                          <span className="font-bold text-on-surface">{store.name}</span>
                        </div>
                      </td>
                      <td className="py-4 pr-4 text-on-surface-variant">{store.city}</td>
                      <td className="py-4 pr-4 text-on-surface">{store.machines}</td>
                      <td className="py-4 pr-4">
                        {store.status === "online" ? (
                          <div className="flex items-center gap-2">
                            <div className="h-1.5 w-16 rounded-full bg-surface-highest">
                              <div className="h-1.5 rounded-full primary-gradient" style={{ width: `${store.occupancy}%` }} />
                            </div>
                            <span className="text-xs font-bold text-on-surface">{store.occupancy}%</span>
                          </div>
                        ) : (
                          <span className="text-xs text-on-surface-variant">—</span>
                        )}
                      </td>
                      <td className="py-4 pr-4 font-mono font-bold text-on-surface">
                        {store.revenueToday > 0 ? `¥${store.revenueToday.toLocaleString()}` : "—"}
                      </td>
                      <td className="py-4 pr-4 text-on-surface">{store.conversationsToday || "—"}</td>
                      <td className="py-4 pr-4">
                        {store.openTickets > 0 ? (
                          <span className="rounded-full bg-destructive/10 px-2 py-0.5 text-[10px] font-bold text-destructive">
                            {store.openTickets}
                          </span>
                        ) : (
                          <span className="text-xs text-on-surface-variant">0</span>
                        )}
                      </td>
                      <td className="py-4 pr-4">
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${s.badge}`}>{s.label}</span>
                      </td>
                      <td className="py-4 text-xs text-on-surface-variant">
                        {new Date(store.lastHeartbeat).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
