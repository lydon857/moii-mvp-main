export function TopNotice() {
  return (
    <div className="relative z-40 bg-gradient-to-r from-blue-500/10 via-violet-500/10 to-blue-500/10 border-b border-white/[0.06] py-3">
      <div className="max-w-page mx-auto px-6 flex items-center justify-between text-sm">
        <span className="text-white/80">
          🎉 <span className="font-medium">限时优惠</span>：新用户免费试用 30 天，享全部功能
        </span>
        <button className="text-blue-400 hover:text-blue-300 transition-colors text-xs">
          ✕ 关闭
        </button>
      </div>
    </div>
  );
}
