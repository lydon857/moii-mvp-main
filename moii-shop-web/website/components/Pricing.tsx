"use client";

import { PRICING_PLANS } from "@/lib/constants";

export function Pricing() {
  return (
    <section id="pricing" className="relative z-10 py-24">
      <div className="max-w-page mx-auto px-6">
        <div className="text-center mb-16">
          <h2 className="h-display text-[40px] sm:text-[48px] mb-6">
            透明定价
          </h2>
          <p className="text-[18px] text-mute max-w-[640px] mx-auto">
            选择适合您的方案，按需扩展。所有方案都包含 30 天免费试用。
          </p>
        </div>

        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
          {PRICING_PLANS.map((plan, idx) => (
            <div
              key={idx}
              className={`pricing-card ${plan.featured ? "featured" : ""}`}
            >
              {plan.featured && (
                <div className="badge-premium">
                  ⭐ 最受欢迎
                </div>
              )}

              <h3 className="text-2xl font-bold mb-2">{plan.name}</h3>
              <p className="text-sm text-dim mb-6">{plan.description}</p>

              <div className="mb-8">
                <div className="flex items-baseline gap-2 mb-2">
                  <span className="text-4xl font-bold blue-text">
                    {plan.price}
                  </span>
                  {plan.period && <span className="text-sm text-dim">/ {plan.period}</span>}
                </div>
                {plan.price !== "定制" && (
                  <p className="text-xs text-faint">首月 50% 优惠</p>
                )}
              </div>

              <button className="btn-primary w-full mb-8">
                {plan.cta}
              </button>

              <div className="space-y-4 pt-8 border-t border-white/[0.08]">
                {plan.features.map((feature, fidx) => (
                  <div key={fidx} className="flex items-start gap-3">
                    <span className="text-cyan mt-0.5">✓</span>
                    <span className="text-sm">{feature}</span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>

        <div className="mt-12 text-center">
          <p className="text-sm text-dim">
            需要更多信息？
            <a href="#trial" className="text-blue hover:text-blue-light transition">
              {" "}
              联系我们
            </a>
          </p>
        </div>
      </div>
    </section>
  );
}
