import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "登录",
  description: "登录或注册 MOII 账户 — 通过邮箱魔法链接，无密码。",
  robots: { index: false, follow: false }, // auth 页 noindex
};

/**
 * /login 页 — Phase 2a 仅放静态表单 UI 占位。
 *
 * Phase 2c (PR-B) 把 form action 接入 supabase magic link：
 *   - lib/supabase.ts createClient()
 *   - <MagicLinkForm /> 客户端组件调 supabase.auth.signInWithOtp({email})
 *   - 邮件链接回调 /auth/callback 完成会话写入
 *   - 注册成功 redirect 到 NEXT_PUBLIC_CHAT_URL
 *
 * 当前实现：纯静态表单 — 提交无效果（防止 alpha 期被搜索引擎 / 用户误用）。
 */
export default function LoginPage() {
  return (
    <section className="mx-auto max-w-content px-4 py-20 sm:px-6 lg:px-8">
      <div className="text-center">
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">
          欢迎回到 MOII
        </h1>
        <p className="mt-4 text-base text-[rgb(var(--text))]/70">
          输入邮箱，我们会发一封登录邮件
        </p>
      </div>

      <form
        className="mx-auto mt-10 max-w-md rounded-xl border border-[rgb(var(--border))] bg-white/50 p-6 dark:bg-white/5"
        aria-labelledby="login-form-heading"
      >
        <h2 id="login-form-heading" className="sr-only">
          邮箱魔法链接登录
        </h2>
        <label htmlFor="email" className="block text-sm font-medium">
          邮箱地址
        </label>
        <input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          required
          placeholder="name@example.com"
          className="mt-2 block w-full rounded-lg border border-[rgb(var(--border))] bg-transparent px-3 py-2 text-base placeholder:text-[rgb(var(--text))]/40 focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
        />
        <button
          type="submit"
          disabled
          aria-disabled="true"
          className="mt-4 w-full rounded-lg bg-primary px-4 py-3 text-base font-medium text-white opacity-60 cursor-not-allowed"
          title="登录功能 Phase 2c 上线"
        >
          发送登录链接 →
        </button>
        <p className="mt-3 text-center text-xs text-[rgb(var(--text))]/50">
          （alpha 内测期登录待开放，敬请期待）
        </p>
      </form>

      <p className="mx-auto mt-8 max-w-md text-center text-xs text-[rgb(var(--text))]/50">
        登录即同意{" "}
        <Link href="/about" className="underline hover:text-primary">
          服务条款
        </Link>
        {" 和 "}
        <Link href="/about" className="underline hover:text-primary">
          隐私政策
        </Link>
      </p>
    </section>
  );
}
