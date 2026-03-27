import type { ServiceHealth } from "@/types";

const statusStyle = {
  healthy: { label: "正常", dot: "bg-success", text: "text-success" },
  degraded: { label: "降级", dot: "bg-chart-1", text: "text-chart-1" },
  down: { label: "异常", dot: "bg-destructive", text: "text-destructive" },
};

export function ServiceStatusCard({ service }: { service: ServiceHealth }) {
  const s = statusStyle[service.status];
  return (
    <div className="glass flex items-center gap-4 rounded-xl bg-surface-mid/60 px-5 py-4">
      <div className={`h-2.5 w-2.5 rounded-full ${s.dot}`} />
      <div className="flex-1">
        <div className="flex items-center gap-2">
          <span className="text-sm font-bold text-on-surface">{service.name}</span>
          <span className={`text-xs font-medium ${s.text}`}>{s.label}</span>
        </div>
        {service.detail && (
          <p className="mt-0.5 text-xs text-on-surface-variant">{service.detail}</p>
        )}
      </div>
      {service.latency !== undefined && (
        <span className="text-xs text-on-surface-variant">{service.latency}ms</span>
      )}
    </div>
  );
}
