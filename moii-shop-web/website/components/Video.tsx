import { VIDEO } from "@/lib/constants";

export function Video() {
  return (
    <section id="video" className="relative z-10 py-24">
      <div className="max-w-page mx-auto px-6">
        <div className="text-center mb-12">
          <h2 className="h-display text-[40px] sm:text-[48px] mb-6">
            {VIDEO.title}
          </h2>
          <p className="text-[18px] text-mute max-w-[640px] mx-auto">
            {VIDEO.description}
          </p>
        </div>

        <div className="relative bg-black/50 rounded-2xl overflow-hidden border border-white/[0.08] aspect-video max-w-4xl mx-auto">
          <iframe
            src={VIDEO.placeholder}
            title="MOII 店长版演示"
            className="w-full h-full"
            frameBorder="0"
            allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
            allowFullScreen
          />
        </div>

        <div className="mt-12 text-center">
          <p className="text-sm text-dim">
            视频加载中...请确保网络连接正常。
          </p>
        </div>
      </div>
    </section>
  );
}
