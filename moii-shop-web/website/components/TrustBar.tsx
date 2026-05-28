import { TRUST_METRICS } from "@/lib/constants";

export function TrustBar() {
  return (
    <section className="relative z-10 py-20">
      <div className="max-w-page mx-auto px-6">
        <div className="grid md:grid-cols-2 lg:grid-cols-4 gap-0 bg-white/[0.02] border border-white/[0.08] rounded-2xl backdrop-blur-xl overflow-hidden">
          {TRUST_METRICS.map((metric, idx) => (
            <div
              key={idx}
              className={`py-8 px-6 text-center ${
                idx < TRUST_METRICS.length - 1 ? "border-r border-white/[0.08]" : ""
              } ${idx % 2 === 1 && idx < 2 ? "md:border-r-0" : ""} ${
                idx >= 2 && idx % 2 === 0 ? "lg:border-r" : ""
              }`}
            >
              <div className="text-4xl font-bold bg-gradient-to-r from-blue-400 via-violet-400 to-cyan-400 bg-clip-text text-transparent font-mono leading-none mb-2">
                {metric.number}
              </div>
              <div className="text-sm text-white/60">{metric.label}</div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
