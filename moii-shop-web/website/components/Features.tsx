import { FEATURES } from "@/lib/constants";

// 彩色图标背景颜色映射
const iconColors = ["blue", "violet", "cyan", "gold", "green", "orange"];

export function Features() {
  return (
    <section id="features" className="relative z-10 py-24">
      <div className="max-w-page mx-auto px-6">
        <div className="text-center mb-16">
          <h2 className="h-display text-[40px] sm:text-[48px] mb-6">
            核心功能
          </h2>
          <p className="text-[18px] text-mute max-w-[640px] mx-auto">
            MOII 店长版包含 6 大核心功能，帮助您智能运营、降本增效、提升用户体验。
          </p>
        </div>

        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
          {FEATURES.map((feature, idx) => (
            <div key={idx} className="feature-card">
              <div className={`feature-icon ${iconColors[idx]}`}>
                {feature.icon}
              </div>
              <h3 className="font-bold text-lg mb-3 text-white">
                {feature.title}
              </h3>
              <p className="text-sm text-dim leading-relaxed">
                {feature.description}
              </p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
