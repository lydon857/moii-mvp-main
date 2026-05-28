import { TESTIMONIALS } from "@/lib/constants";

export function Testimonials() {
  return (
    <section id="testimonials" className="relative z-10 py-24">
      <div className="max-w-page mx-auto px-6">
        <div className="text-center mb-16">
          <h2 className="h-display text-[40px] sm:text-[48px] mb-6">
            客户见证
          </h2>
          <p className="text-[18px] text-mute max-w-[640px] mx-auto">
            来自数百位店长的真实反馈，看他们如何通过 MOII 实现增收和降本。
          </p>
        </div>

        <div className="grid md:grid-cols-2 lg:grid-cols-4 gap-6">
          {TESTIMONIALS.map((testimonial, idx) => (
            <div
              key={idx}
              className="feature-card p-6 flex flex-col"
            >
              {/* 头像 */}
              <div className="flex items-center gap-3 mb-4">
                <div
                  className={`w-12 h-12 rounded-full ${testimonial.bgColor} flex items-center justify-center text-white font-bold text-lg`}
                >
                  {testimonial.avatar}
                </div>
                <div>
                  <div className="font-semibold text-white text-sm">
                    {testimonial.name}
                  </div>
                  <div className="text-xs text-dim">{testimonial.title}</div>
                </div>
              </div>

              {/* 引用 */}
              <p className="text-sm text-mute leading-relaxed flex-1">
                &quot;{testimonial.quote}&quot;
              </p>

              {/* 星级 */}
              <div className="flex gap-1 mt-4 text-yellow-400">
                {[...Array(5)].map((_, i) => (
                  <span key={i}>⭐</span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
