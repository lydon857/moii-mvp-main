export function Footer() {
  const year = new Date().getFullYear();

  return (
    <footer className="relative z-10 border-t border-white/[0.08] py-12 bg-bg-1/50">
      <div className="max-w-page mx-auto px-6">
        <div className="grid md:grid-cols-4 gap-8 mb-12">
          <div>
            <div className="flex items-center gap-2 mb-4">
              <div className="logo-mark">M</div>
              <span className="font-bold">MOII 店长版</span>
            </div>
            <p className="text-sm text-dim">
              为网吧店长设计的 AI 智能助手
            </p>
          </div>

          <div>
            <h4 className="font-bold mb-4">产品</h4>
            <ul className="space-y-2 text-sm text-dim">
              <li>
                <a href="#features" className="hover:text-text transition">
                  功能
                </a>
              </li>
              <li>
                <a href="#pricing" className="hover:text-text transition">
                  定价
                </a>
              </li>
              <li>
                <a href="#trial" className="hover:text-text transition">
                  试用
                </a>
              </li>
            </ul>
          </div>

          <div>
            <h4 className="font-bold mb-4">公司</h4>
            <ul className="space-y-2 text-sm text-dim">
              <li>
                <a href="#" className="hover:text-text transition">
                  关于我们
                </a>
              </li>
              <li>
                <a href="#" className="hover:text-text transition">
                  博客
                </a>
              </li>
              <li>
                <a href="#" className="hover:text-text transition">
                  联系我们
                </a>
              </li>
            </ul>
          </div>

          <div>
            <h4 className="font-bold mb-4">法律</h4>
            <ul className="space-y-2 text-sm text-dim">
              <li>
                <a href="#" className="hover:text-text transition">
                  隐私政策
                </a>
              </li>
              <li>
                <a href="#" className="hover:text-text transition">
                  服务条款
                </a>
              </li>
            </ul>
          </div>
        </div>

        <div className="border-t border-white/[0.08] pt-8 flex flex-col md:flex-row items-center justify-between text-sm text-dim">
          <p>&copy; {year} MOII Technology. All rights reserved.</p>
          <div className="flex gap-6 mt-4 md:mt-0">
            <a href="#" className="hover:text-text transition">
              微博
            </a>
            <a href="#" className="hover:text-text transition">
              微信
            </a>
            <a href="#" className="hover:text-text transition">
              知乎
            </a>
          </div>
        </div>
      </div>
    </footer>
  );
}
