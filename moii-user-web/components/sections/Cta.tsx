export function Cta() {
  return (
    <section id="cta" className="relative z-10 py-32">
      <div className="max-w-5xl mx-auto px-6">
        <div className="card p-16 text-center relative overflow-hidden">
          <div className="cta-bg-img" />
          <div className="glow-blob bg-[#4D8BFF] w-[500px] h-[300px] -top-20 left-1/2 -translate-x-1/2" />
          <div className="glow-blob bg-[#8B5CF6] w-[300px] h-[200px] bottom-0 right-0" />
          <div
            className="absolute inset-0 opacity-40 pointer-events-none"
            style={{
              backgroundImage:
                "linear-gradient(rgba(77,139,255,0.08) 1px, transparent 1px), linear-gradient(90deg, rgba(77,139,255,0.08) 1px, transparent 1px)",
              backgroundSize: "32px 32px",
            }}
          />

          <div className="relative">
            <div className="chip mb-6 inline-flex">
              <span className="chip-dot" />
              MOII alpha 内测 · 3 家试点店
            </div>
            <h2 className="h-display text-[48px] md:text-[68px] mb-6 max-w-3xl mx-auto leading-[1.05]">
              下次去电竞馆，
              <span className="magic-text">叫它 MOII</span>
            </h2>
            <p className="text-[18px] text-mute lead mb-12 max-w-2xl mx-auto">
              不用下载、不用注册。坐到机位上，跟桌宠打个招呼，MOII 就接上了。
            </p>
            <div className="flex flex-wrap gap-4 justify-center">
              <a href="#features" className="btn-primary">
                看看能干啥 <span>→</span>
              </a>
              <a href="#channels" className="btn-ghost">
                了解 MOII 怎么用
              </a>
            </div>
            <div className="mt-12 text-xs text-faint mono">
              {"// 3 家试点电竞馆 5/31 同步上线"}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
