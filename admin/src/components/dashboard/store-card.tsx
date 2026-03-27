import type { Store } from "@/types";

const statusMap = {
  online: { label: "在线", color: "bg-success" },
  offline: { label: "离线", color: "bg-on-surface-variant" },
  maintenance: { label: "维护中", color: "bg-chart-5" },
};

export function StoreCard({ store }: { store: Store }) {
  const s = statusMap[store.status];
  return (
    <div className="neon-path glass relative overflow-hidden rounded-2xl bg-surface-mid/60 p-6 transition-all hover:bg-surface-high/60">
      <div className="flex items-start justify-between">
        <div>
          <h3 className="text-sm font-bold text-on-surface">{store.name}</h3>
          <p className="mt-0.5 text-xs text-on-surface-variant">{store.city}</p>
        </div>
        <div className="flex items-center gap-1.5">
          <span className={`h-2 w-2 rounded-full ${s.color}`} />
          <span className="text-xs text-on-surface-variant">{s.label}</span>
        </div>
      </div>
      {store.status === "online" ? (
        <div className="mt-5 grid grid-cols-2 gap-4">
          <div>
            <p className="text-[10px] text-on-surface-variant">上座率</p>
            <p className="text-lg font-black text-on-surface">{store.occupancy}%</p>
          </div>
          <div>
            <p className="text-[10px] text-on-surface-variant">今日营收</p>
            <p className="text-lg font-black text-on-surface">¥{store.revenueToday.toLocaleString()}</p>
          </div>
          <div>
            <p className="text-[10px] text-on-surface-variant">AI 对话</p>
            <p className="text-lg font-black text-on-surface">{store.conversationsToday}</p>
          </div>
          <div>
            <p className="text-[10px] text-on-surface-variant">机位</p>
            <p className="text-lg font-black text-on-surface">{store.machines} 台</p>
          </div>
        </div>
      ) : (
        <div className="mt-5 flex items-center gap-2 text-sm text-on-surface-variant">
          <span className="material-symbols-outlined text-[18px]">construction</span>
          设备维护中
        </div>
      )}
    </div>
  );
}
