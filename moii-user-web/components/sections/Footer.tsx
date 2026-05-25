export function Footer() {
  return (
    <footer className="relative z-10 border-t border-white/[0.06] mt-10">
      <div className="max-w-page mx-auto px-6 py-16">
        <div className="grid md:grid-cols-5 gap-12 mb-12">
          <div className="md:col-span-2">
            <div className="flex items-center gap-2.5 mb-5">
              <div className="logo-mark">M</div>
              <span className="text-[18px] font-bold">MOII</span>
            </div>
            <p className="text-sm text-mute lead max-w-sm mb-6">
              为电竞玩家打造的 AI 伙伴。住在电竞馆里，懂你也懂游戏，让上机这件事变得更轻松、更有趣。
            </p>
            <div className="text-xs text-faint mono">
              © 2026 MOII Technology · 蜀 ICP 备 XXXXXX 号
            </div>
          </div>

          <div>
            <div className="text-sm font-bold mb-4">产品</div>
            <ul className="space-y-3 text-sm text-mute">
              <li>
                <a href="#features" className="hover:text-white transition">
                  能干什么
                </a>
              </li>
              <li>
                <a href="#games" className="hover:text-white transition">
                  游戏宇宙
                </a>
              </li>
              <li>
                <a href="#skills" className="hover:text-white transition">
                  技能矩阵
                </a>
              </li>
              <li>
                <a href="#channels" className="hover:text-white transition">
                  在哪用
                </a>
              </li>
            </ul>
          </div>

          <div>
            <div className="text-sm font-bold mb-4">MOII 模态</div>
            <ul className="space-y-3 text-sm text-mute">
              <li>
                <a href="#channels" className="hover:text-white transition">
                  桌面机器人
                </a>
              </li>
              <li>
                <a href="#channels" className="hover:text-white transition">
                  语音对话
                </a>
              </li>
              <li>
                <a href="#channels" className="hover:text-white transition">
                  文字对话
                </a>
              </li>
              <li>
                <a href="#channels" className="hover:text-white transition">
                  主动陪伴
                </a>
              </li>
            </ul>
          </div>

          <div>
            <div className="text-sm font-bold mb-4">关于</div>
            <ul className="space-y-3 text-sm text-mute">
              <li>
                <a href="#" className="hover:text-white transition">
                  关于 MOII
                </a>
              </li>
              <li>
                <a href="#" className="hover:text-white transition">
                  联系我们
                </a>
              </li>
              <li>
                <a href="#" className="hover:text-white transition">
                  用户协议
                </a>
              </li>
              <li>
                <a href="#" className="hover:text-white transition">
                  隐私政策
                </a>
              </li>
            </ul>
          </div>
        </div>

        <div className="section-line mb-8" />

        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="text-xs text-faint mono">
            alpha · LAST UPDATED 2026-05-22
          </div>
          <div className="flex items-center gap-2">
            <div className="w-2 h-2 rounded-full bg-[#4D8BFF] pulse-glow" />
            <span className="text-xs text-mute mono">
              MOII 内测中 · 3 家试点电竞馆 5/31 同步上线
            </span>
          </div>
        </div>
      </div>
    </footer>
  );
}
