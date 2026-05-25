export function Nav() {
  return (
    <nav className="nav-blur sticky top-0 z-50">
      <div className="max-w-page mx-auto px-6 h-16 flex items-center justify-between">
        <div className="flex items-center gap-10">
          <a href="#" className="flex items-center gap-2.5">
            <div className="logo-mark">M</div>
            <span className="text-[18px] font-bold tracking-tight">MOII</span>
          </a>
          <div className="hidden md:flex items-center gap-8">
            <a href="#features" className="nav-link">
              能干什么
            </a>
            <a href="#games" className="nav-link">
              游戏宇宙
            </a>
            <a href="#skills" className="nav-link">
              技能矩阵
            </a>
            <a href="#channels" className="nav-link">
              在哪用
            </a>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <a
            href="#cta"
            className="btn-primary !py-2.5 !px-4 text-[13px]"
          >
            立即体验 <span>→</span>
          </a>
        </div>
      </div>
    </nav>
  );
}
