import { HERO } from "@/lib/constants";

export function Hero() {
  return (
    <section className="relative z-10 pt-32 pb-24 overflow-hidden">
      <div className="max-w-page mx-auto px-6">
        <div className="grid lg:grid-cols-[1.2fr_1fr] gap-12 items-center">
          {/* LEFT */}
          <div>
            <div className="chip mb-7">
              <span className="chip-dot" />
              {HERO.chip}
            </div>
            <h1 className="h-display text-[44px] sm:text-[52px] lg:text-[60px] xl:text-[64px] mb-7">
              {HERO.headline}
            </h1>
            <p className="text-[18px] text-mute lead max-w-[580px] mb-10">
              {HERO.description}
            </p>
            <div className="flex flex-wrap gap-3 mb-12">
              <a href="#trial" className="btn-primary">
                {HERO.cta1} <span>→</span>
              </a>
              <a href="#video" className="btn-ghost">
                <span className="mono text-xs">▶</span>
                {HERO.cta2}
              </a>
            </div>

            {/* 数据统计 */}
            <div className="grid grid-cols-3 gap-6 max-w-[420px]">
              <div>
                <div className="text-[32px] blue-text font-bold mono leading-none">
                  500<span className="text-base ml-1">+</span>
                </div>
                <div className="text-xs text-dim mt-2">网吧在用</div>
              </div>
              <div>
                <div className="text-[32px] violet-text font-bold mono leading-none">
                  30<span className="text-base ml-1">%</span>
                </div>
                <div className="text-xs text-dim mt-2">均增收</div>
              </div>
              <div>
                <div className="text-[32px] cyan-text font-bold mono leading-none">
                  6<span className="text-base ml-1">个</span>
                </div>
                <div className="text-xs text-dim mt-2">核心功能</div>
              </div>
            </div>
          </div>

          {/* RIGHT - 仪表板展示 */}
          <div className="relative">
            <div className="glow-blob bg-[#4D8BFF] w-64 h-64 -top-10 -right-10" />
            <div className="glow-blob bg-[#8B5CF6] w-48 h-48 -bottom-10 -left-10" />

            <div className="dashboard-card p-6 relative space-y-4">
              {/* 仪表板快照 */}
              <div className="flex items-center justify-between pb-4 border-b border-white/[0.08]">
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full bg-[#4D8BFF]" />
                  <span className="text-xs text-dim">实时数据</span>
                </div>
                <div className="flex gap-1.5">
                  <div className="w-1.5 h-1.5 rounded-full bg-white/[0.2]" />
                  <div className="w-1.5 h-1.5 rounded-full bg-white/[0.2]" />
                  <div className="w-1.5 h-1.5 rounded-full bg-white/[0.2]" />
                </div>
              </div>

              {/* 关键指标 */}
              <div className="space-y-3">
                <div className="flex items-center justify-between text-sm">
                  <span className="text-dim">今日营收</span>
                  <span className="font-bold cyan-text">¥12,480</span>
                </div>
                <div className="flex items-center justify-between text-sm">
                  <span className="text-dim">上座率</span>
                  <span className="font-bold blue-text">87%</span>
                </div>
                <div className="flex items-center justify-between text-sm">
                  <span className="text-dim">新会员</span>
                  <span className="font-bold violet-text">23</span>
                </div>
              </div>

              {/* 告警 */}
              <div className="mt-4 pt-4 border-t border-white/[0.08]">
                <div className="flex items-center gap-2 px-3 py-2 bg-red/[0.1] rounded-lg border border-red/[0.3]">
                  <span className="text-xs">⚠</span>
                  <span className="text-xs text-red">8 号机温度过高</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
