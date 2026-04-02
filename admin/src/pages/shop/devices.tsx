import { useMemo, useState } from "react";
import { Header } from "@/components/layout/header";
import { useApi } from "@/hooks/use-api";
import { getAllMachineStatuses, getSession } from "@/lib/api";
import type { PCStatus } from "@/types";

const ALL_MACHINE_IDS = Array.from({ length: 120 }, (_, i) => `PC${String(i + 1).padStart(3, "0")}`);

const statusConfig = {
  available: { label: "空闲", color: "bg-success", ring: "ring-success/30" },
  occupied: { label: "使用中", color: "bg-chart-4", ring: "ring-chart-4/30" },
  fault: { label: "故障", color: "bg-destructive", ring: "ring-destructive/30" },
  offline: { label: "离线", color: "bg-on-surface-variant/30", ring: "ring-on-surface-variant/10" },
};

interface MachineInfo {
  machineId: string;
  status: PCStatus;
  ip?: string;
  cpu?: string;
  memory?: string;
  username?: string;
  zone?: string;
  duration?: number;
}

export default function DevicesPage() {
  const [selected, setSelected] = useState<MachineInfo | null>(null);
  const [selectedSession, setSelectedSession] = useState<any>(null);

  // 从 maintenance API 获取所有机器状态
  const machines = useApi(async () => {
    const results = await getAllMachineStatuses(ALL_MACHINE_IDS);
    return results.map((m): MachineInfo => {
      const rawStatus = (m as any).status ?? "unknown";
      let status: PCStatus = "offline";
      if (rawStatus === "online") status = "available"; // 默认空闲，下面通过 session 判断 occupied
      else if (rawStatus === "fault") status = "fault";
      else status = "offline";
      return {
        machineId: m.machineId,
        status,
        ip: (m as any).ip,
        cpu: (m as any).cpu,
        memory: (m as any).memory,
      };
    });
  });

  // 抽样查会话（判断哪些机器有人在用）
  const sessions = useApi(async () => {
    const sampleIds = ALL_MACHINE_IDS.slice(0, 30); // 抽样前30台
    const results = await Promise.allSettled(sampleIds.map((id) => getSession(id)));
    const onlineMap: Record<string, any> = {};
    results.forEach((r, i) => {
      if (r.status === "fulfilled" && r.value.status === "online") {
        onlineMap[sampleIds[i]] = r.value;
      }
    });
    return onlineMap;
  });

  // 合并状态：maintenance 说在线 + billing 说有会话 → occupied
  const pcs = useMemo(() => {
    if (!machines.data) return [];
    const sessionMap = sessions.data ?? {};
    return machines.data.map((m) => {
      if (m.status === "available" && sessionMap[m.machineId]) {
        return { ...m, status: "occupied" as PCStatus, username: sessionMap[m.machineId].username };
      }
      return m;
    });
  }, [machines.data, sessions.data]);

  const counts = useMemo(() => {
    const c = { available: 0, occupied: 0, fault: 0, offline: 0 };
    pcs.forEach((pc) => c[pc.status]++);
    return c;
  }, [pcs]);

  const faultDevices = pcs.filter((pc) => pc.status === "fault");

  const handleSelect = async (pc: MachineInfo) => {
    setSelected(pc);
    // 查询该机器的实时会话
    try {
      const session = await getSession(pc.machineId);
      setSelectedSession(session);
    } catch {
      setSelectedSession(null);
    }
  };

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

      {machines.loading && (
        <div className="px-8 mb-4 text-xs text-on-surface-variant">加载设备状态中...</div>
      )}
      {machines.error && (
        <div className="mx-8 mb-4 rounded-lg bg-destructive/10 px-4 py-2 text-xs text-destructive">
          设备状态加载失败: {machines.error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 px-8 xl:grid-cols-3">
        {/* PC Grid */}
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6 xl:col-span-2">
          <h3 className="mb-4 text-sm font-bold text-on-surface">机位总览</h3>
          <div className="grid grid-cols-10 gap-1.5 sm:gap-2">
            {pcs.map((pc) => {
              const cfg = statusConfig[pc.status];
              const isSelected = selected?.machineId === pc.machineId;
              return (
                <button
                  key={pc.machineId}
                  onClick={() => handleSelect(pc)}
                  className={`flex aspect-square items-center justify-center rounded-lg text-[10px] font-bold transition-all ${cfg.color}/20 hover:${cfg.color}/40 ${
                    isSelected ? `ring-2 ${cfg.ring} scale-110` : ""
                  }`}
                  title={`${pc.machineId} - ${cfg.label}`}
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
            {selected ? `${selected.machineId} 详情` : "选择机位查看详情"}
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
              {selected.ip && (
                <div className="rounded-lg bg-surface-low/50 p-3">
                  <p className="text-[10px] text-on-surface-variant">IP 地址</p>
                  <p className="text-sm font-mono text-on-surface">{selected.ip}</p>
                </div>
              )}
              {selected.cpu && (
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-lg bg-surface-low/50 p-3">
                    <p className="text-[10px] text-on-surface-variant">CPU</p>
                    <p className="text-sm font-bold text-on-surface">{selected.cpu}</p>
                  </div>
                  <div className="rounded-lg bg-surface-low/50 p-3">
                    <p className="text-[10px] text-on-surface-variant">内存</p>
                    <p className="text-sm font-bold text-on-surface">{selected.memory}</p>
                  </div>
                </div>
              )}
              {selectedSession?.status === "online" && (
                <div className="rounded-lg bg-surface-low/50 p-3">
                  <p className="text-[10px] text-on-surface-variant">当前用户</p>
                  <p className="text-sm font-bold text-on-surface">{selectedSession.username ?? "—"}</p>
                  <p className="text-[10px] text-on-surface-variant mt-1">
                    {selectedSession.zone} · 已上机 {selectedSession.duration_minutes} 分钟
                  </p>
                </div>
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

      {/* Fault Devices */}
      {faultDevices.length > 0 && (
        <div className="mt-8 px-8">
          <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
            <h3 className="mb-4 text-sm font-bold text-on-surface">故障设备</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-outline-variant/10 text-left text-xs text-on-surface-variant">
                    <th className="pb-3 pr-4">机器编号</th>
                    <th className="pb-3 pr-4">IP</th>
                    <th className="pb-3">状态</th>
                  </tr>
                </thead>
                <tbody>
                  {faultDevices.map((d) => (
                    <tr key={d.machineId} className="border-b border-outline-variant/5">
                      <td className="py-3 pr-4 font-mono font-bold text-on-surface">{d.machineId}</td>
                      <td className="py-3 pr-4 text-on-surface-variant">{d.ip ?? "—"}</td>
                      <td className="py-3">
                        <span className="inline-flex rounded-full bg-destructive/10 px-2 py-0.5 text-[10px] font-bold text-destructive">
                          故障
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
