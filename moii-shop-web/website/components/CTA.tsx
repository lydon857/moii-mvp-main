import { CTA_BAND } from "@/lib/constants";

export function CTA() {
  return (
    <section className="relative z-10 py-24">
      <div className="max-w-page mx-auto px-6">
        <div className="relative overflow-hidden rounded-3xl p-12 sm:p-16 lg:p-20 text-center">
          {/* 背景渐变 */}
          <div className="absolute inset-0 bg-gradient-to-r from-blue-500/10 via-violet-500/10 to-cyan-500/10 border border-blue-500/25 rounded-3xl" />

          {/* 装饰光球 */}
          <div className="absolute top-0 left-0 w-96 h-96 bg-blue-500/20 rounded-full blur-3xl -translate-x-1/2 -translate-y-1/2" />
          <div className="absolute bottom-0 right-0 w-96 h-96 bg-violet-500/20 rounded-full blur-3xl translate-x-1/2 translate-y-1/2" />

          {/* 内容 */}
          <div className="relative z-10">
            <h2 className="h-display text-[36px] sm:text-[44px] mb-4">
              {CTA_BAND.title}
            </h2>
            <p className="text-[16px] text-mute max-w-[540px] mx-auto mb-10">
              {CTA_BAND.description}
            </p>
            <a href="#trial" className="btn-primary btn-lg inline-block">
              {CTA_BAND.cta} <span>→</span>
            </a>
          </div>
        </div>
      </div>
    </section>
  );
}
