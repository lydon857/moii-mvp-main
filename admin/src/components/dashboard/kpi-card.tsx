interface KPICardProps {
  title: string;
  value: string;
  icon: string;
  trend?: number;
  alert?: boolean;
}

export function KPICard({ title, value, icon, trend, alert }: KPICardProps) {
  return (
    <div className="neon-path glass relative overflow-hidden rounded-2xl bg-surface-mid/60 p-6">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs font-medium tracking-wider text-on-surface-variant">{title}</p>
          <p className={`mt-2 text-3xl font-black tracking-tight ${alert ? "text-destructive" : "text-on-surface"}`}>
            {value}
          </p>
          {trend !== undefined && (
            <p className={`mt-1 text-xs font-medium ${trend >= 0 ? "text-success" : "text-destructive"}`}>
              <span className="material-symbols-outlined text-[14px] align-middle">
                {trend >= 0 ? "trending_up" : "trending_down"}
              </span>{" "}
              {trend >= 0 ? "+" : ""}{trend}% vs 昨日
            </p>
          )}
        </div>
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary/10">
          <span className="material-symbols-outlined text-primary">{icon}</span>
        </div>
      </div>
    </div>
  );
}
