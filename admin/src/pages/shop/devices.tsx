import { useMemo, useState } from "react";
import { Header } from "@/components/layout/header";
import { generatePCGrid, getFaultTickets } from "@/lib/mock-data";
import type { PC } from "@/types";

const statusConfig = {
  available: { label: "空闲", color: "bg-success", ring: "ring-success/30" },
  occupied: { label: "使用中", color: "bg-chart-4", ring: "ring-chart-4/30" },
  fault: { label: "故障", color: "bg-destructive", ring: "ring-destructive/30" },
  offline: { label: "离线", color: "bg-on-surface-variant/30", ring: "ring-on-surface-variant/10" },
};

const ticketStatusStyle = {
  pending: { label: "待处理", bg: "bg-destructive/10", text: "text-destructive" },
  in_progress: { label: "处理中", bg: "bg-chart-5/10", text: "text-chart-5" },
  resolved: { label: "已解决", bg: "bg-success/10", text: "text-success" },
};

export default function DevicesPage() {
  const pcs = useMemo(() => generatePCGrid(120), []);
  const tickets = getFaultTickets();
  const [selected, setSelected] = useState<PC | null>(null);

  const counts = useMemo(() => {
    const c = { available: 0, occupied: 0, fault: 0, offline: 0 };
    pcs.forEach((pc) => c[pc.status]++);
    return c;
  }, [pcs]);

  return (
    <div className="pb-8">
      <Header title="设备管理" subtitle="观音桥店 · 120 台机位" />

      {/* Status Legend */}
      <div className="flex flex-wrap gap-6 px-8 mb-6">
        {(Object.keys(statusConfig) as Array<keyof typeof statusConfig>).map((key) => (
          <div key={key} className="flex items-center gap-2 text-xs">
            <span className={`h-3 w-3 rounded-sm ${statusConfig[key].color}`} />
            <span className="text-on-surface-variant">{statusConfig[key].label}</span>
            <span className="font-bold text-on-surface">{counts[key]}</span>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-6 px-8 xl:grid-cols-3">
        {/* PC Grid */}
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6 xl:col-span-2">
          <h3 className="mb-4 text-sm font-bold text-on-surface">机位总览</h3>
          <div className="grid grid-cols-10 gap-1.5 sm:gap-2">
            {pcs.map((pc) => {
              const cfg = statusConfig[pc.status];
              const isSelected = selected?.id === pc.id;
              return (
                <button
                  key={pc.id}
                  onClick={() => setSelected(isSelected ? null : pc)}
                  className={`flex aspect-square items-center justify-center rounded-lg text-[10px] font-bold transition-all ${cfg.color}/20 hover:${cfg.color}/40 ${
                    isSelected ? `ring-2 ${cfg.ring} scale-110` : ""
                  }`}
                  title={`${pc.seatNo} - ${cfg.label}`}
                >
                  <span className={`h-2 w-2 rounded-full ${cfg.color}`} />
                </button>
              );
            })}
          </div>
        </div>

        {/* Detail Panel */}
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">
            {selected ? `${selected.seatNo} 详情` : "选择机位查看详情"}
          </h3>
          {selected ? (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-lg bg-surface-low/50 p-3">
                  <p className="text-[10px] text-on-surface-variant">机器编号</p>
                  <p className="text-sm font-bold text-on-surface">{selected.machineId}</p>
                </div>
                <div className="rounded-lg bg-surface-low/50 p-3">
                  <p className="text-[10px] text-on-surface-variant">状态</p>
                  <div className="flex items-center gap-1.5 mt-0.5">
                    <span className={`h-2 w-2 rounded-full ${statusConfig[selected.status].color}`} />
                    <span className="text-sm font-bold text-on-surface">{statusConfig[selected.status].label}</span>
                  </div>
                </div>
              </div>
              {selected.status === "occupied" && (
                <>
                  <div className="rounded-lg bg-surface-low/50 p-3">
                    <p className="text-[10px] text-on-surface-variant">当前用户</p>
                    <p className="text-sm font-bold text-on-surface">{selected.currentUser}</p>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded-lg bg-surface-low/50 p-3">
                      <p className="text-[10px] text-on-surface-variant">CPU</p>
                      <p className="text-sm font-bold text-on-surface">{selected.cpu}%</p>
                      <div className="mt-1 h-1 rounded-full bg-surface-highest">
                        <div className="h-1 rounded-full primary-gradient" style={{ width: `${selected.cpu}%` }} />
                      </div>
                    </div>
                    <div className="rounded-lg bg-surface-low/50 p-3">
                      <p className="text-[10px] text-on-surface-variant">内存</p>
                      <p className="text-sm font-bold text-on-surface">{selected.memory}%</p>
                      <div className="mt-1 h-1 rounded-full bg-surface-highest">
                        <div className="h-1 rounded-full bg-tertiary" style={{ width: `${selected.memory}%` }} />
                      </div>
                    </div>
                  </div>
                  <div className="rounded-lg bg-surface-low/50 p-3">
                    <p className="text-[10px] text-on-surface-variant">IP 地址</p>
                    <p className="text-sm font-mono text-on-surface">{selected.ip}</p>
                  </div>
                </>
              )}
            </div>
          ) : (
            <div className="flex h-40 items-center justify-center text-sm text-on-surface-variant/40">
              <span className="material-symbols-outlined mr-2 text-2xl">touch_app</span>
              点击左侧网格中的机位
            </div>
          )}
        </div>
      </div>

      {/* Fault Tickets Table */}
      <div className="mt-8 px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          <h3 className="mb-4 text-sm font-bold text-on-surface">故障工单</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-outline-variant/10 text-left text-xs text-on-surface-variant">
                  <th className="pb-3 pr-4">工单号</th>
                  <th className="pb-3 pr-4">座位</th>
                  <th className="pb-3 pr-4">机器</th>
                  <th className="pb-3 pr-4">问题描述</th>
                  <th className="pb-3 pr-4">报修时间</th>
                  <th className="pb-3 pr-4">状态</th>
                  <th className="pb-3">处理人</th>
                </tr>
              </thead>
              <tbody>
                {tickets.map((t) => {
                  const s = ticketStatusStyle[t.status];
                  return (
                    <tr key={t.id} className="border-b border-outline-variant/5">
                      <td className="py-3 pr-4 font-mono font-bold text-on-surface">{t.id}</td>
                      <td className="py-3 pr-4 text-on-surface">{t.seatNo}</td>
                      <td className="py-3 pr-4 text-on-surface-variant">{t.machineId}</td>
                      <td className="py-3 pr-4 text-on-surface">{t.issue}</td>
                      <td className="py-3 pr-4 text-on-surface-variant">
                        {new Date(t.reportedAt).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })}
                      </td>
                      <td className="py-3 pr-4">
                        <span className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${s.bg} ${s.text}`}>
                          {s.label}
                        </span>
                      </td>
                      <td className="py-3 text-on-surface-variant">{t.assignee || "—"}</td>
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
