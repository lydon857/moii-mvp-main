import { useState } from "react";
import { useNavigate } from "react-router-dom";

export default function LoginPage() {
  const navigate = useNavigate();
  const [role, setRole] = useState<"shop" | "platform">("shop");

  const handleLogin = (e: React.FormEvent) => {
    e.preventDefault();
    navigate(role === "shop" ? "/dashboard" : "/overview");
  };

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="absolute top-0 left-1/2 -translate-x-1/2 -z-10 w-[600px] h-[400px] bg-primary/8 blur-[120px] rounded-full" />

      <div className="w-full max-w-sm">
        {/* Logo */}
        <div className="mb-8 text-center">
          <img src="/logo.png" alt="MOII" className="mx-auto h-16 w-16" />
          <h1 className="mt-4 text-3xl font-black gradient-text">MOII</h1>
          <p className="mt-1 text-sm text-on-surface-variant">墨一 · 电竞娱乐 AI Agent 管理后台</p>
        </div>

        <form onSubmit={handleLogin} className="neon-path glass overflow-hidden rounded-2xl bg-surface-mid/60 p-8">
          {/* Role Toggle */}
          <div className="mb-6">
            <label className="text-xs font-medium text-on-surface-variant">登录身份</label>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setRole("shop")}
                className={`rounded-lg px-4 py-2.5 text-sm font-bold transition-all ${
                  role === "shop"
                    ? "primary-gradient text-white shadow-lg shadow-[#6366F1]/20"
                    : "bg-surface-low text-on-surface-variant hover:bg-surface-high"
                }`}
              >
                <span className="material-symbols-outlined mr-1 text-[16px] align-middle">store</span>
                店长
              </button>
              <button
                type="button"
                onClick={() => setRole("platform")}
                className={`rounded-lg px-4 py-2.5 text-sm font-bold transition-all ${
                  role === "platform"
                    ? "primary-gradient text-white shadow-lg shadow-[#6366F1]/20"
                    : "bg-surface-low text-on-surface-variant hover:bg-surface-high"
                }`}
              >
                <span className="material-symbols-outlined mr-1 text-[16px] align-middle">admin_panel_settings</span>
                平台管理
              </button>
            </div>
          </div>

          {/* Username */}
          <div className="mb-4">
            <label className="text-xs font-medium text-on-surface-variant">用户名</label>
            <input
              type="text"
              defaultValue={role === "shop" ? "shop1" : "admin"}
              className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring"
              placeholder="请输入用户名"
            />
          </div>

          {/* Password */}
          <div className="mb-6">
            <label className="text-xs font-medium text-on-surface-variant">密码</label>
            <input
              type="password"
              defaultValue="demo123"
              className="mt-1 w-full rounded-lg bg-surface-lowest border border-outline-variant/15 px-4 py-2.5 text-sm text-on-surface focus:outline-none focus:ring-1 focus:ring-ring"
              placeholder="请输入密码"
            />
          </div>

          <button
            type="submit"
            className="w-full primary-gradient rounded-xl py-3 text-sm font-bold text-white shadow-lg shadow-[#6366F1]/20 hover:scale-[1.02] active:scale-95 transition-all"
          >
            登录
          </button>

          <p className="mt-4 text-center text-[10px] text-on-surface-variant/40">
            MVP Demo · 默认凭据已填入
          </p>
        </form>
      </div>
    </div>
  );
}
