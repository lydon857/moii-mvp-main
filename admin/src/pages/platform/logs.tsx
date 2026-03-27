import { useState } from "react";
import { Header } from "@/components/layout/header";
import { getSystemLogs } from "@/lib/mock-data";
import type { LogLevel } from "@/types";

type LevelFilter = "all" | LogLevel;

const levelStyle = {
  info: { label: "INFO", color: "bg-chart-4/10 text-chart-4" },
  warn: { label: "WARN", color: "bg-chart-1/10 text-chart-1" },
  error: { label: "ERROR", color: "bg-destructive/10 text-destructive" },
};

const filters: { label: string; value: LevelFilter }[] = [
  { label: "全部", value: "all" },
  { label: "INFO", value: "info" },
  { label: "WARN", value: "warn" },
  { label: "ERROR", value: "error" },
];

export default function LogsPage() {
  const logs = getSystemLogs();
  const [filter, setFilter] = useState<LevelFilter>("all");

  const filtered = filter === "all" ? logs : logs.filter((l) => l.level === filter);

  return (
    <div className="pb-8">
      <Header title="日志中心" subtitle="系统运行日志" />

      {/* Stats */}
      <div className="flex gap-5 px-8 mb-6">
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">总日志</span>
          <p className="text-lg font-black text-on-surface">{logs.length}</p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">警告</span>
          <p className="text-lg font-black text-chart-1">{logs.filter((l) => l.level === "warn").length}</p>
        </div>
        <div className="glass rounded-xl bg-surface-mid/60 px-5 py-3">
          <span className="text-[10px] text-on-surface-variant">错误</span>
          <p className="text-lg font-black text-destructive">{logs.filter((l) => l.level === "error").length}</p>
        </div>
      </div>

      <div className="px-8">
        <div className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
          {/* Level Filter */}
          <div className="mb-5 flex gap-2">
            {filters.map((f) => (
              <button
                key={f.value}
                onClick={() => setFilter(f.value)}
                className={`rounded-lg px-4 py-1.5 text-xs font-bold transition-all ${
                  filter === f.value
                    ? "primary-gradient text-white shadow-lg shadow-[#6366F1]/20"
                    : "bg-surface-low text-on-surface-variant hover:bg-surface-high"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          {/* Log List */}
          <div className="space-y-2 font-mono text-xs">
            {filtered.map((log) => {
              const s = levelStyle[log.level];
              return (
                <div key={log.id} className="flex items-start gap-3 rounded-lg bg-surface-low/50 p-3">
                  <span className={`mt-0.5 shrink-0 rounded px-1.5 py-0.5 text-[10px] font-bold ${s.color}`}>
                    {s.label}
                  </span>
                  <span className="shrink-0 text-on-surface-variant/60">
                    {new Date(log.timestamp).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
                  </span>
                  <span className="shrink-0 text-primary/60">[{log.source}]</span>
                  <span className="text-on-surface">{log.message}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
